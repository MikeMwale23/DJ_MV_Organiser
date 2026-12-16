"""Undoable tag edits: the bulk tag editor, the Tag Doctor's fixes and album art all go through here.

Each batch records, per song, the old and new values of every field it touched. Old album art is
saved to a file in the app's data folder before it is replaced, so undo can put it back exactly.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable

from .db import Library
from .paths import app_data_dir, fs
from .tags import EDITABLE_FIELDS, current_values, read_art, read_file, write_art, write_tags

ART = "__art__"   # pseudo-field: new value is a path to the image bytes kept in the art store


@dataclass
class TagEditResult:
    batch_id: int
    changed: int = 0
    unchanged: int = 0
    failed: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)


def art_store() -> str:
    d = os.path.join(str(app_data_dir()), "art")
    os.makedirs(d, exist_ok=True)
    return d


def store_art(data: bytes) -> str:
    """Keep image bytes in the art store (named by content) and return the file path."""
    h = hashlib.sha1(data).hexdigest()
    path = os.path.join(art_store(), f"{h}.img")
    if not os.path.exists(path):
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    return path


def _same(a, b) -> bool:
    na = None if a in (None, "") else str(a).strip()
    nb = None if b in (None, "") else str(b).strip()
    if na is not None and nb is not None:
        try:
            return abs(float(na) - float(nb)) < 1e-6
        except ValueError:
            return na == nb
    return na == nb


def apply_tag_edits(
    lib: Library,
    edits: dict[int, dict],
    kind: str,
    description: str,
    progress: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> TagEditResult:
    """Write tags for many songs. `edits` maps track id -> {field: new value}.

    A field may be ART with the bytes of the new cover (or None to remove art). Values equal to
    what the file already has are skipped. Returns counts; every change can be undone.
    """
    with lib.tx() as c:
        cur = c.execute("INSERT INTO tag_batches(created, kind, description, count) VALUES (?, ?, ?, 0)",
                        (time.time(), kind, description))
        batch_id = int(cur.lastrowid)
    res = TagEditResult(batch_id)
    ids = list(edits)
    tracks = {t["id"]: t for t in lib.tracks_by_ids(ids)}
    art_cache: dict[int, str] = {}
    for i, tid in enumerate(ids, 1):
        if should_stop and should_stop():
            break
        t = tracks.get(tid)
        if not t:
            continue
        path = t["path"]
        want = dict(edits[tid])
        try:
            row = read_file(fs(path))
            old_all = current_values(row)
            fields = {k: v for k, v in want.items() if k in EDITABLE_FIELDS and not _same(old_all.get(k), v)}
            new_art = want.get(ART, False) if ART in want else False
            art_backup = None
            art_new_path = None
            if new_art is not False:
                old_art = read_art(fs(path))
                if new_art is None and old_art is None:
                    new_art = False
                elif new_art is not None and old_art == new_art:
                    new_art = False
                else:
                    art_backup = store_art(old_art) if old_art else ""
                    if new_art is not None:
                        key = id(new_art)
                        art_new_path = art_cache.get(key) or store_art(new_art)
                        art_cache[key] = art_new_path
            if not fields and new_art is False:
                res.unchanged += 1
                if progress:
                    progress(i, len(ids))
                continue
            old = {k: old_all.get(k) for k in fields}
            new = dict(fields)
            if new_art is not False:
                old[ART] = art_backup or None
                new[ART] = art_new_path
            with lib.tx() as c:  # journal before touching the file
                cur = c.execute(
                    "INSERT INTO tag_edits(batch_id, track_id, path, old_json, new_json, art_backup, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'applying')",
                    (batch_id, tid, path, json.dumps(old), json.dumps(new), art_backup),
                )
                edit_id = cur.lastrowid
            if fields:
                write_tags(fs(path), fields)
            if new_art is not False:
                write_art(fs(path), new_art)
            lib.refresh_after_tag_write(tid, path)
            with lib.tx() as c:
                c.execute("UPDATE tag_edits SET status='done' WHERE id=?", (edit_id,))
            res.changed += 1
        except Exception as e:
            res.failed += 1
            res.errors.append((path, str(e)[:300]))
            with lib.tx() as c:
                c.execute("UPDATE tag_edits SET status='failed', error=? WHERE batch_id=? AND track_id=? "
                          "AND status='applying'", (str(e)[:300], batch_id, tid))
        if progress:
            progress(i, len(ids))
    with lib.tx() as c:
        c.execute("UPDATE tag_batches SET count=?, failed=? WHERE id=?", (res.changed, res.failed, batch_id))
    return res


def undo_tag_batch(lib: Library, batch_id: int,
                   progress: Callable[[int, int], None] | None = None) -> TagEditResult:
    """Put back the old values of every song changed in a batch (newest change first)."""
    res = TagEditResult(batch_id)
    rows = [dict(r) for r in lib.query(
        "SELECT * FROM tag_edits WHERE batch_id=? AND status IN ('done','applying') ORDER BY id DESC",
        (batch_id,))]
    for i, e in enumerate(rows, 1):
        t = lib.track(e["track_id"]) if e["track_id"] else None
        path = t["path"] if t else e["path"]
        try:
            old = json.loads(e["old_json"] or "{}")
            fields = {k: v for k, v in old.items() if k != ART}
            if fields:
                write_tags(fs(path), fields)
            if ART in old:
                data = None
                if old[ART]:
                    with open(old[ART], "rb") as fh:
                        data = fh.read()
                write_art(fs(path), data)
            lib.refresh_after_tag_write(e["track_id"], path)
            with lib.tx() as c:
                c.execute("UPDATE tag_edits SET status='undone' WHERE id=?", (e["id"],))
            res.changed += 1
        except Exception as ex:
            res.failed += 1
            res.errors.append((path, str(ex)[:300]))
        if progress:
            progress(i, len(rows))
    with lib.tx() as c:
        c.execute("UPDATE tag_batches SET undone=1 WHERE id=?", (batch_id,))
    return res


def tag_batches(lib: Library, limit: int = 300) -> list[dict]:
    return [dict(r) for r in lib.query("SELECT * FROM tag_batches ORDER BY id DESC LIMIT ?", (limit,))]


def batch_edits(lib: Library, batch_id: int) -> list[dict]:
    out = []
    for r in lib.query("SELECT * FROM tag_edits WHERE batch_id=? ORDER BY id", (batch_id,)):
        d = dict(r)
        d["old"] = json.loads(d.get("old_json") or "{}")
        d["new"] = json.loads(d.get("new_json") or "{}")
        out.append(d)
    return out


def recover_interrupted_tag_edits(lib: Library) -> int:
    """Edits left 'applying' by a crash: the journal still has the old values, so mark them done
    when the file shows the new values (undo can then restore them), otherwise failed."""
    rows = [dict(r) for r in lib.query("SELECT * FROM tag_edits WHERE status='applying'")]
    for e in rows:
        status = "failed"
        try:
            new = json.loads(e["new_json"] or "{}")
            cur = current_values(read_file(fs(e["path"])))
            if all(_same(cur.get(k), v) for k, v in new.items() if k != ART):
                status = "done"
        except Exception:
            pass
        with lib.tx() as c:
            c.execute("UPDATE tag_edits SET status=?, error=COALESCE(error, 'Interrupted') WHERE id=?",
                      (status, e["id"]))
    return len(rows)
