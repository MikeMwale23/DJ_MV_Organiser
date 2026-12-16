"""Album art: find albums without art, gather candidate images, look covers up online, prepare images.

Online lookup uses MusicBrainz (to find the release) and the Cover Art Archive (for the image). Both
are free, need no account, and ask apps to identify themselves and stay at about one request a
second, which this module does. Nothing is fetched unless the user asks for a lookup, and nothing is
written into files here: writing goes through tagedit, after the user confirms, so it can be undone.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from . import __version__
from .paths import fs
from .tagdoctor import norm_name
from .tags import folder_art, read_art

USER_AGENT = f"DJMVOrganiser/{__version__} (Windows desktop app)"
MB_SEARCH = "https://musicbrainz.org/ws/2/release-group/"
CAA = "https://coverartarchive.org/release-group/{mbid}/front-{size}"


@dataclass
class Album:
    key: str
    artist: str
    album: str
    track_ids: list[int] = field(default_factory=list)
    with_art: int = 0
    folders: set[str] = field(default_factory=set)
    year: int | None = None

    @property
    def status(self) -> str:
        if self.with_art == 0:
            return "missing"
        if self.with_art < len(self.track_ids):
            return "partial"
        return "complete"


def album_key(t: dict) -> str | None:
    album = (t.get("album") or "").strip()
    if not album:
        return None
    artist = (t.get("albumartist") or t.get("artist") or "").strip()
    return f"{norm_name(artist)}|{album.casefold()}"


def albums(tracks: list[dict]) -> list[Album]:
    groups: dict[str, Album] = {}
    for t in tracks:
        k = album_key(t)
        if not k:
            continue
        a = groups.get(k)
        if a is None:
            a = groups[k] = Album(k, (t.get("albumartist") or t.get("artist") or "Unknown Artist").strip(),
                                  t["album"].strip())
        a.track_ids.append(t["id"])
        a.with_art += 1 if t.get("has_art") else 0
        if t.get("folder"):
            a.folders.add(t["folder"])
        if t.get("year") and not a.year:
            a.year = t["year"]
    return sorted(groups.values(), key=lambda a: (a.artist.casefold(), a.album.casefold()))


@dataclass
class Candidate:
    source: str            # "embedded", "folder", "online", "file"
    label: str
    data: bytes | None = None
    thumb_url: str | None = None
    full_url: str | None = None
    score: int = 0
    count: int = 0         # how many songs already carry this image (embedded)

    @property
    def digest(self) -> str:
        return hashlib.sha1(self.data).hexdigest() if self.data else (self.full_url or self.label)


def local_candidates(album_tracks: list[dict]) -> list[Candidate]:
    """Images already on disk: art embedded in some of the album's songs, and cover files in its folders."""
    seen: dict[str, Candidate] = {}
    for t in album_tracks:
        if not t.get("has_art"):
            continue
        data = read_art(fs(t["path"]))
        if not data:
            continue
        h = hashlib.sha1(data).hexdigest()
        if h in seen:
            seen[h].count += 1
        else:
            seen[h] = Candidate("embedded", "Already in this album's songs", data=data, count=1)
    folders = sorted({t.get("folder") for t in album_tracks if t.get("folder")})
    for d in folders:
        p = folder_art(fs(d))
        if not p:
            continue
        try:
            with open(p, "rb") as fh:
                data = fh.read()
        except OSError:
            continue
        h = hashlib.sha1(data).hexdigest()
        if h not in seen:
            import os

            seen[h] = Candidate("folder", f"{os.path.basename(p)} in the album folder", data=data)
    return sorted(seen.values(), key=lambda c: -c.count)


# ------------------------------------------------------------------------------------- online
class RateLimiter:
    def __init__(self, interval: float = 1.1):
        self.interval = interval
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            delay = self._last + self.interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


def _default_get(url: str, timeout: float = 15.0) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, image/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https hosts)
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


