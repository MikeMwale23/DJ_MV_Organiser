"""Table model for songs, with fast text and field filters."""
from __future__ import annotations

import os

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor

from ..model import HEAT_LABELS
from . import theme
from .widgets import fmt_date, fmt_duration

COLUMNS = [
    ("heat", "Heat"),
    ("artist", "Artist"),
    ("title", "Title"),
    ("genre", "Genre"),
    ("bpm", "BPM"),
    ("key_camelot", "Key"),
    ("year", "Year"),
    ("album", "Album"),
    ("play_count", "Plays"),
    ("last_played", "Last played"),
    ("duration", "Length"),
    ("ext", "Format"),
    ("path", "File"),
]
HEAT_RANK = {"red": 3, "amber": 2, "green": 1, None: 0}


class TrackModel(QAbstractTableModel):
    def __init__(self, tracks: list[dict] | None = None, columns=COLUMNS):
        super().__init__()
        self.columns = columns
        self.tracks: list[dict] = tracks or []

    def set_tracks(self, tracks: list[dict]) -> None:
        self.beginResetModel()
        self.tracks = tracks
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.tracks)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(self.columns)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.columns[section][1]
        return None

    def track_at(self, row: int) -> dict:
        return self.tracks[row]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        t = self.tracks[index.row()]
        key = self.columns[index.column()][0]
        v = t.get(key)
        if role == Qt.DisplayRole:
            if key == "heat":
                return HEAT_LABELS.get(v, "")
            if key == "bpm":
                return f"{v:.1f}" if v else ""
            if key == "last_played":
                return fmt_date(v)
            if key == "duration":
                return fmt_duration(v)
            if key == "play_count":
                return str(v) if v else ""
            if key == "ext":
                return (v or "").lstrip(".").upper()
            if key == "title":
                return v or os.path.basename(t.get("path", ""))
            return "" if v is None else str(v)
        if role == Qt.UserRole:
            return v
        if role == Qt.UserRole + 1:  # sort key
            if key == "heat":
                return (HEAT_RANK.get(v, 0), t.get("heat_score") or 0)
            if key in ("bpm", "year", "play_count", "last_played", "duration"):
                return v or 0
            return (str(v or "")).lower()
        if role == Qt.ToolTipRole:
            if key == "heat" and t.get("heat_score") is not None:
                return (f"Heat {t['heat_score']:.0f} of 100\nEnergy {100 * (t.get('energy') or 0):.0f}  "
                        f"Danceability {100 * (t.get('danceability') or 0):.0f}")
            if key == "bpm" and v:
                src = "from the file's tag" if t.get("tag_bpm") and abs((t.get("tag_bpm") or 0) - v) < 0.6 else "detected"
                return f"{v:.2f} BPM ({src})"
            if key == "path":
                return v
        if role == Qt.ForegroundRole and t.get("missing"):
            return QColor(theme.MUTED)
        if role == Qt.TextAlignmentRole and key in ("bpm", "year", "play_count", "duration"):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


class TrackFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.genre = ""
        self.decade = ""
        self.heat = ""
        self.bpm_lo = 0.0
        self.bpm_hi = 0.0
        self.played = ""   # "", "never", "played"
        self.folder = ""
        self.setSortRole(Qt.UserRole + 1)

    def set(self, **kw) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt 6.9 and later
            self.beginFilterChange()
            for k, v in kw.items():
                setattr(self, k, v)
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:
            for k, v in kw.items():
                setattr(self, k, v)
            self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent) -> bool:
        t = self.sourceModel().tracks[row]
        if self.text:
            hay = " ".join(str(t.get(k) or "") for k in ("artist", "title", "album", "genre", "path", "label")).lower()
            if not all(w in hay for w in self.text.lower().split()):
                return False
        if self.genre and self.genre.lower() not in (t.get("genre") or "").lower():
            return False
        if self.decade and t.get("decade") != self.decade:
            return False
        if self.heat:
            if self.heat == "none":
                if t.get("heat"):
                    return False
            elif t.get("heat") != self.heat:
                return False
        b = t.get("bpm")
        if self.bpm_lo and (not b or b < self.bpm_lo):
            return False
        if self.bpm_hi and (not b or b > self.bpm_hi):
            return False
        if self.played == "never" and t.get("play_count"):
            return False
        if self.played == "played" and not t.get("play_count"):
            return False
        if self.folder:
            if not (t.get("folder") or "").lower().startswith(self.folder.lower()):
                return False
        return True

    def lessThan(self, a, b) -> bool:
        va, vb = a.data(Qt.UserRole + 1), b.data(Qt.UserRole + 1)
        try:
            return va < vb
        except TypeError:
            return str(va) < str(vb)

    def tracks(self) -> list[dict]:
        m = self.sourceModel()
        return [m.tracks[self.mapToSource(self.index(r, 0)).row()] for r in range(self.rowCount())]
