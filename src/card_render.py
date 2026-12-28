"""Draw a soaps video: moving colour background, big animated cards, captions, closing vote card.
Everything is drawn here, so there are no TV clips, cast photos or mismatched stock footage."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import log
from .render import _run, check_audio, duration, write_captions

FONTS = Path("/usr/share/fonts/truetype/dejavu")
W, H = 1080, 1920
WHITE, INK, AMBER = "#FFFFFF", "#101424", "#FFB703"
# dark background pair + accent for each show, so regular viewers recognise it at a glance
THEMES = {"Coronation Street": ("0x3B0A2A", "0x0F1433", "#FF4D8D"),
          "EastEnders": ("0x062A4F", "0x0B1026", "#38BDF8"),
          "Emmerdale": ("0x0B3B2E", "0x0C1A2B", "#4ADE80"),
          "Hollyoaks": ("0x3A1A5E", "0x120B2E", "#C084FC")}
DEFAULT = ("0x2B1650", "0x0B1026", "#FFB703")


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), size)


def _fit(d: ImageDraw.ImageDraw, text: str, width: int, max_lines: int, big: int, small: int):
    """Largest font at which the text wraps into max_lines without overflowing."""
    for size in range(big, small - 1, -4):
        font, lines = _font(size), [""]
        for word in text.split():
            trial = f"{lines[-1]} {word}".strip()
            if not lines[-1] or d.textlength(trial, font=font) <= width:
                lines[-1] = trial
            else:
                lines.append(word)
        if len(lines) <= max_lines and all(d.textlength(x, font=font) <= width for x in lines):
            break
    return font, lines, int(size * 1.22)


def _layer():
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def header(series: str, title: str, accent: str) -> Image.Image:
    img, d = _layer()
    font = _font(34)
    half = d.textlength(series.upper(), font=font) / 2 + 28
    d.rounded_rectangle((540 - half, 170, 540 + half, 232), 31, fill=accent)
    d.text((540, 201), series.upper(), font=font, fill=INK, anchor="mm")
    f, lines, lh = _fit(d, title, 940, 2, 80, 44)
    for i, line in enumerate(lines):
        d.text((540, 262 + i * lh), line, font=f, fill=WHITE, anchor="ma", stroke_width=4, stroke_fill=INK)
    return img


def card(scene: dict, n: int, total: int, accent: str, poll: list[str] | None, sources: list[str]) -> Image.Image:
    img, d = _layer()
    top, bottom = 500, 1090
    d.rounded_rectangle((60, top, 1020, bottom), 40, fill=WHITE)
    d.rounded_rectangle((60, top, 1020, top + 80), 40, fill=accent)
    d.rectangle((60, top + 40, 1020, top + 80), fill=accent)
    label = "OPINION" if scene.get("opinion") else "YOUR VOTE" if poll else f"{n} OF {total}"
    d.text((100, top + 40), label, font=_font(36), fill=INK, anchor="lm")
    text_bottom = bottom - 230 if poll else bottom - 80
    f, lines, lh = _fit(d, scene["card"], 860, 2 if poll else 4, 92, 40)
    y = (top + 80 + text_bottom - lh * len(lines)) / 2
    for line in lines:
        d.text((540, y), line, font=f, fill=INK, anchor="ma")
        y += lh
    if poll:
        for x, answer, color in ((90, poll[0], accent), (550, poll[1], AMBER)):
            d.rounded_rectangle((x, bottom - 210, x + 440, bottom - 90), 28, fill=color)
            f, lines, _ = _fit(d, answer, 400, 1, 52, 26)
            d.text((x + 220, bottom - 150), " ".join(lines), font=f, fill=INK, anchor="mm")
    foot = "Comment your answer" if poll else "Our own view" if scene.get("opinion") else "Source: " + ", ".join(sources[:3])
    f, lines, _ = _fit(d, foot, 860, 1, 30, 20)
    d.text((540, bottom - 40), " ".join(lines), font=f, fill="#4B5563", anchor="mm")
    return img


def scene_starts(scenes: list[dict], timings: list) -> list[float]:
    """When each scene's narration begins (timings hold one entry per spoken word)."""
    starts, i = [], 0
    for s in scenes:
        starts.append(timings[min(i, len(timings) - 1)][1])
        i += len(s["say"].split())
    starts[0] = 0.0
    return starts


def build(pkg: dict, voice_wav: Path, timings: list, out_mp4: Path, cfg: dict) -> Path:
    work, fps, scenes = out_mp4.parent, cfg["video"]["fps"], pkg["scenes"]
    total = duration(voice_wav) + 0.3
    c0, c1, accent = THEMES.get(pkg["show"], DEFAULT)
    starts = scene_starts(scenes, timings) + [total + 1]
    header(cfg["soaps"]["series"], pkg["hook_text"], accent).save(work / "header.png")
    inputs = ["-f", "lavfi", "-i", f"gradients=s=540x960:r={fps}:d={total:.3f}:c0={c0}:c1={c1}:n=2:speed=0.02:seed=7",
              "-i", str(voice_wav), "-loop", "1", "-framerate", str(fps), "-i", "header.png"]
    graph = [f"[0:v]scale={W}:{H},format=yuv420p[bg]", "[bg][2:v]overlay=shortest=1[v0]"]
    for i, s in enumerate(scenes):
        poll = pkg["poll"] if i == len(scenes) - 1 else None
        card(s, i + 1, len(scenes), accent, poll, pkg["sources"]).save(work / f"card_{i}.png")
        inputs += ["-loop", "1", "-framerate", str(fps), "-i", f"card_{i}.png"]
        a, b = starts[i], starts[i + 1]
        # The first card is already in place on frame one; later cards slide in over 0.25 s.
        slide = "0" if i == 0 else f"'W*pow(1-min(1,(t-{a:.3f})/0.25),3)'"
        graph.append(f"[v{i}][{i + 3}:v]overlay=x={slide}:y=0:shortest=1:enable='gte(t,{a:.3f})*lt(t,{b:.3f})'[v{i + 1}]")
    ass = write_captions(timings, total, work / "captions.ass", W, H)
    graph.append(f"[v{len(scenes)}]ass={ass.name}[v]")
    _run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "1:a",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
          "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,apad", "-c:a", "aac", "-b:a", "192k",
          "-ar", "44100", "-ac", "2", "-t", f"{total:.3f}", "-movflags", "+faststart", out_mp4.name], cwd=work)
    log.info("render: %s (%.1fs)", out_mp4, duration(out_mp4))
    check_audio(out_mp4)
    return out_mp4
