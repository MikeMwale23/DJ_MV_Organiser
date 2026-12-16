import os
import time

from djmv.scanner import scan_folders
from djmv.tags import parse_bpm, parse_year, read_file, split_genres, write_genre


def test_read_tags_each_format(sample_lib):
    root, paths = sample_lib
    rows = {os.path.basename(p): read_file(p) for p in paths}
    assert rows["techno_banger.mp3"]["artist"] == "DJ Nova"
    assert rows["techno_banger.mp3"]["genre"] == "Techno"
    assert rows["techno_banger.mp3"]["year"] == 2019
    assert rows["house_groove.flac"]["genre"] == "House; Deep House"
    assert rows["hiphop_classic.wav"]["album"] == "Golden Era"
    assert rows["ambient_intro.ogg"]["title"] == "Dawn"
    assert rows["comp1.mp3"]["albumartist"] == "Various Artists"
    # Untagged file falls back to the file name for the title.
    assert rows["no_tags.mp3"]["title"] == "no_tags"
    assert rows["no_tags.mp3"]["genre"] is None
    assert all(r["duration"] and r["duration"] > 10 for r in rows.values())


def test_write_genre_each_format(sample_lib):
    _root, paths = sample_lib
    for p in paths:
        write_genre(p, "Amapiano")
        assert read_file(p)["genre"] == "Amapiano", p
    # Other tags survive
    techno = [p for p in paths if p.endswith("techno_banger.mp3")][0]
    assert read_file(techno)["artist"] == "DJ Nova"


def test_helpers():
    assert parse_year("1997-05-01") == 1997
    assert parse_year("Released 2004") == 2004
    assert parse_year("unknown") is None
    assert parse_bpm("128") == 128
    assert parse_bpm("127,5") == 127.5
    assert parse_bpm("0") is None
    assert split_genres("House; Deep House") == ["House", "Deep House"]
    assert split_genres("Hip-Hop/Rap") == ["Hip-Hop", "Rap"]


def test_scan_add_change_missing(sample_lib, library):
    root, paths = sample_lib
    r1 = scan_folders(library, [root])
    assert r1.found == len(paths) and r1.added == len(paths) and not r1.errors
    assert library.count_tracks() == len(paths)

    r2 = scan_folders(library, [root])
    assert r2.unchanged == len(paths) and r2.added == 0

    # Change one file, delete another, add a new one
    changed = paths[0]
    write_genre(changed, "Minimal")
    os.utime(changed, (time.time() + 5, time.time() + 5))
    gone = paths[1]
    os.rename(gone, gone + ".bak")
    import shutil
    new = os.path.join(root, "Downloads", "copy.mp3")
    shutil.copy(paths[4], new)
    r3 = scan_folders(library, [root])
    assert r3.updated == 1 and r3.added == 1 and r3.missing == 1
    assert library.track_by_path(changed)["genre"] == "Minimal"
    assert library.count_tracks() == len(paths)  # one missing, one added


def test_scan_missing_folder(library, tmp_path):
    r = scan_folders(library, [str(tmp_path / "nope")])
    assert r.errors and r.found == 0
