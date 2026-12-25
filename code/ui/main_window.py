"""Main window of the power flow tool."""

import math
import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from PySide6.QtCore import QSettings, QStandardPaths, Qt
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox, QSplitter,
                               QStackedWidget, QTabBar, QTabWidget, QVBoxLayout, QWidget)

from case_io import (EXCEL_SUFFIXES, OPTIONAL_FIELDS, TABLE_FIELDS, add_optional_columns, empty_case, load_case,
                     save_case)
from export import save_results, save_table
from checks import (BUS_COLUMNS, BUS_TYPE_CHOICES, check_case, check_table, missing_parts,
                    name_list)
from compare import with_injection
from contingency import outage_case, run_n1
from engine import (DEFAULT_VMAX_PU, DEFAULT_VMIN_PU, Message, Settings, case_voltage_limits, plural,
                    run_power_flow)
from load_sweep import run_sweep
from outage_limits import run_outage_limits
from report import save_report
from versions_file import read_versions, save_versions, solve_again
from ui.action_panel import ActionPanel
from ui.add_dialog import ELEMENT_WORDS, AddElementDialog
from ui.compare_panel import ComparePanel, Version
from ui.messages_panel import MessagesPanel
from ui.n1_panel import N1Panel
from ui.number_fields import select_whole_numbers
from ui.plots import ProfilePlots, style_axes, style_legend
from ui.popout import PopOut
from ui.sensitivity_panel import SensitivityPanel
from ui.summary import SummaryPanel
from ui.sweep_panel import SweepPanel, SweepPlot
from ui import table_model
from ui.labels import DISPLAY_TEXTS, factor, table_columns
from ui.manual import ManualWindow
from ui.settings_dialog import FREQUENCIES, Prefs, SettingsDialog, choice_row, chosen
from ui.table_model import DataFrameModel, DataFrameView
from ui.theme import BADGE_STYLE, C, DARK, LIGHT, apply_theme, fixed_width, set_font_size
from ui.worker import Worker

INPUT_TABLES = ["Node", "ExternalGrid", "Generator", "Load", "Shunt", "Line", "Transformer"]
JSON_FILTER = "JSON case files (*.json)"
CSV_FILTER = "CSV files (*.csv)"
EXCEL_FILTER = "Excel workbooks (*.xlsx)"
CASE_SUFFIXES = (".json", *EXCEL_SUFFIXES)      # files that can be opened
SAVE_SUFFIXES = (".json", ".xlsx")              # and saved

# Columns that cannot be edited: ids; bus names (other tables refer to them);
# Node's bus_type and node_type (the solver works the bus types out from the elements;
# bus_type_override changes the type of a bus).
READ_ONLY_COLUMNS = {"id"}
READ_ONLY_BY_TABLE = {"Node": {"name", "bus_type", "node_type"}}
# The tables list physical elements. What type a bus has in a run follows from them.
TABLE_TOOLTIPS = {
    "Node": "Buses. bus_type_override sets the type of a bus: auto (from its elements), slack, pv or pq.",
    "ExternalGrid": "Connections to another network. The first one in each island is the slack, the others are PQ\n"
                    "with their p_mw and q_mvar. Change this with bus_type_override in the Node table.",
    "Generator": "Physical generators. A bus with a generator in service is PV, unless bus_type_override says\n"
                 "otherwise. As PQ, the generator supplies p_mw and q_mvar.",
    "Load": "Physical loads. They don't decide the bus type.",
    "Shunt": "Capacitors (q_mvar < 0) and reactors (q_mvar > 0).",
}
# Columns shown first (on screen only; the file keeps its order).
FRONT_COLUMNS = {
    "Node": ["name", "in_service", "bus_type", "bus_type_override"],
    "ExternalGrid": ["name", "in_service", "node", "vm_pu", "va_degree", "p_mw", "q_mvar"],
    "Generator": ["name", "in_service", "node", "p_mw", "vm_pu", "q_mvar"],
}
BUS_TYPE_TEXT = {"slack": "Slack", "pv": "PV", "pq": "PQ", "off": "–"}
STATUS_TEXT = {"over": "Overvoltage", "under": "Undervoltage", "ok": "",
               "off": "De-energised", "out": "Out of service"}
BRANCH_STATUS_TEXT = {"over": "Overloaded", "ok": "", "off": "Not energised"}
VIOLATION_TEXTS = [STATUS_TEXT["over"], STATUS_TEXT["under"]]

# badge text -> name of its colour in the theme
BADGE_COLOURS = {
    "NO RESULTS": "BADGE_NEUTRAL",
    "RUNNING…": "BADGE_BUSY",
    "CONVERGED": "BADGE_GOOD",
    "CONVERGED · Q LIMITS UNSETTLED": "BADGE_WARN",
    "NOT CONVERGED": "BADGE_BAD",
    "NOT SOLVED": "BADGE_BAD",
    "VIOLATIONS": "BADGE_BAD",
    "OUT OF DATE": "BADGE_WARN",
}
STATUS_WORDS = {"CONVERGED": "Converged", "CONVERGED · Q LIMITS UNSETTLED": "Converged, Q limits unsettled",
                "NOT CONVERGED": "Not converged", "NOT SOLVED": "Not solved"}


def badge_style(badge):
    return BADGE_STYLE.format(bg=getattr(C, BADGE_COLOURS[badge]))


def tolerance_text(tol_pu):
    text = f"{tol_pu:g}"
    if float(text) != tol_pu:                       # more digits than :g shows
        text = repr(tol_pu)
    return text.replace("e-0", "e-")                # "1e-6", not "1e-06"


