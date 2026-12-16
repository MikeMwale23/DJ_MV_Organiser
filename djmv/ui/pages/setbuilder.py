"""Set builder: harmonic, tempo-aware suggestions for what to play next, and whole set lists."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ...setbuilder import build_set, compatible, suggest_next, write_csv, write_m3u
from ..widgets import Page, button, label

SHAPES = [("journey", "Journey: warm up, peak, cool down"), ("build", "Build: keep raising the heat"),
          ("keep", "Hold: stay at the same heat")]
MODES = [("keep", "Keep the same heat"), ("up", "Take it up"), ("down", "Bring it down")]


class SetBuilderPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Set Builder", "Choose a starting song. The app suggests songs that mix well after it: "
                         "a compatible key on the Camelot wheel, a close tempo, and the heat moving the way you want.")
        self.ctx, self.nav = ctx, nav
        self.seed: dict | None = None
        self.current: list[dict] = []

        row = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find the starting song: type an artist or title")
        self.find.textChanged.connect(self._search)
        row.addWidget(self.find, 2)
        self.body.addLayout(row)
        self.results = QListWidget()
        self.results.setMaximumHeight(130)
        self.results.itemClicked.connect(lambda it: self.set_seed(it.data(Qt.UserRole)))
        self.body.addWidget(self.results)
        self.seed_label = label("No starting song chosen yet.", "Hint", wrap=True)
        self.body.addWidget(self.seed_label)

        opts = QHBoxLayout()
        self.mode = QComboBox()
        for k, v in MODES:
            self.mode.addItem(v, k)
        self.shape = QComboBox()
        for k, v in SHAPES:
            self.shape.addItem(v, k)
        self.length = QSpinBox()
        self.length.setRange(3, 100)
        self.length.setValue(20)
        self.length.setSuffix(" songs")
        self.tol = QDoubleSpinBox()
        self.tol.setRange(1, 15)
        self.tol.setValue(6)
        self.tol.setSuffix("% tempo change at most")
        opts.addWidget(button("Suggest next songs", "Primary", self.suggest))
        opts.addWidget(self.mode)
        opts.addSpacing(20)
        opts.addWidget(button("Build a whole set", "Primary", self.build))
        opts.addWidget(self.shape)
        opts.addWidget(self.length)
        opts.addWidget(self.tol)
        opts.addStretch(1)
        self.body.addLayout(opts)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["#", "Artist", "Title", "BPM", "Key", "Heat", "Genre", "Why it fits"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for i, w in enumerate((40, 180, 240, 60, 50, 60, 130)):
            self.table.setColumnWidth(i, w)
        self.table.doubleClicked.connect(lambda idx: self.set_seed(self.current[idx.row()]["id"]) if self.current else None)
        self.body.addWidget(self.table, 1)
        tip = label("Double-click a song to make it the new starting point.", "Muted")
        self.body.addWidget(tip)
        exp = QHBoxLayout()
        exp.addWidget(button("Save as playlist (M3U)...", slot=self._save_m3u,
                             tip="M3U playlists open in VirtualDJ, Serato, rekordbox, Traktor and most players"))
        exp.addWidget(button("Save as spreadsheet (CSV)...", slot=self._save_csv))
        exp.addStretch(1)
        self.body.addLayout(exp)

    def _search(self, text: str) -> None:
        self.results.clear()
        words = text.lower().split()
        if not words:
            return
        n = 0
        for t in self.ctx.tracks():
            hay = f"{t.get('artist') or ''} {t.get('title') or ''}".lower()
            if all(w in hay for w in words):
                info = f"{t.get('artist') or 'Unknown'} - {t.get('title') or t['path']}"
                if t.get("bpm"):
                    info += f"   ({t['bpm']:.0f} BPM, {t.get('key_camelot') or '?'}, {t.get('heat') or 'not scanned'})"
                it = QListWidgetItem(info)
                it.setData(Qt.UserRole, t["id"])
                self.results.addItem(it)
                n += 1
                if n >= 50:
                    break

    def set_seed(self, track_id: int) -> None:
        t = next((x for x in self.ctx.tracks() if x["id"] == track_id), None)
        if not t:
            return
        self.seed = t
        missing = []
        if not t.get("bpm"):
            missing.append("BPM")
        if not t.get("key_camelot"):
            missing.append("key")
        text = f"Starting from: {t.get('artist') or 'Unknown'} - {t.get('title') or t['path']}"
        if t.get("bpm"):
            text += f"   ·  {t['bpm']:.0f} BPM"
        if t.get("key_camelot"):
            text += f"  ·  key {t['key_camelot']}"
        if t.get("heat"):
            text += f"  ·  {t['heat']}"
        self.seed_label.setText(text)
        if missing:
            self.seed_label.setText(self.seed_label.text() + f"\nThis song has no {' or '.join(missing)} yet. "
                                    "Run a heat scan for better suggestions.")

    def _show(self, rows: list[tuple[dict, str]]) -> None:
        self.current = [t for t, _ in rows]
        self.table.setRowCount(len(rows))
        for r, (t, why) in enumerate(rows):
            vals = [str(r + 1), t.get("artist") or "", t.get("title") or "", f"{t['bpm']:.1f}" if t.get("bpm") else "",
                    t.get("key_camelot") or "", (t.get("heat") or "").capitalize(), t.get("genre") or "", why]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))

    def _need_seed(self) -> bool:
        if not self.seed:
            QMessageBox.information(self, "Choose a song", "Search for a starting song and click it first.")
            return True
        return False

    def suggest(self) -> None:
        if self._need_seed():
            return
        sug = suggest_next(self.seed, self.ctx.tracks(), self.mode.currentData(), self.tol.value(), n=40)
        self._show([(s.track, s.reason) for s in sug])
        if not sug:
            QMessageBox.information(self, "No matches", "Nothing in the library fits that key and tempo. "
                                    "Try a wider tempo change, or scan more songs.")

    def build(self) -> None:
        if self._need_seed():
            return
        chain = build_set(self.seed, self.ctx.tracks(), self.length.value(), self.shape.currentData(), self.tol.value())
        rows = [(chain[0], "starting song")]
        for a, b in zip(chain, chain[1:]):
            rows.append((b, compatible(a, b, self.tol.value() * 1.5)[1]))
        self._show(rows)

    def _save_m3u(self) -> None:
        if not self.current:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save playlist", "DJ MV set.m3u", "Playlist (*.m3u)")
        if path:
            write_m3u(path, self.current)
            self.ctx.status.emit(f"Saved {path}")

    def _save_csv(self) -> None:
        if not self.current:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save set list", "DJ MV set.csv", "CSV (*.csv)")
        if path:
            write_csv(path, self.current, [("artist", "Artist"), ("title", "Title"), ("bpm", "BPM"),
                                           ("key_camelot", "Key"), ("heat", "Heat"), ("genre", "Genre"), ("path", "File")])
            self.ctx.status.emit(f"Saved {path}")
