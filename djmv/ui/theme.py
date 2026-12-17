"""Colours and the Qt style sheet: a dark, calm theme that suits a DJ booth."""
from __future__ import annotations

BG = "#14161b"
PANEL = "#1c1f26"
PANEL_2 = "#232731"
BORDER = "#2e3340"
TEXT = "#e6e8ee"
TEXT_2 = "#a2a8b8"
MUTED = "#6c7386"
ACCENT = "#7c5cff"
ACCENT_2 = "#20c4cb"
GREEN = "#2ecc71"
AMBER = "#f5a623"
RED = "#e74c3c"

CHART_SERIES = ["#7c5cff", "#20c4cb", "#f5a623", "#e74c3c", "#2ecc71", "#ff6fb5", "#4aa3ff",
                "#c3e86b", "#ffb36b", "#a78bfa", "#5eead4", "#94a3b8"]

QSS = f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#Page, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {BG}; }}
QWidget#Sidebar {{ background: {PANEL}; border-right: 1px solid {BORDER}; }}
QLabel#Brand {{ font-size: 15pt; font-weight: 700; color: {TEXT}; padding: 18px 16px 2px 16px; }}
QLabel#BrandSub {{ color: {MUTED}; padding: 0 16px 14px 16px; font-size: 9pt; }}
QLabel#NavSection {{ color: {MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; padding: 12px 18px 3px 18px; }}
QScrollArea#NavScroll, QScrollArea#NavScroll > QWidget > QWidget {{ background: {PANEL}; }}
QPushButton#Nav {{
    text-align: left; padding: 7px 16px; border: none; border-radius: 8px; margin: 0px 8px;
    background: transparent; color: {TEXT_2}; font-size: 10.5pt;
}}
QPushButton#Nav:hover {{ background: {PANEL_2}; color: {TEXT}; }}
QPushButton#Nav:checked {{ background: {ACCENT}; color: white; font-weight: 600; }}
QLabel#PageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#PageSub {{ color: {TEXT_2}; }}
QLabel#Section {{ font-size: 11.5pt; font-weight: 600; padding-top: 6px; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Hint {{ color: {TEXT_2}; background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 10px; }}
QLabel#Warn {{ color: #1b1300; background: {AMBER}; border-radius: 8px; padding: 10px; font-weight: 600; }}
QFrame#Card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}
QLabel#CardValue {{ font-size: 20pt; font-weight: 700; }}
QLabel#CardLabel {{ color: {TEXT_2}; }}
QPushButton {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {MUTED}; border-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #8f74ff; }}
QPushButton#Primary:disabled {{ background: {PANEL_2}; border-color: {BORDER}; color: {MUTED}; }}
QPushButton#Danger {{ background: transparent; border: 1px solid {RED}; color: {RED}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 8px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; }}
QTableView, QTreeView, QListWidget, QTreeWidget {{
    background: {PANEL}; alternate-background-color: #20232b; border: 1px solid {BORDER}; border-radius: 10px;
    gridline-color: {BORDER}; selection-background-color: #3a2f73; selection-color: white;
}}
QHeaderView::section {{
    background: {PANEL_2}; color: {TEXT_2}; border: none; border-bottom: 1px solid {BORDER};
    padding: 6px 8px; font-weight: 600;
}}
QProgressBar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; height: 18px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 7px; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {TEXT_2}; padding: 8px 14px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 10px; margin-top: 14px; padding: 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {TEXT_2}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QStatusBar {{ background: {PANEL}; color: {TEXT_2}; border-top: 1px solid {BORDER}; }}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid {BORDER}; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background: {ACCENT}; }}
"""


def palette():
    """The theme as a Qt palette.

    The style sheet colours most widgets, but dialogs, message boxes and the boxes of tick boxes
    take their background from the palette. Without this they use Fusion's light palette, so the
    light theme text is hard to read on them when Windows is in light mode.
    """
    from PySide6.QtGui import QColor, QPalette

    pal = QPalette()
    roles = {
        QPalette.Window: BG, QPalette.WindowText: TEXT, QPalette.Base: PANEL, QPalette.AlternateBase: PANEL_2,
        QPalette.Text: TEXT, QPalette.BrightText: "#ffffff", QPalette.Button: PANEL_2, QPalette.ButtonText: TEXT,
        QPalette.Highlight: ACCENT, QPalette.HighlightedText: "#ffffff", QPalette.ToolTipBase: PANEL_2,
        QPalette.ToolTipText: TEXT, QPalette.PlaceholderText: MUTED, QPalette.Link: ACCENT_2,
        QPalette.LinkVisited: ACCENT, QPalette.Light: BORDER, QPalette.Midlight: PANEL_2, QPalette.Mid: BORDER,
        QPalette.Dark: "#0e0f13", QPalette.Shadow: "#000000",
    }
    for role, colour in roles.items():
        pal.setColor(role, QColor(colour))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(MUTED))
    pal.setColor(QPalette.Disabled, QPalette.Highlight, QColor(PANEL_2))
    return pal


def apply(app) -> None:
    """Give the whole app the dark theme: Fusion style, the dark palette and the style sheet."""
    app.setStyle("Fusion")
    app.setPalette(palette())
    app.setStyleSheet(QSS)
