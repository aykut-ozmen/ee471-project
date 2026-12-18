"""Costs tab of the Compare page: the investment each version takes and what it gives back."""

import math

import numpy as np
import pandas as pd
from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from costs import CostInputs, cost_rows, investment_items
from ui.table_model import DataFrameModel, DataFrameView

# field: (label, suffix, decimals, maximum)
NUMBER_FIELDS = {
    "energy_price": ("Energy price", "per MWh", 2, 1e7),
    "hours": ("Hours per year", "h", 0, 8784),
    "loss_factor": ("Loss factor", "", 3, 1),
    "rate_percent": ("Discount rate", "%", 2, 100),
    "years": ("Lifetime", "years", 0, 100),
    "line_per_km": ("Line", "per km", 0, 1e12),
    "transformer_per_mva": ("Transformer", "per MVA", 0, 1e12),
    "shunt_per_mvar": ("Capacitor or reactor", "per MVAr", 0, 1e12),
    "generator_per_mw": ("Generator", "per MW", 0, 1e12),
}
TIPS = {
    "energy_price": "Price of the energy lost in the network.",
    "hours": "8760 for a whole year.",
    "loss_factor": "Average losses over the year ÷ the losses of the solved case.\n"
                   "1 if the case load lasts all year; about 0.2–0.5 if the case is the peak load.",
    "rate_percent": "Discount rate for the net present value and the annuity.",
    "years": "Lifetime of the investment: the years the savings are counted for.",
    "line_per_km": "Cost of a new line per km of length.\n"
                   "In the IEEE cases every line is 1 km long (its per-km values are the whole line),\n"
                   "so there this is the cost of one line.",
    "transformer_per_mva": "Cost of a new transformer per MVA of rating (also for raising the rating).",
    "shunt_per_mvar": "Cost of a new capacitor or reactor per MVAr (all its sections).",
    "generator_per_mw": "Cost of a new generator per MW of max_p_mw.",
}


