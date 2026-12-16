"""VirtualDJ: database.xml, playlists and history.

Format (VirtualDJ 8 and later, from the VDJPedia "VDJ database" page):
    <VirtualDJ_Database Version="8...">
      <Song FilePath="D:\\Music\\file.mp3" FileSize="..." Flag="...">
        <Tags Author=".." Title=".." Genre=".." .../>
        <Infos SongLength=".." FirstSeen=".." FirstPlay=".." LastPlay=".." PlayCount=".." .../>
        <Scan Bpm="0.46875" Key=".." .../>      (Bpm = seconds per beat)
        <Poi .../>                              (cue points and saved loops)
      </Song>
    </VirtualDJ_Database>

The main database lives in Documents\\VirtualDJ\\database.xml. Each other
drive with music on it gets its own X:\\VirtualDJ\\database.xml. Times are Unix
timestamps. Playlists are .m3u files and .vdjfolder XML files with
<song path="..."> entries; history is one .m3u per day under History.

Path updates rewrite only the FilePath / path attributes and leave every other
byte of the file untouched, so cue points, play counts and tags stay intact.
VirtualDJ must be closed, or it will overwrite the changes when it exits.
"""
from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET

from ..paths import documents_dir
from .base import (
    DJApp, History, PathMap, PlayRecord, UpdateReport, backup_file, drive_roots, read_text,
    rewrite_m3u, walk_files, write_text, xml_escape_attr, xml_unescape,
)

_SONG_PATH = re.compile(r'(<Song\b[^>]*?\bFilePath=")([^"]*)(")', re.IGNORECASE)
_VDJFOLDER_PATH = re.compile(r'(<song\b[^>]*?\bpath=")([^"]*)(")', re.IGNORECASE)
_DATE_IN_NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_LASTPLAY_TAG = re.compile(r"<lastplaytime>(\d+)</lastplaytime>", re.IGNORECASE)


def _num(v) -> float | None:
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


