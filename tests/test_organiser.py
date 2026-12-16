import os
import shutil

import pytest

from djmv.genres import assign_genre, undo_genre_batch
from djmv.model import enrich
from djmv.organiser import executor
from djmv.organiser.executor import apply_plan, move_file, recover_interrupted, undo_batch
from djmv.organiser.naming import MAX_PATH, file_name, folder_value, main_artist, sanitize
from djmv.organiser.planner import IN_PLACE, MISSING, RENAMED, plan_moves, summarise
from djmv.settings import Settings
from djmv.tags import read_file


def test_sanitize_windows_names():
    assert sanitize('AC/DC: Live? "Best" <of> *|') == "AC-DC - Live 'Best' (of) -"
    assert sanitize("CON") == "_CON"
    assert sanitize("nul.txt") == "_nul.txt"
    assert sanitize("Trailing dots...") == "Trailing dots"
    assert sanitize("   ") == "Unknown"
    assert sanitize("x" * 300) == "x" * 100
    assert sanitize("tab\tand\nnewline") == "tabandnewline"


def test_main_artist():
    assert main_artist("Lulu feat. Ken") == "Lulu"
    assert main_artist("Lulu ft. Ken") == "Lulu"
    assert main_artist("Lulu (feat. Ken)") == "Lulu"
    assert main_artist("Lulu featuring Ken") == "Lulu"
    assert main_artist("Lulu feat. Ken", strip_featuring=False) == "Lulu feat. Ken"
    assert main_artist("Earth, Wind & Fire") == "Earth, Wind & Fire"


def test_folder_values():
    s = Settings()
    t = dict(path="C:/x/a.mp3", genre="House; Deep House", year=1997, artist="Lulu feat. Ken", album="Days",
             albumartist=None, bpm=124.4, key_camelot="8A", heat="red", ext=".mp3", label=None)
    assert folder_value(t, "genre", s) == "House"
    assert folder_value(t, "decade", s) == "1990s"
    assert folder_value(t, "artist", s) == "Lulu"
    assert folder_value(t, "letter", s) == "L"
    assert folder_value(t, "bpm", s) == "120-129 BPM"
    assert folder_value(t, "key", s) == "08A"
    assert folder_value(t, "heat", s) == "Red"
    assert folder_value(t, "format", s) == "MP3"
    assert folder_value(t, "label", s) == "Unknown Label"
    assert folder_value(dict(t, artist="The Beatles"), "letter", s) == "B"
    assert folder_value(dict(t, artist="2Pac"), "letter", s) == "0-9"
    assert folder_value(dict(t, albumartist="Various Artists"), "artist", s) == "Various Artists"
    assert folder_value(dict(t, genre=None, year=None), "genre", s) == "Unknown Genre"
    s2 = Settings(primary_genre_only=False)
    assert folder_value(t, "genre", s2) == "House; Deep House"


def test_file_name_modes():
    t = dict(path="/m/orig name.MP3", title="Song: One", artist="DJ X", track_no=3)
    assert file_name(t, Settings(filename_mode="keep")) == "orig name.mp3"
    assert file_name(t, Settings(filename_mode="artist_title")) == "DJ X - Song - One.mp3"
    assert file_name(t, Settings(filename_mode="track_title")) == "03 - Song - One.mp3"


def _plan(lib, root, dest, levels=("genre", "decade", "artist", "album"), **kw):
    s = Settings(**kw)
    tracks = lib.all_tracks()
    enrich(tracks, s)
    return plan_moves(tracks, dest, list(levels), s), tracks, s


def test_plan_preview_does_not_touch_disk(scanned, tmp_path):
    root, paths, lib = scanned
    dest = str(tmp_path / "Organised")
    plan, _t, _s = _plan(lib, root, dest)
    assert not os.path.exists(dest)
    assert all(os.path.exists(p) for p in paths)
    by_src = {os.path.basename(m.src): m for m in plan}
    m = by_src["techno_banger.mp3"]
    assert m.dst == os.path.join(dest, "Techno", "2010s", "DJ Nova", "Night Shift", "techno_banger.mp3")
    assert by_src["house_groove.flac"].dst.startswith(os.path.join(dest, "House", "2000s", "Lulu"))
    assert os.path.join("EDM", "2020s", "Various Artists", "Club Hits 2020") in by_src["comp1.mp3"].dst
    assert os.path.join("Unknown Genre", "Unknown Decade", "Unknown Artist") in by_src["no_tags.mp3"].dst


