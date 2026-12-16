"""DJ apps whose library is an SQLite database: Engine DJ and DJUCED.

Engine DJ (Denon / Numark / RANE): Engine Library\\Database2\\m.db, table Track,
with "path" stored relative to the Engine Library folder and "filename". Newer
versions also keep "timeLastPlayed" and "isPlayed" on Track; play history is
otherwise in the history database. Engine DJ asks third-party tools not to
change the database schema and not to run alongside Engine DJ: this app only
updates the path values, never the schema, and refuses while Engine DJ is open.

DJUCED (Hercules): Documents\\DJUCED\\DJUCED.db. Its layout isn't published, so the
app looks for a table with a file path column (and play count / last played
columns where present) and treats DJUCED support as experimental.
"""
from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime

from ..paths import documents_dir, music_dir
from .base import DJApp, History, PathMap, PlayRecord, UpdateReport, backup_file, drive_roots


def _connect(path: str, readonly: bool) -> sqlite3.Connection:
    if readonly:
        uri = "file:" + path.replace("\\", "/") + "?mode=ro"
        return sqlite3.connect(uri, uri=True, timeout=10)
    return sqlite3.connect(path, timeout=10)


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]


def _to_ts(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        if f > 1e12:      # milliseconds
            f /= 1000.0
        return f if f > 0 else None
    s = str(v)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return time.mktime(datetime.strptime(s[:19], fmt).timetuple())
        except ValueError:
            continue
    try:
        return _to_ts(float(s))
    except ValueError:
        return None


class EngineDJ(DJApp):
    id = "engine"
    name = "Engine DJ"
    process_names = ("engine dj.exe", "engine prime.exe", "enginedj.exe")
    history_support = "partial"
    path_support = "full"
    notes = ("Reads last played and played marks where Engine DJ stores them, and updates song paths in "
             "the Engine Library database after a move (values only, never the database layout). "
             "Close Engine DJ before organising.")

    def default_locations(self) -> list[str]:
        locs = [os.path.join(str(music_dir()), "Engine Library", "Database2", "m.db")]
        for root in drive_roots():
            locs.append(os.path.join(root, "Engine Library", "Database2", "m.db"))
        return locs

    def files_in_folder(self, folder: str) -> list[str]:
        if os.path.basename(folder).lower() == "database2":
            return [os.path.join(folder, "m.db")]
        return [os.path.join(folder, "Database2", "m.db"), os.path.join(folder, "Engine Library", "Database2", "m.db")]

    @staticmethod
    def library_root(db_file: str) -> str:
        return os.path.dirname(os.path.dirname(os.path.abspath(db_file)))

    def resolve(self, stored: str, db_file: str) -> str:
        s = stored.replace("/", os.sep)
        if os.path.isabs(s) or (len(s) > 1 and s[1] == ":"):
            return os.path.normpath(s)
        return os.path.normpath(os.path.join(self.library_root(db_file), s))

    def to_stored(self, path: str, db_file: str) -> str:
        root = self.library_root(db_file)
        try:
            rel = os.path.relpath(path, root)
        except ValueError:  # different drive
            rel = path
        return rel.replace("\\", "/")

    def read_history(self, files: list[str]) -> History:
        h = History()
        for f in files:
            try:
                conn = _connect(f, True)
                cols = _columns(conn, "Track")
                if "path" not in cols:
                    h.messages.append(f"{f}: no Track table with paths; is this an Engine DJ library?")
                    continue
                want = ["path"] + [c for c in ("timeLastPlayed", "isPlayed") if c in cols]
                for row in conn.execute(f"SELECT {', '.join(want)} FROM Track"):
                    d = dict(zip(want, row))
                    last = _to_ts(d.get("timeLastPlayed"))
                    played = bool(d.get("isPlayed")) or bool(last)
                    if played and d["path"]:
                        h.records.append(PlayRecord(self.resolve(d["path"], f), 1, last, None))
                conn.close()
            except sqlite3.Error as e:
                h.messages.append(f"Couldn't read {f}: {e}")
        if h.records:
            h.messages.append("Engine DJ marks songs as played; each counts as one play.")
        return h

    def update_paths(self, files: list[str], mapping: dict[str, str], include_playlists: bool = True) -> UpdateReport:
        rep = UpdateReport(self.name)
        if self.is_running():
            rep.error = "Engine DJ is open. Close it and use 'Update DJ libraries' on the History page."
            return rep
        pm = PathMap(mapping)
        for f in files:
            try:
                conn = _connect(f, True)
                cols = _columns(conn, "Track")
                rows = conn.execute("SELECT id, path FROM Track").fetchall()
                conn.close()
                updates = []
                for tid, stored in rows:
                    if not stored:
                        continue
                    new = pm.get(self.resolve(stored, f))
                    if new:
                        updates.append((self.to_stored(new, f), os.path.basename(new), tid))
                if not updates:
                    continue
                rep.backups.append(backup_file(f, self.id))
                conn = _connect(f, False)
                with conn:
                    if "filename" in cols:
                        conn.executemany("UPDATE Track SET path=?, filename=? WHERE id=?", updates)
                    else:
                        conn.executemany("UPDATE Track SET path=? WHERE id=?", [(u[0], u[2]) for u in updates])
                conn.close()
                rep.changed += len(updates)
                rep.files_changed.append(f)
            except sqlite3.Error as e:
                rep.messages.append(f"Couldn't update {f}: {e}")
        return rep


class Djuced(DJApp):
    id = "djuced"
    name = "DJUCED"
    process_names = ("djuced.exe", "djuced 6.exe")
    history_support = "partial"
    path_support = "partial"
    notes = ("Experimental: DJUCED doesn't publish its database layout, so the app finds the song table "
             "itself. Reads play counts where present and updates song paths after a move. If anything "
             "looks wrong, DJUCED's own Check Library > Relocate can also find moved songs.")

    PATH_NAMES = ("absolutepath", "path", "filepath", "file_path", "location", "filename", "file")
    COUNT_NAMES = ("playcount", "play_count", "plays", "timesplayed", "nbplayed")
    LAST_NAMES = ("lastplayed", "last_played", "lastplay", "datelastplayed", "last_play")

    def default_locations(self) -> list[str]:
        d = documents_dir() / "DJUCED"
        return [str(d / "DJUCED.db"), str(d / "djuced.db")]

    def files_in_folder(self, folder: str) -> list[str]:
        return [os.path.join(folder, "DJUCED.db"), os.path.join(folder, "djuced.db")]

    def _layout(self, conn: sqlite3.Connection):
        """Find (table, id column, path column, count column, last column)."""
        best = None
        for t in _tables(conn):
            cols = _columns(conn, t)
            low = {c.lower(): c for c in cols}
            path_col = next((low[n] for n in self.PATH_NAMES if n in low), None)
            if not path_col:
                continue
            # The column must actually hold full paths to music files.
            try:
                sample = [r[0] for r in conn.execute(f'SELECT "{path_col}" FROM "{t}" LIMIT 50') if r[0]]
            except sqlite3.Error:
                continue
            hits = sum(1 for s in sample if isinstance(s, str) and (":" in s or s.startswith("/")) and "." in s[-6:])
            if not sample or hits < len(sample) * 0.6:
                continue
            id_col = low.get("id") or low.get("rowid") or "rowid"
            count_col = next((low[n] for n in self.COUNT_NAMES if n in low), None)
            last_col = next((low[n] for n in self.LAST_NAMES if n in low), None)
            score = hits + (5 if count_col else 0) + (2 if "track" in t.lower() else 0)
            if best is None or score > best[0]:
                best = (score, t, id_col, path_col, count_col, last_col)
        return best[1:] if best else None

    def read_history(self, files: list[str]) -> History:
        h = History()
        for f in files:
            try:
                conn = _connect(f, True)
                lay = self._layout(conn)
                if not lay:
                    h.messages.append("Couldn't recognise this DJUCED database version.")
                    continue
                t, _id, pc, cc, lc = lay
                cols = [pc] + [c for c in (cc, lc) if c]
                for row in conn.execute(f'SELECT {", ".join(chr(34) + c + chr(34) for c in cols)} FROM "{t}"'):
                    d = dict(zip(cols, row))
                    count = int(d.get(cc) or 0) if cc else 0
                    last = _to_ts(d.get(lc)) if lc else None
                    if (count or last) and d[pc]:
                        h.records.append(PlayRecord(str(d[pc]).replace("/", "\\") if ":" in str(d[pc]) else str(d[pc]),
                                                    count, last, None))
                conn.close()
            except sqlite3.Error as e:
                h.messages.append(f"Couldn't read {f}: {e}")
        return h

    def update_paths(self, files: list[str], mapping: dict[str, str], include_playlists: bool = True) -> UpdateReport:
        rep = UpdateReport(self.name)
        if self.is_running():
            rep.error = "DJUCED is open. Close it and use 'Update DJ libraries' on the History page."
            return rep
        pm = PathMap(mapping)
        for f in files:
            try:
                conn = _connect(f, True)
                lay = self._layout(conn)
                if not lay:
                    rep.error = "Couldn't recognise this DJUCED database version, so it was left unchanged."
                    conn.close()
                    continue
                t, idc, pc, _cc, _lc = lay
                rows = conn.execute(f'SELECT "{idc}", "{pc}" FROM "{t}"').fetchall()
                conn.close()
                updates = []
                for rid, stored in rows:
                    if not stored:
                        continue
                    new = pm.get(str(stored))
                    if new:
                        if "/" in str(stored) and "\\" not in str(stored):
                            new = new.replace("\\", "/")
                        updates.append((new, rid))
                if not updates:
                    continue
                rep.backups.append(backup_file(f, self.id))
                conn = _connect(f, False)
                with conn:
                    conn.executemany(f'UPDATE "{t}" SET "{pc}"=? WHERE "{idc}"=?', updates)
                conn.close()
                rep.changed += len(updates)
                rep.files_changed.append(f)
            except sqlite3.Error as e:
                rep.messages.append(f"Couldn't update {f}: {e}")
        return rep
