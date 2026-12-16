"""Musical key detection, ported from MikeCrate's detector and made NumPy-only.

Steps: resample to 11025 Hz, magnitude spectrogram, keep the harmonic part (median-filter HPSS, so
drums don't smear the pitch picture), estimate the tuning offset from the strongest spectral peaks,
fold 60-2100 Hz into 12 pitch classes (per-frame normalised), add a bass chroma (38-200 Hz) at a
quarter weight because the bass usually spells the tonic, then correlate with the 24 rotations of the
Krumhansl-Kessler and Temperley key profiles (averaged). Confidence combines the gap to the runner-up
key with how well the best key fits.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

SR = 11025
N_FFT = 4096
HOP = 1024

NAMES_MAJOR = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
NAMES_MINOR = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]

KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TP_MAJOR = np.array([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400])
TP_MINOR = np.array([0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330])

# (pitch class) -> Camelot number
CAMELOT_MINOR = {8: 1, 3: 2, 10: 3, 5: 4, 0: 5, 7: 6, 2: 7, 9: 8, 4: 9, 11: 10, 6: 11, 1: 12}
CAMELOT_MAJOR = {11: 1, 6: 2, 1: 3, 8: 4, 3: 5, 10: 6, 5: 7, 0: 8, 7: 9, 2: 10, 9: 11, 4: 12}


def key_short(tonic: int, mode: str) -> str:
    """"Am", "F#m", "Eb" (the form ID3 TKEY and most DJ software use)."""
    return (NAMES_MAJOR if mode == "major" else NAMES_MINOR)[tonic % 12] + ("m" if mode == "minor" else "")


def key_long(tonic: int, mode: str) -> str:
    return f"{(NAMES_MAJOR if mode == 'major' else NAMES_MINOR)[tonic % 12]} {mode}"


def camelot(tonic: int, mode: str) -> str:
    table = CAMELOT_MAJOR if mode == "major" else CAMELOT_MINOR
    return f"{table[tonic % 12]}{'B' if mode == 'major' else 'A'}"


def parse_key(text: str | None) -> tuple[int, str] | None:
    """"A minor", "Am", "F#m", "Bb", "8A", "1m" (Open Key) -> (pitch class, mode)."""
    s = (text or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{1,2})\s*([ABab])", s)
    if m:
        n, letter = int(m.group(1)), m.group(2).upper()
        table = CAMELOT_MINOR if letter == "A" else CAMELOT_MAJOR
        for pc, code in table.items():
            if code == n:
                return pc, ("minor" if letter == "A" else "major")
        return None
    m = re.fullmatch(r"(\d{1,2})\s*([mdMD])", s)       # Open Key (Traktor): 1d = C major, 1m = A minor
    if m:
        n, letter = int(m.group(1)), m.group(2).lower()
        if not 1 <= n <= 12:
            return None
        cam = (n + 6) % 12 + 1
        return parse_key(f"{cam}{'B' if letter == 'd' else 'A'}")
    m = re.fullmatch(r"([A-Ga-g])\s*([#b♯♭]?)\s*(m|min|minor|maj|major|M)?", s)
    if not m:
        return None
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m.group(1).upper()]
    acc = {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(m.group(2), 0)
    q = m.group(3) or ""
    mode = "minor" if q in ("m", "min", "minor") else "major"
    return (base + acc) % 12, mode


@dataclass
class KeyResult:
    tonic: int
    mode: str
    confidence: float
    tuning_cents: float = 0.0
    candidates: list = field(default_factory=list)   # [(score, "Am"), ...] best first

    @property
    def short(self) -> str:
        return key_short(self.tonic, self.mode)

    @property
    def camelot(self) -> str:
        return camelot(self.tonic, self.mode)


# ---------------------------------------------------------------- DSP helpers (NumPy only)

def _resample(y: np.ndarray, sr: int, target: int) -> np.ndarray:
    if sr == target or len(y) == 0:
        return np.asarray(y, dtype=np.float32)
    if sr > target:
        # Windowed-sinc low-pass before decimating, so high partials don't alias into the chroma.
        cutoff = 0.45 * target / sr
        taps = 63
        n = np.arange(taps) - (taps - 1) / 2
        h = np.sinc(2 * cutoff * n) * np.hamming(taps)
        h /= h.sum()
        y = np.convolve(y, h.astype(np.float32), mode="same")
    n_out = int(round(len(y) * target / sr))
    x_old = np.arange(len(y), dtype=np.float64) / sr
    x_new = np.arange(n_out, dtype=np.float64) / target
    return np.interp(x_new, x_old, y).astype(np.float32)


def _stft_mag(y: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    pad = n_fft // 2
    y = np.pad(np.asarray(y, dtype=np.float32), (pad, pad))
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    n = 1 + (len(y) - n_fft) // hop
    fr = np.lib.stride_tricks.as_strided(y, shape=(n, n_fft), strides=(y.strides[0] * hop, y.strides[0]))
    win = np.hanning(n_fft).astype(np.float32)
    out = np.empty((n, n_fft // 2 + 1), dtype=np.float32)
    for i in range(0, n, 512):
        out[i:i + 512] = np.abs(np.fft.rfft(fr[i:i + 512] * win, axis=1))
    return out


def _median_axis(M: np.ndarray, size: int, axis: int) -> np.ndarray:
    """Running median along one axis with edge padding ("nearest"), in chunks to bound memory."""
    size = max(1, int(size) | 1)
    if size == 1 or M.shape[axis] < 2:
        return M
    half = size // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (half, half)
    P = np.pad(M, pad, mode="edge")
    out = np.empty_like(M)
    rows = M.shape[0]
    step = max(1, 2_000_000 // max(1, M.shape[1] * size))
    for i in range(0, rows, step):
        if axis == 0:
            block = P[i:i + step + 2 * half]
            win = np.lib.stride_tricks.sliding_window_view(block, size, axis=0)
        else:
            block = P[i:i + step]
            win = np.lib.stride_tricks.sliding_window_view(block, size, axis=1)
        out[i:i + step] = np.median(win, axis=-1)[: min(step, rows - i)]
    return out


def harmonic(M: np.ndarray, t: int = 17, f: int = 17) -> np.ndarray:
    """Harmonic part of a magnitude spectrogram (median-filter HPSS with a soft mask)."""
    if M.shape[0] < 3:
        return M
    H = _median_axis(M, min(t, M.shape[0] | 1), axis=0)
    P = _median_axis(M, f, axis=1)
    mask = H * H / np.maximum(H * H + P * P, 1e-12)
    return M * mask


def _fold(M: np.ndarray, f: np.ndarray, tuning: float) -> np.ndarray:
    midi = 69 + 12 * np.log2(f / 440.0) - tuning
    nearest = np.round(midi)
    wgt = np.clip(1.0 - np.abs(midi - nearest) / 0.5, 0, 1) ** 2
    pcs = (nearest % 12).astype(int)
    Mw = np.sqrt(M) * wgt
    out = np.zeros((M.shape[0], 12))
    for k in range(12):
        sel = pcs == k
        if sel.any():
            out[:, k] = Mw[:, sel].sum(axis=1)
    return out


def _tuning(spec: np.ndarray, f: np.ndarray) -> float:
    pk = (spec[1:-1] > spec[:-2]) & (spec[1:-1] > spec[2:]) & (f[1:-1] > 200)
    idx = np.where(pk)[0] + 1
    if len(idx) < 5:
        return 0.0
    top = idx[np.argsort(spec[idx])[-60:]]
    a, b, c = spec[top - 1], spec[top], spec[top + 1]
    d = a - 2 * b + c
    off = np.where(d != 0, 0.5 * (a - c) / np.where(d == 0, 1, d), 0.0)
    ff = f[top] + off * (f[1] - f[0])
    mm = 69 + 12 * np.log2(np.maximum(ff, 1) / 440.0)
    ang = 2 * np.pi * (mm - np.round(mm))
    return float(np.angle(np.sum(spec[top] * np.exp(1j * ang))) / (2 * np.pi))


def _bass_chroma(x11k: np.ndarray, tuning: float) -> np.ndarray:
    xb = _resample(x11k, SR, 2205)
    n_fft, hop = 2048, 512
    S = _stft_mag(xb, n_fft, hop)
    freqs = np.fft.rfftfreq(n_fft, 1 / 2205)
    m = (freqs >= 38) & (freqs <= 200)
    M = harmonic(S[:, m], t=5, f=9)
    fc = _fold(M, freqs[m], tuning)
    norm = fc.max(axis=1, keepdims=True)
    if norm.max() <= 0:
        return np.zeros(12)
    fc = np.divide(fc, norm, out=np.zeros_like(fc), where=norm > norm.max() * 1e-2)
    return fc.sum(axis=0)


def chroma(y: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray, float]:
    """(treble chroma, bass chroma, tuning offset in semitones)."""
    x = _resample(np.asarray(y, dtype=np.float32), sr, SR)
    S = _stft_mag(x, N_FFT, HOP)
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    band = (freqs >= 60) & (freqs <= 2100)
    f = freqs[band]
    M = harmonic(S[:, band])
    energy = M.sum(axis=1)
    if energy.max() <= 0:
        return np.zeros(12), np.zeros(12), 0.0
    M = M[energy > energy.max() * 1e-3]
    tuning = _tuning(np.sqrt(M).sum(axis=0), f)
    fc = _fold(M, f, tuning)
    norm = fc.max(axis=1, keepdims=True)
    fc = np.divide(fc, norm, out=np.zeros_like(fc), where=norm > 0)
    return fc.sum(axis=0), _bass_chroma(x, tuning), tuning


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean()
    b = b - b.mean()
    d = np.sqrt((a * a).sum() * (b * b).sum())
    return float((a * b).sum() / d) if d > 0 else 0.0


def detect(y: np.ndarray, sr: int) -> KeyResult | None:
    treble, bass, tuning = chroma(y, sr)
    if treble.sum() <= 0:
        return None
    ch = treble / treble.sum()
    if bass.sum() > 0:
        ch = ch + 0.25 * bass / bass.sum()
    scores = []
    for mode, kk, tp in (("major", KK_MAJOR, TP_MAJOR), ("minor", KK_MINOR, TP_MINOR)):
        for t in range(12):
            scores.append((0.5 * _corr(ch, np.roll(kk, t)) + 0.5 * _corr(ch, np.roll(tp, t)), t, mode))
    scores.sort(reverse=True)
    r1, tonic, mode = scores[0]
    r2 = scores[1][0]
    gap = float(np.clip((r1 - r2) / 0.25, 0, 1))
    fit = float(np.clip((r1 - 0.3) / 0.6, 0, 1))
    conf = 0.6 * gap + 0.4 * fit
    return KeyResult(tonic, mode, conf, tuning * 100.0,
                     [(round(r, 4), key_short(t2, m2)) for r, t2, m2 in scores[:5]])
