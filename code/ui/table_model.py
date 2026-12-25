"""Showing (and editing) a pandas DataFrame in a Qt table view."""

import html
import math
import re
from numbers import Integral, Real

import numpy as np
import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QTextDocument
from PySide6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView, QApplication, QComboBox, QHeaderView,
                               QStyle, QStyledItemDelegate, QStyleOptionHeader, QTableView)

from ui.number_fields import select_whole_numbers
from ui.theme import C

SORT_ROLE = Qt.ItemDataRole.UserRole   # role that returns the raw value, used for sorting

# Settings → Tables → Decimal places: None keeps each column's own format.
DECIMALS = None
_FIXED = re.compile(r"\.(\d+)f")


def plain(text):
    """Header text without its markup (P<sub>gen</sub> -> Pgen), e.g. for copying."""
    return html.unescape(re.sub(r"<[^>]+>", "", str(text)))


class DataFrameModel(QAbstractTableModel):
    """Qt model over a DataFrame. Read-only unless `editable` is given.

    headers:  {column name: header text}; columns not listed keep their name.
    formats:  {column name: format string such as "{:.4f}"}; other numbers
              are shown with up to 10 significant digits.
    background: optional function (row, column name) -> QColor or None,
              used to colour cells.
    editable: optional function (column name) -> True if the column can be edited.
              True/False columns are edited with a checkbox, numbers are checked.
    choices:  {column name: function returning the allowed values}; such a column
              is edited with a dropdown (e.g. the buses an element can connect to).
    header_tips: {column name: tooltip of its header}.
    scales:   {column name: factor}; the column is shown and typed in other units
              (e.g. 1000 for kW instead of MW), and stored in its own.
    Header texts may use <sub> and <sup>; DataFrameView draws them.

    Edits change the DataFrame itself. `edited` is emitted after each change,
    `edit_rejected` with the reason when a value is refused.
    """

    edited = Signal(int, str, object, object)    # row, column name, old value, new value
    edit_rejected = Signal(str)                  # why the value was refused

    def __init__(self, df=None, headers=None, formats=None, background=None,
                 editable=None, choices=None, parent=None):
        super().__init__(parent)
        self._df = df
        self.headers = headers or {}
        self.formats = formats or {}
        self.background = background
        self.editable = editable
        self.choices = choices or {}
        self.header_tips = {}
        self.scales = {}
        self.display_texts = {}       # {column: {value: text shown}}, e.g. node_type "b" -> "busbar"

    # --- data ---
    def set_dataframe(self, df):
        self.beginResetModel()
        self._df = df
        self.endResetModel()

    def dataframe(self):
        return self._df

    def column_name(self, column):
        return self._df.columns[column]

    def is_editable(self, column_name):
        return self.editable is not None and self.editable(column_name)

    def rowCount(self, parent=QModelIndex()):
        return 0 if self._df is None or parent.isValid() else len(self._df)

    def columnCount(self, parent=QModelIndex()):
        return 0 if self._df is None or parent.isValid() else len(self._df.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self._df is None:
            return None
        value = self._df.iat[index.row(), index.column()]
        column = self._df.columns[index.column()]

        if isinstance(value, (bool, np.bool_)):
            if role == Qt.ItemDataRole.CheckStateRole:
                return Qt.CheckState.Checked if value else Qt.CheckState.Unchecked
            if role == SORT_ROLE:
                return int(value)
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignCenter
            return None

        if role == Qt.ItemDataRole.DisplayRole:
            return self._format(column, value)
        if role == Qt.ItemDataRole.ToolTipRole:            # a long text may not fit in its column
            return value if isinstance(value, str) and len(value) > 30 else None
        if role == Qt.ItemDataRole.EditRole:
            # the full value, not the rounded display text
            if isinstance(value, Real) and column in self.scales:
                return f"{float(value) * self.scales[column]:.12g}"
            return str(value) if isinstance(value, Real) else value
        if role == Qt.ItemDataRole.ForegroundRole and self.editable is not None \
                and not self.is_editable(column):
            return QColor(C.READ_ONLY)
        if role == SORT_ROLE:
            if isinstance(value, Real) and not isinstance(value, bool):
                return float(value)
            return str(value)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if isinstance(value, Real):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.BackgroundRole and self.background is not None:
            return self.background(index.row(), column)
        return None

    def _format(self, column, value):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return ""
        if column in self.display_texts:
            return self.display_texts[column].get(value, str(value))
        whole = isinstance(value, Integral) and column not in self.scales
        if isinstance(value, Real) and not isinstance(value, bool) and column in self.scales:
            value = float(value) * self.scales[column]
        form = self.formats.get(column)
        if DECIMALS is not None and isinstance(value, Real) and not whole:
            # one number of decimals for every table, but exponents (1.2e-07) and counts stay as they are.
            # In the case data, a number too small for that many decimals (r = 1.4e-05 Ω/km) gets an
            # exponent, so that it doesn't look like zero. (In results such a number is rounding noise.)
            if self.editable is not None and value != 0 and abs(value) < 0.5 * 10.0 ** -DECIMALS:
                form = f"{{:.{max(DECIMALS - 1, 1)}e}}"
            elif form is None:
                form = f"{{:.{DECIMALS}f}}"
            elif not re.search(r"\.0f|e}|g}|d}", form):
                form = _FIXED.sub(f".{DECIMALS}f", form)
        if form is not None:
            text = form.format(value)
            # A tiny negative number (e.g. -1e-9 MW) would show as "-0.00"
            return text[1:] if text.startswith("-") and not any(d in text for d in "123456789") else text
        if whole:
            return str(int(value))
        if isinstance(value, Real):
            return f"{float(value):.6g}"     # editing shows the full value
        return str(value)

    # --- editing ---
    def flags(self, index):
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.isValid() and self._df is not None:
            column = self._df.columns[index.column()]
            if self.is_editable(column):
                if pd.api.types.is_bool_dtype(self._df[column]):
                    flags |= Qt.ItemFlag.ItemIsUserCheckable
                else:
                    flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if not index.isValid() or self._df is None:
            return False
        row, column = index.row(), self._df.columns[index.column()]
        if not self.is_editable(column):
            return False
        old = self._df.iat[row, index.column()]

        if pd.api.types.is_bool_dtype(self._df[column]):
            if role != Qt.ItemDataRole.CheckStateRole:
                return False
            new = Qt.CheckState(value) == Qt.CheckState.Checked
        elif role == Qt.ItemDataRole.EditRole:
            new = self._parse(column, value)
            if new is None:
                return False
            if column == "name" and new != old:
                # elements are found by name (results, Compare), so two must not share one
                if new == "":
                    self.edit_rejected.emit("name: a name can't be empty.")
                    return False
                if new in set(self._df["name"].drop(self._df.index[row])):
                    self.edit_rejected.emit(f"name: '{new}' already exists in this table. Names must be different.")
                    return False
        else:
            return False

        if new == old:
            return False
        if isinstance(new, float) and pd.api.types.is_integer_dtype(self._df[column]):
            self._df[column] = self._df[column].astype(float)   # e.g. 40 MW -> 40.5 MW
        self._df.iat[row, index.column()] = new
        self.dataChanged.emit(index, index)
        self.edited.emit(row, column, old, new)
        return True

    def _parse(self, column, value):
        """The typed text as a value for this column, or None (with edit_rejected) if not allowed."""
        text = str(value).strip()
        if column in self.choices:
            allowed = list(self.choices[column]())
            if text not in allowed:
                self.edit_rejected.emit(f"{column}: '{text}' is not one of the allowed values.")
                return None
            return text
        if pd.api.types.is_numeric_dtype(self._df[column]):
            try:
                number = float(text)
            except ValueError:
                self.edit_rejected.emit(f"{column}: '{text}' is not a number.")
                return None
            if not math.isfinite(number):
                self.edit_rejected.emit(f"{column}: '{text}' is not a finite number.")
                return None
            if column in self.scales:
                number /= self.scales[column]        # typed in kW, kept in MW
            if pd.api.types.is_integer_dtype(self._df[column]) and number.is_integer():
                return int(number)
            return number
        return text

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if self._df is None:
            return None
        if role == Qt.ItemDataRole.ToolTipRole and orientation == Qt.Orientation.Horizontal:
            return self.header_tips.get(self._df.columns[section])
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            name = self._df.columns[section]
            return self.headers.get(name, str(name))
        return str(section + 1)

    def refresh(self):
        """Show the data again after a change of headers, units or decimals."""
        if self._df is not None and len(self._df.columns):
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self._df.columns) - 1)
            if len(self._df):
                self.dataChanged.emit(self.index(0, 0), self.index(len(self._df) - 1, len(self._df.columns) - 1))


