import os
import sqlite3
import struct

import pytest

from djmv.djapps import APPS, import_history, make_dj_sync, update_dj_paths
from djmv.djapps.base import PathMap
from djmv.djapps.rekordbox import location_to_path, path_to_location
from djmv.djapps.serato import build_fields, enc_text, parse_fields, text
from djmv.djapps.traktor import nml_to_path, path_to_key, path_to_nml
from djmv.model import enrich
from djmv.organiser.executor import apply_plan, undo_batch
from djmv.organiser.planner import plan_moves
from djmv.settings import Settings


def esc(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def make_vdj(home, paths, extra_unknown="/elsewhere/unknown.mp3"):
    os.makedirs(home, exist_ok=True)
    songs = []
    for i, p in enumerate(paths + [extra_unknown]):
        songs.append(
            f' <Song FilePath="{esc(p)}" FileSize="1234" Flag="1">\r\n'
            f'  <Tags Author="A{i}" Title="T{i} &amp; co" Genre="X" />\r\n'
            f'  <Infos SongLength="200.5" FirstSeen="1600000000" FirstPlay="1600000100" '
            f'LastPlay="{1700000000 + i}" PlayCount="{i + 1}" />\r\n'
            f'  <Scan Version="801" Bpm="0.468750" Key="Am" Flag="32768" />\r\n'
            f'  <Poi Name="Drop" Pos="64.5" Num="1" Type="cue" />\r\n'
            f' </Song>\r\n'
        )
    xml = '<?xml version="1.0" encoding="UTF-8"?>\r\n<VirtualDJ_Database Version="8.2">\r\n' + "".join(songs) + "</VirtualDJ_Database>\r\n"
    db = os.path.join(home, "database.xml")
    with open(db, "w", encoding="utf-8", newline="") as f:
        f.write(xml)
    os.makedirs(os.path.join(home, "Playlists"))
    with open(os.path.join(home, "Playlists", "party.m3u"), "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n" + "\n".join(paths[:2]) + "\n")
    os.makedirs(os.path.join(home, "MyLists"))
    with open(os.path.join(home, "MyLists", "fav.vdjfolder"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<VirtualFolder>\n'
                + "".join(f' <song path="{esc(p)}" size="1" songlength="200" />\n' for p in paths[:3])
                + "</VirtualFolder>\n")
    hist = os.path.join(home, "History", "2024", "05")
    os.makedirs(hist)
    with open(os.path.join(hist, "2024-05-17.m3u"), "w", encoding="utf-8") as f:
        f.write("#EXTVDJ:<time>22:10</time><lastplaytime>1715983800</lastplaytime>\n" + paths[0] + "\n"
                + "#EXTVDJ:<time>22:15</time>\n" + paths[1] + "\n")
    return db


def settings_for(app_id, path, **kw):
    return Settings(dj_apps_enabled=[app_id], dj_app_paths={app_id: path}, **kw)


def organise(lib, root, dest, settings):
    tracks = lib.all_tracks()
    enrich(tracks, settings)
    plan = plan_moves(tracks, dest, ["genre", "artist"], settings)
    res = apply_plan(lib, plan, "b", ["genre", "artist"], dj_sync=make_dj_sync(settings),
                     protected_dirs={root, dest})
    return plan, res


# --------------------------------------------------------------------- VirtualDJ
def test_virtualdj_history_and_path_update(scanned, tmp_path):
    root, paths, lib = scanned
    home = str(tmp_path / "VirtualDJ")
    db = make_vdj(home, paths)
    s = settings_for("virtualdj", home)

    summary = import_history(lib, s)
    d = summary.per_app["virtualdj"]
    assert d["matched"] == len(paths) and d["unmatched"] == 1 and d["events"] == 2
    t0 = lib.track_by_path(paths[0])
    assert t0["play_count"] == 1 and t0["last_played"] == pytest.approx(1715983800)
    assert lib.track_by_path(paths[3])["play_count"] == 4

    original = open(db, "rb").read()
    dest = str(tmp_path / "Organised")
    plan, res = organise(lib, root, dest, s)
    assert "VirtualDJ:" in res.dj_report and f"{len(paths)} song paths updated" in res.dj_report

    new = open(db, "rb").read()
    text_new = new.decode("utf-8")
    for m in plan:
        assert f'FilePath="{esc(m.dst)}"' in text_new
        assert f'FilePath="{esc(m.src)}"' not in text_new
    # Everything except the paths is byte-identical: cue points, play counts, CRLFs.
    assert text_new.count("<Poi ") == len(paths) + 1
    assert text_new.count("\r\n") == original.decode().count("\r\n")
    assert 'FilePath="/elsewhere/unknown.mp3"' in text_new
    stripped_old = original.decode()
    for m in plan:
        stripped_old = stripped_old.replace(f'"{esc(m.src)}"', f'"{esc(m.dst)}"')
    assert stripped_old == text_new
    # Backup exists and equals the original
    assert open(res.dj_report.split("Backup saved before changes: ")[1].split(" (+")[0].strip(), "rb").read() == original

    dst = {m.src: m.dst for m in plan}
    m3u = open(os.path.join(home, "Playlists", "party.m3u"), encoding="utf-8").read()
    assert dst[paths[0]] in m3u and paths[0] not in m3u and dst[paths[1]] in m3u
    vf = open(os.path.join(home, "MyLists", "fav.vdjfolder"), encoding="utf-8").read()
    assert esc(dst[paths[2]]) in vf
    hist = open(os.path.join(home, "History", "2024", "05", "2024-05-17.m3u"), encoding="utf-8").read()
    assert dst[paths[0]] in hist and "#EXTVDJ:<time>22:10</time>" in hist

    # Play history still matches after the move (paths re-read from the updated database)
    summary = import_history(lib, s)
    assert summary.per_app["virtualdj"]["matched"] == len(paths)

    # Undo puts VirtualDJ back as it was (paths only)
    undo_batch(lib, res.batch_id, dj_sync=make_dj_sync(s), protected_dirs={root, dest})
    assert open(db, "rb").read() == original


def test_virtualdj_refuses_while_running(scanned, tmp_path, monkeypatch):
    _root, paths, _lib = scanned
    home = str(tmp_path / "VirtualDJ")
    db = make_vdj(home, paths)
    monkeypatch.setattr(APPS["virtualdj"].__class__, "is_running", lambda self: True)
    before = open(db, "rb").read()
    reps = update_dj_paths({paths[0]: "/new/place.mp3"}, settings_for("virtualdj", home))
    assert reps[0].error and "open" in reps[0].error
    assert open(db, "rb").read() == before


def test_virtualdj_drive_relative_paths():
    v = APPS["virtualdj"]
    assert v.resolve("\\Music\\a.mp3", "D:\\VirtualDJ\\database.xml") in ("D:\\Music\\a.mp3", "\\Music\\a.mp3")


def test_pathmap_ignores_case_and_slashes():
    pm = PathMap({"C:\\Music\\Song.MP3": "D:\\New\\song.mp3"})
    assert pm.get("c:/music/song.mp3") == "D:\\New\\song.mp3"


# ------------------------------------------------------------------------ Traktor
def make_nml(path, songs):
    entries = []
    for p, count, last in songs:
        vol, d, f = path_to_nml(p)
        entries.append(
            f'<ENTRY MODIFIED_DATE="2024/1/1" TITLE="t" ARTIST="a"><LOCATION DIR="{esc(d)}" FILE="{esc(f)}" '
            f'VOLUME="{esc(vol)}" VOLUMEID="abc123"></LOCATION><INFO BITRATE="320000" PLAYCOUNT="{count}" '
            f'LAST_PLAYED="{last}" IMPORT_DATE="2023/1/1"></INFO><TEMPO BPM="128.000000"></TEMPO>'
            f'<CUE_V2 NAME="AutoGrid" START="10.0"></CUE_V2></ENTRY>'
        )
    keys = "".join(f'<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="{esc(path_to_key(p))}"></PRIMARYKEY></ENTRY>' for p, _c, _l in songs[:2])
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n<NML VERSION="19"><HEAD COMPANY="www.native-instruments.com" PROGRAM="Traktor"></HEAD>\n'
           f'<COLLECTION ENTRIES="{len(songs)}">' + "".join(entries) + '</COLLECTION>\n'
           '<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="1"><NODE TYPE="PLAYLIST" NAME="Set">'
           f'<PLAYLIST ENTRIES="2" TYPE="LIST">{keys}</PLAYLIST></NODE></SUBNODES></NODE></PLAYLISTS></NML>\n')
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)


