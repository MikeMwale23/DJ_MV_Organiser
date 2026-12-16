"""Synthetic music for tests: drum patterns at known tempos and chords in known keys."""
from __future__ import annotations

import numpy as np

SR = 22050
NOTE = {"C": 0, "C#": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}


def midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _kick(sr=SR):
    t = np.arange(int(0.25 * sr)) / sr
    f = 50 + 100 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 12)


def _hat(sr=SR, rng=np.random.default_rng(1)):
    n = int(0.05 * sr)
    noise = rng.standard_normal(n)
    noise = np.diff(np.concatenate([[0], noise]))  # brighter
    return noise * np.exp(-np.arange(n) / sr * 80) * 0.3


def _tone(midi, dur, sr=SR, amp=0.2):
    t = np.arange(int(dur * sr)) / sr
    f = midi_hz(midi)
    env = np.minimum(1, t * 50) * np.exp(-t * 1.5)
    return amp * env * (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t))


def chord_notes(key: str):
    """Triad + octave for a key name like "Am" or "C"."""
    minor = key.endswith("m")
    root = NOTE[key[:-1] if minor else key]
    third = 3 if minor else 4
    base = 48 + root
    return [base, base + third, base + 7, base + 12, base + 12 + third]


def dance_track(bpm=128.0, key="Am", seconds=40.0, sr=SR, loud=0.9, hats=True, bass=True):
    n = int(seconds * sr)
    y = np.zeros(n + 6 * sr)
    beat = 60.0 / bpm
    k, h = _kick(sr), _hat(sr)
    notes = chord_notes(key)
    t = 0.0
    i = 0
    while t < seconds:
        s = int(t * sr)
        y[s : s + len(k)] += k
        if hats:
            off = int((t + beat / 2) * sr)
            y[off : off + len(h)] += h
        if bass:
            b = _tone(notes[0] - 12, beat * 0.9, sr, amp=0.35)
            off = int((t + beat / 2) * sr)
            y[off : off + len(b)] += b
        if i % 4 == 0:
            for m in notes:
                c = _tone(m + 12, beat * 3.5, sr, amp=0.08)
                y[s : s + len(c)] += c
        t += beat
        i += 1
    y = y[:n]
    return (loud * y / np.max(np.abs(y))).astype(np.float32)


def ambient_track(key="C", seconds=40.0, sr=SR, loud=0.15):
    t = np.arange(int(seconds * sr)) / sr
    y = np.zeros_like(t)
    for m in chord_notes(key):
        f = midi_hz(m + 12)
        y += np.sin(2 * np.pi * f * t + m) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.05 * t + m))
    y *= np.minimum(1, t / 4)
    return (loud * y / np.max(np.abs(y))).astype(np.float32)


def write_wav(path, y, sr=SR):
    import soundfile as sf

    sf.write(path, y, sr, subtype="PCM_16")
