"""Assemble a vertical video: stock clips + voiceover + burned-in captions (ffmpeg)."""
import json
import re
import subprocess
from pathlib import Path

from .common import log


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd[:6])}...\n{p.stderr[-1500:]}")


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


def _ass_time(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _clean(t: str) -> str:
    return t.upper().replace("{", "(").replace("}", ")")


def _groups(timings: list[tuple[str, float, float]], size: int = 3) -> list[list[tuple[str, float, float]]]:
    """Up to `size` words per caption, breaking early after punctuation."""
    groups, cur = [], []
    for wt in timings:
        cur.append(wt)
        if len(cur) >= size or wt[0][-1:] in ".,!?;:":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def write_captions(timings: list[tuple[str, float, float]], total: float, out: Path, w: int, h: int,
                   hook: str | None = None) -> Path:
    """Word-by-word captions: 3-word groups, the word being spoken shown in amber."""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Cap,DejaVu Sans,86,&H00FFFFFF,&H00000000,&H80000000,1,1,7,3,2,60,60,{int(h * 0.30)}
Style: Hook,DejaVu Sans,92,&H00FFFFFF,&H006D4DFF,&HFF000000,1,3,18,0,8,70,70,{int(h * 0.12)}

[Events]
Format: Layer, Start, End, Style, Text
"""
    lines = []
    for g in _groups(timings):
        for i, (word, start, end) in enumerate(g):
            # stay on screen until the next word starts (no flicker between words)
            stop = g[i + 1][1] if i + 1 < len(g) else end
            parts = [("{\\c&H03B7FF&}" + _clean(x) + "{\\c&HFFFFFF&}") if j == i else _clean(x)
                     for j, (x, _, _) in enumerate(g)]
            pop = "{\\fscx108\\fscy108}" if i == 0 else ""
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(stop)},Cap,{pop}{' '.join(parts)}")
    if hook:
        # coral box title card for the first ~3s: tells scrollers what the video is about
        hook_txt = hook.upper().replace("{", "(").replace("}", ")")
        lines.insert(0, f"Dialogue: 1,{_ass_time(0)},{_ass_time(min(3.0, total))},Hook,{{\\fad(0,250)}}{hook_txt}")
    out.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out


def build(clips: list[Path], voice_wav: Path, timings: list, out_mp4: Path, cfg: dict,
          hook: str | None = None) -> Path:
    v = cfg["video"]
    w, h, fps = v["width"], v["height"], v["fps"]
    work = out_mp4.parent
    total = duration(voice_wav) + 0.6
    seg_len = total / len(clips)

    # 1) normalise each clip to the same size/fps/length
    segs = []
    for i, c in enumerate(clips):
        seg = work / f"seg_{i:02d}.mp4"
        clip_len = duration(c)
        loop = ["-stream_loop", "-1"] if clip_len < seg_len else []
        _run(["ffmpeg", "-y", *loop, "-i", str(c), "-t", f"{seg_len:.3f}",
              "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},setsar=1",
              "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", str(seg)])
        segs.append(seg)

    # 2) concat
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{s.name}'\n" for s in segs), encoding="utf-8")
    joined = work / "joined.mp4"
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)])

    # 3) captions + voice
    ass = write_captions(timings, total - 0.6, work / "captions.ass", w, h, hook)
    _run(["ffmpeg", "-y", "-i", str(joined), "-i", str(voice_wav),
          "-vf", f"ass={ass.name}", "-map", "0:v", "-map", "1:a",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
          # Loudness-normalise to -14 LUFS (what TikTok/YouTube/Facebook play at) and use
          # standard 44.1 kHz stereo so every platform processes the audio correctly.
          "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100",
          "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
          "-shortest", "-movflags", "+faststart", str(out_mp4)],
         cwd=work)
    log.info("render: %s (%.1fs)", out_mp4, duration(out_mp4))
    check_audio(out_mp4)
    return out_mp4


def check_audio(video: Path) -> None:
    """Never publish a silent video: fail the run (before posting) if audio is missing/silent."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-vn", "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"max_volume:\s*(-?[\d.]+) dB", p.stderr)
    if not m or float(m.group(1)) < -40:
        raise RuntimeError(f"audio missing or silent in {video.name} (max_volume={m.group(1) if m else 'none'})")
    log.info("render: audio ok (max %s dB)", m.group(1))
