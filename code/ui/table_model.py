"""Showing a pandas DataFrame in a Qt table view."""

import math
from numbers import Integral, Real

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView

SORT_ROLE = Qt.ItemDataRole.UserRole   # role that returns the raw value, used for sorting


class DataFrameModel(QAbstractTableModel):
    """Read-only Qt model over a DataFrame.

    headers:  {column name: header text}; columns not listed keep their name.
    formats:  {column name: format string such as "{:.4f}"}; other numbers
              are shown with up to 10 significant digits.
    background: optional function (row, column name) -> QColor or None,
              used to colour cells.
    """

    def __init__(self, df=None, headers=None, formats=None, background=None, parent=None):
        super().__init__(parent)
        self._df = df
        self.headers = headers or {}
        self.formats = formats or {}
        self.background = background

    # --- data ---
    def set_dataframe(self, df):
        self.beginResetModel()
        self._df = df
        self.endResetModel()

    def dataframe(self):
        return self._df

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
        if column in self.formats:
            return self.formats[column].format(value)
        if isinstance(value, Integral):
            return str(int(value))
        if isinstance(value, Real):
            return f"{float(value):.10g}"
        return str(value)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole or self._df is None:
            return None
        if orientation == Qt.Orientation.Horizontal:
            name = self._df.columns[section]
            return self.headers.get(name, str(name))
        return str(section + 1)


class DataFrameView(QTableView):
    """Table view for a DataFrameModel: sortable by clicking a header,
    and Ctrl+C copies the selected cells (tab separated, pastes into Excel)."""

    def __init__(self, model, stretch_last=True, parent=None):
        super().__init__(parent)
        self.source_model = model
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(model)
        self.proxy.setSortRole(SORT_ROLE)
        self.setModel(self.proxy)

        # keep the file order until a header is clicked
        self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.setSortingEnabled(True)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setStretchLastSection(stretch_last)
        self.verticalHeader().setDefaultSectionSize(22)
        model.modelReset.connect(self._fit_columns)

    def _fit_columns(self):
        # Fit the column widths to the contents, but keep them readable.
        self.resizeColumnsToContents()
        header = self.horizontalHeader()
        for c in range(header.count()):
            header.resizeSection(c, max(60, min(header.sectionSize(c) + 12, 260)))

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
        header = [str(self.model().headerData(c, Qt.Orientation.Horizontal)) for c in cols]
        lines = ["\t".join(header)]
        for r in rows:
            lines.append("\t".join(str(cells.get((r, c), "")) for c in cols))
        QGuiApplication.clipboard().setText("\n".join(lines))
