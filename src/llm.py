"""Gemini (free tier) for topic choice, script and metadata."""
import base64
import json
import re
import time

import requests

from .common import HTTP, env, log

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_working: str | None = None  # model that last answered; tried first so one slow model cannot stall a run


def _try_model(model: str, body: dict, key: str, retries: int) -> str | None:
    for attempt in range(retries):
        try:
            r = HTTP.post(API.format(model=model), params={"key": key}, json=body, timeout=90)
        except (requests.Timeout, requests.ConnectionError) as e:
            log.warning("gemini %s network error (%s), retrying", model, type(e).__name__)
            time.sleep(5)
            continue
        if r.status_code in (404, 400):
            log.warning("gemini %s unavailable (%s): %s", model, r.status_code, r.text[:200])
            return None
        if r.status_code == 429 or r.status_code >= 500:
            wait = 15 * (attempt + 1)  # free tier: overloaded/rate-limited, back off
            log.warning("gemini %s %s, retrying in %ss", model, r.status_code, wait)
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    return None


def _fallback_models(key: str, skip: str) -> list[str]:
    """Other Flash models this key can use (names change often, so ask the API)."""
    try:
        r = HTTP.get("https://generativelanguage.googleapis.com/v1beta/models",
                     params={"key": key, "pageSize": 200}, timeout=30)
        r.raise_for_status()
        names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception as e:  # noqa: BLE001
        log.warning("could not list gemini models: %s", e)
        names = []
    flash = [n for n in names if "flash" in n and n != skip
             and not any(x in n for x in ("image", "tts", "audio", "live", "embedding", "preview-tts"))]
    # prefer stable aliases, then lite variants
    flash.sort(key=lambda n: ("latest" not in n, "lite" in n, "preview" in n or "exp" in n, n))
    return (["gemini-flash-lite-latest"] if "gemini-flash-lite-latest" != skip else []) + flash[:5]


def _call(model: str, prompt: str, images: list[bytes] | None = None, temperature: float = 0.8) -> str:
    key = env("GEMINI_API_KEY")
    parts = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg",
                                                   "data": base64.b64encode(b).decode()}} for b in images or []]
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }
    global _working
    first = _working or model
    text = _try_model(first, body, key, retries=2)
    if text is not None:
        _working = first
        return text
    for alt in dict.fromkeys(m for m in [model, *_fallback_models(key, model)] if m != first):
        log.info("gemini: trying fallback model %s", alt)
        text = _try_model(alt, body, key, retries=1)
        if text is not None:
            _working = alt
            return text
    raise RuntimeError("Gemini failed on all models (overloaded or quota used up)")


def clean_hashtags(text: str) -> str:
    """'#world chess' -> '#worldchess'. Fixes multi-word hashtags in the trailing tag block."""
    m = re.search(r"(#[^\n]*)$", text.strip())
    if not m:
        return text.strip()
    head = text.strip()[: m.start()].rstrip()
    tags = []
    for raw in re.findall(r"#([^#]+)", m.group(1)):
        tag = re.sub(r"[^\w]", "", raw.strip().replace(" ", ""))
        if tag and tag.lower() not in {t.lower() for t in tags}:
            tags.append(tag)
    return (head + " " if head else "") + " ".join("#" + t for t in tags)


def ask_json(model: str, prompt: str, images: list[bytes] | None = None, temperature: float = 0.8) -> dict:
    text = _call(model, prompt, images, temperature)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    data = json.loads(text)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        data = data[0]  # smaller models sometimes wrap the object in a list
    if not isinstance(data, dict):
        raise ValueError("the model did not return a JSON object")
    return data


