"""Pure-NumPy audio DSP effects: pitch shift, radio bandpass + saturation, normalization, and fades."""

from __future__ import annotations

import numpy as np


def fx_options(e: dict) -> dict:
    """Normalized FX dictionary from a sound edit."""
    return {
        "pitch": float(e.get("pitch") or 0.0),
        "radio": bool(e.get("radio", False)),
        "normalize": bool(e.get("normalize", False)),
        "fade_in": float(e.get("fade_in") or 0.0),
        "fade_out": float(e.get("fade_out") or 0.0),
    }


def has_fx(e: dict) -> bool:
    o = fx_options(e)
    return abs(o["pitch"]) > 1e-3 or o["radio"] or o["normalize"] or o["fade_in"] > 1e-3 or o["fade_out"] > 1e-3


def _pitch_shift(v: np.ndarray, semitones: float) -> np.ndarray:
    if abs(semitones) <= 1e-3 or len(v) < 4:
        return v
    factor = 2.0 ** (semitones / 12.0)
    n_out = max(4, int(round(len(v) / factor)))
    src_x = np.linspace(0.0, len(v) - 1, n_out)
    out = np.empty((n_out, v.shape[1]), dtype=np.float64)
    xi = np.arange(len(v), dtype=np.float64)
    for ch in range(v.shape[1]):
        out[:, ch] = np.interp(src_x, xi, v[:, ch])
    return out


def _radio_filter(v: np.ndarray, rate: int) -> np.ndarray:
    if len(v) < 8:
        return v
    freqs = np.fft.rfftfreq(len(v), d=1.0 / max(1, rate))
    mask = ((freqs >= 300.0) & (freqs <= 3400.0)).astype(np.float64)

    lo = (freqs >= 180.0) & (freqs < 300.0)
    hi = (freqs > 3400.0) & (freqs <= 4200.0)
    if lo.any():
        mask[lo] = 0.5 * (1.0 - np.cos(np.pi * (freqs[lo] - 180.0) / 120.0))
    if hi.any():
        mask[hi] = 0.5 * (1.0 + np.cos(np.pi * (freqs[hi] - 3400.0) / 800.0))
    out = np.empty_like(v)
    for ch in range(v.shape[1]):
        spec = np.fft.rfft(v[:, ch])
        filt = np.fft.irfft(spec * mask, n=len(v))

        peak = max(1.0, float(np.abs(filt).max()))
        out[:, ch] = np.tanh((filt / peak) * 1.8) * peak * 0.85
    return out


def process(
    samples: np.ndarray,
    rate: int,
    pitch: float = 0.0,
    radio: bool = False,
    normalize: bool = False,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    peak_scale: float = 32767.0,
) -> np.ndarray:
    """Apply DSP chain to `(N, C)` float64 samples."""
    v = np.asarray(samples, dtype=np.float64)
    if abs(pitch) > 1e-3:
        v = _pitch_shift(v, pitch)
    if radio:
        v = _radio_filter(v, rate)
    if normalize and len(v):
        mx = float(np.abs(v).max())
        if mx > 1e-6:
            v = v * (0.891 * peak_scale / mx)
    if fade_in > 1e-3 and len(v) > 2:
        n = min(len(v), max(1, int(round(fade_in * rate))))
        v[:n] *= 0.5 * (1.0 - np.cos(np.pi * np.arange(n) / n))[:, None]
    if fade_out > 1e-3 and len(v) > 2:
        n = min(len(v), max(1, int(round(fade_out * rate))))
        v[-n:] *= 0.5 * (1.0 + np.cos(np.pi * np.arange(n) / n))[:, None]
    return v
