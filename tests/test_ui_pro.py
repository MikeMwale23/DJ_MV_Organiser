"""Drive the new pro DJ pages in the real window offscreen: Track Info, Harmonic Mixing, Album Art,
Tag Doctor, Smart Crates, and undoing tag changes from History."""

import pytest

pytest.importorskip("PySide6.QtCharts")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from test_ui_smoke import qapp, wait_idle  # noqa: E402,F401


def t_has_art(t):
    return bool(t.get("has_art"))


def _png(path, w=1600, h=900):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor(200, 40, 90))
    assert img.save(str(path), "PNG")
    return str(path)


def test_pro_pages(qapp, scanned, tmp_path, monkeypatch):  # noqa: F811
    root, paths, lib = scanned
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: messages.append(a[2] if len(a) > 2 else ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: messages.append("WARN " + (a[2] if len(a) > 2 else "")))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)

    from djmv.settings import Settings
    from djmv.tags import read_art
    from djmv.ui.context import AppContext
    from djmv.ui.main_window import MainWindow

    exports = tmp_path / "Exports"
    s = Settings(library_folders=[root], first_run_done=True, dj_apps_enabled=["virtualdj"],
                 exports_dir=str(exports), art_online_ok=False)
    s.save()
    ctx = AppContext(lib, s)
    win = MainWindow(ctx)
    win.show()
    qapp.processEvents()

    # Heat scan in-process so every song has a BPM and key
    import djmv.analyzer as an
    real = an.run_analysis
    monkeypatch.setattr("djmv.ui.pages.heat.run_analysis", lambda *a, **k: real(*a, **{**k, "use_processes": False}))
    win.go("heat")
    win.pages["heat"].start(False)
    wait_idle(ctx, qapp, 180)
    tracks = ctx.tracks()
    assert all(t.get("key_camelot") for t in tracks if not t["path"].endswith(".ogg") or t.get("bpm"))

    # ---------------------------------------------------------------- Track Info
    seed = next(t for t in tracks if t.get("bpm") and t.get("key_camelot"))
    win.open_track_info(seed["id"])
    qapp.processEvents()
    ti = win.pages["trackinfo"]
    assert win.stack.currentWidget() is ti
    assert ti.track["id"] == seed["id"]
    assert seed["key_camelot"] in ti.key_used.text()
    bpm0 = seed["bpm"]
    ti._bpm_scale(2.0) if bpm0 * 2 <= 300 else ti._bpm_scale(0.5)
    qapp.processEvents()
    t1 = next(t for t in ctx.tracks() if t["id"] == seed["id"])
    assert t1["bpm_override"] and abs(t1["bpm"] - bpm0) > 1
    ti._bpm_reset()
    qapp.processEvents()
    assert next(t for t in ctx.tracks() if t["id"] == seed["id"])["bpm"] == pytest.approx(bpm0)
    ti.key_pick.setCurrentIndex(ti.key_pick.findData("5A"))
    ti.key_pick.activated.emit(ti.key_pick.currentIndex())
    qapp.processEvents()
    assert next(t for t in ctx.tracks() if t["id"] == seed["id"])["key_camelot"] == "5A"
    ti._key_reset()
    qapp.processEvents()
    assert next(t for t in ctx.tracks() if t["id"] == seed["id"])["key_camelot"] == seed["key_camelot"]
    ti.draw_wave()
    for _ in range(500):
        qapp.processEvents()
        if not ti.wave_runner.busy:
            break
        import time
        time.sleep(0.02)

    # ---------------------------------------------------------------- Harmonic
    win.open_harmonic(seed["id"])
    qapp.processEvents()
    hp = win.pages["harmonic"]
    assert win.stack.currentWidget() is hp
    assert hp.seed and hp.seed["id"] == seed["id"]
    hp.tol.setValue(100.0)          # wide tolerance so the tiny library gives matches
    for cb in hp.rule_boxes.values() if hasattr(hp, "rule_boxes") else []:
        cb.setChecked(True)
    hp.update_matches()
    assert hp.table.rowCount() >= 1
    hp.table.selectRow(0)
    hp._add_selected()
    assert hp.chain_list.count() >= 2   # the seed plus the added song
    out = tmp_path / "set.m3u8"
    monkeypatch.setattr("djmv.ui.pages.harmonic.QFileDialog.getSaveFileName", lambda *a, **k: (str(out), ""))
    hp._save_chain()
    assert out.exists() and out.read_text(encoding="utf-8-sig").startswith("#EXTM3U")
    hp._key_clicked("8A")
    qapp.processEvents()

    # ---------------------------------------------------------------- Album Art
    mp3 = next(t for t in ctx.tracks() if t["path"].endswith("techno_banger.mp3"))
    assert not t_has_art(mp3)
    win.open_album_art(mp3["id"])
    qapp.processEvents()
    ap = win.pages["albumart"]
    assert ap.album is not None and mp3["id"] in ap.album.track_ids
    png = _png(tmp_path / "cover.png")
    monkeypatch.setattr("djmv.ui.pages.albumart.QFileDialog.getOpenFileName", lambda *a, **k: (png, ""))
    ap.choose_file()
    assert ap.cand_list.currentRow() == 0 and ap.cands[0].source == "file"
    ap.only_missing.setChecked(False)
    ap.apply(False)
    wait_idle(ctx, qapp)
    art = read_art(mp3["path"])
    assert art and (art[:3] == b"\xff\xd8\xff" or art[:8] == b"\x89PNG\r\n\x1a\n")
    assert next(t for t in ctx.tracks() if t["id"] == mp3["id"])["has_art"]
    # online lookup is refused without permission (and never touches the network in tests)
    monkeypatch.setattr("djmv.ui.pages.albumart.confirm_online", lambda page: False)
    ap.find_online()
    assert not ap.net_runner.busy

    # ---------------------------------------------------------------- Tag Doctor
    win.go("tagdoctor")
    td = win.pages["tagdoctor"]
    for i in range(td.check_list.count()):
        td.check_list.item(i).setCheckState(Qt.Checked)
    td.run_checks()
    assert td.issues, "the sample library has untagged songs"
    td.fix()
    wait_idle(ctx, qapp)
    no_tags = next(t for t in ctx.tracks() if t["path"].endswith("no_tags.mp3"))
    assert no_tags.get("title"), "Tag Doctor should fill the title from the file name"
    td.wa_over.setChecked(True)
    td.write_analysis()
    wait_idle(ctx, qapp)
    td.show_bulk([no_tags["id"]])
    qapp.processEvents()
    assert td.tabs.currentIndex() == 1

    # ---------------------------------------------------------------- Smart Crates
    win.go("crates")
    cp = win.pages["crates"]
    cp.new_crate()
    cp.name.setText("Everything")
    cp.preview()
    assert len(cp._songs) == len([t for t in ctx.tracks() if not t.get("missing")])
    cp.save_crate()
    assert any(c["name"] == "Everything" for c in ctx.lib.crates())
    for k, cb in cp.app_boxes.items():
        cb.setChecked(k in ("virtualdj", "rekordbox", "traktor"))
    cp.mix_order.setChecked(True)
    cp.export_all()
    made = [p for p in exports.rglob("*") if p.is_file()]
    assert any(p.suffix == ".xml" for p in made) and any(p.suffix == ".nml" for p in made), made
    assert any("Crates exported" in m or "Exported" in m for m in messages)
    cp.crate_list.setCurrentRow(0)
    cp.delete_crate()
    assert not ctx.lib.crates()

    # ---------------------------------------------------------------- History: undo the album art
    win.go("history")
    hist = win.pages["history"]
    hist.refresh()
    assert hist.tagb.rowCount() >= 3
    row = next(r for r, b in enumerate(hist._tags) if b["description"].startswith("Album art"))
    hist.tagb.selectRow(row)
    qapp.processEvents()
    assert hist.tundo_btn.isEnabled()
    hist.undo_tags()
    wait_idle(ctx, qapp)
    assert not read_art(mp3["path"])
    assert not [m for m in messages if m.startswith("WARN")], messages

    win.close()
    qapp.processEvents()