def test_plan_clashes_and_duplicates(scanned, tmp_path):
    root, paths, lib = scanned
    dest = str(tmp_path / "Organised")
    # Two songs that land on the same name, plus an existing file at the destination.
    plan, tracks, s = _plan(lib, root, dest, levels=("genre",), filename_mode="artist_title")
    target = [m for m in plan if os.path.basename(m.src) == "comp1.mp3"][0].dst
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copy(paths[5], target)  # same size as comp1 -> possible duplicate
    plan = plan_moves(tracks, dest, ["genre"], s)
    m = [m for m in plan if os.path.basename(m.src) == "comp1.mp3"][0]
    assert m.status == RENAMED and m.dst.endswith("(2).mp3")
    assert any("duplicate" in n for n in m.notes)

    # Same destination name for two different sources
    t2 = [dict(t) for t in tracks[:2]]
    t2[1]["title"], t2[1]["artist"] = t2[0]["title"], t2[0]["artist"]
    t2[1]["path"] = t2[1]["path"]
    s2 = Settings(filename_mode="artist_title")
    for t in t2:
        t["genre"] = "Same"
        t["ext"] = os.path.splitext(t["path"])[1]
    p2 = plan_moves(t2, dest, ["genre"], s2)
    names = {os.path.splitext(os.path.basename(m.dst))[0] for m in p2}
    assert len(names) == 2


def test_plan_in_place_and_missing(scanned, tmp_path):
    root, paths, lib = scanned
    dest = str(tmp_path / "Organised")
    plan, tracks, s = _plan(lib, root, dest)
    apply_plan(lib, plan, "first", ["genre"])
    tracks = lib.all_tracks()
    enrich(tracks, s)
    os.remove(tracks[0]["path"])
    plan2 = plan_moves(tracks, dest, ["genre", "decade", "artist", "album"], s)
    counts = summarise(plan2)
    assert counts.get(MISSING) == 1
    assert counts.get(IN_PLACE) == len(paths) - 1


def test_long_paths_are_shortened(scanned, tmp_path):
    root, _paths, lib = scanned
    tracks = lib.all_tracks()
    s = Settings()
    enrich(tracks, s)
    for t in tracks:
        t["album"] = "A" * 99
        t["artist"] = "B" * 99
        t["albumartist"] = None
    dest = str(tmp_path / ("deep" * 10))
    plan = plan_moves(tracks, dest, ["artist", "album"], s)
    assert all(len(m.dst) <= MAX_PATH for m in plan)
    assert any(m.status == "shortened" for m in plan)


def test_apply_and_undo_roundtrip(scanned, tmp_path):
    root, paths, lib = scanned
    dest = str(tmp_path / "Organised")
    plan, _t, _s = _plan(lib, root, dest)
    before = {p: open(p, "rb").read() for p in paths}
    res = apply_plan(lib, plan, "test batch", ["genre"], protected_dirs={root, dest})
    assert res.moved == len(paths) and res.failed == 0
    for m in plan:
        assert not os.path.exists(m.src)
        assert os.path.exists(m.dst)
    # Library paths follow the files
    for t in lib.all_tracks():
        assert t["path"].startswith(dest)
    # Artwork copied next to the compilation, originals untouched
    comp_dir = os.path.dirname([m.dst for m in plan if m.src.endswith("comp1.mp3")][0])
    assert os.path.exists(os.path.join(comp_dir, "cover.jpg"))
    # Old folders that are now empty were removed, the one with artwork kept
    assert not os.path.exists(os.path.join(root, "Downloads"))
    assert os.path.exists(os.path.join(root, "Comps", "cover.jpg"))
    assert os.path.isdir(root)

    batch = lib.batches()[0]
    assert batch["status"] == "done" and batch["moved"] == len(paths)

    u = undo_batch(lib, res.batch_id, protected_dirs={root, dest})
    assert u.moved == len(paths) and u.failed == 0
    for p in paths:
        assert open(p, "rb").read() == before[p]
    assert not os.path.exists(os.path.join(comp_dir, "cover.jpg"))
    assert not os.path.exists(os.path.join(dest, "Techno"))
    assert {t["path"] for t in lib.all_tracks()} == set(paths)
    assert lib.batches()[0]["status"] == "undone"


