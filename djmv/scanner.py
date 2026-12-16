"""Scanning library folders: find music files, read tags for new or changed ones."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from . import AUDIO_EXTENSIONS
from .db import Library
from .paths import fs, norm_key
from .tags import read_file

ProgressFn = Callable[[int, int, str], None]


@dataclass
class ScanResult:
    found: int = 0
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    missing: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)


def iter_audio_files(root: str):
    """Yield every audio file under root, skipping hidden and system folders."""
    skip_dirs = {"$recycle.bin", "system volume information", "_serato_", "virtualdj", "engine library"}
    for dirpath, dirnames, filenames in os.walk(fs(root)):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in skip_dirs]
        for name in filenames:
            if name.startswith("._"):
                continue
            if os.path.splitext(name)[1].lower() in AUDIO_EXTENSIONS:
                p = os.path.join(dirpath, name)
                if p.startswith("\\\\?\\"):
                    p = p[4:]
                yield p


def scan_folders(
    lib: Library,
    folders: list[str],
    progress: ProgressFn | None = None,
    should_stop: Callable[[], bool] | None = None,
    threads: int = 4,
) -> ScanResult:
    """Bring the library in line with what is on disk in the given folders."""
    res = ScanResult()
    for root in folders:
        if not os.path.isdir(fs(root)):
            res.errors.append((root, "Folder not found"))
            continue
        known = lib.file_states(root)
        seen_ids: set[int] = set()
        todo: list[str] = []
        unchanged: list[int] = []
        if progress:
            progress(0, 0, f"Looking for music in {root}")
        for p in iter_audio_files(root):
            if should_stop and should_stop():
                return res
            res.found += 1
            key = norm_key(p)
            try:
                st = os.stat(fs(p))
            except OSError as e:
                res.errors.append((p, str(e)))
                continue
            k = known.get(key)
            if k:
                seen_ids.add(k[0])
                if k[1] == st.st_size and k[2] is not None and abs(k[2] - st.st_mtime) < 0.01:
                    unchanged.append(k[0])
                    continue
            todo.append(p)
            if progress and res.found % 500 == 0:
                progress(0, 0, f"Found {res.found:,} songs so far")

        res.unchanged += len(unchanged)
        lib.touch_seen(unchanged)

        total = len(todo)
        done = 0
        batch: list[dict] = []

        def read(p: str):
            try:
                return read_file(p), None
            except Exception as e:  # unreadable file: keep going
                return None, (p, str(e))

        with ThreadPoolExecutor(max_workers=max(1, threads)) as pool:
            for row, err in pool.map(read, todo):
                if should_stop and should_stop():
                    break
                done += 1
                if err:
                    res.errors.append(err)
                else:
                    if norm_key(row["path"]) in known:
                        res.updated += 1
                    else:
                        res.added += 1
                    batch.append(row)
                if len(batch) >= 300:
                    lib.upsert_tracks(batch)
                    batch = []
                if progress and (done % 50 == 0 or done == total):
                    progress(done, total, f"Reading tags {done:,} of {total:,}")
        if batch:
            lib.upsert_tracks(batch)

        # Anything we knew about in this folder that is no longer on disk.
        new_states = lib.file_states(root)
        present = {norm_key(p) for p in todo} | {k for k, v in known.items() if v[0] in seen_ids}
        gone = [v[0] for k, v in new_states.items() if k not in present]
        if gone and not (should_stop and should_stop()):
            lib.mark_missing(gone)
            res.missing += len(gone)
    return res


def rescan_paths(lib: Library, paths: list[str]) -> None:
    """Re-read tags for specific files (after a genre edit, for example)."""
    rows = []
    for p in paths:
        try:
            rows.append(read_file(p))
        except Exception:
            continue
    if rows:
        lib.upsert_tracks(rows)