class CostsPanel(QWidget):
    limits_requested = Signal(list)          # names of the versions to work out the N−1 load limit of
    stop_requested = Signal()
    csv_requested = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.store = QSettings()
        self.versions = []                   # compare_panel.Version, all of them
        self.reference = None                # name of version A
        self.overrides = {}                  # (version, element, change) -> cost typed in the table
        self.limit_params = None             # the Load sweep settings of the last request
        self.busy = False

        self.inputs = self._load_inputs()
        # The prices and unit costs are typed in a dialog of their own; the tab shows them in one line.
        self.inputs_dialog = QDialog(self)
        self.inputs_dialog.setWindowTitle("Prices and unit costs")
        form_layout = QVBoxLayout(self.inputs_dialog)
        prices = QGroupBox("Prices")
        prices_form = QFormLayout(prices)
        units = QGroupBox("Unit costs")
        units_form = QFormLayout(units)
        self.currency_edit = QLineEdit(self.inputs.currency)
        self.currency_edit.setMaxLength(6)
        self.currency_edit.setToolTip("Written after every amount: $, €, TL, k$, ...")
        self.currency_edit.textChanged.connect(self._input_changed)
        prices_form.addRow("Currency", self.currency_edit)
        self.spins = {}
        for name, (label, suffix, decimals, maximum) in NUMBER_FIELDS.items():
            if decimals == 0 and maximum <= 10000:
                spin = QSpinBox()
                spin.setRange(1, int(maximum))
            else:
                spin = QDoubleSpinBox()
                spin.setDecimals(decimals)
                spin.setRange(0.0, maximum)
                spin.setGroupSeparatorShown(maximum > 1e5)
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            spin.setValue(getattr(self.inputs, name))
            if suffix:
                spin.setSuffix(f" {suffix}")
            spin.setToolTip(TIPS[name])
            spin.valueChanged.connect(self._input_changed)
            self.spins[name] = spin
            (units_form if name.endswith(("_km", "_mva", "_mvar", "_mw")) else prices_form).addRow(label, spin)
        self.equivalent = QLabel()
        self.equivalent.setObjectName("muted")
        prices_form.addRow("", self.equivalent)
        placeholder = QLabel("The unit costs start as placeholders. Change them to the figures you are given; "
                             "they are remembered. In the IEEE cases every line is 1 km long.")
        placeholder.setObjectName("muted")
        placeholder.setWordWrap(True)
        defaults = QPushButton("Placeholders again")
        defaults.clicked.connect(self._reset_inputs)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.inputs_dialog.close)
        bottom_row = QHBoxLayout()
        bottom_row.addWidget(defaults)
        bottom_row.addStretch()
        bottom_row.addWidget(close)
        form_layout.addWidget(prices)
        form_layout.addWidget(units)
        form_layout.addWidget(placeholder)
        form_layout.addLayout(bottom_row)
        self.inputs_dialog.resize(420, 520)

        self.inputs_button = QPushButton("Prices and unit costs…")
        self.inputs_button.setToolTip("Energy price, loss hours, discount rate, lifetime, and the cost of a new line,\n"
                                      "transformer, capacitor or generator. The costs below change as you type.")
        self.inputs_button.clicked.connect(self._show_inputs)
        self.inputs_text = QLabel()
        self.inputs_text.setObjectName("muted")
        self.inputs_text.setWordWrap(True)
        inputs_row = QHBoxLayout()
        inputs_row.addWidget(self.inputs_button)
        inputs_row.addWidget(self.inputs_text, stretch=1)

        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        self.summary_model = DataFrameModel()
        self.summary_view = DataFrameView(self.summary_model, stretch_last=False)
        self.summary_view.verticalHeader().hide()
        self.items_model = DataFrameModel(
            headers={"version": "Version", "element": "Element", "table": "Table", "change": "Change",
                     "amount": "Amount", "unit": "Unit", "cost": "Cost"},
            formats={"amount": "{:,.6g}", "cost": "{:,.0f}"},
            editable=lambda column: column == "cost")
        self.items_model.header_tips = {"cost": "Double-click to type another cost for this item."}
        self.items_model.edited.connect(self._cost_typed)
        self.items_view = DataFrameView(self.items_model, stretch_last=False)
        items_caption = QLabel("What each version has that A doesn't. Only additions are investment; "
                               "set-points, taps and switching cost nothing. Double-click a cost to change it.")
        items_caption.setObjectName("muted")
        items_caption.setWordWrap(True)

        self.limits_button = QPushButton("Work out N−1 load limits")
        self.limits_button.setToolTip("Runs 'Under each outage' (Load sweep page, with its settings) for every\n"
                                      "version, to see how much more load each one can carry after any single outage.")
        self.limits_button.clicked.connect(self._request_limits)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_requested.emit)
        self.stop_button.hide()
        self.save_button = QPushButton("Save table…")
        self.save_button.clicked.connect(self._save)
        self.progress = QLabel()
        self.progress.setObjectName("muted")
        buttons = QHBoxLayout()
        buttons.addWidget(self.limits_button)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.progress, stretch=1)
        buttons.addWidget(self.save_button)

        tables = QSplitter(Qt.Orientation.Vertical)
        tables.setChildrenCollapsible(False)
        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addLayout(inputs_row)
        top_layout.addWidget(self.note)
        top_layout.addWidget(self.summary_view)
        top_layout.addLayout(buttons)
        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.addWidget(items_caption)
        bottom_layout.addWidget(self.items_view)
        tables.addWidget(top)
        tables.addWidget(bottom)
        tables.setSizes([330, 170])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(tables)
        self._show_equivalent()
        self.recompute()

    # ------------------------------------------------------------------ inputs
    def _load_inputs(self):
        inputs = CostInputs()
        for name in CostInputs.field_names():
            stored = self.store.value(f"costs/{name}")
            if stored is None:
                continue
            try:
                setattr(inputs, name, type(getattr(inputs, name))(stored))
            except (TypeError, ValueError):
                pass
        return inputs

    def _input_changed(self):
        self.inputs.currency = self.currency_edit.text().strip()
        for name, spin in self.spins.items():
            setattr(self.inputs, name, type(getattr(CostInputs(), name))(spin.value()))
        for name in CostInputs.field_names():
            self.store.setValue(f"costs/{name}", getattr(self.inputs, name))
        self._show_equivalent()
        self.recompute()

    def _reset_inputs(self):
        defaults = CostInputs()
        self.currency_edit.setText(defaults.currency)
        for name, spin in self.spins.items():
            spin.setValue(getattr(defaults, name))
        self.overrides.clear()
        self._input_changed()

    def _show_inputs(self):
        self.inputs_dialog.show()
        self.inputs_dialog.raise_()

    def _show_equivalent(self):
        i = self.inputs
        cur = i.currency
        self.equivalent.setText(f"= {i.hours * i.loss_factor:,.0f} h a year at the case's losses")
        self.inputs_text.setText(
            f"{i.energy_price:,.2f} {cur}/MWh · {i.hours * i.loss_factor:,.0f} h/year · {i.rate_percent:g} % · "
            f"{i.years} years · line {i.line_per_km:,.0f} {cur}/km · transformer {i.transformer_per_mva:,.0f} {cur}/MVA · "
            f"shunt {i.shunt_per_mvar:,.0f} {cur}/MVAr · generator {i.generator_per_mw:,.0f} {cur}/MW")

    def _cost_typed(self, row, column, old, new):
        df = self.items_model.dataframe()
        key = (df["version"].iat[row], df["element"].iat[row], df["change"].iat[row])
        self.overrides[key] = float(new)
        self.recompute()

    # ------------------------------------------------------------------ versions
    def set_versions(self, versions, reference):
        self.versions, self.reference = versions, reference
        self.recompute()

    def recompute(self):
        a = next((v for v in self.versions if v.name == self.reference), None)
        others = [v for v in self.versions if v is not a and v.result.converged]
        can_compare = a is not None and a.result.converged and others
        self.limits_button.setEnabled(bool(self.versions) and not self.busy
                                      and any(v.result.converged for v in self.versions))
        self.save_button.setEnabled(bool(can_compare))
        if not can_compare:
            self.note.setText("Keep at least two versions that converged, for example the case as it is and the case "
                              "with a new line or capacitor. The costs compare every version with A.")
            self.note.show()
            self.summary_model.set_dataframe(None)
            self.items_model.set_dataframe(None)
            return
        self.note.setText(f"Every version compared with A: {a.name}.")
        items, columns = [], {}
        for v in others:
            found = investment_items(a.tables, v.tables, self.inputs)
            found.insert(0, "version", v.name)
            found["cost"] = [self.overrides.get((v.name, e, c), cost)
                             for e, c, cost in zip(found["element"], found["change"], found["cost"])]
            items.append(found)
            limit_a, limit_b = self._limit(a), self._limit(v)
            columns[v.name] = cost_rows(a.result, v.result, float(found["cost"].sum()), self.inputs, limit_a, limit_b)
        names = list(dict.fromkeys(row for column in columns.values() for row in column))
        summary = pd.DataFrame({"": names})
        for version, column in columns.items():
            summary[version] = [column.get(row, "–") for row in names]
        self.summary_model.set_dataframe(summary)
        self.items_model.set_dataframe(pd.concat(items, ignore_index=True))

    def _limit(self, version):
        """The N−1 load limit of a version, if it was worked out with the current Load sweep settings."""
        n1 = getattr(version, "n1", None)
        if n1 is None or n1[1] != self.limit_params:
            return math.nan
        return n1[0]

    # ------------------------------------------------------------------ N−1 load limits
    def _request_limits(self):
        self.limits_requested.emit([v.name for v in self.versions if v.result.converged])

    def set_busy(self, busy):
        self.busy = busy
        self.stop_button.setVisible(busy)
        self.limits_button.setEnabled(not busy)
        if not busy:
            self.progress.setText("")
        self.recompute()

    def show_progress(self, done, total):
        if total:
            self.progress.setText(f"N−1 load limits: {100 * done / total:.0f} %")

    def _save(self):
        summary = self.summary_model.dataframe()
        if summary is not None:
            self.csv_requested.emit(summary.rename(columns={"": "Quantity"}), "costs")
