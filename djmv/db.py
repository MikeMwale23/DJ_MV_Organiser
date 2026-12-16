"""The app's own library database (SQLite).

Holds tracks and their tags, audio analysis results (BPM, key, energy,
danceability, heat), play history read from DJ software, and the journal of
every file move and genre edit so each batch can be undone.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator

from .paths import app_data_dir, norm_key

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS tracks (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL,
    path_key TEXT NOT NULL UNIQUE,
    folder TEXT, filename TEXT, ext TEXT,
    size INTEGER, mtime REAL,
    title TEXT, artist TEXT, album TEXT, albumartist TEXT, genre TEXT,
    year INTEGER, date_tag TEXT, track_no INTEGER, disc_no INTEGER,
    duration REAL, bitrate INTEGER, sample_rate INTEGER,
    tag_bpm REAL, tag_key TEXT, comment TEXT, label TEXT, compilation INTEGER DEFAULT 0,
    added_at REAL, last_seen REAL, missing INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_tracks_folder ON tracks(folder);
CREATE INDEX IF NOT EXISTS ix_tracks_genre ON tracks(genre);

CREATE TABLE IF NOT EXISTS analysis (
    track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    bpm REAL, bpm_confidence REAL,
    key TEXT, camelot TEXT, key_confidence REAL,
    energy REAL, danceability REAL, heat_score REAL,
    loudness_db REAL, bass_ratio REAL, brightness REAL,
    pulse_clarity REAL, onset_rate REAL,
    size INTEGER, mtime REAL, analysed_at REAL, version INTEGER, error TEXT
);

CREATE TABLE IF NOT EXISTS plays (
    track_id INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    play_count INTEGER DEFAULT 0,
    last_played REAL,
    first_played REAL,
    PRIMARY KEY (track_id, source)
);

CREATE TABLE IF NOT EXISTS play_events (
    track_id INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    played_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_play_events_track ON play_events(track_id);

CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY,
    created REAL, kind TEXT, description TEXT, levels TEXT,
    status TEXT, moved INTEGER DEFAULT 0, failed INTEGER DEFAULT 0,
    dj_report TEXT, undone_at REAL
);

CREATE TABLE IF NOT EXISTS moves (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER REFERENCES batches(id),
    track_id INTEGER,
    src TEXT NOT NULL, dst TEXT NOT NULL,
    status TEXT NOT NULL, error TEXT
);
CREATE INDEX IF NOT EXISTS ix_moves_batch ON moves(batch_id);

CREATE TABLE IF NOT EXISTS genre_batches (
    id INTEGER PRIMARY KEY, created REAL, genre TEXT, count INTEGER, undone INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS genre_edits (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER REFERENCES genre_batches(id),
    track_id INTEGER, path TEXT, old_genre TEXT, new_genre TEXT, status TEXT, error TEXT
);
"""

TRACK_FIELDS = (
    "path", "folder", "filename", "ext", "size", "mtime", "title", "artist", "album",
    "albumartist", "genre", "year", "date_tag", "track_no", "disc_no", "duration",
    "bitrate", "sample_rate", "tag_bpm", "tag_key", "comment", "label", "compilation",
)

ANALYSIS_FIELDS = (
    "bpm", "bpm_confidence", "key", "camelot", "key_confidence", "energy",
    "danceability", "heat_score", "loudness_db", "bass_ratio", "brightness",
    "pulse_clarity", "onset_rate", "size", "mtime", "analysed_at", "version", "error",
)


