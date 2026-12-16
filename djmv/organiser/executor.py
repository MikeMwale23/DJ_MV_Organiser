"""Apply a move plan, keep a journal, and undo batches.

Safety rules:
* Music files are only ever moved, never deleted. A move across drives copies
  the file, checks the copy is complete, and only then removes the original.
* Nothing is overwritten: if a destination appears between preview and apply,
  a number is added to the name.
* Every move is written to the journal before it happens and marked done
  after, so an interrupted batch (power cut, crash) can be recovered and undone.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field
from typing import Callable

from ..db import Library
from ..paths import fs, norm_key
from .planner import PlannedMove

ARTWORK_NAMES = ("cover.jpg", "folder.jpg", "front.jpg", "cover.png", "folder.png", "albumart.jpg")

DjSync = Callable[[dict[str, str]], str]  # mapping old->new, returns a report


@dataclass
class BatchResult:
    batch_id: int
    moved: int = 0
    failed: int = 0
    skipped: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)
    dj_report: str = ""
    stopped: bool = False


def _free_name(dst: str) -> str:
    if not os.path.exists(fs(dst)):
        return dst
    stem, ext = os.path.splitext(dst)
    n = 2
    while os.path.exists(fs(f"{stem} ({n}){ext}")):
        n += 1
    return f"{stem} ({n}){ext}"


def move_file(src: str, dst: str) -> str:
    """Move one file without ever overwriting. Returns the final destination."""
    if not os.path.isfile(fs(src)):
        raise FileNotFoundError(f"Source not found: {src}")
    os.makedirs(fs(os.path.dirname(dst)), exist_ok=True)
    dst = _free_name(dst)
    same_device = False
    try:
        same_device = os.stat(fs(src)).st_dev == os.stat(fs(os.path.dirname(dst))).st_dev
    except OSError:
        pass
    if same_device:
        # os.rename never overwrites on Windows; we checked the name is free.
        os.rename(fs(src), fs(dst))
        return dst
    part = dst + ".djmv-part"
    shutil.copy2(fs(src), fs(part))
    if os.path.getsize(fs(part)) != os.path.getsize(fs(src)):
        os.remove(fs(part))
        raise OSError("Copy was incomplete; the original was left in place")
    os.replace(fs(part), fs(dst))
    os.remove(fs(src))  # the verified copy is now the file
    return dst


def _copy_artwork(src_dir: str, dst_dir: str) -> list[str]:
    copied = []
    try:
        names = os.listdir(fs(src_dir))
    except OSError:
        return copied
    lower = {n.lower(): n for n in names}
    for art in ARTWORK_NAMES:
        if art in lower:
            s = os.path.join(src_dir, lower[art])
            d = os.path.join(dst_dir, lower[art])
            if not os.path.exists(fs(d)):
                try:
                    shutil.copy2(fs(s), fs(d))
                    copied.append(d)
                except OSError:
                    pass
    return copied


def remove_empty_dirs(dirs: set[str], stop_at: set[str]) -> int:
    """Remove folders left completely empty, walking upwards. Never removes files."""
    stops = {norm_key(s) for s in stop_at if s}
    removed = 0
    for d in sorted(dirs, key=len, reverse=True):
        cur = d
        while cur and norm_key(cur) not in stops:
            try:
                if os.listdir(fs(cur)):
                    break
                os.rmdir(fs(cur))
                removed += 1
            except OSError:
                break
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    return removed


def apply_plan(
    lib: Library,
    plan: list[PlannedMove],
    description: str,
    levels: list[str],
    *,
    copy_artwork: bool = True,
    remove_empty: bool = True,
    protected_dirs: set[str] | None = None,
    dj_sync: DjSync | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> BatchResult:
    moves = [m for m in plan if m.actionable]
    batch_id = lib.create_batch("organise", description, json.dumps(levels))
    res = BatchResult(batch_id)
    with lib.tx() as c:
        ids = []
        for m in moves:
            cur = c.execute(
                "INSERT INTO moves(batch_id, track_id, src, dst, status) VALUES (?, ?, ?, ?, 'pending')",
                (batch_id, m.track_id, m.src, m.dst),
            )
            ids.append(cur.lastrowid)

    mapping: dict[str, str] = {}
    src_dirs: set[str] = set()
    art_done: set[str] = set()
    total = len(moves)
    for i, (m, move_id) in enumerate(zip(moves, ids), 1):
        if should_stop and should_stop():
            res.stopped = True
            with lib.tx() as c:
                c.execute("UPDATE moves SET status='skipped' WHERE batch_id=? AND status='pending'", (batch_id,))
            break
        try:
            final = move_file(m.src, m.dst)
            with lib.tx() as c:
                c.execute("UPDATE moves SET status='done', dst=? WHERE id=?", (final, move_id))
                lib.set_track_path(c, m.track_id, final)
            mapping[m.src] = final
            src_dirs.add(os.path.dirname(m.src))
            res.moved += 1
            if copy_artwork:
                key = norm_key(os.path.dirname(final))
                if key not in art_done:
                    art_done.add(key)
                    for a in _copy_artwork(os.path.dirname(m.src), os.path.dirname(final)):
                        with lib.tx() as c:
                            c.execute(
                                "INSERT INTO moves(batch_id, track_id, src, dst, status) VALUES (?, NULL, '', ?, 'artwork')",
                                (batch_id, a),
                            )
        except Exception as e:
            res.failed += 1
            res.errors.append((m.src, str(e)))
            with lib.tx() as c:
                c.execute("UPDATE moves SET status='failed', error=? WHERE id=?", (str(e)[:500], move_id))
        if progress:
            progress(i, total, os.path.basename(m.src))

    if remove_empty and src_dirs:
        remove_empty_dirs(src_dirs, protected_dirs or set())

    if dj_sync and mapping:
        try:
            res.dj_report = dj_sync(mapping)
        except Exception as e:
            res.dj_report = f"DJ library update failed: {e}"

    status = "done" if res.failed == 0 and not res.stopped else "partial"
    with lib.tx() as c:
        c.execute(
            "UPDATE batches SET status=?, moved=?, failed=?, dj_report=? WHERE id=?",
            (status, res.moved, res.failed, res.dj_report, batch_id),
        )
    return res


def undo_batch(
    lib: Library,
    batch_id: int,
    *,
    remove_empty: bool = True,
    protected_dirs: set[str] | None = None,
    dj_sync: DjSync | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> BatchResult:
    """Put every file in a batch back where it was."""
    res = BatchResult(batch_id)
    moves = lib.batch_moves(batch_id)
    done = [m for m in moves if m["status"] == "done"][::-1]
    artwork = [m for m in moves if m["status"] == "artwork"]
    mapping: dict[str, str] = {}
    dst_dirs: set[str] = set()

    # Remove artwork copies we made (only our copies, never the originals).
    for a in artwork:
        try:
            if os.path.isfile(fs(a["dst"])):
                os.remove(fs(a["dst"]))
                dst_dirs.add(os.path.dirname(a["dst"]))
            with lib.tx() as c:
                c.execute("UPDATE moves SET status='artwork-removed' WHERE id=?", (a["id"],))
        except OSError:
            pass

    for i, m in enumerate(done, 1):
        src, dst = m["src"], m["dst"]
        try:
            if os.path.exists(fs(src)):
                raise FileExistsError("Something else is now at the original location")
            if not os.path.isfile(fs(dst)):
                raise FileNotFoundError("The moved file is no longer where it was put")
            final = move_file(dst, src)
            with lib.tx() as c:
                c.execute("UPDATE moves SET status='undone' WHERE id=?", (m["id"],))
                if m["track_id"]:
                    lib.set_track_path(c, m["track_id"], final)
            mapping[dst] = final
            dst_dirs.add(os.path.dirname(dst))
            res.moved += 1
        except Exception as e:
            res.failed += 1
            res.errors.append((dst, str(e)))
            with lib.tx() as c:
                c.execute("UPDATE moves SET status='undo-failed', error=? WHERE id=?", (str(e)[:500], m["id"]))
        if progress:
            progress(i, len(done), os.path.basename(src))

    if remove_empty and dst_dirs:
        remove_empty_dirs(dst_dirs, protected_dirs or set())
    if dj_sync and mapping:
        try:
            res.dj_report = dj_sync(mapping)
        except Exception as e:
            res.dj_report = f"DJ library update failed: {e}"
    with lib.tx() as c:
        c.execute(
            "UPDATE batches SET status=?, undone_at=?, dj_report=COALESCE(dj_report,'') || ? WHERE id=?",
            (
                "undone" if res.failed == 0 else "partly undone",
                time.time(),
                ("\n\nUndo: " + res.dj_report) if res.dj_report else "",
                batch_id,
            ),
        )
    return res


def recover_interrupted(lib: Library) -> int:
    """Settle batches that were cut off mid-way (crash or power cut). Returns moves fixed."""
    fixed = 0
    for b in lib.query("SELECT id FROM batches WHERE status='applying'"):
        for m in lib.batch_moves(b["id"]):
            if m["status"] != "pending":
                continue
            src_there = os.path.exists(fs(m["src"]))
            dst_there = os.path.exists(fs(m["dst"]))
            with lib.tx() as c:
                if dst_there and not src_there:
                    c.execute("UPDATE moves SET status='done' WHERE id=?", (m["id"],))
                    if m["track_id"]:
                        lib.set_track_path(c, m["track_id"], m["dst"])
                    fixed += 1
                else:
                    c.execute("UPDATE moves SET status='skipped' WHERE id=?", (m["id"],))
        with lib.tx() as c:
            moved = c.execute("SELECT COUNT(*) FROM moves WHERE batch_id=? AND status='done'", (b["id"],)).fetchone()[0]
            c.execute(
                "UPDATE batches SET status='partial', moved=?, dj_report=COALESCE(dj_report,'') || ? WHERE id=?",
                (moved, "This batch was interrupted and has been recovered. DJ libraries may need updating "
                 "with 'Update DJ software again' on the History page.", b["id"]),
            )
        # Clean up half-copied files from a cross-drive move.
        for m in lib.batch_moves(b["id"]):
            part = m["dst"] + ".djmv-part"
            if os.path.exists(fs(part)) and os.path.exists(fs(m["src"])):
                try:
                    os.remove(fs(part))  # incomplete copy; the original is still in place
                except OSError:
                    pass
    return fixed
