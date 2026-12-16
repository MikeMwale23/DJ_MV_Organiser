"""Main window: sidebar navigation, the pages, and the status bar."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QHBoxLayout, QMainWindow, QMessageBox, QPushButton, QScrollArea, QStackedWidget,
    QTextBrowser, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from .pages.albumart import AlbumArtPage
from .pages.analytics import AnalyticsPage
from .pages.crates import CratesPage
from .pages.djapps import DJAppsPage
from .pages.genres import GenrePage
from .pages.harmonic import HarmonicPage
from .pages.heat import HeatPage
from .pages.history import HistoryPage
from .pages.library import LibraryPage
from .pages.organise import OrganisePage
from .pages.setbuilder import SetBuilderPage
from .pages.settings import SettingsPage
from .pages.tagdoctor import TagDoctorPage
from .pages.trackinfo import TrackInfoPage
from .welcome import WelcomeDialog
from .widgets import button, label

# (key, text, page class); a None class starts a new section in the sidebar
NAV = [
    ("", "Library", None),
    ("library", "Library", LibraryPage),
    ("trackinfo", "Track Info", TrackInfoPage),
    ("albumart", "Album Art", AlbumArtPage),
    ("tagdoctor", "Tag Doctor", TagDoctorPage),
    ("genres", "Genre Tagger", GenrePage),
    ("", "Organise", None),
    ("organise", "Organise", OrganisePage),
    ("history", "History and Undo", HistoryPage),
    ("", "Analyse", None),
    ("heat", "Heat Scan", HeatPage),
    ("harmonic", "Harmonic Mixing", HarmonicPage),
    ("analytics", "Analytics", AnalyticsPage),
    ("", "Play", None),
    ("sets", "Set Builder", SetBuilderPage),
    ("crates", "Smart Crates", CratesPage),
    ("", "Setup", None),
    ("djapps", "DJ Apps", DJAppsPage),
    ("settings", "Settings", SettingsPage),
]


def resource_path(*parts: str) -> str:
    """Files bundled with the app (works from source and from the installed program)."""
    base = getattr(sys, "_MEIPASS", None) or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.path.join(base, *parts)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1400, 880)
        self.setMinimumSize(1050, 680)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 12)
        sl.setSpacing(2)
        sl.addWidget(label("DJ MV Organiser", "Brand"))
        sl.addWidget(label("Music library tools for DJs", "BrandSub"))
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        nav_box = QWidget()
        nl = QVBoxLayout(nav_box)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(1)
        for key, text, cls in NAV:
            if cls is None:
                nl.addWidget(label(text.upper(), "NavSection"))
                continue
            page = cls(ctx, self)
            self.pages[key] = page
            self.stack.addWidget(page)
            b = QPushButton(text)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self.go(k))
            group.addButton(b)
            self.nav_buttons[key] = b
            nl.addWidget(b)
        nl.addStretch(1)
        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setFrameShape(QFrame.NoFrame)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_scroll.setWidget(nav_box)
        nav_scroll.setObjectName("NavScroll")
        sl.addWidget(nav_scroll, 1)
        sl.addWidget(button("User guide", slot=self.open_guide))
        root.addWidget(side)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Ready. Music files are never deleted; every move can be undone.")
        ctx.status.connect(lambda m: self.statusBar().showMessage(m, 15000))

        if ctx.settings.window_geometry:
            try:
                self.restoreGeometry(QByteArray.fromBase64(ctx.settings.window_geometry.encode()))
            except Exception:
                pass
        self.go("library")

    # ---------------------------------------------------------------- navigation
    def go(self, key: str) -> None:
        self.nav_buttons[key].setChecked(True)
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        page.on_show()

    def open_genre_tagger(self, ids: list[int]) -> None:
        self.go("genres")
        self.pages["genres"].show_ids(ids)

    def open_heat_scan(self, ids: list[int]) -> None:
        self.go("heat")
        self.pages["heat"].scan_ids(ids)

    def open_set_builder(self, track_id: int) -> None:
        self.go("sets")
        self.pages["sets"].set_seed(track_id)
        self.pages["sets"].suggest()

    def open_track_info(self, track_id: int) -> None:
        self.go("trackinfo")
        self.pages["trackinfo"].show_track(track_id)

    def open_harmonic(self, track_id: int) -> None:
        self.go("harmonic")
        self.pages["harmonic"].set_seed_id(track_id)

    def open_album_art(self, track_id: int) -> None:
        self.go("albumart")
        self.pages["albumart"].show_track_album(track_id)

    def open_tag_editor(self, ids: list[int]) -> None:
        self.go("tagdoctor")
        self.pages["tagdoctor"].show_bulk(ids)

    def show_welcome(self) -> None:
        dlg = WelcomeDialog(self.ctx, self)
        if dlg.exec() == QDialog.Accepted:
            lib_page = self.pages["library"]
            lib_page.folders.list.clear()
            lib_page.folders.list.addItems(self.ctx.settings.library_folders)
            self.go("library")
            if self.ctx.settings.library_folders:
                lib_page.scan()

    def open_guide(self) -> None:
        path = resource_path("docs", "USER_GUIDE.md")
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{APP_NAME} user guide")
        dlg.resize(900, 760)
        lay = QVBoxLayout(dlg)
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        try:
            with open(path, encoding="utf-8") as f:
                view.setMarkdown(f.read())
        except OSError:
            view.setPlainText("The user guide wasn't found next to the program. It is also in the docs folder on GitHub.")
        lay.addWidget(view)
        lay.addWidget(button("Close", slot=dlg.accept))
        dlg.exec()

    # ---------------------------------------------------------------- closing
    def closeEvent(self, event) -> None:
        if self.ctx.busy_reasons:
            if QMessageBox.question(
                self, "Still working",
                f"{self.ctx.busy_text()} is still running. Stop it safely and close?\n\n"
                "Songs already moved stay moved and are recorded in History.",
            ) != QMessageBox.Yes:
                event.ignore()
                return
        from .workers import JobRunner
        for page in self.pages.values():
            for runner in [v for v in vars(page).values() if isinstance(v, JobRunner)]:
                runner.stop()
                runner.wait(60000)
        self.ctx.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.ctx.settings.save()
        event.accept()
