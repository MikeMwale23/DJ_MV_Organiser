"""Smart crates: saved filters (genre, BPM, heat, key, decade, play history...) that always show the
matching songs, exported as playlists each DJ app can load.

Exports only ever create new playlist files. They never change a DJ app's own library database:
  VirtualDJ  .vdjfolder in VirtualDJ's MyLists folder (shows under Lists & Advice)
  Serato     .crate in an existing _Serato_\\Subcrates folder on the drive that holds the songs
  rekordbox  one rekordbox XML with every crate as a playlist (load it in rekordbox's preferences)
  Traktor    .nml playlist to import (right-click Playlists > Import Playlist)
  Engine DJ, DJUCED and anything else: .m3u8 playlists
"""
from __future__ import annotations

import json
import os
import random
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from xml.sax.saxutils import quoteattr

from . import APP_NAME, __version__
from .djapps.base import xml_escape_attr
from .harmonic import DEFAULT_RULES, bpm_distance, neighbours
from .paths import documents_dir, fs


@dataclass
class CrateRules:
    genres: list[str] = field(default_factory=list)
    bpm_min: float = 0.0
    bpm_max: float = 0.0
    heat: list[str] = field(default_factory=list)          # green / amber / red
    key: str = ""                                          # Camelot code: songs that mix with it
    key_rules: list[str] = field(default_factory=lambda: list(DEFAULT_RULES))
    decades: list[str] = field(default_factory=list)
    played: str = "any"                                    # any | never | not_since | since
    played_days: int = 365
    added_days: int = 0                                    # 0 = any time
    text: str = ""                                         # in artist, title, album or label
    formats: list[str] = field(default_factory=list)       # ".mp3", ".flac"...
    energy_min: float = 0.0
    sort: str = "key"                                      # key | bpm | heat | artist | added | random
    limit: int = 0                                         # 0 = no limit

    @classmethod
    def from_json(cls, text: str) -> "CrateRules":
        data = json.loads(text or "{}")
        r = cls()
        for k, v in data.items():
            if hasattr(r, k):
                setattr(r, k, v)
        return r

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    def describe(self) -> str:
        bits = []
        if self.genres:
            bits.append(", ".join(self.genres))
        if self.bpm_min or self.bpm_max:
            bits.append(f"{self.bpm_min or 'any'} to {self.bpm_max or 'any'} BPM")
        if self.heat:
            bits.append(" or ".join(h.capitalize() for h in self.heat))
        if self.key:
            bits.append(f"mixes with {self.key}")
        if self.decades:
            bits.append(", ".join(self.decades))
        if self.played == "never":
            bits.append("never played")
        elif self.played == "not_since":
            bits.append(f"not played for {self.played_days} days")
        elif self.played == "since":
            bits.append(f"played in the last {self.played_days} days")
        if self.added_days:
            bits.append(f"added in the last {self.added_days} days")
        if self.text:
            bits.append(f'"{self.text}"')
        if self.energy_min:
            bits.append(f"energy {self.energy_min:.0f}+")
        return "; ".join(bits) or "All songs"


def _sort_key_camelot(code: str | None) -> tuple:
    m = re.fullmatch(r"(\d{1,2})([AB])", code or "")
    return (int(m.group(1)), m.group(2)) if m else (99, "Z")