class LimitSpinBox(QDoubleSpinBox):
    """A voltage limit in pu: either typed in (Manual) or only shown (From case)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.case_text = None            # what to show instead of the value, with From case

    def show_manual(self, value):
        self.case_text = None
        self.setToolTip("")
        self.setValue(value)
        self._refresh()

    def show_case(self, limits):
        """Show the limit all the buses share, or "varies" with the range in the tooltip."""
        low, high = min(limits), max(limits)
        same = low == high
        self.case_text = f"{low:.3f}" if same else "varies"
        self.setToolTip("" if same else f"{low:.3f} to {high:.3f} pu, depending on the bus")
        self._refresh()

    def _refresh(self):
        self.lineEdit().setText(self.textFromValue(self.value()))

    def textFromValue(self, value):
        return self.case_text if self.case_text is not None else super().textFromValue(value)


class NewCaseDialog(QDialog):
    """Asks for the name, base power and frequency of a new case. They start from Settings → New case."""

    def __init__(self, parent=None, base_mva=100.0, f_hz=50.0):
        super().__init__(parent)
        self.setWindowTitle("New case")
        self.name_edit = QLineEdit("New case")
        self.base_mva = QDoubleSpinBox()
        self.base_mva.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)   # as the other number fields
        self.base_mva.setRange(0.001, 1e6)
        self.base_mva.setDecimals(3)
        self.base_mva.setValue(base_mva)
        frequency, self.f_group = choice_row(FREQUENCIES, f_hz, {50.0: "50 Hz", 60.0: "60 Hz"})
        frequency.setToolTip("Sets the susceptance of the lines: B = 2π·f·C (C from c_nf_per_km).")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form = QFormLayout(self)
        form.addRow("Name", self.name_edit)
        form.addRow("Base power (apparent) (MVA)", self.base_mva)
        form.addRow("Frequency", frequency)
        form.addRow(buttons)
        select_whole_numbers(self)

    def values(self):
        return self.name_edit.text().strip() or "New case", self.base_mva.value(), float(chosen(self.f_group))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.tables = None        # the open case, {table name: DataFrame}
        self.case_path = None
        self.result = None        # the last PowerFlowResult
        self.last_settings = None   # the Settings of that run
        self.worker = None
        self.modified = False          # the case was edited since it was opened
        self.edited_during_run = False # the case was edited while the power flow was running
        self.case_stale = False        # the case was edited after the last run
        self.run_state = None          # the solver box as it was for the last run, see _solver_state
        self.n1_state = None           # ... for the N−1 sweep shown
        self.sweep_state = None        # ... for the load sweep shown, see _sweep_state
        self.outages_state = None      # ... for the largest loads under the outages
        self._pending_dialog = None   # error dialog to show once a run has finished
        self.store = QSettings()  # remembers window size and last folder between sessions
        self.manual_window = None     # the User's Manual, made the first time it is opened
        self.prefs = Prefs.load(self.store)          # Settings: font size, units, decimal places, new case
        table_model.DECIMALS = self.prefs.decimals

        self.setWindowTitle("PowerFlow IQ")
        self.setAcceptDrops(True)

        self._build_actions()
        self._build_central()
        self._build_menu()
        self._build_status_bar()
        select_whole_numbers(self)
        self._restore_window_state()

        self._apply_labels()
        if self.prefs.font_size != "Medium":
            set_font_size(QApplication.instance(), self.prefs.font_size)
        self.show_result(None)
        self._update_actions()
        self.dark_action.setChecked(self.prefs.dark)      # as last time
        self._find_previous_versions()

    # ------------------------------------------------------------------ layout
    def _build_actions(self):
        self.open_action = QAction("&Open case…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.open_case_dialog)

        self.new_action = QAction("&New case…", self)
        self.new_action.setShortcut(QKeySequence.StandardKey.New)
        self.new_action.triggered.connect(self.new_case_dialog)

        self.save_action = QAction("&Save case as…", self)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self.save_case_dialog)

        self.report_action = QAction("Save &report…", self)
        self.report_action.setShortcut(QKeySequence("Ctrl+P"))
        self.report_action.triggered.connect(self.save_report_dialog)

        self.results_action = QAction("Save res&ults…", self)
        self.results_action.setShortcut(QKeySequence("Ctrl+E"))
        self.results_action.setToolTip("All tables of the last run, Ybus included: an Excel workbook, or one CSV file each")
        self.results_action.triggered.connect(self.save_results_dialog)

        self.run_action = QAction("&Run power flow", self)
        self.run_action.setShortcuts([QKeySequence("F5"), QKeySequence("Ctrl+R")])
        self.run_action.triggered.connect(self.run_power_flow)
        self.addAction(self.run_action)   # F5 works anywhere in the window

        self.settings_action = QAction("&Settings", self)
        self.settings_action.setShortcut(QKeySequence("Ctrl+,"))
        self.settings_action.setToolTip("Light or dark mode, font size, units, decimal places, new case (Ctrl+,)")
        self.settings_action.triggered.connect(self.settings_dialog)

        self.manual_action = QAction("User's &Manual", self)
        self.manual_action.setShortcut(QKeySequence("F1"))
        self.manual_action.setToolTip("How to use PowerFlow IQ, the models and equations, and what the messages mean (F1)")
        self.manual_action.triggered.connect(self.show_manual)
        self.addAction(self.manual_action)        # F1 works anywhere in the window

        self.dark_action = QAction("&Dark mode", self)
        self.dark_action.setShortcut(QKeySequence("Ctrl+D"))
        self.dark_action.setCheckable(True)
        self.dark_action.toggled.connect(self.set_dark_mode)
        self.addAction(self.dark_action)          # Ctrl+D; the choice itself is in Settings → View

        self.exit_action = QAction("E&xit", self)
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self.close)

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.new_action)
        file_menu.addAction(self.open_action)
        file_menu.addAction(self.save_action)
        file_menu.addSeparator()
        file_menu.addAction(self.report_action)
        file_menu.addAction(self.results_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)
        # Settings and the manual open straight from the bar, as in commercial tools
        self.menuBar().addAction(self.settings_action)
        self.menuBar().addAction(self.manual_action)

    def _build_central(self):
        # Top: case data on the left, solver and results on the right.
        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        top.addWidget(self._build_case_box())
        top.addWidget(self._build_right_side())
        top.setStretchFactor(0, 1)
        top.setStretchFactor(1, 1)
        top.setSizes([560, 640])

        # Bottom: messages. The splitter handle between them can be dragged.
        self.messages = MessagesPanel()
        main = QSplitter(Qt.Orientation.Vertical)
        main.setChildrenCollapsible(False)
        main.addWidget(top)
        main.addWidget(self.messages)
        main.setStretchFactor(0, 1)
        main.setStretchFactor(1, 0)
        self.messages.list.setMinimumHeight(44)
        main.setSizes([620, 120])
        self.setCentralWidget(main)

    def _build_case_box(self):
        box = QGroupBox("Case data")
        box.setMinimumWidth(300)

        self.case_tabs = QTabWidget()
        self.input_models = {}
        self.input_views = {}
        bus_names = lambda: list(self.tables["Node"]["name"])
        for name in INPUT_TABLES:
            read_only = READ_ONLY_COLUMNS | READ_ONLY_BY_TABLE.get(name, set())
            model = DataFrameModel(
                editable=lambda column, read_only=read_only: column not in read_only,
                choices={**{c: bus_names for c in BUS_COLUMNS}, "tap_side": lambda: ["hv", "lv"],
                         "bus_type_override": lambda: BUS_TYPE_CHOICES},
            )
            model.edited.connect(lambda row, column, old, new, table=name:
                                 self._on_edit(table, row, column, old, new))
            model.edit_rejected.connect(lambda reason, table=name:
                                        self.messages.add("error", f"{table}: {reason}"))
            self.input_models[name] = model
            view = DataFrameView(model, front_columns=FRONT_COLUMNS.get(name, ["name", "in_service"]))
            self.input_views[name] = view
            self.case_tabs.addTab(view, name)
            self.case_tabs.setTabToolTip(self.case_tabs.count() - 1, TABLE_TOOLTIPS.get(name, ""))

        placeholder = QLabel("Open a case with File → Open case (Ctrl+O),\n"
                             "or drop a case file (JSON or Excel) on this window.")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setObjectName("muted")

        hint = QLabel("Double-click a cell to edit it. Grey columns can't be edited.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        self.case_stack = QStackedWidget()
        self.case_stack.addWidget(placeholder)     # page 0: nothing open
        self.case_stack.addWidget(self.case_tabs)  # page 1: the tables

        self.add_button = QPushButton("Add…")
        self.add_button.clicked.connect(self.add_element)
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self.delete_elements)
        delete_key = QShortcut(QKeySequence.StandardKey.Delete, self.case_tabs)
        delete_key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete_key.activated.connect(self.delete_elements)
        self.case_tabs.currentChanged.connect(lambda: self._update_element_buttons())
        buttons = QHBoxLayout()
        buttons.addWidget(hint, stretch=1)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.delete_button)

        layout = QVBoxLayout(box)
        layout.addWidget(self.case_stack)
        layout.addLayout(buttons)
        return box

    def _build_right_side(self):
        right = QWidget()
        right.setMinimumWidth(360)
        layout = QVBoxLayout(right)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_solver_box())

        # Below the solver: the results of a run, and the studies that run the case many times.
        self.pages = QTabWidget()
        self.pages.setObjectName("pages")
        page_bar = QTabBar()
        page_bar.setObjectName("pageBar")
        page_bar.setDrawBase(False)
        self.pages.setTabBar(page_bar)
        self.pages.addTab(self._build_results_page(), "Results")
        self.sweep_panel = SweepPanel()
        self.sweep_panel.run_requested.connect(self.run_sweep)
        self.sweep_panel.outages_requested.connect(self.run_outage_limits)
        self.sweep_panel.outage_sweep_requested.connect(self.sweep_outage)
        self.sweep_panel.stop_requested.connect(self._stop_job)
        self.sweep_panel.csv_requested.connect(self.save_csv_dialog)
        self.pages.addTab(self.sweep_panel, "Load sweep")
        self.n1_panel = N1Panel()
        self.n1_panel.run_requested.connect(self.run_n1)
        self.n1_panel.stop_requested.connect(self._stop_job)
        self.n1_panel.compare_requested.connect(self.compare_outage)
        self.n1_panel.csv_requested.connect(self.save_csv_dialog)
        self.pages.addTab(self.n1_panel, "N−1 sweep")
        self.compare_panel = ComparePanel()
        self.compare_panel.restore_requested.connect(self.restore_version)
        self.compare_panel.csv_requested.connect(self.save_csv_dialog)
        self.compare_panel.versions_changed.connect(self._save_versions)
        self.compare_panel.bring_back_requested.connect(self.bring_back_versions)
        self.pages.addTab(self.compare_panel, "Compare")
        layout.addWidget(self.pages, stretch=1)

        # F5, F1 and Ctrl+D also work in the window of a plot that was popped out
        for place in right.findChildren(PopOut):
            place.plot_window.addActions([self.run_action, self.manual_action, self.dark_action])
        return right

    def _build_solver_box(self):
        box = QGroupBox("Newton-Raphson Solver")
        form = QFormLayout(box)

        defaults = Settings()
        self.tol_edit = QLineEdit(tolerance_text(defaults.tol_pu))
        self.tol_edit.setToolTip("Convergence limit for the largest power mismatch, in pu (e.g. 1e-6).")
        self.tol_edit.textChanged.connect(lambda: self.tol_edit.setStyleSheet(""))

        self.iter_spin = QSpinBox()
        self.iter_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)   # type, or use the arrow keys
        self.iter_spin.setRange(1, 1000)
        self.iter_spin.setValue(defaults.max_iter)
        stop_row = QHBoxLayout()
        stop_row.addWidget(self.tol_edit, stretch=1)
        stop_row.addWidget(QLabel("Max iterations"))
        stop_row.addWidget(self.iter_spin, stretch=1)
        form.addRow("Tolerance (pu)", stop_row)

        # Voltage limits: each bus's own limits from the case, or one manual pair for every bus.
        self.limits_combo = QComboBox()
        self.limits_combo.addItems(["From case", "Manual"])
        self.limits_combo.setToolTip(
            "From case: each bus uses min_vm_pu / max_vm_pu from the case, shown on the right\n"
            f"({DEFAULT_VMIN_PU}–{DEFAULT_VMAX_PU} pu where the case has none).\n"
            "Manual: the two values on the right apply to every bus.")
        self.manual_limits = (DEFAULT_VMIN_PU, DEFAULT_VMAX_PU)     # the last pair typed in
        self.vmin_spin = LimitSpinBox()
        self.vmax_spin = LimitSpinBox()
        for spin, value in [(self.vmin_spin, DEFAULT_VMIN_PU), (self.vmax_spin, DEFAULT_VMAX_PU)]:
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            spin.setRange(0.5, 1.5)
            spin.setDecimals(3)
            spin.setSingleStep(0.01)
            spin.setValue(value)
            spin.setEnabled(False)
        self.limits_combo.currentTextChanged.connect(self._limits_mode_changed)
        for spin in (self.vmin_spin, self.vmax_spin):
            fixed_width(spin, 70)
        limits_row = QHBoxLayout()
        limits_row.addWidget(self.limits_combo)
        limits_row.addWidget(self.vmin_spin)
        limits_row.addWidget(QLabel("–"))
        limits_row.addWidget(self.vmax_spin)
        limits_row.addStretch()
        form.addRow("Voltage limits (pu)", limits_row)

        # What to multiply the loads and generators by in a run. The case itself stays as it is.
        self.load_scale_spin, self.gen_scale_spin = QDoubleSpinBox(), QDoubleSpinBox()
        for spin in (self.load_scale_spin, self.gen_scale_spin):
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            spin.setRange(0.0, 100.0)
            spin.setDecimals(3)
            spin.setSingleStep(0.05)
            spin.setValue(1.0)
            fixed_width(spin, 70)
        self.load_scale_spin.setToolTip("P and Q of every load are multiplied by this in each run. The tables don't change.")
        self.gen_scale_spin.setToolTip("P of every generator is multiplied by this in each run. The tables don't change.")
        self.same_scale_check = QCheckBox("same as loads")
        self.same_scale_check.setToolTip("The generators share the added load in proportion to their P, as in NovaSIM.\n"
                                         "Without this, the slack supplies all of it.")
        self.same_scale_check.setChecked(True)
        self.load_scale_spin.valueChanged.connect(self._scale_changed)
        self.same_scale_check.toggled.connect(self._scale_changed)
        self._scale_changed()
        scale_row = QHBoxLayout()
        scale_row.addWidget(self.load_scale_spin)
        scale_row.addSpacing(12)
        scale_row.addWidget(QLabel("Generator P ×"))
        scale_row.addWidget(self.gen_scale_spin)
        scale_row.addWidget(self.same_scale_check)
        scale_row.addStretch()
        form.addRow("Loads ×", scale_row)

        self.auto_slack_check = QCheckBox("Pick a slack automatically")
        self.auto_slack_check.setToolTip("An island with a generator but no slack is not solved by default.\n"
                                         "With this on, the bus of its largest generator becomes the slack.")
        self.all_grids_check = QCheckBox("Every external grid is a slack")
        self.all_grids_check.setToolTip("By default the first external grid of an island is its slack, and any other one\n"
                                        "injects its p_mw and q_mvar (PQ). With this on, every external grid is a slack:\n"
                                        "each holds its own |V| and angle, and the network decides how they share the power.")

        self.q_limits_check = QCheckBox("Enforce generator Q limits")
        self.q_limits_check.setToolTip("Keeps the generators within min_q_mvar and max_q_mvar. A PV bus that would pass a limit\n"
                                       "becomes PQ with Q fixed at that limit, and goes back to PV when its voltage allows it.\n"
                                       "The network is solved again after each change.")
        options_row = QHBoxLayout()
        options_row.addWidget(self.q_limits_check)
        options_row.addSpacing(12)
        options_row.addWidget(self.auto_slack_check)
        options_row.addStretch()
        form.addRow("Options", options_row)
        grids_row = QHBoxLayout()
        grids_row.addWidget(self.all_grids_check)
        grids_row.addStretch()
        form.addRow("", grids_row)

        self.run_button = QPushButton("Run power flow (F5)")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self.run_power_flow)
        form.addRow(self.run_button)

        # A change here makes the results out of date, as an edit of the case does
        for signal in (self.tol_edit.textChanged, self.iter_spin.valueChanged, self.limits_combo.currentTextChanged,
                       self.vmin_spin.valueChanged, self.vmax_spin.valueChanged, self.load_scale_spin.valueChanged,
                       self.gen_scale_spin.valueChanged, self.same_scale_check.toggled, self.q_limits_check.toggled,
                       self.auto_slack_check.toggled, self.all_grids_check.toggled):
            signal.connect(lambda *_: self._update_stale_badge())
        return box

    def _draw_convergence(self, figure):
        """The largest mismatch at each iteration, on a log scale; one colour per solve when the Q
        limits made the network be solved again."""
        r = self.result
        if r is None or not r.mismatch_history:
            return "No results"
        ax = figure.add_subplot()
        history = np.maximum(np.array(r.mismatch_history, dtype=float), 1e-17)   # log scale: no zeros
        solves = np.array(r.history_solve) if r.history_solve else np.zeros(len(history), dtype=int)
        x = np.arange(len(history))
        for n, solve in enumerate(dict.fromkeys(solves)):
            part = solves == solve
            label = f"solve {solve}" if r.n_solves > 1 else "largest mismatch"     # solves count from 1
            ax.semilogy(x[part], history[part], "o-", ms=4, lw=1.5, color=C.SERIES[n % len(C.SERIES)], label=label)
            if n:
                ax.axvline(x[part][0] - 0.5, color=C.MUTED, lw=0.8, ls=":")
        settings = self.last_settings
        if settings is not None:
            ax.axhline(settings.tol_pu, color=C.WARN, lw=1.0, ls="--", label=f"tolerance {settings.tol_pu:g} p.u.")
        ax.set_xlabel("Iteration" + (" (all solves, one after the other)" if r.n_solves > 1 else ""))
        ax.set_ylabel("Largest mismatch (p.u.)")
        ax.set_title(f"{r.case_name}: " + ("converged" if r.converged else "not converged")
                     + f" in {plural(r.iterations, 'iteration')}", fontsize=9, color=C.TEXT)
        ax.xaxis.get_major_locator().set_params(integer=True)
        style_axes(ax)
        style_legend(ax.legend(fontsize=7, loc="lower left"))      # the mismatch starts high on the left
        return ""

    def _solver_state(self):
        """What the solver box (and Settings → Network model) says, to see whether it changed after a run."""
        manual = self.limits_combo.currentText() == "Manual"
        tol = self.tol_edit.text().strip()
        try:
            tol = float(tol)                     # "1e-6" and "0.000001" are the same tolerance
        except ValueError:
            pass
        return (tol, self.iter_spin.value(), manual,
                (self.vmin_spin.value(), self.vmax_spin.value()) if manual else None,
                self.load_scale_spin.value(), self.gen_scale_spin.value(), self.same_scale_check.isChecked(),
                self.q_limits_check.isChecked(), self.auto_slack_check.isChecked(), self.all_grids_check.isChecked(),
                self.prefs.open_ended_branches)

    def _sweep_state(self):
        """The part of the solver state that a study on the Load sweep page uses: not the scales
        or the Q limits, which the page sets itself."""
        state = self._solver_state()
        return state[:4] + state[8:]

    def _stale_reasons(self):
        reasons = ["the case was edited"] if self.case_stale else []
        if self.run_state is not None and self._solver_state() != self.run_state:
            reasons.append("the solver settings changed")
        return reasons

    def _update_stale_badge(self):
        """OUT OF DATE when the case or the solver settings changed after the run that is shown.
        The pages of the studies say so too, each for the settings it was run with."""
        reasons = self._stale_reasons() if self.result is not None else []
        self.stale_badge.setVisible(bool(reasons))
        if reasons:
            self.stale_badge.setToolTip(f"{' and '.join(reasons).capitalize()} after this run. Press F5 to run it again.")
        self.n1_panel.settings_changed(self.n1_state is not None and self._solver_state() != self.n1_state)
        sweep = self._sweep_state()
        self.sweep_panel.settings_changed(self.sweep_state is not None and sweep != self.sweep_state,
                                          self.outages_state is not None and sweep != self.outages_state)

    def _stale_note(self):
        """For a saved report or results: why they may not match what is on the screen."""
        reasons = self._stale_reasons() if not self.stale_badge.isHidden() else []
        return (f"{' and '.join(reasons).capitalize()} after this run, so these results don't include the latest changes."
                if reasons else "")

    def _build_results_page(self):
        page = QWidget()
        self.result_tabs = QTabWidget()

        # Summary
        self.summary = SummaryPanel()
        summary_scroll = QScrollArea()            # scrolls when the window is too low for all the tiles
        summary_scroll.setWidgetResizable(True)
        summary_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        summary_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        summary_scroll.setWidget(self.summary)
        self.summary.setAutoFillBackground(False)               # keep the white of the box behind it
        summary_scroll.viewport().setAutoFillBackground(False)
        self.result_tabs.addTab(summary_scroll, "Summary")

        # Buses, with a filter for voltage violations
        self.bus_results = None     # full bus table of the last run; the model may show a filtered part
        self.bus_base_kv = None     # bus name -> base kV, for showing |V| in kV
        self.bus_model = DataFrameModel(
            formats={"vm_pu": "{:.4f}", "va_degree": "{:.4f}", "vmin_pu": "{:.3f}", "vmax_pu": "{:.3f}",
                     "p_gen_mw": "{:.2f}", "q_gen_mvar": "{:.2f}"},
            background=self._bus_background,
        )
        # Filters: all buses, the violations, or one kind of them (one at a time)
        self.violations_only = QCheckBox("Show violations only")
        self.over_only = QCheckBox("Show overvoltages only")
        self.under_only = QCheckBox("Show undervoltages only")
        self.bus_filters = [self.violations_only, self.over_only, self.under_only]
        for box in self.bus_filters:
            box.toggled.connect(lambda checked, box=box: self._bus_filter_toggled(box, checked))
        filters = QHBoxLayout()
        for box in self.bus_filters:
            filters.addWidget(box)
        filters.addStretch()
        buses_page = QWidget()
        buses_layout = QVBoxLayout(buses_page)
        buses_layout.setContentsMargins(4, 4, 4, 4)
        buses_layout.addLayout(filters)
        buses_layout.addWidget(DataFrameView(self.bus_model, stretch_last=False))
        self.result_tabs.addTab(buses_page, "Buses")

        # Lines and transformers, with a filter for overloads
        self.branch_results = None
        self.branch_model = DataFrameModel(
            formats={"loading_percent": "{:.1f}", "p_from_mw": "{:.2f}", "q_from_mvar": "{:.2f}",
                     "p_to_mw": "{:.2f}", "q_to_mvar": "{:.2f}", "p_loss_mw": "{:.3f}", "q_loss_mvar": "{:.3f}",
                     "i_from_ka": "{:.4f}", "i_to_ka": "{:.4f}"},
            background=self._branch_background,
        )
        self.overloads_only = QCheckBox("Show overloads only")
        self.overloads_only.toggled.connect(self._fill_branch_table)
        branches_hint = QLabel("Positive P and Q flow into the branch. From is the HV side of a transformer.")
        branches_hint.setObjectName("muted")
        branches_top = QHBoxLayout()
        branches_top.addWidget(self.overloads_only)
        branches_top.addStretch()
        branches_top.addWidget(branches_hint)
        branches_page = QWidget()
        branches_layout = QVBoxLayout(branches_page)
        branches_layout.setContentsMargins(4, 4, 4, 4)
        branches_layout.addLayout(branches_top)
        branches_layout.addWidget(DataFrameView(self.branch_model, stretch_last=False))
        self.result_tabs.addTab(branches_page, "Branches")

        # |V| and angle profiles
        self.plots = ProfilePlots()
        self.result_tabs.addTab(PopOut(self.plots, "Profiles"), "Profiles")

        # Where a little more Q or P helps most
        self.actions = ActionPanel()
        self.actions.test_requested.connect(self.test_injection)
        self.actions.exact_requested.connect(self.find_exact_amount)
        self.result_tabs.addTab(PopOut(self.actions, "Where to act"), "Where to act")

        # Voltage sensitivities, from the Jacobian at the solution
        self.sensitivity = SensitivityPanel()
        self.result_tabs.addTab(PopOut(self.sensitivity, "Sensitivity", size=(780, 860)), "Sensitivity")

        # Convergence: largest mismatch at each iteration
        self.convergence_model = DataFrameModel(
            headers={"solve": "Solve", "iteration": "Iteration", "max_mismatch_pu": "Max mismatch (pu)"},
            formats={"max_mismatch_pu": "{:.3e}"},
        )
        self.convergence_plot = SweepPlot(self._draw_convergence)
        convergence = QSplitter(Qt.Orientation.Horizontal)
        convergence.setChildrenCollapsible(False)
        convergence.addWidget(DataFrameView(self.convergence_model, stretch_last=False))
        convergence.addWidget(PopOut(self.convergence_plot, "Convergence"))
        convergence.setSizes([260, 640])
        self.result_tabs.addTab(convergence, "Convergence")

        layout = QVBoxLayout(page)
        layout.addWidget(self.result_tabs)
        return page

    def _build_status_bar(self):
        self.status_badge = QLabel()
        self.status_detail = QLabel()
        self.alarm_badge = QLabel()               # shown only when something is outside its limits
        self.alarm_badge.setStyleSheet(badge_style("VIOLATIONS"))
        self.alarm_badge.hide()
        self.stale_badge = QLabel("OUT OF DATE")   # shown when the case changed after the last run
        self.stale_badge.setStyleSheet(badge_style("OUT OF DATE"))
        self.stale_badge.hide()
        self.case_label = QLabel("No case open")
        bar = self.statusBar()
        bar.addWidget(self.status_badge)          # left side
        bar.addWidget(self.status_detail)
        bar.addWidget(self.alarm_badge)
        bar.addWidget(self.stale_badge)
        bar.addPermanentWidget(self.case_label)   # right side

    def _set_badge(self, text, detail=""):
        self.status_badge.setText(text)
        self.status_badge.setStyleSheet(badge_style(text))
        self.status_detail.setText(detail)

    def _update_actions(self):
        running = self.worker is not None
        can_run = self.tables is not None and not running
        self.run_action.setEnabled(can_run)
        self.run_button.setEnabled(can_run)
        self.open_action.setEnabled(not running)
        self.new_action.setEnabled(not running)
        self.save_action.setEnabled(self.tables is not None)
        self.report_action.setEnabled(self.result is not None and not running)
        self.results_action.setEnabled(self.result is not None and not running)
        self.n1_panel.set_can_run(can_run)
        self.sweep_panel.set_can_run(can_run)
        self._update_element_buttons()

    def _update_element_buttons(self):
        """The Add and Delete buttons name the kind of element in the open tab."""
        word = ELEMENT_WORDS[INPUT_TABLES[self.case_tabs.currentIndex()]]
        self.add_button.setText(f"Add {word}…")
        self.delete_button.setText(f"Delete {word}")
        self.add_button.setEnabled(self.tables is not None)
        self.delete_button.setEnabled(self.tables is not None)

    # ------------------------------------------------------------------ case
    def open_case_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open case", self._start_folder(),
            "Case files (*.json *.xlsx *.xlsm);;JSON case files (*.json);;Excel workbooks (*.xlsx *.xlsm);;All files (*)")
        if path:
            self.open_case(path)

    def open_case(self, path):
        if not self._may_discard_changes():
            return
        path = Path(path)
        try:
            tables = load_case(path)
        except Exception as error:
            self._report_error("Could not open case", f"Could not read {path.name}: {error}")
            return

        missing = missing_parts(tables)
        if missing:
            self._report_error("Could not open case",
                               f"{path.name} is not a complete case file. " + " ".join(missing))
            return

        keep_versions = self._keep_versions()
        if keep_versions is None:
            return
        self.store.setValue("last_folder", str(path.parent))
        self._show_case(tables, path, keep_versions=keep_versions)
        self.messages.add("info", f"Opened {path.name}: {tables['Network']['name'][0]}, "
                                  f"{len(tables['Node'])} buses, {len(tables['Line'])} lines, "
                                  f"{len(tables['Transformer'])} transformers.")
        self.messages.add_messages([Message(level, text) for level, text in check_case(tables)])

    def _find_previous_versions(self):
        """The versions kept on the Compare page are saved each time they change (_save_versions). At the start,
        the file of the last time gets another name, so that this session doesn't overwrite it, and the
        Compare page offers to bring its versions back."""
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
        self.versions_path, self.previous_path = folder / "versions.json", folder / "versions of last time.json"
        self.versions_not_saved = False              # said once, not at every change
        self.previous_versions = []
        try:
            if self.versions_path.exists():
                os.replace(self.versions_path, self.previous_path)
            self.previous_versions = read_versions(self.previous_path)
        except (OSError, ValueError) as error:
            self.messages.add("warning", f"The versions kept the last time could not be read: {error}")
        if self.previous_versions:
            self.compare_panel.offer_previous([v.name for v in self.previous_versions])
            self.messages.add("info", f"The Compare page can bring back "
                                      f"{plural(len(self.previous_versions), 'version')} from the last time.")

    def _save_versions(self):
        """Keep the file up to date with the Compare page, so that closing the program loses no version."""
        versions = self.compare_panel.versions
        try:
            if versions:
                save_versions(versions, self.versions_path)
            else:
                self.versions_path.unlink(missing_ok=True)
        except (OSError, TypeError, ValueError) as error:
            if not self.versions_not_saved:
                self.messages.add("warning", f"The kept versions could not be saved, so closing the program would "
                                             f"lose them: {error}")
            self.versions_not_saved = True

    def bring_back_versions(self):
        """Solve the versions of the last time again, and put them on the Compare page."""
        stored = self.previous_versions
        if not stored or self._busy():
            return

        def show(solved):
            different = []
            for old, (result, same) in zip(stored, solved):
                path = Path(old.case_file) if old.case_file else None
                name = self.compare_panel.add(old.name, Version("", old.tables, result, old.settings, path))
                if not same:
                    different.append(name)
            self.previous_versions = []
            self.compare_panel.offer_previous([])
            if not self.versions_not_saved:          # they are in this session's file now
                self.previous_path.unlink(missing_ok=True)
            self.messages.add("info", f"Brought back {plural(len(stored), 'version')} from the last time.")
            if different:
                self.messages.add("warning", f"Not the same solution as the last time: {name_list(different)}.")
        self._start_job(lambda progress: [solve_again(v) for v in stored], show, "versions from the last time")

    def _keep_versions(self):
        """Before another case is opened: what should happen to the versions kept on the Compare page?
        True: keep them. False: forget them (or there are none). None: don't open the other case."""
        n = len(self.compare_panel.versions)
        if n == 0:
            return False
        buttons = QMessageBox.StandardButton
        box = QMessageBox(QMessageBox.Icon.Question, "PowerFlow IQ",
                          f"The Compare page has {plural(n, 'kept version')}. Keep {'it' if n == 1 else 'them'}?\n\n"
                          f"Buses and branches are matched by name, so comparing makes sense only between versions "
                          f"of the same network.", buttons.Yes | buttons.No | buttons.Cancel, parent=self)
        box.button(buttons.Yes).setText("Keep")
        box.button(buttons.No).setText("Forget")
        box.setDefaultButton(buttons.Yes)
        return {buttons.Yes: True, buttons.No: False}.get(buttons(box.exec()))

    def _show_case(self, tables, path, keep_versions=False, keep_studies=False):
        """Make `tables` the open case. path is None for a new case that has no file yet.
        keep_versions: the versions on the Compare page stay. keep_studies: so do the N−1 sweep and the
        load sweep, marked as out of date (for going back to a version)."""
        add_optional_columns(tables)
        self.tables = tables
        self.case_path = path
        self.modified = False
        for name in INPUT_TABLES:
            self._show_table(name)
        self.case_stack.setCurrentIndex(1)
        self._show_case_limits()
        self._update_title()
        self.show_result(None)   # results of the previous case no longer apply
        self.n1_panel.set_counts(tables)
        self.sweep_panel.set_counts(tables)
        if keep_studies:                         # they also serve as a reference for the next ones
            self.n1_panel.mark_stale()
            self.sweep_panel.mark_stale()
        else:
            self.n1_panel.clear()
            self.sweep_panel.clear()
        if keep_versions:
            self.compare_panel.set_latest(None, None, None)
        else:
            self.compare_panel.forget_all()
        self._update_actions()

    def _show_table(self, name):
        """Show a table of the case again after rows were added or deleted."""
        self.input_models[name].set_dataframe(self.tables[name])
        self.case_tabs.setTabText(INPUT_TABLES.index(name), f"{name} ({len(self.tables[name])})")

    def new_case_dialog(self):
        if not self._may_discard_changes():
            return
        dialog = NewCaseDialog(self, self.prefs.base_mva, self.prefs.f_hz)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        keep_versions = self._keep_versions()
        if keep_versions is None:
            return
        self._show_case(empty_case(*dialog.values()), None, keep_versions=keep_versions)
        self.messages.add("info", f"New case: {self.tables['Network']['name'][0]}. Add the buses first, "
                                  f"then the elements connected to them.")

    def save_case_dialog(self):
        """Save the case to a new file, JSON or Excel. Returns True if it was saved."""
        if self.tables is None:
            return False
        self._commit_edits()
        name = self.case_path.stem if self.case_path else str(self.tables["Network"]["name"][0])
        if self.modified and not name.endswith("_edited") and self.case_path:
            name += "_edited"        # so that the original case is not overwritten by accident
        filters = [JSON_FILTER, EXCEL_FILTER]
        if self.case_path is not None and self.case_path.suffix.lower() in EXCEL_SUFFIXES:
            filters.reverse()        # an Excel case is saved as Excel again, unless another kind is chosen
        suffix = ".json" if filters[0] == JSON_FILTER else ".xlsx"
        path, chosen = QFileDialog.getSaveFileName(self, "Save case as",
                                                   str(Path(self._start_folder()) / f"{name}{suffix}"),
                                                   ";;".join(filters), filters[0])
        if not path:
            return False
        if Path(path).suffix.lower() not in SAVE_SUFFIXES:
            path += ".xlsx" if chosen == EXCEL_FILTER else ".json"
        return self.save_case(path)

    def save_case(self, path):
        path = Path(path)
        if path.suffix.lower() not in SAVE_SUFFIXES:
            path = path.with_name(path.name + ".json")
        had_results = any(name.startswith("Result_") for name in self.tables)
        try:
            save_case(self.tables, path, keep_results=not self.modified)
        except PermissionError:
            self._report_error("Could not save case", f"Could not write {path.name}. If it is open in Excel, "
                                                      f"close it there and save again.")
            return False
        except Exception as error:
            self._report_error("Could not save case", f"Could not write {path.name}: {error}")
            return False
        note = (" The reference results of the original case were left out, because the case was edited."
                if had_results and self.modified else "")
        if self.modified:            # from now on this is an edited case, without reference results
            self.tables = {name: df for name, df in self.tables.items() if not name.startswith("Result_")}
        self.case_path = path
        self.modified = False
        self.store.setValue("last_folder", str(path.parent))
        self._update_title()
        self.messages.add("info", f"Saved {path.name}.{note}")
        return True

    def save_report_dialog(self):
        """Save the results of the last run as an HTML file."""
        if self.result is None:
            return
        name = f"{self.result.case_name or 'power flow'} report.html"
        path, _ = QFileDialog.getSaveFileName(self, "Save report", str(Path(self._start_folder()) / name),
                                              "HTML files (*.html)")
        if path:
            self.save_report(path)

    def save_report(self, path):
        path = Path(path)
        if path.suffix.lower() != ".html":
            path = path.with_name(path.name + ".html")
        note = self._stale_note()
        try:
            save_report(path, self.result, self.last_settings, self.plots.png(), note)
        except OSError as error:
            self._report_error("Could not save the report", f"Could not write {path.name}: {error}")
            return
        self.messages.add("info", f"Saved {path.name}. It opens in a browser, where it can be printed to PDF.")

    def _may_discard_changes(self):
        """Ask about unsaved changes. True if the open case may be closed."""
        if self.tables is not None:
            self._commit_edits()
        if not self.modified:
            return True
        buttons = QMessageBox.StandardButton
        answer = self._ask("The case has unsaved changes. Save them?",
                           buttons.Save | buttons.Discard | buttons.Cancel)
        if answer == buttons.Save:
            return self.save_case_dialog()
        return answer == buttons.Discard

    def _start_folder(self):
        folder = self.store.value("last_folder", "")
        if folder and Path(folder).is_dir():
            return folder
        cases = Path(__file__).resolve().parents[2] / "cases" / "json"
        return str(cases) if cases.is_dir() else str(Path.home())

    # ------------------------------------------------------------------ run
    def _read_settings(self):
        """Settings from the solver box, or None if a field is invalid."""
        text = self.tol_edit.text().strip()
        try:
            tol = float(text)
            valid = math.isfinite(tol) and tol > 0
        except ValueError:
            valid = False
        if not valid:
            self.tol_edit.setStyleSheet(f"QLineEdit {{ border: 2px solid {C.BAD}; }}")
            self.tol_edit.setFocus()
            self.messages.add("error", f"Tolerance '{text}' is not valid. "
                                       f"Enter a positive number such as 1e-6.")
            return None
        if tol > 1e-3:
            self.messages.add("warning", f"Tolerance {tol:g} pu is loose; the results may be inaccurate.")

        settings = Settings(tol_pu=tol, max_iter=self.iter_spin.value(),
                            auto_slack=self.auto_slack_check.isChecked(),
                            all_grids_slack=self.all_grids_check.isChecked(),
                            open_ended_branches=self.prefs.open_ended_branches,
                            enforce_q_limits=self.q_limits_check.isChecked(),
                            load_scale=self.load_scale_spin.value(), gen_scale=self.gen_scale_spin.value())
        if self.limits_combo.currentText() == "Manual":
            vmin, vmax = self.vmin_spin.value(), self.vmax_spin.value()
            if vmin >= vmax:
                self.messages.add("error", f"The lower voltage limit ({vmin:.3f} pu) must be below "
                                           f"the upper one ({vmax:.3f} pu).")
                return None
            settings.manual_vmin_pu, settings.manual_vmax_pu = vmin, vmax
        return settings

    def _show_settings(self, settings):
        """Put the settings of an earlier run back in the solver box (the opposite of _read_settings)."""
        self.tol_edit.setText(tolerance_text(settings.tol_pu))
        self.iter_spin.setValue(settings.max_iter)
        if settings.manual_vmin_pu is None:
            self.limits_combo.setCurrentText("From case")
        else:
            self.limits_combo.setCurrentText("Manual")
            self.vmin_spin.show_manual(settings.manual_vmin_pu)
            self.vmax_spin.show_manual(settings.manual_vmax_pu)
        if settings.gen_scale != settings.load_scale:
            self.same_scale_check.setChecked(False)
        self.load_scale_spin.setValue(settings.load_scale)
        self.gen_scale_spin.setValue(settings.gen_scale)
        self.q_limits_check.setChecked(settings.enforce_q_limits)
        self.auto_slack_check.setChecked(settings.auto_slack)
        self.all_grids_check.setChecked(settings.all_grids_slack)

    def _scale_changed(self):
        """The generators follow the scale of the loads, unless the box is unticked."""
        same = self.same_scale_check.isChecked()
        self.gen_scale_spin.setEnabled(not same)
        if same:
            self.gen_scale_spin.setValue(self.load_scale_spin.value())

    def _limits_mode_changed(self, mode):
        """Manual brings back the last manual pair. From case shows the limits of the case."""
        manual = mode == "Manual"
        if not manual:
            self.manual_limits = (self.vmin_spin.value(), self.vmax_spin.value())
        self.vmin_spin.setEnabled(manual)
        self.vmax_spin.setEnabled(manual)
        if manual:
            self.vmin_spin.show_manual(self.manual_limits[0])
            self.vmax_spin.show_manual(self.manual_limits[1])
        else:
            self._show_case_limits()

    def _show_case_limits(self):
        """With From case, show the limits the next run will use."""
        if self.limits_combo.currentText() != "From case":
            return
        if self.tables is None or len(self.tables["Node"]) == 0:
            lower, upper = [DEFAULT_VMIN_PU], [DEFAULT_VMAX_PU]
        else:
            limits = case_voltage_limits(self.tables)
            lower, upper = limits["min_vm_pu"][0], limits["max_vm_pu"][0]
        self.vmin_spin.show_case(lower)
        self.vmax_spin.show_case(upper)

    def run_power_flow(self):
        if self.tables is None:
            self.messages.add("warning", "Open a case first.")
            return
        if self.worker is not None:
            return
        settings = self._read_settings()
        if settings is None:
            return

        tables = self._copy_of_case()
        self.run_tables, self.run_settings = tables, settings
        self.run_state = self._solver_state()
        self._start_job(lambda progress: run_power_flow(tables, settings), self._on_result,
                        f"tolerance {settings.tol_pu:g} pu, max {settings.max_iter} iterations", is_run=True)

    def _copy_of_case(self):
        """A copy of the open case for a worker, so that the tables can be edited while it runs."""
        self._commit_edits()
        return {name: df.copy() for name, df in self.tables.items()}

    def _commit_edits(self):
        """Takes over a value that is still being typed in a cell of the case tables."""
        for view in self.input_views.values():
            view.commit_open_editor()

    def _start_job(self, function, on_result, detail, on_progress=None, on_end=None, is_run=False):
        """Run function(progress) in the background, one job at a time. on_result gets what it returns.
        is_run: a normal power flow, whose results go on the Results page (not a study)."""
        self.job_is_run = is_run
        self.worker = Worker(function, self)
        self.worker.result_ready.connect(on_result)
        self.worker.crashed.connect(self._on_crash)
        if on_progress is not None:
            self.worker.progressed.connect(on_progress)
        self.job_ended = on_end
        self.worker.finished.connect(self._on_worker_finished)
        self.edited_during_run = False
        self.badge_before_job = (self.status_badge.text(), self.status_detail.text())
        self._set_badge("RUNNING…", detail)
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        self._update_actions()
        self.worker.start()

    def _stop_job(self):
        if self.worker is not None:
            self.worker.stop()

    def _on_result(self, result):
        self.last_settings = self.run_settings   # the report says which settings the results belong to
        self.messages.add_messages(result.messages)
        self.show_result(result)
        self.compare_panel.set_latest(self.run_tables, result, self.run_settings, self.case_path)
        self.case_stale = self.edited_during_run
        self._update_stale_badge()
        errors = [m.text for m in result.messages if m.level == "error"]
        if errors:
            self._pending_dialog = ("warning", "\n\n".join(errors), None)

    def _on_crash(self, trace):
        last_line = trace.strip().splitlines()[-1]
        self.messages.add("error", f"Internal error: {last_line}")
        if self.job_is_run:
            self.show_result(None)
            self._set_badge("NOT SOLVED", "internal error, see Messages")
        self._pending_dialog = ("critical", f"The calculation stopped with an error:\n{last_line}", trace)

    def _on_worker_finished(self):
        self.worker.deleteLater()
        self.worker = None
        QApplication.restoreOverrideCursor()
        if self.job_ended is not None:
            self.job_ended()
        if self.status_badge.text() == "RUNNING…":       # a study: the badge goes back to the last run
            self._set_badge(*self.badge_before_job)
        self._update_actions()

        # Dialogs are shown only after the worker is cleaned up.
        dialog, self._pending_dialog = self._pending_dialog, None
        if dialog is not None:
            kind, text, details = dialog
            icon = QMessageBox.Icon.Critical if kind == "critical" else QMessageBox.Icon.Warning
            box = QMessageBox(icon, "PowerFlow IQ", text, parent=self)
            if details:
                box.setDetailedText(details)
            box.exec()

    # ------------------------------------------------------------------ studies
    def run_n1(self, kinds):
        """Take every element of these kinds out in turn, in the background."""
        settings = self._read_settings()
        if settings is None:
            return
        tables = self._copy_of_case()
        self.study_case = (tables, settings)
        self.study_state = self._solver_state()
        self.n1_panel.start_progress()
        self._start_job(lambda progress: run_n1(tables, settings, kinds, progress), self._on_n1_result,
                        "N−1 sweep", self.n1_panel.show_progress, self.n1_panel.end_progress)

    def _on_n1_result(self, result):
        self.messages.add_messages(result.messages)
        self.n1_case = self.study_case
        self.n1_state = self.study_state
        self.n1_panel.show_result(result)
        if self.edited_during_run:
            self.n1_panel.mark_stale()
        self._update_stale_badge()

    def run_sweep(self, start, stop, step, scale_generators, enforce_q_limits):
        """Raise the load step by step, in the background."""
        settings = self._sweep_settings(start, stop, enforce_q_limits)
        if settings is None:
            return
        tables = self._copy_of_case()
        self.study_state = self._sweep_state()
        self.sweep_panel.start_progress("sweep")
        self._start_job(lambda progress: run_sweep(tables, settings, start, stop, step, scale_generators, progress),
                        self._on_sweep_result, "load sweep", self.sweep_panel.show_progress, self.sweep_panel.end_progress)

    def _on_sweep_result(self, result):
        self.messages.add_messages(result.messages)
        self.sweep_state = self.study_state
        self.sweep_panel.show_result(result)
        if self.edited_during_run:
            self.sweep_panel.mark_stale()
        self._update_stale_badge()

    def _sweep_settings(self, start, stop, enforce_q_limits):
        """The solver settings for a study on the Load sweep page, or None if they are wrong."""
        settings = self._read_settings()
        if settings is None:
            return None
        if stop <= start:
            self.messages.add("error", f"The load sweep must end above the scale it starts from ({start:g}).")
            return None
        return replace(settings, enforce_q_limits=enforce_q_limits)      # the page has its own box for this

    def run_outage_limits(self, start, stop, step, scale_generators, enforce_q_limits, kinds):
        """The load sweep, and then the largest load with each element out in turn, in the background."""
        settings = self._sweep_settings(start, stop, enforce_q_limits)
        if settings is None or not kinds:
            return
        tables = self._copy_of_case()
        self.study_state = self._sweep_state()
        self.sweep_panel.start_progress("outages")
        self._start_job(lambda progress: run_outage_limits(tables, settings, start, stop, step, scale_generators,
                                                           kinds, progress),
                        self._on_outage_limits, "largest load under each outage", self.sweep_panel.show_progress,
                        self.sweep_panel.end_progress)

    def _on_outage_limits(self, study):
        self.messages.add_messages(study.messages)
        if study.base is not None and study.base.points:
            self.sweep_state = self.study_state
            self.sweep_panel.show_result(study.base)
        self.outages_state = self.study_state
        self.sweep_panel.show_outages(study)
        if self.edited_during_run:
            self.sweep_panel.mark_stale()
        self._update_stale_badge()

    def sweep_outage(self, table, row):
        """The full load sweep of one outage, shown with the sweep without outages as the reference."""
        study = self.sweep_panel.outages
        if study is None or self.worker is not None:
            return
        if self.sweep_panel.outages_stale:
            self.messages.add("error", "The case was edited after the outages were studied. Find the largest load "
                                       "under each outage again first.")
            return
        base = study.base
        label = self.sweep_panel.outage_label(table, row)
        # An outage without a solution at the starting load is swept from no load, up to where it ends
        start = base.start if self.sweep_panel.outage_value(table, row, "scale_max") >= base.start else 0.0
        settings = replace(base.first.network.settings, load_scale=1.0, gen_scale=1.0)
        tables = outage_case(self._copy_of_case(), table, row)

        def show(result):
            if result.points:
                self.sweep_panel.reference = base
            self._on_sweep_result(result)
            if result.points:
                self.sweep_panel.tabs.setCurrentIndex(0)
        self.sweep_panel.start_progress()
        self._start_job(lambda progress: run_sweep(tables, settings, start, base.stop, base.step,
                                                   base.scale_generators, progress, label=label),
                        show, f"load sweep, {label}", self.sweep_panel.show_progress, self.sweep_panel.end_progress)

    def _busy(self):
        """True, with a message, while a calculation runs: one at a time."""
        if self.worker is not None:
            self.messages.add("warning", "Wait until the calculation has finished (or press Stop), then try again.")
        return self.worker is not None

    def compare_outage(self, table, row):
        """Show one outage of the N-1 sweep next to the base case, on the Compare page."""
        if self._busy():
            return
        tables, settings = self.n1_case
        base = self.n1_panel.result.base
        changed = outage_case(tables, table, row)
        name = f"{tables[table]['name'].iloc[row]} out"

        def solve(progress):
            result = run_power_flow(changed, settings, start=base)
            if not result.converged:                 # as in the sweep: once more from a flat start
                result = run_power_flow(changed, settings)
            return result

        def show(result):
            a = self.compare_panel.add("N−1 base case", Version("", tables, base, settings, self.case_path))
            b = self.compare_panel.add(name, Version("", changed, result, settings, self.case_path))
            self.compare_panel.refresh(a=a, b=b)
            self.pages.setCurrentWidget(self.compare_panel)
        self._start_job(solve, show, name)

    def find_exact_amount(self):
        latest = self.compare_panel.latest
        if latest is not None and not self._busy():
            job, show = self.actions.amount_job(latest.tables, latest.settings)
            self._start_job(job, show, "finding the exact amount")

    def test_injection(self, bus, quantity, amount):
        """Solve a copy of the case with more Q or P at one bus, and compare it with the last run."""
        latest = self.compare_panel.latest
        if latest is None or self._busy():
            return
        tables, settings = latest.tables, latest.settings
        changed = with_injection(tables, bus, quantity, amount, settings.load_scale)
        name = f"{amount:+g} {'MVAr' if quantity == 'Q' else 'MW'} at {bus}"

        def solve(progress):
            result = run_power_flow(changed, settings, start=latest.result)
            if not result.converged:
                result = run_power_flow(changed, settings)
            return result

        def show(result):
            a = self.compare_panel.add("Before", latest)
            b = self.compare_panel.add(name, Version("", changed, result, settings, latest.path))
            self.compare_panel.refresh(a=a, b=b)
            self.messages.add("info", f"Tested {name}: " + (
                f"P losses {latest.result.p_loss_mw:.3f} → {result.p_loss_mw:.3f} MW, "
                f"voltage violations {sum(latest.result.count_violations())} → "
                f"{sum(result.count_violations())}. The open case didn't change." if result.converged else "no solution."))
            self.pages.setCurrentWidget(self.compare_panel)
        self._start_job(solve, show, f"testing {name}")

    def restore_version(self, version):
        """Make the case of a version that was kept the open case again, with the solver settings of its run."""
        if self.worker is not None:
            self.messages.add("warning", "Wait until the calculation has finished, then go back.")
            return
        if self._may_discard_changes():
            tables = {name: df.copy() for name, df in version.tables.items()}
            same_network = self.tables is not None and \
                str(tables["Network"]["name"][0]) == str(self.tables["Network"]["name"][0])
            self._show_case(tables, version.path, keep_versions=True, keep_studies=same_network)
            self.modified = True                     # not the same as the file any more
            self._update_title()
            s = version.settings
            self._show_settings(s)
            self.messages.add("info", f"The open case and the solver box are now those of \"{version.name}\": loads × "
                                      f"{s.load_scale:g}, generator P × {s.gen_scale:g}, generator Q limits "
                                      f"{'enforced' if s.enforce_q_limits else 'not enforced'}. Press F5 to run it.")
            if s.open_ended_branches != self.prefs.open_ended_branches:       # a preference: not changed here
                self.messages.add("warning", f"Settings → Network model has changed since \"{version.name}\" was run, "
                                             f"so the result can be different if a bus is out of service.")

    def save_csv_dialog(self, table, name):
        """Save a table of results as an Excel workbook or a CSV file."""
        case = str(self.tables["Network"]["name"][0]) if self.tables is not None else "case"
        path, chosen = QFileDialog.getSaveFileName(self, "Save table", str(Path(self._start_folder()) / f"{case} {name}.xlsx"),
                                                   f"{EXCEL_FILTER};;{CSV_FILTER}", EXCEL_FILTER)
        if path:
            if Path(path).suffix.lower() not in (".xlsx", ".csv"):
                path += ".csv" if chosen == CSV_FILTER else ".xlsx"
            self.save_csv(table, path)

    def save_csv(self, table, path):
        path = Path(path)
        if path.suffix.lower() not in (".xlsx", ".csv"):
            path = path.with_name(path.name + ".csv")
        try:
            save_table(table, path)
        except PermissionError:
            self._report_error("Could not save the file", f"Could not write {path.name}. If it is open in Excel, "
                                                          f"close it there and save again.")
            return
        except (OSError, ImportError) as error:
            self._report_error("Could not save the file", f"Could not write {path.name}: {error}")
            return
        self.messages.add("info", f"Saved {path.name}.")

    def save_results_dialog(self):
        """Save every table of the last run: an Excel workbook, or one CSV file per table."""
        if self.result is None:
            return
        name = f"{self.result.case_name or 'power flow'} results"
        path, chosen = QFileDialog.getSaveFileName(self, "Save results", str(Path(self._start_folder()) / f"{name}.xlsx"),
                                                   f"{EXCEL_FILTER};;CSV files, one per table (*.csv)", EXCEL_FILTER)
        if path:
            if Path(path).suffix.lower() not in (".xlsx", ".csv"):
                path += ".xlsx" if chosen == EXCEL_FILTER else ".csv"
            self.save_results(path)

    def save_results(self, path):
        try:
            written = save_results(self.result, self.last_settings, path)
        except PermissionError:
            self._report_error("Could not save the results", f"Could not write {Path(path).name}. If it is open "
                                                             f"in Excel, close it there and save again.")
            return
        except (OSError, ImportError) as error:
            self._report_error("Could not save the results", f"Could not write {Path(path).name}: {error}")
            return
        note = self._stale_note()
        files = written[0].name if len(written) == 1 else f"{len(written)} files ({written[0].name}, …)"
        self.messages.add("warning" if note else "info", f"Saved the results to {files}. {note}".strip())

    # ------------------------------------------------------------------ results
    def show_result(self, result):
        """Fill the results box and the status line. None clears them."""
        self.result = result
        self.alarm_badge.hide()
        self.case_stale = False
        self.stale_badge.hide()
        self.bus_results = None
        self.branch_results = None
        self._fill_bus_table()
        self._fill_branch_table()
        self.plots.show_result(result)     # clears itself unless the result converged
        self.actions.show_result(result)
        self.sensitivity.show_result(result)

        self.convergence_plot.draw()
        if result is None:
            self.summary.clear()
            self.convergence_model.set_dataframe(None)
            self._set_badge("NO RESULTS")
            return

        if result.converged:
            status = "CONVERGED" if result.q_settled else "CONVERGED · Q LIMITS UNSETTLED"
        elif result.mismatch_history:
            status = "NOT CONVERGED"
        else:
            status = "NOT SOLVED"
        self.status_text = STATUS_WORDS[status]
        self._fill_summary()

        time_ms = result.total_time_s * 1000
        if result.mismatch_history:
            history = pd.DataFrame({"solve": result.history_solve, "max_mismatch_pu": result.mismatch_history})
            history.insert(1, "iteration", history.groupby("solve").cumcount())   # counted from 0 in each solve
            if result.n_solves == 1:
                history = history.drop(columns="solve")
            self.convergence_model.set_dataframe(history)
            detail = (f"{plural(result.iterations, 'iteration')} · max mismatch "
                      f"{result.max_mismatch_pu:.2e} pu · {time_ms:.0f} ms")
        else:
            self.convergence_model.set_dataframe(None)
            detail = "see Messages"
        self._set_badge(status, detail)

        if not result.converged:
            return   # no bus results, losses or plots for a solution that did not converge

        buses = result.bus_table()
        buses["type"] = [BUS_TYPE_TEXT[kind] + (f" (at Q{limit})" if limit else "")
                         for kind, limit in zip(buses["type"], result.q_limit)]
        buses["status"] = buses["status"].map(STATUS_TEXT)
        buses = buses[["bus", "type", "vm_pu", "va_degree", "status", "p_gen_mw", "q_gen_mvar",
                       "vmin_pu", "vmax_pu"]]          # the status next to the voltage
        over, under = result.count_violations()
        overloads = result.count_overloads() if result.branch_flows is not None else 0
        alarms = ([f"{over + under} VOLTAGE VIOLATION{'S' if over + under > 1 else ''}"] if over or under else []) \
            + ([f"{overloads} OVERLOAD{'S' if overloads > 1 else ''}"] if overloads else []) \
            + (["SLACK P LIMIT"] if result.slack_p_outside else [])
        if alarms:
            self.alarm_badge.setText("⚠ " + " · ".join(alarms))
            self.alarm_badge.show()

        node = result.network.tables["Node"] if result.network is not None else None
        self.bus_base_kv = None if node is None else dict(zip(node["name"], node["base_kv"].astype(float)))
        self.bus_results = buses
        self._fill_bus_table()

        branches = result.branch_flows.copy()
        branches["status"] = branches["status"].map(BRANCH_STATUS_TEXT)
        self.branch_results = branches[["branch", "from_bus", "to_bus", "loading_percent", "status",
                                        "p_from_mw", "q_from_mvar", "p_to_mw", "q_to_mvar",
                                        "p_loss_mw", "q_loss_mvar", "i_from_ka", "i_to_ka"]]
        self._fill_branch_table()

    # ------------------------------------------------------------------ editing
    def _on_edit(self, table, row, column, old, new):
        """A cell of the case was changed: log it and mark the results as out of date."""
        df = self.tables[table]
        element = df.at[df.index[row], "name"] if "name" in df.columns else f"{table} row {row + 1}"
        if column == "in_service":
            state = "put back in service" if new else "taken out of service"
            self.messages.add("info", f"{element} {state}.")
        else:
            self.messages.add("info", f"{element}: {column} changed from {old} to {new}.")

        # Say straight away if the new value is wrong or unusual.
        for level, text in check_table(table, df.iloc[[row]], self._base_kv()):
            self.messages.add(level, text)
        self._case_changed()

    def _case_changed(self):
        self._show_case_limits()           # a limit may have been edited, or a bus added or deleted
        self.modified = True
        self._update_title()
        if self.worker is not None:
            self.edited_during_run = True  # the run has its own copy of the case, without this change
        self.case_stale = True
        self._update_stale_badge()
        self.n1_panel.mark_stale()
        self.n1_panel.set_counts(self.tables)
        self.sweep_panel.set_counts(self.tables)
        self.sweep_panel.mark_stale()

    def _base_kv(self):
        """{bus name: base voltage}, which the checks need."""
        return dict(zip(self.tables["Node"]["name"], self.tables["Node"]["base_kv"]))

    def _selected_rows(self, table):
        """Rows of the DataFrame with a selected cell, in order."""
        view = self.input_views[table]
        return sorted({view.proxy.mapToSource(index).row() for index in view.selectedIndexes()})

    def add_element(self):
        """Add a row to the table in the open tab."""
        table = INPUT_TABLES[self.case_tabs.currentIndex()]
        if table != "Node" and len(self.tables["Node"]) == 0:
            self._report_error("Add a bus first", "The case has no buses yet. Add a bus before adding elements.")
            return
        model = self.input_models[table]
        rows = self._selected_rows(table)
        df = self.tables[table]
        template = df.iloc[rows[0]].to_dict() if len(rows) else None     # start from the selected row
        dialog = AddElementDialog(table, self.tables, model.choices, template, self, units=self.prefs.units)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.insert_row(table, dialog.row)
            for text in dialog.warnings:
                self.messages.add("warning", text)

    def insert_row(self, table, row):
        df = self.tables[table]
        new = pd.DataFrame([row], columns=df.columns)
        self.tables[table] = new if len(df) == 0 else pd.concat([df, new], ignore_index=True)
        self._show_table(table)
        view = self.input_views[table]
        view.scrollTo(view.proxy.mapFromSource(self.input_models[table].index(len(df), 0)))
        where = " – ".join(str(row[c]) for c in BUS_COLUMNS if c in row)
        self.messages.add("info", f"Added {row['name']}{f' at {where}' if where else ''}.")
        self._case_changed()

    def delete_elements(self):
        """Delete the selected rows. A bus takes everything connected to it along (after asking)."""
        table = INPUT_TABLES[self.case_tabs.currentIndex()]
        rows = self._selected_rows(table) if self.tables is not None else []
        if not rows:
            self.messages.add("warning", f"Select the {ELEMENT_WORDS[table]} to delete first.")
            return
        doomed = {table: rows}                       # {table: rows to delete}
        names = list(self.tables[table]["name"].iloc[rows])
        text = f"Delete {name_list(names)}?"
        if table == "Node":
            attached = self._attached_elements(set(names))
            doomed.update(attached)
            if attached:
                lines = [f"{other}: {name_list(self.tables[other]['name'].iloc[r], 10)}"
                         for other, r in attached.items()]
                text = (f"Delete {name_list(names)}, together with everything connected there?\n\n"
                        + "\n".join(lines))
        buttons = QMessageBox.StandardButton
        if self._ask(text, buttons.Yes | buttons.Cancel) != buttons.Yes:
            return
        for name, r in doomed.items():
            deleted = list(self.tables[name]["name"].iloc[r])
            self.tables[name] = self.tables[name].drop(self.tables[name].index[r]).reset_index(drop=True)
            self._show_table(name)
            self.messages.add("info", f"Deleted from {name}: {name_list(deleted, 10)}.")
        self._case_changed()

    def _attached_elements(self, buses):
        """{table: rows} of the elements connected to these buses."""
        attached = {}
        for name in INPUT_TABLES[1:]:
            df = self.tables[name]
            at_bus = pd.Series(False, index=df.index)
            for column in BUS_COLUMNS:
                if column in df.columns:
                    at_bus |= df[column].isin(buses)
            if at_bus.any():
                attached[name] = [k for k, hit in enumerate(at_bus) if hit]
        return attached

    def _update_title(self):
        if self.tables is None:
            self.setWindowTitle("PowerFlow IQ")
            return
        name = str(self.tables["Network"]["name"][0])
        star = " *" if self.modified else ""
        self.setWindowTitle(f"PowerFlow IQ – {name}{star}")
        file_name = self.case_path.name if self.case_path else "not saved yet"
        network = self.tables["Network"]
        self.case_label.setText(f"{name} · {plural(len(self.tables['Node']), 'bus')} · "
                                f"{float(network['base_mva'][0]):g} MVA · {float(network['f_hz'][0]):g} Hz · {file_name}")

    def _fill_summary(self):
        r = self.result
        colour = (C.GOOD if r.q_settled else C.WARN) if r.converged else C.BAD
        self.summary.show_result(r, self.status_text, colour)

    def _bus_filter_toggled(self, box, checked):
        """The three filters work one at a time: ticking one unticks the others."""
        if checked:
            for other in self.bus_filters:
                if other is not box and other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
        self._fill_bus_table()

    def _fill_bus_table(self):
        """Show all buses, or only the violations (or one kind of them) when a filter is ticked.
        With kV in Settings → Units, |V| and the limits are shown in kV."""
        buses = self.bus_results
        statuses = {self.violations_only: VIOLATION_TEXTS, self.over_only: [STATUS_TEXT["over"]],
                    self.under_only: [STATUS_TEXT["under"]]}
        for box, texts in statuses.items():
            count = 0 if buses is None else int(buses["status"].isin(texts).sum())
            box.setText(box.text().split(" (")[0] + f" ({count})")
        for box, texts in statuses.items():
            if buses is not None and box.isChecked():
                buses = buses[buses["status"].isin(texts)].reset_index(drop=True)
        if buses is not None and self.prefs.result_units["V"] == "kV" and self.bus_base_kv is not None:
            base = buses["bus"].map(self.bus_base_kv).astype(float)
            buses = buses.copy()
            for column in ("vm_pu", "vmin_pu", "vmax_pu"):
                buses[column] = buses[column] * base
        self.bus_model.set_dataframe(buses)

    def _fill_branch_table(self):
        """Show all branches, or only the overloaded ones when the filter is ticked."""
        branches = self.branch_results
        overloaded = BRANCH_STATUS_TEXT["over"]
        n_over = 0 if branches is None else int((branches["status"] == overloaded).sum())
        self.overloads_only.setText(f"Show overloads only ({n_over})")
        if branches is not None and self.overloads_only.isChecked():
            branches = branches[branches["status"] == overloaded].reset_index(drop=True)
        self.branch_model.set_dataframe(branches)

    def _branch_background(self, row, column):
        """Light red behind the loading and status of an overloaded branch."""
        df = self.branch_model.dataframe()
        if column in ("loading_percent", "status") and df["status"].iat[row] == BRANCH_STATUS_TEXT["over"]:
            return QColor(C.BAD_BACKGROUND)
        return None

    def _bus_background(self, row, column):
        """Light red behind |V| and status of a bus outside its voltage limits."""
        df = self.bus_model.dataframe()
        if column in ("vm_pu", "status") and df["status"].iat[row] in VIOLATION_TEXTS:
            return QColor(C.BAD_BACKGROUND)
        return None

    # ------------------------------------------------------------------ manual
    def show_manual(self):
        """The User's Manual in its own window, opened at the part about the page in use."""
        if self.manual_window is None:
            self.manual_window = ManualWindow()
            self.manual_window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.manual_window.show()
        self.manual_window.raise_()
        self.manual_window.activateWindow()
        self.manual_window.show_section(self._manual_section())

    def _manual_section(self):
        """The heading of the manual about the page on the right (the Case data chapter is in the contents)."""
        page = self.pages.currentWidget()
        if page is self.n1_panel:
            return "N−1 sweep"
        if page is self.sweep_panel:
            return ["PV curves", "Closeness to collapse", "Table", "Under each outage"][self.sweep_panel.tabs.currentIndex()] \
                if self.sweep_panel.tabs.currentIndex() in (0, 1, 3) else "Load sweep"
        if page is self.compare_panel:
            return "Compare"
        if self.result is None:
            return "Getting started"
        return self.result_tabs.tabText(self.result_tabs.currentIndex())

    # ------------------------------------------------------------------ settings
    def settings_dialog(self):
        dialog = SettingsDialog(self.prefs, self)
        dialog.applied.connect(self.apply_prefs)
        dialog.exec()

    def apply_prefs(self, prefs):
        """Use new Settings: font size, units, decimal places (the New case values are read when needed)."""
        font_changed = prefs.font_size != self.prefs.font_size
        self.prefs = prefs
        prefs.save(self.store)
        if prefs.dark != self.dark_action.isChecked():
            self.dark_action.setChecked(prefs.dark)
        table_model.DECIMALS = prefs.decimals
        if font_changed:
            set_font_size(QApplication.instance(), prefs.font_size)
        self._apply_labels()
        for view in self.findChildren(DataFrameView):
            view.source_model.refresh()
            view._fit_columns()
        self._fill_bus_table()
        self._update_stale_badge()                 # Network model is part of the solver state

    def _apply_labels(self):
        """Column names and units of the case tables and the Buses and Branches tables, from Settings."""
        for name, model in self.input_models.items():
            tags = list(TABLE_FIELDS[name]) + list(OPTIONAL_FIELDS.get(name, {}))
            model.headers, model.scales, model.header_tips = table_columns(name, tags, self.prefs.units)
            model.display_texts = {tag: texts for tag, texts in DISPLAY_TEXTS.items() if tag in tags}
        units = self.prefs.result_units
        V, P, Q = units["V"], units["P"], units["Q"]
        V = "p.u." if V == "pu" else V
        kw, kvar = factor("P", P), factor("Q", Q)
        self.bus_model.headers = {
            "bus": "Bus", "type": "Type used", "vm_pu": f"|V| ({V})", "va_degree": "Angle (°)",
            "status": "Status", "p_gen_mw": f"P<sub>gen</sub> ({P})", "q_gen_mvar": f"Q<sub>gen</sub> ({Q})",
            "vmin_pu": f"Lower Voltage Limit ({V})", "vmax_pu": f"Upper Voltage Limit ({V})"}
        self.bus_model.header_tips = {"p_gen_mw": "P supplied by the generators and external grids at the bus",
                                      "q_gen_mvar": "Q supplied by the generators and external grids at the bus"}
        self.bus_model.scales = {c: f for c, f in [("p_gen_mw", kw), ("q_gen_mvar", kvar)] if f != 1.0}
        self.bus_model.formats.update({"vm_pu": "{:.4f}" if units["V"] == "pu" else "{:.3f}",
                                       "vmin_pu": "{:.3f}", "vmax_pu": "{:.3f}"})
        self.branch_model.headers = {
            "branch": "Branch", "from_bus": "From", "to_bus": "To", "loading_percent": "Loading (%)",
            "status": "Status", "p_from_mw": f"P<sub>from</sub> ({P})", "q_from_mvar": f"Q<sub>from</sub> ({Q})",
            "p_to_mw": f"P<sub>to</sub> ({P})", "q_to_mvar": f"Q<sub>to</sub> ({Q})",
            "p_loss_mw": f"P<sub>loss</sub> ({P})", "q_loss_mvar": f"Q<sub>loss</sub> ({Q})",
            "i_from_ka": "I<sub>from</sub> (kA)", "i_to_ka": "I<sub>to</sub> (kA)"}
        self.branch_model.scales = {c: f for c, f in [("p_from_mw", kw), ("p_to_mw", kw), ("p_loss_mw", kw),
                                                      ("q_from_mvar", kvar), ("q_to_mvar", kvar),
                                                      ("q_loss_mvar", kvar)] if f != 1.0}

    def set_dark_mode(self, dark):
        """Switch between the light and the dark colours, and draw everything again."""
        self.store.setValue("dark_mode", "true" if dark else "false")
        self.prefs.dark = dark
        apply_theme(QApplication.instance(), DARK if dark else LIGHT)
        self.status_badge.setStyleSheet(badge_style(self.status_badge.text()))
        self.alarm_badge.setStyleSheet(badge_style("VIOLATIONS"))
        self.stale_badge.setStyleSheet(badge_style("OUT OF DATE"))
        self.messages.update_colours()
        self.n1_panel.update_colours()
        if self.result is not None:
            self._fill_summary()
        for panel in (self.plots, self.actions, self.sensitivity, self.compare_panel.plot, self.sweep_panel.pv_plot,
                      self.sweep_panel.collapse_plot, self.sweep_panel.outage_plot, self.convergence_plot):
            panel.redraw()
            panel.toolbar.update_icons()

    # ------------------------------------------------------------------ helpers
    def _ask(self, text, buttons):
        """A question with the given buttons. Returns the button that was pressed."""
        box = QMessageBox(QMessageBox.Icon.Question, "PowerFlow IQ", text, buttons, parent=self)
        return QMessageBox.StandardButton(box.exec())

    def _report_error(self, title, text):
        self.messages.add("error", text)
        QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self).exec()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if urls and urls[0].toLocalFile().lower().endswith(CASE_SUFFIXES) and self.worker is None:
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.open_case(event.mimeData().urls()[0].toLocalFile())

    def _restore_window_state(self):
        geometry = self.store.value("geometry")
        if geometry is None or not self.restoreGeometry(geometry):
            self.resize(1280, 800)

    def closeEvent(self, event):
        if not self._may_discard_changes():
            event.ignore()
            return
        if self.worker is not None:
            self.worker.stop()     # a study ends at its next progress report; a single run finishes first
            self.worker.wait()
        self.store.setValue("geometry", self.saveGeometry())
        for place in self.findChildren(PopOut):
            place.put_back()                   # the windows of the plots close with this one
        if self.manual_window is not None:
            self.manual_window.close()         # a window of its own; it would keep the program running
        super().closeEvent(event)
