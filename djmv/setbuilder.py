"""Set builder: harmonic, tempo-aware next-track suggestions and auto-built set lists."""
from __future__ import annotations

import os
from dataclasses import dataclass

from .model import camelot_neighbours

HEAT_ORDER = {"green": 0, "amber": 1, "red": 2}


@dataclass
class Suggestion:
    track: dict
    score: float
    reason: str


def compatible(a: dict, b: dict, bpm_tolerance: float = 6.0) -> tuple[bool, str]:
    reasons = []
    ka, kb = a.get("key_camelot"), b.get("key_camelot")
    if ka and kb:
        if kb not in camelot_neighbours(ka):
            return False, "key clash"
        reasons.append("same key" if ka == kb else f"key {ka} to {kb}")
    ba, bb = a.get("bpm"), b.get("bpm")
    if ba and bb:
        diff = min(abs(bb - ba), abs(bb - ba * 2), abs(bb - ba / 2)) / ba * 100
        if diff > bpm_tolerance:
            return False, "tempo too far"
        reasons.append(f"{bb:.0f} BPM")
    return True, ", ".join(reasons)


def suggest_next(seed: dict, tracks: list[dict], mode: str = "keep", bpm_tolerance: float = 6.0,
                 exclude: set[int] | None = None, n: int = 25) -> list[Suggestion]:
    """Songs that mix well after `seed`. mode: keep | up | down (heat direction)."""
    exclude = exclude or set()
    out = []
    sh = seed.get("heat_score")
    for t in tracks:
        if t["id"] == seed["id"] or t["id"] in exclude:
            continue
        ok, why = compatible(seed, t, bpm_tolerance)
        if not ok:
            continue
        score = 50.0
        if seed.get("key_camelot") and t.get("key_camelot") == seed.get("key_camelot"):
            score += 10
        if seed.get("bpm") and t.get("bpm"):
            score -= abs(t["bpm"] - seed["bpm"]) * 2
        th = t.get("heat_score")
        if sh is not None and th is not None:
            delta = th - sh
            if mode == "up":
                score += 15 if 0 <= delta <= 15 else (-10 if delta < 0 else 0)
            elif mode == "down":
                score += 15 if -15 <= delta <= 0 else (-10 if delta > 0 else 0)
            else:
                score -= abs(delta) * 0.5
        # A little credit for songs that haven't been played much: keeps sets fresh.
        score += max(0, 5 - (t.get("play_count") or 0))
        out.append(Suggestion(t, round(score, 1), why))
    out.sort(key=lambda s: -s.score)
    return out[:n]


def build_set(seed: dict, tracks: list[dict], length: int = 20, shape: str = "journey",
              bpm_tolerance: float = 6.0) -> list[dict]:
    """Chain compatible songs. shape: journey (warm-up, peak, cool-down), build, keep."""
    chosen = [seed]
    used = {seed["id"]}
    for i in range(1, length):
        pos = i / max(1, length - 1)
        if shape == "build":
            mode = "up"
        elif shape == "keep":
            mode = "keep"
        else:
            mode = "up" if pos < 0.7 else "down"
        nxt = suggest_next(chosen[-1], tracks, mode, bpm_tolerance, used, n=1)
        if not nxt:
            nxt = suggest_next(chosen[-1], tracks, "keep", bpm_tolerance * 1.5, used, n=1)
        if not nxt:
            break
        chosen.append(nxt[0].track)
        used.add(nxt[0].track["id"])
    return chosen


def write_m3u(path: str, tracks: list[dict]) -> None:
    lines = ["#EXTM3U"]
    for t in tracks:
        dur = int(t.get("duration") or -1)
        name = f"{t.get('artist') or ''} - {t.get('title') or os.path.basename(t['path'])}".strip(" -")
        lines.append(f"#EXTINF:{dur},{name}")
        lines.append(t["path"])
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")


def write_csv(path: str, tracks: list[dict], columns: list[tuple[str, str]]) -> None:
    import csv

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c[1] for c in columns])
        for t in tracks:
            w.writerow(["" if t.get(c[0]) is None else t.get(c[0]) for c in columns])
