"""Reading and writing tags and album art in music files.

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

    try:
        row["has_art"] = 1 if _art_from_tags(f) else 0
    except Exception:
        row["has_art"] = 0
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


# ---------------------------------------------------------------------------- writing any tag

# Fields the bulk editor can write, with their user-facing names.
EDITABLE_FIELDS = {
    "title": "Title", "artist": "Artist", "album": "Album", "albumartist": "Album artist",
    "genre": "Genre", "year": "Year", "track_no": "Track number", "label": "Record label",
    "comment": "Comment", "bpm": "BPM", "key": "Key",
}

# What read_file() calls each editable field.
ROW_FIELD = {"year": "date_tag", "bpm": "tag_bpm", "key": "tag_key"}


def current_values(row: dict) -> dict:
    """The editable fields' current values from a read_file() row (for undo)."""
    out = {}
    for f in EDITABLE_FIELDS:
        v = row.get(ROW_FIELD.get(f, f))
        out[f] = None if v in ("", None) else v
    return out


def _bpm_text(v) -> str:
    b = float(v)
    return str(int(round(b))) if abs(b - round(b)) < 0.05 else f"{b:.1f}"


def _open_for_write(path: str):
    f = mutagen.File(path)
    if f is None:
        raise ValueError("Unsupported or unreadable file")
    if f.tags is None:
        f.add_tags()
    return f, _family(f)


def write_tags(path: str, values: dict) -> None:
    """Write the given fields (see EDITABLE_FIELDS). A value of None or "" removes that tag.
    Every other tag in the file is kept."""
    if not values:
        return
    f, fam = _open_for_write(path)
    t = f.tags
    for field, value in values.items():
        if field not in EDITABLE_FIELDS:
            raise ValueError(f"Unknown field {field}")
        empty = value is None or str(value).strip() == ""
        text = "" if empty else (str(value).strip() if field != "bpm" else _bpm_text(value))
        if field == "track_no" and not empty:
            text = str(int(float(text)))
        if fam == "id3":
            _write_id3(t, field, text)
        elif fam == "mp4":
            _write_mp4(t, field, text)
        elif fam == "asf":
            _write_asf(t, field, text)
        else:
            _write_vorbis(t, field, text)
    f.save()


def _write_id3(t, field: str, text: str) -> None:
    from mutagen import id3

    frame_ids = {"title": "TIT2", "artist": "TPE1", "album": "TALB", "albumartist": "TPE2",
                 "genre": "TCON", "year": "TDRC", "track_no": "TRCK", "label": "TPUB",
                 "bpm": "TBPM", "key": "TKEY"}
    if field == "comment":
        t.delall("COMM")
        if text:
            t.add(id3.COMM(encoding=3, lang="eng", desc="", text=[text]))
        return
    fid = frame_ids[field]
    t.delall(fid)
    if field == "year":
        t.delall("TYER")
    if text:
        t.add(getattr(id3, fid)(encoding=3, text=[text]))


def _write_mp4(t, field: str, text: str) -> None:
    from mutagen.mp4 import MP4FreeForm

    keys = {"title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "albumartist": "aART",
            "genre": "\xa9gen", "year": "\xa9day", "comment": "\xa9cmt"}
    if field in keys:
        k = keys[field]
        if text:
            t[k] = [text]
        else:
            t.pop(k, None)
        if field == "genre":
            t.pop("gnre", None)
    elif field == "track_no":
        if text:
            old = t.get("trkn") or [(0, 0)]
            t["trkn"] = [(int(text), old[0][1] if old and len(old[0]) > 1 else 0)]
        else:
            t.pop("trkn", None)
    elif field == "bpm":
        if text:
            t["tmpo"] = [int(round(float(text)))]
        else:
            t.pop("tmpo", None)
    else:  # key, label: iTunes free-form atoms
        k = "----:com.apple.iTunes:initialkey" if field == "key" else "----:com.apple.iTunes:LABEL"
        if text:
            t[k] = [MP4FreeForm(text.encode("utf-8"))]
        else:
            t.pop(k, None)


def _write_asf(t, field: str, text: str) -> None:
    k = {"title": "Title", "artist": "Author", "album": "WM/AlbumTitle", "albumartist": "WM/AlbumArtist",
         "genre": "WM/Genre", "year": "WM/Year", "track_no": "WM/TrackNumber", "label": "WM/Publisher",
         "comment": "Description", "bpm": "WM/BeatsPerMinute", "key": "WM/InitialKey"}[field]
    if text:
        t[k] = [text]
    else:
        t.pop(k, None)


