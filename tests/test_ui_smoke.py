"""Drive the real window offscreen: every page opens, and organise -> undo works end to end."""
import os
import time

import pytest

pytest.importorskip("PySide6.QtCharts")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from test_djapps import make_vdj  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    from djmv.ui import theme
    theme.apply(app)
    yield app


def wait_idle(ctx, app, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if not ctx.busy_reasons:
            # let finished signals land
            for _ in range(20):
                app.processEvents()
                time.sleep(0.01)
            return
        time.sleep(0.02)
    raise AssertionError(f"Still busy: {ctx.busy_reasons}")


class AutoBox:
    """Stand-in for QMessageBox(self) dialogs: clicks the first (accept) button."""

    def __init__(self, *a, **k):
        self._buttons = []
        self._clicked = None

    def setIcon(self, *a): ...
    def setWindowTitle(self, *a): ...
    def setText(self, *a): ...
    def setInformativeText(self, *a): ...

    def addButton(self, text, role):
        b = object()
        self._buttons.append(b)
        return b

    def exec(self):
        self._clicked = self._buttons[0]

    def clickedButton(self):
        return self._clicked


def test_window_pages_and_organise_roundtrip(qapp, scanned, tmp_path, monkeypatch):
    root, paths, lib = scanned
    vdj_home = str(tmp_path / "VirtualDJ")
    db = make_vdj(vdj_home, paths)
    vdj_before = open(db, "rb").read()

    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: messages.append(a[2] if len(a) > 2 else ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: messages.append("WARN " + (a[2] if len(a) > 2 else "")))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)

    from djmv.settings import Settings
    from djmv.ui.context import AppContext
    from djmv.ui.main_window import MainWindow
    import djmv.ui.pages.organise as org_mod

    monkeypatch.setattr(org_mod, "QMessageBox", type("QMB", (AutoBox,), {
        "information": staticmethod(lambda *a, **k: messages.append(a[2])),
        "warning": staticmethod(lambda *a, **k: messages.append("WARN " + a[2])),
        "Question": 0, "AcceptRole": 0, "RejectRole": 1,
    }))

    s = Settings(library_folders=[root], first_run_done=True, dj_apps_enabled=["virtualdj"],
                 dj_app_paths={"virtualdj": vdj_home})
    s.save()
    ctx = AppContext(lib, s)
    win = MainWindow(ctx)
    win.show()
    qapp.processEvents()

    # Every page opens and draws
    for key in win.pages:
        win.go(key)
        qapp.processEvents()
    assert win.pages["library"].model.rowCount() == len(paths)

    # Import history from VirtualDJ
    win.go("djapps")
    win.pages["djapps"].import_history()
    wait_idle(ctx, qapp)
    assert "VirtualDJ" in win.pages["djapps"].result.text()
    assert sum(1 for t in ctx.tracks() if t.get("play_count")) == len(paths)

    # Heat scan in-process (process pools are covered by test_analysis)
    import djmv.analyzer as an
    real = an.run_analysis
    monkeypatch.setattr("djmv.ui.pages.heat.run_analysis", lambda *a, **k: real(*a, **{**k, "use_processes": False}))
    win.go("heat")
    win.pages["heat"].start(False)
    wait_idle(ctx, qapp, 120)
    assert all(t.get("heat") for t in ctx.tracks())

    # Analytics and set builder draw with real data
    win.go("analytics")
    qapp.processEvents()
    assert "songs" in win.pages["analytics"].insights.text()
    seed = next(t for t in ctx.tracks() if t.get("bpm"))
    win.open_set_builder(seed["id"])
    qapp.processEvents()

    # Library filter
    lp = win.pages["library"]
    lp.search.setText("warehouse")
    lp._apply_filter()
    assert lp.proxy.rowCount() == 1
    lp.search.setText("")
    lp._apply_filter()

    # Genre tagger: set a genre on the untagged song, then undo it from History
    untagged = next(t for t in ctx.tracks() if t["path"].endswith("no_tags.mp3"))
    win.open_genre_tagger([untagged["id"]])
    gp = win.pages["genres"]
    gp.genre.setCurrentText("Afro House")
    gp.apply()
    wait_idle(ctx, qapp)
    assert next(t for t in ctx.tracks() if t["id"] == untagged["id"])["genre"] == "Afro House"

    # Organise: preview, then move
    dest = str(tmp_path / "Organised")
    win.go("organise")
    op = win.pages["organise"]
    op.dest.setText(dest)
    op.preset.setCurrentIndex(op.preset.findText("Genre > Artist > Album"))
    assert op.current_levels() == ["genre", "artist", "album"]
    op.preview()
    for _ in range(300):
        qapp.processEvents()
        if op.batch:
            break
        time.sleep(0.02)
    assert len(op.batch) == len(paths)
    assert all(os.path.exists(p) for p in paths), "preview must not move anything"
    assert op.tree.topLevelItemCount() >= 4
    op.apply()
    wait_idle(ctx, qapp)
    assert not any(os.path.exists(p) for p in paths)
    assert os.path.exists(os.path.join(dest, "Afro House", "Unknown Artist", "Unknown Album", "no_tags.mp3"))
    assert os.path.exists(os.path.join(dest, "EDM", "Various Artists", "Club Hits 2020", "cover.jpg"))
    assert open(db, "rb").read() != vdj_before
    assert any("Moved 7 songs" in m for m in messages)

    # History: undo the batch -> files and VirtualDJ back as they were
    win.go("history")
    hp = win.pages["history"]
    hp.batches.selectRow(0)
    qapp.processEvents()
    assert hp.undo_btn.isEnabled()
    hp.undo()
    wait_idle(ctx, qapp)
    assert all(os.path.exists(p) for p in paths)
    assert open(db, "rb").read() == vdj_before
    assert ctx.lib.batches()[0]["status"] == "undone"

    # Undo the genre change too
    hp.genres.selectRow(0)
    qapp.processEvents()
    hp.undo_genre()
    wait_idle(ctx, qapp)
    assert not next(t for t in ctx.tracks() if t["id"] == untagged["id"])["genre"]
    assert not [m for m in messages if m.startswith("WARN")], messages

    win.close()
    qapp.processEvents()