class RichHeader(QHeaderView):
    """A horizontal header that draws <sub> and <sup> in its texts (P<sub>gen</sub>)."""

    PAD = 8

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)

    def _text(self, logical):
        model = self.model()
        return "" if model is None else str(model.headerData(logical, self.orientation()) or "")

    def _document(self, text):
        doc = QTextDocument()
        doc.setDefaultFont(self.font())
        doc.setDocumentMargin(0)
        colour = self.palette().color(self.foregroundRole()).name()
        doc.setHtml(f'<span style="color:{colour}; white-space:pre">{text}</span>')
        return doc

    def paintSection(self, painter, rect, logical):
        text = self._text(logical)
        if "<" not in text:
            super().paintSection(painter, rect, logical)
            return
        option = QStyleOptionHeader()
        self.initStyleOptionForIndex(option, logical)
        option.rect = rect
        option.text = ""
        painter.save()
        self.style().drawControl(QStyle.ControlElement.CE_Header, option, painter, self)
        painter.restore()
        doc = self._document(text)
        painter.save()
        size = doc.size()
        left = rect.left() + self.PAD if option.textAlignment & Qt.AlignmentFlag.AlignLeft \
            else rect.left() + max(self.PAD, (rect.width() - size.width()) / 2)
        painter.translate(left, rect.top() + (rect.height() - size.height()) / 2)
        painter.setClipRect(0, 0, rect.width() - self.PAD, rect.height())
        doc.drawContents(painter)
        painter.restore()

    def sectionSizeFromContents(self, logical):
        text = self._text(logical)
        size = super().sectionSizeFromContents(logical)
        if "<" not in text:
            return size
        plain_size = super().sectionSizeFromContents(logical)
        doc = self._document(text)
        width = int(doc.idealWidth()) + 2 * self.PAD + 14          # room for the sort arrow
        return QSize(max(width, 20), max(plain_size.height(), int(doc.size().height()) + 6))


