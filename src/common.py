import json
import logging
import os
import time
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
HISTORY_FILE = ROOT / "data" / "history.json"

log = logging.getLogger("pipeline")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

HTTP = requests.Session()
HTTP.headers["User-Agent"] = "social-auto-pipeline/1.0 (+github actions)"


class SkipRun(RuntimeError):
    """Nothing good enough to publish this time. Not a failure."""


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_env_file() -> None:
    """Load .env for local runs. On GitHub Actions secrets are already env vars."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def env(name: str, required: bool = True) -> str | None:
    val = (os.environ.get(name) or "").strip() or None  # pasted secrets often carry spaces/newlines
    if required and not val:
        raise RuntimeError(f"Missing required secret/env var: {name}")
    return val


def ensure_ffmpeg() -> None:
    """GitHub Actions installs ffmpeg with apt; on a laptop the static-ffmpeg package can supply it."""
    import shutil
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
    except ImportError:
        pass
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found: install it or `pip install static-ffmpeg`")


def load_history() -> list[dict]:
    if HISTORY_FILE.exists():
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    return []


def save_history(items: list[dict], keep_days: int = 90) -> None:
    cutoff = time.time() - keep_days * 86400
    items = [i for i in items if i.get("ts", 0) >= cutoff]
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
