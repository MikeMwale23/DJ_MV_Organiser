"""Traktor Pro: collection.nml.

Each song is an <ENTRY> with a <LOCATION DIR="/:Users/:me/:Music/:" FILE="song.mp3"
VOLUME="C:" VOLUMEID="..."/> and an <INFO PLAYCOUNT="3" LAST_PLAYED="2024/5/16" .../>.
Playlists point at songs with <PRIMARYKEY TYPE="TRACK" KEY="C:/:Users/:me/:Music/:song.mp3"/>.
The collection lives in Documents\\Native Instruments\\Traktor <version>\\collection.nml.
Traktor must be closed while the file is changed.
"""
from __future__ import annotations

import glob
import ntpath
import os
import re
import time
import xml.etree.ElementTree as ET

from ..paths import documents_dir
from .base import (
    DJApp, History, PathMap, PlayRecord, UpdateReport, backup_file, read_text, write_text,
    xml_escape_attr, xml_unescape,
)

_LOCATION = re.compile(r"<LOCATION\b[^>]*?/?>", re.IGNORECASE)
_PRIMARYKEY = re.compile(r'(<PRIMARYKEY\b[^>]*?\bKEY=")([^"]*)(")', re.IGNORECASE)
_ATTR = re.compile(r'(\b[A-Z_]+)="([^"]*)"')


def nml_to_path(volume: str, dir_: str, file: str) -> str:
    d = dir_.replace("/:", "\\")
    if not d.endswith("\\"):
        d += "\\"
    return f"{volume}{d}{file}"


def path_to_nml(path: str) -> tuple[str, str, str]:
    """Split a Windows path into Traktor's (VOLUME, DIR, FILE)."""
    p = path.replace("/", "\\")
    drive, rest = ntpath.splitdrive(p)
    folder, file = rest.rsplit("\\", 1) if "\\" in rest else ("", rest)
    parts = [x for x in folder.split("\\") if x]
    dir_ = "/:" + "".join(f"{x}/:" for x in parts)
    return drive, dir_, file


def key_to_path(key: str) -> str:
    return key.replace("/:", "\\")


def path_to_key(path: str) -> str:
    vol, d, f = path_to_nml(path)
    return f"{vol}{d}{f}"


def _parse_date(s: str | None) -> float | None:
    if not s:
        return None
    try:
        y, m, d = (int(x) for x in s.split("/"))
        return time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
    except (ValueError, OverflowError):
        return None


class Traktor(DJApp):
    id = "traktor"
    name = "Traktor Pro"
    process_names = ("traktor.exe", "traktor pro.exe", "traktor pro 3.exe", "traktor pro 4.exe")
    history_support = "full"
    path_support = "full"
    notes = ("Reads play counts and last played from collection.nml and updates song locations and "
             "playlist references after a move. Close Traktor before organising.")

    def default_locations(self) -> list[str]:
        base = documents_dir() / "Native Instruments"
        found = sorted(glob.glob(str(base / "Traktor*" / "collection.nml")), reverse=True)
        return found[:1]  # newest Traktor version only

    def files_in_folder(self, folder: str) -> list[str]:
        return [os.path.join(folder, "collection.nml")]

    def read_history(self, files: list[str]) -> History:
        h = History()
        for f in files:
            try:
                for _ev, el in ET.iterparse(f, events=("end",)):
                    if el.tag != "ENTRY":
                        continue
                    loc, info = el.find("LOCATION"), el.find("INFO")
                    if loc is not None and info is not None:
                        path = nml_to_path(loc.get("VOLUME", ""), loc.get("DIR", ""), loc.get("FILE", ""))
                        count = int(info.get("PLAYCOUNT") or 0)
                        last = _parse_date(info.get("LAST_PLAYED"))
                        if count or last:
                            h.records.append(PlayRecord(path, count, last, None))
                    el.clear()
            except (ET.ParseError, OSError) as e:
                h.messages.append(f"Couldn't read {f}: {e}")
        return h

    def update_paths(self, files: list[str], mapping: dict[str, str], include_playlists: bool = True) -> UpdateReport:
        rep = UpdateReport(self.name)
        if self.is_running():
            rep.error = "Traktor is open. Close it and use 'Update DJ libraries' on the History page."
            return rep
        pm = PathMap(mapping)
        for nml in files:
            try:
                text, enc, _nl = read_text(nml)
                changed = 0

                def loc_sub(m: re.Match) -> str:
                    nonlocal changed
                    tag = m.group(0)
                    attrs = {k: xml_unescape(v) for k, v in _ATTR.findall(tag)}
                    old = nml_to_path(attrs.get("VOLUME", ""), attrs.get("DIR", ""), attrs.get("FILE", ""))
                    new = pm.get(old)
                    if not new:
                        return tag
                    vol, d, f = path_to_nml(new)
                    out = tag
                    for k, v in (("DIR", d), ("FILE", f), ("VOLUME", vol)):
                        out = re.sub(rf'\b{k}="[^"]*"', f'{k}="{xml_escape_attr(v)}"', out, count=1)
                    if vol.upper() != attrs.get("VOLUME", "").upper():
                        out = re.sub(r'\bVOLUMEID="[^"]*"', 'VOLUMEID=""', out, count=1)
                    changed += 1
                    return out

                def key_sub(m: re.Match) -> str:
                    nonlocal changed
                    new = pm.get(key_to_path(xml_unescape(m.group(2))))
                    if not new:
                        return m.group(0)
                    changed += 1
                    return m.group(1) + xml_escape_attr(path_to_key(new)) + m.group(3)

                new_text = _LOCATION.sub(loc_sub, text)
                if include_playlists:
                    new_text = _PRIMARYKEY.sub(key_sub, new_text)
                if changed:
                    ET.fromstring(new_text.encode("utf-8"))
                    rep.backups.append(backup_file(nml, self.id))
                    write_text(nml, new_text, enc)
                    rep.changed += changed
                    rep.files_changed.append(nml)
            except Exception as e:
                rep.messages.append(f"Couldn't update {nml}: {e}")
        return rep
