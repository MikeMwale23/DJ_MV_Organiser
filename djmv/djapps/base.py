"""Shared pieces for reading and updating DJ software libraries."""
from __future__ import annotations

import os
import shutil
import string
import subprocess
import time
from dataclasses import dataclass, field

from ..paths import IS_WINDOWS, backups_dir, norm_key


@dataclass
class PlayRecord:
    path: str
    play_count: int = 0
    last_played: float | None = None
    first_played: float | None = None


@dataclass
class History:
    records: list[PlayRecord] = field(default_factory=list)
    events: list[tuple[str, float]] = field(default_factory=list)  # (path, played_at)
    messages: list[str] = field(default_factory=list)


@dataclass
class UpdateReport:
    app: str
    changed: int = 0
    files_changed: list[str] = field(default_factory=list)
    backups: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    error: str | None = None

    def text(self) -> str:
        lines = [f"{self.app}: "]
        if self.error:
            lines[0] += f"not updated. {self.error}"
        else:
            lines[0] += f"{self.changed} song path{'s' if self.changed != 1 else ''} updated"
            if self.files_changed:
                lines[0] += f" in {len(self.files_changed)} file{'s' if len(self.files_changed) != 1 else ''}"
            lines[0] += "."
        lines += [f"  {m}" for m in self.messages]
        if self.backups:
            lines.append(f"  Backup saved before changes: {self.backups[0]}"
                         + (f" (+{len(self.backups) - 1} more)" if len(self.backups) > 1 else ""))
        return "\n".join(lines)


class PathMap:
    """Old path -> new path lookup that ignores case and slash style."""

    def __init__(self, mapping: dict[str, str]):
        self._m = {norm_key(k): v for k, v in mapping.items()}

    def __len__(self) -> int:
        return len(self._m)

    def get(self, old: str) -> str | None:
        return self._m.get(norm_key(old))


class DJApp:
    id = ""
    name = ""
    process_names: tuple[str, ...] = ()
    history_support = "full"     # full | partial | none
    path_support = "full"        # full | partial | none
    notes = ""

    def default_locations(self) -> list[str]:
        return []

    def find(self, override: str | None = None) -> list[str]:
        """Library files that exist, from the override path or the usual places."""
        cands = []
        if override:
            if os.path.isdir(override):
                cands += self.files_in_folder(override)
            else:
                cands.append(override)
        else:
            cands += self.default_locations()
        seen, out = set(), []
        for c in cands:
            k = norm_key(c)
            if k not in seen and os.path.isfile(c):
                seen.add(k)
                out.append(c)
        return out

    def files_in_folder(self, folder: str) -> list[str]:
        return []

    def read_history(self, files: list[str]) -> History:
        return History()

    def update_paths(self, files: list[str], mapping: dict[str, str], include_playlists: bool = True) -> UpdateReport:
        return UpdateReport(self.name, error="Updating paths isn't supported for this app.")

    def is_running(self) -> bool:
        return any(p.lower() in running_processes() for p in self.process_names)


_proc_cache: tuple[float, set[str]] = (0.0, set())


def running_processes() -> set[str]:
    """Lower-case names of running programs (Windows only; empty elsewhere)."""
    global _proc_cache
    if not IS_WINDOWS:
        return set()
    if time.time() - _proc_cache[0] < 3:
        return _proc_cache[1]
    names: set[str] = set()
    try:
        out = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        for line in out.splitlines():
            if line.startswith('"'):
                names.add(line.split('","')[0].strip('"').lower())
    except Exception:
        pass
    _proc_cache = (time.time(), names)
    return names


def drive_roots() -> list[str]:
    """Every drive root that exists, like C:\\ and D:\\ (Windows only)."""
    if not IS_WINDOWS:
        return []
    roots = []
    try:
        import ctypes

        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i, letter in enumerate(string.ascii_uppercase):
            if mask & (1 << i):
                roots.append(f"{letter}:\\")
    except Exception:
        roots = [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]
    return roots


def backup_file(path: str, app_id: str) -> str:
    """Copy a DJ library file to the app's backup folder before changing it."""
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    dest_dir = backups_dir() / app_id / stamp
    dest_dir.mkdir(parents=True, exist_ok=True)
    base = os.path.basename(path)
    dest = dest_dir / base
    n = 2
    while dest.exists():
        dest = dest_dir / f"{n}_{base}"
        n += 1
    shutil.copy2(path, dest)
    # SQLite side files hold unsaved changes; keep them with the backup.
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.exists(path + suffix):
            shutil.copy2(path + suffix, str(dest) + suffix)
    return str(dest)


def atomic_write_bytes(path: str, data: bytes) -> None:
    tmp = path + ".djmv-tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_text(path: str) -> tuple[str, str, str]:
    """Read a text file, returning (text, encoding, newline style)."""
    raw = open(path, "rb").read()
    enc = "utf-8"
    if raw.startswith(b"\xef\xbb\xbf"):
        enc = "utf-8-sig"
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc = "utf-16"
    try:
        text = raw.decode(enc)
    except UnicodeDecodeError:
        enc = "cp1252"
        text = raw.decode(enc, "replace")
    nl = "\r\n" if "\r\n" in text else "\n"
    return text, enc, nl


def write_text(path: str, text: str, enc: str) -> None:
    atomic_write_bytes(path, text.encode(enc))


def xml_unescape(s: str) -> str:
    import html

    return html.unescape(s)


def xml_escape_attr(s: str) -> str:
    return (
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def rewrite_m3u(path: str, pm: PathMap) -> int:
    """Update song paths in an .m3u/.m3u8 playlist. Returns lines changed."""
    text, enc, nl = read_text(path)
    lines = text.split(nl)
    base = os.path.dirname(path)
    changed = 0
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        absolute = os.path.isabs(s) or (len(s) > 2 and s[1] == ":")
        full = s if absolute else os.path.normpath(os.path.join(base, s))
        new = pm.get(full)
        if new:
            if not absolute:
                try:
                    new = os.path.relpath(new, base)
                except ValueError:  # different drive: must be absolute
                    pass
            lines[i] = line.replace(s, new)
            changed += 1
    if changed:
        write_text(path, nl.join(lines), enc)
    return changed


def walk_files(folder: str, exts: tuple[str, ...]) -> list[str]:
    out = []
    if not os.path.isdir(folder):
        return out
    for dp, _dn, fn in os.walk(folder):
        for f in fn:
            if f.lower().endswith(exts):
                out.append(os.path.join(dp, f))
    return out
