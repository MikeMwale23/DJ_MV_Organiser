"""Harmonic mixing, key detection, loudness, tag doctor, album art lookup and smart crates."""
import json
import os
import time
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from synth import SR, dance_track


def T(i, key=None, bpm=None, **kw):
    d = dict(id=i, path=f"C:\\Music\\{i}.mp3", key_camelot=key, bpm=bpm, title=f"Song {i}", artist="A",
             ext=".mp3", size=1000 + i, duration=200.0)
    d.update(kw)
    return d


# ------------------------------------------------------------------------------- keys / harmonic
def test_parse_key_styles():
    from djmv.audio.keydetect import camelot, key_long, key_short, parse_key

    def c(x):
        k = parse_key(x)
        return camelot(*k) if k else None

    assert c("8A") == "8A" and c("08b") == "8B"
    assert c("Am") == "8A" and c("A minor") == "8A" and c("C") == "8B"
    assert c("1m") == "8A" and c("1d") == "8B"     # Open Key
    assert c("F#m") == "11A" and c("Gbm") == "11A" and c("Eb") == "5B"
    assert c("") is None and c("nonsense") is None
    assert camelot(9, "minor") == "8A" and key_short(9, "minor") == "Am" and "minor" in key_long(9, "minor")


@pytest.mark.parametrize("key,code", [("Am", "8A"), ("F#m", "11A"), ("Eb", "5B"), ("C", "8B")])
def test_key_detector_on_synth(key, code):
    from djmv.audio.keydetect import camelot, detect

    y = dance_track(124, key, 20)
    r = detect(y, SR)
    assert camelot(r.tonic, r.mode) == code
    assert 0 <= r.confidence <= 1 and r.candidates and abs(r.tuning_cents) <= 50


def test_neighbours_and_rules():
    from djmv.harmonic import describe, neighbours

    n = neighbours("8A", ["same", "adjacent", "relative"])
    assert n == {"8A": "same", "7A": "adjacent", "9A": "adjacent", "8B": "relative"}
    assert neighbours("12B", ["adjacent"]) == {"11B": "adjacent", "1B": "adjacent"}
    assert neighbours("8A", ["diagonal"]) == {"9B": "diagonal"}
    assert neighbours("8B", ["diagonal"]) == {"7A": "diagonal"}
    assert neighbours("11A", ["boost2", "boost7"]) == {"1A": "boost2", "6A": "boost7"}
    assert neighbours("xx") == {}
    assert describe("8A", "9A", "adjacent") == "one step up"


def test_bpm_distance_counts_half_and_double():
    from djmv.harmonic import bpm_distance

    assert bpm_distance(128, 128) == 0
    assert bpm_distance(140, 70) == pytest.approx(0)
    assert bpm_distance(140, 70, allow_double=False) > 40
    assert bpm_distance(None, 120) is None


def test_matches_filters_and_ranks():
    from djmv.harmonic import matches

    seed = T(0, "8A", 124, heat_score=50)
    tracks = [seed, T(1, "8A", 124, heat_score=50), T(2, "9A", 126), T(3, "8B", 62), T(4, "3A", 124),
              T(5, "8A", 140), T(6, None, 124)]
    m = matches(seed, tracks, bpm_tolerance=6)
    ids = [x.track["id"] for x in m]
    assert ids[0] == 1 and set(ids) == {1, 2, 3}
    assert "same tempo" in m[0].reason
    assert all(x.track["id"] != 0 for x in m)
    loose = matches(seed, tracks, require_key=False, bpm_tolerance=6)
    assert 4 in [x.track["id"] for x in loose]


def test_mixability_and_gaps():
    from djmv.harmonic import key_counts, key_gaps, mixability

    tracks = [T(1, "8A", 124), T(2, "9A", 125), T(3, "8B", 124), T(4, "2A", 90)]
    mx = mixability(tracks)
    assert mx[1] == 2 and mx[4] == 0
    assert key_counts(tracks)["8A"] == 1
    gaps = key_gaps(tracks)
    assert len(gaps) == 6 and all(c == 0 for _, c in gaps)


# ------------------------------------------------------------------------------------ loudness
def test_lufs_reference_sine():
    from djmv.audio.loudness import integrated_lufs, peak_db

    sr = 48000
    t = np.arange(sr * 10) / sr
    y = np.sin(2 * np.pi * 997 * t)
    assert integrated_lufs(y, sr) == pytest.approx(-3.01, abs=0.15)
    assert integrated_lufs(y * 0.1, sr) == pytest.approx(-23.01, abs=0.15)
    assert peak_db(y * 0.5) == pytest.approx(-6.02, abs=0.05)
    assert integrated_lufs(np.zeros(sr * 2), sr) is None or integrated_lufs(np.zeros(sr * 2), sr) < -70


