"""Genre tagger: pick songs by folder, by album or one by one, and write a genre tag to them."""
from __future__ import annotations

import os
from collections import defaultdict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QProgressBar, QSplitter, QTableView, QTabWidget, QVBoxLayout, QWidget,
)

from ...genres import COMMON_GENRES, assign_genre, genre_counts
from ...paths import norm_key
from ...scanner import rescan_paths
from ..track_model import TrackFilter, TrackModel
from ..widgets import HeatDelegate, Page, button, label
from ..workers import JobRunner

COLS = [("heat", "Heat"), ("genre", "Genre now"), ("artist", "Artist"), ("title", "Title"),
        ("album", "Album"), ("bpm", "BPM"), ("year", "Year"), ("path", "File")]


class GenrePage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Genre Tagger", "Your files' own genre tags are used everywhere in the app. Here you can "
                         "set a genre on a whole folder, a whole album or songs you pick. The tag is written into the "
                         "music file, and every change can be undone from History.")
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.pinned_ids: set[int] | None = None

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.folder_list = QListWidget()
        self.album_list = QListWidget()
        self.genre_list = QListWidget()
        self.tabs.addTab(self.folder_list, "Folders")
        self.tabs.addTab(self.album_list, "Albums")
        self.tabs.addTab(self.genre_list, "Current genres")
        for lw in (self.folder_list, self.album_list, self.genre_list):
            lw.currentItemChanged.connect(self._group_chosen)
        self.group_search = QLineEdit()
        self.group_search.setPlaceholderText("Find a folder or album...")
        self.group_search.textChanged.connect(self._filter_groups)
        ll.addWidget(self.group_search)
        ll.addWidget(self.tabs, 1)
        ll.addWidget(button("Pick music files...", slot=self._pick_files,
                            tip="Choose individual files from any folder"))
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.showing = label("Choose a folder, an album or a genre on the left, or search below.", "Muted")
        rl.addWidget(self.showing)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search songs...")
        self.search.textChanged.connect(lambda t: (self.proxy.set(text=t.strip()), self._sel_changed()))
        rl.addWidget(self.search)
        self.model = TrackModel(columns=COLS)
        self.proxy = TrackFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().hide()
        self.table.setItemDelegateForColumn(0, HeatDelegate(self.table))
        for i, w in enumerate((100, 140, 170, 220, 170, 60, 55)):
            self.table.setColumnWidth(i, w)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.selectionModel().selectionChanged.connect(self._sel_changed)
        rl.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(button("Select all shown", slot=self.table.selectAll))
        row.addWidget(button("Clear selection", slot=self.table.clearSelection))
        row.addStretch(1)
        row.addWidget(label("New genre"))
        self.genre = QComboBox()
        self.genre.setEditable(True)
        self.genre.setMinimumWidth(220)
        self.genre.lineEdit().setPlaceholderText("Type or choose a genre")
        row.addWidget(self.genre)
        self.apply_btn = button("Set genre", "Primary", self.apply)
        row.addWidget(self.apply_btn)
        rl.addLayout(row)
        self.progress = QProgressBar()
        self.progress.hide()
        rl.addWidget(self.progress)
        self.sel_label = label("", "Muted")
        rl.addWidget(self.sel_label)
        split.addWidget(right)
        split.setSizes([320, 900])
        self.body.addWidget(split, 1)

        ctx.library_changed.connect(self.refresh)
        self.refresh()

    # ---------------------------------------------------------------- data
    def refresh(self) -> None:
        tracks = self.ctx.tracks()
        self._by_folder: dict[str, list[dict]] = defaultdict(list)
        self._by_album: dict[str, list[dict]] = defaultdict(list)
        self._by_genre: dict[str, list[dict]] = defaultdict(list)
        for t in tracks:
            self._by_folder[t.get("folder") or os.path.dirname(t["path"])].append(t)
            if t.get("album"):
                who = t.get("albumartist") or t.get("artist") or ""
                self._by_album[f"{t['album']}  ({who})" if who else t["album"]].append(t)
            self._by_genre[(t.get("genre") or "").strip() or "(no genre)"].append(t)
        self._fill(self.folder_list, self._by_folder)
        self._fill(self.album_list, self._by_album)
        self._fill(self.genre_list, self._by_genre, by_count=True)
        counts = genre_counts(tracks)
        cur = self.genre.currentText()
        self.genre.clear()
        names = [g for g, _ in counts.most_common(200)]
        names += [g for g in COMMON_GENRES if g not in counts]
        self.genre.addItems(names)
        self.genre.setCurrentText(cur)
        if self.pinned_ids is not None:
            by_id = {t["id"]: t for t in tracks}
            self.model.set_tracks([by_id[i] for i in self.pinned_ids if i in by_id])
        else:
            item = self.tabs.currentWidget().currentItem()
            self._group_chosen(item)

    def _fill(self, lw: QListWidget, groups: dict, by_count: bool = False) -> None:
        cur = lw.currentItem().data(Qt.UserRole) if lw.currentItem() else None
        lw.blockSignals(True)
        lw.clear()
        keys = sorted(groups, key=(lambda k: -len(groups[k])) if by_count else str.lower)
        for k in keys:
            it = QListWidgetItem(f"{k}   ·  {len(groups[k])}")
            it.setData(Qt.UserRole, k)
            it.setToolTip(k)
            lw.addItem(it)
            if k == cur:
                lw.setCurrentItem(it)
        lw.blockSignals(False)
        self._filter_groups(self.group_search.text())

    def _filter_groups(self, text: str) -> None:
        t = text.lower().strip()
        for lw in (self.folder_list, self.album_list, self.genre_list):
            for i in range(lw.count()):
                it = lw.item(i)
                it.setHidden(bool(t) and t not in it.data(Qt.UserRole).lower())

    def _group_chosen(self, item, _prev=None) -> None:
        if item is None:
            self.model.set_tracks([])
            return
        self.pinned_ids = None
        key = item.data(Qt.UserRole)
        lw = self.tabs.currentWidget()
        groups = {self.folder_list: self._by_folder, self.album_list: self._by_album, self.genre_list: self._by_genre}[lw]
        tracks = groups.get(key, [])
        self.model.set_tracks(tracks)
        self.showing.setText(f"{len(tracks):,} songs in {key}")
        self.table.selectAll()
        self._sel_changed()

    def show_ids(self, ids: list[int]) -> None:
        """Called from the Library page's right-click menu."""
        self.pinned_ids = set(ids)
        by_id = {t["id"]: t for t in self.ctx.tracks()}
        tracks = [by_id[i] for i in ids if i in by_id]
        self.model.set_tracks(tracks)
        self.showing.setText(f"{len(tracks):,} songs chosen on the Library page")
        self.table.selectAll()
        self._sel_changed()

    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Choose music files", "",
                                                "Music (*.mp3 *.flac *.wav *.m4a *.aac *.ogg *.opus *.aif *.aiff *.wma)")
        if not files:
            return
        files = [os.path.normpath(f) for f in files]
        index = self.ctx.lib.path_index()
        unknown = [f for f in files if norm_key(f) not in index]
        if unknown:
            rescan_paths(self.ctx.lib, unknown)
            self.ctx.invalidate()
            index = self.ctx.lib.path_index()
        self.show_ids([index[norm_key(f)] for f in files if norm_key(f) in index])
        self.showing.setText(f"{len(files):,} files you picked")

    def selected(self) -> list[dict]:
        rows = {self.proxy.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()}
        return [self.model.tracks[r] for r in sorted(rows)]

    def _sel_changed(self, *a) -> None:
        n = len(self.table.selectionModel().selectedRows())
        self.sel_label.setText(f"{n:,} songs selected")
        self.apply_btn.setText(f"Set genre on {n:,} song{'s' if n != 1 else ''}" if n else "Set genre")
        self.apply_btn.setEnabled(n > 0)

    # ---------------------------------------------------------------- apply
    def apply(self) -> None:
        sel = self.selected()
        genre = self.genre.currentText().strip()
        if not sel:
            return
        if not genre:
            QMessageBox.information(self, "Choose a genre", "Type a genre, or pick one from the list.")
            return
        if QMessageBox.question(
            self, "Set genre?",
            f"Write the genre '{genre}' into {len(sel):,} music file{'s' if len(sel) != 1 else ''}?\n\n"
            "This replaces the genre tag those files have now. You can undo it from History.",
        ) != QMessageBox.Yes:
            return
        if not self.ctx.begin("Setting genres"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        lib, ids = self.ctx.lib, [t["id"] for t in sel]
        self.apply_btn.setEnabled(False)
        self.progress.show()
        self.progress.setRange(0, len(ids))
        self.runner.start(lambda progress, stop: assign_genre(lib, ids, genre, progress),
                          lambda a: self.progress.setValue(a[0]), self._done, self._failed)

    def _done(self, res) -> None:
        self.ctx.end("Setting genres")
        self.progress.hide()
        msg = f"Genre set on {res.changed:,} songs."
        if res.failed:
            msg += f" {res.failed:,} couldn't be changed (the file may be read-only or open in another program):\n"
            msg += "\n".join(f"  {os.path.basename(p)}: {e}" for p, e in res.errors[:8])
        QMessageBox.information(self, "Genres updated", msg)
        self.ctx.status.emit(msg.splitlines()[0])
        self.ctx.invalidate()

    def _failed(self, err: str) -> None:
        self.ctx.end("Setting genres")
        self.progress.hide()
        QMessageBox.warning(self, "Something went wrong", err)
