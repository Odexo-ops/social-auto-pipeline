"""Send the finished video + ready-to-paste captions to your Telegram.
Used for TikTok (post it in two taps) and as a log of every run."""
from pathlib import Path

from ..common import HTTP, env, log


def send(video: Path, pkg: dict, results: dict) -> None:
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    api = f"https://api.telegram.org/bot{token}"
    status = "\n".join(f"{k}: {v}" for k, v in results.items())
    summary = f"🎬 {pkg['topic']}\n\n{status}"[:1000]
    with open(video, "rb") as f:
        r = HTTP.post(f"{api}/sendVideo", data={"chat_id": chat, "caption": summary},
                      files={"video": (video.name, f, "video/mp4")}, timeout=300)
    r.raise_for_status()
    # Separate message so the TikTok caption is easy to long-press and copy
    HTTP.post(f"{api}/sendMessage", data={"chat_id": chat, "text": pkg["tiktok"]["caption"]},
              timeout=30).raise_for_status()
    log.info("telegram: sent")