def make_package(cfg: dict, trends: dict[str, list[str]], recent_topics: list[str]) -> dict:
    """One call: pick topic + write script + per-platform metadata (saves free-tier quota)."""
    n, v = cfg["niche"], cfg["video"]
    words = int(v["target_seconds"] * v["words_per_minute"] / 60)
    countries = ", ".join(cfg["trends"]["google_trends_geo"])
    prompt = f"""You run "{cfg['channel']['name']}", a faceless short-video channel.
Niche: {n['name']} - {n['description']}
Audience: English speakers in {countries}. Language: {n['language']}.
Never cover: {', '.join(n['avoid'])}.

Today's trending signals (JSON). "google_trends_ranked" is sorted so terms trending in
the MOST target countries come first; each has real news headlines/snippets:
{json.dumps(trends, ensure_ascii=False)}

Topics already used recently (do NOT repeat or closely paraphrase): {json.dumps(recent_topics, ensure_ascii=False)}

Task:
1. Pick the ONE trend with the widest reach: prefer terms trending in several countries,
   with high traffic, that a general audience will want explained. It MUST have news
   context in the data above.
2. FACTS: build the script ONLY from the news headlines/snippets provided. Do not add
   numbers, names, dates or quotes that are not in them. If something is uncertain,
   say "reports say". Never present rumours as fact.
3. Script: about {words} words of ORIGINAL spoken English.
   - Sentence 1 is the HOOK (max 12 words): a surprising fact or question about the
     topic, no greeting, no "in this video".
   - Then: what happened, why people care, what it means / what happens next.
   - Keep it tight: no filler, every sentence adds a new fact.
   - End with one short line: "Follow for more trends."
   - Plain sentences, no emojis, no stage directions, no lists.
4. "hook_text": 3-6 punchy words for the on-screen title card (ALL CAPS ok).
5. "footage_queries": 4-6 short English stock-footage search terms matching the script
   in order (generic visuals - no real people's names, no logos).
6. SEO metadata (keyword-first: put the exact trending term people search near the start):
   - youtube.title: <=70 chars, trending term in the first 40 chars, curiosity, ends with " #Shorts"
   - youtube.description: 2 short sentences summarising the story with the main keywords,
     then a blank line, then "Follow for daily trend explainers." then 3-5 hashtags
   - youtube.tags: 8-12 tags, most specific first (trend term, related names/places, category)
   - facebook.caption: 1-2 sentence hook + question to drive comments + 3-5 hashtags
   - tiktok.caption: <=150 chars, hook + 3-5 hashtags (mix the trend tag with broad ones
     like #news #trending #explained)

Return ONLY JSON with exactly these keys:
{{
 "topic": str,
 "countries": [str],
 "why_trending": str,
 "hook_text": str,
 "script": str,
 "footage_queries": [str],
 "youtube": {{"title": str, "description": str, "tags": [str]}},
 "facebook": {{"caption": str}},
 "tiktok": {{"caption": str}}
}}"""
    pkg = ask_json(cfg["llm"]["model"], prompt)
    for k in ("topic", "hook_text", "script", "footage_queries", "youtube", "facebook", "tiktok"):
        if k not in pkg:
            raise RuntimeError(f"LLM response missing '{k}'")
    # Too-short scripts make 15-20s videos; ask once more to expand to the target length.
    if len(pkg["script"].split()) < words * 0.75:
        log.info("script too short (%d words), asking to expand", len(pkg["script"].split()))
        try:
            fix = ask_json(cfg["llm"]["model"], f"""Expand this short-video voiceover to about {words} words.
Keep the same first sentence (hook), keep every fact, add only context that is in these news notes:
{json.dumps(trends.get('google_trends_ranked', [])[:8], ensure_ascii=False)}
Keep the last line "Follow for more trends."
Script: {pkg['script']}
Return ONLY JSON: {{"script": str}}""")
            if len(fix.get("script", "").split()) > len(pkg["script"].split()):
                pkg["script"] = fix["script"]
        except Exception as e:  # noqa: BLE001 - keep the short script rather than fail
            log.warning("expand failed: %s", e)

    for key in ("facebook", "tiktok"):
        pkg[key]["caption"] = clean_hashtags(pkg[key]["caption"])
    pkg["youtube"]["description"] = clean_hashtags(pkg["youtube"].get("description", ""))

    title = pkg["youtube"]["title"]
    if "#shorts" not in title.lower():
        title = title[:90].rstrip() + " #Shorts"
    pkg["youtube"]["title"] = title[:100]
    log.info("topic chosen: %s (%s)", pkg["topic"], ", ".join(pkg.get("countries", [])))
    log.info("hook: %s", pkg["hook_text"])
    log.info("youtube title: %s", pkg["youtube"]["title"])
    log.info("tags: %s", pkg["youtube"].get("tags"))
    log.info("tiktok caption: %s", pkg["tiktok"]["caption"])
    return pkg
