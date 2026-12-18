"""The look of the program: Qt's Fusion style with our own colours and a stylesheet.

Fusion looks the same on every computer (the default Windows style differs between
Windows 10 and 11). LIGHT and DARK are the only places to change the look.

Other files use the colours as C.NAME at the moment they draw something, for example
C.BAD, so that they always get the colours that are in use.
"""

import tempfile
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

LIGHT = {
    "ACCENT": "#1565c0",          # blue: selected tab, focused fields
    "PRIMARY": "#1565c0",         # the Run buttons
    "PRIMARY_HOVER": "#0d47a1",
    "PRIMARY_DISABLED": "#9aa7b6",
    "WINDOW": "#f3f5f8",          # background behind the boxes
    "SURFACE": "#ffffff",         # boxes, tables, fields
    "RAISED": "#f8fafc",          # tiles, every second table row
    "BORDER": "#d9dee5",
    "GRID": "#e8ebef",            # lines between table cells
    "TEXT": "#1f2933",
    "MUTED": "#6b7480",           # captions and secondary text
    "DISABLED": "#9aa3ad",
    "HEADER": "#f0f2f5",          # table headers
    "SELECTION": "#d6e6fa",
    "READ_ONLY": "#7b8491",       # cells that can't be edited
    # states
    "GOOD": "#2e7d32",
    "BAD": "#c62828",
    "WARN": "#b26a00",
    "BADGE_GOOD": "#2e7d32",      # behind white text in the status line
    "BADGE_BAD": "#c62828",
    "BADGE_WARN": "#b26a00",
    "BADGE_NEUTRAL": "#6f7986",
    "BADGE_BUSY": "#1565c0",
    "BAD_BACKGROUND": "#ffcdd2",  # behind a value that is outside its limits
    "WARN_BACKGROUND": "#ffe4bd",
    "NOTE_BACKGROUND": "#e3eefb",
    # plots
    "PLOT_V": "#1565c0",          # |V|, and version B in a comparison
    "PLOT_ANGLE": "#2e7d32",
    "PLOT_OLD": "#8a94a1",        # version A in a comparison
    "PLOT_LIMIT": "#757575",
    "PLOT_GRID": "#b0b0b0",
    # line colours for several buses in one plot, in this fixed order
    "SERIES": ["#1565c0", "#d9660a", "#2e8b57", "#8e44ad", "#b8860b", "#c2356b", "#0f8b8d", "#6b4f3a"],
    # heatmaps: grey for zero, and from weak to strong reds and blues
    "REDS": ["#fbd9d7", "#f4b3b0", "#ea8784", "#da5653", "#b3282a", "#7d1517"],
    "ZERO": "#eef0f3",
    "BLUES": ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#1757ac", "#0e3d7e"],
}

DARK = {
    "ACCENT": "#4c9df3",
    "PRIMARY": "#1f6fc4",
    "PRIMARY_HOVER": "#2c80d8",
    "PRIMARY_DISABLED": "#3a4653",
    "WINDOW": "#15191e",
    "SURFACE": "#1e2329",
    "RAISED": "#242a31",
    "BORDER": "#353d47",
    "GRID": "#2c333c",
    "TEXT": "#e3e7ec",
    "MUTED": "#9aa5b1",
    "DISABLED": "#69737e",
    "HEADER": "#272e36",
    "SELECTION": "#28476a",
    "READ_ONLY": "#8d97a3",
    "GOOD": "#5cb860",
    "BAD": "#f07470",
    "WARN": "#e8a33d",
    "BADGE_GOOD": "#2e7d32",
    "BADGE_BAD": "#c62828",
    "BADGE_WARN": "#a86200",
    "BADGE_NEUTRAL": "#5d6773",
    "BADGE_BUSY": "#1f6fc4",
    "BAD_BACKGROUND": "#5c2b2e",
    "WARN_BACKGROUND": "#57411f",
    "NOTE_BACKGROUND": "#22364d",
    "PLOT_V": "#4c9df3",
    "PLOT_ANGLE": "#5cb860",
    "PLOT_OLD": "#8d97a3",
    "PLOT_LIMIT": "#9aa5b1",
    "PLOT_GRID": "#7a8591",
    "SERIES": ["#4c9df3", "#f0883e", "#4fb286", "#b88ae6", "#d4b13f", "#ec6f9e", "#3fb8ba", "#b89a82"],
    "REDS": ["#4a2b2e", "#6e3235", "#984043", "#c25552", "#e5766f", "#fbaaa3"],
    "ZERO": "#2a3038",
    "BLUES": ["#23374f", "#244d78", "#2a69a8", "#3d8bd8", "#6fb1f2", "#b5d8fb"],
}


