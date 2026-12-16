"""Library: choose music folders, scan them, browse and filter every song."""
from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLineEdit, QMenu, QMessageBox,
    QProgressBar, QTableView,
)

from ...scanner import scan_folders
from ..track_model import COLUMNS, TrackFilter, TrackModel
from ..widgets import FolderList, HeatDelegate, Page, StatCard, button, card_row, label
from ..workers import JobRunner


def reveal_in_explorer(path: str) -> None:
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


class LibraryPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Library", "Add the folders that hold your music, then scan them. "
                         "Scanning reads tags only and never changes or moves a file.")
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)

        self.c_songs, self.c_genres = StatCard("Songs"), StatCard("Genres")
        self.c_scanned, self.c_played = StatCard("Heat scanned"), StatCard("Played in your DJ app")
        self.body.addLayout(card_row([self.c_songs, self.c_genres, self.c_scanned, self.c_played]))

        top = QHBoxLayout()
        self.folders = FolderList(ctx.settings.library_folders, self._folders_changed, "Add music folder...")
        self.folders.list.setMaximumHeight(84)
        top.addWidget(self.folders, 3)
        col = QHBoxLayout()
        self.scan_btn = button("Scan folders", "Primary", self.scan, "Find new, changed and removed songs")
        self.stop_btn = button("Stop", slot=self.runner.stop)
        self.stop_btn.setEnabled(False)
        col.addWidget(self.scan_btn)
        col.addWidget(self.stop_btn)
        top.addLayout(col, 1)
        self.body.addLayout(top)
        self.progress = QProgressBar()
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.scan_note = label("", "Muted")
        self.body.addWidget(self.scan_note)

        filt = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search artist, title, album, genre or file...")
        self.search.setClearButtonEnabled(True)
        self._search_timer = QTimer(self, singleShot=True, interval=200, timeout=self._apply_filter)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        filt.addWidget(self.search, 3)
        self.f_genre = QComboBox()
        self.f_decade = QComboBox()
        self.f_heat = QComboBox()
        for text, val in (("All heat", ""), ("Red", "red"), ("Amber", "amber"), ("Green", "green"), ("Not scanned", "none")):
            self.f_heat.addItem(text, val)
        self.f_played = QComboBox()
        for text, val in (("Played or not", ""), ("Never played", "never"), ("Played", "played")):
            self.f_played.addItem(text, val)
        self.bpm_lo, self.bpm_hi = QDoubleSpinBox(), QDoubleSpinBox()
        for sb, tip in ((self.bpm_lo, "Lowest BPM (0 = any)"), (self.bpm_hi, "Highest BPM (0 = any)")):
            sb.setRange(0, 250)
            sb.setDecimals(0)
            sb.setPrefix("BPM ")
            sb.setSpecialValueText("from: any" if sb is self.bpm_lo else "to: any")
            sb.setToolTip(tip)
            sb.valueChanged.connect(self._apply_filter)
        for cb in (self.f_genre, self.f_decade, self.f_heat, self.f_played):
            cb.currentIndexChanged.connect(self._apply_filter)
            filt.addWidget(cb, 1)
        filt.addWidget(self.bpm_lo)
        filt.addWidget(self.bpm_hi)
        self.body.addLayout(filt)

        self.model = TrackModel()
        self.proxy = TrackFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setItemDelegateForColumn(0, HeatDelegate(self.table))
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        widths = {"heat": 100, "artist": 180, "title": 240, "genre": 120, "bpm": 60, "key_camelot": 50,
                  "year": 55, "album": 180, "play_count": 55, "last_played": 100, "duration": 60, "ext": 60}
        for i, (k, _) in enumerate(COLUMNS):
            self.table.setColumnWidth(i, widths.get(k, 300))
        hh.setStretchLastSection(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.doubleClicked.connect(lambda idx: self.nav.open_track_info(
            self.model.tracks[self.proxy.mapToSource(idx).row()]["id"]))
        self.body.addWidget(self.table, 1)
        self.count_label = label("", "Muted")
        self.body.addWidget(self.count_label)

        ctx.library_changed.connect(self.refresh)
        self.refresh()

    # ---------------------------------------------------------------- data
    def refresh(self) -> None:
        tracks = self.ctx.tracks()
        self.model.set_tracks(tracks)
        n = len(tracks)
        self.c_songs.set(f"{n:,}")
        self.c_genres.set(f"{len({(t.get('genre') or '').split(';')[0].strip().lower() for t in tracks if t.get('genre')}):,}")
        scanned = sum(1 for t in tracks if t.get("heat_score") is not None)
        self.c_scanned.set(f"{scanned:,}" + (f" ({100 * scanned / n:.0f}%)" if n else ""))
        self.c_played.set(f"{sum(1 for t in tracks if t.get('play_count')):,}")
        self._fill_combo(self.f_genre, "All genres", sorted({(t.get("genre") or "").strip() for t in tracks if t.get("genre")}, key=str.lower))
        self._fill_combo(self.f_decade, "All decades", sorted({t["decade"] for t in tracks if t.get("decade")}))
        self._apply_filter()

    @staticmethod
    def _fill_combo(cb: QComboBox, all_text: str, values: list[str]) -> None:
        cur = cb.currentData()
        cb.blockSignals(True)
        cb.clear()
        cb.addItem(all_text, "")
        for v in values[:500]:
            cb.addItem(v, v)
        i = cb.findData(cur)
        cb.setCurrentIndex(max(0, i))
        cb.blockSignals(False)

    def _apply_filter(self) -> None:
        self.proxy.set(
            text=self.search.text().strip(), genre=self.f_genre.currentData() or "",
            decade=self.f_decade.currentData() or "", heat=self.f_heat.currentData() or "",
            played=self.f_played.currentData() or "", bpm_lo=self.bpm_lo.value(), bpm_hi=self.bpm_hi.value(),
        )
        self.count_label.setText(f"Showing {self.proxy.rowCount():,} of {self.model.rowCount():,} songs")

    def selected_tracks(self) -> list[dict]:
        rows = {self.proxy.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()}
        return [self.model.tracks[r] for r in sorted(rows)]

    def _menu(self, pos) -> None:
        sel = self.selected_tracks()
        if not sel:
            return
        m = QMenu(self)
        ids = [t["id"] for t in sel]
        if len(sel) == 1:
            m.addAction("Track info", lambda: self.nav.open_track_info(sel[0]["id"]))
            m.addAction("Find songs that mix with this", lambda: self.nav.open_harmonic(sel[0]["id"]))
            m.addAction("Album art...", lambda: self.nav.open_album_art(sel[0]["id"]))
        m.addAction(f"Edit tags on {len(sel)} song{'s' if len(sel) != 1 else ''}...", lambda: self.nav.open_tag_editor(ids))
        m.addAction("Check these songs' tags in Tag Doctor", lambda: self._doctor(ids))
        m.addSeparator()
        m.addAction(f"Set genre for {len(sel)} song{'s' if len(sel) != 1 else ''}...",
                    lambda: self.nav.open_genre_tagger([t["id"] for t in sel]))
        m.addAction("Heat scan these songs", lambda: self.nav.open_heat_scan([t["id"] for t in sel]))
        if len(sel) == 1:
            m.addAction("Build a set from this song", lambda: self.nav.open_set_builder(sel[0]["id"]))
            m.addAction("Show in File Explorer", lambda: reveal_in_explorer(sel[0]["path"]))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _doctor(self, ids: list[int]) -> None:
        self.nav.open_tag_editor(ids)
        doc = self.nav.pages["tagdoctor"]
        doc.tabs.setCurrentIndex(0)
        doc.run_checks()

    # ---------------------------------------------------------------- scan
    def _folders_changed(self, folders: list[str]) -> None:
        self.ctx.settings.library_folders = folders
        self.ctx.settings.save()

    def scan(self) -> None:
        folders = self.folders.folders()
        if not folders:
            QMessageBox.information(self, "Add a folder first", "Click 'Add music folder...' and choose where your music is.")
            return
        if not self.ctx.begin("Scanning the library"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        lib = self.ctx.lib
        self.scan_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress.show()
        self.progress.setRange(0, 0)
        self.runner.start(lambda progress, stop: scan_folders(lib, folders, progress, stop),
                          self._scan_progress, self._scan_done, self._scan_failed)

    def _scan_progress(self, args) -> None:
        done, total, msg = args
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        self.scan_note.setText(msg)

    def _scan_finish(self) -> None:
        self.ctx.end("Scanning the library")
        self.scan_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress.hide()

    def _scan_done(self, res) -> None:
        self._scan_finish()
        msg = (f"Scan finished: {res.found:,} songs found, {res.added:,} new, {res.updated:,} changed, "
               f"{res.missing:,} no longer on disk.")
        if res.errors:
            msg += f" {len(res.errors)} couldn't be read (see the log)."
        self.scan_note.setText(msg)
        self.ctx.status.emit(msg)
        self.ctx.invalidate()

    def _scan_failed(self, err: str) -> None:
        self._scan_finish()
        QMessageBox.warning(self, "Scan stopped", f"The scan hit a problem:\n\n{err}")