class OnlineArt:
    """MusicBrainz + Cover Art Archive client. `get` can be swapped out in tests."""

    def __init__(self, get: Callable[[str], tuple[int, bytes]] | None = None):
        self.get = get or _default_get
        self.mb_limit = RateLimiter(1.1)
        self.caa_limit = RateLimiter(0.25)

    @staticmethod
    def _q(text: str) -> str:
        return '"' + text.replace("\\", " ").replace('"', " ").strip() + '"'

    def search(self, artist: str, album: str, limit: int = 6) -> list[Candidate]:
        """Release groups matching artist and album, best first, with Cover Art Archive image links."""
        query = f"releasegroup:{self._q(album)}"
        if artist and norm_name(artist) not in ("variousartists", "unknownartist", ""):
            query += f" AND artist:{self._q(artist)}"
        url = MB_SEARCH + "?" + urllib.parse.urlencode({"query": query, "fmt": "json", "limit": str(limit)})
        status, body = self._get_mb(url)
        if status != 200 or not body:
            raise ConnectionError(f"MusicBrainz didn't answer (status {status})")
        data = json.loads(body.decode("utf-8"))
        out = []
        for rg in data.get("release-groups", []):
            mbid = rg.get("id")
            if not mbid:
                continue
            credit = "".join((c.get("name") or "") + (c.get("joinphrase") or "") for c in rg.get("artist-credit", []))
            date = (rg.get("first-release-date") or "")[:4]
            kind = rg.get("primary-type") or "Release"
            label = f"{credit} – {rg.get('title', '')}" + (f" ({date}, {kind})" if date else f" ({kind})")
            score = int(rg.get("score") or 0)
            if artist and norm_name(credit) != norm_name(artist) and norm_name(artist) not in norm_name(credit):
                score -= 30
            if norm_name(rg.get("title", "")) != norm_name(album):
                score -= 15
            out.append(Candidate("online", label, thumb_url=CAA.format(mbid=mbid, size=250),
                                 full_url=CAA.format(mbid=mbid, size=1200), score=score))
        out.sort(key=lambda c: -c.score)
        return out

    def _get_mb(self, url: str) -> tuple[int, bytes]:
        for attempt in range(3):
            self.mb_limit.wait()
            status, body = self.get(url)
            if status != 503:
                return status, body
            time.sleep(2.0 * (attempt + 1))      # MusicBrainz asks clients to slow down with 503
        return status, body

    def fetch_image(self, url: str) -> bytes | None:
        """Image bytes, or None when the Cover Art Archive has no front cover for that release."""
        self.caa_limit.wait()
        status, body = self.get(url)
        if status == 200 and body and _looks_like_image(body):
            return body
        return None

    def best_cover(self, artist: str, album: str, min_score: int = 85) -> tuple[Candidate, bytes] | None:
        """The first confident match that actually has a cover, as (candidate, full-size image)."""
        for c in self.search(artist, album):
            if c.score < min_score:
                break
            data = self.fetch_image(c.full_url) or self.fetch_image(c.thumb_url)
            if data:
                c.data = data
                return c, data
        return None


def _looks_like_image(b: bytes) -> bool:
    return b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n" or b[:4] == b"GIF8" or b[8:12] == b"WEBP"


# ------------------------------------------------------------------------------------- images
def prepare_image(data: bytes, max_size: int = 1000, quality: int = 90) -> bytes:
    """Make an image ready to embed: JPEG, no bigger than max_size pixels on its long side.
    Small JPEGs are kept as they are. Uses Qt's image support (no extra libraries)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage

    img = QImage()
    if not img.loadFromData(QByteArray(data)):
        raise ValueError("That file isn't an image this app can read (use JPEG or PNG)")
    if data[:3] == b"\xff\xd8\xff" and max(img.width(), img.height()) <= max_size:
        return data
    if max(img.width(), img.height()) > max_size:
        img = img.scaled(max_size, max_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if img.hasAlphaChannel():
        img = img.convertToFormat(QImage.Format_RGB32)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPEG", quality)
    buf.close()
    return bytes(ba)


def image_size(data: bytes) -> tuple[int, int] | None:
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QImage

    img = QImage()
    if not img.loadFromData(QByteArray(data)):
        return None
    return img.width(), img.height()