def test_analysis_reports_new_fields(scanned):
    from djmv.audio.analysis import ANALYSIS_VERSION, analyse_file

    root, paths, lib = scanned
    p = [x for x in paths if x.endswith("techno_banger.mp3")][0]
    r = analyse_file(p)
    assert ANALYSIS_VERSION >= 2
    assert r["key"] == "Am" and r["camelot"] == "8A" and r["lufs"] is not None and r["peak_db"] <= 0.5
    assert "Am" in r["key_candidates"]


# ---------------------------------------------------------------------------------- tag doctor
def test_tag_doctor_finds_and_fixes():
    from djmv.tagdoctor import edits_for, examine, smart_title_case, strip_junk, summarise

    tracks = [
        dict(id=1, path="x/DJ Nova - Warehouse.mp3", filename="DJ Nova - Warehouse.mp3", title=None, artist=None,
             album="Night", genre="Techno", year=2019, has_art=1),
        dict(id=2, path="x/b.mp3", filename="b.mp3", title="Big Tune (www.freemp3.com)", artist="DJ NOVA",
             album="Night", genre="techno", year=2019, has_art=0),
        dict(id=3, path="x/c.mp3", filename="c.mp3", title="  spaced   out ", artist="Dj Nova",
             album="Night", genre="Techno", year=None, has_art=1),
    ]
    issues = examine(tracks)
    checks = summarise(issues)
    assert checks["from_filename"] == 1 and checks["junk"] >= 1 and checks["spaces"] >= 1
    assert checks["missing_year"] == 1 and checks["missing_art"] == 1
    edits = edits_for([i for i in issues if i.fixable])
    assert edits[1]["artist"] == "DJ Nova" and edits[1]["title"] == "Warehouse"
    assert edits[2]["title"] == "Big Tune"
    assert edits[3]["title"] == "Spaced Out"
    assert strip_junk("Song [Official Video]") == "Song"
    assert smart_title_case("THE NIGHT OF DJ NOVA") == "The Night of DJ Nova"


def test_write_analysis_edits_respects_existing():
    from djmv.tagdoctor import key_for_tag, write_analysis_edits

    tracks = [dict(id=1, bpm=124.04, key_camelot="8A", tag_bpm=None, tag_key=None),
              dict(id=2, bpm=128.0, key_camelot="5B", tag_bpm=127.0, tag_key="Eb")]
    e = write_analysis_edits(tracks, key_style="musical")
    assert e[1]["bpm"] == 124.0 and e[1]["key"] == "Am" and 2 not in e
    e2 = write_analysis_edits(tracks, overwrite=True, key_style="camelot")
    assert e2[2]["key"] == "5B" and e2[2]["bpm"] == 128.0
    assert key_for_tag("8A", "openkey") == "1m"


# ------------------------------------------------------------------------------------ album art
def _mb_body(*rgs):
    return json.dumps({"release-groups": list(rgs)}).encode()


def _rg(mbid, title, artist, score=100, date="2019-01-01"):
    return {"id": mbid, "title": title, "score": score, "first-release-date": date, "primary-type": "Album",
            "artist-credit": [{"name": artist, "joinphrase": ""}]}


JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


class FakeNet:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url):
        self.calls.append(url)
        for key, resp in self.routes.items():
            if key in url:
                return resp.pop(0) if isinstance(resp, list) else resp
        return 404, b""


def test_online_art_search_and_best(monkeypatch):
    from djmv import artwork

    monkeypatch.setattr(artwork.time, "sleep", lambda s: None)
    net = FakeNet({"musicbrainz.org": [(503, b""), (200, _mb_body(_rg("aaa", "Night Shift", "DJ Nova"),
                                                                  _rg("bbb", "Night Shift Remixes", "Other", 90)))],
                   "release-group/aaa/front-1200": (404, b""),
                   "release-group/aaa/front-250": (200, JPEG)})
    oa = artwork.OnlineArt(get=net)
    oa.mb_limit.interval = oa.caa_limit.interval = 0
    best = oa.best_cover("DJ Nova", "Night Shift")
    assert best is not None and best[1] == JPEG and "Night Shift" in best[0].label
    mb_calls = [c for c in net.calls if "musicbrainz" in c]
    assert len(mb_calls) == 2 and "fmt=json" in mb_calls[0] and "DJ+Nova" in mb_calls[0]


