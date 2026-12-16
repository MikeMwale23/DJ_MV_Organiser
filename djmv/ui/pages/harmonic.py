"""Harmonic Mixing: the Camelot wheel of your collection, and songs that mix in key and tempo."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ...audio.keydetect import key_long, parse_key
from ...crates import exports_dir, write_m3u8
from ...harmonic import RULES, key_counts, key_gaps, matches, mixability
from ...model import HEAT_LABELS
from ..prowidgets import CamelotWheel, TrackPicker
from ..widgets import Page, button, label

MCOLS = ["Match", "Why it works", "Key", "BPM", "Heat", "Artist", "Title", "Mixes into"]


class HarmonicPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Harmonic Mixing", "Pick a song or click a key on the wheel. You get the songs that mix "
                         "smoothly with it, by key (Camelot wheel) and tempo. Double-click a match to mix on from it "
                         "and build a chain.")
        self.ctx, self.nav = ctx, nav
        self.seed: dict | None = None
        self.chain: list[dict] = []
        self._mix: dict[int, int] = {}
        self._matches = []

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.wheel = CamelotWheel()
        self.wheel.key_clicked.connect(self._key_clicked)
        ll.addWidget(self.wheel, 3)
        rules = QGroupBox("Which moves count as a good mix")
        rl = QVBoxLayout(rules)
        self.rule_boxes: dict[str, QCheckBox] = {}
        for k, text in RULES.items():
            cb = QCheckBox(text)
            cb.setChecked(k in ctx.settings.harmonic_rules)
            cb.toggled.connect(self._rules_changed)
            self.rule_boxes[k] = cb
            rl.addWidget(cb)
        ll.addWidget(rules)
        opts = QHBoxLayout()
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0.5, 20)
        self.tol.setSingleStep(0.5)
        self.tol.setSuffix(" % tempo")
        self.tol.setValue(ctx.settings.bpm_tolerance)
        self.tol.setToolTip("How far the tempo may be stretched (6% is about 124 to 131 BPM)")
        self.tol.valueChanged.connect(self._opts_changed)
        opts.addWidget(self.tol)
        self.double = QCheckBox("Half and double time")
        self.double.setChecked(True)
        self.double.setToolTip("Let 70 BPM songs match 140 BPM songs")
        self.double.toggled.connect(self.update_matches)
        opts.addWidget(self.double)
        ll.addLayout(opts)
        self.gaps = label("", "Muted", wrap=True)
        ll.addWidget(self.gaps)
        split.addWidget(left)

        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        self.picker = TrackPicker(ctx, "Search for the song you're playing now...", height=150)
        self.picker.chosen.connect(self.set_seed)
        ml.addWidget(self.picker, 2)
        self.seed_label = label("Mixing from: choose a song above (double-click) or a key on the wheel.", "Section", wrap=True)
        ml.addWidget(self.seed_label)
        fr = QHBoxLayout()
        self.f_heat = QComboBox()
        for text, val in (("Any heat", ""), ("Red only", "red"), ("Amber only", "amber"), ("Green only", "green")):
            self.f_heat.addItem(text, val)
        self.f_heat.currentIndexChanged.connect(self.update_matches)
        fr.addWidget(self.f_heat)
        self.f_genre = QComboBox()
        self.f_genre.currentIndexChanged.connect(self.update_matches)
        fr.addWidget(self.f_genre, 1)
        self.seed_bpm = QDoubleSpinBox()
        self.seed_bpm.setRange(0, 250)
        self.seed_bpm.setDecimals(1)
        self.seed_bpm.setPrefix("BPM ")
        self.seed_bpm.setSpecialValueText("any tempo")
        self.seed_bpm.setToolTip("Tempo to match when you picked a key on the wheel")
        self.seed_bpm.valueChanged.connect(self._seed_bpm_changed)
        fr.addWidget(self.seed_bpm)
        ml.addLayout(fr)
        self.table = QTableWidget(0, len(MCOLS))
        self.table.setHorizontalHeaderLabels(MCOLS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        for i, w in enumerate((56, 230, 46, 56, 70, 150, 220)):
            self.table.setColumnWidth(i, w)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(self._chain_from_row)
        ml.addWidget(self.table, 3)
        mr = QHBoxLayout()
        mr.addWidget(button("Add to my set", slot=self._add_selected))
        mr.addWidget(button("Mix on from this song", slot=lambda: self._chain_from_row(self.table.currentIndex())))
        mr.addWidget(button("Track info", slot=self._info_selected))
        mr.addStretch(1)
        self.count = label("", "Muted")
        mr.addWidget(self.count)
        ml.addLayout(mr)
        split.addWidget(mid)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.addWidget(label("My set", "Section"))
        self.chain_list = QListWidget()
        self.chain_list.setDragDropMode(QAbstractItemView.InternalMove)
        rlay.addWidget(self.chain_list, 1)
        cr = QHBoxLayout()
        cr.addWidget(button("Remove", slot=self._remove_chain))
        cr.addWidget(button("Clear", slot=self._clear_chain))
        rlay.addLayout(cr)
        rlay.addWidget(button("Save as playlist (M3U)...", "Primary", self._save_chain,
                              tip="Opens in VirtualDJ, Serato, rekordbox, Traktor and most players"))
        split.addWidget(right)
        split.setSizes([360, 760, 260])
        self.body.addWidget(split, 1)

        ctx.library_changed.connect(self.refresh)
        self._loaded = False

    # ---------------------------------------------------------------- data
    def on_show(self) -> None:
        if not self._loaded:
            self.refresh()

    def refresh(self) -> None:
        self._loaded = True
        tracks = self.ctx.tracks()
        self.picker.refresh()
        self.wheel.set_counts(key_counts(tracks))
        self._mix = mixability(tracks, self._rules(), self.tol.value())
        gaps = key_gaps(tracks)
        unk = sum(1 for t in tracks if not t.get("key_camelot"))
        txt = "Thinnest keys in your collection: " + ", ".join(f"{k} ({n})" for k, n in gaps) + "."
        if unk:
            txt += f" {unk:,} songs have no key yet (run a heat scan)."
        self.gaps.setText(txt)
        cur = self.f_genre.currentData()
        self.f_genre.blockSignals(True)
        self.f_genre.clear()
        self.f_genre.addItem("Any genre", "")
        for g in sorted({(t.get("genre") or "").strip() for t in tracks if t.get("genre")}, key=str.lower)[:400]:
            self.f_genre.addItem(g, g)
        self.f_genre.setCurrentIndex(max(0, self.f_genre.findData(cur)))
        self.f_genre.blockSignals(False)
        if self.seed and self.seed.get("id") is not None:
            self.seed = next((t for t in tracks if t["id"] == self.seed["id"]), self.seed)
        self.update_matches()

    def _rules(self) -> list[str]:
        return [k for k, cb in self.rule_boxes.items() if cb.isChecked()]

    def _rules_changed(self, *_a) -> None:
        self.ctx.settings.harmonic_rules = self._rules()
        self.ctx.settings.save()
        self.wheel.set_selected(self.wheel.selected, self._rules())
        self._mix = mixability(self.ctx.tracks(), self._rules(), self.tol.value())
        self.update_matches()

    def _opts_changed(self, *_a) -> None:
        self.ctx.settings.bpm_tolerance = self.tol.value()
        self.ctx.settings.save()
        self._mix = mixability(self.ctx.tracks(), self._rules(), self.tol.value())
        self.update_matches()

    # ---------------------------------------------------------------- seed
    def set_seed(self, t: dict) -> None:
        self.seed = t
        self.seed_bpm.blockSignals(True)
        self.seed_bpm.setValue(t.get("bpm") or 0)
        self.seed_bpm.blockSignals(False)
        self.wheel.set_selected(t.get("key_camelot"), self._rules())
        self.update_matches()

    def set_seed_id(self, track_id: int) -> None:
        t = next((x for x in self.ctx.tracks() if x["id"] == track_id), None)
        if t:
            self.set_seed(t)

    def _key_clicked(self, code: str) -> None:
        bpm = self.seed_bpm.value() or None
        self.seed = {"id": None, "key_camelot": code, "bpm": bpm}
        self.update_matches()

    def _seed_bpm_changed(self, v: float) -> None:
        if self.seed:
            self.seed = dict(self.seed, bpm=v or None)
            self.update_matches()

    def update_matches(self, *_a) -> None:
        if not self.seed:
            self.table.setRowCount(0)
            return
        s = self.seed
        k = parse_key(s.get("key_camelot")) if s.get("key_camelot") else None
        if s.get("id") is not None:
            who = f"{s.get('artist') or 'Unknown'} - {s.get('title') or os.path.basename(s['path'])}"
            self.seed_label.setText(f"Mixing from: {who}  ({s.get('key_camelot') or 'no key'}, "
                                    f"{s['bpm']:.1f} BPM)" if s.get("bpm") else f"Mixing from: {who}")
        else:
            self.seed_label.setText(f"Mixing from the key {s['key_camelot']} ({key_long(*k)})"
                                    + (f" at {s['bpm']:.1f} BPM" if s.get("bpm") else ""))
        self._matches = matches(s, self.ctx.tracks(), self._rules(), self.tol.value(), self.double.isChecked(),
                                heat=self.f_heat.currentData() or None, genre=self.f_genre.currentData() or None)
        self.table.setRowCount(len(self._matches))
        for r, m in enumerate(self._matches):
            t = m.track
            vals = (f"{m.score:.0f}", m.reason, t.get("key_camelot") or "", f"{t['bpm']:.1f}" if t.get("bpm") else "",
                    HEAT_LABELS.get(t.get("heat"), ""), t.get("artist") or "",
                    t.get("title") or os.path.basename(t["path"]), str(self._mix.get(t["id"], "")))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c in (0, 3, 7):
                    it.setData(Qt.DisplayRole, float(v) if v else 0.0)
                self.table.setItem(r, c, it)
        self.count.setText(f"{len(self._matches):,} songs mix with this")

    def _row_track(self, row: int) -> dict | None:
        if 0 <= row < len(self._matches):
            # Sorting is off on this table, so rows stay in match order.
            return self._matches[row].track
        return None

    def _chain_from_row(self, idx) -> None:
        t = self._row_track(idx.row() if hasattr(idx, "row") else -1)
        if not t:
            return
        if self.seed and self.seed.get("id") is not None and not self.chain:
            self._append_chain(self.seed)
        self._append_chain(t)
        self.set_seed(t)

    def _add_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if rows and self.seed and self.seed.get("id") is not None and not self.chain:
            self._append_chain(self.seed)
        for r in rows:
            t = self._row_track(r)
            if t:
                self._append_chain(t)

    def _info_selected(self) -> None:
        t = self._row_track(self.table.currentRow())
        if t:
            self.nav.open_track_info(t["id"])

    def _append_chain(self, t: dict) -> None:
        if any(x["id"] == t["id"] for x in self.chain):
            return
        self.chain.append(t)
        it = QListWidgetItem(f"{t.get('key_camelot') or '?'} · {t['bpm']:.0f}  {t.get('artist') or ''} - "
                             f"{t.get('title') or os.path.basename(t['path'])}" if t.get("bpm") else
                             f"{t.get('artist') or ''} - {t.get('title') or os.path.basename(t['path'])}")
        it.setData(Qt.UserRole, t["id"])
        self.chain_list.addItem(it)

    def _chain_tracks(self) -> list[dict]:
        by_id = {t["id"]: t for t in self.chain}
        return [by_id[self.chain_list.item(i).data(Qt.UserRole)] for i in range(self.chain_list.count())]

    def _remove_chain(self) -> None:
        for it in self.chain_list.selectedItems():
            tid = it.data(Qt.UserRole)
            self.chain = [t for t in self.chain if t["id"] != tid]
            self.chain_list.takeItem(self.chain_list.row(it))

    def _clear_chain(self) -> None:
        self.chain = []
        self.chain_list.clear()

    def _save_chain(self) -> None:
        tracks = self._chain_tracks()
        if not tracks:
            QMessageBox.information(self, "Your set is empty", "Add songs with 'Add to my set' or by double-clicking a match.")
            return
        start = os.path.join(exports_dir(self.ctx.settings.exports_dir), "Harmonic set.m3u8")
        path, _ = QFileDialog.getSaveFileName(self, "Save set as playlist", start, "Playlist (*.m3u8 *.m3u)")
        if path:
            write_m3u8(path, tracks)
            self.ctx.status.emit(f"Saved {len(tracks)} songs to {path}")
