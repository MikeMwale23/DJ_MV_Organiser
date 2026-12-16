"""Reusable widgets: page header, stat cards, heat dots, folder lists and chart helpers."""
from __future__ import annotations

from PySide6.QtCharts import (
    QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QHorizontalBarSeries, QPieSeries,
    QScatterSeries, QStackedBarSeries, QValueAxis,
)
from PySide6.QtCore import QMargins, QRect, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QStyle, QStyleOptionViewItem, QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QScrollArea, QSizePolicy,
    QStyledItemDelegate, QVBoxLayout, QWidget,
)

from ..model import HEAT_COLOURS, HEAT_LABELS
from . import theme


def label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    if wrap:
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def button(text: str, kind: str | None = None, slot=None, tip: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class Page(QWidget):
    """A page with a title, a short line under it, and a scrollable body."""

    def __init__(self, title: str, subtitle: str, scroll: bool = False):
        super().__init__()
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 18)
        outer.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(label(title, "PageTitle"))
        head.addWidget(label(subtitle, "PageSub", wrap=True))
        outer.addLayout(head)
        body_host = QWidget()
        self.body = QVBoxLayout(body_host)
        self.body.setContentsMargins(0, 8, 0, 0)
        self.body.setSpacing(12)
        if scroll:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.NoFrame)
            sa.setWidget(body_host)
            outer.addWidget(sa, 1)
        else:
            outer.addWidget(body_host, 1)

    def on_show(self) -> None:
        """Called when the page becomes visible."""


class StatCard(QFrame):
    def __init__(self, caption: str, value: str = "-", colour: str | None = None):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.value = label(value, "CardValue")
        if colour:
            self.value.setStyleSheet(f"color: {colour};")
        lay.addWidget(self.value)
        lay.addWidget(label(caption, "CardLabel"))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, value: str) -> None:
        self.value.setText(value)


def card_row(cards: list[QWidget]) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    for c in cards:
        row.addWidget(c)
    return row


