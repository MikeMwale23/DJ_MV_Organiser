"""Shared state for every page: the library database, settings and a cached, enriched track list."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..db import Library
from ..model import enrich
from ..settings import Settings


class AppContext(QObject):
    library_changed = Signal()     # tracks added, moved, retagged, analysed or history imported
    settings_changed = Signal()
    status = Signal(str)           # one-line message for the status bar

    def __init__(self, lib: Library, settings: Settings):
        super().__init__()
        self.lib = lib
        self.settings = settings
        self._tracks: list[dict] | None = None
        self._events: list[tuple[int, float]] | None = None
        self.thresholds = None
        self.busy_reasons: set[str] = set()

    # Tracks are read once and shared; pages call tracks() and refresh on library_changed.
    def tracks(self) -> list[dict]:
        if self._tracks is None:
            self._tracks = self.lib.all_tracks()
            self.thresholds = enrich(self._tracks, self.settings)
        return self._tracks

    def events(self) -> list[tuple[int, float]]:
        if self._events is None:
            self._events = self.lib.play_events()
        return self._events

    def invalidate(self) -> None:
        self._tracks = None
        self._events = None
        self.library_changed.emit()

    def save_settings(self) -> None:
        self.settings.save()
        self._tracks = None
        self.settings_changed.emit()
        self.library_changed.emit()

    # A simple lock so two pages don't move or retag files at the same time.
    def begin(self, reason: str) -> bool:
        if self.busy_reasons:
            return False
        self.busy_reasons.add(reason)
        return True

    def end(self, reason: str) -> None:
        self.busy_reasons.discard(reason)

    def busy_text(self) -> str:
        return ", ".join(sorted(self.busy_reasons))
