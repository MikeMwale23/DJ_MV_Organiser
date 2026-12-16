"""Derived values shown across the app: decade, effective BPM and key, heat level."""
from __future__ import annotations

import time
from dataclasses import dataclass

from .settings import Settings

HEAT_GREEN, HEAT_AMBER, HEAT_RED = "green", "amber", "red"
HEAT_COLOURS = {HEAT_GREEN: "#2ecc71", HEAT_AMBER: "#f5a623", HEAT_RED: "#e74c3c", None: "#5c6370"}
HEAT_LABELS = {HEAT_GREEN: "Green", HEAT_AMBER: "Amber", HEAT_RED: "Red", None: "Not scanned"}

# Camelot wheel: musical key -> code
_CAMELOT = {
    "B": "1B", "F#": "2B", "Gb": "2B", "Db": "3B", "C#": "3B", "Ab": "4B", "G#": "4B", "Eb": "5B",
    "D#": "5B", "Bb": "6B", "A#": "6B", "F": "7B", "C": "8B", "G": "9B", "D": "10B", "A": "11B",
    "E": "12B",
    "G#m": "1A", "Abm": "1A", "D#m": "2A", "Ebm": "2A", "A#m": "3A", "Bbm": "3A", "Fm": "4A",
    "Cm": "5A", "Gm": "6A", "Dm": "7A", "Am": "8A", "Em": "9A", "Bm": "10A", "F#m": "11A",
    "Gbm": "11A", "C#m": "12A", "Dbm": "12A",
}
# Open Key notation (Traktor) -> Camelot
_OPENKEY = {f"{(n + 5) % 12 + 1}{'d' if l == 'B' else 'm'}": f"{n + 1}{l}" for n in range(12) for l in "AB"}


def camelot_of(key: str | None) -> str | None:
    """Camelot code for a key written as "Am", "A minor", "8A", "1m" (Open Key), etc."""
    if not key:
        return None
    k = key.strip()
    if not k:
        return None
    up = k.upper()
    # Already Camelot
    if len(up) in (2, 3) and up[:-1].isdigit() and up[-1] in "AB" and 1 <= int(up[:-1]) <= 12:
        return f"{int(up[:-1])}{up[-1]}"
    low = k.lower()
    if len(low) in (2, 3) and low[:-1].isdigit() and low[-1] in "dm" and 1 <= int(low[:-1]) <= 12:
        return _OPENKEY.get(f"{int(low[:-1])}{low[-1]}")
    k = k.replace("♯", "#").replace("♭", "b")
    kl = k.lower()
    minor = kl.endswith("m") and not kl.endswith("maj") or "min" in kl
    root = k[0].upper()
    if len(k) > 1 and k[1] in "#b":
        root += k[1]
    return _CAMELOT.get(root + ("m" if minor else ""))


def camelot_neighbours(code: str) -> list[str]:
    """Keys that mix harmonically with a Camelot code: same, +-1, relative major/minor."""
    n, letter = int(code[:-1]), code[-1]
    up = (n % 12) + 1
    down = ((n - 2) % 12) + 1
    other = "A" if letter == "B" else "B"
    return [code, f"{up}{letter}", f"{down}{letter}", f"{n}{other}"]


def decade_of(year: int | None) -> str | None:
    if not year:
        return None
    return f"{(int(year) // 10) * 10}s"


def effective_bpm(t: dict, settings: Settings) -> float | None:
    if t.get("bpm_override"):
        return float(t["bpm_override"])
    tag = t.get("tag_bpm")
    det = t.get("bpm_detected")
    if settings.prefer_tag_bpm and tag:
        return float(tag)
    return float(det) if det else (float(tag) if tag else None)


def effective_key(t: dict) -> str | None:
    return t.get("key_override") or t.get("camelot") or camelot_of(t.get("tag_key"))


@dataclass
class HeatThresholds:
    amber_from: float
    red_from: float


def heat_thresholds(settings: Settings, scores: list[float] | None = None) -> HeatThresholds:
    """Score cut-offs for green/amber/red.

    Absolute mode uses the numbers in Settings. Relative mode puts the bottom
    share of the library in green and the top share in red, so every library
    gets a useful spread whatever its style.
    """
    if settings.heat_mode == "relative" and scores:
        s = sorted(scores)
        n = len(s)
        g = min(n - 1, max(0, int(n * settings.relative_green_share / 100)))
        r = min(n - 1, max(0, int(n * (100 - settings.relative_red_share) / 100)))
        return HeatThresholds(amber_from=s[g], red_from=max(s[r], s[g] + 0.01))
    return HeatThresholds(settings.heat_amber_from, settings.heat_red_from)


def heat_level(score: float | None, th: HeatThresholds) -> str | None:
    if score is None:
        return None
    if score >= th.red_from:
        return HEAT_RED
    if score >= th.amber_from:
        return HEAT_AMBER
    return HEAT_GREEN


def bpm_band(bpm: float | None, width: int = 10) -> str | None:
    if not bpm:
        return None
    lo = int(bpm // width) * width
    return f"{lo}-{lo + width - 1} BPM"


def days_since(ts: float | None, now: float | None = None) -> float | None:
    if not ts:
        return None
    return ((now or time.time()) - ts) / 86400.0


def enrich(tracks: list[dict], settings: Settings) -> HeatThresholds:
    """Add derived fields used by tables, charts and the organiser. Returns thresholds used."""
    scores = [t["heat_score"] for t in tracks if t.get("heat_score") is not None]
    th = heat_thresholds(settings, scores)
    for t in tracks:
        t["bpm"] = effective_bpm(t, settings)
        t["key_camelot"] = effective_key(t)
        t["decade"] = decade_of(t.get("year"))
        t["heat"] = heat_level(t.get("heat_score"), th)
    return th