def test_online_art_penalises_wrong_artist_and_errors(monkeypatch):
    from djmv import artwork

    monkeypatch.setattr(artwork.time, "sleep", lambda s: None)
    net = FakeNet({"musicbrainz.org": (200, _mb_body(_rg("c", "Night Shift", "Someone Else")))})
    oa = artwork.OnlineArt(get=net)
    oa.mb_limit.interval = oa.caa_limit.interval = 0
    res = oa.search("DJ Nova", "Night Shift")
    assert res[0].score <= 70
    assert oa.best_cover("DJ Nova", "Night Shift") is None
    bad = artwork.OnlineArt(get=lambda u: (500, b""))
    bad.mb_limit.interval = 0
    with pytest.raises(ConnectionError):
        bad.search("A", "B")
    assert "User-Agent" not in artwork.USER_AGENT and artwork.USER_AGENT.startswith("DJMVOrganiser/")


def test_rate_limiter_spaces_calls():
    from djmv.artwork import RateLimiter

    rl = RateLimiter(0.05)
    t0 = time.monotonic()
    for _ in range(3):
        rl.wait()
    assert time.monotonic() - t0 >= 0.09


def test_albums_and_local_candidates(scanned, tmp_path):
    from djmv.artwork import albums, local_candidates, prepare_image
    from djmv.tags import write_art
    from test_tagedit import png_bytes

    root, paths, lib = scanned
    tracks = lib.all_tracks()
    al = {a.album: a for a in albums(tracks)}
    club = al["Club Hits 2020"]
    assert club.artist == "Various Artists" and len(club.track_ids) == 2 and club.status == "missing"
    jpg = prepare_image(png_bytes(1600, 900), max_size=1000)
    assert jpg[:3] == b"\xff\xd8\xff"
    from djmv.artwork import image_size
    assert image_size(jpg) == (1000, 562) or image_size(jpg) == (1000, 563)
    p = lib.track(club.track_ids[0])["path"]
    write_art(p, jpg)
    lib.refresh_after_tag_write(club.track_ids[0], p)
    folder = os.path.dirname(p)
    with open(os.path.join(folder, "cover.jpg"), "wb") as f:
        f.write(prepare_image(png_bytes(50, 50, (0, 0, 255))))
    tracks = lib.all_tracks()
    club = {a.album: a for a in albums(tracks)}["Club Hits 2020"]
    assert club.status == "partial"
    cands = local_candidates([t for t in tracks if t["id"] in club.track_ids])
    assert [c.source for c in cands] == ["embedded", "folder"] and cands[0].data == jpg
    with pytest.raises(ValueError):
        prepare_image(b"not an image")


# --------------------------------------------------------------------------------------- crates
def test_crate_rules_roundtrip_and_evaluate():
    from djmv.crates import CrateRules, evaluate, harmonic_order

    now = time.time()
    tracks = [T(1, "8A", 124, genre="House; Deep House", heat="red", heat_score=80, decade="2000s",
                last_played=now - 400 * 86400, play_count=3, energy=70, added_at=now - 5 * 86400),
              T(2, "9A", 126, genre="House", heat="amber", heat_score=50, decade="2010s", added_at=now - 100 * 86400),
              T(3, "8A", 90, genre="Hip-Hop", heat="green", heat_score=20, decade="1990s",
                last_played=now - 2 * 86400, play_count=1),
              T(4, "2B", 125, genre="Deep House", heat="red", heat_score=70, decade="2000s", ext=".flac")]
    r = CrateRules(genres=["Deep House"], bpm_min=120, bpm_max=130)
    assert [t["id"] for t in evaluate(r, tracks, now)] == [4, 1] or [t["id"] for t in evaluate(r, tracks, now)] == [1, 4]
    r2 = CrateRules.from_json(CrateRules(key="8A", heat=["red", "amber"], sort="bpm").to_json())
    assert [t["id"] for t in evaluate(r2, tracks, now)] == [1, 2]
    assert [t["id"] for t in evaluate(CrateRules(played="never"), tracks, now)] == [2, 4] or \
        {t["id"] for t in evaluate(CrateRules(played="never"), tracks, now)} == {2, 4}
    assert {t["id"] for t in evaluate(CrateRules(played="not_since", played_days=365), tracks, now)} == {1, 2, 4}
    assert {t["id"] for t in evaluate(CrateRules(played="since", played_days=30), tracks, now)} == {3}
    assert {t["id"] for t in evaluate(CrateRules(added_days=30), tracks, now)} == {1}
    assert {t["id"] for t in evaluate(CrateRules(formats=[".flac"]), tracks, now)} == {4}
    assert {t["id"] for t in evaluate(CrateRules(energy_min=60), tracks, now)} == {1}
    assert len(evaluate(CrateRules(limit=2), tracks, now)) == 2
    assert "Deep House" in r.describe() and CrateRules().describe() == "All songs"
    assert CrateRules.from_json('{"bpm_min": 100, "unknown": 1}').bpm_min == 100
    order = harmonic_order(tracks[:2] + tracks[3:])
    assert len(order) == 3