class Library:
    """Thread-safe wrapper around the SQLite library database."""

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = str(db_path or (app_data_dir() / "library.db"))
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            self._conn.commit()

    # ------------------------------------------------------------------ basics
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def query(self, sql: str, params: Iterable = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def scalar(self, sql: str, params: Iterable = ()):
        rows = self.query(sql, params)
        return rows[0][0] if rows else None

    # ------------------------------------------------------------------ tracks
    def upsert_tracks(self, rows: list[dict]) -> int:
        """Insert or update tracks by path. Returns the number written."""
        now = time.time()
        cols = ", ".join(TRACK_FIELDS)
        marks = ", ".join("?" for _ in TRACK_FIELDS)
        updates = ", ".join(f"{c}=excluded.{c}" for c in TRACK_FIELDS)
        sql = (
            f"INSERT INTO tracks ({cols}, path_key, added_at, last_seen, missing) "
            f"VALUES ({marks}, ?, ?, ?, 0) "
            f"ON CONFLICT(path_key) DO UPDATE SET {updates}, last_seen=excluded.last_seen, missing=0"
        )
        with self.tx() as c:
            c.executemany(
                sql,
                [tuple(r.get(f) for f in TRACK_FIELDS) + (norm_key(r["path"]), now, now) for r in rows],
            )
        return len(rows)

    def touch_seen(self, track_ids: list[int]) -> None:
        now = time.time()
        with self.tx() as c:
            c.executemany("UPDATE tracks SET last_seen=?, missing=0 WHERE id=?", [(now, i) for i in track_ids])

    def mark_missing(self, track_ids: list[int]) -> None:
        with self.tx() as c:
            c.executemany("UPDATE tracks SET missing=1 WHERE id=?", [(i,) for i in track_ids])

    def file_states(self, folder_prefix: str | None = None) -> dict[str, tuple[int, int, float]]:
        """{path_key: (id, size, mtime)} for change detection during a scan."""
        if folder_prefix:
            rows = self.query(
                "SELECT id, path_key, size, mtime FROM tracks WHERE path_key LIKE ? ESCAPE '!'",
                (_like_prefix(norm_key(folder_prefix)),),
            )
        else:
            rows = self.query("SELECT id, path_key, size, mtime FROM tracks")
        return {r["path_key"]: (r["id"], r["size"], r["mtime"]) for r in rows}

    def track(self, track_id: int) -> dict | None:
        rows = self.query(_TRACK_SELECT + " WHERE t.id=?", (track_id,))
        return dict(rows[0]) if rows else None

    def track_by_path(self, path: str) -> dict | None:
        rows = self.query(_TRACK_SELECT + " WHERE t.path_key=?", (norm_key(path),))
        return dict(rows[0]) if rows else None

    def all_tracks(self, include_missing: bool = False) -> list[dict]:
        where = "" if include_missing else " WHERE t.missing=0"
        return [dict(r) for r in self.query(_TRACK_SELECT + where + " ORDER BY t.artist, t.album, t.track_no")]

    def tracks_by_ids(self, ids: list[int]) -> list[dict]:
        out: list[dict] = []
        for chunk in _chunks(ids, 500):
            marks = ",".join("?" for _ in chunk)
            out += [dict(r) for r in self.query(_TRACK_SELECT + f" WHERE t.id IN ({marks})", chunk)]
        return out

    def count_tracks(self) -> int:
        return int(self.scalar("SELECT COUNT(*) FROM tracks WHERE missing=0") or 0)

    def set_track_path(self, conn: sqlite3.Connection, track_id: int, new_path: str) -> None:
        import os

        conn.execute(
            "UPDATE tracks SET path=?, path_key=?, folder=?, filename=? WHERE id=?",
            (new_path, norm_key(new_path), os.path.dirname(new_path), os.path.basename(new_path), track_id),
        )

    def set_genre(self, track_id: int, genre: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE tracks SET genre=? WHERE id=?", (genre, track_id))

    def remove_missing(self) -> int:
        with self.tx() as c:
            cur = c.execute("DELETE FROM tracks WHERE missing=1")
            return cur.rowcount

    # ---------------------------------------------------------------- analysis
    def tracks_needing_analysis(self, version: int, force: bool = False) -> list[tuple[int, str]]:
        if force:
            rows = self.query("SELECT id, path FROM tracks WHERE missing=0")
        else:
            rows = self.query(
                """SELECT t.id, t.path FROM tracks t LEFT JOIN analysis a ON a.track_id=t.id
                   WHERE t.missing=0 AND (a.track_id IS NULL OR a.version IS NOT ?
                         OR a.size IS NOT t.size OR a.mtime IS NOT t.mtime)""",
                (version,),
            )
        return [(r["id"], r["path"]) for r in rows]

    def save_analysis(self, results: list[tuple[int, dict]]) -> None:
        cols = ", ".join(ANALYSIS_FIELDS)
        marks = ", ".join("?" for _ in ANALYSIS_FIELDS)
        updates = ", ".join(f"{c}=excluded.{c}" for c in ANALYSIS_FIELDS)
        sql = (
            f"INSERT INTO analysis (track_id, {cols}) VALUES (?, {marks}) "
            f"ON CONFLICT(track_id) DO UPDATE SET {updates}"
        )
        with self.tx() as c:
            c.executemany(sql, [(tid,) + tuple(r.get(f) for f in ANALYSIS_FIELDS) for tid, r in results])

    def analysis_progress(self) -> tuple[int, int]:
        total = self.count_tracks()
        done = int(
            self.scalar(
                "SELECT COUNT(*) FROM analysis a JOIN tracks t ON t.id=a.track_id "
                "WHERE t.missing=0 AND a.error IS NULL"
            )
            or 0
        )
        return done, total

    # -------------------------------------------------------------------- plays
    def replace_plays(self, source: str, rows: list[tuple[int, int, float | None, float | None]]) -> None:
        """Replace play history from one DJ app: rows of (track_id, count, last, first)."""
        with self.tx() as c:
            c.execute("DELETE FROM plays WHERE source=?", (source,))
            c.executemany(
                "INSERT OR REPLACE INTO plays(track_id, source, play_count, last_played, first_played) "
                "VALUES (?, ?, ?, ?, ?)",
                [(tid, source, cnt, last, first) for tid, cnt, last, first in rows],
            )

    def replace_play_events(self, source: str, rows: list[tuple[int, float]]) -> None:
        """Replace dated play events (from DJ history files) for one DJ app."""
        with self.tx() as c:
            c.execute("DELETE FROM play_events WHERE source=?", (source,))
            c.executemany(
                "INSERT INTO play_events(track_id, source, played_at) VALUES (?, ?, ?)",
                [(tid, source, ts) for tid, ts in rows],
            )

    def play_events(self) -> list[tuple[int, float]]:
        return [(r[0], r[1]) for r in self.query("SELECT track_id, played_at FROM play_events")]

    def path_index(self) -> dict[str, int]:
        return {r["path_key"]: r["id"] for r in self.query("SELECT id, path_key FROM tracks")}

    # ------------------------------------------------------------------- moves
    def create_batch(self, kind: str, description: str, levels: str = "") -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO batches(created, kind, description, levels, status) VALUES (?, ?, ?, ?, 'applying')",
                (time.time(), kind, description, levels),
            )
            return int(cur.lastrowid)

    def batches(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.query("SELECT * FROM batches ORDER BY id DESC LIMIT ?", (limit,))]

    def batch_moves(self, batch_id: int) -> list[dict]:
        return [dict(r) for r in self.query("SELECT * FROM moves WHERE batch_id=? ORDER BY id", (batch_id,))]

    def meta_get(self, key: str, default: str | None = None) -> str | None:
        v = self.scalar("SELECT value FROM meta WHERE key=?", (key,))
        return default if v is None else v

    def meta_set(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))


_TRACK_SELECT = """
SELECT t.*,
       a.bpm AS bpm_detected, a.bpm_confidence, a.key AS key_detected, a.camelot, a.key_confidence,
       a.energy, a.danceability, a.heat_score, a.loudness_db, a.bass_ratio, a.brightness,
       a.pulse_clarity, a.onset_rate, a.analysed_at, a.error AS analysis_error,
       (SELECT SUM(p.play_count) FROM plays p WHERE p.track_id=t.id) AS play_count,
       (SELECT MAX(p.last_played) FROM plays p WHERE p.track_id=t.id) AS last_played,
       (SELECT MIN(p.first_played) FROM plays p WHERE p.track_id=t.id) AS first_played
FROM tracks t LEFT JOIN analysis a ON a.track_id = t.id
"""


def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


def _like_prefix(prefix: str) -> str:
    esc = prefix.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return esc + "%"
