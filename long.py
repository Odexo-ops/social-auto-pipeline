"""Long video every two days: news -> script -> voice + music -> animated video -> checks -> publish.

Run: python long.py [--dry-run] [--force] [--sample] [--only youtube|facebook]
  --force   ignore the every-two-days rule
  --sample  use tools/sample_long.json instead of the news + Gemini (for previewing the look; never publishes)
Exit codes: 0 ok / skipped, 1 failed before publishing, 3 a platform failed, 4 quality checks failed."""
import argparse
import json
import os
import re
import shutil
import time
from pathlib import Path

from src import long_video, longform, qa
from src.common import ROOT, WORK, SkipRun, ensure_ffmpeg, load_config, load_env_file, load_history, log, save_history
from src.schedule import publish_time


def description(pkg: dict, chapters: list) -> str:
    yt = pkg["youtube"]
    text = yt.get("description", "").strip()
    m = re.search(r"(#[^\n]*)$", text)
    tags = m.group(1).strip() if m else ""
    body = text[: m.start()].strip() if m else text
    if not tags:
        tags = " ".join(["#" + re.sub(r"\W", "", s["show"]) for s in pkg["segments"]] + ["#soaps", "#SoapSpoilers"])
    lines = [body, "", "Chapters:"] + [f"{t} {name}" for t, name in chapters]
    lines += ["", f"Sources: {', '.join(yt.get('sources', []))}. Script and voice made with AI tools; "
              "every fact comes from the sources above.", "New catch-up every two days. Subscribe so you don't miss one."]
    if tags:
        lines += ["", tags]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--only", choices=["all", "youtube", "facebook"], default="all")
    args = ap.parse_args()

    load_env_file()
    cfg = load_config()
    L = cfg["long"]
    ensure_ffmpeg()
    history = load_history()
    if not (L.get("enabled") or args.force or args.sample):
        log.info("long: switched off in config.yaml (long.enabled)")
        return 0
    if not (args.force or args.sample or longform.due(history, L["every_hours"])):
        log.info("long: not due yet (one every %s hours)", L["every_hours"])
        return 0

    work = WORK / "long"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    if args.sample:
        pkg = json.loads((ROOT / "tools" / "sample_long.json").read_text(encoding="utf-8"))
        pkg["youtube"]["sources"] = ["Sample News", "Demo Daily"]
        args.dry_run = True
    else:
        try:
            pkg = longform.make(cfg, history)
        except SkipRun as e:
            log.warning("long: skipped, nothing published: %s", e)
            return 0
    (work / "package.json").write_text(json.dumps(pkg, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---- build + checks before the long render
    info = long_video.build(pkg, cfg, work)
    problems = qa.text_problems(pkg) + [f"layout: {p}" for p in info["layout"]]
    if not args.sample and L.get("vision_check", True):
        seen = qa.vision_problems(cfg["llm"]["model"], info["frames"], info["thumbnail"], pkg)
        if seen:
            problems += [f"vision: {p}" for p in seen]
    if problems:
        log.error("long: quality checks failed, nothing rendered or published:\n  %s", "\n  ".join(problems))
        return 4

    video = long_video.render(info["page"], info["audio"], info["total"], work / "long.mp4",
                              L.get("fps", 25), L.get("render_workers") or os.cpu_count() or 2)
    problems = qa.file_problems(video, info["total"], L["min_seconds"] if not args.sample else 30)
    if problems:
        log.error("long: video checks failed, nothing published:\n  %s", "\n  ".join(problems))
        return 4
    log.info("long: all quality checks passed")

    desc = description(pkg, info["chapters"])
    (work / "description.txt").write_text(desc, encoding="utf-8")
    results: dict[str, str] = {}
    if args.dry_run:
        results["mode"] = "dry-run (nothing published)"
    else:
        p = cfg["publish"]
        when = publish_time(os.environ.get("SLOT") or L["publish_at"], p.get("timezone", "Europe/London"))
        log.info("long: publish time %s", when.isoformat() if when else "now")
        if p.get("youtube") and args.only in ("all", "youtube"):
            try:
                from src.publish import youtube
                meta = {**pkg["youtube"], "description": desc}
                vid = youtube.upload(video, meta, p["youtube_privacy"], str(p.get("youtube_category_id", "24")), when)
                results["youtube"] = "ok " + vid
                try:
                    youtube.set_thumbnail(vid, info["thumbnail"])
                except Exception as e:  # noqa: BLE001 - needs a verified channel; the video is still fine
                    log.warning("youtube: thumbnail not set: %s", str(e)[:300])
            except Exception as e:  # noqa: BLE001
                log.error("youtube failed: %s", e)
                results["youtube"] = f"FAILED: {e}"[:200]
        if L.get("facebook") and p.get("facebook") and args.only in ("all", "facebook"):
            try:
                from src.publish import facebook
                fb_desc = pkg["facebook"]["caption"] + "\n\n" + "\n".join(f"{t} {n}" for t, n in info["chapters"])
                results["facebook"] = "ok " + facebook.post_video(video, pkg["youtube"]["title"], fb_desc,
                                                                  p["graph_api_version"], when, info["thumbnail"])
            except Exception as e:  # noqa: BLE001
                log.error("facebook failed: %s", e)
                results["facebook"] = f"FAILED: {e}"[:200]

    if not args.sample:
        history.append({"ts": int(time.time()), "topic": pkg["topic"], "mode": "long", "stories": pkg["stories"],
                        "seconds": round(info["total"]), "results": results})
        if not args.dry_run:
            save_history(history)
    log.info("long: done %s", results)
    return 3 if any(str(v).startswith("FAILED") for v in results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