def test_traktor_path_helpers():
    assert path_to_nml("C:\\Users\\me\\Music\\a b.mp3") == ("C:", "/:Users/:me/:Music/:", "a b.mp3")
    assert nml_to_path("C:", "/:Users/:me/:Music/:", "a b.mp3") == "C:\\Users\\me\\Music\\a b.mp3"
    assert path_to_key("D:\\x\\y.mp3") == "D:/:x/:y.mp3"


@pytest.mark.skipif(os.name != "nt", reason="Traktor stores Windows drive paths")
def test_traktor_roundtrip_windows(scanned, tmp_path):
    root, paths, lib = scanned
    folder = tmp_path / "Traktor 3.11.1"
    folder.mkdir()
    nml = str(folder / "collection.nml")
    make_nml(nml, [(p, i + 1, "2024/5/16") for i, p in enumerate(paths)])
    s = settings_for("traktor", str(folder))
    summary = import_history(lib, s)
    assert summary.per_app["traktor"]["matched"] == len(paths)
    dest = str(tmp_path / "Organised")
    plan, res = organise(lib, root, dest, s)
    txt = open(nml, encoding="utf-8").read()
    for m in plan:
        assert esc(path_to_nml(m.dst)[2]) in txt
    # The test playlist holds the first two songs: both playlist keys must point at the new locations
    moved = {os.path.normcase(m.src): m.dst for m in plan}
    for p in paths[:2]:
        new_key = esc(path_to_key(moved[os.path.normcase(p)]))
        assert f'KEY="{new_key}"' in txt
        assert f'KEY="{esc(path_to_key(p))}"' not in txt
    assert txt.count("<CUE_V2") == len(paths)


