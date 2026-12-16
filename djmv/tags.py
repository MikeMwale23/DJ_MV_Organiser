"""Reading tags from music files, and writing the genre tag.

Uses mutagen, which reads ID3 (MP3, AIFF, WAV), Vorbis comments (FLAC, OGG,
Opus), MP4 atoms (M4A/AAC/ALAC) and ASF (WMA).
"""
from __future__ import annotations

import os
import re

import mutagen
from mutagen.id3 import Frame

_YEAR_RE = re.compile(r"(1[89]\d\d|20\d\d)")
_NUM_RE = re.compile(r"^\s*(\d+)")


def _first(value) -> str | None:
    """First non-empty text out of whatever mutagen hands back."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        for v in value:
            s = _first(v)
            if s:
                return s
        return None
    if isinstance(value, Frame):  # ID3 frame
        return _first(list(value.text))
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if isinstance(value, tuple):
        value = value[0]
    s = str(value).strip().strip("\x00")
    return s or None


def _num(value) -> int | None:
    s = _first(value)
    if s is None:
        return None
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], tuple):  # MP4 trkn
        try:
            return int(value[0][0]) or None
        except (TypeError, ValueError, IndexError):
            return None
    m = _NUM_RE.match(s)
    return int(m.group(1)) if m else None


def parse_year(text: str | None) -> int | None:
    if not text:
        return None
    m = _YEAR_RE.search(str(text))
    return int(m.group(1)) if m else None


def parse_bpm(text) -> float | None:
    s = _first(text)
    if not s:
        return None
    try:
        v = float(s.replace(",", "."))
    except ValueError:
        return None
    if 30 <= v <= 300:
        return round(v, 2)
    return None


# Key names per tag family for the fields we read.
_ID3 = {
    "title": "TIT2", "artist": "TPE1", "album": "TALB", "albumartist": "TPE2",
    "genre": "TCON", "date": ("TDRC", "TYER", "TDOR", "TORY"), "track": "TRCK", "disc": "TPOS",
    "bpm": "TBPM", "key": "TKEY", "label": "TPUB", "compilation": "TCMP",
}
_MP4 = {
    "title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "albumartist": "aART",
    "genre": "\xa9gen", "date": ("\xa9day",), "track": "trkn", "disc": "disk",
    "bpm": "tmpo", "key": "----:com.apple.iTunes:initialkey", "label": "----:com.apple.iTunes:LABEL",
    "comment": "\xa9cmt", "compilation": "cpil",
}
_VORBIS = {
    "title": "title", "artist": "artist", "album": "album", "albumartist": "albumartist",
    "genre": "genre", "date": ("date", "year", "originaldate"), "track": "tracknumber",
    "disc": "discnumber", "bpm": "bpm", "key": "initialkey", "label": "label",
    "comment": "comment", "compilation": "compilation",
}
_ASF = {
    "title": "Title", "artist": "Author", "album": "WM/AlbumTitle", "albumartist": "WM/AlbumArtist",
    "genre": "WM/Genre", "date": ("WM/Year",), "track": "WM/TrackNumber", "disc": "WM/PartOfSet",
    "bpm": "WM/BeatsPerMinute", "key": "WM/InitialKey", "label": "WM/Publisher",
    "comment": "Description",
}


def _family(f) -> str:
    tags = getattr(f, "tags", None)
    name = type(tags).__name__ if tags is not None else ""
    if name in ("ID3", "_WaveID3", "_IFFID3") or name.endswith("ID3"):
        return "id3"
    if name == "MP4Tags":
        return "mp4"
    if name == "ASFTags":
        return "asf"
    return "vorbis"


def _get(tags, family: str, field: str):
    table = {"id3": _ID3, "mp4": _MP4, "asf": _ASF, "vorbis": _VORBIS}[family]
    key = table.get(field)
    if key is None or tags is None:
        return None
    keys = key if isinstance(key, tuple) else (key,)
    for k in keys:
        try:
            if family == "id3":
                frames = tags.getall(k)
                if frames:
                    return frames[0]
            elif family == "vorbis":
                v = tags.get(k) or tags.get(k.upper())
                if v:
                    return v
            else:
                if k in tags:
                    return tags[k]
        except (KeyError, ValueError, TypeError):
            continue
    return None


def read_file(path: str) -> dict:
    """Return a track row (see db.TRACK_FIELDS) for one file. Never raises for bad tags."""
    st = os.stat(path)
    row: dict = {
        "path": path,
        "folder": os.path.dirname(path),
        "filename": os.path.basename(path),
        "ext": os.path.splitext(path)[1].lower(),
        "size": st.st_size,
        "mtime": round(st.st_mtime, 3),
    }
    try:
        f = mutagen.File(path)
    except Exception:
        f = None
    if f is None:
        row["title"] = os.path.splitext(row["filename"])[0]
        return row

    info = getattr(f, "info", None)
    if info is not None:
        row["duration"] = round(float(getattr(info, "length", 0) or 0), 2) or None
        br = getattr(info, "bitrate", None)
        row["bitrate"] = int(br // 1000) if br else None
        row["sample_rate"] = getattr(info, "sample_rate", None)

    tags = getattr(f, "tags", None)
    fam = _family(f)
    g = lambda field: _get(tags, fam, field)  # noqa: E731

    row["title"] = _first(g("title"))
    row["artist"] = _first(g("artist"))
    row["album"] = _first(g("album"))
    row["albumartist"] = _first(g("albumartist"))
    genre = _first(g("genre"))
    if genre and fam == "id3":
        genre = _id3_genre(genre)
    row["genre"] = genre
    date_text = _first(g("date"))
    row["date_tag"] = date_text
    row["year"] = parse_year(date_text)
    row["track_no"] = _num(g("track"))
    row["disc_no"] = _num(g("disc"))
    row["tag_bpm"] = parse_bpm(g("bpm"))
    row["tag_key"] = _first(g("key"))
    row["label"] = _first(g("label"))
    comment = None
    if fam == "id3" and tags is not None:
        frames = tags.getall("COMM")
        if frames:
            comment = _first(frames[0])
    else:
        comment = _first(g("comment"))
    row["comment"] = comment
    comp = _first(g("compilation"))
    row["compilation"] = 1 if comp and comp.strip().lower() in ("1", "true", "yes") else 0

    if not row["title"]:
        row["title"] = os.path.splitext(row["filename"])[0]
    return row


_ID3_NUMERIC = re.compile(r"^\((\d+)\)(.*)$")


def _id3_genre(text: str) -> str:
    """Turn old-style ID3 genre codes like "(17)" or "17" into names."""
    from mutagen._constants import GENRES

    m = _ID3_NUMERIC.match(text)
    if m:
        rest = m.group(2).strip()
        if rest:
            return rest
        idx = int(m.group(1))
        return GENRES[idx] if 0 <= idx < len(GENRES) else text
    if text.isdigit():
        idx = int(text)
        return GENRES[idx] if 0 <= idx < len(GENRES) else text
    return text


def write_genre(path: str, genre: str) -> None:
    """Write the genre tag into a file, keeping every other tag as it is."""
    f = mutagen.File(path)
    if f is None:
        raise ValueError("Unsupported or unreadable file")
    fam = _family(f) if f.tags is not None else None

    if fam is None:
        try:
            f.add_tags()
        except Exception:
            pass
        fam = _family(f)

    if fam == "id3":
        from mutagen.id3 import TCON

        f.tags.delall("TCON")
        if genre:
            f.tags.add(TCON(encoding=3, text=[genre]))
    elif fam == "mp4":
        if genre:
            f.tags["\xa9gen"] = [genre]
        else:
            f.tags.pop("\xa9gen", None)
        f.tags.pop("gnre", None)
    elif fam == "asf":
        if genre:
            f.tags["WM/Genre"] = [genre]
        else:
            f.tags.pop("WM/Genre", None)
    else:
        if genre:
            f.tags["genre"] = [genre]
        else:
            for k in list(f.tags.keys()):
                if k.lower() == "genre":
                    del f.tags[k]
    f.save()


def split_genres(genre: str | None) -> list[str]:
    if not genre:
        return []
    parts = re.split(r"\s*(?:;|/|\||,|\\\\)\s*", genre)
    return [p.strip() for p in parts if p.strip()]