class Colours:
    """The colours in use, as attributes: C.TEXT, C.BAD, ..."""

    def __init__(self, colours):
        self.use(colours)

    def use(self, colours):
        self.__dict__.update(colours)
        self.colours = colours            # the whole set, to apply it again


C = Colours(LIGHT)


@contextmanager
def light_colours():
    """Use the light colours for a moment: plots are always saved on white, for slides and reports."""
    in_use = dict(C.__dict__)
    C.use(LIGHT)
    try:
        yield
    finally:
        C.use(in_use)

BADGE_STYLE = ("QLabel {{ background: {bg}; color: white; font-weight: bold; padding: 2px 10px; "
               "border-radius: 3px; }}")

STYLESHEET = """
QMainWindow, QDialog {{ background: {WINDOW}; }}

QGroupBox {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 6px;
    margin-top: 22px;
    padding: 8px 8px 8px 8px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 2px;
    top: 2px;
    color: {TEXT};
}}
QGroupBox QLabel, QGroupBox QCheckBox {{ font-weight: normal; }}

QPushButton {{
    background: {SURFACE};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 5px 12px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {DISABLED}; }}
QPushButton#primary {{
    background: {PRIMARY};
    color: white;
    border: none;
    font-weight: 600;
    padding: 7px 14px;
}}
QPushButton#primary:hover {{ background: {PRIMARY_HOVER}; }}
QPushButton#primary:disabled {{ background: {PRIMARY_DISABLED}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 3px 6px;
    min-height: 20px;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox::down-arrow {{ image: url({ARROW}); width: 10px; height: 6px; }}
QComboBox::down-arrow:disabled {{ image: url({ARROW_DISABLED}); }}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background: {WINDOW};
    color: {DISABLED};
}}

/* checkboxes, also in tables and lists: Fusion's own are almost invisible on a dark background */
QCheckBox::indicator, QTableView::indicator, QListWidget::indicator {{
    width: 13px;
    height: 13px;
    border: 1px solid {MUTED};
    border-radius: 3px;
    background: {SURFACE};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QTableView::indicator:checked, QListWidget::indicator:checked {{
    background: {PRIMARY};
    border-color: {PRIMARY};
    image: url({CHECK});
}}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; background: {WINDOW}; }}
QCheckBox::indicator:checked:disabled {{ background: {PRIMARY_DISABLED}; border-color: {PRIMARY_DISABLED}; }}

/* radio buttons (Settings, New case): a ring, filled with the accent when chosen */
QRadioButton {{ spacing: 6px; }}
QRadioButton::indicator {{
    width: 12px;
    height: 12px;
    border: 1px solid {MUTED};
    border-radius: 7px;
    background: {SURFACE};
}}
QRadioButton::indicator:hover {{ border-color: {ACCENT}; }}
QRadioButton::indicator:checked {{
    width: 6px;
    height: 6px;
    border: 4px solid {PRIMARY};
    border-radius: 7px;
    background: #ffffff;
}}

/* the list of pages in Settings */
QListWidget#settingsPages {{ border: none; background: transparent; outline: none; }}
QListWidget#settingsPages::item {{ padding: 6px 10px; border-radius: 4px; margin: 1px 0; }}
QListWidget#settingsPages::item:selected {{ background: {PRIMARY}; color: #ffffff; }}
QListWidget#settingsPages::item:hover:!selected {{ background: {RAISED}; }}

QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 4px;
    top: -1px;
    background: {SURFACE};
}}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 6px 9px;
    border: none;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

/* the pages on the right: Results, N-1 sweep, Load sweep, Compare */
QTabWidget#pages::pane {{ border: 1px solid {BORDER}; border-radius: 6px; top: -1px; background: {SURFACE}; }}
QTabBar#pageBar::tab {{
    color: {MUTED};
    font-weight: 600;
    padding: 6px 14px;
    border: 1px solid transparent;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabBar#pageBar::tab:selected {{
    color: {ACCENT};
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-bottom: 1px solid {SURFACE};
}}

QTableView, QListWidget, QTextBrowser {{
    background: {SURFACE};
    alternate-background-color: {RAISED};
    color: {TEXT};
    border: 1px solid {BORDER};
    gridline-color: {GRID};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background: {HEADER};
    color: {TEXT};
    border: none;
    border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER};
    padding: 4px 6px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: {HEADER}; border: none; }}

QProgressBar {{
    background: {HEADER};
    border: 1px solid {BORDER};
    border-radius: 4px;
    text-align: center;
    color: {TEXT};
    min-height: 18px;
}}
QProgressBar::chunk {{ background: {SELECTION}; border-radius: 3px; }}

QFrame#tile {{
    background: {RAISED};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
QLabel#tileCaption {{ color: {MUTED}; font-size: {SMALL_PT}pt; }}
QLabel#tileValue {{ color: {TEXT}; font-size: {VALUE_PT}pt; font-weight: 600; }}
QLabel#tileSub {{ color: {MUTED}; font-size: {SMALL_PT}pt; }}
QLabel#summaryTitle {{ font-size: {TITLE_PT}pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#note {{ background: {NOTE_BACKGROUND}; color: {TEXT}; border-radius: 4px; padding: 6px 8px; }}
QLabel#problem {{ color: {BAD}; }}

QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; }}
QStatusBar::item {{ border: none; }}
QSplitter::handle {{ background: transparent; }}
QToolTip {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


def _small_image(name, colour, width, height, points, filled):
    """A small PNG for the stylesheet, drawn once and kept in the temp folder.
    (Stylesheets need an image file; drawing it here avoids shipping one.)"""
    path = Path(tempfile.gettempdir()) / f"powerflow_{name}_{colour.lstrip('#')}.png"
    if not path.exists():
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPolygonF([QPointF(x, y) for x, y in points])
        if filled:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            painter.drawPolygon(shape)
        else:
            painter.setPen(QPen(QColor(colour), 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline(shape)
        painter.end()
        pixmap.save(str(path), "PNG")
    return path.as_posix()


def _arrow_image(colour):
    return _small_image("arrow", colour, 20, 12, [(2, 2), (18, 2), (10, 10)], filled=True)


# Settings → General → Window font size, in points. Medium is the usual size on Windows.
FONT_POINTS = {"Small": 8.0, "Medium": 9.0, "Large": 10.5, "Extra large": 12.0}
FONT_SCALE = 1.0               # size chosen / Medium
_FIXED_WIDTHS = []             # (widget, width in pixels at Medium)


def fixed_width(widget, pixels):
    """setFixedWidth that follows the font size in Settings."""
    _FIXED_WIDTHS.append((widget, pixels))
    widget.setFixedWidth(round(pixels * FONT_SCALE))


def set_font_size(app: QApplication, name):
    """Change the font size of the whole window (Settings → General)."""
    global FONT_SCALE
    points = FONT_POINTS.get(name, FONT_POINTS["Medium"])
    FONT_SCALE = points / FONT_POINTS["Medium"]
    font = app.font()
    font.setPointSizeF(points)
    app.setFont(font)
    for widget, pixels in list(_FIXED_WIDTHS):
        try:
            widget.setFixedWidth(round(pixels * FONT_SCALE))
        except RuntimeError:                       # the widget was deleted
            _FIXED_WIDTHS.remove((widget, pixels))
    apply_theme(app, C.colours)                    # the tiles have their own sizes


def apply_theme(app: QApplication, colours=LIGHT):
    """Use Fusion with our palette and stylesheet for the whole program."""
    C.use(colours)
    app.setStyle("Fusion")

    role = QPalette.ColorRole
    palette = QPalette()
    for which, colour in {
        role.Window: C.WINDOW, role.WindowText: C.TEXT, role.Base: C.SURFACE, role.AlternateBase: C.RAISED,
        role.Text: C.TEXT, role.Button: C.SURFACE, role.ButtonText: C.TEXT, role.Highlight: C.PRIMARY,
        role.HighlightedText: "#ffffff", role.ToolTipBase: C.SURFACE, role.ToolTipText: C.TEXT,
        role.PlaceholderText: C.MUTED,
    }.items():
        palette.setColor(which, QColor(colour))
    for which in (role.Text, role.ButtonText, role.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, which, QColor(C.DISABLED))
    app.setPalette(palette)
    names = {name: value for name, value in colours.items() if isinstance(value, str)}
    sizes = {"SMALL_PT": f"{8 * FONT_SCALE:.1f}", "VALUE_PT": f"{13 * FONT_SCALE:.1f}",
             "TITLE_PT": f"{11 * FONT_SCALE:.1f}"}
    app.setStyleSheet(STYLESHEET.format(**names, **sizes, ARROW=_arrow_image(C.MUTED),
                                        ARROW_DISABLED=_arrow_image(C.DISABLED),
                                        CHECK=_small_image("check", "#ffffff", 26, 26, [(6, 13.5), (11, 18.5), (20, 8)],
                                                           filled=False)))