def test_crate_saved_in_library(library):
    from djmv.crates import CrateRules

    cid = library.save_crate("Peak", CrateRules(heat=["red"]).to_json())
    library.save_crate("Peak time", CrateRules(heat=["red"], bpm_min=125).to_json(), cid)
    cs = library.crates()
    assert len(cs) == 1 and cs[0]["name"] == "Peak time"
    assert CrateRules.from_json(cs[0]["rules"]).bpm_min == 125
    library.delete_crate(cid)
    assert library.crates() == []


def test_exports_parse_back(tmp_path):
    from djmv.crates import build_serato_crate, safe_name, write_m3u8, write_rekordbox_xml, write_traktor_nml, \
        write_vdjfolder
    from djmv.djapps.serato import parse_fields, text

    tracks = [T(1, "8A", 124.0, artist="DJ & Nova", title='Warehouse "Live"', path="D:\\Music\\House\\a b.mp3"),
              T(2, "5B", 98.5, artist="MC", title="Boom", path="D:\\Music\\Hip Hop\\ç.flac", ext=".flac")]
    m3u = write_m3u8(str(tmp_path / "c.m3u8"), tracks)
    lines = open(m3u, encoding="utf-8-sig").read().splitlines()
    assert lines[0] == "#EXTM3U" and lines[2] == tracks[0]["path"]

    vdj = ET.parse(write_vdjfolder(str(tmp_path / "c.vdjfolder"), tracks)).getroot()
    songs = vdj.findall("song")
    assert vdj.tag == "VirtualFolder" and songs[0].get("path") == tracks[0]["path"]
    assert songs[0].get("artist") == "DJ & Nova" and songs[1].get("idx") == "1"

    rb = ET.parse(write_rekordbox_xml(str(tmp_path / "rb.xml"), [("Crate A", tracks), ("Crate B", tracks[:1])])).getroot()
    coll = rb.find("COLLECTION")
    assert coll.get("Entries") == "2" and len(coll) == 2
    t0 = coll[0]
    assert t0.get("Location") == "file://localhost/D:/Music/House/a%20b.mp3" and t0.get("Tonality") == "Am"
    assert t0.get("AverageBpm") == "124.00"
    nodes = rb.find("PLAYLISTS")[0][0]
    assert [n.get("Name") for n in nodes] == ["Crate A", "Crate B"] and nodes[0][1].get("Key") == "2"

    nml = ET.parse(write_traktor_nml(str(tmp_path / "t.nml"), "Crate A", tracks)).getroot()
    loc = nml.find("COLLECTION/ENTRY/LOCATION")
    assert loc.get("VOLUME") == "D:" and loc.get("DIR") == "/:Music/:House/:" and loc.get("FILE") == "a b.mp3"
    keys = [e.get("KEY") for e in nml.iter("PRIMARYKEY")]
    assert keys == ["D:/:Music/:House/:a b.mp3", "D:/:Music/:Hip Hop/:ç.flac"]

    fields = parse_fields(build_serato_crate(["Music/House/a b.mp3", "Music/x.mp3"]))
    assert text(fields[0][1]) == "1.0/Serato ScratchLive Crate"
    paths = [text(v[0][1]) for k, v in fields if k == "otrk"]
    assert paths == ["Music/House/a b.mp3", "Music/x.mp3"]
    assert safe_name('Peak: "time"?') == "Peak- -time--"


def test_export_crate_per_app(tmp_path, monkeypatch):
    from djmv.crates import export_crate
    from djmv.settings import Settings

    s = Settings()
    s.exports_dir = str(tmp_path / "exports")
    vdj_home = tmp_path / "VirtualDJ"
    vdj_home.mkdir()
    (vdj_home / "database.xml").write_text("<VirtualDJ_Database/>")
    serato = tmp_path / "_Serato_"
    serato.mkdir()
    (serato / "database V2").write_bytes(b"")
    tracks = [T(1, "8A", 124, path=str(tmp_path / "m" / "a.mp3"))]
    rep = export_crate("Peak", tracks, ["virtualdj", "serato", "rekordbox", "traktor", "engine"], s,
                       {"virtualdj": [str(vdj_home / "database.xml")], "serato": [str(serato / "database V2")]})
    names = sorted(os.path.basename(f) for f in rep.files)
    assert "Peak.vdjfolder" in names and "Peak.crate" in names
    assert "Peak (rekordbox).xml" in names and "Peak (Traktor).nml" in names and "Peak (Engine DJ).m3u8" in names
    assert os.path.isfile(vdj_home / "MyLists" / "Peak.vdjfolder")
    assert os.path.isfile(serato / "Subcrates" / "Peak.crate")
    assert len(rep.messages) == 5
    # No VirtualDJ folder found: falls back to the exports folder
    rep2 = export_crate("Peak", tracks, ["virtualdj"], s, {})
    assert rep2.files[0].startswith(s.exports_dir)
