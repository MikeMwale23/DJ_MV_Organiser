"""DJ software integrations: read play history, and keep library paths in step after moves."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..db import Library
from ..paths import norm_key
from ..settings import Settings
from .base import DJApp, UpdateReport
from .rekordbox import Rekordbox
from .serato import Serato
from .sqlite_apps import Djuced, EngineDJ
from .traktor import Traktor
from .virtualdj import VirtualDJ

APPS: dict[str, DJApp] = {a.id: a for a in (VirtualDJ(), Serato(), Rekordbox(), Traktor(), Djuced(), EngineDJ())}


@dataclass
class ImportSummary:
    per_app: dict[str, dict] = field(default_factory=dict)

    def text(self) -> str:
        lines = []
        for app_id, d in self.per_app.items():
            name = APPS[app_id].name
            if d.get("error"):
                lines.append(f"{name}: {d['error']}")
                continue
            lines.append(
                f"{name}: {d['matched']:,} of your songs have play history"
                + (f" ({d['unmatched']:,} entries are for songs not in this library)" if d.get("unmatched") else "")
                + (f", {d['events']:,} dated plays" if d.get("events") else "")
                + "."
            )
            lines += [f"  {m}" for m in d.get("messages", [])]
        return "\n".join(lines) or "No DJ apps are selected."


def enabled_apps(settings: Settings) -> list[DJApp]:
    return [APPS[i] for i in settings.dj_apps_enabled if i in APPS]


def app_files(app: DJApp, settings: Settings) -> list[str]:
    return app.find(settings.dj_app_paths.get(app.id) or None)


def import_history(lib: Library, settings: Settings) -> ImportSummary:
    """Read play history from every selected DJ app into the library."""
    summary = ImportSummary()
    index = lib.path_index()
    for app in enabled_apps(settings):
        files = app_files(app, settings)
        if not files:
            summary.per_app[app.id] = {"error": "library file not found. Set its location on the DJ Apps page."}
            continue
        hist = app.read_history(files)
        merged: dict[int, list] = {}
        unmatched = 0
        for r in hist.records:
            tid = index.get(norm_key(r.path))
            if tid is None:
                unmatched += 1
                continue
            m = merged.setdefault(tid, [0, None, None])
            m[0] += r.play_count
            if r.last_played and (m[1] is None or r.last_played > m[1]):
                m[1] = r.last_played
            if r.first_played and (m[2] is None or r.first_played < m[2]):
                m[2] = r.first_played
        events = []
        for path, ts in hist.events:
            tid = index.get(norm_key(path))
            if tid is not None:
                events.append((tid, ts))
        # History files can know about plays the database count missed; use the larger.
        ev_count: dict[int, int] = {}
        ev_last: dict[int, float] = {}
        for tid, ts in events:
            ev_count[tid] = ev_count.get(tid, 0) + 1
            ev_last[tid] = max(ev_last.get(tid, 0), ts)
        for tid, n in ev_count.items():
            m = merged.setdefault(tid, [0, None, None])
            m[0] = max(m[0], n)
            if m[1] is None or ev_last[tid] > m[1]:
                m[1] = ev_last[tid]
        lib.replace_plays(app.id, [(tid, v[0], v[1], v[2]) for tid, v in merged.items()])
        lib.replace_play_events(app.id, events)
        summary.per_app[app.id] = {
            "matched": len(merged), "unmatched": unmatched, "events": len(events), "messages": hist.messages,
        }
    return summary


def update_dj_paths(mapping: dict[str, str], settings: Settings) -> list[UpdateReport]:
    reports = []
    for app in enabled_apps(settings):
        files = app_files(app, settings)
        if not files:
            r = UpdateReport(app.name, error="library file not found, so nothing was changed.")
        else:
            try:
                r = app.update_paths(files, mapping, include_playlists=settings.update_dj_playlists)
            except Exception as e:
                r = UpdateReport(app.name, error=str(e))
        reports.append(r)
    return reports


def make_dj_sync(settings: Settings):
    """Callable used by the organiser after a batch: mapping -> report text."""
    if not settings.update_dj_libraries_after_moves:
        return None

    def sync(mapping: dict[str, str]) -> str:
        return "\n".join(r.text() for r in update_dj_paths(mapping, settings))

    return sync


def running_apps(settings: Settings) -> list[str]:
    return [a.name for a in enabled_apps(settings) if a.is_running()]
