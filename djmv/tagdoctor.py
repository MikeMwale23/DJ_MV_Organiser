"""Tag Doctor: finds missing, messy or inconsistent tags and proposes fixes.

Nothing here writes files. Each check returns issues with a suggested new value; the interface shows
them for review and applies the ticked ones through tagedit (so they can be undone).
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass

# ------------------------------------------------------------------------------------------ checks
CHECKS = {
    "missing_artist": "No artist",
    "missing_title": "No title (file name used)",
    "missing_album": "No album",
    "missing_genre": "No genre",
    "missing_year": "No year",
    "missing_art": "No album art",
    "junk": "Junk in title or artist (Official Video, website names...)",
    "artist_in_title": "Artist repeated in the title",
    "number_in_title": "Track number in the title",
    "from_filename": "Artist and title can be filled from the file name",
    "caps": "ALL CAPS or all lower case",
    "spaces": "Extra spaces",
    "artist_variants": "Same artist spelled different ways",
    "genre_variants": "Same genre spelled different ways",
    "bpm_tag_missing": "BPM not in the file's tags (detected BPM can be written)",
    "key_tag_missing": "Key not in the file's tags (detected key can be written)",
}

# Checks with a fix the app can apply automatically.
FIXABLE = {"junk", "artist_in_title", "number_in_title", "from_filename", "caps", "spaces",
           "artist_variants", "genre_variants", "bpm_tag_missing", "key_tag_missing"}

_JUNK = re.compile(
    r"\s*[\(\[](?:official\s*(?:music\s*)?(?:video|audio|lyric(?:s)?\s*video|visuali[sz]er)|"
    r"lyric(?:s)?(?:\s*video)?|audio|video|hd|hq|4k|free\s*download|out\s*now|visuali[sz]er|"
    r"clip\s*officiel|explicit|clean)[\)\]]"
    r"|\s*(?:-\s*)?(?:www\.)?[a-z0-9-]+\.(?:com|net|org|co\.za|ng|me|io|cc|to|fm)\b"
    r"|\s*[\(\[]?\b(?:y2mate|mp3juices?|savefrom|ytmp3|tubidy|fakaza|zamusic|hiphopkit|naijaloaded|"
    r"notjustok|waploaded|mdundo)\b[\)\]]?",
    re.IGNORECASE,
)
_NUM_PREFIX = re.compile(r"^\s*(\d{1,3})\s*(?:[-._)]\s*|\s+-\s+)(?=\S)")
_FILENAME_AT = re.compile(r"^\s*(?:\d{1,3}\s*[-._)]\s*)?(.+?)\s+[-–—]\s+(.+?)\s*$")
_SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "vs", "x", "ft", "feat"}
_KEEP_UPPER = {"DJ", "MC", "UK", "USA", "EP", "LP", "II", "III", "IV", "R&B", "TV", "NYC", "LA", "OG", "BPM"}


@dataclass
class Issue:
    track_id: int
    check: str
    field: str | None
    current: str | None
    suggestion: str | None = None

    @property
    def fixable(self) -> bool:
        return self.suggestion is not None and self.check in FIXABLE


def strip_junk(text: str) -> str:
    out = _JUNK.sub("", text)
    out = re.sub(r"\s*(?:\(\s*\)|\[\s*\])", "", out)          # brackets left empty
    out = re.sub(r"\s{2,}", " ", out).strip(" -_")
    return out or text


def tidy_spaces(text: str) -> str:
    return re.sub(r"\s{2,}", " ", text).strip()


def smart_title_case(text: str) -> str:
    words = re.split(r"(\s+)", text.strip())
    out = []
    first = True
    for w in words:
        if not w or w.isspace():
            out.append(w)
            continue
        core = w.strip("()[]\"'")
        if core.upper() in _KEEP_UPPER:
            out.append(w.replace(core, core.upper()))
        elif not first and core.lower().rstrip(".") in _SMALL:
            out.append(w.lower())
        else:
            out.append("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")))
        first = False
    return "".join(out)


def _needs_case_fix(text: str | None) -> bool:
    if not text or len(text) < 4:
        return False
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 4:
        return False
    return text == text.upper() or text == text.lower()


def norm_name(text: str) -> str:
    """Spelling-insensitive form used to spot variants: "The Weeknd" == "weeknd" == "Weeknd, The"."""
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    s = re.sub(r",\s*the$", "", s)
    s = re.sub(r"^the\s+", "", s)
    s = s.replace("&", " and ").replace("+", " and ")
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s


def _variants(tracks: list[dict], field: str) -> dict[int, tuple[str, str]]:
    """track id -> (current spelling, most common spelling) where spellings of one name differ."""
    groups: dict[str, Counter] = defaultdict(Counter)
    for t in tracks:
        v = (t.get(field) or "").strip()
        if v:
            groups[norm_name(v)][v] += 1
    best = {k: c.most_common(1)[0][0] for k, c in groups.items() if len(c) > 1 and k}
    out = {}
    for t in tracks:
        v = (t.get(field) or "").strip()
        if v and norm_name(v) in best and best[norm_name(v)] != v:
            out[t["id"]] = (v, best[norm_name(v)])
    return out


def key_for_tag(camelot: str | None, style: str = "musical") -> str | None:
    """Text to write in the key tag: "Am" (musical, the ID3 standard), "8A" (Camelot) or "1m" (Open Key)."""
    if not camelot:
        return None
    if style == "camelot":
        return camelot
    if style == "openkey":
        m = re.fullmatch(r"(\d{1,2})([AB])", camelot)
        if m:
            return f"{(int(m.group(1)) - 8) % 12 + 1}{'m' if m.group(2) == 'A' else 'd'}"
    from .audio.keydetect import key_short, parse_key

    p = parse_key(camelot)
    return key_short(*p) if p else camelot


def examine(tracks: list[dict], checks: set[str] | None = None, key_style: str = "musical") -> list[Issue]:
    """Run the checks over tracks (rows from Library.all_tracks, enriched)."""
    checks = set(checks or CHECKS)
    issues: list[Issue] = []
    add = issues.append
    art_variants = _variants(tracks, "artist") if "artist_variants" in checks else {}
    genre_variants = _variants(tracks, "genre") if "genre_variants" in checks else {}
    for t in tracks:
        tid = t["id"]
        title, artist = t.get("title") or "", t.get("artist") or ""
        stem = os.path.splitext(t.get("filename") or "")[0]
        title_is_filename = bool(title) and title == stem
        if "missing_artist" in checks and not artist:
            add(Issue(tid, "missing_artist", "artist", None))
        if "missing_title" in checks and (not title or (title_is_filename and not artist)):
            add(Issue(tid, "missing_title", "title", title or None))
        for f, chk in (("album", "missing_album"), ("genre", "missing_genre")):
            if chk in checks and not (t.get(f) or "").strip():
                add(Issue(tid, chk, f, None))
        if "missing_year" in checks and not t.get("year"):
            add(Issue(tid, "missing_year", "year", None))
        if "missing_art" in checks and not t.get("has_art"):
            add(Issue(tid, "missing_art", None, None))
        if "from_filename" in checks and not artist and (not title or title_is_filename):
            m = _FILENAME_AT.match(stem)
            if m:
                a, ti = strip_junk(m.group(1)), strip_junk(m.group(2))
                add(Issue(tid, "from_filename", "artist+title", stem, f"{a}\u0001{ti}"))
        for f, val in (("title", title), ("artist", artist)):
            if not val:
                continue
            if "junk" in checks:
                cleaned = strip_junk(val)
                if cleaned != val:
                    add(Issue(tid, "junk", f, val, cleaned))
            if "spaces" in checks and tidy_spaces(val) != val:
                add(Issue(tid, "spaces", f, val, tidy_spaces(val)))
            if "caps" in checks and _needs_case_fix(val):
                add(Issue(tid, "caps", f, val, smart_title_case(val)))
        if title and artist and "artist_in_title" in checks:
            m = re.match(re.escape(artist) + r"\s*[-–—:]\s*(.+)$", title, re.IGNORECASE)
            if m:
                add(Issue(tid, "artist_in_title", "title", title, m.group(1).strip()))
        if title and "number_in_title" in checks and not title_is_filename:
            m = _NUM_PREFIX.match(title)
            if m and not re.match(r"^\d+\s*(?:am|pm|bpm|%)\b", title, re.IGNORECASE):
                add(Issue(tid, "number_in_title", "title", title, title[m.end():].strip()))
        if tid in art_variants:
            cur, best = art_variants[tid]
            add(Issue(tid, "artist_variants", "artist", cur, best))
        if tid in genre_variants:
            cur, best = genre_variants[tid]
            add(Issue(tid, "genre_variants", "genre", cur, best))
        if "bpm_tag_missing" in checks and not t.get("tag_bpm") and t.get("bpm"):
            add(Issue(tid, "bpm_tag_missing", "bpm", None, f"{float(t['bpm']):.1f}".rstrip("0").rstrip(".")))
        if "key_tag_missing" in checks and not t.get("tag_key") and t.get("key_camelot"):
            add(Issue(tid, "key_tag_missing", "key", None, key_for_tag(t["key_camelot"], key_style)))
    return issues


def summarise(issues: list[Issue]) -> Counter:
    return Counter(i.check for i in issues)


def edits_for(issues: list[Issue]) -> dict[int, dict]:
    """Turn chosen issues into tag edits for tagedit.apply_tag_edits. Fixes to the same field of a
    song are applied in a sensible order (file name fill, junk, artist prefix, number, spaces, case)."""
    order = ["from_filename", "artist_variants", "genre_variants", "junk", "artist_in_title",
             "number_in_title", "spaces", "caps", "bpm_tag_missing", "key_tag_missing"]
    by_track: dict[int, dict] = defaultdict(dict)
    for i in sorted((i for i in issues if i.fixable), key=lambda i: order.index(i.check)):
        e = by_track[i.track_id]
        if i.check == "from_filename":
            a, ti = i.suggestion.split("\u0001", 1)
            e.setdefault("artist", a)
            e["title"] = ti
            continue
        f = i.field
        base = e.get(f, i.current)
        if i.check == "junk":
            e[f] = strip_junk(base or "")
        elif i.check == "spaces":
            e[f] = tidy_spaces(base or "")
        elif i.check == "caps":
            e[f] = smart_title_case(base or "") if _needs_case_fix(base) else base
        elif i.check == "number_in_title":
            m = _NUM_PREFIX.match(base or "")
            e[f] = (base[m.end():].strip() if m else base)
        elif i.check == "artist_in_title":
            e[f] = i.suggestion if base == i.current else base
        else:
            e[f] = i.suggestion
    return {k: v for k, v in by_track.items() if v}


def write_analysis_edits(tracks: list[dict], bpm: bool = True, key: bool = True,
                         key_style: str = "musical", overwrite: bool = False) -> dict[int, dict]:
    """Edits that write detected (or corrected) BPM and key into the tags, so every DJ app sees them."""
    out: dict[int, dict] = {}
    for t in tracks:
        e = {}
        if bpm and t.get("bpm") and (overwrite or not t.get("tag_bpm")):
            e["bpm"] = round(float(t["bpm"]), 1)
        if key and t.get("key_camelot") and (overwrite or not t.get("tag_key")):
            e["key"] = key_for_tag(t["key_camelot"], key_style)
        if e:
            out[t["id"]] = e
    return out
