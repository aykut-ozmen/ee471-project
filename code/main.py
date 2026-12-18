"""Start PowerFlow IQ, the power flow tool.

    python main.py                              opens an empty window
    python main.py ../cases/json/ieee14.json    opens that case straight away (an .xlsx workbook works too)
"""

import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import apply_theme


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("EE471")
    app.setApplicationName("PowerFlow IQ")
    apply_theme(app)

    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        window.open_case(sys.argv[1])

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