class VirtualDJ(DJApp):
    id = "virtualdj"
    name = "VirtualDJ"
    process_names = ("virtualdj.exe", "virtualdj8.exe", "virtualdj_pro.exe")
    history_support = "full"
    path_support = "full"
    notes = ("Reads play counts, first and last played from database.xml and dated plays from the History "
             "folder. After a move, updates database.xml (main and per-drive), playlists and history so "
             "cue points and play history follow the files. Close VirtualDJ before organising.")

    def home(self, override: str | None = None) -> str:
        if override and os.path.isdir(override):
            return override
        if override and os.path.isfile(override):
            return os.path.dirname(override)
        return str(documents_dir() / "VirtualDJ")

    def default_locations(self) -> list[str]:
        locs = [os.path.join(self.home(), "database.xml")]
        for root in drive_roots():
            locs.append(os.path.join(root, "VirtualDJ", "database.xml"))
        return locs

    def files_in_folder(self, folder: str) -> list[str]:
        return [os.path.join(folder, "database.xml")]

    # ------------------------------------------------------------- reading
    @staticmethod
    def resolve(file_path: str, db_file: str) -> str:
        """Full path of a FilePath, adding the drive letter for per-drive databases."""
        p = file_path
        if p.startswith(("\\", "/")) and not p.startswith(("\\\\", "//")):
            drive = os.path.splitdrive(os.path.abspath(db_file))[0]
            p = drive + p
        return p

    def read_history(self, files: list[str]) -> History:
        h = History()
        for f in files:
            try:
                for _ev, el in ET.iterparse(f, events=("end",)):
                    if el.tag != "Song":
                        continue
                    fp = el.get("FilePath")
                    infos = el.find("Infos")
                    if fp and infos is not None:
                        count = int(_num(infos.get("PlayCount")) or 0)
                        last = _num(infos.get("LastPlay"))
                        first = _num(infos.get("FirstPlay"))
                        if count or last:
                            h.records.append(PlayRecord(self.resolve(fp, f), count, last, first))
                    el.clear()
            except (ET.ParseError, OSError) as e:
                h.messages.append(f"Couldn't read {f}: {e}")
        # Dated plays from the history folder (main install only).
        if files:
            hist_dir = os.path.join(os.path.dirname(files[0]), "History")
            for m3u in walk_files(hist_dir, (".m3u", ".m3u8")):
                h.events += self._history_events(m3u)
        return h

    @staticmethod
    def _history_events(m3u: str) -> list[tuple[str, float]]:
        out = []
        m = _DATE_IN_NAME.search(os.path.basename(m3u))
        day_ts = None
        if m:
            try:
                day_ts = time.mktime((int(m.group(1)), int(m.group(2)), int(m.group(3)), 20, 0, 0, 0, 0, -1))
            except (OverflowError, ValueError):
                day_ts = None
        try:
            text, _enc, nl = read_text(m3u)
        except OSError:
            return out
        pending_ts = None
        for line in text.split(nl):
            s = line.strip()
            if not s:
                continue
            if s.startswith("#"):
                lm = _LASTPLAY_TAG.search(s)
                pending_ts = float(lm.group(1)) if lm else None
                continue
            ts = pending_ts or day_ts
            if ts:
                out.append((s, ts))
            pending_ts = None
        return out

    # ------------------------------------------------------------- writing
    def _rewrite_db(self, db_file: str, pm: PathMap) -> int:
        text, enc, _nl = read_text(db_file)
        changed = 0
        drive = os.path.splitdrive(os.path.abspath(db_file))[0]

        def sub(m: re.Match) -> str:
            nonlocal changed
            raw = xml_unescape(m.group(2))
            new = pm.get(self.resolve(raw, db_file))
            if not new:
                return m.group(0)
            # Keep the per-drive style (no drive letter) when the file stays on that drive.
            if raw.startswith("\\") and not raw.startswith("\\\\"):
                nd, rest = os.path.splitdrive(new)
                if nd.upper() == drive.upper():
                    new = rest
            changed += 1
            return m.group(1) + xml_escape_attr(new) + m.group(3)

        new_text = _SONG_PATH.sub(sub, text)
        if changed:
            # Make sure the result is still valid XML before replacing the file.
            ET.fromstring(new_text.encode("utf-8") if enc != "utf-16" else new_text.encode("utf-16"))
            write_text(db_file, new_text, enc)
        return changed

    def _rewrite_vdjfolder(self, path: str, pm: PathMap) -> int:
        text, enc, _nl = read_text(path)
        changed = 0

        def sub(m: re.Match) -> str:
            nonlocal changed
            new = pm.get(xml_unescape(m.group(2)))
            if not new:
                return m.group(0)
            changed += 1
            return m.group(1) + xml_escape_attr(new) + m.group(3)

        new_text = _VDJFOLDER_PATH.sub(sub, text)
        if changed:
            write_text(path, new_text, enc)
        return changed

    def update_paths(self, files: list[str], mapping: dict[str, str], include_playlists: bool = True) -> UpdateReport:
        rep = UpdateReport(self.name)
        if self.is_running():
            rep.error = "VirtualDJ is open. Close it and use 'Update DJ libraries' on the History page."
            return rep
        pm = PathMap(mapping)
        for db in files:
            try:
                text, _enc, _nl = read_text(db)
                if not any(pm.get(self.resolve(xml_unescape(m.group(2)), db)) for m in _SONG_PATH.finditer(text)):
                    continue
                rep.backups.append(backup_file(db, self.id))
                n = self._rewrite_db(db, pm)
                if n:
                    rep.changed += n
                    rep.files_changed.append(db)
            except Exception as e:
                rep.messages.append(f"Couldn't update {db}: {e}")
        if include_playlists and files:
            home = os.path.dirname(files[0])
            extra = 0
            lists = []
            for sub in ("Playlists", "MyLists", "Folders", "History"):
                lists += walk_files(os.path.join(home, sub), (".m3u", ".m3u8", ".vdjfolder"))
            for pl in lists:
                try:
                    if pl.lower().endswith(".vdjfolder"):
                        text, _e, _n = read_text(pl)
                        if not any(pm.get(xml_unescape(m.group(2))) for m in _VDJFOLDER_PATH.finditer(text)):
                            continue
                        rep.backups.append(backup_file(pl, self.id))
                        n = self._rewrite_vdjfolder(pl, pm)
                    else:
                        text, _e, _n = read_text(pl)
                        if not any(pm.get(l.strip()) for l in text.splitlines() if l.strip() and not l.startswith("#")):
                            continue
                        rep.backups.append(backup_file(pl, self.id))
                        n = rewrite_m3u(pl, pm)
                    if n:
                        extra += n
                        rep.files_changed.append(pl)
                except Exception as e:
                    rep.messages.append(f"Couldn't update playlist {os.path.basename(pl)}: {e}")
            if extra:
                rep.messages.append(f"{extra} playlist and history entries updated.")
        return rep
