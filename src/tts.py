"""Free offline text-to-speech with Piper."""
import wave
from pathlib import Path

from piper_tts import PiperVoice

from .common import ROOT, log


def synthesize(text: str, voice_name: str, out_wav: Path) -> Path:
    model = ROOT / "voices" / f"{voice_name}.onnx"
    if not model.exists():
        raise RuntimeError(f"Voice model not found: {model} (the workflow downloads it)")
    voice = PiperVoice.load(str(model))
    with wave.open(str(out_wav), "wb") as wf:
        voice.synthesize_wav(text, wf)
    log.info("tts: wrote %s", out_wav)
    return out_wav
