"""Double-clicking a number selects all of it.

Qt selects one "word", and in 1.000 the part after the point is a word of its own. Typing 1.5 over that
gives 1.15. So in every field that holds a number, a double-click selects the whole number.

    select_whole_numbers(widget)     for the text fields and number boxes in a widget, or one field
"""

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QLineEdit


def is_number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False


class _WholeNumber(QObject):
    """Watches the double-clicks in one text field."""

    def __init__(self, field):
        super().__init__(field)          # lives as long as the field
        self.field = field
        self.double_clicked = False
        field.installEventFilter(self)

    def eventFilter(self, field, event):
        kind = event.type()
        if kind == QEvent.Type.MouseButtonDblClick:
            self.double_clicked = True
            QTimer.singleShot(0, self._select)                 # after Qt has selected its word
        elif kind == QEvent.Type.MouseButtonRelease and self.double_clicked:
            self.double_clicked = False
            QTimer.singleShot(0, self._select)                 # again, if the mouse moved a little
        return False                                           # Qt goes on as usual, e.g. for a triple-click

    def _select(self):
        if is_number(self.field.text()):
            self.field.selectAll()


def select_whole_numbers(widget):
    fields = widget.findChildren(QLineEdit)
    if isinstance(widget, QLineEdit):
        fields.append(widget)
    for field in fields:
        _WholeNumber(field)
