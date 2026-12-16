"""Harmonic mixing on the Camelot wheel (adapted from MikeCrate's rules, extended for a pro DJ).

Rules, each optional:
  same       8A -> 8A        always works
  adjacent   8A -> 7A / 9A   one step round the wheel
  relative   8A -> 8B        relative major/minor (same notes, different mood)
  diagonal   8A -> 9B, 8B -> 7A   a mood shift many DJs use
  boost2     8A -> 10A       "energy boost": up a whole tone
  boost7     8A -> 3A        "semitone lift": up one semitone (the classic key-change energy boost)
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

RULES = {
    "same": "Same key",
    "adjacent": "One step round the wheel",
    "relative": "Relative major or minor",
    "diagonal": "Diagonal mood shift",
    "boost2": "Energy boost (+2)",
    "boost7": "Semitone lift (+7)",
}
DEFAULT_RULES = ("same", "adjacent", "relative")
RULE_WEIGHT = {"same": 1.0, "adjacent": 0.9, "relative": 0.85, "diagonal": 0.7, "boost2": 0.6, "boost7": 0.55}

ALL_CODES = [f"{n}{l}" for n in range(1, 13) for l in "AB"]


def parse(code: str | None) -> tuple[int, str] | None:
    m = re.fullmatch(r"\s*(\d{1,2})\s*([ABab])\s*", code or "")
    if not m:
        return None
    n = int(m.group(1))
    return (n, m.group(2).upper()) if 1 <= n <= 12 else None


def _wrap(n: int) -> int:
    return (n - 1) % 12 + 1


def neighbours(code: str, rules=DEFAULT_RULES) -> dict[str, str]:
    """{camelot code: rule name} of keys that mix with `code` under the chosen rules."""
    p = parse(code)
    if not p:
        return {}
    n, l = p
    other = "B" if l == "A" else "A"
    out: dict[str, str] = {}
    if "same" in rules:
        out[f"{n}{l}"] = "same"
    if "adjacent" in rules:
        out.setdefault(f"{_wrap(n - 1)}{l}", "adjacent")
        out.setdefault(f"{_wrap(n + 1)}{l}", "adjacent")
    if "relative" in rules:
        out.setdefault(f"{n}{other}", "relative")
    if "diagonal" in rules:
        out.setdefault(f"{_wrap(n + 1)}{other}" if l == "A" else f"{_wrap(n - 1)}{other}", "diagonal")
    if "boost2" in rules:
        out.setdefault(f"{_wrap(n + 2)}{l}", "boost2")
    if "boost7" in rules:
        out.setdefault(f"{_wrap(n + 7)}{l}", "boost7")
    return out


def describe(from_code: str, to_code: str, rule: str) -> str:
    if rule == "adjacent":
        a, b = parse(from_code)[0], parse(to_code)[0]
        return "one step up" if _wrap(a + 1) == b else "one step down"
    return {"same": "same key", "relative": "relative major/minor", "diagonal": "mood shift",
            "boost2": "energy boost (+2)", "boost7": "semitone lift (+7)"}.get(rule, rule)


def bpm_distance(a: float | None, b: float | None, allow_double: bool = True) -> float | None:
    """Percentage tempo difference, counting half and double time as matches when allowed."""
    if not a or not b:
        return None
    options = [b]
    if allow_double:
        options += [b * 2, b / 2]
    return min(abs(o - a) / a * 100 for o in options)


@dataclass
class Match:
    track: dict
    score: float
    rule: str | None
    reason: str
    bpm_diff: float | None


def matches(seed: dict, tracks: list[dict], rules=DEFAULT_RULES, bpm_tolerance: float = 6.0,
            allow_double: bool = True, heat: str | None = None, genre: str | None = None,
            require_key: bool = True, limit: int = 500) -> list[Match]:
    """Songs that mix with `seed` (a track dict, or {"key_camelot": "8A", "bpm": 124})."""
    sk, sb = seed.get("key_camelot"), seed.get("bpm")
    near = neighbours(sk, rules) if sk else {}
    out: list[Match] = []
    for t in tracks:
        if t.get("id") is not None and t.get("id") == seed.get("id"):
            continue
        if heat and t.get("heat") != heat:
            continue
        if genre and (t.get("genre") or "") != genre:
            continue
        tk = t.get("key_camelot")
        rule = near.get(tk) if tk else None
        if sk and require_key and rule is None:
            continue
        d = bpm_distance(sb, t.get("bpm"), allow_double) if sb else None
        if sb and (d is None or d > bpm_tolerance):
            continue
        score = 100.0 * (RULE_WEIGHT.get(rule, 0.3) if sk else 0.8)
        if d is not None:
            score -= d * 4
        sh, th = seed.get("heat_score"), t.get("heat_score")
        if sh is not None and th is not None:
            score -= abs(th - sh) * 0.15
        bits = [describe(sk, tk, rule)] if rule else []
        if d is not None:
            bits.append("same tempo" if d < 0.5 else f"{d:.1f}% tempo change")
        out.append(Match(t, round(score, 1), rule, ", ".join(bits), d))
    out.sort(key=lambda m: -m.score)
    return out[:limit]


def key_counts(tracks: list[dict]) -> Counter:
    return Counter(t["key_camelot"] for t in tracks if t.get("key_camelot") in ALL_CODES)


def mixability(tracks: list[dict], rules=DEFAULT_RULES, bpm_tolerance: float = 6.0) -> dict[int, int]:
    """For each song, how many others it can mix into (key and tempo). Bucketed by key for speed."""
    by_key: dict[str, list[dict]] = {}
    for t in tracks:
        if t.get("key_camelot") and t.get("bpm"):
            by_key.setdefault(t["key_camelot"], []).append(t)
    out: dict[int, int] = {}
    for code, group in by_key.items():
        pool = [x for c in neighbours(code, rules) for x in by_key.get(c, [])]
        bpms = sorted(x["bpm"] for x in pool)
        import bisect

        for t in group:
            b = t["bpm"]
            n = 0
            for target in (b, b * 2, b / 2):
                lo, hi = target * (1 - bpm_tolerance / 100), target * (1 + bpm_tolerance / 100)
                n += bisect.bisect_right(bpms, hi) - bisect.bisect_left(bpms, lo)
            out[t["id"]] = max(0, n - 1)
    return out


def key_gaps(tracks: list[dict]) -> list[tuple[str, int]]:
    """Keys with the fewest songs, so the DJ knows what's thin in the collection."""
    c = key_counts(tracks)
    return sorted(((k, c.get(k, 0)) for k in ALL_CODES), key=lambda kv: kv[1])[:6]
