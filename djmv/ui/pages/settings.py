"""Settings, where the app keeps its data, and About."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLineEdit, QMessageBox, QSpinBox,
)

from ... import APP_NAME, __version__
from ...paths import app_data_dir, backups_dir, logs_dir
from ..widgets import Page, button, label


def open_folder(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class SettingsPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Settings", "General preferences. Organiser, heat and DJ app options live on their own pages.",
                         scroll=True)
        self.ctx, self.nav = ctx, nav
        s = ctx.settings
        g = QGroupBox("General")
        f = QFormLayout(g)
        self.unknown = QLineEdit(s.unknown_label)
        f.addRow("Word used for missing tags (folder names)", self.unknown)
        self.prefer_tag = QCheckBox("Trust the BPM already in a song's tags when it has one")
        self.prefer_tag.setChecked(s.prefer_tag_bpm)
        self.prefer_tag.setToolTip("Turn off to always use the BPM the heat scan detects")
        f.addRow(self.prefer_tag)
        self.batch = QSpinBox()
        self.batch.setRange(10, 100000)
        self.batch.setSingleStep(100)
        self.batch.setValue(s.batch_size)
        f.addRow("Default songs per organise batch", self.batch)
        self.key_style = QComboBox()
        for v, t in (("musical", "Musical, like Am or F#m (works in every DJ app)"), ("camelot", "Camelot, like 8A"),
                     ("openkey", "Open Key, like 1m (Traktor style)")):
            self.key_style.addItem(t, v)
        self.key_style.setCurrentIndex(max(0, self.key_style.findData(s.key_tag_style)))
        f.addRow("How keys are written into tags", self.key_style)
        self.art_size = QSpinBox()
        self.art_size.setRange(300, 3000)
        self.art_size.setSingleStep(100)
        self.art_size.setSuffix(" pixels")
        self.art_size.setValue(s.art_max_size)
        self.art_size.setToolTip("Bigger covers are shrunk to this size before they go into a song (1000 suits DJ apps)")
        f.addRow("Largest album art size", self.art_size)
        self.art_online = QCheckBox("Allow album art lookup online (MusicBrainz and the Cover Art Archive)")
        self.art_online.setChecked(s.art_online_ok)
        self.art_online.setToolTip("Only the artist and album names are sent, and only when you click a lookup button")
        f.addRow(self.art_online)
        er = QHBoxLayout()
        self.exports = QLineEdit(s.exports_dir)
        self.exports.setPlaceholderText("Documents\\DJ MV Organiser Exports")
        er.addWidget(self.exports, 1)
        er.addWidget(button("Choose...", slot=self._choose_exports))
        f.addRow("Folder for exported playlists", er)
        f.addRow(button("Save", "Primary", self._save))
        self.body.addWidget(g)

        d = QGroupBox("Where the app keeps its data")
        dl = QFormLayout(d)
        dl.addRow(label(f"Library database and settings: {app_data_dir()}", wrap=True))
        dl.addRow(label(f"Backups of DJ software libraries: {backups_dir()}", wrap=True))
        dl.addRow(label(f"Log files: {logs_dir()}", wrap=True))
        row = QHBoxLayout()
        row.addWidget(button("Open data folder", slot=lambda: open_folder(app_data_dir())))
        row.addWidget(button("Open DJ backups", slot=lambda: open_folder(backups_dir())))
        row.addWidget(button("Open logs", slot=lambda: open_folder(logs_dir())))
        row.addStretch(1)
        dl.addRow(row)
        row2 = QHBoxLayout()
        row2.addWidget(button("Forget songs that are no longer on disk", slot=self._forget_missing))
        row2.addWidget(button("Show the welcome steps again", slot=self.nav.show_welcome))
        row2.addStretch(1)
        dl.addRow(row2)
        self.body.addWidget(d)

        a = QGroupBox("About")
        al = QFormLayout(a)
        al.addRow(label(f"{APP_NAME} {__version__}", "Section"))
        al.addRow(label("Organises a DJ's music folders by genre, decade, artist, album and more, scores every song "
                        "green, amber or red for danceability, finds each song's key for harmonic mixing, fixes tags and "
                        "album art, and keeps VirtualDJ and other DJ software in step. It never deletes music files and "
                        "only goes online when you ask it to look up album art.", wrap=True))
        al.addRow(button("Open the user guide", slot=self.nav.open_guide))
        self.body.addWidget(a)
        self.body.addStretch(1)

    def _save(self) -> None:
        s = self.ctx.settings
        s.unknown_label = self.unknown.text().strip() or "Unknown"
        s.prefer_tag_bpm = self.prefer_tag.isChecked()
        s.batch_size = self.batch.value()
        s.key_tag_style = self.key_style.currentData()
        s.art_max_size = self.art_size.value()
        s.art_online_ok = self.art_online.isChecked()
        s.exports_dir = self.exports.text().strip()
        self.ctx.save_settings()
        self.ctx.status.emit("Settings saved.")

    def _choose_exports(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose a folder for exported playlists")
        if d:
            self.exports.setText(os.path.normpath(d))

    def _forget_missing(self) -> None:
        n = self.ctx.lib.scalar("SELECT COUNT(*) FROM tracks WHERE missing=1") or 0
        if not n:
            QMessageBox.information(self, "Nothing to forget", "Every song in the library is still on disk.")
            return
        if QMessageBox.question(self, "Forget missing songs?",
                                f"Remove {n:,} songs that are no longer on disk from this app's library? "
                                "This only affects the app's list. No files are touched.") == QMessageBox.Yes:
            self.ctx.lib.remove_missing()
            self.ctx.invalidate()
