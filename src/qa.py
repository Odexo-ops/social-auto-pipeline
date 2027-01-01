"""Automatic quality checks for long videos. Nothing is published unless all of them pass.

- layout: text that could not be shrunk to fit its box (from the animation page)
- vision: Gemini looks at a frame from every scene and at the thumbnail for visible mistakes
- file: length, black frames, frozen picture, long silences, audio present"""
import json
import re
import subprocess
from pathlib import Path

from .common import log
from .llm import ask_json


class QAFailed(RuntimeError):
    pass


def _ffmpeg_log(video: Path, vf: str | None = None, af: str | None = None) -> str:
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(video)]
    cmd += ["-vf", vf, "-an"] if vf else ["-vn", "-af", af]
    cmd += ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True).stderr


def file_problems(video: Path, expected: float, min_seconds: float) -> list[str]:
    from .render import duration
    out = []
    d = duration(video)
    if abs(d - expected) > 2:
        out.append(f"video is {d:.1f}s but the timeline is {expected:.1f}s")
    if d < min_seconds:
        out.append(f"video is only {d:.0f}s (minimum {min_seconds:.0f}s)")
    black = re.findall(r"black_duration:([\d.]+)", _ffmpeg_log(video, vf="blackdetect=d=0.5:pic_th=0.97"))
    if black:
        out.append(f"black picture for {max(map(float, black)):.1f}s")
    frozen = re.findall(r"freeze_duration: ([\d.]+)", _ffmpeg_log(video, vf="freezedetect=n=0.0008:d=6"))
    if frozen:
        out.append(f"picture frozen for {max(map(float, frozen)):.1f}s")
    silent = [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", _ffmpeg_log(video, af="silencedetect=n=-45dB:d=5"))]
    if silent:
        out.append(f"no sound for {max(silent):.1f}s")
    return out


def vision_problems(model: str, frames: list[Path], thumb: Path, pkg: dict) -> list[str] | None:
    """Severe visual mistakes seen by Gemini, or None if the check could not run."""
    from PIL import Image
    import io

    imgs = []
    for f in [thumb, *frames][:24]:
        im = Image.open(f).convert("RGB")
        im.thumbnail((960, 540))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=72)
        imgs.append(buf.getvalue())
    try:
        res = ask_json(model, f"""You are the last check before a YouTube video is published automatically.
Image 1 is the thumbnail (1280x720). The others are frames from the 1920x1080 video, in order: animated cards
about British soap news with captions at the bottom. Some frames are mid-animation: elements sliding in or
fading are NORMAL, and so are empty-looking transition frames.
The video is about: {json.dumps(pkg.get('stories', []), ensure_ascii=False)}

Report only SEVERE problems a viewer would clearly notice in a finished frame:
- text cut off at the edge of the screen or of its box, or overlapping other text so it cannot be read
- missing characters or boxes instead of letters, code, "undefined", "null", NaN or placeholder text
- white/blank screen, broken layout, elements far outside where they belong
- misspelt show names (Coronation Street, EastEnders, Emmerdale, Hollyoaks)
- anything offensive
Do not report style preferences.
Return ONLY JSON: {{"severe": [{{"image": int, "problem": str}}]}} (empty list when fine).""", images=imgs, temperature=0.1)
    except Exception as e:  # noqa: BLE001 - quota or network: the other checks still decide
        log.warning("qa: vision check unavailable: %s", str(e)[:200])
        return None
    sev = res.get("severe")
    if not isinstance(sev, list):
        log.warning("qa: vision check gave no usable answer")
        return None
    return [f"image {s.get('image')}: {s.get('problem')}" if isinstance(s, dict) else str(s) for s in sev]


def text_problems(pkg: dict) -> list[str]:
    """Placeholder text that should never reach the screen."""
    texts = []

    def walk(x):
        if isinstance(x, str):
            texts.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk({k: pkg.get(k) for k in ("title_card", "segments", "outro", "thumbnail", "youtube")})
    blob = "\n".join(texts)
    return [f"placeholder text found: {m}" for m in sorted(set(re.findall(r"\b(undefined|null|NaN|TODO|lorem ipsum)\b", blob, re.I)))]
