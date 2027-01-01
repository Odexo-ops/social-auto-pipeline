"""Background music and sound effects, generated here so there is nothing to license.

Each video gets its own key, tempo and chord progression (from a seed), so videos do not all sound the same.
The music ducks under the voice and comes up in the pauses (chapter cards, intro, outro)."""
import wave
from pathlib import Path

import numpy as np

from .common import log

PROGRESSIONS = [  # (semitones from the key's root, minor chord?)
    [(0, False), (7, False), (9, True), (5, False)],    # I V vi IV
    [(9, True), (5, False), (0, False), (7, False)],    # vi IV I V
    [(0, False), (9, True), (5, False), (7, False)],    # I vi IV V
    [(0, True), (8, False), (3, False), (10, False)],   # i VI III VII
    [(5, False), (7, False), (9, True), (0, False)],    # IV V vi I
]
KEYS = [57, 60, 62, 55, 53, 58]  # MIDI roots: A3 C4 D4 G3 F3 Bb3


def _hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _read(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        sr, n = wf.getframerate(), wf.getnframes()
        data = np.frombuffer(wf.readframes(n), dtype=np.int16).astype(np.float32) / 32767
    return data, sr


def _write(path: Path, data: np.ndarray, sr: int) -> None:
    pcm = (np.clip(data, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _add(buf: np.ndarray, start: float, sig: np.ndarray, sr: int) -> None:
    i = int(start * sr)
    if i >= len(buf) or i < 0:
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[: j - i]


def _tone(freq: float, dur: float, sr: int, harmonics=(1.0, 0.3, 0.12), detune=0.0) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    out = np.zeros_like(t)
    for k, a in enumerate(harmonics, 1):
        out += a * np.sin(2 * np.pi * freq * k * (1 + detune) * t)
    return out


def _lowpass(x: np.ndarray, alpha: np.ndarray | float) -> np.ndarray:
    y, prev = np.empty_like(x), 0.0
    a = np.broadcast_to(alpha, x.shape)
    for i in range(len(x)):
        prev += a[i] * (x[i] - prev)
        y[i] = prev
    return y


def whoosh(sr: int, dur: float = 0.7, rng=None) -> np.ndarray:
    rng = rng or np.random.default_rng(1)
    n = int(dur * sr)
    x = np.linspace(0, 1, n)
    noise = rng.standard_normal(n)
    sweep = 0.02 + 0.35 * np.sin(np.pi * x) ** 2          # filter opens then closes
    env = np.sin(np.pi * x) ** 1.5
    return _lowpass(noise, sweep) * env * 0.9


def impact(sr: int) -> np.ndarray:
    n = int(0.9 * sr)
    t = np.arange(n) / sr
    f = 40 + 70 * np.exp(-t * 9)
    return np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 4.5) * 0.9


def pop(sr: int) -> np.ndarray:
    t = np.arange(int(0.25 * sr)) / sr
    return (np.sin(2 * np.pi * 880 * t) + 0.5 * np.sin(2 * np.pi * 1320 * t)) * np.exp(-t * 22) * 0.5


def music(total: float, sr: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    prog = PROGRESSIONS[seed % len(PROGRESSIONS)]
    root = KEYS[(seed // len(PROGRESSIONS)) % len(KEYS)]
    bpm = 92 + (seed * 7) % 20
    beat = 60 / bpm
    bar = 4 * beat
    buf = np.zeros(int((total + 2) * sr), dtype=np.float64)
    nbars = int(total / bar) + 2
    hat = np.diff(rng.standard_normal(int(0.05 * sr) + 1)) * np.exp(-np.arange(int(0.05 * sr)) / sr * 90)
    arp_pattern = [0, 1, 2, 1, 0, 2, 1, 2]
    for b in range(nbars):
        off, minor = prog[b % len(prog)]
        r = root + off
        chord = [r, r + (3 if minor else 4), r + 7]
        t0 = b * bar
        section = (b // 8) % 4          # every 8 bars the arrangement changes a little
        # pad: soft, long, slightly detuned
        env = np.minimum(1, np.arange(int(bar * sr)) / (0.35 * sr)) * np.minimum(1, (bar * sr - np.arange(int(bar * sr))) / (0.2 * sr))
        for m in chord:
            for d in (-0.003, 0.003):
                _add(buf, t0, _tone(_hz(m), bar, sr, (1.0, 0.25, 0.08), d) * env * 0.045, sr)
        # bass
        for k, beat_at in enumerate((0, 1.5, 2, 3.5) if section % 2 else (0, 2)):
            n = int(beat * 1.2 * sr)
            tt = np.arange(n) / sr
            sig = _tone(_hz(r - 24), beat * 1.2, sr, (1.0, 0.5, 0.2)) * np.exp(-tt * 3.2) * 0.16
            _add(buf, t0 + beat_at * beat, sig, sr)
        # plucked arpeggio in 8ths (left out in one section for variety)
        if section != 2:
            for k in range(8):
                m = chord[arp_pattern[k]] + 12
                tt = np.arange(int(0.35 * sr)) / sr
                _add(buf, t0 + k * beat / 2, _tone(_hz(m), 0.35, sr, (1.0, 0.35)) * np.exp(-tt * 11) * 0.05, sr)
        # kick and hats
        for k in range(4):
            if k % 2 == 0:
                tt = np.arange(int(0.3 * sr)) / sr
                kick = np.sin(2 * np.pi * np.cumsum(50 + 90 * np.exp(-tt * 30)) / sr) * np.exp(-tt * 12) * 0.22
                _add(buf, t0 + k * beat, kick, sr)
            _add(buf, t0 + (k + 0.5) * beat, hat * 0.05, sr)
    fade = int(2 * sr)
    buf[:fade] *= np.linspace(0, 1, fade)
    end = int(total * sr)
    buf[max(0, end - fade):end] *= np.linspace(1, 0, min(fade, end))
    buf[end:] = 0
    log.info("music: key %d, %d bpm, progression %d", root, bpm, seed % len(PROGRESSIONS))
    return buf[: int(total * sr)]


def mix(voice_wav: Path, out_wav: Path, events: list[tuple[float, str]], seed: int) -> Path:
    """Voice + ducked music + sound effects at the given (time, kind) events: whoosh, big, pop."""
    voice, sr = _read(voice_wav)
    total = len(voice) / sr
    bed = music(total, sr, seed)
    # duck under the voice: smoothed voice envelope
    win = int(0.25 * sr)
    env = np.convolve(np.abs(voice), np.ones(win) / win, mode="same")
    env = np.clip(env / (np.percentile(env[env > 1e-4], 90) if np.any(env > 1e-4) else 1), 0, 1)
    env = np.convolve(env, np.ones(win) / win, mode="same")
    gain = 0.55 - 0.42 * env          # ~-5 dB in pauses, ~-18 dB under speech
    out = voice.astype(np.float64) + bed * gain
    rng = np.random.default_rng(seed)
    w_small, w_big, hit, p = whoosh(sr, 0.55, rng) * 0.22, whoosh(sr, 1.0, rng) * 0.4, impact(sr) * 0.35, pop(sr) * 0.3
    for t, kind in events:
        if kind == "whoosh":
            _add(out, t - 0.25, w_small, sr)
        elif kind == "big":
            _add(out, t - 0.5, w_big, sr)
            _add(out, t + 0.35, hit, sr)
        elif kind == "pop":
            _add(out, t, p, sr)
    peak = np.max(np.abs(out)) or 1
    _write(out_wav, out / max(1.0, peak / 0.95), sr)
    return out_wav