class ChoiceDelegate(QStyledItemDelegate):
    """Edits a column that has `choices` with a dropdown; other columns with a text field."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def _source(self, index):
        return self.view.proxy.mapToSource(index)

    def createEditor(self, parent, option, index):
        model = self.view.source_model
        column = model.column_name(self._source(index).column())
        if column in model.choices:
            combo = QComboBox(parent)
            combo.addItems([str(v) for v in model.choices[column]()])
            # Picking an item finishes the edit, so it counts at once (e.g. for F5 straight after)
            combo.activated.connect(lambda _, editor=combo: self._finish(editor))
            return combo
        editor = super().createEditor(parent, option, index)
        select_whole_numbers(editor)
        return editor

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            editor.setCurrentText(str(index.data(Qt.ItemDataRole.EditRole)))
            editor.showPopup()
        else:
            super().setEditorData(editor, index)

    def _finish(self, editor):
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)
        else:
            super().setModelData(editor, model, index)


class DataFrameView(QTableView):
    """Table view for a DataFrameModel: sortable by clicking a header,
    and Ctrl+C copies the selected cells (tab separated, pastes into Excel).

    front_columns are shown first (only on screen; the DataFrame keeps its order).
    """

    def __init__(self, model, stretch_last=True, front_columns=(), parent=None):
        super().__init__(parent)
        self.setHorizontalHeader(RichHeader(self))
        self.source_model = model
        self.front_columns = list(front_columns)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(model)
        self.proxy.setSortRole(SORT_ROLE)
        self.setModel(self.proxy)

        # keep the file order until a header is clicked
        self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.setSortingEnabled(True)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        if model.editable is None:
            self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        else:
            self.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                 | QAbstractItemView.EditTrigger.EditKeyPressed
                                 | QAbstractItemView.EditTrigger.AnyKeyPressed)
            self.setItemDelegate(ChoiceDelegate(self))
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setStretchLastSection(stretch_last)
        # Column widths from the first 200 rows (Qt's default is 1000): quicker for a large case
        self.horizontalHeader().setResizeContentsPrecision(200)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.fit_rows()
        model.modelReset.connect(self._fit_columns)

    def fit_rows(self):
        """Row height for the font size in Settings."""
        self.verticalHeader().setDefaultSectionSize(max(22, self.fontMetrics().height() + 8))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.FontChange:
            self.fit_rows()

    def _fit_columns(self):
        header = self.horizontalHeader()
        df = self.source_model.dataframe()
        if df is not None:
            # Put the front columns first, after "id" (moving header sections changes only the view).
            target = 1 if "id" in df.columns else 0
            for name in self.front_columns:
                if name in df.columns:
                    header.moveSection(header.visualIndex(list(df.columns).index(name)), target)
                    target += 1
        # Fit the column widths to the contents, but keep them readable.
        self.resizeColumnsToContents()
        header = self.horizontalHeader()
        for c in range(header.count()):
            header.resizeSection(c, max(60, min(header.sectionSize(c) + 12, 260)))

    def commit_open_editor(self):
        """Saves an edit that is still open in a cell. A shortcut such as F5 doesn't take the
        focus out of the cell, so without this the run would use the old value."""
        editor = QApplication.focusWidget()
        while editor is not None and editor.parentWidget() is not self.viewport():
            editor = editor.parentWidget()
        if editor is not None and self.state() == QAbstractItemView.State.EditingState:
            self.commitData(editor)
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selection()
            return
        super().keyPressEvent(event)

    def copy_selection(self):
        indexes = self.selectedIndexes()
        if not indexes:
            return
        rows = sorted({i.row() for i in indexes})
        cols = sorted({i.column() for i in indexes})
        cells = {(i.row(), i.column()): i.data() or "" for i in indexes}
        header = [plain(self.model().headerData(c, Qt.Orientation.Horizontal)) for c in cols]
        lines = ["\t".join(header)]
        for r in rows:
            lines.append("\t".join(str(cells.get((r, c), "")) for c in cols))
        QGuiApplication.clipboard().setText("\n".join(lines))
