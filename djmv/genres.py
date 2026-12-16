"""Assign a genre to many songs at once, with undo."""
from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from .db import Library
from .paths import fs
from .tags import read_file, write_genre

# Common DJ genres offered as suggestions alongside the ones already in the library.
COMMON_GENRES = [
    "Afro House", "Afrobeats", "Amapiano", "Bongo Flava", "Breaks", "Dancehall", "Deep House",
    "Disco", "Drum & Bass", "Dubstep", "EDM", "Electro", "Funk", "Garage", "Gospel", "Gqom",
    "Hip-Hop", "House", "Jazz", "Kizomba", "Kwaito", "Latin", "Pop", "R&B", "Reggae", "Reggaeton",
    "Rock", "Rumba", "Soul", "Tech House", "Techno", "Trance", "Trap", "Zambian", "Zouk",
]


@dataclass
class GenreResult:
    batch_id: int
    changed: int = 0
    failed: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)


def genre_counts(tracks: list[dict]) -> Counter:
    return Counter((t.get("genre") or "").strip() for t in tracks if (t.get("genre") or "").strip())


def assign_genre(
    lib: Library,
    track_ids: list[int],
    genre: str,
    progress: Callable[[int, int], None] | None = None,
) -> GenreResult:
    genre = genre.strip()
    tracks = lib.tracks_by_ids(track_ids)
    with lib.tx() as c:
        cur = c.execute(
            "INSERT INTO genre_batches(created, genre, count) VALUES (?, ?, ?)", (time.time(), genre, len(tracks))
        )
        batch_id = int(cur.lastrowid)
    res = GenreResult(batch_id)
    for i, t in enumerate(tracks, 1):
        old = t.get("genre")
        try:
            write_genre(fs(t["path"]), genre)
            row = read_file(t["path"])
            lib.upsert_tracks([row])
            status, err = "done", None
            res.changed += 1
        except Exception as e:
            status, err = "failed", str(e)[:300]
            res.failed += 1
            res.errors.append((t["path"], str(e)))
        with lib.tx() as c:
            c.execute(
                "INSERT INTO genre_edits(batch_id, track_id, path, old_genre, new_genre, status, error) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (batch_id, t["id"], t["path"], old, genre, status, err),
            )
        if progress:
            progress(i, len(tracks))
    with lib.tx() as c:
        c.execute("UPDATE genre_batches SET count=? WHERE id=?", (res.changed, batch_id))
    return res


def undo_genre_batch(lib: Library, batch_id: int) -> GenreResult:
    res = GenreResult(batch_id)
    edits = [dict(r) for r in lib.query(
        "SELECT * FROM genre_edits WHERE batch_id=? AND status='done' ORDER BY id DESC", (batch_id,)
    )]
    for e in edits:
        # The file may have been moved since: use its current path.
        t = lib.track(e["track_id"]) if e["track_id"] else None
        path = t["path"] if t else e["path"]
        try:
            write_genre(fs(path), e["old_genre"] or "")
            lib.upsert_tracks([read_file(path)])
            with lib.tx() as c:
                c.execute("UPDATE genre_edits SET status='undone' WHERE id=?", (e["id"],))
            res.changed += 1
        except Exception as ex:
            res.failed += 1
            res.errors.append((path, str(ex)))
    with lib.tx() as c:
        c.execute("UPDATE genre_batches SET undone=1 WHERE id=?", (batch_id,))
    return res


def genre_batches(lib: Library) -> list[dict]:
    return [dict(r) for r in lib.query("SELECT * FROM genre_batches ORDER BY id DESC LIMIT 200")]
