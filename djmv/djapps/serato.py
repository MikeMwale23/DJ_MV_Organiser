"""Serato DJ: "database V2" and crate files in the _Serato_ folder.

Both files are a list of fields: a 4-letter tag, a 4-byte big-endian length,
then the value. Tags starting with "o" hold more fields (one "otrk" per song).
Text fields ("t...", "p...") are UTF-16 big-endian. The song path is "pfil"
in the database and "ptrk" in crates, stored relative to the root of the drive
that holds the _Serato_ folder (no drive letter).

Serato keeps a played / not played mark per song ("bply") rather than a play
count; dated play counts live in Serato's history sessions, which this app
doesn't read yet. Cue points and beatgrids are stored inside the music files
themselves, so they always move with the file.
"""
from __future__ import annotations

import os
import struct

from ..paths import music_dir
from .base import (
    DJApp, History, PathMap, PlayRecord, UpdateReport, atomic_write_bytes, backup_file, drive_roots,
    walk_files,
)


def parse_fields(data: bytes) -> list[tuple[str, object]]:
    """Parse Serato fields. Containers become lists; other values stay as raw bytes."""
    out = []
    i = 0
    n = len(data)
    while i + 8 <= n:
        tag = data[i : i + 4].decode("latin-1")
        length = struct.unpack(">I", data[i + 4 : i + 8])[0]
        val = data[i + 8 : i + 8 + length]
        i += 8 + length
        if tag == "otrk":  # only song records are opened; everything else is kept byte for byte
            out.append((tag, parse_fields(val)))
        else:
            out.append((tag, val))
    return out


def build_fields(fields: list[tuple[str, object]]) -> bytes:
    parts = []
    for tag, val in fields:
        body = build_fields(val) if isinstance(val, list) else val
        parts.append(tag.encode("latin-1") + struct.pack(">I", len(body)) + body)
    return b"".join(parts)


def text(val: bytes) -> str:
    return val.decode("utf-16-be", "replace").rstrip("\x00")


def enc_text(s: str) -> bytes:
    return s.encode("utf-16-be")


class Serato(DJApp):
    id = "serato"
    name = "Serato DJ"
    process_names = ("serato dj pro.exe", "serato dj lite.exe", "serato dj.exe")
    history_support = "partial"
    path_support = "full"
    notes = ("Reads which songs have been played (Serato keeps a played mark, not a count) and updates "
             "song paths in the database and crates after a move. Cue points live inside the files, so "
             "they always move with them. Close Serato before organising.")

    def default_locations(self) -> list[str]:
        locs = [os.path.join(str(music_dir()), "_Serato_", "database V2")]
        for root in drive_roots():
            locs.append(os.path.join(root, "_Serato_", "database V2"))
        return locs

    def files_in_folder(self, folder: str) -> list[str]:
        if os.path.basename(folder).lower() == "_serato_":
            return [os.path.join(folder, "database V2")]
        return [os.path.join(folder, "_Serato_", "database V2")]

    @staticmethod
    def _drive(db_file: str) -> str:
        return os.path.splitdrive(os.path.abspath(db_file))[0]

    def resolve(self, stored: str, db_file: str) -> str:
        drive = self._drive(db_file)
        if drive:
            return drive + "\\" + stored.replace("/", "\\").lstrip("\\")
        return "/" + stored.lstrip("/")  # non-Windows (tests, macOS)

    def to_stored(self, path: str, db_file: str, like: str) -> str | None:
        """Path as Serato stores it on this database's drive; None if on another drive."""
        drive = self._drive(db_file)
        nd, rest = os.path.splitdrive(path)
        if drive and nd.upper() != drive.upper():
            return None
        rest = rest.lstrip("\\/")
        sep = "/" if "/" in like or "\\" not in like else "\\"
        return rest.replace("\\", "/").replace("/", sep)

    def read_history(self, files: list[str]) -> History:
        h = History()
        for f in files:
            try:
                fields = parse_fields(open(f, "rb").read())
            except OSError as e:
                h.messages.append(f"Couldn't read {f}: {e}")
                continue
            for tag, val in fields:
                if tag != "otrk" or not isinstance(val, list):
                    continue
                d = dict((t, v) for t, v in val if not isinstance(v, list))
                if "pfil" not in d:
                    continue
                played = d.get("bply", b"\x00")[:1] == b"\x01"
                if played:
                    h.records.append(PlayRecord(self.resolve(text(d["pfil"]), f), 1, None, None))
        if h.records:
            h.messages.append("Serato only marks songs as played, so each counts as one play.")
        return h

    def _rewrite(self, path: str, field: str, pm: PathMap, db_file: str, rep: UpdateReport) -> int:
        fields = parse_fields(open(path, "rb").read())
        changed = 0
        skipped = 0
        for tag, val in fields:
            if tag != "otrk" or not isinstance(val, list):
                continue
            for j, (t, v) in enumerate(val):
                if t == field and isinstance(v, bytes):
                    stored = text(v)
                    new = pm.get(self.resolve(stored, db_file))
                    if new:
                        s = self.to_stored(new, db_file, stored)
                        if s is None:
                            skipped += 1
                            continue
                        val[j] = (t, enc_text(s))
                        changed += 1
        if skipped:
            rep.messages.append(
                f"{skipped} song(s) moved to a different drive; re-add them in Serato from the new folder."
            )
        if changed:
            rep.backups.append(backup_file(path, self.id))
            atomic_write_bytes(path, build_fields(fields))
            rep.files_changed.append(path)
        return changed

    def update_paths(self, files: list[str], mapping: dict[str, str], include_playlists: bool = True) -> UpdateReport:
        rep = UpdateReport(self.name)
        if self.is_running():
            rep.error = "Serato is open. Close it and use 'Update DJ libraries' on the History page."
            return rep
        pm = PathMap(mapping)
        for db in files:
            try:
                rep.changed += self._rewrite(db, "pfil", pm, db, rep)
                if include_playlists:
                    crates = walk_files(os.path.join(os.path.dirname(db), "Subcrates"), (".crate",))
                    n = 0
                    for crate in crates:
                        n += self._rewrite(crate, "ptrk", pm, db, rep)
                    if n:
                        rep.messages.append(f"{n} crate entries updated.")
            except Exception as e:
                rep.messages.append(f"Couldn't update {db}: {e}")
        return rep
