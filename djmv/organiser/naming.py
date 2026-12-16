"""Folder and file names for the organiser, made safe for Windows."""
from __future__ import annotations

import os
import re
import unicodedata

from ..model import bpm_band, decade_of
from ..settings import Settings
from ..tags import split_genres

# Windows forbids these in names, plus control characters.
_REPLACE = {
    "<": "(", ">": ")", ":": " -", '"': "'", "/": "-", "\\": "-", "|": "-", "?": "", "*": "",
}
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
_FEAT = re.compile(r"\s*(?:[\(\[]\s*)?\b(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
_VARIOUS = {"various", "various artists", "va", "v.a.", "v/a", "compilation", "various artist"}

MAX_COMPONENT = 100   # characters per folder or file name
MAX_PATH = 250        # keep total paths under Windows' classic 260 limit (DJ apps need it)

LEVELS = {
    "genre": "Genre",
    "decade": "Decade",
    "year": "Year",
    "artist": "Artist",
    "album": "Album",
    "letter": "Artist initial (A-Z)",
    "heat": "Heat level",
    "bpm": "BPM range",
    "key": "Key (Camelot)",
    "label": "Record label",
    "format": "File format",
}

PRESETS = {
    "Genre > Decade > Artist > Album": ["genre", "decade", "artist", "album"],
    "Genre > Artist > Album": ["genre", "artist", "album"],
    "Artist > Album": ["artist", "album"],
    "Decade > Genre > Artist": ["decade", "genre", "artist"],
    "Genre > BPM range": ["genre", "bpm"],
    "Genre > Heat level > Artist": ["genre", "heat", "artist"],
    "A-Z > Artist > Album": ["letter", "artist", "album"],
    "Decade > Artist > Album": ["decade", "artist", "album"],
}


def sanitize(name: str | None, max_len: int = MAX_COMPONENT, fallback: str = "Unknown") -> str:
    """Make one path component safe on Windows and in DJ software."""
    if name is None:
        return fallback
    s = unicodedata.normalize("NFC", str(name))
    s = "".join(_REPLACE.get(ch, ch) for ch in s if ord(ch) >= 32)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.rstrip(". ")
    s = s.lstrip(" ")
    if not s:
        return fallback
    if s.split(".")[0].upper() in _RESERVED:
        s = "_" + s
    if len(s) > max_len:
        s = s[:max_len].rstrip(". ")
    return s or fallback


def sanitize_filename(stem: str, ext: str, max_len: int = MAX_COMPONENT) -> str:
    ext = ext.lower()
    return sanitize(stem, max(1, max_len - len(ext)), "Untitled") + ext


def main_artist(artist: str | None, strip_featuring: bool = True) -> str | None:
    if not artist:
        return None
    a = artist.strip()
    if strip_featuring:
        cut = _FEAT.sub("", a).strip()
        if cut:
            a = cut
    return a or None


def is_various(name: str | None) -> bool:
    return bool(name) and name.strip().lower() in _VARIOUS


def folder_value(t: dict, level: str, settings: Settings) -> str:
    u = settings.unknown_label or "Unknown"
    if level == "genre":
        g = t.get("genre")
        if g and settings.primary_genre_only:
            parts = split_genres(g)
            g = parts[0] if parts else g
        return sanitize(g, fallback=f"{u} Genre")
    if level == "decade":
        return sanitize(decade_of(t.get("year")), fallback=f"{u} Decade")
    if level == "year":
        return sanitize(str(t["year"]) if t.get("year") else None, fallback=f"{u} Year")
    if level == "artist":
        return sanitize(folder_artist(t, settings), fallback=f"{u} Artist")
    if level == "album":
        return sanitize(t.get("album"), fallback=f"{u} Album")
    if level == "letter":
        a = folder_artist(t, settings) or ""
        a = re.sub(r"^(the|a|an)\s+", "", a, flags=re.IGNORECASE)
        for ch in a:
            if ch.isalpha():
                base = unicodedata.normalize("NFKD", ch)[0].upper()
                return base if "A" <= base <= "Z" else "#"
            if ch.isdigit():
                return "0-9"
        return "#"
    if level == "heat":
        return {"green": "Green", "amber": "Amber", "red": "Red"}.get(t.get("heat") or "", "Not Scanned")
    if level == "bpm":
        return sanitize(bpm_band(t.get("bpm")), fallback=f"{u} BPM")
    if level == "key":
        k = t.get("key_camelot")
        if k:
            return sanitize(f"{int(k[:-1]):02d}{k[-1]}")
        return f"{u} Key"
    if level == "label":
        return sanitize(t.get("label"), fallback=f"{u} Label")
    if level == "format":
        return (t.get("ext") or os.path.splitext(t.get("path", ""))[1] or ".unknown").lstrip(".").upper()
    raise ValueError(f"Unknown organise level: {level}")


def folder_artist(t: dict, settings: Settings) -> str | None:
    """The artist a song is filed under.

    Album artist first (so an album stays together), unless it's a
    compilation, which goes under "Various Artists" when that option is on.
    """
    aa = t.get("albumartist")
    comp = bool(t.get("compilation")) or is_various(aa)
    if comp and settings.compilations_folder:
        return "Various Artists"
    if aa and not is_various(aa):
        return main_artist(aa, settings.strip_featuring)
    return main_artist(t.get("artist"), settings.strip_featuring)


def file_name(t: dict, settings: Settings) -> str:
    src = t["path"]
    stem, ext = os.path.splitext(os.path.basename(src))
    mode = settings.filename_mode
    if mode == "artist_title" and t.get("title"):
        artist = t.get("artist") or ""
        stem = f"{artist} - {t['title']}" if artist else t["title"]
    elif mode == "track_title" and t.get("title"):
        stem = f"{int(t['track_no']):02d} - {t['title']}" if t.get("track_no") else t["title"]
    return sanitize_filename(stem, ext)
