"""Plots in windows of their own: the "Pop out" button in the toolbar of every plot."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class PopOut(QWidget):
    """The place of a plot in the main window. It shows the plot, or a note while the plot is in
    its own window.

    The plot is moved, not copied. So it keeps the choices made in it, and it follows every run
    and the light or dark mode wherever it is.
    """

    def __init__(self, content, name, toolbar=None, size=(900, 640)):
        """content: the widget to move. toolbar: its PlotToolbar, if content.toolbar isn't it.
        size: of the window the first time, in pixels. After that the window remembers its own."""
        super().__init__()
        self.content = content
        self.toolbar = toolbar if toolbar is not None else content.toolbar
        self.size_wanted = size
        self.popped_out = False
        self.plot_window = PlotWindow(name, self)

        text = QLabel("This plot is in its own window.")
        text.setObjectName("muted")
        show_button = QPushButton("Show the window")
        show_button.clicked.connect(self.pop_out)
        back_button = QPushButton("Put it back here")
        back_button.clicked.connect(self.put_back)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(show_button)
        buttons.addWidget(back_button)
        buttons.addStretch()
        self.note = QWidget()
        note_layout = QVBoxLayout(self.note)
        note_layout.addStretch()
        note_layout.addWidget(text, alignment=Qt.AlignmentFlag.AlignCenter)
        note_layout.addLayout(buttons)
        note_layout.addStretch()
        self.note.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(content)
        layout.addWidget(self.note)
        self.toolbar.add_pop_out(self._toggle)

    def _toggle(self):
        if self.popped_out:
            self.put_back()
        else:
            self.pop_out()

    def pop_out(self):
        """Move the plot to its window, or bring that window to the front if it is there already."""
        if not self.popped_out:
            self.popped_out = True
            self.plot_window.layout().addWidget(self.content)      # this also takes it out of here
            self.content.show()                                    # a widget that is moved gets hidden
            self.note.show()
            self.toolbar.show_popped_out(True)
            if self.size_wanted is not None:
                room = self.screen().availableGeometry()
                width, height = self.size_wanted
                self.plot_window.resize(min(width, int(0.9 * room.width())), min(height, int(0.85 * room.height())))
                self.size_wanted = None
        if self.plot_window.isMinimized():
            self.plot_window.showNormal()
        self.plot_window.show()
        self.plot_window.raise_()
        self.plot_window.activateWindow()

    def put_back(self):
        """Move the plot back to its place in the main window."""
        if not self.popped_out:
            return
        self.popped_out = False
        self.note.hide()
        self.layout().insertWidget(0, self.content)
        self.content.show()
        self.toolbar.show_popped_out(False)
        self.plot_window.hide()


class PlotWindow(QWidget):
    """The window of a plot that was popped out. Closing it (or Esc) puts the plot back."""

    def __init__(self, name, place):
        super().__init__()                # no parent, so that it can go behind the main window too
        self.place = place
        self.setWindowTitle(f"{name} – PowerFlow IQ")
        self.setBackgroundRole(QPalette.ColorRole.Base)            # like the page the plot comes from
        self.setAutoFillBackground(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        QShortcut(QKeySequence("Esc"), self, activated=self.close)

    def closeEvent(self, event):
        self.place.put_back()
        super().closeEvent(event)
