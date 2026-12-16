"""Organise: choose a folder layout, preview every move, then move a batch with undo."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ...djapps import make_dj_sync, running_apps
from ...organiser.executor import apply_plan
from ...organiser.naming import LEVELS, PRESETS
from ...organiser.planner import MISSING, STATUS_TEXT, folder_tree, plan_moves, summarise
from ..widgets import Page, StatCard, button, card_row, label
from ..workers import JobRunner

FILENAME_MODES = [("keep", "Keep the current file name"), ("artist_title", "Artist - Title"),
                  ("track_title", "Track number - Title")]


class OrganisePage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Organise", "Pick how folders should be laid out, preview exactly where each song will go, "
                         "then move one batch at a time. Every batch can be undone from History.", scroll=True)
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.plan = []
        self.batch = []
        s = ctx.settings

        # ---- where and how
        g = QGroupBox("Layout")
        grid = QGridLayout(g)
        grid.addWidget(label("Organised music goes in"), 0, 0)
        self.dest = QLineEdit(s.destination_root)
        self.dest.setPlaceholderText("Choose a folder, for example D:\\Music Organised")
        grid.addWidget(self.dest, 0, 1)
        grid.addWidget(button("Browse...", slot=self._pick_dest), 0, 2)

        grid.addWidget(label("Ready-made layouts"), 1, 0)
        self.preset = QComboBox()
        self.preset.addItem("Custom (build your own below)", None)
        for name, levels in PRESETS.items():
            self.preset.addItem(name, levels)
        self.preset.currentIndexChanged.connect(self._preset_chosen)
        grid.addWidget(self.preset, 1, 1, 1, 2)

        grid.addWidget(label("Folder levels, top to bottom"), 2, 0, Qt.AlignTop)
        lv = QHBoxLayout()
        self.levels = QListWidget()
        self.levels.setMaximumHeight(140)
        self.levels.setDragDropMode(QAbstractItemView.InternalMove)
        lv.addWidget(self.levels, 2)
        side = QVBoxLayout()
        self.add_level = QComboBox()
        for k, v in LEVELS.items():
            self.add_level.addItem(v, k)
        side.addWidget(self.add_level)
        side.addWidget(button("Add level", slot=self._add_level))
        side.addWidget(button("Move up", slot=lambda: self._move_level(-1)))
        side.addWidget(button("Move down", slot=lambda: self._move_level(1)))
        side.addWidget(button("Remove", slot=self._remove_level))
        side.addStretch(1)
        lv.addLayout(side, 1)
        grid.addLayout(lv, 2, 1, 1, 2)
        self.example = label("", "Hint", wrap=True)
        grid.addWidget(self.example, 3, 0, 1, 3)

        grid.addWidget(label("File names"), 4, 0)
        self.fname = QComboBox()
        for k, v in FILENAME_MODES:
            self.fname.addItem(v, k)
        self.fname.setCurrentIndex(max(0, [k for k, _ in FILENAME_MODES].index(s.filename_mode)
                                        if s.filename_mode in dict(FILENAME_MODES) else 0))
        grid.addWidget(self.fname, 4, 1, 1, 2)
        self.body.addWidget(g)

        # ---- options
        o = QGroupBox("Options")
        og = QGridLayout(o)
        self.o_primary = QCheckBox("Use only the first genre when a song has several (House; Deep House goes to House)")
        self.o_feat = QCheckBox("File 'Artist feat. Guest' under the main artist")
        self.o_comp = QCheckBox("Keep compilations together under 'Various Artists'")
        self.o_art = QCheckBox("Copy album artwork (cover.jpg) into the new album folders")
        self.o_empty = QCheckBox("Remove folders left empty after the move")
        self.o_dj = QCheckBox("Update my DJ software's library so cue points, loops and history follow the songs")
        for i, (cb, val) in enumerate(((self.o_primary, s.primary_genre_only), (self.o_feat, s.strip_featuring),
                                       (self.o_comp, s.compilations_folder), (self.o_art, s.copy_folder_artwork),
                                       (self.o_empty, s.remove_empty_folders), (self.o_dj, s.update_dj_libraries_after_moves))):
            cb.setChecked(bool(val))
            og.addWidget(cb, i, 0, 1, 2)
        self.body.addWidget(o)

        # ---- which songs
        w = QGroupBox("Which songs, and how many at a time")
        wg = QGridLayout(w)
        wg.addWidget(label("Songs from"), 0, 0)
        self.source = QComboBox()
        wg.addWidget(self.source, 0, 1)
        wg.addWidget(label("Only this genre"), 1, 0)
        self.only_genre = QComboBox()
        wg.addWidget(self.only_genre, 1, 1)
        wg.addWidget(label("Songs in this batch"), 2, 0)
        self.batch_size = QSpinBox()
        self.batch_size.setRange(10, 100000)
        self.batch_size.setSingleStep(100)
        self.batch_size.setValue(s.batch_size)
        self.batch_size.setToolTip("Large libraries are best organised in stages. Preview again for the next batch.")
        wg.addWidget(self.batch_size, 2, 1)
        self.body.addWidget(w)

        row = QHBoxLayout()
        self.preview_btn = button("Preview", "Primary", self.preview, "Work out where every song would go. Nothing is moved.")
        self.apply_btn = button("Move this batch...", slot=self.apply, tip="Asks you to confirm first")
        self.apply_btn.setEnabled(False)
        self.stop_btn = button("Stop", slot=self.runner.stop)
        self.stop_btn.setEnabled(False)
        row.addWidget(self.preview_btn)
        row.addWidget(self.apply_btn)
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        self.body.addLayout(row)
        self.progress = QProgressBar()
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.note = label("", "Muted", wrap=True)
        self.body.addWidget(self.note)

        # ---- preview
        self.c_move, self.c_place = StatCard("Will move in this batch"), StatCard("Already in place")
        self.c_rename, self.c_missing = StatCard("Renamed to avoid a clash"), StatCard("Missing on disk")
        self.c_left = StatCard("Left for later batches")
        self.body.addLayout(card_row([self.c_move, self.c_place, self.c_rename, self.c_missing, self.c_left]))
        split = QSplitter(Qt.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["New folders", "Songs"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["What happens", "From", "To"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 170)
        self.table.setColumnWidth(1, 380)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        split.addWidget(self.tree)
        split.addWidget(self.table)
        split.setSizes([300, 700])
        split.setMinimumHeight(380)
        self.body.addWidget(split)

        self.levels.model().rowsMoved.connect(self._levels_changed)
        self._set_levels(s.organise_levels)
        ctx.library_changed.connect(self._refresh_sources)
        self._refresh_sources()

    # ---------------------------------------------------------------- levels
    def _set_levels(self, levels: list[str]) -> None:
        self.levels.clear()
        for k in levels:
            it = QListWidgetItem(LEVELS.get(k, k))
            it.setData(Qt.UserRole, k)
            self.levels.addItem(it)
        self._levels_changed()

    def current_levels(self) -> list[str]:
        return [self.levels.item(i).data(Qt.UserRole) for i in range(self.levels.count())]

    def _preset_chosen(self) -> None:
        lv = self.preset.currentData()
        if lv:
            self._set_levels(lv)

    def _add_level(self) -> None:
        k = self.add_level.currentData()
        if k in self.current_levels():
            return
        self._set_levels(self.current_levels() + [k])

    def _move_level(self, d: int) -> None:
        r = self.levels.currentRow()
        lv = self.current_levels()
        if r < 0 or not (0 <= r + d < len(lv)):
            return
        lv[r], lv[r + d] = lv[r + d], lv[r]
        self._set_levels(lv)
        self.levels.setCurrentRow(r + d)

    def _remove_level(self) -> None:
        r = self.levels.currentRow()
        if r >= 0:
            lv = self.current_levels()
            lv.pop(r)
            self._set_levels(lv)

    def _levels_changed(self, *a) -> None:
        lv = self.current_levels()
        match = next((i for i in range(1, self.preset.count()) if self.preset.itemData(i) == lv), 0)
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(match)
        self.preset.blockSignals(False)
        example = {"genre": "House", "decade": "1990s", "year": "1997", "artist": "Daft Punk", "album": "Homework",
                   "letter": "D", "heat": "Red", "bpm": "120-129", "key": "08A", "label": "Virgin", "format": "MP3"}
        path = "\\".join([self.dest.text().rstrip("\\/") or "Organised"] + [example.get(k, k) for k in lv] + ["Around the World.mp3"])
        self.example.setText(f"Example: {path}" if lv else "Add at least one folder level.")
        self.apply_btn.setEnabled(False)

    def _pick_dest(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Where should organised music go?", self.dest.text())
        if d:
            self.dest.setText(os.path.normpath(d))
            self._levels_changed()

    def _refresh_sources(self) -> None:
        tracks = self.ctx.tracks()
        cur = self.source.currentData()
        self.source.clear()
        self.source.addItem("Every song in the library", "")
        for f in self.ctx.settings.library_folders:
            self.source.addItem(f, f)
        self.source.setCurrentIndex(max(0, self.source.findData(cur)))
        curg = self.only_genre.currentData()
        self.only_genre.clear()
        self.only_genre.addItem("Any genre", "")
        for gname in sorted({(t.get("genre") or "").strip() for t in tracks if t.get("genre")}, key=str.lower)[:500]:
            self.only_genre.addItem(gname, gname)
        self.only_genre.setCurrentIndex(max(0, self.only_genre.findData(curg)))

    # ---------------------------------------------------------------- preview
    def _save_choices(self) -> None:
        s = self.ctx.settings
        s.destination_root = self.dest.text().strip()
        s.organise_levels = self.current_levels()
        s.filename_mode = self.fname.currentData()
        s.primary_genre_only = self.o_primary.isChecked()
        s.strip_featuring = self.o_feat.isChecked()
        s.compilations_folder = self.o_comp.isChecked()
        s.copy_folder_artwork = self.o_art.isChecked()
        s.remove_empty_folders = self.o_empty.isChecked()
        s.update_dj_libraries_after_moves = self.o_dj.isChecked()
        s.batch_size = self.batch_size.value()
        s.save()

    def preview(self) -> None:
        dest = self.dest.text().strip()
        levels = self.current_levels()
        if not dest:
            QMessageBox.information(self, "Choose a destination", "Choose the folder where organised music should go.")
            return
        if not levels:
            QMessageBox.information(self, "Choose a layout", "Add at least one folder level, or pick a ready-made layout.")
            return
        self._save_choices()
        tracks = list(self.ctx.tracks())
        src = self.source.currentData()
        if src:
            pref = os.path.normcase(os.path.normpath(src)) + os.sep
            tracks = [t for t in tracks if os.path.normcase(t["path"]).startswith(pref)]
        genre = self.only_genre.currentData()
        if genre:
            tracks = [t for t in tracks if (t.get("genre") or "").strip() == genre]
        tracks.sort(key=lambda t: t["path"].lower())
        settings = self.ctx.settings
        self.preview_btn.setEnabled(False)
        self.apply_btn.setEnabled(False)
        self.note.setText(f"Working out where {len(tracks):,} songs would go...")
        self.progress.show()
        self.progress.setRange(0, 0)
        self.runner.start(lambda p, s: plan_moves(tracks, dest, levels, settings), None, self._preview_done, self._failed)

    def _preview_done(self, plan) -> None:
        self.progress.hide()
        self.preview_btn.setEnabled(True)
        self.plan = plan
        actionable = [m for m in plan if m.actionable]
        self.batch = actionable[: self.batch_size.value()]
        counts = summarise(plan)
        self.c_move.set(f"{len(self.batch):,}")
        self.c_place.set(f"{counts.get('in_place', 0):,}")
        self.c_rename.set(f"{sum(1 for m in self.batch if m.status == 'renamed'):,}")
        self.c_missing.set(f"{counts.get(MISSING, 0):,}")
        self.c_left.set(f"{max(0, len(actionable) - len(self.batch)):,}")
        dupes = sum(1 for m in self.batch if any("duplicate" in n for n in m.notes))
        msg = (f"Preview ready. Nothing has been moved. {len(self.batch):,} songs are in this batch."
               if self.batch else "Everything is already where this layout puts it. Nothing to move.")
        if dupes:
            msg += f" {dupes} look like duplicates of a song already there (same name and size); they get a number added."
        self.note.setText(msg)
        self._fill_tree()
        self._fill_table()
        self.apply_btn.setEnabled(bool(self.batch))

    def _fill_tree(self) -> None:
        self.tree.clear()
        tree = folder_tree(self.batch, self.dest.text().strip())

        def add(parent, node: dict, depth: int) -> None:
            for name in sorted(k for k in node if k != "__count__"):
                child = node[name]
                it = QTreeWidgetItem([name, f"{child['__count__']:,}"])
                it.setTextAlignment(1, Qt.AlignRight)
                (parent.addChild(it) if isinstance(parent, QTreeWidgetItem) else self.tree.addTopLevelItem(it))
                if depth < 6:
                    add(it, child, depth + 1)

        add(self.tree, tree, 0)
        if self.tree.topLevelItemCount() <= 12:
            self.tree.expandToDepth(0)

    def _fill_table(self) -> None:
        rows = [m for m in self.plan if m.status == MISSING][:200] + self.batch[:3000]
        self.table.setRowCount(len(rows))
        for r, m in enumerate(rows):
            text = STATUS_TEXT.get(m.status, m.status)
            if m.notes:
                text += " - " + "; ".join(m.notes)
            for c, v in enumerate((text, m.src, m.dst if m.status != MISSING else "")):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.table.setItem(r, c, it)
        if len(self.batch) > 3000:
            self.note.setText(self.note.text() + f" The list shows the first 3,000 of {len(self.batch):,}.")

    # ---------------------------------------------------------------- apply
    def apply(self) -> None:
        if not self.batch:
            return
        running = running_apps(self.ctx.settings) if self.o_dj.isChecked() else []
        if running:
            QMessageBox.warning(self, "Close your DJ software first",
                                f"{', '.join(running)} is open. Close it before moving songs, so its library "
                                "can be updated safely. Then click Move again.")
            return
        dj_line = ("Your DJ software's library will be backed up and then updated to the new locations."
                   if self.o_dj.isChecked() else
                   "Your DJ software will NOT be updated. It will show these songs as missing until you relocate them.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Move songs?")
        box.setText(f"Move {len(self.batch):,} songs into {self.dest.text().strip()}?")
        box.setInformativeText(f"No file is deleted or overwritten. {dj_line}\n\nYou can undo this whole batch from History.")
        ok = box.addButton(f"Move {len(self.batch):,} songs", QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not ok:
            return
        if not self.ctx.begin("Moving songs"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        self._save_choices()
        lib, s, batch = self.ctx.lib, self.ctx.settings, list(self.batch)
        levels = self.current_levels()
        desc = f"{len(batch):,} songs into {s.destination_root} by " + " > ".join(LEVELS.get(k, k) for k in levels)
        protected = set(s.library_folders) | {s.destination_root}
        sync = make_dj_sync(s)

        def work(progress, stop):
            return apply_plan(lib, batch, desc, levels, copy_artwork=s.copy_folder_artwork,
                              remove_empty=s.remove_empty_folders, protected_dirs=protected, dj_sync=sync,
                              progress=progress, should_stop=stop)

        self.preview_btn.setEnabled(False)
        self.apply_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress.show()
        self.progress.setRange(0, len(batch))
        self.runner.start(work, self._apply_progress, self._apply_done, self._failed)

    def _apply_progress(self, args) -> None:
        done, total, name = args
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.note.setText(f"Moving {done:,} of {total:,}: {name}")

    def _apply_done(self, res) -> None:
        self.ctx.end("Moving songs")
        self.progress.hide()
        self.stop_btn.setEnabled(False)
        self.preview_btn.setEnabled(True)
        self.batch, self.plan = [], []
        self.table.setRowCount(0)
        self.tree.clear()
        lines = [f"Moved {res.moved:,} songs." + (" Stopped before the end of the batch." if res.stopped else "")]
        if res.failed:
            lines.append(f"{res.failed:,} couldn't be moved and were left where they were:")
            lines += [f"  {os.path.basename(p)}: {e}" for p, e in res.errors[:8]]
        if res.dj_report:
            lines.append("")
            lines.append(res.dj_report)
        lines.append("\nTo put this batch back, open History and click Undo.")
        QMessageBox.information(self, "Batch finished", "\n".join(lines))
        self.note.setText(lines[0] + " Click Preview for the next batch.")
        self.ctx.status.emit(lines[0])
        self.ctx.invalidate()

    def _failed(self, err: str) -> None:
        self.ctx.end("Moving songs")
        self.progress.hide()
        self.preview_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        QMessageBox.warning(self, "Something went wrong", err)