def test_traktor_rewrite_logic(tmp_path):
    """Run the rewrite with Windows-style paths on any OS (no file access needed)."""
    t = APPS["traktor"]
    nml = str(tmp_path / "collection.nml")
    songs = [("C:\\Music\\Old\\a.mp3", 3, "2024/5/16"), ("C:\\Music\\Old\\b & c.mp3", 0, "")]
    make_nml(nml, songs)
    h = t.read_history([nml])
    assert len(h.records) == 1 and h.records[0].path == "C:\\Music\\Old\\a.mp3" and h.records[0].play_count == 3
    rep = t.update_paths([nml], {"C:\\Music\\Old\\a.mp3": "D:\\Org\\House\\a.mp3",
                                 "C:\\Music\\Old\\b & c.mp3": "C:\\Org\\b & c.mp3"})
    assert rep.error is None and rep.changed == 4  # 2 locations + 2 playlist keys
    txt = open(nml, encoding="utf-8").read()
    assert 'DIR="/:Org/:House/:" FILE="a.mp3" VOLUME="D:" VOLUMEID=""' in txt
    assert 'FILE="b &amp; c.mp3" VOLUME="C:" VOLUMEID="abc123"' in txt
    assert 'KEY="D:/:Org/:House/:a.mp3"' in txt
    assert t.read_history([nml]).records[0].path == "D:\\Org\\House\\a.mp3"


# ------------------------------------------------------------------------- Serato
def serato_db(paths_stored):
    fields = [("vrsn", enc_text("2.0/Serato Scratch LIVE Database"))]
    for i, p in enumerate(paths_stored):
        fields.append(("otrk", [("ttyp", enc_text("mp3")), ("pfil", enc_text(p)), ("tsng", enc_text(f"Song {i}")),
                                ("uadd", struct.pack(">I", 1600000000)), ("bply", b"\x01" if i % 2 == 0 else b"\x00")]))
    return build_fields(fields)


def test_serato_parse_build_roundtrip():
    data = serato_db(["Users/me/Music/a.mp3", "Users/me/Music/b.mp3"])
    assert build_fields(parse_fields(data)) == data
    recs = [v for t, v in parse_fields(data) if t == "otrk"]
    assert text(dict(recs[0])["pfil"]) == "Users/me/Music/a.mp3"


def test_serato_history_and_rewrite(scanned, tmp_path):
    root, paths, lib = scanned
    serato_dir = tmp_path / "_Serato_"
    (serato_dir / "Subcrates").mkdir(parents=True)
    stored = [p.lstrip("/") if os.name != "nt" else os.path.splitdrive(p)[1].lstrip("\\").replace("\\", "/") for p in paths]
    db = str(serato_dir / "database V2")
    open(db, "wb").write(serato_db(stored))
    crate = build_fields([("vrsn", enc_text("1.0/Serato ScratchLive Crate")),
                          ("osrt", build_fields([("tvcn", enc_text("song"))])),
                          ("otrk", [("ptrk", enc_text(stored[0]))])])
    open(serato_dir / "Subcrates" / "Warmup.crate", "wb").write(crate)
    s = settings_for("serato", str(serato_dir))
    summary = import_history(lib, s)
    assert summary.per_app["serato"]["matched"] == (len(paths) + 1) // 2
    dest = str(tmp_path / "Organised")
    plan, res = organise(lib, root, dest, s)
    assert "Serato DJ:" in res.dj_report and "Couldn't" not in res.dj_report
    recs = [dict(v) for t, v in parse_fields(open(db, "rb").read()) if t == "otrk"]
    new_paths = {APPS["serato"].resolve(text(r["pfil"]), db) for r in recs}
    assert new_paths == {m.dst for m in plan}
    crate_recs = [dict(v) for t, v in parse_fields(open(serato_dir / "Subcrates" / "Warmup.crate", "rb").read()) if t == "otrk"]
    assert APPS["serato"].resolve(text(crate_recs[0]["ptrk"]), db) == {m.src: m.dst for m in plan}[paths[0]]
    # Fields we don't touch are kept byte for byte
    assert recs[0]["uadd"] == struct.pack(">I", 1600000000)


