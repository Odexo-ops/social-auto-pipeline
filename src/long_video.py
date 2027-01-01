"""Turn a long-mode package into voice, music, an animated 1920x1080 video and a thumbnail.

The animation is an HTML page (src/web) driven by GSAP. Every frame is drawn by seeking the page's timeline and
taking a screenshot in headless Chromium, in several processes at once, then encoded with ffmpeg."""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import music, tts
from .common import ROOT, log
from .render import _run, check_audio, duration

WEB = ROOT / "src" / "web"
THEMES = {"Coronation Street": ["#5a0f3f", "#140c2e", "#ff4d8d"],
          "EastEnders": ["#07386b", "#0a0f26", "#38bdf8"],
          "Emmerdale": ["#0d4a39", "#0b1829", "#4ade80"],
          "Hollyoaks": ["#4a1f7a", "#120b2e", "#c084fc"],
          "_default": ["#3b1d6e", "#0b1026", "#ffb703"]}
LOGO = 3.4          # seconds of logo animation before the intro voice
STING = 2.6         # chapter card between shows (silence in the voice track)
SCENE_GAP, STORY_GAP, END_CARD = 0.35, 0.9, 4.5


def caption_groups(words: list, max_words: int = 7) -> list[dict]:
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or (len(cur) >= 3 and w[0][-1:] in ".,!?;:"):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        end = g[-1][2] + 0.25
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0][1])
        out.append({"s": round(g[0][1], 3), "e": round(end, 3), "w": [[x[0], round(x[1], 3), round(x[2], 3)] for x in g]})
    return out


def _date_label(tz: str) -> str:
    d = datetime.now(ZoneInfo(tz))
    return f"{d:%A} {d.day} {d:%B}"


def plan(pkg: dict, cfg: dict, work: Path) -> tuple[dict, Path, list, list]:
    """Voice everything, then lay out the timeline. Returns (page data, mixed audio, chapters, qa times)."""
    parts, refs = [(pkg["intro"]["say"], LOGO)], [("intro", None)]
    for seg in pkg["segments"]:
        for ti, st in enumerate(seg["stories"]):
            for ci, sc in enumerate(st["scenes"]):
                before = STING if (ti == 0 and ci == 0) else STORY_GAP if ci == 0 else SCENE_GAP
                parts.append((sc["say"], before))
                refs.append(("scene", (seg, ti, st, ci, sc)))
    parts.append((pkg["outro"]["say"], 1.0))
    refs.append(("outro", None))
    parts.append(("", END_CARD))
    refs.append(("end", None))

    voice = work / "voice.wav"
    timed, total = tts.synthesize_parts(parts, cfg["tts"], voice)

    stories_total = {id(seg): len(seg["stories"]) for seg in pkg["segments"]}
    items, events, chapters, words = [], [], [("0:00", "Intro")], []
    shows = [seg["show"] for seg in pkg["segments"]]
    teases = [st["headline"] for seg in pkg["segments"] for st in seg["stories"]][:3]
    for k, ((kind, ref), tp) in enumerate(zip(refs, timed)):
        words += tp["words"]
        if kind == "intro":
            items.append({"kind": "intro", "start": 0.0, "logo_end": LOGO, "title": pkg["title_card"],
                          "shows": shows, "teases": teases})
            events += [(0.15, "big"), (LOGO, "whoosh")]
        elif kind == "scene":
            seg, ti, st, ci, sc = ref
            start = tp["start"] - 0.25
            if ti == 0 and ci == 0:
                ch_start = tp["start"] - STING
                items[-1]["end"] = ch_start
                items.append({"kind": "chapter", "start": ch_start, "end": start, "show": seg["show"]})
                chapters.append((ch_start, seg["show"]))
                events.append((ch_start + 0.2, "big"))
            else:
                items[-1]["end"] = start
                events.append((start, "whoosh"))
            items.append({"kind": "scene", "start": start, "show": seg["show"], "visual": sc["visual"],
                          "story_no": ti + 1, "story_total": stories_total[id(seg)], "headline": st["headline"],
                          "sources": st.get("sources", [])})
        elif kind == "outro":
            start = tp["start"] - 0.6
            items[-1]["end"] = start
            items.append({"kind": "outro", "start": start, "question": pkg["outro"]["question"],
                          "poll": pkg["outro"]["poll"], "sub_at": tp["end"] + 0.6})
            chapters.append((start, "Your vote"))
            events += [(start, "whoosh"), (start + 0.5, "pop"), (start + 0.65, "pop"), (tp["end"] + 2.1, "pop")]
    items[-1]["end"] = total
    for it in items:
        it["start"], it["end"] = round(it["start"], 3), round(it["end"], 3)

    seed = int(time.time() // 86400)
    mixed = music.mix(voice, work / "audio.wav", events, seed)
    fmt = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"  # noqa: E731
    chapter_lines = [chapters[0]] + [(fmt(t), name) for t, name in chapters[1:]]
    data = {"series": cfg["long"]["series"], "date": _date_label(cfg["publish"].get("timezone", "Europe/London")),
            "total": round(total, 3), "seed": seed, "themes": THEMES, "items": items,
            "captions": caption_groups(words), "ticks": [round(t / total, 4) for t, _ in chapters[1:]],
            "thumb": {**pkg["thumbnail"], "show": pkg["thumbnail"].get("show") or shows[0]}}
    # frames the quality check looks at: the middle of every item plus the logo
    qa_times = [1.6] + [round((it["start"] + it["end"]) / 2, 2) for it in items]
    return data, mixed, chapter_lines, qa_times


# ---------------------------------------------------------------- browser
def _prepare(work: Path, data: dict) -> Path:
    web = work / "web"
    shutil.rmtree(web, ignore_errors=True)
    shutil.copytree(WEB, web)
    (web / "data.js").write_text("window.DATA = " + json.dumps(data, ensure_ascii=False) + ";", encoding="utf-8")
    return web / "index.html"


def _open(p, page_file: Path, w: int = 1920, h: int = 1080):
    b = p.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--hide-scrollbars",
                                "--allow-file-access-from-files"])
    pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(page_file.resolve().as_uri())
    try:
        pg.wait_for_function("window.READY === true", timeout=90000)
    except Exception:
        raise RuntimeError(f"animation page did not load: {errors[:3]}")
    if errors:
        raise RuntimeError(f"animation page errors: {errors[:3]}")
    return b, pg


