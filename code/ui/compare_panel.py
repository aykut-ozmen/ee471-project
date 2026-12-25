"""The Compare page: keep results under a name, and see two of them side by side."""

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton,
                               QTabWidget, QVBoxLayout, QWidget)

from checks import name_list
from compare import compare_branches, compare_buses, totals_for_file, totals_table
from engine import PowerFlowResult, Settings
from ui.plots import PlotToolbar, label_buses, style_axes, style_legend
from ui.popout import PopOut
from ui.table_model import DataFrameModel, DataFrameView
from ui.theme import C

LATEST = "Latest run"
STATUS = {"over": "Over", "under": "Under", "ok": "", "off": "Off", "out": "Out"}


@dataclass
class Version:
    """A result that was kept, with the case and the settings it belongs to."""
    name: str
    tables: dict
    result: PowerFlowResult
    settings: Settings
    path: Path = None             # the case file it was opened from; None for a new case


def same_scenario(a, b):
    """True if two versions are the same case solved with the same settings."""
    def inputs(version):
        return {name: table for name, table in version.tables.items() if not name.startswith("Result_")}
    x, y = inputs(a), inputs(b)
    return a.settings == b.settings and x.keys() == y.keys() and all(x[name].equals(y[name]) for name in x)


class ComparePanel(QWidget):
    restore_requested = Signal(object)        # a Version: make its case the open case again
    csv_requested = Signal(object, str)       # a DataFrame, and a name for the file
    versions_changed = Signal()               # a version was kept, replaced or forgotten
    bring_back_requested = Signal()           # the versions of the last time the program was open

    def __init__(self, parent=None):
        super().__init__(parent)
        self.versions = []
        self.latest = None            # Version of the last run, or None

        self.keep_button = QPushButton("Keep the latest run as…")
        self.keep_button.setToolTip("Stores the results together with the case, so that you can change the case\n"
                                    "and compare, or go back to it later. A run without a solution can be kept too.")
        self.keep_button.clicked.connect(self.keep_dialog)
        self.restore_button = QPushButton("Go back to version B")
        self.restore_button.setToolTip("Makes the case of version B the open case again, with the solver settings of its run.")
        self.restore_button.clicked.connect(lambda: self.restore_requested.emit(self.version(self.b_combo.currentText())))
        self.remove_button = QPushButton("Forget version B")
        self.remove_button.clicked.connect(lambda: self.remove(self.b_combo.currentText()))
        top = QHBoxLayout()
        top.addWidget(self.keep_button)
        top.addStretch()
        top.addWidget(self.restore_button)
        top.addWidget(self.remove_button)

        self.note = QLabel("Run a case and keep the result. Then change the case, run it again, and compare the two here.")
        self.note.setObjectName("note")
        self.note.setWordWrap(True)

        # Shown at the start if versions were kept the last time (see MainWindow._find_previous_versions)
        self.previous_label = QLabel()
        self.previous_label.setWordWrap(True)
        bring_back = QPushButton("Bring them back")
        bring_back.clicked.connect(self.bring_back_requested.emit)
        hide = QPushButton("Hide")
        hide.setToolTip("They can be brought back the next time too, unless other versions are kept until then.")
        hide.clicked.connect(lambda: self.offer_previous([]))
        self.previous_row = QWidget()
        previous_layout = QHBoxLayout(self.previous_row)
        previous_layout.setContentsMargins(0, 0, 0, 0)
        previous_layout.addWidget(self.previous_label, stretch=1)
        previous_layout.addWidget(bring_back)
        previous_layout.addWidget(hide)
        self.previous_row.hide()

        self.totals_model = DataFrameModel()
        self.totals_view = DataFrameView(self.totals_model, stretch_last=False)
        self.totals_view.verticalHeader().hide()

        self.a_combo, self.b_combo = QComboBox(), QComboBox()
        for combo in (self.a_combo, self.b_combo):
            combo.setMinimumWidth(150)
            combo.activated.connect(lambda: self._show_pair())
        self.changed_only = QCheckBox("Hide what didn't change")
        self.changed_only.setChecked(True)
        self.changed_only.toggled.connect(lambda: self._show_pair())
        pair_row = QHBoxLayout()
        pair_row.addWidget(QLabel("Compare A:"))
        pair_row.addWidget(self.a_combo)
        pair_row.addWidget(QLabel("with B:"))
        pair_row.addWidget(self.b_combo)
        pair_row.addStretch()
        pair_row.addWidget(self.changed_only)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.totals_view, "Totals")           # every version, not only A and B
        self.plot = ComparePlot()
        self.tabs.addTab(PopOut(self.plot, "Voltage profile of two versions"), "Voltage profile")
        self.bus_model = DataFrameModel(
            headers={"bus": "Bus", "vm_pu_a": "|V| A (p.u.)", "vm_pu_b": "|V| B (p.u.)", "dvm_pu": "Change (p.u.)",
                     "va_degree_a": "Angle A (°)", "va_degree_b": "Angle B (°)", "dva_degree": "Change (°)",
                     "status_a": "Status A", "status_b": "Status B"},
            formats={"vm_pu_a": "{:.4f}", "vm_pu_b": "{:.4f}", "dvm_pu": "{:+.4f}", "va_degree_a": "{:.3f}",
                     "va_degree_b": "{:.3f}", "dva_degree": "{:+.3f}"},
            background=self._background(lambda: self.bus_model, {"vm_pu_a": "a", "status_a": "a", "vm_pu_b": "b", "status_b": "b"}))
        self.tabs.addTab(DataFrameView(self.bus_model, stretch_last=False), "Buses")
        self.branch_model = DataFrameModel(
            headers={"branch": "Branch", "from_bus": "From", "to_bus": "To", "loading_percent_a": "Loading A (%)",
                     "loading_percent_b": "Loading B (%)", "dloading": "Change (%)", "p_from_mw_a": "P A (MW)",
                     "p_from_mw_b": "P B (MW)", "dp_from_mw": "Change (MW)", "p_loss_mw_a": "P loss A (MW)",
                     "p_loss_mw_b": "P loss B (MW)", "dp_loss_mw": "Change (MW)", "status_a": "Status A", "status_b": "Status B"},
            formats={"loading_percent_a": "{:.1f}", "loading_percent_b": "{:.1f}", "dloading": "{:+.1f}",
                     "p_from_mw_a": "{:.2f}", "p_from_mw_b": "{:.2f}", "dp_from_mw": "{:+.2f}",
                     "p_loss_mw_a": "{:.3f}", "p_loss_mw_b": "{:.3f}", "dp_loss_mw": "{:+.3f}"},
            background=self._background(lambda: self.branch_model, {"loading_percent_a": "a", "status_a": "a",
                                                                    "loading_percent_b": "b", "status_b": "b"}))
        self.tabs.addTab(DataFrameView(self.branch_model, stretch_last=False), "Lines and transformers")

        self.save_button = QPushButton("Save table…")
        self.save_button.setToolTip("Saves the totals of every version as an Excel workbook or a CSV file.")
        self.save_button.clicked.connect(self._save_totals)
        corner = QWidget()
        corner_layout = QHBoxLayout(corner)
        corner_layout.setContentsMargins(0, 0, 0, 2)
        corner_layout.addWidget(self.save_button)
        self.tabs.setCornerWidget(corner)
        self.tabs.currentChanged.connect(                      # the button belongs to the totals only
            lambda index: corner.setVisible(self.tabs.widget(index) is self.totals_view))

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.note)
        layout.addWidget(self.previous_row)
        layout.addLayout(pair_row)
        layout.addWidget(self.tabs, stretch=1)
        self.refresh()

    # ------------------------------------------------------------------ versions
    def all_versions(self):
        return self.versions + ([self.latest] if self.latest is not None else [])

    def version(self, name):
        return next((v for v in self.all_versions() if v.name == name), None)

    def set_latest(self, tables, result, settings, path=None):
        """The last run. It is always version B right after a run."""
        self.latest = None if result is None else Version(LATEST, tables, result, settings, path)
        self.refresh(b=LATEST)

    def forget_all(self):
        had_versions = bool(self.versions)
        self.versions, self.latest = [], None
        self.refresh()
        if had_versions:
            self.versions_changed.emit()

    def offer_previous(self, names):
        """Offer to bring back the versions with these names, from the last time. An empty list hides the offer."""
        n = len(names)
        self.previous_label.setText(f"{n} version{'' if n == 1 else 's'} from the last time: {name_list(names)}.")
        self.previous_row.setVisible(n > 0)

    def keep_dialog(self):
        taken = {v.name for v in self.all_versions()}
        number = 1
        while f"Version {number}" in taken:
            number += 1
        text = "Base case" if not self.versions else f"Version {number}"
        while True:
            name, ok = QInputDialog.getText(self, "Keep the latest run", "Name of this version:", text=text)
            if not ok:
                return
            name = name.strip() or f"Version {number}"
            if name == LATEST:                                 # that is the name of the last run itself
                name += " (kept)"
            answer = self._may_replace(name)
            if answer is None:
                return
            if answer:
                self.keep(name, self.latest)
                return
            text = name                                        # another name: ask again, starting from this one

    def kept(self, name):
        """The version that was kept under this name, or None."""
        return next((v for v in self.versions if v.name == name), None)

    def _may_replace(self, name):
        """True if the name is free, or its version may be replaced. False: another name. None: cancel."""
        if self.kept(name) is None:
            return True
        buttons = QMessageBox.StandardButton
        box = QMessageBox(QMessageBox.Icon.Question, "PowerFlow IQ", f"There is already a version called \"{name}\". Replace it?",
                          buttons.Yes | buttons.No | buttons.Cancel, parent=self)
        box.button(buttons.Yes).setText("Replace")
        box.button(buttons.No).setText("Another name…")
        box.setDefaultButton(buttons.No)
        return {buttons.Yes: True, buttons.No: False}.get(buttons(box.exec()))

    def add(self, wanted, version):
        """Keep a version that the program makes itself (an outage, a tested injection, one of the last time).
        It never replaces another one: if the name is taken by a different scenario, it gets a number,
        e.g. "Before (2)". Returns the name it has."""
        name, number = wanted, 1
        while self.kept(name) is not None and not same_scenario(self.kept(name), version):
            number += 1
            name = f"{wanted} ({number})"
        self.keep(name, version)
        return name

    def keep(self, name, version):
        """Store a version under a name. A version that already has this name is replaced."""
        version = replace(version, name=name)
        names = [v.name for v in self.versions]
        if name in names:
            self.versions[names.index(name)] = version
        else:
            self.versions.append(version)
        self.refresh()
        self.versions_changed.emit()

    def remove(self, name):
        self.versions = [v for v in self.versions if v.name != name]
        self.refresh()
        self.versions_changed.emit()

    # ------------------------------------------------------------------ showing
    def refresh(self, a=None, b=None):
        """Update everything after the versions changed. a, b: the names to compare."""
        names = [v.name for v in self.all_versions()]
        a = a or self.a_combo.currentText()
        b = b or self.b_combo.currentText()
        for combo, wanted, fallback in [(self.a_combo, a, 0), (self.b_combo, b, -1)]:
            combo.clear()
            combo.addItems(names)
            if names:
                combo.setCurrentText(wanted if wanted in names else names[fallback])
        self.keep_button.setEnabled(self.latest is not None)      # also without a solution: it is a finding too
        self.save_button.setEnabled(bool(names))
        self.note.setVisible(len(names) < 2)
        self.totals_model.set_dataframe(totals_table({v.name: v.result for v in self.all_versions()}) if names else None)
        self._show_pair()

    def _save_totals(self):
        """Every version in one table. The latest run is left out if it was kept under a name."""
        kept = any(self.latest is not None and v.result is self.latest.result for v in self.versions)
        shown = self.versions if kept else self.all_versions()
        self.csv_requested.emit(totals_for_file({v.name: v.result for v in shown}), "scenario totals")

    def _show_pair(self):
        a, b = self.version(self.a_combo.currentText()), self.version(self.b_combo.currentText())
        kept = b is not None and b.name != LATEST
        self.restore_button.setEnabled(kept)
        self.remove_button.setEnabled(kept)
        usable = a is not None and b is not None and a is not b and a.result.converged and b.result.converged
        if not usable:
            self.bus_model.set_dataframe(None)
            self.branch_model.set_dataframe(None)
            self.plot.clear("Choose two versions that converged" if len(self.all_versions()) > 1 else "Nothing to compare yet")
            return
        buses, branches = compare_buses(a.result, b.result), compare_branches(a.result, b.result)
        self.plot.show_pair(buses, a, b)
        if self.changed_only.isChecked():
            buses = buses[(buses["dvm_pu"].abs() > 5e-5) | (buses["dva_degree"].abs() > 5e-4)
                          | (buses["status_a"] != buses["status_b"])].reset_index(drop=True)
            branches = branches[(branches["dloading"].abs() > 0.05) | (branches["dp_from_mw"].abs() > 0.005)
                                | (branches["status_a"] != branches["status_b"])].reset_index(drop=True)
        for table, texts in [(buses, STATUS), (branches, STATUS)]:
            for side in ("status_a", "status_b"):
                table[side] = [texts.get(s, "Not there") for s in table[side]]
        self.bus_model.set_dataframe(buses)
        self.branch_model.set_dataframe(branches.drop(columns="kind"))

    def _background(self, model, side_of):
        """Colour the values of a bus or branch that is outside its limits."""
        def background(row, column):
            side = side_of.get(column)
            if side and model().dataframe()[f"status_{side}"].iat[row] in ("Over", "Under"):
                return QColor(C.BAD_BACKGROUND)
            return None
        return background


