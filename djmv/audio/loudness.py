"""Integrated loudness (LUFS) in the spirit of ITU-R BS.1770, NumPy only.

The K-weighting filter (high shelf + high-pass) is applied in the frequency domain: each 400 ms
block's power spectrum is weighted by the filter's magnitude response, which by Parseval gives the
block's K-weighted mean square without running an IIR filter sample by sample. Gating follows the
standard: 400 ms blocks with 75% overlap, an absolute gate at -70 LUFS and a relative gate 10 LU
below the ungated level. For a 997 Hz sine at full scale this reads -3.0 LUFS, as the standard says.
"""
from __future__ import annotations

from math import pi, tan

import numpy as np

SHELF_F0, SHELF_G_DB, SHELF_Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
HP_F0, HP_Q = 38.13547087602444, 0.5003270373238773


def _biquads(sr: int):
    K = tan(pi * SHELF_F0 / sr)
    Vh = 10 ** (SHELF_G_DB / 20.0)
    Vb = Vh ** 0.4996667741545416
    a0 = 1.0 + K / SHELF_Q + K * K
    b1 = [(Vh + Vb * K / SHELF_Q + K * K) / a0, 2.0 * (K * K - Vh) / a0, (Vh - Vb * K / SHELF_Q + K * K) / a0]
    a1 = [1.0, 2.0 * (K * K - 1.0) / a0, (1.0 - K / SHELF_Q + K * K) / a0]
    K = tan(pi * HP_F0 / sr)
    d = 1.0 + K / HP_Q + K * K
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, 2.0 * (K * K - 1.0) / d, (1.0 - K / HP_Q + K * K) / d]
    return (b1, a1), (b2, a2)


def k_weight_power(freqs: np.ndarray, sr: int) -> np.ndarray:
    """|H(f)|^2 of the K-weighting filter at the given frequencies."""
    z = np.exp(-1j * 2 * np.pi * freqs / sr)
    out = np.ones_like(freqs, dtype=np.float64)
    for b, a in _biquads(sr):
        num = b[0] + b[1] * z + b[2] * z * z
        den = a[0] + a[1] * z + a[2] * z * z
        out *= np.abs(num / den) ** 2
    return out


def integrated_lufs(y: np.ndarray, sr: int) -> float | None:
    """Integrated loudness of mono samples, or None for silence."""
    y = np.asarray(y, dtype=np.float64)
    block = int(round(0.4 * sr))
    step = int(round(0.1 * sr))
    if len(y) < block:
        return None
    n = 1 + (len(y) - block) // step
    fr = np.lib.stride_tricks.as_strided(y, shape=(n, block), strides=(y.strides[0] * step, y.strides[0]))
    w = k_weight_power(np.fft.rfftfreq(block, 1 / sr), sr)
    # Parseval for a real signal with rfft: sum|x|^2 = (|X0|^2 + 2*sum|Xk|^2 + |XN/2|^2) / N
    scale = np.full(len(w), 2.0)
    scale[0] = 1.0
    if block % 2 == 0:
        scale[-1] = 1.0
    z = np.empty(n)
    for i in range(0, n, 256):
        X = np.fft.rfft(fr[i:i + 256], axis=1)
        z[i:i + 256] = ((np.abs(X) ** 2) * w * scale).sum(axis=1) / (block * block)
    with np.errstate(divide="ignore"):
        lk = -0.691 + 10 * np.log10(z)
    keep = lk > -70.0
    if not keep.any():
        return None
    rel = -0.691 + 10 * np.log10(z[keep].mean()) - 10.0
    keep2 = keep & (lk > rel)
    if not keep2.any():
        return None
    return float(-0.691 + 10 * np.log10(z[keep2].mean()))


def peak_db(y: np.ndarray) -> float | None:
    p = float(np.max(np.abs(y))) if len(y) else 0.0
    return round(20 * np.log10(p), 1) if p > 0 else None
