"""Track Info: everything about one song, with BPM and key corrections and tag editing."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ...audio.keydetect import key_long, parse_key
from ...djapps import APPS
from ...harmonic import ALL_CODES, RULES, describe, neighbours
from ...model import HEAT_COLOURS, HEAT_LABELS
from ...tags import read_art
from ...paths import fs
from ..prowidgets import ImageView, TrackPicker, Waveform
from ..tagdialog import TagDialog, run_tag_edits
from ..widgets import Page, button, fmt_date, fmt_duration, label
from ..workers import JobRunner


def _pct(v) -> str:
    return f"{100 * v:.0f}" if v is not None else "-"


class TrackInfoPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Track Info", "Everything about one song: tags, file, tempo, key, loudness, heat and where "
                         "it has been played. Fix a wrong BPM or key here and the whole app uses your value.")
        self.ctx, self.nav = ctx, nav
        self.runner = JobRunner(self)
        self.wave_runner = JobRunner(self)
        self.track: dict | None = None

        split = QSplitter(Qt.Horizontal)
        self.picker = TrackPicker(ctx, "Search for a song to look at...")
        self.picker.chosen.connect(lambda t: self.show_track(t["id"]))
        self.picker.table.clicked.connect(lambda idx: self._pick_current())
        split.addWidget(self.picker)

        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(4, 0, 4, 0)
        hl.setSpacing(12)

        head = QHBoxLayout()
        self.art = ImageView(200)
        head.addWidget(self.art, 0, Qt.AlignTop)
        hv = QVBoxLayout()
        self.title = label("Choose a song on the left", "PageTitle", wrap=True)
        self.artist = label("", "Section", wrap=True)
        self.sub = label("", "Muted", wrap=True)
        self.heat_badge = label("")
        hv.addWidget(self.title)
        hv.addWidget(self.artist)
        hv.addWidget(self.sub)
        hv.addWidget(self.heat_badge)
        hv.addStretch(1)
        btns = QHBoxLayout()
        self.edit_btn = button("Edit tags...", "Primary", self.edit_tags)
        self.art_btn = button("Album art...", slot=lambda: self.track and self.nav.open_album_art(self.track["id"]))
        self.mix_btn = button("Find songs that mix with this", slot=lambda: self.track and self.nav.open_harmonic(self.track["id"]))
        self.reveal_btn = button("Show in File Explorer", slot=self._reveal)
        for b in (self.edit_btn, self.art_btn, self.mix_btn, self.reveal_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        hv.addLayout(btns)
        head.addLayout(hv, 1)
        hl.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        # Tempo
        g_bpm = QGroupBox("Tempo")
        fb = QFormLayout(g_bpm)
        self.bpm_used = label("-", "CardValue")
        fb.addRow("Used by the app", self.bpm_used)
        self.bpm_detail = label("", "Muted", wrap=True)
        fb.addRow(self.bpm_detail)
        rb = QHBoxLayout()
        rb.addWidget(button("Half", slot=lambda: self._bpm_scale(0.5), tip="The detector doubled it"))
        rb.addWidget(button("Double", slot=lambda: self._bpm_scale(2.0), tip="The detector halved it"))
        rb.addWidget(button("Type it...", slot=self._bpm_type))
        rb.addWidget(button("Reset", slot=self._bpm_reset, tip="Go back to the tag or detected BPM"))
        fb.addRow(rb)
        grid.addWidget(g_bpm, 0, 0)
        # Key
        g_key = QGroupBox("Key")
        fk = QFormLayout(g_key)
        self.key_used = label("-", "CardValue")
        fk.addRow("Used by the app", self.key_used)
        self.key_detail = label("", "Muted", wrap=True)
        fk.addRow(self.key_detail)
        rk = QHBoxLayout()
        self.key_pick = QComboBox()
        self.key_pick.addItem("Correct the key...", "")
        for code in sorted(ALL_CODES, key=lambda c: (int(c[:-1]), c[-1])):
            self.key_pick.addItem(f"{code}  {key_long(*parse_key(code))}", code)
        self.key_pick.activated.connect(self._key_set)
        rk.addWidget(self.key_pick, 1)
        rk.addWidget(button("Reset", slot=self._key_reset))
        fk.addRow(rk)
        grid.addWidget(g_key, 0, 1)
        # Sound
        g_sound = QGroupBox("Sound and heat")
        self.sound = QFormLayout(g_sound)
        self.s_labels = {}
        for k, cap in (("heat", "Heat score"), ("energy", "Energy"), ("dance", "Danceability"), ("lufs", "Loudness"),
                       ("peak", "Peak"), ("tuning", "Tuning")):
            self.s_labels[k] = label("-")
            self.sound.addRow(cap, self.s_labels[k])
        grid.addWidget(g_sound, 1, 0)
        # File
        g_file = QGroupBox("File")
        self.file_form = QFormLayout(g_file)
        self.f_labels = {}
        for k, cap in (("format", "Format"), ("length", "Length"), ("quality", "Quality"), ("size", "Size"),
                       ("added", "Added to the app"), ("path", "Location")):
            self.f_labels[k] = label("-", wrap=(k == "path"))
            self.file_form.addRow(cap, self.f_labels[k])
        grid.addWidget(g_file, 1, 1)
        hl.addLayout(grid)

        g_tags = QGroupBox("Tags in the file")
        self.tags_form = QFormLayout(g_tags)
        self.t_labels = {}
        for k, cap in (("album", "Album"), ("albumartist", "Album artist"), ("genre", "Genre"), ("year", "Year"),
                       ("track_no", "Track"), ("label", "Label"), ("comment", "Comment"), ("tag_bpm", "BPM tag"),
                       ("tag_key", "Key tag")):
            self.t_labels[k] = label("-", wrap=True)
            self.tags_form.addRow(cap, self.t_labels[k])
        hl.addWidget(g_tags)

        g_mix = QGroupBox("Mixes well into")
        ml = QVBoxLayout(g_mix)
        self.mix_text = label("", wrap=True)
        ml.addWidget(self.mix_text)
        hl.addWidget(g_mix)

        g_play = QGroupBox("Play history")
        pl = QVBoxLayout(g_play)
        self.plays = QTableWidget(0, 4)
        self.plays.setHorizontalHeaderLabels(["DJ app", "Plays", "First played", "Last played"])
        self.plays.verticalHeader().hide()
        self.plays.setMaximumHeight(140)
        self.plays.horizontalHeader().setStretchLastSection(True)
        pl.addWidget(self.plays)
        self.recent = label("", "Muted", wrap=True)
        pl.addWidget(self.recent)
        hl.addWidget(g_play)

        g_wave = QGroupBox("Waveform")
        wl = QVBoxLayout(g_wave)
        self.wave = Waveform()
        wl.addWidget(self.wave)
        self.wave_btn = button("Draw waveform", slot=self.draw_wave, tip="Reads the whole song (takes a few seconds)")
        wl.addWidget(self.wave_btn, 0, Qt.AlignLeft)
        hl.addWidget(g_wave)
        hl.addStretch(1)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(host)
        split.addWidget(sa)
        split.setSizes([380, 900])
        self.body.addWidget(split, 1)
        self._enable(False)
        ctx.library_changed.connect(self._refresh)

    def _enable(self, on: bool) -> None:
        for w in (self.edit_btn, self.art_btn, self.mix_btn, self.reveal_btn, self.wave_btn, self.key_pick):
            w.setEnabled(on)

    def _pick_current(self) -> None:
        t = self.picker.current()
        if t:
            self.show_track(t["id"])

    def _refresh(self) -> None:
        self.picker.refresh()
        if self.track:
            self.show_track(self.track["id"], keep_wave=True)

    def on_show(self) -> None:
        if not self.picker.model.tracks:
            self.picker.refresh()

    # ---------------------------------------------------------------- show
    def show_track(self, track_id: int, keep_wave: bool = False) -> None:
        t = next((x for x in self.ctx.tracks() if x["id"] == track_id), None)
        if t is None:
            return
        if not keep_wave or not self.track or self.track["id"] != track_id:
            self.wave.peaks = None
            self.wave.message = "Click 'Draw waveform' to see the song's shape."
            self.wave.update()
        self.track = t
        self._enable(True)
        name = t.get("title") or os.path.splitext(os.path.basename(t["path"]))[0]
        self.title.setText(name)
        self.artist.setText(t.get("artist") or "Unknown artist")
        bits = [x for x in (t.get("album"), str(t["year"]) if t.get("year") else None, t.get("genre")) if x]
        self.sub.setText("  ·  ".join(bits))
        lvl = t.get("heat")
        self.heat_badge.setText(f"  {HEAT_LABELS.get(lvl)}  " if lvl else "  Not heat scanned yet  ")
        self.heat_badge.setStyleSheet(f"background: {HEAT_COLOURS.get(lvl)}; color: #111; border-radius: 8px; "
                                      "padding: 3px 8px; font-weight: 600;" if lvl else "")
        data = read_art(fs(t["path"])) if t.get("has_art") else None
        self.art.set_image(data)

        bpm = t.get("bpm")
        self.bpm_used.setText(f"{bpm:.1f}" if bpm else "-")
        det = t.get("bpm_detected")
        parts = []
        if t.get("bpm_override"):
            parts.append(f"You set {t['bpm_override']:.1f}.")
        if det:
            conf = t.get("bpm_confidence")
            parts.append(f"Detected {det:.1f}" + (f" (confidence {100 * conf:.0f}%)." if conf is not None else "."))
        if t.get("tag_bpm"):
            parts.append(f"The file's tag says {t['tag_bpm']:g}.")
        if not parts:
            parts.append("Run a heat scan to detect the tempo.")
        self.bpm_detail.setText(" ".join(parts))

        code = t.get("key_camelot")
        k = parse_key(code) if code else None
        self.key_used.setText(f"{code}  ·  {key_long(*k)}" if k else "-")
        kp = []
        if t.get("key_override"):
            kp.append(f"You set {t['key_override']}.")
        if t.get("camelot"):
            conf = t.get("key_confidence")
            kp.append(f"Detected {t['camelot']}" + (f" (confidence {100 * conf:.0f}%)." if conf is not None else "."))
        if t.get("key_candidates"):
            kp.append(f"Other likely keys: {t['key_candidates']}.")
        if t.get("tag_key"):
            kp.append(f"The file's tag says {t['tag_key']}.")
        self.key_detail.setText(" ".join(kp) or "Run a heat scan to detect the key.")
        self.key_pick.setCurrentIndex(0)

        hs = t.get("heat_score")
        self.s_labels["heat"].setText(f"{hs:.0f} of 100" if hs is not None else "-")
        self.s_labels["energy"].setText(_pct(t.get("energy")))
        self.s_labels["dance"].setText(_pct(t.get("danceability")))
        self.s_labels["lufs"].setText(f"{t['lufs']:.1f} LUFS" if t.get("lufs") is not None else "-")
        self.s_labels["peak"].setText(f"{t['peak_db']:.1f} dB" if t.get("peak_db") is not None else "-")
        tc = t.get("tuning_cents")
        self.s_labels["tuning"].setText(f"{tc:+.0f} cents from A440" if tc is not None else "-")
        if t.get("analysis_error"):
            self.s_labels["heat"].setText(f"Couldn't analyse: {t['analysis_error'][:80]}")

        self.f_labels["format"].setText((t.get("ext") or "").lstrip(".").upper())
        self.f_labels["length"].setText(fmt_duration(t.get("duration")))
        q = []
        if t.get("bitrate"):
            q.append(f"{int(t['bitrate'])} kbps")
        if t.get("sample_rate"):
            q.append(f"{t['sample_rate'] / 1000:g} kHz")
        self.f_labels["quality"].setText(", ".join(q) or "-")
        self.f_labels["size"].setText(f"{(t.get('size') or 0) / 1_048_576:.1f} MB")
        self.f_labels["added"].setText(fmt_date(t.get("added_at")))
        self.f_labels["path"].setText(t["path"])
        for kk, lab in self.t_labels.items():
            v = t.get(kk)
            lab.setText("-" if v in (None, "") else (f"{v:g}" if isinstance(v, float) else str(v)))

        if code:
            near = neighbours(code, self.ctx.settings.harmonic_rules or list(RULES))
            by_key: dict[str, int] = {}
            for x in self.ctx.tracks():
                if x["id"] != t["id"] and x.get("key_camelot") in near:
                    by_key[x["key_camelot"]] = by_key.get(x["key_camelot"], 0) + 1
            lines = [f"{c}: {describe(code, c, r)} ({by_key.get(c, 0):,} songs)" for c, r in near.items()]
            self.mix_text.setText("\n".join(lines))
        else:
            self.mix_text.setText("Run a heat scan, or set the key above, to see which keys mix with this song.")

        plays = self.ctx.lib.plays_for(t["id"])
        self.plays.setRowCount(len(plays))
        for r, p in enumerate(plays):
            app = APPS.get(p["source"])
            for c, v in enumerate((app.name if app else p["source"], str(p["play_count"] or ""),
                                   fmt_date(p.get("first_played")), fmt_date(p.get("last_played")))):
                self.plays.setItem(r, c, QTableWidgetItem(v))
        ev = self.ctx.lib.events_for(t["id"])
        if ev:
            last = ", ".join(fmt_date(ts) for _, ts in ev[-8:][::-1])
            self.recent.setText(f"{len(ev):,} dated plays. Most recent: {last}")
        else:
            self.recent.setText("" if plays else "No play history yet. Import it on the DJ Apps page.")

    # ---------------------------------------------------------------- corrections
    def _bpm_scale(self, f: float) -> None:
        if not self.track or not self.track.get("bpm"):
            return
        new = round(self.track["bpm"] * f, 2)
        if not 30 <= new <= 300:
            return
        self.ctx.lib.set_override(self.track["id"], bpm=new)
        self.ctx.status.emit(f"BPM set to {new:.1f} for this song.")
        self.ctx.invalidate()

    def _bpm_type(self) -> None:
        if not self.track:
            return
        v, ok = QInputDialog.getDouble(self, "Set BPM", "BPM for this song:", self.track.get("bpm") or 120.0,
                                       30.0, 300.0, 2)
        if ok:
            self.ctx.lib.set_override(self.track["id"], bpm=round(v, 2))
            self.ctx.invalidate()

    def _bpm_reset(self) -> None:
        if self.track:
            self.ctx.lib.set_override(self.track["id"], clear_bpm=True)
            self.ctx.invalidate()

    def _key_set(self, _i) -> None:
        code = self.key_pick.currentData()
        if self.track and code:
            self.ctx.lib.set_override(self.track["id"], camelot=code)
            self.ctx.status.emit(f"Key set to {code} for this song.")
            self.ctx.invalidate()

    def _key_reset(self) -> None:
        if self.track:
            self.ctx.lib.set_override(self.track["id"], clear_key=True)
            self.ctx.invalidate()

    # ---------------------------------------------------------------- actions
    def edit_tags(self) -> None:
        if not self.track:
            return
        dlg = TagDialog([self.track], self)
        if dlg.exec() and dlg.result_edits:
            run_tag_edits(self, dlg.result_edits, "edit", f"Edited tags on {os.path.basename(self.track['path'])}",
                          "Tags saved on {n:,} song.")

    def _reveal(self) -> None:
        if self.track:
            from .library import reveal_in_explorer
            reveal_in_explorer(self.track["path"])

    def draw_wave(self) -> None:
        if not self.track or self.wave_runner.busy:
            return
        path = self.track["path"]
        self.wave.message = "Reading the song..."
        self.wave.peaks = None
        self.wave.update()
        self.wave_btn.setEnabled(False)

        def work(progress, stop):
            from ...audio.decode import load_segment
            y, _dur = load_segment(fs(path), sr=4000, seconds=3600)
            return y

        def done(y):
            self.wave_btn.setEnabled(True)
            if self.track and self.track["path"] == path:
                self.wave.set_samples(y, 4000)

        def fail(err):
            self.wave_btn.setEnabled(True)
            self.wave.message = "Couldn't read this song's audio."
            self.wave.update()

        self.wave_runner.start(work, None, done, fail)
