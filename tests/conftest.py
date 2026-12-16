import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from synth import SR, ambient_track, dance_track  # noqa: E402

SAMPLE_SONGS = [
    # (folder, file, format, tags, kind)
    ("Downloads", "techno_banger.mp3", "MP3",
     dict(title="Warehouse", artist="DJ Nova", album="Night Shift", genre="Techno", date="2019", track="1", bpm=None),
     ("dance", 128, "Am")),
    ("Downloads", "house_groove.flac", "FLAC",
     dict(title="Sunset Groove", artist="Lulu feat. Ken", album="Ibiza Days", genre="House; Deep House", date="2008", track="2"),
     ("dance", 122, "F#m")),
    ("Old Stuff/Misc", "hiphop_classic.wav", "WAV",
     dict(title="Boom Bap", artist="MC Rhyme", album="Golden Era", genre="Hip-Hop", date="1994", track="5"),
     ("hiphop", 92, "Eb")),
    ("Old Stuff/Misc", "ambient_intro.ogg", "OGG",
     dict(title="Dawn", artist="Calm Waves", album="Mornings", genre="Ambient", date="2001", track="1"),
     ("ambient", None, "C")),
    ("Old Stuff", "no_tags.mp3", "MP3", dict(), ("dance", 100, "D")),
    ("Comps", "comp1.mp3", "MP3",
     dict(title="Track One", artist="Artist A", albumartist="Various Artists", album="Club Hits 2020", genre="EDM", date="2020", track="1"),
     ("dance", 126, "Gm")),
    ("Comps", "comp2.mp3", "MP3",
     dict(title="Track: Two?", artist="Artist B", albumartist="Various Artists", album="Club Hits 2020", genre="EDM", date="2020", track="2"),
     ("dance", 124, "Gm")),
]


def _audio(kind, seconds=12):
    k, bpm, key = kind
    if k == "ambient":
        return ambient_track(key, seconds)
    if k == "hiphop":
        return dance_track(bpm, key, seconds, hats=False)
    return dance_track(bpm, key, seconds)


def write_tags(path: str, fmt: str, tags: dict):
    if not tags:
        return
    if fmt in ("MP3", "WAV"):
        from mutagen.id3 import ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TRCK
        if fmt == "MP3":
            try:
                id3 = ID3(path)
            except Exception:
                id3 = ID3()
        else:
            from mutagen.wave import WAVE
            w = WAVE(path)
            if w.tags is None:
                w.add_tags()
            id3 = w.tags
        frames = dict(title=TIT2, artist=TPE1, album=TALB, genre=TCON, date=TDRC, track=TRCK, albumartist=TPE2)
        for k, cls in frames.items():
            if tags.get(k):
                id3.add(cls(encoding=3, text=[tags[k]]))
        if fmt == "MP3":
            id3.save(path)
        else:
            w.save()
    else:
        import mutagen
        f = mutagen.File(path)
        if f.tags is None:
            f.add_tags()
        mapping = dict(title="title", artist="artist", album="album", genre="genre", date="date",
                       track="tracknumber", albumartist="albumartist")
        for k, v in mapping.items():
            if tags.get(k):
                f.tags[v] = [tags[k]]
        f.save()


def make_library(root: str, seconds: int = 12) -> list[str]:
    import soundfile as sf

    paths = []
    for folder, name, fmt, tags, kind in SAMPLE_SONGS:
        d = os.path.join(root, *folder.split("/"))
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name)
        y = _audio(kind, seconds)
        if fmt == "MP3":
            sf.write(p, y, SR, format="MP3")
        elif fmt == "WAV":
            sf.write(p, y, SR, format="WAV", subtype="PCM_16")
        elif fmt == "FLAC":
            sf.write(p, y, SR, format="FLAC")
        elif fmt == "OGG":
            sf.write(p, y, SR, format="OGG", subtype="VORBIS")
        write_tags(p, fmt, tags)
        paths.append(p)
    with open(os.path.join(root, "Comps", "cover.jpg"), "wb") as f:
        f.write(b"\xff\xd8\xff\xe0fakejpeg")
    return paths


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "appdata"
    d.mkdir()
    monkeypatch.setenv("DJMV_DATA_DIR", str(d))
    return d


@pytest.fixture
def sample_lib(tmp_path, data_dir):
    root = tmp_path / "Music"
    root.mkdir()
    paths = make_library(str(root))
    return str(root), paths


@pytest.fixture
def library(data_dir):
    from djmv.db import Library

    lib = Library(str(data_dir / "library.db"))
    yield lib
    lib.close()


@pytest.fixture
def scanned(sample_lib, library):
    from djmv.scanner import scan_folders

    root, paths = sample_lib
    scan_folders(library, [root])
    return root, paths, library
