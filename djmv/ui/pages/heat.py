"""Heat scan: work out BPM, key and a green / amber / red heat level for every song."""
from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QMessageBox, QProgressBar, QSpinBox,
)

from ...analyzer import run_analysis
from ..widgets import Chart, Page, StatCard, button, card_row, label
from ..workers import JobRunner
from .. import theme


class HeatPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Heat Scan", "Listens to each song once (in the background) to find its BPM, key, energy and "
                         "danceability, then gives it a heat level. Results stay inside this app; your music files "
                         "are only read, never changed.", scroll=True)
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.only_ids: list[int] | None = None

        self.c_red = StatCard("Red: floor fillers", colour=theme.RED)
        self.c_amber = StatCard("Amber: building", colour=theme.AMBER)
        self.c_green = StatCard("Green: warm-up and chill", colour=theme.GREEN)
        self.c_todo = StatCard("Not scanned yet")
        self.body.addLayout(card_row([self.c_red, self.c_amber, self.c_green, self.c_todo]))

        self.body.addWidget(label(
            "Heat combines energy (loudness, bass, how busy the drums are) with danceability (how steady and "
            "clear the beat is, and whether the tempo suits dancing). It's scored 0 to 100, then turned into a colour "
            "using the limits below. Scanning about 1,000 songs takes a few minutes on a typical laptop; "
            "you can stop at any time and carry on later.", "Hint", wrap=True))

        row = QHBoxLayout()
        self.start_btn = button("Scan songs not yet scanned", "Primary", lambda: self.start(False))
        self.all_btn = button("Rescan everything", slot=lambda: self.start(True),
                              tip="Scan every song again, for example after changing the analysis length")
        self.stop_btn = button("Stop", slot=self.runner.stop)
        self.stop_btn.setEnabled(False)
        row.addWidget(self.start_btn)
        row.addWidget(self.all_btn)
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        self.body.addLayout(row)
        self.progress = QProgressBar()
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.note = label("", "Muted", wrap=True)
        self.body.addWidget(self.note)

        charts = QHBoxLayout()
        self.pie = Chart(260)
        self.dist = Chart(260)
        charts.addWidget(self.pie, 1)
        charts.addWidget(self.dist, 2)
        self.body.addLayout(charts)

        s = ctx.settings
        g = QGroupBox("Heat limits")
        f = QFormLayout(g)
        self.mode = QComboBox()
        self.mode.addItem("Fixed limits (same scale for everyone)", "absolute")
        self.mode.addItem("Relative to this library (top share is red)", "relative")
        self.mode.setCurrentIndex(0 if s.heat_mode == "absolute" else 1)
        f.addRow("How colours are given", self.mode)
        self.amber = QSpinBox()
        self.amber.setRange(1, 99)
        self.amber.setValue(s.heat_amber_from)
        self.red = QSpinBox()
        self.red.setRange(2, 100)
        self.red.setValue(s.heat_red_from)
        f.addRow("Amber from heat", self.amber)
        f.addRow("Red from heat", self.red)
        self.red_share = QSpinBox()
        self.red_share.setRange(1, 90)
        self.red_share.setSuffix("% of songs")
        self.red_share.setValue(s.relative_red_share)
        self.green_share = QSpinBox()
        self.green_share.setRange(1, 90)
        self.green_share.setSuffix("% of songs")
        self.green_share.setValue(s.relative_green_share)
        f.addRow("Relative: hottest share that is red", self.red_share)
        f.addRow("Relative: coolest share that is green", self.green_share)
        f.addRow(button("Apply limits", slot=self._save_limits))
        self.body.addWidget(g)

        a = QGroupBox("Scan settings")
        af = QFormLayout(a)
        self.workers = QSpinBox()
        self.workers.setRange(0, max(1, os.cpu_count() or 1))
        self.workers.setSpecialValueText("Automatic")
        self.workers.setValue(s.analysis_workers)
        af.addRow("Songs scanned at once", self.workers)
        self.seconds = QSpinBox()
        self.seconds.setRange(30, 300)
        self.seconds.setSuffix(" seconds from the middle of each song")
        self.seconds.setValue(s.analysis_seconds)
        af.addRow("Listen to", self.seconds)
        self.bpm_lo = QSpinBox()
        self.bpm_lo.setRange(50, 120)
        self.bpm_lo.setValue(int(s.bpm_min))
        self.bpm_hi = QSpinBox()
        self.bpm_hi.setRange(100, 220)
        self.bpm_hi.setValue(int(s.bpm_max))
        af.addRow("Lowest BPM to report", self.bpm_lo)
        af.addRow("Highest BPM to report", self.bpm_hi)
        self.body.addWidget(a)

        ctx.library_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        tracks = self.ctx.tracks()
        counts = {"red": 0, "amber": 0, "green": 0, None: 0}
        for t in tracks:
            counts[t.get("heat")] = counts.get(t.get("heat"), 0) + 1
        self.c_red.set(f"{counts['red']:,}")
        self.c_amber.set(f"{counts['amber']:,}")
        self.c_green.set(f"{counts['green']:,}")
        self.c_todo.set(f"{counts[None]:,}")
        self.pie.pie("Heat across the library", [("Red", counts["red"]), ("Amber", counts["amber"]),
                                                  ("Green", counts["green"]), ("Not scanned", counts[None])],
                     [theme.RED, theme.AMBER, theme.GREEN, theme.MUTED])
        bins = [0] * 20
        for t in tracks:
            h = t.get("heat_score")
            if h is not None:
                bins[min(19, int(h // 5))] += 1
        self.dist.bars("Heat scores (0 to 100)", [(f"{i * 5}", v) for i, v in enumerate(bins)] if any(bins) else [],
                       theme.ACCENT)

    def _save_limits(self) -> None:
        s = self.ctx.settings
        if self.red.value() <= self.amber.value():
            QMessageBox.information(self, "Check the limits", "Red has to start above amber.")
            return
        s.heat_mode = self.mode.currentData()
        s.heat_amber_from, s.heat_red_from = self.amber.value(), self.red.value()
        s.relative_red_share, s.relative_green_share = self.red_share.value(), self.green_share.value()
        self.ctx.save_settings()
        self.ctx.status.emit("Heat limits updated.")

    def scan_ids(self, ids: list[int]) -> None:
        self.only_ids = ids
        self.start(True)

    def start(self, force: bool) -> None:
        s = self.ctx.settings
        s.analysis_workers, s.analysis_seconds = self.workers.value(), self.seconds.value()
        s.bpm_min, s.bpm_max = float(self.bpm_lo.value()), float(self.bpm_hi.value())
        s.save()
        if force and self.only_ids is None and QMessageBox.question(
                self, "Rescan everything?", "Scan every song again? Songs already scanned will be redone.") != QMessageBox.Yes:
            return
        if not self.ctx.begin("Heat scan"):
            QMessageBox.information(self, "Please wait", f"Something else is running: {self.ctx.busy_text()}.")
            self.only_ids = None
            return
        lib, ids = self.ctx.lib, self.only_ids
        self.only_ids = None
        for b in (self.start_btn, self.all_btn):
            b.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress.show()
        self.progress.setRange(0, 0)
        self.note.setText("Starting...")
        self._last_refresh = 0

        def work(progress, stop):
            return run_analysis(lib, s, track_ids=ids, force=force, progress=progress, should_stop=stop)

        self.runner.start(work, self._progress, self._done, self._failed)

    def _progress(self, args) -> None:
        done, total, failed, rate = args
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        left = (total - done) / rate if rate > 0 else 0
        eta = f", about {left:.0f} minutes left" if left >= 1 else (", almost done" if done else "")
        self.note.setText(f"Scanned {done:,} of {total:,} ({rate:.0f} songs a minute{eta})."
                          + (f" {failed} couldn't be read." if failed else ""))
        if done - self._last_refresh >= 500:  # show results as they come in
            self._last_refresh = done
            self.ctx.invalidate()

    def _finish(self) -> None:
        self.ctx.end("Heat scan")
        for b in (self.start_btn, self.all_btn):
            b.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress.hide()

    def _done(self, run) -> None:
        self._finish()
        if run.total == 0:
            msg = "Every song has already been scanned."
        else:
            msg = (f"{'Stopped' if run.stopped else 'Finished'}: {run.done:,} of {run.total:,} songs scanned in "
                   f"{run.seconds / 60:.1f} minutes.")
            if run.failed:
                msg += f" {run.failed:,} couldn't be decoded (damaged or protected files)."
        self.note.setText(msg)
        self.ctx.status.emit(msg)
        self.ctx.invalidate()

    def _failed(self, err: str) -> None:
        self._finish()
        QMessageBox.warning(self, "Heat scan stopped", err)
