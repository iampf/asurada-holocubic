"""Lightweight voice effects: pitch shift down + subtle mechanical colour.

Pure numpy, operates on float32 mono audio in [-1, 1]. Designed to keep
Mandarin intelligibility: modest pitch drop, gentle ring-mod/comb blend,
soft clipping. All amounts are tunable; 0 disables each effect.
"""
from __future__ import annotations

import numpy as np


def _wsola(x: np.ndarray, factor: float) -> np.ndarray:
    """Time-scale by `factor` (>1 longer) without changing pitch (WSOLA)."""
    if abs(factor - 1.0) < 1e-3 or len(x) < 2048:
        return x
    win = 1024
    hop_out = 256
    hop_in = hop_out / factor
    window = np.hanning(win).astype(np.float32)
    out_len = int(len(x) * factor) + win
    out = np.zeros(out_len, dtype=np.float32)
    norm = np.zeros(out_len, dtype=np.float32)
    tol = 256
    pos_in = 0.0
    pos_out = 0
    prev_end = None
    while pos_out + win < out_len:
        center = int(round(pos_in))
        start = center
        if prev_end is not None and center > tol:
            # search best overlap match near expected position
            lo = max(0, center - tol)
            hi = min(len(x) - win, center + tol)
            if hi > lo:
                ref = prev_end[:hop_out]
                best, best_err = lo, None
                for cand in range(lo, hi, 16):
                    seg = x[cand:cand + hop_out]
                    err = float(np.mean((seg - ref) ** 2))
                    if best_err is None or err < best_err:
                        best, best_err = cand, err
                start = best
        if start + win > len(x):
            break
        seg = x[start:start + win] * window
        out[pos_out:pos_out + win] += seg
        norm[pos_out:pos_out + win] += window
        prev_end = x[start + hop_out:start + hop_out + hop_out]
        pos_in += hop_in
        pos_out += hop_out
    nz = norm > 1e-6
    out[nz] /= norm[nz]
    return out[:int(len(x) * factor)]


def pitch_shift(x: np.ndarray, semitones: float) -> np.ndarray:
    """Shift pitch by semitones (negative = deeper), keeping duration."""
    if abs(semitones) < 0.01 or len(x) < 2048:
        return x
    ratio = 2.0 ** (semitones / 12.0)          # <1 for deeper
    # Resample: reading slower lowers pitch and lengthens; then WSOLA back.
    n_new = int(len(x) / ratio)
    idx = np.linspace(0, len(x) - 1, n_new)
    stretched = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
    return _wsola(stretched, ratio)


def robotize(x: np.ndarray, rate: int, strength: float) -> np.ndarray:
    """Subtle mechanical colour. strength 0..1 (0.5 = default Asurada)."""
    s = float(np.clip(strength, 0.0, 1.0))
    if s <= 0.01 or len(x) == 0:
        return x
    t = np.arange(len(x), dtype=np.float32) / rate
    # Ring modulation at low freq, lightly blended (metallic edge).
    ring = x * np.sin(2 * np.pi * 55.0 * t).astype(np.float32)
    y = (1 - 0.22 * s) * x + 0.22 * s * ring
    # Short comb delay (~7 ms) for a hollow/metallic resonance.
    delay = max(1, int(rate * 0.007))
    comb = np.zeros_like(y)
    comb[delay:] = y[:-delay]
    y = y + 0.28 * s * comb
    # Gentle soft-clip for a driven, synthetic feel.
    drive = 1.0 + 0.9 * s
    y = np.tanh(drive * y) / np.tanh(drive)
    # Slight presence lift via one-pole high-pass blend.
    hp = np.empty_like(y)
    prev_x, prev_y = 0.0, 0.0
    alpha = 0.92
    for i, v in enumerate(y):
        prev_y = alpha * (prev_y + v - prev_x)
        hp[i] = prev_y
        prev_x = v
    y = y + 0.18 * s * hp
    peak = np.max(np.abs(y)) or 1.0
    if peak > 0.98:
        y = y * (0.98 / peak)
    return y.astype(np.float32)


def cockpit_echo(x: np.ndarray, rate: int, amount: float) -> np.ndarray:
    """Short multi-tap echo: enclosed-cockpit / speaker resonance.

    amount 0..1; ~0.2 gives the slight electronic spaciousness of a
    vehicle navigation voice without smearing articulation.
    """
    a = float(np.clip(amount, 0.0, 1.0))
    if a <= 0.01 or len(x) == 0:
        return x
    y = x.copy()
    for delay_s, gain in ((0.09, 0.35), (0.17, 0.18), (0.26, 0.08)):
        d = max(1, int(rate * delay_s))
        tap = np.zeros_like(x)
        tap[d:] = x[:-d]
        y = y + a * gain * tap
    peak = np.max(np.abs(y)) or 1.0
    if peak > 0.98:
        y = y * (0.98 / peak)
    return y.astype(np.float32)


def apply_voice_fx(pcm_s16: bytes, rate: int, semitones: float,
                   robot: float, speed: float = 1.0,
                   echo: float = 0.0) -> bytes:
    """Apply pitch/robot/speed/echo effects to s16le PCM.

    speed <1 = slower, measured delivery (0.92 ≈ calm navigation voice).
    """
    if (abs(semitones) < 0.01 and robot <= 0.01
            and abs(speed - 1.0) < 0.01 and echo <= 0.01):
        return pcm_s16
    x = np.frombuffer(pcm_s16, dtype=np.int16).astype(np.float32) / 32768.0
    x = pitch_shift(x, semitones)
    if abs(speed - 1.0) >= 0.01:
        x = _wsola(x, 1.0 / max(0.5, min(1.5, speed)))
    x = robotize(x, rate, robot)
    x = cockpit_echo(x, rate, echo)
    return (np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()
