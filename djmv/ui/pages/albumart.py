"""Album Art: see which albums have covers, pick or find one, and write it into the songs after you confirm."""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLineEdit,
    QListView, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ...artwork import Candidate, OnlineArt, albums, local_candidates, prepare_image
from ...tagedit import ART
from ..prowidgets import ImageView, thumb_pixmap
from ..tagdialog import run_tag_edits
from ..widgets import Page, button, label
from ..workers import JobRunner

STATUS_TEXT = {"missing": "No art", "partial": "Some songs", "complete": "All songs"}


def confirm_online(page) -> bool:
    """Ask once before the first lookup: only artist and album names are sent."""
    s = page.ctx.settings
    if s.art_online_ok:
        return True
    box = QMessageBox(page)
    box.setWindowTitle("Look up album art online?")
    box.setText("To find covers, the app sends the artist and album name to MusicBrainz and the Cover Art "
                "Archive (free, public music databases) and downloads the cover image.")
    box.setInformativeText("Nothing else about you or your files is sent, no account is needed, and the app only "
                           "goes online when you click a lookup button. Covers are written into your songs only "
                           "after you confirm.")
    ok = box.addButton("Look up covers", QMessageBox.AcceptRole)
    box.addButton("Not now", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is ok:
        s.art_online_ok = True
        s.save()
        return True
    return False


class AlbumArtPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Album Art", "See which albums are missing covers. Use art already in the album or its "
                         "folder, choose your own image, or look covers up online. Covers go into the music files "
                         "only after you confirm, and can be undone from History.")
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.net_runner = JobRunner(self)
        self.online = OnlineArt()
        self.album = None
        self.cands: list[Candidate] = []

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        fr = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find an album or artist...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_albums)
        fr.addWidget(self.search, 1)
        self.f_status = QComboBox()
        for text, val in (("All albums", ""), ("No art", "missing"), ("Some songs missing", "partial"),
                          ("Complete", "complete")):
            self.f_status.addItem(text, val)
        self.f_status.currentIndexChanged.connect(self._fill_albums)
        fr.addWidget(self.f_status)
        ll.addLayout(fr)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Art", "Artist", "Album", "Songs"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        for i, w in enumerate((90, 170, 220)):
            self.table.setColumnWidth(i, w)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._album_chosen)
        ll.addWidget(self.table, 1)
        self.summary = label("", "Muted", wrap=True)
        ll.addWidget(self.summary)
        lr = QHBoxLayout()
        self.bulk_btn = button("Look up all missing covers...", slot=self.bulk_lookup,
                               tip="Finds a confident match for each album shown with no art, for you to review")
        lr.addWidget(self.bulk_btn)
        self.stop_btn = button("Stop", slot=self.net_runner.stop)
        self.stop_btn.setEnabled(False)
        lr.addWidget(self.stop_btn)
        lr.addStretch(1)
        ll.addLayout(lr)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.preview = ImageView(260, "Choose an album")
        top.addWidget(self.preview, 0, Qt.AlignTop)
        tv = QVBoxLayout()
        self.album_title = label("", "PageTitle", wrap=True)
        self.album_sub = label("", "Muted", wrap=True)
        self.chosen_note = label("", "Hint", wrap=True)
        self.chosen_note.hide()
        tv.addWidget(self.album_title)
        tv.addWidget(self.album_sub)
        tv.addWidget(self.chosen_note)
        tv.addStretch(1)
        top.addLayout(tv, 1)
        rl.addLayout(top)

        rl.addWidget(label("Choose a cover", "Section"))
        self.cand_list = QListWidget()
        self.cand_list.setViewMode(QListView.IconMode)
        self.cand_list.setIconSize(QSize(120, 120))
        self.cand_list.setGridSize(QSize(170, 175))
        self.cand_list.setResizeMode(QListView.Adjust)
        self.cand_list.setMovement(QListView.Static)
        self.cand_list.setWordWrap(True)
        self.cand_list.setMinimumHeight(200)
        self.cand_list.currentRowChanged.connect(self._cand_chosen)
        rl.addWidget(self.cand_list, 1)
        cb = QHBoxLayout()
        self.find_btn = button("Find online", slot=self.find_online, tip="Searches MusicBrainz and the Cover Art Archive")
        self.file_btn = button("Choose image file...", slot=self.choose_file)
        cb.addWidget(self.find_btn)
        cb.addWidget(self.file_btn)
        cb.addStretch(1)
        rl.addLayout(cb)

        rl.addWidget(label("Songs in this album", "Section"))
        self.songs = QTableWidget(0, 3)
        self.songs.setHorizontalHeaderLabels(["Art", "Title", "File"])
        self.songs.verticalHeader().hide()
        self.songs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.songs.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.songs.setMaximumHeight(170)
        self.songs.setColumnWidth(0, 60)
        self.songs.setColumnWidth(1, 240)
        self.songs.horizontalHeader().setStretchLastSection(True)
        rl.addWidget(self.songs)
        ab = QHBoxLayout()
        self.apply_btn = button("Use this cover for the whole album", "Primary", lambda: self.apply(False))
        self.apply_sel_btn = button("Only the selected songs", slot=lambda: self.apply(True))
        self.only_missing = QCheckBox("Skip songs that already have art")
        ab.addWidget(self.apply_btn)
        ab.addWidget(self.apply_sel_btn)
        ab.addWidget(self.only_missing)
        ab.addStretch(1)
        rl.addLayout(ab)
        self.progress = QProgressBar()
        self.progress.hide()
        rl.addWidget(self.progress)
        split.addWidget(right)
        split.setSizes([520, 760])
        self.body.addWidget(split, 1)
        self._set_enabled()
        ctx.library_changed.connect(self.refresh)
        self._loaded = False
        self._pending_track: int | None = None

    # ---------------------------------------------------------------- albums
    def on_show(self) -> None:
        if not self._loaded:
            self.refresh()

    def refresh(self) -> None:
        self._loaded = True
        self._by_id = {t["id"]: t for t in self.ctx.tracks()}
        self._albums = albums(self.ctx.tracks())
        n_miss = sum(1 for a in self._albums if a.status == "missing")
        n_part = sum(1 for a in self._albums if a.status == "partial")
        no_album = sum(1 for t in self.ctx.tracks() if not (t.get("album") or "").strip())
        self.summary.setText(f"{len(self._albums):,} albums: {n_miss:,} with no art, {n_part:,} where some songs lack it."
                             + (f" {no_album:,} songs have no album tag (fix those in Tag Doctor)." if no_album else ""))
        key = self.album.key if self.album else None
        self._fill_albums()
        if self._pending_track is not None:
            self.show_track_album(self._pending_track)
        elif key:
            self._select_key(key)

    def _fill_albums(self, *_a) -> None:
        q = self.search.text().strip().lower()
        st = self.f_status.currentData()
        self._shown = [a for a in self._albums if (not st or a.status == st)
                       and (not q or q in a.artist.lower() or q in a.album.lower())]
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._shown))
        for r, a in enumerate(self._shown):
            for c, v in enumerate((STATUS_TEXT[a.status], a.artist, a.album, str(len(a.track_ids)))):
                self.table.setItem(r, c, QTableWidgetItem(v))
        self.table.blockSignals(False)

    def _select_key(self, key: str) -> None:
        for r, a in enumerate(self._shown):
            if a.key == key:
                self.table.selectRow(r)
                return

    def show_track_album(self, track_id: int) -> None:
        """Called from Library and Track Info."""
        if not self._loaded:
            self._pending_track = track_id
            self.refresh()
            return
        self._pending_track = None
        t = self._by_id.get(track_id)
        from ...artwork import album_key
        k = album_key(t) if t else None
        if not k:
            QMessageBox.information(self, "No album tag", "This song has no album tag, so it isn't in an album. "
                                    "Add one with Edit tags, or set its art from Tag Doctor's bulk editor.")
            return
        self.search.clear()
        self.f_status.setCurrentIndex(0)
        self._select_key(k)

    def _album_chosen(self) -> None:
        r = self.table.currentRow()
        if not (0 <= r < len(self._shown)):
            return
        self.album = a = self._shown[r]
        tracks = [self._by_id[i] for i in a.track_ids if i in self._by_id]
        self.album_title.setText(a.album)
        self.album_sub.setText(f"{a.artist}" + (f"  ·  {a.year}" if a.year else "")
                               + f"  ·  {len(tracks)} songs, {a.with_art} with art")
        self.songs.setRowCount(len(tracks))
        for i, t in enumerate(tracks):
            for c, v in enumerate(("Yes" if t.get("has_art") else "No", t.get("title") or "", t["path"])):
                self.songs.setItem(i, c, QTableWidgetItem(v))
        self.cands = local_candidates(tracks)
        self._fill_cands()
        self.preview.set_image(self.cands[0].data if self.cands and self.cands[0].source == "embedded" else None)
        self.chosen_note.hide()
        self._set_enabled()

    # ---------------------------------------------------------------- candidates
    def _fill_cands(self, select: int | None = None) -> None:
        self.cand_list.blockSignals(True)
        self.cand_list.clear()
        for c in self.cands:
            size = ""
            if c.data:
                from ...artwork import image_size
                wh = image_size(c.data)
                size = f"\n{wh[0]}x{wh[1]}" if wh else ""
            text = {"embedded": f"In {c.count} song{'s' if c.count != 1 else ''}", "folder": "Folder image",
                    "file": "Your image", "online": "Online"}[c.source]
            it = QListWidgetItem(QIcon(thumb_pixmap(c.data, 120)), f"{text}{size}")
            it.setToolTip(c.label)
            self.cand_list.addItem(it)
        self.cand_list.blockSignals(False)
        if select is not None and 0 <= select < len(self.cands):
            self.cand_list.setCurrentRow(select)
        self._set_enabled()

    def _cand_chosen(self, row: int) -> None:
        if 0 <= row < len(self.cands):
            c = self.cands[row]
            self.preview.set_image(c.data)
            self.chosen_note.setText(f"Chosen: {c.label}")
            self.chosen_note.show()
        self._set_enabled()

    def _set_enabled(self) -> None:
        has_album = self.album is not None
        chosen = 0 <= self.cand_list.currentRow() < len(self.cands)
        net = self.net_runner.busy
        self.find_btn.setEnabled(has_album and not net)
        self.file_btn.setEnabled(has_album)
        self.apply_btn.setEnabled(chosen and not self.runner.busy and not net)
        self.apply_sel_btn.setEnabled(chosen and not self.runner.busy and not net)
        self.bulk_btn.setEnabled(not net)
        self.stop_btn.setEnabled(net)

    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a cover image", "", "Images (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                raw = f.read()
            data = prepare_image(raw, self.ctx.settings.art_max_size)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Can't use that image", str(e))
            return
        self.cands.insert(0, Candidate("file", os.path.basename(path), data=data))
        self._fill_cands(select=0)

    def find_online(self) -> None:
        if not self.album or not confirm_online(self):
            return
        a = self.album
        online = self.online
        self.album_sub.setText(self.album_sub.text().split("   Looking")[0] + "   Looking online...")

        def work(progress, stop):
            found = online.search(a.artist, a.album)
            out = []
            for c in found[:6]:
                if stop():
                    break
                c.data = online.fetch_image(c.thumb_url)
                if c.data:
                    out.append(c)
                progress(len(out))
            return out

        def done(found):
            self.album_sub.setText(self.album_sub.text().split("   Looking")[0])
            self._set_enabled()
            if self.album is not a:
                return
            if not found:
                QMessageBox.information(self, "No covers found",
                                        f"MusicBrainz has no cover for '{a.album}' by {a.artist}. Check the album and "
                                        "artist spelling, or choose your own image.")
                return
            self.cands = [c for c in self.cands if c.source != "online"] + found
            self._fill_cands(select=len(self.cands) - len(found))

        def failed(err):
            self.album_sub.setText(self.album_sub.text().split("   Looking")[0])
            self._set_enabled()
            QMessageBox.warning(self, "Couldn't look online", "The cover lookup didn't work. Check the internet "
                                f"connection and try again.\n\n{err.splitlines()[0]}")

        self.net_runner.start(work, None, done, failed)
        self._set_enabled()

    # ---------------------------------------------------------------- apply
    def _full_image(self, c: Candidate) -> bytes | None:
        data = c.data
        if c.source == "online" and c.full_url:
            data = self.online.fetch_image(c.full_url) or c.data
        if not data:
            return None
        return prepare_image(data, self.ctx.settings.art_max_size)

    def apply(self, selected_only: bool) -> None:
        r = self.cand_list.currentRow()
        if not self.album or not (0 <= r < len(self.cands)):
            return
        c = self.cands[r]
        tracks = [self._by_id[i] for i in self.album.track_ids if i in self._by_id]
        if selected_only:
            rows = sorted({i.row() for i in self.songs.selectedIndexes()})
            tracks = [tracks[i] for i in rows if i < len(tracks)]
            if not tracks:
                QMessageBox.information(self, "Select songs", "Select one or more songs in the list first.")
                return
        if self.only_missing.isChecked():
            tracks = [t for t in tracks if not t.get("has_art")]
        if not tracks:
            QMessageBox.information(self, "Nothing to change", "Every chosen song already has art.")
            return
        n = len(tracks)
        if QMessageBox.question(self, "Write album art?",
                                f"Put this cover into {n:,} song{'s' if n != 1 else ''} of '{self.album.album}'?\n\n"
                                f"Cover: {c.label}\nAny art those songs have now is kept in a backup so you can undo "
                                "this from History.") != QMessageBox.Yes:
            return
        ids = [t["id"] for t in tracks]
        album = self.album

        def write(data):
            self._set_enabled()
            if not data:
                QMessageBox.warning(self, "Image not available", "The full-size cover couldn't be downloaded. Try again.")
                return
            run_tag_edits(self, {i: {ART: data} for i in ids}, "art",
                          f"Album art for {album.album} ({album.artist})", "Album art written into {n:,} songs.",
                          self.progress)

        def failed(err):
            self._set_enabled()
            QMessageBox.warning(self, "Can't use that image", err.splitlines()[0])

        if c.source == "online":   # download the full-size cover off the interface thread
            self.net_runner.start(lambda p, s: self._full_image(c), None, write, failed)
            self._set_enabled()
        else:
            try:
                write(self._full_image(c))
            except ValueError as e:
                failed(str(e))

    # ---------------------------------------------------------------- bulk
    def bulk_lookup(self) -> None:
        todo = [a for a in self._shown if a.status == "missing"]
        if not todo:
            QMessageBox.information(self, "Nothing to look up", "No album in the list is missing art. "
                                    "Clear the search or set the filter to 'No art'.")
            return
        if not confirm_online(self):
            return
        minutes = max(1, round(len(todo) * 2.5 / 60))
        if QMessageBox.question(self, "Look up covers?",
                                f"Look up covers for {len(todo):,} albums with no art? This takes about {minutes} "
                                "minute(s) because the music databases ask apps to go slowly. You review the "
                                "results before anything is written.") != QMessageBox.Yes:
            return
        online = self.online
        self.progress.setRange(0, len(todo))
        self.progress.setValue(0)
        self.progress.show()

        def work(progress, stop):
            found = []
            for i, a in enumerate(todo, 1):
                if stop():
                    break
                try:
                    best = online.best_cover(a.artist, a.album)
                except Exception:
                    best = None
                if best:
                    found.append((a, best[0], best[1]))
                progress(i, len(found))
            return found

        def done(found):
            self.progress.hide()
            self._set_enabled()
            if not found:
                QMessageBox.information(self, "No covers found", "No confident matches were found for those albums.")
                return
            self._review(found)

        def failed(err):
            self.progress.hide()
            self._set_enabled()
            QMessageBox.warning(self, "Lookup stopped", err.splitlines()[0])

        self.net_runner.start(work, lambda a: self.progress.setValue(a[0]), done, failed)
        self._set_enabled()

    def _review(self, found) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Review covers found online")
        dlg.resize(820, 640)
        lay = QVBoxLayout(dlg)
        lay.addWidget(label(f"{len(found):,} albums have a confident match. Untick any cover that looks wrong, "
                            "then write the ticked ones.", "Hint", wrap=True))
        lw = QListWidget()
        lw.setIconSize(QSize(96, 96))
        for a, cand, data in found:
            it = QListWidgetItem(QIcon(thumb_pixmap(data, 96)), f"{a.artist} - {a.album}\nFound: {cand.label}\n"
                                 f"{len(a.track_ids)} songs")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            lw.addItem(it)
        lay.addWidget(lw, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Write the ticked covers")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._review_dialog = dlg
        if dlg.exec() != QDialog.Accepted:
            return
        chosen = [found[i] for i in range(lw.count()) if lw.item(i).checkState() == Qt.Checked]
        if not chosen:
            return
        n_songs = sum(len(a.track_ids) for a, _, _ in chosen)
        if QMessageBox.question(self, "Write album art?",
                                f"Write covers into {n_songs:,} songs across {len(chosen):,} albums? "
                                "You can undo this from History.") != QMessageBox.Yes:
            return
        edits = {}
        for a, _cand, data in chosen:
            try:
                img = prepare_image(data, self.ctx.settings.art_max_size)
            except ValueError:
                continue
            for tid in a.track_ids:
                edits[tid] = {ART: img}
        run_tag_edits(self, edits, "art", f"Album art for {len(chosen)} albums (looked up online)",
                      "Album art written into {n:,} songs.", self.progress)
