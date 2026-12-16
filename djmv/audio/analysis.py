"""Audio analysis: BPM, musical key, energy, danceability and the heat score.

Everything here is plain NumPy so it runs in worker processes and packs
cleanly into the Windows build. The method:

* Onset strength: spectral flux over log-spaced frequency bands.
* BPM: autocorrelation of the onset strength with a tempo prior centred on
  120 BPM, refined on multiples of the beat period for sub-BPM accuracy, then
  folded into the user's BPM range.
* Pulse clarity and beat regularity: how strongly and evenly the beat stands
  out (the core of "danceability").
* Key: MikeCrate's detector (keydetect.py): harmonic-only, tuning-corrected
  chroma plus a bass chroma, matched to Krumhansl-Kessler and Temperley
  profiles, reported in musical and Camelot notation with a confidence.
* Loudness: integrated LUFS of the analysed part (loudness.py).
* Energy: loudness, onset density, brightness and bass weight.
* Heat score: the average of energy and danceability, 0-100. The app turns it
  into green, amber or red using thresholds the user can change.
"""
from __future__ import annotations

import math
import os
import time

import numpy as np

ANALYSIS_VERSION = 2
SR = 22050


def _frames(y: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    view = np.lib.stride_tricks.sliding_window_view(y, n_fft)[::hop]
    return view


def stft_mag(y: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    """Magnitude spectrogram, shape (frames, n_fft // 2 + 1)."""
    win = np.hanning(n_fft).astype(np.float32)
    fr = _frames(y, n_fft, hop)
    out = np.empty((fr.shape[0], n_fft // 2 + 1), dtype=np.float32)
    step = 1024  # limit peak memory
    for i in range(0, fr.shape[0], step):
        out[i : i + step] = np.abs(np.fft.rfft(fr[i : i + step] * win, axis=1))
    return out


def _band_matrix(n_bins: int, sr: int, n_fft: int, n_bands: int = 36, fmin: float = 30.0, fmax: float = 8000.0):
    freqs = np.arange(n_bins) * sr / n_fft
    edges = np.geomspace(fmin, min(fmax, sr / 2 - 1), n_bands + 2)
    m = np.zeros((n_bins, n_bands), dtype=np.float32)
    for b in range(n_bands):
        lo, mid, hi = edges[b], edges[b + 1], edges[b + 2]
        up = (freqs - lo) / (mid - lo)
        down = (hi - freqs) / (hi - mid)
        m[:, b] = np.maximum(0, np.minimum(up, down))
    m /= np.maximum(m.sum(axis=0, keepdims=True), 1e-9)
    return m


def percussive_salience(bands: np.ndarray) -> float:
    """Loudness-independent measure of how much the sound attacks (0..1).

    Drums and plucks give sharp rises in band energy; pads and drones barely
    change. Used to stop slow, beatless music looking rhythmic.
    """
    rise = np.maximum(0.0, np.diff(bands, axis=0)).sum(axis=1)
    level = bands.sum(axis=1)[1:] + 1e-9
    lin = float(np.mean(rise / level))
    return _clip01((lin - 0.01) / 0.05)


def onset_strength(mag: np.ndarray, sr: int, n_fft: int, bands: np.ndarray | None = None) -> np.ndarray:
    if bands is None:
        bands = mag @ _band_matrix(mag.shape[1], sr, n_fft)
    logb = np.log1p(100.0 * bands)
    flux = np.maximum(0.0, np.diff(logb, axis=0)).sum(axis=1)
    flux = np.concatenate([[0.0], flux])
    # Remove slow trends so the beat stands out.
    w = 16
    if len(flux) > w * 2:
        kernel = np.ones(w) / w
        trend = np.convolve(flux, kernel, mode="same")
        flux = np.maximum(0.0, flux - trend)
    s = flux.std()
    return (flux / s).astype(np.float32) if s > 0 else flux.astype(np.float32)


def _autocorr(x: np.ndarray) -> np.ndarray:
    x = x - x.mean()
    n = len(x)
    size = 1 << int(math.ceil(math.log2(2 * n)))
    f = np.fft.rfft(x, size)
    ac = np.fft.irfft(f * np.conj(f), size)[:n]
    if ac[0] > 0:
        ac = ac / ac[0]
    return ac


def _parabolic(ac: np.ndarray, i: int) -> float:
    if 0 < i < len(ac) - 1:
        a, b, c = ac[i - 1], ac[i], ac[i + 1]
        d = a - 2 * b + c
        if d != 0:
            return i + 0.5 * (a - c) / d
    return float(i)


def estimate_tempo(onset: np.ndarray, fps: float, bpm_min: float = 70.0, bpm_max: float = 180.0):
    """Return (bpm, confidence 0..1, pulse_clarity 0..1, beat_period_frames)."""
    ac = _autocorr(onset)
    lo_bpm, hi_bpm = 50.0, 220.0
    lags = np.arange(int(60 * fps / hi_bpm), min(len(ac) - 1, int(60 * fps / lo_bpm) + 1))
    if len(lags) < 3:
        return None, 0.0, 0.0, None
    bpms = 60.0 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 0.9) ** 2)
    # Reward periods whose double also lines up (bars of 2 and 4 beats).
    vals = ac[lags].copy()
    dbl = np.minimum(lags * 2, len(ac) - 1)
    score = (vals + 0.5 * ac[dbl]) * prior
    best = int(lags[int(np.argmax(score))])
    pulse = float(max(0.0, ac[best]))

    period = _parabolic(ac, best)
    # Refine on later multiples of the period for better precision.
    for k in (2, 4, 8, 16):
        target = period * k
        if target + 3 >= len(ac):
            break
        lo = max(1, int(target) - 2)
        hi = min(len(ac) - 2, int(target) + 3)
        j = lo + int(np.argmax(ac[lo:hi]))
        if ac[j] > 0.5 * pulse and ac[j] > 0.05:
            period = _parabolic(ac, j) / k
    bpm = 60.0 * fps / period
    while bpm < bpm_min and bpm * 2 <= bpm_max * 1.02:
        bpm *= 2
    while bpm > bpm_max and bpm / 2 >= bpm_min * 0.98:
        bpm /= 2
    sorted_scores = np.sort(score)[::-1]
    conf = float(np.clip((sorted_scores[0] - np.median(score)) / (abs(sorted_scores[0]) + 1e-9), 0, 1))
    return round(float(bpm), 2), conf, pulse, period


def beat_regularity(onset: np.ndarray, period: float | None) -> float:
    """How concentrated the onsets are on one beat phase (0 = random, 1 = metronomic)."""
    if not period or period < 2:
        return 0.0
    n_bins = max(4, int(round(period)))
    phase = (np.arange(len(onset)) % period) / period
    hist = np.bincount((phase * n_bins).astype(int) % n_bins, weights=onset, minlength=n_bins)
    if hist.sum() <= 0:
        return 0.0
    hist = hist / hist.sum()
    peak = hist.max()
    return float(np.clip((peak - 1.0 / n_bins) / (1.0 - 1.0 / n_bins) * 3.0, 0, 1))


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def _tempo_fit(bpm: float | None) -> float:
    if not bpm:
        return 0.0

    def f(b):
        return math.exp(-0.5 * ((b - 124.0) / 30.0) ** 2)

    return max(f(bpm), 0.8 * f(bpm / 2), 0.8 * f(bpm * 2))


def analyse_samples(y: np.ndarray, sr: int = SR, bpm_min: float = 70.0, bpm_max: float = 180.0) -> dict:
    """Analyse mono samples and return the feature dict stored in the database."""
    y = np.asarray(y, dtype=np.float32)
    if len(y) < sr * 2:
        raise ValueError("Audio too short to analyse")
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    if peak < 1e-4:
        raise ValueError("Audio is silent")

    n_fft, hop = 1024, 256
    fps = sr / hop
    mag = stft_mag(y, n_fft, hop)

    # Loudness from frame RMS.
    fr = _frames(y, n_fft, hop)
    rms = np.sqrt(np.mean(fr.astype(np.float32) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    loud_p90 = float(np.percentile(db, 90))
    loud_mean = float(20 * np.log10(np.sqrt(np.mean(y**2)) + 1e-9))

    bands = mag @ _band_matrix(mag.shape[1], sr, n_fft)
    salience = percussive_salience(bands)
    onset = onset_strength(mag, sr, n_fft, bands)
    bpm, bpm_conf, pulse, period = estimate_tempo(onset, fps, bpm_min, bpm_max)
    # Beatless music has no meaningful pulse, whatever the autocorrelation says.
    pulse *= salience
    bpm_conf *= salience
    regular = beat_regularity(onset, period) * salience
    if salience < 0.15:
        bpm = None  # no beat to count

    # Onset density: peaks that stand out.
    thr = onset.mean() + onset.std()
    peaks = (onset[1:-1] > thr) & (onset[1:-1] >= onset[:-2]) & (onset[1:-1] > onset[2:])
    onset_rate = float(peaks.sum() / (len(onset) / fps)) * salience

    power = mag.astype(np.float64) ** 2
    freqs = np.arange(mag.shape[1]) * sr / n_fft
    total = power.sum(axis=1) + 1e-12
    centroid = float(np.mean((power * freqs).sum(axis=1) / total))
    bass_ratio = float(power[:, freqs < 150].sum() / total.sum())

    from .keydetect import detect as detect_key
    from .loudness import integrated_lufs, peak_db

    kr = detect_key(y, sr)
    if kr is not None:
        key, camelot, key_conf = kr.short, kr.camelot, kr.confidence
        candidates = ", ".join(f"{name} {score:.2f}" for score, name in kr.candidates)
        tuning = round(kr.tuning_cents, 1)
    else:
        key, camelot, key_conf, candidates, tuning = None, None, 0.0, None, None
    lufs = integrated_lufs(y, sr)

    loud_n = _clip01((loud_p90 + 28.0) / 20.0)
    onset_n = _clip01((onset_rate - 1.0) / 5.0)
    bright_n = _clip01((centroid - 800.0) / 2700.0)
    bass_n = _clip01((bass_ratio - 0.05) / 0.35)
    pulse_n = _clip01((pulse - 0.05) / 0.45)
    tempo_n = _tempo_fit(bpm) * salience

    energy = 100.0 * (0.45 * loud_n + 0.25 * onset_n + 0.15 * bright_n + 0.15 * bass_n)
    dance = 100.0 * (0.35 * pulse_n + 0.20 * regular + 0.20 * tempo_n + 0.15 * bass_n + 0.10 * loud_n)
    heat = 0.5 * energy + 0.5 * dance

    return {
        "bpm": bpm,
        "bpm_confidence": round(bpm_conf, 3),
        "key": key,
        "camelot": camelot,
        "key_confidence": round(key_conf, 3),
        "energy": round(energy, 1),
        "danceability": round(dance, 1),
        "heat_score": round(heat, 1),
        "loudness_db": round(loud_mean, 1),
        "bass_ratio": round(bass_ratio, 3),
        "brightness": round(centroid, 0),
        "pulse_clarity": round(pulse, 3),
        "onset_rate": round(onset_rate, 2),
        "lufs": round(lufs, 1) if lufs is not None else None,
        "peak_db": peak_db(y),
        "key_candidates": candidates,
        "tuning_cents": tuning,
        "error": None,
    }


def analyse_file(path: str, seconds: float = 90.0, bpm_min: float = 70.0, bpm_max: float = 180.0) -> dict:
    """Decode and analyse one file. Never raises: errors come back in the dict.

    Top-level function so it can run in a worker process.
    """
    from .decode import load_segment

    out: dict = {"version": ANALYSIS_VERSION, "analysed_at": time.time()}
    try:
        st = os.stat(path)
        out["size"], out["mtime"] = st.st_size, round(st.st_mtime, 3)
    except OSError as e:
        out["error"] = f"File not found: {e}"
        return out
    try:
        y, _duration = load_segment(path, SR, seconds)
        out.update(analyse_samples(y, SR, bpm_min, bpm_max))
    except Exception as e:
        out["error"] = str(e)[:400] or type(e).__name__
    return out