def test_welcome_dialog_saves(qapp, data_dir):
    from djmv.db import Library
    from djmv.settings import Settings
    from djmv.ui.context import AppContext
    from djmv.ui.welcome import WelcomeDialog

    lib = Library()
    ctx = AppContext(lib, Settings())
    dlg = WelcomeDialog(ctx)
    dlg.folders.list.addItem("C:\\Music")
    dlg.boxes["serato"].setChecked(True)
    dlg.accept()
    s = Settings.load()
    assert s.first_run_done and s.library_folders == ["C:\\Music"] and set(s.dj_apps_enabled) == {"virtualdj", "serato"}
    lib.close()


def test_dialogs_use_the_dark_theme(qapp, data_dir):
    """Dialogs and tick boxes take their colours from the palette: they must be dark with light text,
    whatever the Windows colour scheme, or the theme's light text is unreadable on them."""
    from PySide6.QtGui import QPalette

    from djmv.db import Library
    from djmv.settings import Settings
    from djmv.ui.context import AppContext
    from djmv.ui.welcome import WelcomeDialog

    lib = Library()
    dlg = WelcomeDialog(AppContext(lib, Settings()))
    box = dlg.boxes["virtualdj"]
    for widget in (dlg, box):
        pal = widget.palette()
        for group in (QPalette.Active, QPalette.Inactive):
            assert pal.color(group, QPalette.Window).lightness() < 60
            assert pal.color(group, QPalette.Base).lightness() < 60
            assert pal.color(group, QPalette.WindowText).lightness() > 180
            assert pal.color(group, QPalette.Text).lightness() > 180
    msg = QMessageBox()
    assert msg.palette().color(QPalette.Window).lightness() < 60
    lib.close()
