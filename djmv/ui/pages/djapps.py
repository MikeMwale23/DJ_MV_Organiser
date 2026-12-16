"""DJ Apps: choose which DJ software is used, find its library, and import play history."""
from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QMessageBox, QProgressBar, QVBoxLayout,
)

from ...djapps import APPS, app_files, import_history, running_apps
from ..widgets import Page, button, label
from ..workers import JobRunner
from .. import theme

SUPPORT = {"full": "Full", "partial": "Partial", "none": "Not possible"}
ORDER = ["virtualdj", "serato", "rekordbox", "traktor", "engine", "djuced"]


class AppCard(QFrame):
    def __init__(self, page, app):
        super().__init__()
        self.setObjectName("Card")
        self.page, self.app = page, app
        lay = QGridLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.enabled = QCheckBox(app.name)
        self.enabled.setStyleSheet("font-size: 12pt; font-weight: 600;")
        self.enabled.setChecked(app.id in page.ctx.settings.dj_apps_enabled)
        self.enabled.toggled.connect(page._save)
        lay.addWidget(self.enabled, 0, 0)
        lay.addWidget(self._pill("Play history", app.history_support), 0, 1)
        lay.addWidget(self._pill("Path updates after moves", app.path_support), 0, 2)
        lay.setColumnStretch(3, 1)
        lay.addWidget(label(app.notes, "Muted", wrap=True), 1, 0, 1, 4)
        self.found = label("", wrap=True)
        lay.addWidget(self.found, 2, 0, 1, 3)
        row = QHBoxLayout()
        row.addWidget(button("Choose location...", slot=self._choose))
        row.addWidget(button("Use default", slot=self._reset))
        lay.addLayout(row, 2, 3)
        self.update_found()

    @staticmethod
    def _pill(caption: str, level: str):
        colour = {"full": theme.GREEN, "partial": theme.AMBER, "none": theme.MUTED}[level]
        lab = label(f"{caption}: {SUPPORT[level]}")
        lab.setStyleSheet(f"color: {colour}; border: 1px solid {colour}; border-radius: 10px; padding: 2px 10px;")
        return lab

    def update_found(self) -> None:
        files = app_files(self.app, self.page.ctx.settings)
        override = self.page.ctx.settings.dj_app_paths.get(self.app.id)
        if files:
            shown = "\n".join(files[:4]) + (f"\n...and {len(files) - 4} more" if len(files) > 4 else "")
            self.found.setText(f"Found:\n{shown}")
            self.found.setStyleSheet(f"color: {theme.TEXT_2};")
        else:
            where = f" at {override}" if override else ""
            self.found.setText(f"Library not found{where}. If {self.app.name} is installed, click Choose location.")
            self.found.setStyleSheet(f"color: {theme.MUTED};")

    def _choose(self) -> None:
        if self.app.id in ("engine", "djuced", "rekordbox"):
            path, _ = QFileDialog.getOpenFileName(self, f"Find the {self.app.name} library file")
        else:
            path = QFileDialog.getExistingDirectory(self, f"Find the {self.app.name} folder")
        if path:
            self.page.ctx.settings.dj_app_paths[self.app.id] = os.path.normpath(path)
            self.page.ctx.settings.save()
            self.update_found()

    def _reset(self) -> None:
        self.page.ctx.settings.dj_app_paths.pop(self.app.id, None)
        self.page.ctx.settings.save()
        self.update_found()


class DJAppsPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("DJ Apps", "Tick the DJ software you use (more than one is fine). The app reads play history "
                         "from them, and after songs are moved it updates their libraries so cue points, loops, "
                         "beatgrids and history follow the songs. A backup is made before any change.", scroll=True)
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.cards: list[AppCard] = []
        for app_id in ORDER:
            card = AppCard(self, APPS[app_id])
            self.cards.append(card)
            self.body.addWidget(card)
        opts = QVBoxLayout()
        self.o_after = QCheckBox("Update the ticked DJ apps automatically after each organise batch")
        self.o_after.setChecked(ctx.settings.update_dj_libraries_after_moves)
        self.o_lists = QCheckBox("Also update playlists and crates that point to moved songs")
        self.o_lists.setChecked(ctx.settings.update_dj_playlists)
        for cb in (self.o_after, self.o_lists):
            cb.toggled.connect(self._save)
            opts.addWidget(cb)
        self.body.addLayout(opts)
        row = QHBoxLayout()
        self.import_btn = button("Import play history", "Primary", self.import_history,
                                 "Read play counts and last played dates from the ticked apps")
        row.addWidget(self.import_btn)
        row.addWidget(button("Look for libraries again", slot=self._refind))
        row.addStretch(1)
        self.body.addLayout(row)
        self.progress = QProgressBar()
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.result = label("", "Hint", wrap=True)
        self.result.hide()
        self.body.addWidget(self.result)
        self.body.addStretch(1)

    def _save(self, *a) -> None:
        s = self.ctx.settings
        s.dj_apps_enabled = [c.app.id for c in self.cards if c.enabled.isChecked()]
        s.update_dj_libraries_after_moves = self.o_after.isChecked()
        s.update_dj_playlists = self.o_lists.isChecked()
        s.save()

    def _refind(self) -> None:
        for c in self.cards:
            c.update_found()

    def on_show(self) -> None:
        self._refind()

    def import_history(self) -> None:
        self._save()
        if not self.ctx.settings.dj_apps_enabled:
            QMessageBox.information(self, "Tick a DJ app", "Tick at least one DJ app first.")
            return
        if not self.ctx.begin("Importing play history"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            return
        lib, s = self.ctx.lib, self.ctx.settings
        self.import_btn.setEnabled(False)
        self.progress.show()
        self.progress.setRange(0, 0)
        self.runner.start(lambda p, stop: import_history(lib, s), None, self._done, self._failed)

    def _done(self, summary) -> None:
        self.ctx.end("Importing play history")
        self.import_btn.setEnabled(True)
        self.progress.hide()
        self.result.setText(summary.text())
        self.result.show()
        self.ctx.status.emit("Play history imported.")
        self.ctx.invalidate()

    def _failed(self, err: str) -> None:
        self.ctx.end("Importing play history")
        self.import_btn.setEnabled(True)
        self.progress.hide()
        QMessageBox.warning(self, "Couldn't import history", err)

    def running_warning(self) -> str:
        r = running_apps(self.ctx.settings)
        return f"{', '.join(r)} is open." if r else ""
