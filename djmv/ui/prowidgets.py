"""Widgets for the pro DJ pages: Camelot wheel, cover image, waveform, song picker."""
from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QLabel, QLineEdit, QSizePolicy, QTableView, QVBoxLayout, QWidget,
)

from ..harmonic import neighbours
from . import theme
from .track_model import TrackFilter, TrackModel


def key_colour(code: str | None) -> QColor:
    """Each Camelot number gets its own hue (like the printed wheel); minor keys are a little darker."""
    if not code or code[:-1].isdigit() is False:
        return QColor(theme.MUTED)
    n = int(code[:-1])
    c = QColor.fromHsv(int(((n - 1) * 30 + 150) % 360), 150, 225 if code.endswith("B") else 185)
    return c


class CamelotWheel(QWidget):
    """The 24 keys as two rings (outer major B, inner minor A). Shows a count per key, highlights the
    selected key and the keys that mix with it. Click a key to choose it."""

    key_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.counts: dict[str, int] = {}
        self.selected: str | None = None
        self.rules = ["same", "adjacent", "relative"]
        self.setMinimumSize(260, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self._hover: str | None = None

    def sizeHint(self) -> QSize:
        return QSize(340, 340)

    def set_counts(self, counts: dict[str, int]) -> None:
        self.counts = dict(counts)
        self.update()

    def set_selected(self, code: str | None, rules=None) -> None:
        self.selected = code
        if rules is not None:
            self.rules = list(rules)
        self.update()

    def _geom(self):
        side = min(self.width(), self.height()) - 8
        cx, cy = self.width() / 2, self.height() / 2
        r_out = side / 2
        return cx, cy, r_out, r_out * 0.70, r_out * 0.40

    def _code_at(self, x: float, y: float) -> str | None:
        cx, cy, r_out, r_mid, r_in = self._geom()
        dx, dy = x - cx, y - cy
        r = math.hypot(dx, dy)
        if r > r_out or r < r_in:
            return None
        ang = (math.degrees(math.atan2(dx, -dy)) + 15) % 360      # 0 = top, clockwise
        n = int(ang // 30)
        num = 12 if n == 0 else n
        return f"{num}{'B' if r >= r_mid else 'A'}"

    def mouseMoveEvent(self, e) -> None:
        code = self._code_at(e.position().x(), e.position().y())
        if code != self._hover:
            self._hover = code
            n = self.counts.get(code, 0) if code else 0
            self.setToolTip(f"{code}: {n:,} songs" if code else "")
            self.update()

    def leaveEvent(self, e) -> None:
        self._hover = None
        self.update()

    def mousePressEvent(self, e) -> None:
        code = self._code_at(e.position().x(), e.position().y())
        if code:
            self.selected = code
            self.update()
            self.key_clicked.emit(code)

    def paintEvent(self, _e) -> None:
        from ..audio.keydetect import key_short, parse_key

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy, r_out, r_mid, r_in = self._geom()
        near = neighbours(self.selected, self.rules) if self.selected else {}
        top = max(self.counts.values()) if self.counts else 0
        f_num = QFont()
        f_num.setBold(True)
        f_small = QFont()
        f_small.setPointSizeF(max(6.5, r_out / 30))
        for num in range(1, 13):
            for letter, r1, r2 in (("B", r_mid, r_out), ("A", r_in, r_mid)):
                code = f"{num}{letter}"
                start = 90 - ((num % 12) * 30) + 15         # Qt: degrees counter-clockwise from 3 o'clock
                path = QPainterPath()
                path.arcMoveTo(QRectF(cx - r2, cy - r2, 2 * r2, 2 * r2), start)
                path.arcTo(QRectF(cx - r2, cy - r2, 2 * r2, 2 * r2), start, -30)
                path.arcTo(QRectF(cx - r1, cy - r1, 2 * r1, 2 * r1), start - 30, 30)
                path.closeSubpath()
                col = key_colour(code)
                n = self.counts.get(code, 0)
                alpha = 70 + int(185 * (n / top)) if top else 120
                if self.selected and code not in near:
                    alpha = min(alpha, 55)
                col.setAlpha(alpha)
                p.setBrush(QBrush(col))
                pen = QPen(QColor(theme.BG), 2)
                if code == self.selected:
                    pen = QPen(QColor("white"), 3)
                elif code == self._hover:
                    pen = QPen(QColor(theme.TEXT_2), 2)
                p.setPen(pen)
                p.drawPath(path)
                mid_r = (r1 + r2) / 2
                ang = math.radians((num % 12) * 30)
                tx, ty = cx + mid_r * math.sin(ang), cy - mid_r * math.cos(ang)
                p.setPen(QColor("#0d0f13") if alpha > 120 else QColor(theme.TEXT))
                p.setFont(f_num)
                p.drawText(QRectF(tx - 30, ty - 16, 60, 18), Qt.AlignCenter, code)
                p.setFont(f_small)
                k = parse_key(code)
                sub = (key_short(*k) if k else "") + (f" · {n}" if self.counts else "")
                p.drawText(QRectF(tx - 34, ty + 1, 68, 16), Qt.AlignCenter, sub)
        p.setPen(QColor(theme.TEXT_2))
        p.setFont(f_num)
        txt = self.selected or "Pick a key"
        p.drawText(QRectF(cx - r_in, cy - 12, 2 * r_in, 24), Qt.AlignCenter, txt)
        p.end()


class ImageView(QLabel):
    """Shows a cover image scaled to fit, or a placeholder."""

    def __init__(self, size: int = 220, placeholder: str = "No album art"):
        super().__init__()
        self._size = size
        self._placeholder = placeholder
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f"background: {theme.PANEL_2}; border: 1px solid {theme.BORDER}; border-radius: 10px; "
                           f"color: {theme.MUTED};")
        self.set_image(None)

    def set_image(self, data: bytes | None) -> bool:
        if data:
            img = QImage()
            if img.loadFromData(data):
                pm = QPixmap.fromImage(img).scaled(self._size - 4, self._size - 4, Qt.KeepAspectRatio,
                                                   Qt.SmoothTransformation)
                self.setPixmap(pm)
                self.setToolTip(f"{img.width()} x {img.height()} pixels")
                return True
        self.setPixmap(QPixmap())
        self.setText(self._placeholder)
        self.setToolTip("")
        return False


def thumb_pixmap(data: bytes | None, size: int = 120) -> QPixmap:
    img = QImage()
    if data and img.loadFromData(data):
        return QPixmap.fromImage(img).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm = QPixmap(size, size)
    pm.fill(QColor(theme.PANEL_2))
    return pm


class Waveform(QWidget):
    """An overview of a whole song: loudness per slice, coloured by bass (warm) vs treble (cool)."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(90)
        self.peaks = None
        self.colour = None
        self.message = "Click 'Draw waveform' to see the song's shape."

    def set_samples(self, y, sr: int) -> None:
        import numpy as np

        if y is None or len(y) == 0:
            self.peaks, self.message = None, "Couldn't read this song's audio."
            self.update()
            return
        n = 600
        hop = max(1, len(y) // n)
        y = np.asarray(y[: hop * n], dtype=np.float32).reshape(-1, hop)
        self.peaks = np.abs(y).max(axis=1)
        self.peaks = self.peaks / (self.peaks.max() or 1)
        # Bass share per slice from a crude low-pass (moving average)
        k = max(1, int(sr / 200))
        low = np.apply_along_axis(lambda r: np.convolve(r, np.ones(k) / k, mode="same"), 1, y)
        le = (low ** 2).mean(axis=1)
        te = (y ** 2).mean(axis=1) + 1e-12
        self.colour = np.clip(le / te, 0, 1)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PANEL))
        if self.peaks is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, self.message)
            p.end()
            return
        w, h = self.width(), self.height()
        mid = h / 2
        n = len(self.peaks)
        bw = w / n
        for i, v in enumerate(self.peaks):
            c = float(self.colour[i]) if self.colour is not None else 0.5
            col = QColor.fromHsvF(max(0.0, 0.55 - 0.55 * c), 0.75, 0.95)
            p.fillRect(QRectF(i * bw, mid - v * mid * 0.95, max(1.0, bw), v * h * 0.95), col)
        p.end()


class TrackPicker(QWidget):
    """Search box plus a short results table. Emits `chosen` with the track dict (double-click or Enter)."""

    chosen = Signal(object)

    COLS = [("key_camelot", "Key"), ("bpm", "BPM"), ("heat", "Heat"), ("artist", "Artist"), ("title", "Title")]

    def __init__(self, ctx, placeholder: str = "Search for a song...", height: int = 220):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._enter)
        lay.addWidget(self.search)
        self.model = TrackModel(columns=self.COLS)
        self.proxy = TrackFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setMinimumHeight(height)
        for i, w in enumerate((44, 52, 70, 140)):
            self.table.setColumnWidth(i, w)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda idx: self._emit_row(idx.row()))
        lay.addWidget(self.table, 1)
        self.refresh()

    def refresh(self) -> None:
        self.model.set_tracks(self.ctx.tracks())
        self._filter(self.search.text())

    def _filter(self, text: str) -> None:
        self.proxy.set(text=text.strip())

    def _enter(self) -> None:
        r = self.table.currentIndex().row() if self.table.currentIndex().isValid() else 0
        if self.proxy.rowCount():
            self._emit_row(r)

    def _emit_row(self, proxy_row: int) -> None:
        src = self.proxy.mapToSource(self.proxy.index(proxy_row, 0)).row()
        if 0 <= src < len(self.model.tracks):
            self.chosen.emit(self.model.tracks[src])

    def current(self) -> dict | None:
        idx = self.table.currentIndex()
        if not idx.isValid():
            return None
        return self.model.tracks[self.proxy.mapToSource(idx).row()]
