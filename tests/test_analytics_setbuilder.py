import random
import time

from djmv import analytics as A
from djmv.model import camelot_of, camelot_neighbours, decade_of, heat_level, heat_thresholds
from djmv.setbuilder import build_set, compatible, suggest_next, write_csv, write_m3u
from djmv.settings import Settings

NOW = time.mktime((2025, 6, 1, 12, 0, 0, 0, 0, -1))
DAY = 86400


def fake_library(n=400, seed=7):
    rnd = random.Random(seed)
    genres = ["House", "Techno", "Hip-Hop", "Amapiano", "Afrobeats", "R&B"]
    keys = [f"{i}{l}" for i in range(1, 13) for l in "AB"]
    s = Settings()
    tracks = []
    for i in range(n):
        g = genres[i % len(genres)]
        bpm = {"House": 124, "Techno": 132, "Hip-Hop": 92, "Amapiano": 113, "Afrobeats": 105, "R&B": 88}[g] + rnd.uniform(-3, 3)
        heat = rnd.uniform(0, 100)
        played = rnd.random() < 0.6
        t = {
            "id": i + 1, "path": f"C:\\Music\\{g}\\song{i}.mp3", "title": f"Song {i}", "artist": f"Artist {i % 40}",
            "genre": g, "year": rnd.randint(1975, 2024), "duration": rnd.uniform(150, 420), "size": 8_000_000,
            "bpm": round(bpm, 2), "key_camelot": rnd.choice(keys), "heat_score": heat, "energy": heat / 100,
            "play_count": rnd.randint(1, 30) if played else 0,
            "last_played": NOW - rnd.uniform(1, 1200) * DAY if played else None,
        }
        t["decade"] = decade_of(t["year"])
        tracks.append(t)
    th = heat_thresholds(s, [t["heat_score"] for t in tracks])
    for t in tracks:
        t["heat"] = heat_level(t["heat_score"], th)
    return tracks


def test_overview_and_counts():
    tr = fake_library()
    ov = A.overview(tr)
    assert ov["tracks"] == 400 and ov["green"] + ov["amber"] + ov["red"] == 400
    assert ov["played"] + ov["never_played"] == 400
    assert ov["genres"] == 6
    counts = dict(A.counts_by(tr, "genre"))
    assert sum(counts.values()) == 400 and counts["House"] == 67
    top3 = A.counts_by(tr, "genre", top=3)
    assert top3[-1][0] == "Other" and sum(v for _, v in top3) == 400


def test_decades_bpm_heat_recency_frequency():
    tr = fake_library()
    dec = A.decade_counts(tr)
    assert [d for d, _ in dec] == sorted(d for d, _ in dec) and sum(v for _, v in dec) == 400
    hist = dict(A.bpm_histogram(tr))
    assert hist["120"] > 0 and hist["130"] > 0 and hist["160"] == 0
    hb = dict(A.heat_by(tr, "genre"))
    assert sum(sum(v.values()) for v in hb.values()) == 400
    rec = A.recency(tr, NOW)
    assert [r for r, _ in rec] == A.RECENCY and sum(v for _, v in rec) == 400
    assert dict(rec)["Never played"] == A.overview(tr)["never_played"]
    freq = dict(A.play_frequency(tr))
    assert freq["0"] == A.overview(tr)["never_played"] and sum(freq.values()) == 400


def test_events_charts():
    ev = [(1, NOW - i * DAY) for i in range(60)]
    months = A.plays_by_month(ev)
    assert sum(v for _, v in months) == 60
    wd = A.plays_by_weekday(ev)
    assert len(wd) == 7 and sum(v for _, v in wd) == 60
    assert A.plays_by_month([]) == []


def test_bpm_gaps_finds_empty_range():
    tr = fake_library()
    gaps = A.bpm_gaps(tr)
    # Nothing between hip-hop/afro (~85-108) and amapiano (~110-116)... but definitely between 95 and 102.
    assert any(lo <= 96 and hi >= 100 for lo, hi, _ in gaps)
    # No gap reported in the busy house range
    assert not any(lo <= 124 < hi for lo, hi, _ in gaps)
    assert A.bpm_gaps(tr[:10]) == []


