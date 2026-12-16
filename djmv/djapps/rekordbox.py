"""rekordbox (Pioneer DJ / AlphaTheta).

rekordbox 6 and 7 keep their library in an encrypted database (master.db) that
other programs shouldn't write to. The safe, supported way in is the
collection XML that rekordbox exports (File > Export Collection in xml format):

    <DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="N">
      <TRACK TrackID=".." Name=".." Artist=".." PlayCount="3" DateAdded="2024-05-16"
             Location="file://localhost/C:/Users/me/Music/song.mp3" .../>

So this app reads play counts from that export, and doesn't change rekordbox's
own database. After organising, rekordbox finds moved songs with its own
File > Library > Relocate > Auto Relocate, pointed at the organised folder.
"""
from __future__ import annotations

import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import quote, unquote

from ..paths import documents_dir
from .base import DJApp, History, PlayRecord, UpdateReport


def location_to_path(loc: str) -> str:
    p = loc
    for prefix in ("file://localhost/", "file:///", "file://"):
        if p.lower().startswith(prefix):
            p = p[len(prefix):]
            break
    p = unquote(p)
    if len(p) > 1 and p[1] == ":":
        return p.replace("/", "\\")
    return "/" + p.lstrip("/")


def path_to_location(path: str) -> str:
    p = path.replace("\\", "/")
    return "file://localhost/" + quote(p.lstrip("/"), safe="/:")


class Rekordbox(DJApp):
    id = "rekordbox"
    name = "rekordbox"
    process_names = ("rekordbox.exe",)
    history_support = "partial"
    path_support = "none"
    notes = ("Reads play counts from a collection XML exported from rekordbox (File > Export Collection "
             "in xml format), then set its location here. rekordbox's own database is encrypted and "
             "isn't changed: after organising, use File > Library > Relocate > Auto Relocate in "
             "rekordbox and choose your organised folder.")

    def default_locations(self) -> list[str]:
        d = documents_dir()
        return [str(d / "rekordbox.xml"), str(d / "rekordbox" / "rekordbox.xml")]

    def files_in_folder(self, folder: str) -> list[str]:
        return [os.path.join(folder, "rekordbox.xml")]

    def read_history(self, files: list[str]) -> History:
        h = History()
        for f in files:
            try:
                for _ev, el in ET.iterparse(f, events=("end",)):
                    if el.tag != "TRACK" or not el.get("Location"):
                        continue
                    count = int(el.get("PlayCount") or 0)
                    if count:
                        first = None
                        da = el.get("DateAdded")
                        if da:
                            try:
                                first = time.mktime(datetime.strptime(da, "%Y-%m-%d").timetuple())
                            except ValueError:
                                first = None
                        h.records.append(PlayRecord(location_to_path(el.get("Location")), count, None, None))
                    el.clear()
            except (ET.ParseError, OSError) as e:
                h.messages.append(f"Couldn't read {f}: {e}")
        if h.records:
            h.messages.append("rekordbox's export has play counts but no last-played dates.")
        return h

    def update_paths(self, files, mapping, include_playlists=True) -> UpdateReport:
        rep = UpdateReport(self.name)
        rep.error = ("rekordbox's database can't be updated by other programs. In rekordbox, use "
                     "File > Library > Relocate > Auto Relocate and choose your organised folder.")
        return rep
