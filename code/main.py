"""Start the power flow tool.

    python main.py                              opens an empty window
    python main.py ../cases/json/ieee14.json    opens that case straight away
"""

import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("EE471")
    app.setApplicationName("Power Flow Analysis")

    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        window.open_case(sys.argv[1])

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
