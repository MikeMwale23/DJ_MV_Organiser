"""Numbers behind the Analytics page. Pure functions over enriched track dicts."""
from __future__ import annotations

import re
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime

from .tags import split_genres

DAY = 86400.0


def _n(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def _genre(t: dict) -> str:
    parts = split_genres(t.get("genre"))
    return parts[0] if parts else "No genre"


def overview(tracks: list[dict]) -> dict:
    n = len(tracks)
    secs = sum(t.get("duration") or 0 for t in tracks)
    analysed = [t for t in tracks if t.get("heat_score") is not None]
    heat = Counter(t.get("heat") for t in tracks)
    played = [t for t in tracks if (t.get("play_count") or 0) > 0]
    bpms = [t["bpm"] for t in tracks if t.get("bpm")]
    return {
        "tracks": n,
        "hours": secs / 3600.0,
        "size_gb": sum(t.get("size") or 0 for t in tracks) / 1e9,
        "analysed": len(analysed),
        "green": heat.get("green", 0),
        "amber": heat.get("amber", 0),
        "red": heat.get("red", 0),
        "unscanned": heat.get(None, 0),
        "played": len(played),
        "never_played": n - len(played),
        "total_plays": sum(t.get("play_count") or 0 for t in tracks),
        "median_bpm": statistics.median(bpms) if bpms else None,
        "genres": len({_genre(t) for t in tracks if t.get("genre")}),
        "artists": len({(t.get("artist") or "").lower() for t in tracks if t.get("artist")}),
        "no_genre": sum(1 for t in tracks if not t.get("genre")),
        "no_year": sum(1 for t in tracks if not t.get("year")),
        "no_bpm": sum(1 for t in tracks if not t.get("bpm")),
    }


def counts_by(tracks: list[dict], field: str, top: int = 15, other: bool = True) -> list[tuple[str, int]]:
    if field == "genre":
        c = Counter(_genre(t) for t in tracks)
    else:
        c = Counter(t.get(field) or "Unknown" for t in tracks)
    items = c.most_common()
    if top and len(items) > top:
        head = items[:top]
        if other:
            head.append(("Other", sum(v for _, v in items[top:])))
        return head
    return items


def decade_counts(tracks: list[dict]) -> list[tuple[str, int]]:
    c = Counter(t.get("decade") or "Unknown" for t in tracks)
    known = sorted((k, v) for k, v in c.items() if k != "Unknown")
    return known + ([("Unknown", c["Unknown"])] if c.get("Unknown") else [])


def bpm_histogram(tracks: list[dict], width: int = 5, lo: int = 60, hi: int = 200) -> list[tuple[str, int]]:
    bins = Counter()
    for t in tracks:
        b = t.get("bpm")
        if b and lo <= b < hi:
            bins[int((b - lo) // width)] += 1
    return [(f"{lo + i * width}", bins.get(i, 0)) for i in range((hi - lo) // width)]


def heat_by(tracks: list[dict], field: str, top: int = 12) -> list[tuple[str, dict]]:
    groups: dict[str, Counter] = defaultdict(Counter)
    for t in tracks:
        key = _genre(t) if field == "genre" else (t.get(field) or "Unknown")
        groups[key][t.get("heat") or "none"] += 1
    ordered = sorted(groups.items(), key=lambda kv: -sum(kv[1].values()))[:top]
    if field == "decade":
        ordered.sort(key=lambda kv: kv[0])
    return [(k, {h: v.get(h, 0) for h in ("green", "amber", "red", "none")}) for k, v in ordered]


RECENCY = ["Last 30 days", "1-3 months", "3-6 months", "6-12 months", "1-2 years", "Over 2 years", "Never played"]


def recency(tracks: list[dict], now: float | None = None) -> list[tuple[str, int]]:
    now = now or time.time()
    c = Counter()
    for t in tracks:
        lp = t.get("last_played")
        if not lp:
            c["Never played"] += 1
            continue
        d = (now - lp) / DAY
        if d <= 30:
            c["Last 30 days"] += 1
        elif d <= 91:
            c["1-3 months"] += 1
        elif d <= 182:
            c["3-6 months"] += 1
        elif d <= 365:
            c["6-12 months"] += 1
        elif d <= 730:
            c["1-2 years"] += 1
        else:
            c["Over 2 years"] += 1
    return [(k, c.get(k, 0)) for k in RECENCY]


def play_frequency(tracks: list[dict]) -> list[tuple[str, int]]:
    """How many songs were played 0, 1, 2-5, 6-10, 11-25, 26+ times."""
    buckets = [("0", 0, 0), ("1", 1, 1), ("2-5", 2, 5), ("6-10", 6, 10), ("11-25", 11, 25), ("26+", 26, 10**9)]
    c = Counter()
    for t in tracks:
        n = t.get("play_count") or 0
        for label, lo, hi in buckets:
            if lo <= n <= hi:
                c[label] += 1
                break
    return [(b[0], c.get(b[0], 0)) for b in buckets]


def top_played(tracks: list[dict], n: int = 20) -> list[dict]:
    return sorted((t for t in tracks if t.get("play_count")), key=lambda t: -(t["play_count"]))[:n]


def plays_by_month(events: list[tuple[int, float]], months: int = 24) -> list[tuple[str, int]]:
    if not events:
        return []
    c = Counter(datetime.fromtimestamp(ts).strftime("%Y-%m") for _tid, ts in events)
    keys = sorted(c)[-months:]
    return [(k, c[k]) for k in keys]


def plays_by_weekday(events: list[tuple[int, float]]) -> list[tuple[str, int]]:
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    c = Counter(datetime.fromtimestamp(ts).weekday() for _tid, ts in events)
    return [(names[i], c.get(i, 0)) for i in range(7)]


def camelot_counts(tracks: list[dict]) -> list[tuple[str, int]]:
    c = Counter(t.get("key_camelot") for t in tracks if t.get("key_camelot"))
    order = [f"{n}{l}" for n in range(1, 13) for l in "AB"]
    return [(k, c.get(k, 0)) for k in order]


def bpm_gaps(tracks: list[dict], lo: int = 80, hi: int = 180, width: int = 2) -> list[tuple[int, int, int]]:
    """BPM ranges with very few songs: (from, to, songs). Gaps in a set's tempo journey."""
    bpms = [t["bpm"] for t in tracks if t.get("bpm")]
    if len(bpms) < 50:
        return []
    bins = Counter(int((b - lo) // width) for b in bpms if lo <= b < hi)
    n_bins = (hi - lo) // width
    counts = [bins.get(i, 0) for i in range(n_bins)]
    nonzero = sorted(c for c in counts if c)
    if not nonzero:
        return []
    threshold = max(2, int(statistics.median(nonzero) * 0.1))
    gaps, start = [], None
    for i, c in enumerate(counts + [threshold + 1]):
        if c <= threshold and start is None:
            start = i
        elif c > threshold and start is not None:
            if i - start >= 2:  # at least 4 BPM wide
                gaps.append((lo + start * width, lo + i * width, sum(counts[start:i])))
            start = None
    # Only gaps between the busy ranges matter (not the empty edges).
    first = next((i for i, c in enumerate(counts) if c > threshold), 0)
    last = n_bins - next((i for i, c in enumerate(reversed(counts)) if c > threshold), 0)
    return [g for g in gaps if g[0] >= lo + first * width and g[1] <= lo + last * width]


def forgotten_gems(tracks: list[dict], now: float | None = None, days: int = 365, n: int = 50) -> list[dict]:
    """Red-hot songs that haven't been played for a year, or ever."""
    now = now or time.time()
    out = [
        t for t in tracks
        if t.get("heat") == "red" and (not t.get("last_played") or (now - t["last_played"]) / DAY > days)
    ]
    return sorted(out, key=lambda t: -(t.get("heat_score") or 0))[:n]


def _norm_title(s: str | None) -> str:
    s = (s or "").lower()
    s = re.sub(r"\((?:original mix|radio edit|extended mix|clean|explicit|dirty)\)", "", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def duplicates(tracks: list[dict]) -> list[list[dict]]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for t in tracks:
        if t.get("title") and t.get("artist"):
            groups[(_norm_title(t["artist"]), _norm_title(t["title"]))].append(t)
    return sorted((g for g in groups.values() if len(g) > 1), key=lambda g: -len(g))


def genre_profiles(tracks: list[dict], top: int = 20) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in tracks:
        groups[_genre(t)].append(t)
    rows = []
    for g, ts in groups.items():
        heat = [t["heat_score"] for t in ts if t.get("heat_score") is not None]
        bpm = [t["bpm"] for t in ts if t.get("bpm")]
        plays = sum(t.get("play_count") or 0 for t in ts)
        rows.append({
            "genre": g, "songs": len(ts),
            "avg_heat": round(statistics.mean(heat), 1) if heat else None,
            "median_bpm": round(statistics.median(bpm), 1) if bpm else None,
            "plays": plays,
            "plays_per_song": round(plays / len(ts), 2) if ts else 0,
            "never_played_pct": round(100 * sum(1 for t in ts if not t.get("play_count")) / len(ts)),
        })
    return sorted(rows, key=lambda r: -r["songs"])[:top]


def scatter_bpm_energy(tracks: list[dict], limit: int = 4000) -> list[tuple[float, float, str]]:
    pts = [(t["bpm"], t["energy"], t.get("heat") or "none") for t in tracks if t.get("bpm") and t.get("energy") is not None]
    if len(pts) > limit:
        step = len(pts) / limit
        pts = [pts[int(i * step)] for i in range(limit)]
    return pts


def insights(tracks: list[dict], events: list[tuple[int, float]] | None = None, now: float | None = None) -> list[str]:
    """Plain-English observations about the library."""
    now = now or time.time()
    out: list[str] = []
    if not tracks:
        return ["Add a music folder on the Library page to see insights."]
    ov = overview(tracks)
    n = ov["tracks"]
    out.append(f"{n:,} songs, {ov['hours']:,.0f} hours of music across {ov['genres']} genres and {ov['artists']:,} artists.")
    if ov["analysed"] < n:
        out.append(f"{n - ov['analysed']:,} songs haven't had a heat scan yet. Start one on the Heat Scan page.")
    if ov["played"]:
        pct = 100 * ov["never_played"] / n
        out.append(f"{pct:.0f}% of the library ({ov['never_played']:,} songs) has never been played in your DJ software.")
        top = top_played(tracks, 1)
        if top:
            t = top[0]
            out.append(f"Most played: {t.get('artist') or 'Unknown'} - {t.get('title')} ({t['play_count']} plays).")
    gems = forgotten_gems(tracks, now) if ov["played"] else []
    if gems:
        out.append(f"{_n(len(gems), 'red-hot song')} haven't been played in over a year. See 'Forgotten gems'.")
    profiles = [p for p in genre_profiles(tracks, 50) if p["avg_heat"] is not None and p["songs"] >= 10]
    if profiles:
        hot = max(profiles, key=lambda p: p["avg_heat"])
        cool = min(profiles, key=lambda p: p["avg_heat"])
        out.append(f"Hottest genre on average: {hot['genre']} (heat {hot['avg_heat']}). Coolest: {cool['genre']} ({cool['avg_heat']}).")
        loved = max(profiles, key=lambda p: p["plays_per_song"])
        if loved["plays_per_song"] > 0:
            out.append(f"Most played genre per song: {loved['genre']} ({loved['plays_per_song']} plays per song).")
    gaps = bpm_gaps(tracks)
    if gaps:
        g = gaps[0]
        out.append(f"Few songs between {g[0]} and {g[1]} BPM ({g[2]} songs): a gap when building tempo through a set.")
    if ov["median_bpm"]:
        out.append(f"The middle of the library sits at {ov['median_bpm']:.0f} BPM.")
    dups = duplicates(tracks)
    if dups:
        out.append(f"{_n(len(dups), 'song')} appear more than once (same artist and title). See 'Possible duplicates'.")
    if ov["no_genre"]:
        out.append(f"{_n(ov['no_genre'], 'song')} {'has' if ov['no_genre'] == 1 else 'have'} no genre tag. The Genre Tagger can fix them in bulk.")
    if events:
        wd = plays_by_weekday(events)
        busiest = max(wd, key=lambda x: x[1])
        if busiest[1]:
            out.append(f"Busiest DJ night by plays: {busiest[0]}.")
    fresh = [t for t in tracks if t.get("added_at") and (now - t["added_at"]) / DAY < 60 and not t.get("play_count")]
    if fresh and ov["played"]:
        out.append(f"{_n(len(fresh), 'song')} added in the last two months are still waiting for their first play.")
    return out
