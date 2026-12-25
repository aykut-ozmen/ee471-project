"""The N-1 page: run the sweep, and see what each outage causes."""

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSplitter,
                               QTextBrowser, QVBoxLayout, QWidget)

from contingency import CUT_OFF, NO_SOLUTION, OK, PROBLEMS
from engine import plural
from ui.labels import out_of_date
from ui.table_model import DataFrameModel, DataFrameView
from ui.theme import C

KIND_TEXT = {"Line": "Lines", "Transformer": "Transformers", "Generator": "Generators"}


class N1Panel(QWidget):
    run_requested = Signal(tuple)             # the kinds of element to take out
    stop_requested = Signal()
    compare_requested = Signal(str, int)      # table and row of the outage to compare with the base case
    csv_requested = Signal(object, str)       # a DataFrame, and a name for the file

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.shown = None             # rows of result.table that are shown

        self.kind_checks = {kind: QCheckBox(text) for kind, text in KIND_TEXT.items()}
        for kind in ("Line", "Transformer"):
            self.kind_checks[kind].setChecked(True)
        self.run_button = QPushButton("Run N−1 sweep")
        self.run_button.setObjectName("primary")
        self.run_button.setToolTip("Takes every element out in turn and solves the case again, with the settings above.")
        self.run_button.clicked.connect(
            lambda: self.run_requested.emit(tuple(k for k, box in self.kind_checks.items() if box.isChecked())))
        top = QHBoxLayout()
        top.addWidget(QLabel("Take out in turn:"))
        for box in self.kind_checks.values():
            box.toggled.connect(lambda: self._update_run_button())
            top.addWidget(box)
        top.addStretch()
        top.addWidget(self.run_button)

        self.progress = QProgressBar()
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_requested.emit)
        self.progress_row = QWidget()
        progress_layout = QHBoxLayout(self.progress_row)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.addWidget(self.progress, stretch=1)
        progress_layout.addWidget(self.stop_button)
        self.progress_row.hide()

        self.headline = QLabel()
        self.headline.setObjectName("note")
        self.headline.setTextFormat(Qt.TextFormat.RichText)
        self.headline.setWordWrap(True)

        self.problems_only = QCheckBox("Show only outages with problems")
        self.problems_only.setChecked(True)
        self.problems_only.toggled.connect(self._fill_table)
        self.csv_button = QPushButton("Save table…")
        self.csv_button.clicked.connect(lambda: self.csv_requested.emit(self.result.table, "N-1 sweep"))
        filter_row = QHBoxLayout()
        filter_row.addWidget(self.problems_only)
        filter_row.addStretch()

        self.model = DataFrameModel(
            headers={"outage": "Outage", "kind": "Kind", "from_bus": "From", "to_bus": "To", "result": "Result",
                     "cut_off_buses": "Buses cut off", "load_lost_mw": "Load lost (MW)",
                     "new_violations": "New V violations", "new_overloads": "New overloads",
                     "vm_min_pu": "Lowest |V| (pu)", "vm_min_bus": "At bus", "max_loading_percent": "Highest loading (%)",
                     "max_loading_branch": "On branch", "slack_p_mw": "Slack P (MW)", "slack_limit": "Slack P limit",
                     "violations": "All V violations", "overloads": "All overloads",
                     "p_loss_mw": "P losses (MW)"},
            formats={"cut_off_buses": "{:.0f}", "load_lost_mw": "{:.1f}", "new_violations": "{:.0f}",
                     "new_overloads": "{:.0f}", "slack_p_mw": "{:.1f}", "vm_min_pu": "{:.4f}", "max_loading_percent": "{:.1f}",
                     "violations": "{:.0f}", "overloads": "{:.0f}", "p_loss_mw": "{:.3f}"},
            background=self._background)
        self.view = DataFrameView(self.model, stretch_last=False, front_columns=["outage", "from_bus", "to_bus", "result"])
        self.view.setSelectionBehavior(DataFrameView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(DataFrameView.SelectionMode.SingleSelection)
        self.view.selectionModel().currentRowChanged.connect(lambda: self._show_details())

        self.details = QTextBrowser()
        self.compare_button = QPushButton("Compare with base case")
        self.compare_button.setToolTip("Solves the selected outage again and shows it next to the base case on the Compare page.")
        self.compare_button.clicked.connect(self._compare)
        filter_row.addWidget(self.compare_button)
        filter_row.addWidget(self.csv_button)
        self.view.setMinimumHeight(90)
        self.details.setMinimumHeight(44)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.addWidget(self.view)
        split.addWidget(self.details)
        split.setSizes([300, 130])

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.progress_row)
        layout.addWidget(self.headline)
        layout.addLayout(filter_row)
        layout.addWidget(split, stretch=1)

        self.can_run = False
        self.clear()

    # ------------------------------------------------------------------ state
    def set_counts(self, tables):
        """Show how many elements of each kind the case has."""
        for kind, box in self.kind_checks.items():
            n = 0 if tables is None else len(tables[kind])
            box.setText(f"{KIND_TEXT[kind]} ({n})")

    def set_can_run(self, can_run):
        self.can_run = can_run
        self._update_run_button()

    def _update_run_button(self):
        self.run_button.setEnabled(self.can_run and any(box.isChecked() for box in self.kind_checks.values()))

    def start_progress(self):
        self.progress.setRange(0, 0)              # busy, until the first report
        self.progress_row.show()

    def show_progress(self, done, total):
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.progress.setFormat(f"{done} of {total} outages")

    def end_progress(self):
        self.progress_row.hide()

    def clear(self):
        self.result = None
        self.case_edited = self.settings_differ = False
        self._set_headline("An N−1 sweep takes every element out of service in turn and solves the case again. "
                           "It shows which outages the network can't handle, and why.")
        self._fill_table()

    def mark_stale(self):
        """The case was edited after the sweep."""
        self.case_edited = self.result is not None
        self._show_headline()

    def settings_changed(self, differ):
        """The solver settings are (or are again) not the ones of the sweep."""
        self.settings_differ = differ
        self._show_headline()

    def _set_headline(self, text):
        self.headline_text = text
        self._show_headline()

    def _show_headline(self):
        shown = self.result is not None
        self.headline.setText(out_of_date(shown and self.case_edited, shown and self.settings_differ)
                              + self.headline_text)

    # ------------------------------------------------------------------ results
    def show_result(self, result):
        if result.table is None:                  # the base case did not solve
            self.clear()
            self._set_headline(html.escape(result.messages[-1].text))
            return
        self.result = result
        self.case_edited = False
        count = result.table["result"].value_counts()
        stopped = f" Stopped after {len(result.table)} of {result.n_outages}." if len(result.table) < result.n_outages else ""
        base = result.base
        over, under = base.count_violations()
        if len(result.table) and count.get(OK, 0) == len(result.table):
            verdict = "No outage causes a new problem."
        else:
            verdict = (f"{count.get(NO_SOLUTION, 0)} without a solution, {count.get(CUT_OFF, 0)} cut part of the "
                       f"network off, {count.get(PROBLEMS, 0)} with new problems, {count.get(OK, 0)} OK.")
        self._set_headline(
            f"<b>{plural(len(result.table), 'outage')} in {result.time_s:.1f} s:</b> {verdict}{stopped}<br>"
            f"The base case already has {plural(over + under, 'voltage violation')} and "
            f"{plural(base.count_overloads(), 'overloaded branch')}"
            f"{', and its slack is outside its P limits' if base.slack_p_outside else ''}. "
            f"\"New\" means not in the base case.")
        self._fill_table()

    def _fill_table(self):
        table = None if self.result is None else self.result.table
        n_bad = 0 if table is None else int((table["result"] != OK).sum())
        self.problems_only.setText(f"Show only outages with problems ({n_bad})")
        if table is not None:
            self.shown = table.index[table["result"] != OK] if self.problems_only.isChecked() else table.index
            table = table.loc[self.shown].reset_index(drop=True)
        self.model.set_dataframe(table)
        self.csv_button.setEnabled(table is not None)
        if table is not None and len(table):
            self.view.selectRow(0)
        self._show_details()

    def _background(self, row, column):
        if column == "slack_limit":                         # a text if it is outside, NaN without a solution
            limit = self.model.dataframe()["slack_limit"].iat[row]
            return QColor(C.BAD_BACKGROUND) if isinstance(limit, str) and limit else None
        if column != "result":
            return None
        colour = {NO_SOLUTION: C.BAD_BACKGROUND, CUT_OFF: C.WARN_BACKGROUND,
                  PROBLEMS: C.WARN_BACKGROUND}.get(self.model.dataframe()["result"].iat[row])
        return QColor(colour) if colour else None

    def update_colours(self):
        """The details have colours in their text, so write them again after the theme changed."""
        self._show_details()

    def _selected(self):
        """Row of result.table that is selected, or None."""
        index = self.view.currentIndex()
        if self.result is None or not index.isValid() or not self.view.selectionModel().hasSelection():
            return None
        return int(self.shown[self.view.proxy.mapToSource(index).row()])

    def _show_details(self):
        k = self._selected()
        self.compare_button.setEnabled(k is not None and self.result.table["result"].iat[k] != NO_SOLUTION)
        if k is None:
            self.details.setHtml(f"<span style='color:{C.MUTED}'>Select an outage to see what it causes.</span>"
                                 if self.result is not None else "")
            return
        row, detail = self.result.table.iloc[k], self.result.details[k]
        where = f", {row['from_bus']}" + (f" – {row['to_bus']}" if row["to_bus"] else "")
        parts = [f"<b>{html.escape(str(row['outage']))} out{html.escape(where)}: {row['result'].lower()}</b>"]
        if row["result"] == NO_SOLUTION:
            parts.append("Newton-Raphson finds no solution without it, neither from the base case nor from a flat "
                         "start. The rest of the network probably can't carry this load.")
        elif row["cut_off_buses"]:
            n = int(row["cut_off_buses"])
            parts.append(f"{plural(n, 'bus')} {'loses its' if n == 1 else 'lose their'} supply, with "
                         f"{row['load_lost_mw']:.1f} MW of load.")

        def mark(new, text):
            return f"<span style='color:{C.BAD}'>{text} (new)</span>" if new else text
        new_first = sorted(detail["buses"], key=lambda b: (not b[4], -abs(b[1] - b[2])))
        if new_first:
            parts.append("<b>Voltages outside their limits:</b> " + "; ".join(
                mark(new, f"{html.escape(str(bus))} {v:.4f} pu ({'&gt;' if kind == 'over' else '&lt;'} {limit:.3f}, "
                          f"base {before:.4f})")
                for bus, v, limit, kind, new, before in new_first[:30]) + (" …" if len(new_first) > 30 else ""))
        branches = sorted(detail["branches"], key=lambda b: (not b[4], -b[3]))
        if branches:
            parts.append("<b>Overloaded:</b> " + "; ".join(
                mark(new, f"{html.escape(str(name))}, {html.escape(str(i))} – {html.escape(str(j))} {load:.0f}% (base {before:.0f}%)")
                for name, i, j, load, new, before in branches[:30]) + (" …" if len(branches) > 30 else ""))
        if detail["slack"]:
            parts.append("<b>Slack outside its P limits:</b> " + "; ".join(
                mark(new, f"{html.escape(str(bus))} {p:.1f} MW, {side} {limit:g} MW") for bus, p, side, limit, new in detail["slack"]))
        if len(parts) == 1:
            parts.append("All voltages, loadings and the P of the slack stay within their limits.")
        self.details.setHtml("<p>" + "</p><p>".join(parts) + "</p>")

    def _compare(self):
        k = self._selected()
        if k is not None:
            detail = self.result.details[k]
            self.compare_requested.emit(detail["table"], detail["row"])
