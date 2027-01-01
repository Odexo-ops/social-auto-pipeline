"""Free offline text-to-speech.

Kokoro (open-source, Apache-2.0) sounds far more natural than Piper, which matters
for retention. Piper is kept as a fallback. Both return per-word timings so the
renderer can highlight each word as it is spoken."""
import re
import wave
from pathlib import Path

import numpy as np

from .common import ROOT, log

VOICES = ROOT / "voices"


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in (s.strip() for s in parts) if p]


def _word_timings(sentence: str, start: float, dur: float) -> list[tuple[str, float, float]]:
    """Spread a sentence's audio over its words by length (+ a little for pauses at commas)."""
    words = sentence.split()
    weights = [len(re.sub(r"\W", "", w)) + 1.5 + (2.0 if w[-1:] in ",;:" else 0.0) for w in words]
    total = sum(weights) or 1.0
    t, out = start, []
    for w, wt in zip(words, weights):
        d = dur * wt / total
        out.append((w, t, t + d))
        t += d
    return out


def _write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _kokoro(text: str, cfg: dict, out_wav: Path):
    from kokoro_onnx import Kokoro

    k = Kokoro(str(VOICES / "kokoro-v1.0.onnx"), str(VOICES / "voices-v1.0.bin"))
    voice = cfg.get("voice", "af_heart")
    lang = "en-gb" if voice.startswith("b") else "en-us"  # bf_/bm_ are British voices
    gap = 0.12
    chunks, timings, t, sr = [], [], 0.0, 24000
    for s in _sentences(text):
        audio, sr = k.create(s, voice=voice, speed=cfg.get("speed", 1.08), lang=lang)
        # trim leading/trailing near-silence so captions line up with speech
        idx = np.where(np.abs(audio) > 0.01)[0]
        if len(idx):
            audio = audio[max(0, idx[0] - int(0.03 * sr)): idx[-1] + int(0.05 * sr)]
        dur = len(audio) / sr
        timings += _word_timings(s, t, dur)
        chunks += [audio, np.zeros(int(gap * sr), dtype=audio.dtype)]
        t += dur + gap
    _write_wav(out_wav, np.concatenate(chunks), sr)
    return timings


def _piper(text: str, cfg: dict, out_wav: Path):
    from piper_tts import PiperVoice

    voice = PiperVoice.load(str(VOICES / f"{cfg.get('piper_voice', 'en_US-lessac-medium')}.onnx"))
    with wave.open(str(out_wav), "wb") as wf:
        voice.synthesize_wav(text, wf)
    with wave.open(str(out_wav), "rb") as wf:
        total = wf.getnframes() / wf.getframerate()
    # no per-sentence durations from Piper: spread over the whole clip
    return _word_timings(text, 0.0, total)


def _trim(audio: np.ndarray, sr: int) -> np.ndarray:
    idx = np.where(np.abs(audio) > 0.01)[0]
    return audio[max(0, idx[0] - int(0.03 * sr)): idx[-1] + int(0.05 * sr)] if len(idx) else audio


def synthesize_parts(parts: list[tuple[str, float]], cfg: dict, out_wav: Path) -> tuple[list[dict], float]:
    """Voice several texts into one wav. Each part is (text, silence_before_seconds); empty text = silence only.

    Returns one {"start", "end", "words": [(word, start, end)]} per part and the total length."""
    engine = cfg.get("engine", "kokoro")
    kok = None
    if engine == "kokoro" and (VOICES / "kokoro-v1.0.onnx").exists():
        try:
            from kokoro_onnx import Kokoro
            kok = Kokoro(str(VOICES / "kokoro-v1.0.onnx"), str(VOICES / "voices-v1.0.bin"))
        except Exception as e:  # noqa: BLE001
            log.warning("tts: kokoro unavailable (%s), using piper", e)
    piper = None
    if kok is None:
        from piper_tts import PiperVoice
        piper = PiperVoice.load(str(VOICES / f"{cfg.get('piper_voice', 'en_US-lessac-medium')}.onnx"))
    voice = cfg.get("voice", "af_heart")
    lang = "en-gb" if voice.startswith("b") else "en-us"
    sr = 24000 if kok else piper.config.sample_rate
    gap = 0.14

    def speak(sentence: str) -> np.ndarray:
        if kok:
            audio, _ = kok.create(sentence, voice=voice, speed=cfg.get("speed", 1.08), lang=lang)
            return _trim(audio.astype(np.float32), sr)
        pcm = b"".join(c.audio_int16_bytes for c in piper.synthesize(sentence))
        return _trim(np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32767, sr)

    chunks, out, t = [], [], 0.0
    for text, before in parts:
        if before > 0:
            chunks.append(np.zeros(int(before * sr), dtype=np.float32))
            t += int(before * sr) / sr
        start, words = t, []
        for i, s in enumerate(_sentences(text)):
            if i:
                chunks.append(np.zeros(int(gap * sr), dtype=np.float32))
                t += int(gap * sr) / sr
            audio = speak(s)
            dur = len(audio) / sr
            words += _word_timings(s, t, dur)
            chunks.append(audio)
            t += dur
        out.append({"start": start, "end": t, "words": words})
    chunks.append(np.zeros(int(0.2 * sr), dtype=np.float32))
    _write_wav(out_wav, np.concatenate(chunks), sr)
    log.info("tts: %s, %d parts, %.1fs", "kokoro" if kok else "piper", len(parts), t)
    return out, t + 0.2


def synthesize(text: str, cfg: dict, out_wav: Path) -> list[tuple[str, float, float]]:
    engine = cfg.get("engine", "kokoro")
    if engine == "kokoro" and (VOICES / "kokoro-v1.0.onnx").exists():
        try:
            timings = _kokoro(text, cfg, out_wav)
            log.info("tts: kokoro voice=%s, %d words", cfg.get("voice"), len(timings))
            return timings
        except Exception as e:  # noqa: BLE001 - fall back rather than lose the run
            log.warning("tts: kokoro failed (%s), falling back to piper", e)
    timings = _piper(text, cfg, out_wav)
    log.info("tts: piper, %d words", len(timings))
    return timings
