"""Main window: sidebar navigation, the pages, and the status bar."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QHBoxLayout, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from .pages.analytics import AnalyticsPage
from .pages.djapps import DJAppsPage
from .pages.genres import GenrePage
from .pages.heat import HeatPage
from .pages.history import HistoryPage
from .pages.library import LibraryPage
from .pages.organise import OrganisePage
from .pages.setbuilder import SetBuilderPage
from .pages.settings import SettingsPage
from .welcome import WelcomeDialog
from .widgets import button, label

NAV = [
    ("library", "Library", LibraryPage),
    ("organise", "Organise", OrganisePage),
    ("genres", "Genre Tagger", GenrePage),
    ("heat", "Heat Scan", HeatPage),
    ("analytics", "Analytics", AnalyticsPage),
    ("sets", "Set Builder", SetBuilderPage),
    ("djapps", "DJ Apps", DJAppsPage),
    ("history", "History and Undo", HistoryPage),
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
        for key, text, cls in NAV:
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
            sl.addWidget(b)
        sl.addStretch(1)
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
        for page in self.pages.values():
            runner = getattr(page, "runner", None)
            if runner and runner.busy:
                runner.stop()
                runner.wait(60000)
        self.ctx.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.ctx.settings.save()
        event.accept()