class HeatDelegate(QStyledItemDelegate):
    """Draws a coloured dot and the word for a heat level."""

    def paint(self, painter: QPainter, option, index) -> None:
        level = index.data(Qt.UserRole)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = option.rect
        d = 11
        cx, cy = r.left() + 12, r.center().y()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(HEAT_COLOURS.get(level, HEAT_COLOURS[None])))
        painter.drawEllipse(cx - d // 2, cy - d // 2, d, d)
        painter.setPen(QColor(theme.TEXT if level else theme.MUTED))
        painter.drawText(QRect(cx + 12, r.top(), max(0, r.width() - 30), r.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, HEAT_LABELS.get(level, ""))
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        return QSize(96, 24)


class FolderList(QWidget):
    """A list of folders with Add and Remove buttons."""

    def __init__(self, folders: list[str], on_change=None, add_text: str = "Add folder..."):
        super().__init__()
        self.on_change = on_change
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setMaximumHeight(120)
        self.list.addItems(folders)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        row.addWidget(button(add_text, slot=self._add))
        row.addWidget(button("Remove", slot=self._remove))
        row.addStretch(1)
        lay.addLayout(row)

    def folders(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def _add(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose a music folder")
        if d and d not in self.folders():
            import os
            self.list.addItem(os.path.normpath(d))
            if self.on_change:
                self.on_change(self.folders())

    def _remove(self) -> None:
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        if self.on_change:
            self.on_change(self.folders())


# ------------------------------------------------------------------ charts
def _style_chart(chart: QChart, title: str) -> None:
    chart.setTitle(title)
    chart.setBackgroundBrush(QBrush(QColor(theme.PANEL)))
    chart.setBackgroundRoundness(12)
    chart.setTitleBrush(QBrush(QColor(theme.TEXT)))
    f = QFont()
    f.setPointSize(11)
    f.setBold(True)
    chart.setTitleFont(f)
    chart.legend().setLabelColor(QColor(theme.TEXT_2))
    chart.setMargins(QMargins(6, 6, 6, 6))
    chart.setAnimationOptions(QChart.SeriesAnimations)


def _axis(ax) -> None:
    ax.setLabelsColor(QColor(theme.TEXT_2))
    ax.setGridLineColor(QColor(theme.BORDER))
    ax.setLinePenColor(QColor(theme.BORDER))


def _count_axis(ax: QValueAxis, top: float) -> None:
    """Whole-number axis from 0 with tidy steps (no repeated 0, 0, 1, 1 labels)."""
    import math
    top = max(1.0, top)
    raw = top / 5
    mag = 10 ** math.floor(math.log10(raw)) if raw >= 1 else 1
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
    step = max(1, int(step))
    hi = step * math.ceil(top * 1.05 / step)
    ax.setRange(0, hi)
    ax.setTickCount(int(hi / step) + 1)
    ax.setLabelFormat("%.0f")


class Chart(QChartView):
    def __init__(self, height: int = 280):
        super().__init__()
        self.setRenderHint(QPainter.Antialiasing)
        self.setMinimumHeight(height)
        self.setStyleSheet(f"background: {theme.PANEL}; border: 1px solid {theme.BORDER}; border-radius: 12px;")
        self.setChart(QChart())

    def _new(self, title: str) -> QChart:
        c = QChart()
        _style_chart(c, title)
        old = self.chart()
        self.setChart(c)
        if old is not None:
            old.deleteLater()
        return c

    def bars(self, title: str, data: list[tuple[str, float]], colour: str = theme.ACCENT,
             horizontal: bool = False, colours: list[str] | None = None) -> None:
        c = self._new(title)
        c.legend().hide()
        if not data:
            c.setTitle(f"{title}  (no data yet)")
            return
        if horizontal:  # biggest at the top
            data = list(reversed(data))
        s = QBarSet("")
        s.setColor(QColor(colour))
        s.setBorderColor(QColor(colour))
        for _, v in data:
            s.append(float(v))
        series = QHorizontalBarSeries() if horizontal else QBarSeries()
        series.append(s)
        series.setBarWidth(0.75)
        c.addSeries(series)
        cats = QBarCategoryAxis()
        cats.append([str(k) for k, _ in data])
        vals = QValueAxis()
        _count_axis(vals, max(float(v) for _, v in data))
        _axis(cats)
        _axis(vals)
        if horizontal:
            c.addAxis(cats, Qt.AlignLeft)
            c.addAxis(vals, Qt.AlignBottom)
        else:
            c.addAxis(cats, Qt.AlignBottom)
            c.addAxis(vals, Qt.AlignLeft)
            if len(data) > 12:
                cats.setLabelsAngle(-60)
        series.attachAxis(cats)
        series.attachAxis(vals)

    def stacked_heat(self, title: str, data: list[tuple[str, dict]]) -> None:
        c = self._new(title)
        if not data:
            c.setTitle(f"{title}  (no data yet)")
            return
        series = QStackedBarSeries()
        for level, name in (("green", "Green"), ("amber", "Amber"), ("red", "Red"), ("none", "Not scanned")):
            s = QBarSet(name)
            col = QColor(HEAT_COLOURS.get(level if level != "none" else None))
            s.setColor(col)
            s.setBorderColor(col)
            for _, d in data:
                s.append(float(d.get(level, 0)))
            series.append(s)
        c.addSeries(series)
        cats = QBarCategoryAxis()
        cats.append([k for k, _ in data])
        vals = QValueAxis()
        _count_axis(vals, max(sum(d.values()) for _, d in data))
        _axis(cats)
        _axis(vals)
        if len(data) > 8:
            cats.setLabelsAngle(-45)
        c.addAxis(cats, Qt.AlignBottom)
        c.addAxis(vals, Qt.AlignLeft)
        series.attachAxis(cats)
        series.attachAxis(vals)
        c.legend().setAlignment(Qt.AlignBottom)

    def pie(self, title: str, data: list[tuple[str, float]], colours: list[str] | None = None) -> None:
        c = self._new(title)
        cols = colours or theme.CHART_SERIES
        paired = [(k, v, cols[i % len(cols)]) for i, (k, v) in enumerate(data) if v]
        if not paired:
            c.setTitle(f"{title}  (no data yet)")
            c.legend().hide()
            return
        series = QPieSeries()
        series.setHoleSize(0.45)
        total = sum(v for _, v, _c in paired)
        for k, v, col in paired:
            sl = series.append(f"{k} ({100 * v / total:.0f}%)", float(v))
            sl.setColor(QColor(col))
            sl.setBorderColor(QColor(theme.PANEL))
        c.addSeries(series)
        c.legend().setAlignment(Qt.AlignRight)

    def scatter(self, title: str, points: list[tuple[float, float, str]]) -> None:
        c = self._new(title)
        if not points:
            c.setTitle(f"{title}  (no data yet)")
            c.legend().hide()
            return
        groups: dict[str, QScatterSeries] = {}
        for level, name in (("green", "Green"), ("amber", "Amber"), ("red", "Red"), ("none", "Not scanned")):
            s = QScatterSeries()
            s.setName(name)
            s.setMarkerSize(6)
            col = QColor(HEAT_COLOURS.get(level if level != "none" else None))
            col.setAlpha(170)
            s.setColor(col)
            s.setBorderColor(col)
            groups[level] = s
        for x, y, lvl in points:
            groups.get(lvl, groups["none"]).append(float(x), float(y) * 100)
        ax, ay = QValueAxis(), QValueAxis()
        ax.setTitleText("BPM")
        ay.setTitleText("Energy")
        ax.setTitleBrush(QBrush(QColor(theme.TEXT_2)))
        ay.setTitleBrush(QBrush(QColor(theme.TEXT_2)))
        ay.setRange(0, 100)
        xs = [p[0] for p in points]
        ax.setRange(max(40, min(xs) - 5), max(xs) + 5)
        _axis(ax)
        _axis(ay)
        c.addAxis(ax, Qt.AlignBottom)
        c.addAxis(ay, Qt.AlignLeft)
        for s in groups.values():
            if s.count():
                c.addSeries(s)
                s.attachAxis(ax)
                s.attachAxis(ay)
        c.legend().setAlignment(Qt.AlignBottom)


def fmt_duration(secs: float | None) -> str:
    if not secs:
        return ""
    secs = int(secs)
    return f"{secs // 60}:{secs % 60:02d}"


def fmt_date(ts: float | None) -> str:
    if not ts:
        return ""
    import time
    return time.strftime("%d %b %Y", time.localtime(ts))
