"""Analytics: charts and plain-English insights about the whole collection."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QScrollArea, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QFrame,
)

from ... import analytics as A
from ...setbuilder import write_csv
from ..widgets import Chart, Page, StatCard, button, card_row, fmt_date, label
from .. import theme


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setSortingEnabled(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    t.horizontalHeader().setStretchLastSection(True)
    t.setMinimumHeight(320)
    return t


def _fill(t: QTableWidget, rows: list[list]) -> None:
    t.setSortingEnabled(False)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            it = QTableWidgetItem()
            if isinstance(v, (int, float)):
                it.setData(Qt.DisplayRole, v)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            else:
                it.setText("" if v is None else str(v))
                it.setToolTip("" if v is None else str(v))
            t.setItem(r, c, it)
    t.setSortingEnabled(True)
    t.resizeColumnsToContents()
    for c in range(t.columnCount()):
        t.setColumnWidth(c, min(t.columnWidth(c), 320))


def _tab(*rows) -> QWidget:
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 8, 0, 0)
    lay.setSpacing(12)
    for r in rows:
        if isinstance(r, (list, tuple)):
            h = QHBoxLayout()
            h.setSpacing(12)
            for w in r:
                h.addWidget(w, 1)
            lay.addLayout(h)
        else:
            lay.addWidget(r)
    lay.addStretch(1)
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(host)
    return sa


class AnalyticsPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Analytics", "Charts and findings across the whole collection: genres, tempo, decades, heat, "
                         "and how your DJ software says you actually play.")
        self.ctx, self.nav = ctx, nav
        self._dirty = True
        self.c_songs, self.c_hours = StatCard("Songs"), StatCard("Hours of music")
        self.c_bpm, self.c_plays = StatCard("Median BPM"), StatCard("Total plays")
        self.c_never = StatCard("Never played")
        self.body.addLayout(card_row([self.c_songs, self.c_hours, self.c_bpm, self.c_plays, self.c_never]))

        self.tabs = QTabWidget()
        self.insights = label("", "Hint", wrap=True)
        self.ch_genre, self.ch_decade, self.ch_bpm = Chart(320), Chart(300), Chart(300)
        self.ch_format, self.ch_heatpie = Chart(280), Chart(280)
        self.tabs.addTab(_tab(self.insights, [self.ch_genre], [self.ch_decade, self.ch_bpm],
                              [self.ch_heatpie, self.ch_format]), "Overview")

        self.ch_heat_genre, self.ch_heat_decade, self.ch_scatter = Chart(340), Chart(300), Chart(380)
        self.tabs.addTab(_tab([self.ch_heat_genre], [self.ch_heat_decade], [self.ch_scatter]), "Heat")

        self.ch_recency, self.ch_freq = Chart(300), Chart(300)
        self.ch_month, self.ch_weekday = Chart(300), Chart(300)
        self.top_table = _table(["Plays", "Artist", "Title", "Genre", "BPM", "Last played"])
        self.tabs.addTab(_tab([self.ch_recency, self.ch_freq], [self.ch_month, self.ch_weekday],
                              label("Most played", "Section"), self.top_table), "Plays")

        self.ch_keys = Chart(320)
        self.profile_table = _table(["Genre", "Songs", "Average heat", "Median BPM", "Plays", "Plays per song", "Never played %"])
        self.tabs.addTab(_tab([self.ch_keys], label("Genre profiles", "Section"), self.profile_table), "Keys and genres")

        self.gems_table = _table(["Heat", "Artist", "Title", "Genre", "BPM", "Last played", "File"])
        self.gaps_label = label("", "Hint", wrap=True)
        self.dupe_table = _table(["Group", "Artist", "Title", "Format", "Bitrate", "File"])
        self.tabs.addTab(_tab(
            label("Forgotten gems: red-hot songs not played for a year or more", "Section"), self.gems_table,
            button("Export forgotten gems as a spreadsheet (CSV)...", slot=self._export_gems),
            label("Tempo gaps", "Section"), self.gaps_label,
            label("Possible duplicates (same artist and title)", "Section"), self.dupe_table,
        ), "Discover")
        self.body.addWidget(self.tabs, 1)
        ctx.library_changed.connect(self._mark)

    def _mark(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def on_show(self) -> None:
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        self._dirty = False
        tr = self.ctx.tracks()
        ev = self.ctx.events()
        now = time.time()
        ov = A.overview(tr)
        self.c_songs.set(f"{ov['tracks']:,}")
        self.c_hours.set(f"{ov['hours']:,.0f}")
        self.c_bpm.set(f"{ov['median_bpm']:.0f}" if ov["median_bpm"] else "-")
        self.c_plays.set(f"{ov['total_plays']:,}")
        self.c_never.set(f"{ov['never_played']:,}")
        self.insights.setText("\n".join(f"•  {s}" for s in A.insights(tr, ev, now)))

        self.ch_genre.bars("Songs by genre", A.counts_by(tr, "genre", top=20), theme.ACCENT, horizontal=True)
        self.ch_genre.setMinimumHeight(max(320, 22 * len(A.counts_by(tr, "genre", top=20)) + 80))
        self.ch_decade.bars("Songs by decade", A.decade_counts(tr), theme.ACCENT_2)
        self.ch_bpm.bars("Tempo spread (BPM)", A.bpm_histogram(tr), "#ff6fb5")
        self.ch_heatpie.pie("Heat levels", [("Red", ov["red"]), ("Amber", ov["amber"]), ("Green", ov["green"]),
                                            ("Not scanned", ov["unscanned"])],
                            [theme.RED, theme.AMBER, theme.GREEN, theme.MUTED])
        self.ch_format.pie("File formats", [(k.lstrip(".").upper(), v) for k, v in A.counts_by(tr, "ext", top=6)])

        self.ch_heat_genre.stacked_heat("Heat by genre", A.heat_by(tr, "genre", 14))
        self.ch_heat_decade.stacked_heat("Heat by decade", A.heat_by(tr, "decade", 12))
        self.ch_scatter.scatter("Tempo against energy (each dot is a song)", A.scatter_bpm_energy(tr, 3000))

        self.ch_recency.bars("When songs were last played", A.recency(tr, now), theme.ACCENT_2)
        self.ch_freq.bars("How often songs get played", A.play_frequency(tr), theme.ACCENT)
        self.ch_month.bars("Plays per month", A.plays_by_month(ev), "#4aa3ff")
        self.ch_weekday.bars("Plays by day of the week", A.plays_by_weekday(ev) if ev else [], theme.AMBER)
        _fill(self.top_table, [[t["play_count"], t.get("artist"), t.get("title"), t.get("genre"),
                                round(t["bpm"], 1) if t.get("bpm") else None, fmt_date(t.get("last_played"))]
                               for t in A.top_played(tr, 50)])

        self.ch_keys.bars("Songs by key (Camelot wheel)", A.camelot_counts(tr), "#a78bfa")
        _fill(self.profile_table, [[p["genre"], p["songs"], p["avg_heat"], p["median_bpm"], p["plays"],
                                    p["plays_per_song"], p["never_played_pct"]] for p in A.genre_profiles(tr, 60)])

        self._gems = A.forgotten_gems(tr, now, n=200)
        _fill(self.gems_table, [[round(t.get("heat_score") or 0), t.get("artist"), t.get("title"), t.get("genre"),
                                 round(t["bpm"], 1) if t.get("bpm") else None,
                                 fmt_date(t.get("last_played")) or "Never", t["path"]] for t in self._gems])
        gaps = A.bpm_gaps(tr)
        self.gaps_label.setText(
            "Tempo ranges where you have very few songs, which can make long BPM journeys hard:\n"
            + "\n".join(f"•  {lo} to {hi} BPM: {n} song{'s' if n != 1 else ''}" for lo, hi, n in gaps)
            if gaps else "No big tempo gaps between 80 and 180 BPM (needs at least 50 songs with a BPM).")
        rows = []
        for gi, group in enumerate(A.duplicates(tr)[:300], 1):
            for t in group:
                rows.append([gi, t.get("artist"), t.get("title"), (t.get("ext") or "").lstrip(".").upper(),
                             t.get("bitrate") // 1000 if t.get("bitrate") else None, t["path"]])
        _fill(self.dupe_table, rows)

    def _export_gems(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save forgotten gems", "Forgotten gems.csv", "CSV (*.csv)")
        if path:
            write_csv(path, getattr(self, "_gems", []), [("artist", "Artist"), ("title", "Title"), ("genre", "Genre"),
                                                        ("bpm", "BPM"), ("heat_score", "Heat"), ("path", "File")])
            self.ctx.status.emit(f"Saved {path}")