def test_gems_duplicates_profiles_insights():
    tr = fake_library()
    gems = A.forgotten_gems(tr, NOW)
    assert gems and all(g["heat"] == "red" for g in gems)
    assert all(not g["last_played"] or NOW - g["last_played"] > 365 * DAY for g in gems)
    dup = dict(tr[0], id=999, title="Song 0 (Radio Edit)")
    groups = A.duplicates(tr + [dup])
    assert any({t["id"] for t in g} == {1, 999} for g in groups)
    prof = A.genre_profiles(tr)
    assert {p["genre"] for p in prof} == {"House", "Techno", "Hip-Hop", "Amapiano", "Afrobeats", "R&B"}
    assert all(0 <= p["never_played_pct"] <= 100 for p in prof)
    ins = A.insights(tr, [(1, NOW)], NOW)
    assert ins[0].startswith("400 songs") and any("never been played" in s for s in ins)
    assert A.insights([]) and "Add a music folder" in A.insights([])[0]
    pts = A.scatter_bpm_energy(tr, limit=100)
    assert len(pts) == 100


def test_camelot_mapping():
    assert camelot_of("Am") == "8A" and camelot_of("C") == "8B" and camelot_of("F#m") == "11A"
    assert camelot_of("8A") == "8A" and camelot_of("1m") == "8A" and camelot_of("1d") == "8B"  # Open Key
    assert set(camelot_neighbours("8A")) >= {"8A", "7A", "9A", "8B"}
    assert set(camelot_neighbours("12B")) >= {"1B", "11B", "12A"}


def test_compatible_and_suggestions():
    a = {"id": 1, "bpm": 124, "key_camelot": "8A", "heat_score": 50}
    assert compatible(a, {"id": 2, "bpm": 125, "key_camelot": "9A"})[0]
    assert compatible(a, {"id": 2, "bpm": 62, "key_camelot": "8B"})[0]  # half-time counts
    assert compatible(a, {"id": 2, "bpm": 124, "key_camelot": "2B"}) == (False, "key clash")
    assert compatible(a, {"id": 2, "bpm": 140, "key_camelot": "8A"}) == (False, "tempo too far")
    tr = fake_library()
    seed = next(t for t in tr if t["genre"] == "House")
    sug = suggest_next(seed, tr, "up")
    assert sug and all(compatible(seed, s.track)[0] for s in sug)
    assert all(s.track["id"] != seed["id"] for s in sug)
    assert sug == sorted(sug, key=lambda s: -s.score)


def test_build_set_chain(tmp_path):
    tr = fake_library(800)
    seed = next(t for t in tr if t["genre"] == "House")
    chain = build_set(seed, tr, 15, "journey")
    assert chain[0] is seed and len(chain) >= 5
    assert len({t["id"] for t in chain}) == len(chain)
    for x, y in zip(chain, chain[1:]):
        assert compatible(x, y, 9.0)[0]
    m3u = tmp_path / "set.m3u"
    write_m3u(str(m3u), chain)
    raw = m3u.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf#EXTM3U\r\n") and chain[1]["path"].encode() in raw
    csv = tmp_path / "set.csv"
    write_csv(str(csv), chain, [("artist", "Artist"), ("title", "Title"), ("bpm", "BPM")])
    assert csv.read_text(encoding="utf-8-sig").splitlines()[0] == "Artist,Title,BPM"


def test_relative_heat_thresholds():
    s = Settings(heat_mode="relative", relative_red_share=25, relative_green_share=40)
    scores = list(range(100))
    th = heat_thresholds(s, scores)
    levels = [heat_level(x, th) for x in scores]
    assert 20 <= levels.count("red") <= 30 and 35 <= levels.count("green") <= 45
    assert heat_level(None, th) is None
