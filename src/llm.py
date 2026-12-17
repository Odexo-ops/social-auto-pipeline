"""Gemini (free tier) for topic choice, script and metadata."""
import json
import re
import time

from .common import HTTP, env, log

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _call(model: str, prompt: str, retries: int = 4) -> str:
    key = env("GEMINI_API_KEY")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"},
    }
    for attempt in range(retries):
        r = HTTP.post(API.format(model=model), params={"key": key}, json=body, timeout=90)
        if r.status_code == 429 or r.status_code >= 500:
            wait = 20 * (attempt + 1)  # free tier has low RPM: back off
            log.warning("gemini %s, retrying in %ss", r.status_code, wait)
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    raise RuntimeError("Gemini failed after retries")


def ask_json(model: str, prompt: str) -> dict:
    text = _call(model, prompt)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(text)


def make_package(cfg: dict, trends: dict[str, list[str]], recent_topics: list[str]) -> dict:
    """One call: pick topic + write script + per-platform metadata (saves free-tier quota)."""
    n, v = cfg["niche"], cfg["video"]
    words = int(v["target_seconds"] * v["words_per_minute"] / 60)
    prompt = f"""You run a faceless short-video channel.
Niche: {n['name']} - {n['description']}
Language: {n['language']}. Never cover: {', '.join(n['avoid'])}.

Today's trending signals (JSON): {json.dumps(trends, ensure_ascii=False)}
Topics already used recently (do NOT repeat or closely paraphrase): {json.dumps(recent_topics, ensure_ascii=False)}

Task:
1. Pick the ONE trend that best fits the niche and that viewers will want explained.
   If nothing fits, pick an evergreen niche topic that is related to a trend.
2. Write an ORIGINAL voiceover script of about {words} words: strong hook in the first
   sentence, concrete facts, a clear takeaway, ends with a short call to follow.
   Only state facts you are confident are true; no made-up numbers or quotes.
   Plain spoken sentences, no emojis, no stage directions.
3. Give 4-6 short English stock-footage search terms that match the script in order.
4. Platform metadata.

Return ONLY JSON with exactly these keys:
{{
 "topic": str,
 "why_trending": str,
 "script": str,
 "footage_queries": [str],
 "youtube": {{"title": str (<=90 chars, include #Shorts), "description": str, "tags": [str]}},
 "facebook": {{"caption": str (with 3-5 hashtags at end)}},
 "tiktok": {{"caption": str (<=150 chars incl. 3-5 hashtags)}}
}}"""
    pkg = ask_json(cfg["llm"]["model"], prompt)
    for k in ("topic", "script", "footage_queries", "youtube", "facebook", "tiktok"):
        if k not in pkg:
            raise RuntimeError(f"LLM response missing '{k}'")
    log.info("topic chosen: %s", pkg["topic"])
    return pkg
