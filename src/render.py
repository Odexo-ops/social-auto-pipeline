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


def write_captions(script: str, total: float, out: Path, w: int, h: int, hook: str | None = None) -> Path:
    """Short caption chunks (~4 words) timed by word share of the audio length."""
    words = script.split()
    chunks = [" ".join(words[i:i + 4]) for i in range(0, len(words), 4)]
    weights = [len(re.sub(r"\W", "", c)) + 2 for c in chunks]
    scale = total / sum(weights)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Cap,DejaVu Sans,78,&H00FFFFFF,&H00000000,&H80000000,1,1,6,2,2,60,60,{int(h * 0.30)}
Style: Hook,DejaVu Sans,92,&H00FFFFFF,&H006D4DFF,&HFF000000,1,3,18,0,8,70,70,{int(h * 0.12)}

[Events]
Format: Layer, Start, End, Style, Text
"""
    t, lines = 0.0, []
    for c, wgt in zip(chunks, weights):
        end = t + wgt * scale
        text = c.upper().replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(t)},{_ass_time(end)},Cap,{text}")
        t = end
    if hook:
        # coral box title card for the first ~3s: tells scrollers what the video is about
        hook_txt = hook.upper().replace("{", "(").replace("}", ")")
        lines.insert(0, f"Dialogue: 1,{_ass_time(0)},{_ass_time(min(3.0, total))},Hook,{{\\fad(0,250)}}{hook_txt}")
    out.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out


def build(clips: list[Path], voice_wav: Path, script: str, out_mp4: Path, cfg: dict,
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
    ass = write_captions(script, total - 0.6, work / "captions.ass", w, h, hook)
    _run(["ffmpeg", "-y", "-i", str(joined), "-i", str(voice_wav),
          "-vf", f"ass={ass.name}", "-map", "0:v", "-map", "1:a",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out_mp4)],
         cwd=work)
    log.info("render: %s (%.1fs)", out_mp4, duration(out_mp4))
    return out_mp4
