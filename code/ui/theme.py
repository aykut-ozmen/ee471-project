"""The look of the program: Qt's Fusion style with our own colours and a stylesheet.

Fusion looks the same on every computer (the default Windows style differs between
Windows 10 and 11). The colours below are the only place to change the look.
"""

import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

ACCENT = "#1565c0"          # blue: Run button, selected tab, focused fields
ACCENT_DARK = "#0d47a1"
WINDOW = "#f3f5f8"          # background behind the boxes
SURFACE = "#ffffff"         # boxes, tables, fields
BORDER = "#d9dee5"
TEXT = "#1f2933"
MUTED = "#6b7480"           # captions and secondary text
HEADER = "#f0f2f5"          # table headers
SELECTION = "#d6e6fa"

GOOD = "#2e7d32"
BAD = "#c62828"
WARN = "#b26a00"

STYLESHEET = f"""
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
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 5px 12px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton#primary {{
    background: {ACCENT};
    color: white;
    border: none;
    font-weight: 600;
    padding: 7px 14px;
}}
QPushButton#primary:hover {{ background: {ACCENT_DARK}; }}
QPushButton#primary:disabled {{ background: #9aa7b6; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 3px 6px;
    min-height: 20px;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox::down-arrow {{ image: url(@ARROW@); width: 10px; height: 6px; }}
QComboBox::down-arrow:disabled {{ image: url(@ARROW_DISABLED@); }}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background: {WINDOW};
    color: #9aa3ad;
}}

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

QTableView, QListWidget {{
    background: {SURFACE};
    alternate-background-color: #f8fafc;
    border: 1px solid {BORDER};
    gridline-color: #e8ebef;
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background: {HEADER};
    color: {TEXT};
    border: none;
    border-right: 1px solid #e3e7ec;
    border-bottom: 1px solid {BORDER};
    padding: 4px 6px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: {HEADER}; border: none; }}

QFrame#tile {{
    background: #f8fafc;
    border: 1px solid #e3e7ec;
    border-radius: 6px;
}}
QLabel#tileCaption {{ color: {MUTED}; font-size: 8pt; }}
QLabel#tileValue {{ color: {TEXT}; font-size: 13pt; font-weight: 600; }}
QLabel#tileSub {{ color: {MUTED}; font-size: 8pt; }}
QLabel#muted {{ color: {MUTED}; }}

QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; }}
QStatusBar::item {{ border: none; }}
QSplitter::handle {{ background: transparent; }}
QToolTip {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


def _arrow_image(colour):
    """A small down-arrow PNG for dropdowns, drawn once and kept in the temp folder.
    (Stylesheets need an image file for the arrow; drawing it here avoids shipping one.)"""
    path = Path(tempfile.gettempdir()) / f"powerflow_arrow_{colour.lstrip('#')}.png"
    if not path.exists():
        pixmap = QPixmap(20, 12)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colour))
        painter.drawPolygon(QPolygonF([QPointF(2, 2), QPointF(18, 2), QPointF(10, 10)]))
        painter.end()
        pixmap.save(str(path), "PNG")
    return path.as_posix()


def apply_theme(app: QApplication):
    """Use Fusion with our palette and stylesheet for the whole program."""
    app.setStyle("Fusion")

    palette = QPalette()
    colours = {
        QPalette.ColorRole.Window: WINDOW,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: "#f8fafc",
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: SURFACE,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: MUTED,
    }
    for role, colour in colours.items():
        palette.setColor(role, QColor(colour))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#9aa3ad"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#9aa3ad"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET.replace("@ARROW@", _arrow_image(MUTED))
                                .replace("@ARROW_DISABLED@", _arrow_image("#b8c0c9")))
