"""Trend -> script -> voice -> video -> publish. Run: python main.py [--dry-run]"""
import argparse
import json
import os
import shutil
import time

from src import llm, tts
from src.schedule import publish_time
from src.common import WORK, SkipRun, load_config, load_env_file, load_history, log, save_history


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="make the video but do not publish")
    ap.add_argument("--only", choices=["all", "facebook", "youtube", "tiktok"], default="all",
                    help="publish to one platform only (for testing)")
    args = ap.parse_args()

    load_env_file()
    cfg = load_config()
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)

    history = load_history()
    cutoff = time.time() - cfg["trends"]["history_days"] * 86400
    recent = [h["topic"] for h in history if h.get("ts", 0) >= cutoff]

    soaps_mode = cfg.get("mode", "trends") == "soaps"
    if soaps_mode:
        from src import soaps, stats
        try:
            pkg = soaps.make(cfg, history, recent, stats.performance(history, "soaps"),
                             os.environ.get("OPINION", ""))
        except SkipRun as e:
            log.warning("skipped, nothing published: %s", e)
            return 0
    else:
        from src import trends
        pkg = llm.make_package(cfg, trends.collect(cfg), recent)
    (WORK / "package.json").write_text(json.dumps(pkg, indent=2, ensure_ascii=False), encoding="utf-8")

    wav = WORK / "voice.wav"
    timings = tts.synthesize(pkg["script"], cfg["tts"], wav)
    if soaps_mode:
        from src import card_render
        video = card_render.build(pkg, wav, timings, WORK / "final.mp4", cfg)
    else:
        from src import render, visuals
        clips = visuals.fetch_clips(pkg["footage_queries"], WORK / "clips")
        video = render.build(clips, wav, timings, WORK / "final.mp4", cfg, pkg.get("hook_text"))

    results: dict[str, str] = {}
    if args.dry_run:
        results["mode"] = "dry-run (nothing published)"
    else:
        p = cfg["publish"]
        when = publish_time(os.environ.get("SLOT", ""), p.get("timezone", "Europe/London"))
        log.info("publish time: %s", when.isoformat() if when else "now")
        if p.get("facebook") and args.only in ("all", "facebook"):
            try:
                from src.publish import facebook
                results["facebook"] = "ok " + facebook.post_reel(video, pkg["facebook"]["caption"], p["graph_api_version"], when)
            except Exception as e:  # keep going so other platforms still post
                log.error("facebook failed: %s", e)
                results["facebook"] = f"FAILED: {e}"[:200]
        if p.get("youtube") and args.only in ("all", "youtube"):
            try:
                from src.publish import youtube
                results["youtube"] = "ok " + youtube.upload(video, pkg["youtube"], p["youtube_privacy"],
                                                          str(p.get("youtube_category_id", "24")), when)
            except Exception as e:
                log.error("youtube failed: %s", e)
                results["youtube"] = f"FAILED: {e}"[:200]
        if p.get("tiktok") and args.only in ("all", "tiktok"):
            try:
                from src.publish import tiktok_buffer
                results["tiktok"] = "ok " + tiktok_buffer.post(video, pkg["tiktok"]["caption"], pkg["youtube"]["title"].replace(" #Shorts", ""), when)
            except Exception as e:
                log.error("tiktok failed: %s", e)
                results["tiktok"] = f"FAILED: {e}"[:200]

    if cfg["publish"].get("telegram"):
        try:
            from src.publish import telegram
            telegram.send(video, pkg, results)
        except Exception as e:
            log.error("telegram failed: %s", e)

    history.append({"ts": int(time.time()), "topic": pkg["topic"], "mode": pkg.get("mode", "trends"),
                    "show": pkg.get("show"), "format": pkg.get("format"), "results": results})
    save_history(history)
    log.info("done: %s", results)
    # Exit 3 = video was made but a platform failed. The workflow must NOT re-run the
    # whole pipeline in that case, or platforms that worked would get a duplicate post.
    return 3 if any(str(v).startswith("FAILED") for v in results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