def evaluate(rules: CrateRules, tracks: list[dict], now: float | None = None) -> list[dict]:
    now = now or time.time()
    genres = {g.casefold() for g in rules.genres}
    near = set(neighbours(rules.key, rules.key_rules)) if rules.key else None
    text = rules.text.casefold().strip()
    out = []
    for t in tracks:
        if genres:
            g = (t.get("genre") or "").casefold()
            parts = {p.strip() for p in re.split(r"[;/,|]", g)}
            if g not in genres and not (parts & genres):
                continue
        b = t.get("bpm")
        if rules.bpm_min and (not b or b < rules.bpm_min):
            continue
        if rules.bpm_max and (not b or b > rules.bpm_max):
            continue
        if rules.heat and t.get("heat") not in rules.heat:
            continue
        if near is not None and t.get("key_camelot") not in near:
            continue
        if rules.decades and t.get("decade") not in rules.decades:
            continue
        last = t.get("last_played")
        if rules.played == "never" and (t.get("play_count") or last):
            continue
        if rules.played == "not_since" and last and (now - last) < rules.played_days * 86400:
            continue
        if rules.played == "since" and (not last or (now - last) > rules.played_days * 86400):
            continue
        if rules.added_days and (not t.get("added_at") or now - t["added_at"] > rules.added_days * 86400):
            continue
        if text:
            hay = " ".join(str(t.get(k) or "") for k in ("artist", "title", "album", "label")).casefold()
            if text not in hay:
                continue
        if rules.formats and (t.get("ext") or "").lower() not in rules.formats:
            continue
        if rules.energy_min and (t.get("energy") or 0) < rules.energy_min:
            continue
        out.append(t)
    if rules.sort == "bpm":
        out.sort(key=lambda t: (t.get("bpm") or 999, _sort_key_camelot(t.get("key_camelot"))))
    elif rules.sort == "heat":
        out.sort(key=lambda t: -(t.get("heat_score") or -1))
    elif rules.sort == "artist":
        out.sort(key=lambda t: ((t.get("artist") or "").casefold(), (t.get("title") or "").casefold()))
    elif rules.sort == "added":
        out.sort(key=lambda t: -(t.get("added_at") or 0))
    elif rules.sort == "random":
        random.Random(42).shuffle(out)
    else:
        out.sort(key=lambda t: (_sort_key_camelot(t.get("key_camelot")), t.get("bpm") or 999))
    if rules.limit:
        out = out[: rules.limit]
    return out


def harmonic_order(tracks: list[dict], tolerance: float = 6.0) -> list[dict]:
    """Order songs so each one mixes into the next where possible (greedy walk by key, then tempo)."""
    left = [t for t in tracks]
    if not left:
        return []
    left.sort(key=lambda t: (t.get("heat_score") or 0, t.get("bpm") or 0))
    order = [left.pop(0)]
    while left:
        cur = order[-1]
        near = neighbours(cur.get("key_camelot") or "", DEFAULT_RULES)

        def cost(t):
            c = 0.0 if t.get("key_camelot") in near else 10.0
            d = bpm_distance(cur.get("bpm"), t.get("bpm"))
            c += (d if d is not None else 5.0) / max(tolerance, 0.1)
            return c

        best = min(range(len(left)), key=lambda i: cost(left[i]))
        order.append(left.pop(best))
    return order


# --------------------------------------------------------------------------------------- exports
def exports_dir(setting: str = "") -> str:
    d = setting or os.path.join(str(documents_dir()), f"{APP_NAME} Exports")
    os.makedirs(d, exist_ok=True)
    return d


def safe_name(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f%]', "-", name).strip(" .") or "Crate"
    return s[:80]