class ComparePlot(QWidget):
    """|V| of two versions on top of each other, and the change below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.figure = Figure(dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)
        self.readout = QLabel()
        self.readout.setObjectName("muted")
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, stretch=1)
        layout.addWidget(self.readout)
        self.shown = None             # what is drawn, so that it can be drawn again
        self.clear()

    def clear(self, text="Nothing to compare yet"):
        self.shown = None
        self.empty_text = text
        self.draw()

    def show_pair(self, buses, a, b):
        self.shown = (buses, a, b)
        self.draw()

    def redraw(self):
        self.draw()

    def draw(self):
        self.figure.clear()
        self.figure.set_facecolor(C.SURFACE)
        self.readout.setText("")
        if self.shown is None:
            self.figure.text(0.5, 0.5, self.empty_text, ha="center", va="center", color=C.MUTED)
            self.canvas.draw_idle()
            return
        buses, a, b = self.shown
        n = len(buses)
        x = np.arange(1, n + 1)
        top, low = self.figure.subplots(2, 1, sharex=True, height_ratios=[3, 2])
        limits = {bus: (lo, hi) for bus, lo, hi in zip(b.result.bus_names, b.result.vmin_pu, b.result.vmax_pu)}
        lo, hi = np.array([limits.get(bus, (np.nan, np.nan)) for bus in buses["bus"]]).T
        for k, limit in enumerate((hi, lo)):
            top.plot(x, limit, "--", color=C.PLOT_LIMIT, lw=1, drawstyle="steps-mid", label="Limits" if k == 0 else None)
        marker = 4 if n <= 60 else 2
        top.plot(x, buses["vm_pu_a"], "-o", color=C.PLOT_OLD, lw=1, ms=marker, label=f"A: {a.name}")
        top.plot(x, buses["vm_pu_b"], "-o", color=C.PLOT_V, lw=1, ms=marker, label=f"B: {b.name}")
        top.set_ylabel("|V| (p.u.)")
        change = buses["dvm_pu"].to_numpy(dtype=float)
        low.bar(x, np.nan_to_num(change), width=0.7, color=[C.BLUES[3] if c >= 0 else C.REDS[3] for c in change])
        low.axhline(0, color=C.PLOT_LIMIT, lw=0.8)
        low.set_ylabel("Change B − A (p.u.)")
        low.set_xlabel("Bus")
        names = list(buses["bus"])
        long_names = max(len(name) for name in names) > 8
        low.tick_params(axis="x", labelrotation=90 if long_names else 0)
        label_buses(low.xaxis, names, first=1, rotated=long_names)
        low.set_xlim(0.5, n + 0.5)
        for ax in (top, low):
            style_axes(ax)
        style_legend(top.legend(fontsize=7, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=3, frameon=False,
                                borderaxespad=0.2))       # above the plot, not over the buses
        self.toolbar.update()
        self._describe(int(np.nanargmax(np.abs(change))) if np.isfinite(change).any() else 0, "Largest change: ")
        self.canvas.draw_idle()

    def _hide_hover(self):
        """Called by the toolbar before saving. There is no hover box here."""

    def _describe(self, k, start=""):
        row = self.shown[0].iloc[k]
        self.readout.setText(f"{start}{row['bus']}: {row['vm_pu_a']:.4f} → {row['vm_pu_b']:.4f} p.u. "
                             f"({row['dvm_pu']:+.4f} p.u.), angle {row['dva_degree']:+.3f}°")

    def _on_mouse_move(self, event):
        if self.shown is None or event.inaxes is None or event.xdata is None:
            return
        k = int(round(event.xdata)) - 1
        if 0 <= k < len(self.shown[0]):
            self._describe(k)