def _write_vorbis(t, field: str, text: str) -> None:
    k = {"title": "title", "artist": "artist", "album": "album", "albumartist": "albumartist",
         "genre": "genre", "year": "date", "track_no": "tracknumber", "label": "label",
         "comment": "comment", "bpm": "bpm", "key": "initialkey"}[field]
    for existing in list(t.keys()):
        if existing.lower() == k or (field == "year" and existing.lower() == "year"):
            del t[existing]
    if text:
        t[k] = [text]


# ---------------------------------------------------------------------------- album art

ART_FILE_NAMES = ("cover.jpg", "cover.jpeg", "cover.png", "folder.jpg", "folder.jpeg", "folder.png",
                  "front.jpg", "front.jpeg", "front.png", "album.jpg", "albumart.jpg")


def _mime_of(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"GIF8":
        return "image/gif"
    if data[:2] == b"BM":
        return "image/bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _art_from_tags(f) -> bytes | None:
    """The front cover (or else the first picture) embedded in an opened mutagen file."""
    tags = getattr(f, "tags", None)
    pics = getattr(f, "pictures", None)  # FLAC
    if pics:
        front = [p for p in pics if p.type == 3]
        return (front or pics)[0].data
    if tags is None:
        return None
    fam = _family(f)
    if fam == "id3":
        apics = tags.getall("APIC")
        if apics:
            front = [p for p in apics if getattr(p, "type", 0) == 3]
            return (front or apics)[0].data
    elif fam == "mp4":
        covr = tags.get("covr")
        if covr:
            return bytes(covr[0])
    elif fam == "asf":
        pics = tags.get("WM/Picture")
        if pics:
            return _asf_picture_data(pics[0].value)
    else:
        import base64

        from mutagen.flac import Picture

        for k in list(tags.keys()):
            if k.lower() == "metadata_block_picture":
                for v in tags[k]:
                    try:
                        return Picture(base64.b64decode(v)).data
                    except Exception:
                        continue
    return None


def _asf_picture_data(raw: bytes) -> bytes | None:
    """WM/Picture: type byte, 4-byte size, UTF-16 mime\\0, UTF-16 description\\0, data."""
    try:
        size = int.from_bytes(raw[1:5], "little")
        pos = 5
        for _ in range(2):
            while raw[pos:pos + 2] != b"\x00\x00":
                pos += 2
            pos += 2
        return raw[pos:pos + size]
    except Exception:
        return None


def read_art(path: str) -> bytes | None:
    """Embedded album art in a music file, or None."""
    try:
        f = mutagen.File(path)
    except Exception:
        return None
    if f is None:
        return None
    try:
        return _art_from_tags(f)
    except Exception:
        return None


def folder_art(folder: str) -> str | None:
    """Path of a cover image sitting next to the songs (cover.jpg, folder.jpg...), if any."""
    try:
        names = {n.lower(): n for n in os.listdir(folder)}
    except OSError:
        return None
    for n in ART_FILE_NAMES:
        if n in names:
            return os.path.join(folder, names[n])
    return None


def write_art(path: str, data: bytes | None) -> None:
    """Replace the embedded front cover with `data` (JPEG or PNG), or remove all art when None."""
    f = mutagen.File(path)
    if f is None:
        raise ValueError("Unsupported or unreadable file")
    mime = _mime_of(data) if data else None
    if hasattr(f, "clear_pictures") and hasattr(f, "add_picture"):  # FLAC
        from mutagen.flac import Picture

        f.clear_pictures()
        if data:
            p = Picture()
            p.type, p.mime, p.desc, p.data = 3, mime, "Cover", data
            f.add_picture(p)
        f.save()
        return
    if f.tags is None:
        f.add_tags()
    fam = _family(f)
    t = f.tags
    if fam == "id3":
        from mutagen.id3 import APIC

        t.delall("APIC")
        if data:
            t.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))
    elif fam == "mp4":
        from mutagen.mp4 import MP4Cover

        if data:
            fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
            t["covr"] = [MP4Cover(data, imageformat=fmt)]
        else:
            t.pop("covr", None)
    elif fam == "asf":
        raise ValueError("Writing album art into WMA files isn't supported")
    else:
        import base64

        from mutagen.flac import Picture

        for k in list(t.keys()):
            if k.lower() in ("metadata_block_picture", "coverart", "coverartmime"):
                del t[k]
        if data:
            p = Picture()
            p.type, p.mime, p.desc, p.data = 3, mime, "Cover", data
            t["metadata_block_picture"] = [base64.b64encode(p.write()).decode("ascii")]
    f.save()
