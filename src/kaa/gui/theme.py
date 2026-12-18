"""Visual theme: a dark colour palette, a Qt style sheet and simple vector icons.

All colours are defined once here and shared by the widgets and the plot, so
the whole application looks consistent.
"""

from __future__ import annotations

import math

from .qt_compat import (
    ANTIALIASING,
    NO_BRUSH,
    NO_PEN,
    PALETTE_ROLES,
    ROUND_CAP,
    ROUND_JOIN,
    TRANSPARENT,
    QtCore,
    QtGui,
    QtWidgets,
)

# --------------------------------------------------------------------------
# Colours
# --------------------------------------------------------------------------
BG = "#15171c"  # window background
SURFACE = "#1d2027"  # cards
SURFACE_2 = "#252932"  # inputs, table rows
SURFACE_3 = "#2e333d"  # hover
BORDER = "#323743"
TEXT = "#e7e9ee"
TEXT_MUTED = "#8f96a3"
ACCENT = "#4d8dff"
ACCENT_HOVER = "#6ea2ff"
ACCENT_DIM = "#23395f"
SUCCESS = "#3fbf7f"
WARNING = "#f2a93b"
DANGER = "#f06262"

PLOT_BG = "#111317"
PLOT_GRID = "#262a33"
WAVE = "#5b8fd6"
ENVELOPE = "#c9ced8"
THRESHOLD = "#f06262"
CURSOR = "#3fbf7f"
PLAYHEAD = "#ff8a3d"
HIGHLIGHT = (255, 191, 0, 70)
SPACE_COLOR = "#ffffff"
#: Word regions alternate between two faint tints (RGBA) so that neighbouring
#: words stay distinguishable; the overview strip uses stronger versions.
WORD_BANDS = [(77, 141, 255, 30), (167, 123, 255, 30)]
WORD_BANDS_OVERVIEW = [(77, 141, 255, 90), (167, 123, 255, 90)]
WORD_LABEL = "#aab4c8"
VIEW_REGION = (77, 141, 255, 40)
MANUAL_COLOR = "#38d6c9"

#: Colours of the cluster indices (index 1 -> first colour, repeating).
CLUSTER_COLORS = [
    "#4d8dff", "#f2a93b", "#3fbf7f", "#f06262", "#a77bff", "#38c6d9", "#ff7fbf",
    "#c3d64a", "#ff9e5e", "#7fa8ff", "#5fd3a0", "#d68fff", "#ffd15c", "#6fd0ff",
    "#ff8080", "#9fe07f", "#b8a3ff", "#ffb87a", "#62e0d0", "#e0e070",
]


def cluster_color(index: int) -> str:
    return CLUSTER_COLORS[(index - 1) % len(CLUSTER_COLORS)]


STYLE_SHEET = f"""
* {{ color: {TEXT}; }}
QMainWindow, QWidget#central {{ background: {BG}; }}
QWidget {{ font-size: 10pt; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
            padding: 6px 8px; border-radius: 6px; }}

/* ---- Cards ---------------------------------------------------------- */
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#cardTitle {{ color: {TEXT_MUTED}; font-size: 8.5pt; font-weight: 600;
                    letter-spacing: 1px; }}
QLabel#muted, QLabel#hint {{ color: {TEXT_MUTED}; }}
QLabel#hint {{ font-size: 8.5pt; }}
QLabel#fileTitle {{ font-size: 12pt; font-weight: 600; }}
QLabel#good {{ color: {SUCCESS}; }}
QLabel#warn {{ color: {WARNING}; }}

/* ---- Stat tiles ----------------------------------------------------- */
QFrame#tile {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; }}
QLabel#tileTitle {{ color: {TEXT_MUTED}; font-size: 8pt; font-weight: 600; letter-spacing: 1px; }}
QLabel#tileValue {{ font-size: 17pt; font-weight: 600; }}
QLabel#tileSub {{ color: {TEXT_MUTED}; font-size: 8.5pt; }}

/* ---- Tool bar ------------------------------------------------------- */
QToolBar {{ background: {SURFACE}; border: none; border-bottom: 1px solid {BORDER};
            padding: 4px 8px; spacing: 2px; }}
QToolBar::separator {{ background: {BORDER}; width: 1px; margin: 6px 8px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px;
               padding: 5px 8px; }}
QToolButton:hover {{ background: {SURFACE_3}; }}
QToolButton:pressed {{ background: {ACCENT_DIM}; }}
QToolButton:checked {{ background: {ACCENT_DIM}; border-color: {ACCENT}; }}
QToolButton:disabled {{ color: #5b616d; }}

/* ---- Buttons -------------------------------------------------------- */
QPushButton {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 6px;
               padding: 6px 12px; }}
QPushButton:hover {{ background: {SURFACE_3}; }}
QPushButton:pressed {{ background: {ACCENT_DIM}; }}
QPushButton:disabled {{ color: #5b616d; background: {SURFACE}; }}
QPushButton[primary="true"] {{ background: {ACCENT}; border-color: {ACCENT}; color: white;
                               font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[primary="true"]:disabled {{ background: {ACCENT_DIM}; border-color: {ACCENT_DIM};
                                        color: #9aa6bd; }}

/* ---- Inputs --------------------------------------------------------- */
QSpinBox, QDoubleSpinBox, QComboBox {{ background: {SURFACE_2}; border: 1px solid {BORDER};
    border-radius: 6px; padding: 4px 8px; min-height: 18px; }}
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: #5b616d; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT_DIM}; outline: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {BORDER}; background: {SURFACE_2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 4px; background: {SURFACE_3}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 7px;
    background: white; border: 2px solid {ACCENT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HOVER}; }}
QSlider::sub-page:horizontal:disabled {{ background: #4a505c; }}
QSlider::handle:horizontal:disabled {{ border-color: #4a505c; background: #8a909c; }}

/* ---- Table / text --------------------------------------------------- */
QTableWidget {{ background: {SURFACE}; alternate-background-color: {SURFACE_2};
    border: none; gridline-color: transparent; selection-background-color: {ACCENT_DIM};
    selection-color: {TEXT}; outline: none; }}
QTableWidget::item {{ padding: 2px 6px; }}
QHeaderView::section {{ background: {SURFACE}; color: {TEXT_MUTED}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 6px; font-weight: 600; font-size: 8.5pt; }}
QTextEdit {{ background: {PLOT_BG}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 8px; selection-background-color: {ACCENT_DIM}; }}

/* ---- Scrollbars, splitters, menus, status ----------------------------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {SURFACE_3}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #4a505c; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {BG}; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 22px 6px 10px; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACCENT_DIM}; }}
QMenu::item:disabled {{ color: #5b616d; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}
QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {TEXT_MUTED}; }}
QStatusBar QLabel {{ color: {TEXT_MUTED}; padding: 0 8px; }}
QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QMessageBox {{ background: {SURFACE}; }}
"""