def write_m3u8(path: str, tracks: list[dict]) -> str:
    lines = ["#EXTM3U"]
    for t in tracks:
        dur = int(t.get("duration") or -1)
        name = f"{t.get('artist') or ''} - {t.get('title') or os.path.basename(t['path'])}".strip(" -")
        lines += [f"#EXTINF:{dur},{name}", t["path"]]
    with open(fs(path), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def write_vdjfolder(path: str, tracks: list[dict]) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<VirtualFolder noDuplicates="no">']
    for i, t in enumerate(tracks):
        attrs = [f'path="{xml_escape_attr(t["path"])}"']
        if t.get("size"):
            attrs.append(f'size="{int(t["size"])}"')
        if t.get("duration"):
            attrs.append(f'songlength="{float(t["duration"]):.1f}"')
        if t.get("artist"):
            attrs.append(f'artist="{xml_escape_attr(t["artist"])}"')
        if t.get("title"):
            attrs.append(f'title="{xml_escape_attr(t["title"])}"')
        attrs.append(f'idx="{i}"')
        lines.append(f" <song {' '.join(attrs)} />")
    lines.append("</VirtualFolder>")
    with open(fs(path), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def build_serato_crate(rel_paths: list[str]) -> bytes:
    from .djapps.serato import build_fields, enc_text

    fields: list = [("vrsn", enc_text("1.0/Serato ScratchLive Crate")),
                    ("osrt", [("tvcn", enc_text("song")), ("brev", b"\x00")])]
    for col in ("song", "artist", "bpm", "key", "album", "length"):
        fields.append(("ovct", [("tvcn", enc_text(col)), ("tvcw", enc_text("0"))]))
    for p in rel_paths:
        fields.append(("otrk", [("ptrk", enc_text(p))]))
    return build_fields(fields)


def serato_crate_files(name: str, tracks: list[dict], serato_dbs: list[str]) -> tuple[list[str], list[dict]]:
    """Write one .crate per existing _Serato_ folder whose drive holds some of the songs.
    Returns (files written, songs that no _Serato_ folder could take)."""
    from .djapps.serato import Serato

    s = Serato()
    written, placed = [], set()
    for db in serato_dbs:
        folder = os.path.dirname(db)
        rel = []
        for t in tracks:
            if t["id"] in placed:
                continue
            stored = s.to_stored(t["path"], db, "/")
            if stored is not None:
                rel.append(stored)
                placed.add(t["id"])
        if not rel:
            continue
        sub = os.path.join(folder, "Subcrates")
        os.makedirs(fs(sub), exist_ok=True)
        path = os.path.join(sub, safe_name(name) + ".crate")
        with open(fs(path), "wb") as f:
            f.write(build_serato_crate(rel))
        written.append(path)
    return written, [t for t in tracks if t["id"] not in placed]


def _kind(ext: str) -> str:
    return {".mp3": "MP3 File", ".m4a": "M4A File", ".aac": "M4A File", ".wav": "WAV File",
            ".aif": "AIFF File", ".aiff": "AIFF File", ".flac": "FLAC File", ".ogg": "OGG File"}.get(
        (ext or "").lower(), "Audio File")


def write_rekordbox_xml(path: str, crates: list[tuple[str, list[dict]]], key_style: str = "musical") -> str:
    from .djapps.rekordbox import path_to_location
    from .tagdoctor import key_for_tag

    ids: dict[int, int] = {}
    entries = []
    for _, tracks in crates:
        for t in tracks:
            if t["id"] in ids:
                continue
            ids[t["id"]] = len(ids) + 1
            a = {
                "TrackID": ids[t["id"]], "Name": t.get("title") or "", "Artist": t.get("artist") or "",
                "Album": t.get("album") or "", "Genre": t.get("genre") or "", "Kind": _kind(t.get("ext")),
                "Size": int(t.get("size") or 0), "TotalTime": int(t.get("duration") or 0),
                "Year": t.get("year") or "", "Location": path_to_location(t["path"]),
            }
            if t.get("bpm"):
                a["AverageBpm"] = f"{float(t['bpm']):.2f}"
            if t.get("key_camelot"):
                a["Tonality"] = key_for_tag(t["key_camelot"], key_style)
            entries.append("  <TRACK " + " ".join(f"{k}={quoteattr(str(v))}" for k, v in a.items()) + "/>")
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0">',
           f'  <PRODUCT Name={quoteattr(APP_NAME)} Version="{__version__}" Company=""/>',
           f'  <COLLECTION Entries="{len(entries)}">', *entries, "  </COLLECTION>", "  <PLAYLISTS>",
           '    <NODE Type="0" Name="ROOT" Count="1">',
           f'      <NODE Type="0" Name={quoteattr(APP_NAME)} Count="{len(crates)}">']
    for name, tracks in crates:
        out.append(f'        <NODE Name={quoteattr(name)} Type="1" KeyType="0" Entries="{len(tracks)}">')
        out += [f'          <TRACK Key="{ids[t["id"]]}"/>' for t in tracks]
        out.append("        </NODE>")
    out += ["      </NODE>", "    </NODE>", "  </PLAYLISTS>", "</DJ_PLAYLISTS>"]
    with open(fs(path), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return path


def write_traktor_nml(path: str, name: str, tracks: list[dict]) -> str:
    from .djapps.traktor import path_to_key, path_to_nml

    coll, plist = [], []
    for t in tracks:
        vol, d, fname = path_to_nml(t["path"])
        coll.append(f'<ENTRY TITLE={quoteattr(t.get("title") or "")} ARTIST={quoteattr(t.get("artist") or "")}>'
                    f'<LOCATION DIR={quoteattr(d)} FILE={quoteattr(fname)} VOLUME={quoteattr(vol)} VOLUMEID="">'
                    f'</LOCATION></ENTRY>')
        plist.append(f'<ENTRY><PRIMARYKEY TYPE="TRACK" KEY={quoteattr(path_to_key(t["path"]))}></PRIMARYKEY></ENTRY>')
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
           '<NML VERSION="19"><HEAD COMPANY="www.native-instruments.com" PROGRAM="Traktor"></HEAD>\n'
           f'<COLLECTION ENTRIES="{len(coll)}">' + "".join(coll) + "</COLLECTION>\n"
           '<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="1">'
           f'<NODE TYPE="PLAYLIST" NAME={quoteattr(name)}><PLAYLIST ENTRIES="{len(plist)}" TYPE="LIST" '
           f'UUID="{uuid.uuid4().hex}">' + "".join(plist) + "</PLAYLIST></NODE></SUBNODES></NODE></PLAYLISTS></NML>\n")
    with open(fs(path), "w", encoding="utf-8", newline="\n") as f:
        f.write(xml)
    return path


@dataclass
class ExportReport:
    files: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)


