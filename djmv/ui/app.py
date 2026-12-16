"""Start the desktop app."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys

from .. import APP_NAME, __version__
from ..paths import app_data_dir, logs_dir


def setup_logging() -> None:
    handler = logging.handlers.RotatingFileHandler(logs_dir() / "djmv.log", maxBytes=2_000_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger(__name__).info("%s %s starting", APP_NAME, __version__)


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtCore import QLockFile
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from ..db import Library
    from ..organiser.executor import recover_interrupted
    from ..settings import Settings
    from . import theme
    from .context import AppContext
    from .main_window import MainWindow, resource_path

    setup_logging()
    if sys.platform.startswith("win"):
        try:  # own taskbar icon instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DJMV.Organiser")
        except Exception:
            pass
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.QSS)
    icon = resource_path("assets", "icon.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))

    lock = QLockFile(str(app_data_dir() / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} is already open.")
        return 0

    lib = Library()
    fixed = recover_interrupted(lib)
    from ..tagedit import recover_interrupted_tag_edits
    recover_interrupted_tag_edits(lib)
    settings = Settings.load()
    ctx = AppContext(lib, settings)
    win = MainWindow(ctx)
    win.show()
    if fixed:
        ctx.status.emit(f"Recovered an interrupted batch ({fixed} moves). See History.")
    if not settings.first_run_done:
        win.show_welcome()
    code = app.exec()
    lib.close()
    lock.unlock()
    return code