def apply_theme(app: QtWidgets.QApplication) -> None:
    """Use the Fusion style with the dark palette and style sheet."""
    app.setStyle("Fusion")
    palette = QtGui.QPalette()
    colors = {
        "Window": BG, "WindowText": TEXT, "Base": SURFACE_2, "AlternateBase": SURFACE,
        "ToolTipBase": SURFACE_2, "ToolTipText": TEXT, "Text": TEXT, "Button": SURFACE_2,
        "ButtonText": TEXT, "BrightText": "#ffffff", "Highlight": ACCENT,
        "HighlightedText": "#ffffff", "PlaceholderText": TEXT_MUTED, "Link": ACCENT,
    }
    for role, color in colors.items():
        palette.setColor(PALETTE_ROLES[role], QtGui.QColor(color))
    app.setPalette(palette)
    font = QtGui.QFont("Segoe UI")
    font.setPointSizeF(10)
    app.setFont(font)
    app.setStyleSheet(STYLE_SHEET)


# --------------------------------------------------------------------------
# Icons: drawn with QPainter, so no image files are needed.
# --------------------------------------------------------------------------

_ICON_SIZE = 48  # drawn large, Qt scales it down crisply


def _pen(color: str, width: float = 4.0) -> QtGui.QPen:
    pen = QtGui.QPen(QtGui.QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(ROUND_CAP)
    pen.setJoinStyle(ROUND_JOIN)
    return pen


def _arrow_arc(p: QtGui.QPainter, clockwise: bool, color: str) -> None:
    """Curved arrow for undo (counter-clockwise) / redo (clockwise)."""
    rect = QtCore.QRectF(10, 12, 28, 26)
    path = QtGui.QPainterPath()
    if clockwise:
        path.arcMoveTo(rect, 200)
        path.arcTo(rect, 200, -230)
        tip, angle = path.currentPosition(), -30.0
    else:
        path.arcMoveTo(rect, -20)
        path.arcTo(rect, -20, 230)
        tip, angle = path.currentPosition(), 210.0
    p.setPen(_pen(color))
    p.drawPath(path)
    # Arrow head.
    for delta in (-50, 50):
        a = math.radians(angle + 180 + delta)
        p.drawLine(tip, QtCore.QPointF(tip.x() + 9 * math.cos(a), tip.y() - 9 * math.sin(a)))


def make_icon(name: str, color: str = TEXT) -> QtGui.QIcon:
    """Return a simple line icon by name."""
    pixmap = QtGui.QPixmap(_ICON_SIZE, _ICON_SIZE)
    pixmap.fill(QtGui.QColor(TRANSPARENT))
    p = QtGui.QPainter(pixmap)
    p.setRenderHint(ANTIALIASING)
    p.setPen(_pen(color))
    p.setBrush(QtGui.QBrush(NO_BRUSH))
    fill = QtGui.QBrush(QtGui.QColor(color))
    P = QtCore.QPointF

    def polygon(*points, filled=True):
        if filled:
            p.setBrush(fill)
        p.drawPolygon(QtGui.QPolygonF([P(x, y) for x, y in points]))
        p.setBrush(QtGui.QBrush(NO_BRUSH))

    if name == "open":
        polygon((6, 14), (19, 14), (23, 19), (42, 19), (42, 38), (6, 38), filled=False)
    elif name == "record":
        p.setPen(QtGui.QPen(NO_PEN))
        p.setBrush(QtGui.QBrush(QtGui.QColor(DANGER)))
        p.drawEllipse(P(24, 24), 12, 12)
    elif name == "stop_record":
        p.setPen(QtGui.QPen(NO_PEN))
        p.setBrush(QtGui.QBrush(QtGui.QColor(DANGER)))
        p.drawRoundedRect(QtCore.QRectF(13, 13, 22, 22), 4, 4)
    elif name == "save":
        p.drawLine(P(24, 8), P(24, 30))
        p.drawLine(P(15, 21), P(24, 30))
        p.drawLine(P(33, 21), P(24, 30))
        p.drawPolyline(QtGui.QPolygonF([P(8, 30), P(8, 40), P(40, 40), P(40, 30)]))
    elif name == "play":
        polygon((15, 10), (38, 24), (15, 38))
    elif name == "play_cursor":
        p.setPen(_pen(CURSOR, 4))
        p.drawLine(P(10, 8), P(10, 40))
        p.setPen(_pen(color))
        polygon((19, 12), (39, 24), (19, 36))
    elif name == "play_range":
        p.drawPolyline(QtGui.QPolygonF([P(12, 10), P(7, 10), P(7, 38), P(12, 38)]))
        p.drawPolyline(QtGui.QPolygonF([P(36, 10), P(41, 10), P(41, 38), P(36, 38)]))
        polygon((18, 15), (32, 24), (18, 33))
    elif name == "stop":
        p.setBrush(fill)
        p.drawRoundedRect(QtCore.QRectF(13, 13, 22, 22), 3, 3)
    elif name in ("zoom_in", "zoom_out"):
        p.drawEllipse(P(21, 21), 12, 12)
        p.drawLine(P(30, 30), P(41, 41))
        p.drawLine(P(15, 21), P(27, 21))
        if name == "zoom_in":
            p.drawLine(P(21, 15), P(21, 27))
    elif name == "fit":
        p.drawLine(P(6, 10), P(6, 38))
        p.drawLine(P(42, 10), P(42, 38))
        p.drawLine(P(12, 24), P(36, 24))
        polygon((12, 24), (19, 18), (19, 30))
        polygon((36, 24), (29, 18), (29, 30))
    elif name == "analyze":
        rect = QtCore.QRectF(10, 10, 28, 28)
        p.drawArc(rect, 90 * 16, 270 * 16)
        polygon((24, 4), (32, 10), (24, 16))
    elif name == "navigate":
        polygon((14, 8), (14, 38), (22, 30), (28, 42), (33, 40), (27, 28), (38, 28), filled=False)
    elif name == "add":
        p.setPen(_pen(MANUAL_COLOR))
        p.drawLine(P(18, 6), P(18, 42))
        p.drawLine(P(28, 16), P(42, 16))
        p.drawLine(P(35, 9), P(35, 23))
    elif name == "remove":
        p.drawLine(P(18, 6), P(18, 42))
        p.setPen(_pen(DANGER))
        p.drawLine(P(28, 10), P(41, 23))
        p.drawLine(P(41, 10), P(28, 23))
    elif name == "space":
        p.drawPolyline(QtGui.QPolygonF([P(7, 22), P(7, 34), P(41, 34), P(41, 22)]))
    elif name == "undo":
        _arrow_arc(p, clockwise=False, color=color)
    elif name == "redo":
        _arrow_arc(p, clockwise=True, color=color)
    elif name == "copy":
        p.drawRoundedRect(QtCore.QRectF(16, 16, 24, 26), 4, 4)
        p.drawPolyline(QtGui.QPolygonF([P(10, 32), P(8, 32), P(8, 6), P(30, 6), P(30, 10)]))
    elif name == "prompt":
        p.drawRoundedRect(QtCore.QRectF(6, 8, 36, 26), 6, 6)
        polygon((14, 34), (14, 42), (22, 34))
        for x in (16, 24, 32):
            p.drawPoint(P(x, 21))
    elif name == "export":
        p.drawLine(P(24, 30), P(24, 8))
        p.drawLine(P(15, 17), P(24, 8))
        p.drawLine(P(33, 17), P(24, 8))
        p.drawPolyline(QtGui.QPolygonF([P(8, 28), P(8, 40), P(40, 40), P(40, 28)]))
    elif name == "listen":
        polygon((8, 19), (16, 19), (26, 10), (26, 38), (16, 29), (8, 29), filled=False)
        p.drawArc(QtCore.QRectF(22, 15, 14, 18), -60 * 16, 120 * 16)
        p.drawArc(QtCore.QRectF(22, 9, 22, 30), -60 * 16, 120 * 16)
    p.end()
    return QtGui.QIcon(pixmap)