def export_crate(name: str, tracks: list[dict], apps: list[str], settings, dj_locations: dict[str, list[str]],
                 ) -> ExportReport:
    """Export one crate for each chosen DJ app. `dj_locations` maps app id -> library files found
    (as DJApp.find returns), used to locate VirtualDJ's home and Serato's folders."""
    rep = ExportReport()
    out_dir = exports_dir(getattr(settings, "exports_dir", ""))
    base = safe_name(name)
    for app in apps:
        try:
            if app == "virtualdj":
                found = dj_locations.get("virtualdj") or []
                home = os.path.dirname(found[0]) if found else None
                if home and os.path.isdir(home):
                    folder = os.path.join(home, "MyLists")
                    os.makedirs(fs(folder), exist_ok=True)
                    rep.files.append(write_vdjfolder(os.path.join(folder, base + ".vdjfolder"), tracks))
                    rep.messages.append("VirtualDJ: added to Lists & Advice > MyLists (restart VirtualDJ if it's open).")
                else:
                    rep.files.append(write_vdjfolder(os.path.join(out_dir, base + ".vdjfolder"), tracks))
                    rep.messages.append("VirtualDJ: its folder wasn't found, so the list was saved to the exports "
                                        "folder. Copy it into VirtualDJ\\MyLists.")
            elif app == "serato":
                files, left = serato_crate_files(name, tracks, dj_locations.get("serato") or [])
                rep.files += files
                if files:
                    rep.messages.append(f"Serato: crate written ({len(files)} drive{'s' if len(files) > 1 else ''}).")
                if left:
                    p = write_m3u8(os.path.join(out_dir, base + " (Serato).m3u8"), left)
                    rep.files.append(p)
                    rep.messages.append(f"Serato: {len(left)} songs are on a drive without a Serato library; they're "
                                        "in an .m3u8 playlist to drag into Serato instead.")
            elif app == "rekordbox":
                rep.files.append(write_rekordbox_xml(os.path.join(out_dir, base + " (rekordbox).xml"),
                                                     [(name, tracks)], getattr(settings, "key_tag_style", "musical")))
                rep.messages.append("rekordbox: in Preferences > Advanced > Database > rekordbox xml, choose this "
                                    "file; the crate appears under rekordbox xml in the tree.")
            elif app == "traktor":
                rep.files.append(write_traktor_nml(os.path.join(out_dir, base + " (Traktor).nml"), name, tracks))
                rep.messages.append("Traktor: right-click Playlists > Import Playlist and choose this file.")
            else:
                label = {"engine": "Engine DJ", "djuced": "DJUCED"}.get(app, app)
                rep.files.append(write_m3u8(os.path.join(out_dir, f"{base} ({label}).m3u8"), tracks))
                rep.messages.append(f"{label}: import or drag this .m3u8 playlist in.")
        except OSError as e:
            rep.messages.append(f"{app}: couldn't write the playlist ({e}).")
    return rep
