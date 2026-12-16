"""Tag Doctor: find missing or messy tags and fix them in bulk, with review first and undo afterwards."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox,
    QProgressBar, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from ...tagdoctor import CHECKS, edits_for, examine, summarise, write_analysis_edits
from ..tagdialog import TagDialog, run_tag_edits
from ..track_model import TrackFilter, TrackModel
from ..widgets import Page, button, label
from ..workers import JobRunner

DEFAULT_OFF = {"missing_art", "missing_year", "missing_album", "bpm_tag_missing", "key_tag_missing"}
FIELD_TEXT = {"artist": "Artist", "title": "Title", "album": "Album", "genre": "Genre", "year": "Year",
              "bpm": "BPM", "key": "Key", "artist+title": "Artist and title", None: ""}


class TagDoctorPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Tag Doctor", "Finds songs with missing or messy tags (website names in titles, ALL CAPS, the "
                         "same artist spelled three ways...) and fixes them in one go. You see every change first, "
                         "and every fix can be undone from History.")
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.issues = []
        self.tabs = QTabWidget()
        self.tabs.addTab(self._problems_tab(), "Find and fix problems")
        self.tabs.addTab(self._bulk_tab(), "Edit tags on many songs")
        self.body.addWidget(self.tabs, 1)
        self.progress = QProgressBar()
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.bulk_ids: list[int] = []

    # ---------------------------------------------------------------- problems
    def _problems_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(label("Look for", "Section"))
        self.check_list = QListWidget()
        for k, text in CHECKS.items():
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, k)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if k in DEFAULT_OFF else Qt.Checked)
            self.check_list.addItem(it)
        ll.addWidget(self.check_list, 1)
        self.scope = QComboBox()
        self.scope.addItem("Whole library", "all")
        self.scope.addItem("Songs sent from the Library page", "chosen")
        ll.addWidget(self.scope)
        ll.addWidget(button("Check tags", "Primary", self.run_checks))
        g = QGroupBox("Write tempo and key into the files")
        gl = QVBoxLayout(g)
        gl.addWidget(label("Puts the BPM and key this app uses into each song's tags, so every DJ app and player "
                           "sees them without analysing again.", "Muted", wrap=True))
        self.wa_over = QCheckBox("Replace BPM and key tags that are already there")
        gl.addWidget(self.wa_over)
        gl.addWidget(button("Write BPM and key...", slot=self.write_analysis))
        ll.addWidget(g)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.found = label("Choose what to look for and click 'Check tags'.", "Section", wrap=True)
        rl.addWidget(self.found)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Fix", "Problem", "Song", "Field", "Now", "Will become"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        for i, wd in enumerate((40, 190, 240, 90, 200)):
            self.table.setColumnWidth(i, wd)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(self._open_row)
        rl.addWidget(self.table, 1)
        br = QHBoxLayout()
        br.addWidget(button("Tick all", slot=lambda: self._tick_all(True)))
        br.addWidget(button("Untick all", slot=lambda: self._tick_all(False)))
        br.addWidget(button("Track info", slot=lambda: self._open_row(self.table.currentIndex())))
        br.addStretch(1)
        self.fix_btn = button("Fix the ticked problems...", "Primary", self.fix)
        self.fix_btn.setEnabled(False)
        br.addWidget(self.fix_btn)
        rl.addLayout(br)
        split.addWidget(right)
        split.setSizes([330, 950])
        lay.addWidget(split)
        return w

    def _tracks_in_scope(self) -> list[dict]:
        tracks = self.ctx.tracks()
        if self.scope.currentData() == "chosen" and self.bulk_ids:
            ids = set(self.bulk_ids)
            tracks = [t for t in tracks if t["id"] in ids]
        return [t for t in tracks if not t.get("missing")]

    def run_checks(self) -> None:
        checks = {self.check_list.item(i).data(Qt.UserRole) for i in range(self.check_list.count())
                  if self.check_list.item(i).checkState() == Qt.Checked}
        if not checks:
            QMessageBox.information(self, "Nothing ticked", "Tick at least one thing to look for.")
            return
        tracks = self._tracks_in_scope()
        self._by_id = {t["id"]: t for t in tracks}
        self.issues = examine(tracks, checks, self.ctx.settings.key_tag_style)
        counts = summarise(self.issues)
        self.table.setRowCount(len(self.issues))
        for r, i in enumerate(self.issues):
            t = self._by_id.get(i.track_id, {})
            tick = QTableWidgetItem()
            if i.fixable:
                tick.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                tick.setCheckState(Qt.Checked)
            else:
                tick.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                tick.setToolTip("Fix this one by hand (double-click to open the song)")
            self.table.setItem(r, 0, tick)
            song = f"{t.get('artist') or '?'} - {t.get('title') or os.path.basename(t.get('path', ''))}"
            sugg = i.suggestion or ""
            if i.check == "from_filename" and sugg:
                a, ti = sugg.split("\u0001", 1)
                sugg = f"Artist: {a}  ·  Title: {ti}"
            for c, v in enumerate((CHECKS[i.check], song, FIELD_TEXT.get(i.field, i.field or ""),
                                   "" if i.current is None else str(i.current), sugg if i.fixable else "(by hand)"),
                                  start=1):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.table.setItem(r, c, it)
        fixable = sum(1 for i in self.issues if i.fixable)
        if not self.issues:
            self.found.setText(f"No problems found in {len(tracks):,} songs.")
        else:
            top = ", ".join(f"{CHECKS[k].split(' (')[0].lower()} {n:,}" for k, n in counts.most_common(4))
            self.found.setText(f"{len(self.issues):,} problems in {len({i.track_id for i in self.issues}):,} songs "
                               f"({fixable:,} can be fixed here). Most common: {top}.")
        self.fix_btn.setEnabled(fixable > 0)

    def _tick_all(self, on: bool) -> None:
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _open_row(self, idx) -> None:
        r = idx.row() if hasattr(idx, "row") else -1
        if 0 <= r < len(self.issues):
            self.nav.open_track_info(self.issues[r].track_id)

    def fix(self) -> None:
        chosen = [i for r, i in enumerate(self.issues)
                  if i.fixable and self.table.item(r, 0) and self.table.item(r, 0).checkState() == Qt.Checked]
        edits = edits_for(chosen)
        if not edits:
            QMessageBox.information(self, "Nothing ticked", "Tick the problems you want fixed.")
            return
        n_fields = sum(len(e) for e in edits.values())
        if QMessageBox.question(self, "Fix tags?",
                                f"Write {n_fields:,} tag changes into {len(edits):,} music files, as shown in the "
                                "'Will become' column?\n\nYou can undo this from History.") != QMessageBox.Yes:
            return
        run_tag_edits(self, edits, "doctor", f"Tag Doctor fixed {n_fields:,} tags",
                      "Tags fixed on {n:,} songs.", self.progress, on_done=lambda r: self.run_checks())

    def write_analysis(self) -> None:
        tracks = self._tracks_in_scope()
        edits = write_analysis_edits(tracks, key_style=self.ctx.settings.key_tag_style,
                                     overwrite=self.wa_over.isChecked())
        if not edits:
            QMessageBox.information(self, "Nothing to write", "Every song already has BPM and key tags, or hasn't "
                                    "been heat scanned yet.")
            return
        style = {"musical": "like Am", "camelot": "like 8A", "openkey": "like 1m"}.get(self.ctx.settings.key_tag_style, "")
        if QMessageBox.question(self, "Write BPM and key?",
                                f"Write BPM and key tags into {len(edits):,} songs? Keys are written {style} "
                                "(change this in Settings).\n\nYou can undo this from History.") != QMessageBox.Yes:
            return
        run_tag_edits(self, edits, "analysis", f"Wrote BPM and key into {len(edits):,} songs",
                      "BPM and key written into {n:,} songs.", self.progress)

    # ---------------------------------------------------------------- bulk edit
    def _bulk_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        self.bulk_note = label("Select songs on the Library page, right-click and choose 'Edit tags...'. They appear "
                               "here. You can also search and select songs below.", "Hint", wrap=True)
        lay.addWidget(self.bulk_note)
        from PySide6.QtWidgets import QLineEdit, QTableView
        self.bulk_search = QLineEdit()
        self.bulk_search.setPlaceholderText("Search songs...")
        self.bulk_search.setClearButtonEnabled(True)
        self.bulk_search.textChanged.connect(lambda t: self.bulk_proxy.set(text=t.strip()))
        lay.addWidget(self.bulk_search)
        self.bulk_model = TrackModel(columns=[("artist", "Artist"), ("title", "Title"), ("album", "Album"),
                                              ("genre", "Genre"), ("year", "Year"), ("bpm", "BPM"),
                                              ("key_camelot", "Key"), ("path", "File")])
        self.bulk_proxy = TrackFilter()
        self.bulk_proxy.setSourceModel(self.bulk_model)
        self.bulk_table = QTableView()
        self.bulk_table.setModel(self.bulk_proxy)
        self.bulk_table.setSortingEnabled(True)
        self.bulk_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bulk_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.bulk_table.verticalHeader().hide()
        self.bulk_table.setAlternatingRowColors(True)
        for i, wd in enumerate((170, 230, 180, 120, 55, 60, 50)):
            self.bulk_table.setColumnWidth(i, wd)
        self.bulk_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.bulk_table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Select all shown", slot=self.bulk_table.selectAll))
        row.addWidget(button("Show the whole library", slot=lambda: self.show_bulk(None)))
        row.addStretch(1)
        row.addWidget(button("Edit tags on the selected songs...", "Primary", self.bulk_edit))
        lay.addLayout(row)
        return w

    def on_show(self) -> None:
        if not self.bulk_model.tracks and not self.bulk_ids:
            self.show_bulk(None)

    def show_bulk(self, ids: list[int] | None) -> None:
        tracks = self.ctx.tracks()
        if ids:
            self.bulk_ids = list(ids)
            idset = set(ids)
            tracks = [t for t in tracks if t["id"] in idset]
            self.scope.setCurrentIndex(1)
            self.tabs.setCurrentIndex(1)
            self.bulk_note.setText(f"{len(tracks):,} songs sent from the Library page. Select the ones to change.")
        self.bulk_model.set_tracks(tracks)
        if ids:
            self.bulk_table.selectAll()

    def bulk_edit(self) -> None:
        rows = {self.bulk_proxy.mapToSource(i).row() for i in self.bulk_table.selectionModel().selectedRows()}
        tracks = [self.bulk_model.tracks[r] for r in sorted(rows)]
        if not tracks:
            QMessageBox.information(self, "Select songs", "Select the songs to change first.")
            return
        dlg = TagDialog(tracks, self)
        if dlg.exec() and dlg.result_edits:
            fields = ", ".join(sorted(next(iter(dlg.result_edits.values()))))
            run_tag_edits(self, dlg.result_edits, "bulk", f"Edited {fields} on {len(tracks):,} songs",
                          "Tags saved on {n:,} songs.", self.progress,
                          on_done=lambda r: self.show_bulk(self.bulk_ids or None))
