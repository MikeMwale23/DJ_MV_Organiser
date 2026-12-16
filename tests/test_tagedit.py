import os
import shutil
import struct
import subprocess
import zlib

import pytest


def png_bytes(w=4, h=4, rgb=(200, 30, 30)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _files(scanned):
    root, paths, lib = scanned
    return {os.path.basename(p): p for p in paths}, lib


def test_write_tags_every_format_roundtrip(scanned):
    from djmv.tags import current_values, read_file, write_tags

    files, _ = _files(scanned)
    vals = dict(title="New Title", artist="Néo Artist", album="Album X", albumartist="AA", genre="Amapiano",
                year="2021", track_no=7, label="Label Y", comment="Peak time", bpm=127.5, key="8A")
    for name in ("techno_banger.mp3", "house_groove.flac", "hiphop_classic.wav", "ambient_intro.ogg", "no_tags.mp3"):
        p = files[name]
        write_tags(p, vals)
        row = read_file(p)
        cv = current_values(row)
        assert cv["title"] == "New Title" and cv["artist"] == "Néo Artist", name
        assert cv["genre"] == "Amapiano" and cv["label"] == "Label Y" and cv["comment"] == "Peak time", name
        assert row["year"] == 2021 and row["track_no"] == 7 and row["tag_bpm"] == 127.5, name
        assert cv["key"] == "8A", name
        # Removing a field
        write_tags(p, {"comment": None, "label": ""})
        cv = current_values(read_file(p))
        assert cv["comment"] is None and cv["label"] is None and cv["title"] == "New Title", name


def test_m4a_tags_and_art(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not available to make an M4A")
    p = str(tmp_path / "a.m4a")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:a", "aac", p], check=True)
    from djmv.tags import current_values, read_art, read_file, write_art, write_tags

    write_tags(p, dict(title="T", artist="A", bpm=124, key="Am", label="L", track_no=3, year="1999"))
    cv = current_values(read_file(p))
    assert cv["title"] == "T" and cv["key"] == "Am" and cv["label"] == "L"
    row = read_file(p)
    assert row["tag_bpm"] == 124 and row["track_no"] == 3 and row["year"] == 1999 and row["has_art"] == 0
    img = png_bytes()
    write_art(p, img)
    assert read_art(p) == img and read_file(p)["has_art"] == 1
    write_art(p, None)
    assert read_art(p) is None


def test_art_every_format(scanned):
    from djmv.tags import read_art, read_file, write_art

    files, _ = _files(scanned)
    img = png_bytes()
    for name in ("techno_banger.mp3", "house_groove.flac", "hiphop_classic.wav", "ambient_intro.ogg"):
        p = files[name]
        assert read_art(p) is None
        write_art(p, img)
        assert read_art(p) == img, name
        assert read_file(p)["has_art"] == 1
        img2 = png_bytes(rgb=(0, 0, 255))
        write_art(p, img2)
        assert read_art(p) == img2, name
        write_art(p, None)
        assert read_art(p) is None, name


def test_folder_art(scanned):
    from djmv.tags import folder_art

    root, paths, _ = scanned
    assert folder_art(os.path.join(root, "Comps")).endswith("cover.jpg")
    assert folder_art(os.path.join(root, "Downloads")) is None


def test_tag_batch_apply_and_undo_keeps_analysis(scanned):
    from djmv.tagedit import ART, apply_tag_edits, batch_edits, tag_batches, undo_tag_batch
    from djmv.tags import read_art

    files, lib = _files(scanned)
    tracks = {os.path.basename(t["path"]): t for t in lib.all_tracks()}
    t1, t2 = tracks["techno_banger.mp3"], tracks["house_groove.flac"]
    # Pretend both were analysed: tag edits must not make them need analysis again.
    lib.save_analysis([(t["id"], {"bpm": 128, "size": t["size"], "mtime": t["mtime"], "version": 2})
                       for t in (t1, t2)])
    assert not lib.tracks_needing_analysis(2) or all(
        tid not in (t1["id"], t2["id"]) for tid, _ in lib.tracks_needing_analysis(2))
    img = png_bytes()
    res = apply_tag_edits(lib, {
        t1["id"]: {"genre": "Afro House", "year": "2020", ART: img},
        t2["id"]: {"genre": "House; Deep House", ART: img},   # genre unchanged, art new
    }, "bulk", "Test edit")
    assert res.changed == 2 and res.failed == 0
    assert lib.track(t1["id"])["genre"] == "Afro House" and lib.track(t1["id"])["has_art"] == 1
    assert read_art(t2["path"]) == img
    need = {tid for tid, _ in lib.tracks_needing_analysis(2)}
    assert t1["id"] not in need and t2["id"] not in need
    edits = batch_edits(lib, res.batch_id)
    assert {e["track_id"] for e in edits} == {t1["id"], t2["id"]}
    assert "genre" not in edits[1]["new"] or edits[1]["track_id"] == t1["id"]
    # No-op batch
    res2 = apply_tag_edits(lib, {t1["id"]: {"genre": "Afro House"}}, "bulk", "Same again")
    assert res2.changed == 0 and res2.unchanged == 1
    # Undo
    u = undo_tag_batch(lib, res.batch_id)
    assert u.changed == 2 and u.failed == 0
    assert lib.track(t1["id"])["genre"] == "Techno" and lib.track(t1["id"])["year"] == 2019
    assert read_art(t1["path"]) is None and read_art(t2["path"]) is None
    assert [b for b in tag_batches(lib) if b["id"] == res.batch_id][0]["undone"] == 1


def test_undo_restores_previous_art(scanned):
    from djmv.tagedit import ART, apply_tag_edits, undo_tag_batch
    from djmv.tags import read_art, write_art

    files, lib = _files(scanned)
    t = [x for x in lib.all_tracks() if x["path"].endswith("comp1.mp3")][0]
    old = png_bytes(rgb=(1, 2, 3))
    write_art(t["path"], old)
    new = png_bytes(rgb=(9, 9, 9))
    res = apply_tag_edits(lib, {t["id"]: {ART: new}}, "art", "Cover")
    assert read_art(t["path"]) == new
    undo_tag_batch(lib, res.batch_id)
    assert read_art(t["path"]) == old


def test_overrides(scanned):
    from djmv.model import enrich
    from djmv.settings import Settings

    _, lib = _files(scanned)
    t = lib.all_tracks()[0]
    lib.set_override(t["id"], bpm=64.0)
    lib.set_override(t["id"], camelot="11B")
    tr = [x for x in lib.all_tracks() if x["id"] == t["id"]]
    enrich(tr, Settings())
    assert tr[0]["bpm"] == 64.0 and tr[0]["key_camelot"] == "11B"
    lib.set_override(t["id"], clear_bpm=True, clear_key=True)
    assert not lib.query("SELECT * FROM overrides")


def test_old_database_is_migrated(tmp_path):
    import sqlite3

    from djmv.db import Library

    p = str(tmp_path / "old.db")
    con = sqlite3.connect(p)
    con.executescript("""CREATE TABLE tracks (id INTEGER PRIMARY KEY, path TEXT NOT NULL, path_key TEXT NOT NULL UNIQUE,
        folder TEXT, filename TEXT, ext TEXT, size INTEGER, mtime REAL, title TEXT, artist TEXT, album TEXT,
        albumartist TEXT, genre TEXT, year INTEGER, date_tag TEXT, track_no INTEGER, disc_no INTEGER,
        duration REAL, bitrate INTEGER, sample_rate INTEGER, tag_bpm REAL, tag_key TEXT, comment TEXT,
        label TEXT, compilation INTEGER DEFAULT 0, added_at REAL, last_seen REAL, missing INTEGER DEFAULT 0);
        CREATE TABLE analysis (track_id INTEGER PRIMARY KEY, bpm REAL, bpm_confidence REAL, key TEXT,
        camelot TEXT, key_confidence REAL, energy REAL, danceability REAL, heat_score REAL, loudness_db REAL,
        bass_ratio REAL, brightness REAL, pulse_clarity REAL, onset_rate REAL, size INTEGER, mtime REAL,
        analysed_at REAL, version INTEGER, error TEXT);""")
    con.commit()
    con.close()
    lib = Library(p)
    cols = {r[1] for r in lib.query("PRAGMA table_info(analysis)")}
    assert {"lufs", "key_candidates"} <= cols
    assert "has_art" in {r[1] for r in lib.query("PRAGMA table_info(tracks)")}
    assert lib.all_tracks() == []
    lib.close()
