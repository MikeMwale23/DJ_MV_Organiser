"""First-run welcome: pick music folders and DJ software in two short steps."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QVBoxLayout

from .. import APP_NAME
from ..djapps import APPS
from .widgets import FolderList, button, label


class WelcomeDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(f"Welcome to {APP_NAME}")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(f"Welcome to {APP_NAME}", "PageTitle"))
        lay.addWidget(label("Two quick choices and you're ready. You can change both later.", "PageSub", wrap=True))
        lay.addWidget(label("1. Where is your music?", "Section"))
        self.folders = FolderList(ctx.settings.library_folders, add_text="Add music folder...")
        lay.addWidget(self.folders)
        lay.addWidget(label("2. Which DJ software do you use? Tick all that apply.", "Section"))
        self.boxes = {}
        grid = QHBoxLayout()
        for app_id in ("virtualdj", "serato", "rekordbox", "traktor", "engine", "djuced"):
            cb = QCheckBox(APPS[app_id].name)
            cb.setChecked(app_id in ctx.settings.dj_apps_enabled)
            self.boxes[app_id] = cb
            grid.addWidget(cb)
        lay.addLayout(grid)
        lay.addWidget(label("Nothing is moved or changed until you preview it and confirm. "
                            "The app never deletes music files.", "Hint", wrap=True))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Skip", slot=self.reject))
        row.addWidget(button("Save and scan my music", "Primary", self.accept))
        lay.addLayout(row)

    def accept(self) -> None:
        s = self.ctx.settings
        s.library_folders = self.folders.folders()
        s.dj_apps_enabled = [k for k, cb in self.boxes.items() if cb.isChecked()]
        s.first_run_done = True
        s.save()
        super().accept()

    def reject(self) -> None:
        self.ctx.settings.first_run_done = True
        self.ctx.settings.save()
        super().reject()