def inspect(page_file: Path, times: list[float], out_dir: Path) -> tuple[list[str], list[Path], Path]:
    """Layout problems, QA frame jpgs and the thumbnail, before spending time on the full render."""
    from playwright.sync_api import sync_playwright
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    with sync_playwright() as p:
        b, pg = _open(p, page_file)
        problems = list(pg.evaluate("window.OVERFLOW"))
        for i, t in enumerate(times):
            pg.evaluate("t => window.seek(t)", float(t))
            f = out_dir / f"qa_{i:02d}.jpg"
            pg.screenshot(path=str(f), type="jpeg", quality=80)
            frames.append(f)
        b.close()
        b, pg = _open(p, page_file, 1280, 720)
        problems += [f"thumbnail {x}" for x in pg.evaluate("window.thumbnail()")]
        thumb = out_dir / "thumbnail.jpg"
        pg.screenshot(path=str(thumb), type="jpeg", quality=92)
        b.close()
    return problems, frames, thumb


def _worker(page_file: str, start: int, end: int, fps: int, out: str) -> None:
    from playwright.sync_api import sync_playwright
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
                           "-vf", "scale=in_range=full:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "19", "-g", str(fps * 2), "-colorspace", "bt709", "-color_primaries", "bt709",
                           "-color_trc", "bt709", out], stdin=subprocess.PIPE)
    import base64
    with sync_playwright() as p:
        b, pg = _open(p, Path(page_file))
        cdp = pg.context.new_cdp_session(pg)   # raw CDP screenshots are much faster than page.screenshot()
        shot = {"format": "jpeg", "quality": 90, "optimizeForSpeed": True}
        t0 = time.time()
        for i in range(start, end):
            pg.evaluate("t => window.seek(t)", i / fps)
            ff.stdin.write(base64.b64decode(cdp.send("Page.captureScreenshot", shot)["data"]))
            if (i - start) % 900 == 0:
                print(f"worker {start}: {i - start}/{end - start} frames, {time.time() - t0:.0f}s", flush=True)
        b.close()
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg failed in render worker")


def render(page_file: Path, audio: Path, total: float, out_mp4: Path, fps: int, workers: int) -> Path:
    work = out_mp4.parent
    n = int(round(total * fps))
    workers = max(1, min(workers, n // (fps * 20) or 1))
    bounds = [round(n * k / workers) for k in range(workers + 1)]
    chunks = [work / f"chunk_{k}.mp4" for k in range(workers)]
    log.info("render: %d frames (%.0fs) in %d processes", n, total, workers)
    t0 = time.time()
    procs = [subprocess.Popen([sys.executable, "-m", "src.long_video", "worker", str(page_file), str(bounds[k]),
                               str(bounds[k + 1]), str(fps), str(chunks[k])], cwd=ROOT) for k in range(workers)]
    codes = [pr.wait() for pr in procs]
    if any(codes):
        raise RuntimeError(f"render workers failed: {codes}")
    log.info("render: frames done in %.0fs", time.time() - t0)
    lst = work / "chunks.txt"
    lst.write_text("".join(f"file '{c.name}'\n" for c in chunks), encoding="utf-8")
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst.name, "-i", audio.name, "-map", "0:v", "-map", "1:a",
          "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", "-c:a", "aac", "-b:a", "192k",
          "-ar", "48000", "-ac", "2", "-t", f"{total:.3f}", "-movflags", "+faststart", out_mp4.name], cwd=work)
    for c in chunks:
        c.unlink(missing_ok=True)
    log.info("render: %s (%.1fs, %.0f MB)", out_mp4, duration(out_mp4), out_mp4.stat().st_size / 1e6)
    check_audio(out_mp4)
    return out_mp4


def build(pkg: dict, cfg: dict, work: Path) -> dict:
    """Everything up to the finished files. Returns paths and info for QA and publishing."""
    data, audio, chapters, qa_times = plan(pkg, cfg, work)
    page = _prepare(work, data)
    layout, frames, thumb = inspect(page, qa_times, work / "qa")
    return {"data": data, "audio": audio, "chapters": chapters, "page": page, "layout": layout,
            "frames": frames, "thumbnail": thumb, "total": data["total"]}


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "worker":
    from .common import ensure_ffmpeg
    ensure_ffmpeg()
    _worker(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), sys.argv[6])
