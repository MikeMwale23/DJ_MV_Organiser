"""History: every organise batch, genre change and tag or album art change, with undo."""
from __future__ import annotations

import os
import time

from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QMessageBox, QPlainTextEdit, QProgressBar,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ...djapps import make_dj_sync, running_apps, update_dj_paths
from ...genres import genre_batches, undo_genre_batch
from ...organiser.executor import undo_batch
from ...tagedit import ART, batch_edits, tag_batches, undo_tag_batch
from ..widgets import Page, button, label
from ..workers import JobRunner

STATUS = {"done": "Done", "partial": "Partly done", "undone": "Undone", "partly undone": "Partly undone",
          "applying": "Interrupted", "interrupted": "Interrupted"}


def _when(ts) -> str:
    return time.strftime("%d %b %Y %H:%M", time.localtime(ts)) if ts else ""


def _table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    t.horizontalHeader().setStretchLastSection(True)
    return t


class HistoryPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("History", "Every batch of moves, genre change and tag or album art change is recorded here. Undo puts the files "
                         "back exactly where they were, and puts your DJ software's paths back too.", scroll=True)
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)

        self.body.addWidget(label("Organise batches", "Section"))
        self.batches = _table(["When", "What", "Moved", "Problems", "Status"])
        for i, w in enumerate((140, 520, 70, 80)):
            self.batches.setColumnWidth(i, w)
        self.batches.setMinimumHeight(260)
        self.batches.itemSelectionChanged.connect(self._sel)
        self.body.addWidget(self.batches)
        row = QHBoxLayout()
        self.undo_btn = button("Undo this batch...", "Danger", self.undo)
        self.details_btn = button("Show details", slot=self.details)
        self.dj_btn = button("Update DJ software again", slot=self.resync,
                             tip="Use this if a DJ app was open or not found when the batch ran")
        for b in (self.undo_btn, self.details_btn, self.dj_btn):
            b.setEnabled(False)
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)
        self.progress = QProgressBar()
        self.progress.hide()
        self.body.addWidget(self.progress)

        self.body.addWidget(label("Genre changes", "Section"))
        self.genres = _table(["When", "Genre written", "Songs", "Status"])
        for i, w in enumerate((140, 300, 70)):
            self.genres.setColumnWidth(i, w)
        self.genres.setMinimumHeight(200)
        self.genres.itemSelectionChanged.connect(self._sel)
        self.body.addWidget(self.genres)
        row2 = QHBoxLayout()
        self.gundo_btn = button("Undo this genre change...", "Danger", self.undo_genre)
        self.gundo_btn.setEnabled(False)
        row2.addWidget(self.gundo_btn)
        row2.addStretch(1)
        self.body.addLayout(row2)

        self.body.addWidget(label("Tag and album art changes", "Section"))
        self.tagb = _table(["When", "What", "Songs", "Problems", "Status"])
        for i, w in enumerate((140, 520, 70, 80)):
            self.tagb.setColumnWidth(i, w)
        self.tagb.setMinimumHeight(200)
        self.tagb.itemSelectionChanged.connect(self._sel)
        self.body.addWidget(self.tagb)
        row3 = QHBoxLayout()
        self.tundo_btn = button("Undo these tag changes...", "Danger", self.undo_tags)
        self.tdetails_btn = button("Show details", slot=self.tag_details)
        for b in (self.tundo_btn, self.tdetails_btn):
            b.setEnabled(False)
            row3.addWidget(b)
        row3.addStretch(1)
        self.body.addLayout(row3)
        ctx.library_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self._batches = self.ctx.lib.batches()
        self.batches.setRowCount(len(self._batches))
        for r, b in enumerate(self._batches):
            for c, v in enumerate((_when(b["created"]), b["description"], str(b["moved"] or 0), str(b["failed"] or 0),
                                   STATUS.get(b["status"], b["status"]))):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.batches.setItem(r, c, it)
        self._genres = genre_batches(self.ctx.lib)
        self.genres.setRowCount(len(self._genres))
        for r, g in enumerate(self._genres):
            for c, v in enumerate((_when(g["created"]), g["genre"], str(g["count"] or 0),
                                   "Undone" if g["undone"] else "Done")):
                self.genres.setItem(r, c, QTableWidgetItem(v))
        self._tags = tag_batches(self.ctx.lib)
        self.tagb.setRowCount(len(self._tags))
        for r, b in enumerate(self._tags):
            for c, v in enumerate((_when(b["created"]), b["description"], str(b["count"] or 0), str(b["failed"] or 0),
                                   "Undone" if b["undone"] else "Done")):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.tagb.setItem(r, c, it)
        self._sel()

    def _current(self):
        r = self.batches.currentRow()
        return self._batches[r] if 0 <= r < len(self._batches) and self.batches.selectedItems() else None

    def _current_genre(self):
        r = self.genres.currentRow()
        return self._genres[r] if 0 <= r < len(self._genres) and self.genres.selectedItems() else None

    def _sel(self) -> None:
        b = self._current()
        can_undo = bool(b) and b["status"] in ("done", "partial", "partly undone", "interrupted")
        self.undo_btn.setEnabled(can_undo and not self.runner.busy)
        self.details_btn.setEnabled(bool(b))
        self.dj_btn.setEnabled(bool(b) and b["status"] in ("done", "partial") and not self.runner.busy)
        g = self._current_genre()
        self.gundo_btn.setEnabled(bool(g) and not g["undone"] and not self.runner.busy)
        tb = self._current_tags()
        self.tundo_btn.setEnabled(bool(tb) and not tb["undone"] and (tb["count"] or 0) > 0 and not self.runner.busy)
        self.tdetails_btn.setEnabled(bool(tb))

    def _current_tags(self):
        if not hasattr(self, "tagb"):
            return None
        r = self.tagb.currentRow()
        return self._tags[r] if 0 <= r < len(self._tags) and self.tagb.selectedItems() else None

    def details(self) -> None:
        b = self._current()
        if not b:
            return
        moves = self.ctx.lib.batch_moves(b["id"])
        lines = [b["description"], f"Status: {STATUS.get(b['status'], b['status'])}", ""]
        if b.get("dj_report"):
            lines += ["DJ software:", b["dj_report"], ""]
        for m in moves[:5000]:
            if m["status"] == "artwork":
                continue
            lines.append(f"[{m['status']}] {m['src']}  ->  {m['dst']}" + (f"   ({m['error']})" if m.get("error") else ""))
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Batch {b['id']}")
        dlg.resize(1000, 600)
        lay = QVBoxLayout(dlg)
        txt = QPlainTextEdit("\n".join(lines))
        txt.setReadOnly(True)
        lay.addWidget(txt)
        lay.addWidget(button("Close", slot=dlg.accept))
        dlg.exec()

    def _dj_ready(self) -> bool:
        running = running_apps(self.ctx.settings) if self.ctx.settings.update_dj_libraries_after_moves else []
        if running:
            QMessageBox.warning(self, "Close your DJ software first",
                                f"{', '.join(running)} is open. Close it first so its library can be updated safely.")
            return False
        return True

    def undo(self) -> None:
        b = self._current()
        if not b or not self._dj_ready():
            return
        if QMessageBox.question(self, "Undo batch?",
                                f"Move the {b['moved'] or 0:,} songs from this batch back to where they were?\n\n"
                                "Nothing is deleted. If something now sits in a song's old place, that song is left "
                                "where it is and listed afterwards.") != QMessageBox.Yes:
            return
        if not self.ctx.begin("Undoing a batch"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        s, lib = self.ctx.settings, self.ctx.lib
        protected = set(s.library_folders) | ({s.destination_root} if s.destination_root else set())
        sync = make_dj_sync(s)
        self.progress.show()
        self.progress.setRange(0, max(1, b["moved"] or 1))
        self.undo_btn.setEnabled(False)
        self.runner.start(
            lambda progress, stop: undo_batch(lib, b["id"], remove_empty=s.remove_empty_folders,
                                              protected_dirs=protected, dj_sync=sync, progress=progress),
            lambda a: (self.progress.setRange(0, a[1]), self.progress.setValue(a[0])), self._undo_done, self._failed)

    def _undo_done(self, res) -> None:
        self.ctx.end("Undoing a batch")
        self.progress.hide()
        lines = [f"{res.moved:,} songs are back where they were."]
        if res.failed or res.skipped:
            lines.append(f"{res.failed + res.skipped:,} couldn't be put back:")
            lines += [f"  {os.path.basename(p)}: {e}" for p, e in res.errors[:8]]
        if res.dj_report:
            lines += ["", res.dj_report]
        QMessageBox.information(self, "Undo finished", "\n".join(lines))
        self.ctx.status.emit(lines[0])
        self.ctx.invalidate()

    def resync(self) -> None:
        b = self._current()
        if not b or not self._dj_ready():
            return
        mapping = {m["src"]: m["dst"] for m in self.ctx.lib.batch_moves(b["id"]) if m["status"] == "done"}
        if not mapping:
            return
        reports = update_dj_paths(mapping, self.ctx.settings)
        text = "\n".join(r.text() for r in reports) or "No DJ apps are ticked on the DJ Apps page."
        with self.ctx.lib.tx() as c:
            c.execute("UPDATE batches SET dj_report=? WHERE id=?", (text, b["id"]))
        QMessageBox.information(self, "DJ software", text)

    def undo_genre(self) -> None:
        g = self._current_genre()
        if not g:
            return
        if QMessageBox.question(self, "Undo genre change?",
                                f"Put back the genre each of these {g['count']:,} songs had before '{g['genre']}' was written?") != QMessageBox.Yes:
            return
        if not self.ctx.begin("Undoing genres"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        lib = self.ctx.lib
        self.runner.start(lambda p, s: undo_genre_batch(lib, g["id"]), None, self._genre_done, self._failed)

    def _genre_done(self, res) -> None:
        self.ctx.end("Undoing genres")
        msg = f"Genres put back on {res.changed:,} songs." + (f" {res.failed} couldn't be changed." if res.failed else "")
        QMessageBox.information(self, "Undo finished", msg)
        self.ctx.invalidate()

    def tag_details(self) -> None:
        b = self._current_tags()
        if not b:
            return
        lines = [b["description"], ""]
        for e in batch_edits(self.ctx.lib, b["id"]):
            lines.append(f"[{e['status']}] {e['path']}" + (f"   ({e['error']})" if e.get("error") else ""))
            for k, new in e["new"].items():
                old = e["old"].get(k)
                if k == ART:
                    lines.append(f"      album art: {'replaced' if old else 'added'}" if new else "      album art: removed")
                else:
                    lines.append(f"      {k}: {old if old not in (None, '') else '(empty)'}  ->  "
                                 f"{new if new not in (None, '') else '(removed)'}")
        dlg = QDialog(self)
        dlg.setWindowTitle("Tag changes")
        dlg.resize(1000, 600)
        lay = QVBoxLayout(dlg)
        txt = QPlainTextEdit("\n".join(lines))
        txt.setReadOnly(True)
        lay.addWidget(txt)
        lay.addWidget(button("Close", slot=dlg.accept))
        dlg.exec()

    def undo_tags(self) -> None:
        b = self._current_tags()
        if not b:
            return
        if QMessageBox.question(self, "Undo tag changes?",
                                f"Put back the tags (and album art) these {b['count']:,} songs had before this change?"
                                ) != QMessageBox.Yes:
            return
        if not self.ctx.begin("Undoing tag changes"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        lib = self.ctx.lib
        self.tundo_btn.setEnabled(False)
        self.runner.start(lambda p, s: undo_tag_batch(lib, b["id"]), None, self._tags_done, self._failed)

    def _tags_done(self, res) -> None:
        self.ctx.end("Undoing tag changes")
        msg = f"Tags put back on {res.changed:,} songs."
        if res.failed:
            msg += f" {res.failed} couldn't be changed:\n" + "\n".join(f"  {os.path.basename(p)}: {e}" for p, e in res.errors[:8])
        QMessageBox.information(self, "Undo finished", msg)
        self.ctx.invalidate()

    def _failed(self, err: str) -> None:
        self.ctx.end("Undoing a batch")
        self.ctx.end("Undoing genres")
        self.ctx.end("Undoing tag changes")
        self.progress.hide()
        QMessageBox.warning(self, "Something went wrong", err)