# ---------------------------------------------------------------------- Engine DJ
def test_engine_history_and_rewrite(scanned, tmp_path):
    root, paths, lib = scanned
    lib_root = tmp_path / "Engine Library"
    (lib_root / "Database2").mkdir(parents=True)
    db = str(lib_root / "Database2" / "m.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE Track (id INTEGER PRIMARY KEY, path TEXT, filename TEXT, title TEXT, "
                 "timeLastPlayed INTEGER, isPlayed INTEGER)")
    for i, p in enumerate(paths):
        rel = os.path.relpath(p, str(lib_root)).replace("\\", "/")
        conn.execute("INSERT INTO Track(path, filename, title, timeLastPlayed, isPlayed) VALUES (?,?,?,?,?)",
                     (rel, os.path.basename(p), f"t{i}", 1700000000 if i < 3 else None, 1 if i < 3 else 0))
    conn.commit()
    conn.close()
    s = settings_for("engine", db)
    summary = import_history(lib, s)
    assert summary.per_app["engine"]["matched"] == 3
    dest = str(tmp_path / "Organised")
    plan, res = organise(lib, root, dest, s)
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT path, filename FROM Track ORDER BY id").fetchall()
    conn.close()
    e = APPS["engine"]
    assert {e.resolve(r[0], db) for r in rows} == {os.path.normpath(m.dst) for m in plan}
    assert all(not r[0].startswith("/") and "\\" not in r[0] for r in rows)  # relative, forward slashes


# ------------------------------------------------------------------------- DJUCED
def test_djuced_detection_and_rewrite(scanned, tmp_path):
    root, paths, lib = scanned
    db = str(tmp_path / "DJUCED.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
    conn.execute("CREATE TABLE tracks (id INTEGER PRIMARY KEY, absolutepath TEXT, title TEXT, playcount INTEGER, lastplayed TEXT)")
    for i, p in enumerate(paths):
        conn.execute("INSERT INTO tracks(absolutepath, title, playcount, lastplayed) VALUES (?,?,?,?)",
                     (p, f"t{i}", i, "2024-05-16 22:00:00" if i else None))
    conn.commit()
    conn.close()
    s = settings_for("djuced", db)
    summary = import_history(lib, s)
    assert summary.per_app["djuced"]["matched"] == len(paths) - 1
    dest = str(tmp_path / "Organised")
    plan, res = organise(lib, root, dest, s)
    conn = sqlite3.connect(db)
    got = {r[0] for r in conn.execute("SELECT absolutepath FROM tracks")}
    conn.close()
    assert got == {m.dst for m in plan}


def test_djuced_unknown_layout_left_alone(tmp_path):
    db = str(tmp_path / "DJUCED.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE stuff (a TEXT)")
    conn.commit()
    conn.close()
    rep = APPS["djuced"].update_paths([db], {"/a.mp3": "/b.mp3"})
    assert rep.error and "recognise" in rep.error


# ---------------------------------------------------------------------- rekordbox
def test_rekordbox_xml(scanned, tmp_path):
    _root, paths, lib = scanned
    xml = str(tmp_path / "rekordbox.xml")
    tracks = "".join(f'<TRACK TrackID="{i}" Name="t" PlayCount="{i}" DateAdded="2024-01-0{i + 1}" '
                     f'Location="{esc(path_to_location(p))}"/>' for i, p in enumerate(paths))
    open(xml, "w", encoding="utf-8").write(f'<?xml version="1.0" encoding="UTF-8"?><DJ_PLAYLISTS Version="1.0.0">'
                                           f'<COLLECTION Entries="{len(paths)}">{tracks}</COLLECTION></DJ_PLAYLISTS>')
    s = settings_for("rekordbox", xml)
    summary = import_history(lib, s)
    assert summary.per_app["rekordbox"]["matched"] == len(paths) - 1
    rep = update_dj_paths({paths[0]: "/x.mp3"}, s)[0]
    assert rep.error and "Relocate" in rep.error


def test_rekordbox_location_encoding():
    assert location_to_path("file://localhost/C:/My%20Music/R%26B/a.mp3") == "C:\\My Music\\R&B\\a.mp3"
    assert path_to_location("C:\\My Music\\a.mp3") == "file://localhost/C:/My%20Music/a.mp3"


def test_missing_library_file_reported(library, tmp_path):
    s = settings_for("virtualdj", str(tmp_path / "nowhere"))
    summary = import_history(library, s)
    assert "not found" in summary.per_app["virtualdj"]["error"]
