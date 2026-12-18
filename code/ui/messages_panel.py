"""The messages panel: a list of info, warning and error messages, newest at the bottom."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QGroupBox, QListWidget, QListWidgetItem, QMenu, QStyle, QVBoxLayout

from ui.theme import C

LEVEL_ICON = {
    "info": QStyle.StandardPixmap.SP_MessageBoxInformation,
    "warning": QStyle.StandardPixmap.SP_MessageBoxWarning,
    "error": QStyle.StandardPixmap.SP_MessageBoxCritical,
}


class MessagesPanel(QGroupBox):
    def __init__(self, parent=None):
        super().__init__("Messages", parent)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setIconSize(QSize(16, 16))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)

        layout = QVBoxLayout(self)
        layout.addWidget(self.list)

    def add(self, level, text):
        """Add one message at the bottom of the list. level: "info", "warning" or "error"."""
        item = QListWidgetItem(self.style().standardIcon(LEVEL_ICON[level]), text)
        item.setData(Qt.ItemDataRole.UserRole, level)
        self._colour(item)
        self.list.addItem(item)
        self.list.scrollToBottom()

    def _colour(self, item):
        colour = {"warning": C.WARN, "error": C.BAD}.get(item.data(Qt.ItemDataRole.UserRole), C.TEXT)
        item.setForeground(QColor(colour))

    def update_colours(self):
        """Colour the messages again after the theme changed."""
        for k in range(self.list.count()):
            self._colour(self.list.item(k))

    def add_messages(self, messages):
        """Add a list of engine.Message objects."""
        for m in messages:
            self.add(m.level, m.text)

    def clear(self):
        self.list.clear()

    def _show_menu(self, position):
        # Right-click: copy the selected message, or clear the list.
        menu = QMenu(self)
        item = self.list.itemAt(position)
        copy_action = menu.addAction("Copy")
        copy_action.setEnabled(item is not None)
        clear_action = menu.addAction("Clear all")
        chosen = menu.exec(self.list.viewport().mapToGlobal(position))
        if chosen == copy_action:
            QGuiApplication.clipboard().setText(item.text())
        elif chosen == clear_action:
            self.clear()