def test_never_overwrites(tmp_path):
    a = tmp_path / "a.mp3"
    b = tmp_path / "dest" / "a.mp3"
    a.write_bytes(b"new")
    b.parent.mkdir()
    b.write_bytes(b"existing")
    final = move_file(str(a), str(b))
    assert final.endswith("a (2).mp3")
    assert b.read_bytes() == b"existing"
    assert open(final, "rb").read() == b"new"


def test_cross_drive_move_verifies_copy(tmp_path, monkeypatch):
    a = tmp_path / "src" / "song.mp3"
    a.parent.mkdir()
    a.write_bytes(b"x" * 5000)
    dst = tmp_path / "other" / "song.mp3"

    real_stat = os.stat

    class FakeStat:
        def __init__(self, st, dev):
            self._st, self.st_dev = st, dev

        def __getattr__(self, k):
            return getattr(self._st, k)

    def fake_stat(p, *args, **kw):
        st = real_stat(p, *args, **kw)
        return FakeStat(st, 1 if "src" in str(p) else 2)

    monkeypatch.setattr(executor.os, "stat", fake_stat)
    final = move_file(str(a), str(dst))
    assert not a.exists() and open(final, "rb").read() == b"x" * 5000
    assert not os.path.exists(str(dst) + ".djmv-part")


def test_undo_refuses_to_overwrite(scanned, tmp_path):
    root, paths, lib = scanned
    dest = str(tmp_path / "Organised")
    plan, _t, _s = _plan(lib, root, dest)
    res = apply_plan(lib, plan, "b", ["genre"], remove_empty=False)
    # Put a different file where one original was
    with open(paths[0], "wb") as f:
        f.write(b"someone else's file")
    u = undo_batch(lib, res.batch_id)
    assert u.failed == 1 and u.moved == len(paths) - 1
    assert open(paths[0], "rb").read() == b"someone else's file"
    assert lib.batches()[0]["status"] == "partly undone"


def test_stop_midway_and_recover(scanned, tmp_path):
    root, paths, lib = scanned
    dest = str(tmp_path / "Organised")
    plan, _t, _s = _plan(lib, root, dest)
    n = {"i": 0}

    def stop():
        n["i"] += 1
        return n["i"] > 3

    res = apply_plan(lib, plan, "b", ["genre"], should_stop=stop)
    assert res.stopped and res.moved == 3
    assert lib.batches()[0]["status"] == "partial"

    # Simulate a crash: a batch left 'applying' with one move done on disk but not journaled.
    bid = lib.create_batch("organise", "crashed")
    t = [t for t in lib.all_tracks() if not t["path"].startswith(dest)][0]
    newp = os.path.join(dest, "crash", os.path.basename(t["path"]))
    with lib.tx() as c:
        c.execute("INSERT INTO moves(batch_id, track_id, src, dst, status) VALUES (?, ?, ?, ?, 'pending')",
                  (bid, t["id"], t["path"], newp))
    os.makedirs(os.path.dirname(newp))
    os.rename(t["path"], newp)
    assert recover_interrupted(lib) == 1
    assert lib.track(t["id"])["path"] == newp
    u = undo_batch(lib, bid)
    assert u.moved == 1 and os.path.exists(t["path"])


def test_genre_assign_and_undo(scanned):
    _root, paths, lib = scanned
    ids = [t["id"] for t in lib.all_tracks()]
    old = {t["id"]: t["genre"] for t in lib.all_tracks()}
    res = assign_genre(lib, ids, "Afro House")
    assert res.changed == len(ids) and res.failed == 0
    assert all(read_file(t["path"])["genre"] == "Afro House" for t in lib.all_tracks())
    assert all(t["genre"] == "Afro House" for t in lib.all_tracks())
    u = undo_genre_batch(lib, res.batch_id)
    assert u.changed == len(ids)
    for t in lib.all_tracks():
        assert (t["genre"] or None) == (old[t["id"]] or None)


def test_genre_undo_after_move(scanned, tmp_path):
    root, _paths, lib = scanned
    ids = [t["id"] for t in lib.all_tracks()]
    res = assign_genre(lib, ids[:2], "Gqom")
    plan, _t, _s = _plan(lib, root, str(tmp_path / "Org"))
    apply_plan(lib, plan, "b", ["genre"])
    u = undo_genre_batch(lib, res.batch_id)
    assert u.failed == 0 and u.changed == 2
