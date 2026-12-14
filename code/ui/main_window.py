"""Main window of the power flow tool."""

import math
import traceback
from pathlib import Path

import pandas as pd
from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPushButton, QSpinBox, QSplitter,
                               QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from case_io import load_case
from engine import DEFAULT_VMAX_PU, DEFAULT_VMIN_PU, Settings, plural, run_power_flow
from ui.messages_panel import MessagesPanel
from ui.plots import ProfilePlots
from ui.table_model import DataFrameModel, DataFrameView

INPUT_TABLES = ["Node", "ExternalGrid", "Generator", "Load", "Shunt", "Line", "Transformer"]
BUS_TYPE_TEXT = {"slack": "Slack", "pv": "PV", "pq": "PQ"}
STATUS_TEXT = {"over": "Overvoltage", "under": "Undervoltage", "ok": ""}
VIOLATION_BACKGROUND = QColor("#ffcdd2")   # light red behind |V| and status of a violating bus

BADGE_STYLE = "QLabel {{ background: {bg}; color: white; font-weight: bold; padding: 2px 10px; border-radius: 3px; }}"
BADGE_COLOURS = {
    "NO RESULTS": "#757575",
    "RUNNING…": "#1565c0",
    "CONVERGED": "#2e7d32",
    "NOT CONVERGED": "#c62828",
    "NOT SOLVED": "#c62828",
    "VIOLATIONS": "#c62828",
}
INVALID_FIELD_STYLE = "QLineEdit { border: 2px solid #c62828; }"


class PowerFlowWorker(QThread):
    """Runs the power flow in a background thread so the window stays responsive."""
    result_ready = Signal(object)    # a PowerFlowResult
    crashed = Signal(str)            # traceback text of an unexpected exception

    def __init__(self, tables, settings, parent=None):
        super().__init__(parent)
        self.tables = tables
        self.settings = settings

    def run(self):
        try:
            self.result_ready.emit(run_power_flow(self.tables, self.settings))
        except Exception:
            self.crashed.emit(traceback.format_exc())


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.tables = None        # the open case, {table name: DataFrame}
        self.case_path = None
        self.result = None        # the last PowerFlowResult
        self.worker = None
        self._pending_dialog = None   # error dialog to show once a run has finished
        self.store = QSettings()  # remembers window size and last folder between sessions

        self.setWindowTitle("Power Flow Analysis")
        self.setAcceptDrops(True)

        self._build_actions()
        self._build_central()
        self._build_menu()
        self._build_status_bar()
        self._restore_window_state()

        self.show_result(None)
        self._update_actions()

    # ------------------------------------------------------------------ layout
    def _build_actions(self):
        self.open_action = QAction("&Open case…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.open_case_dialog)

        self.run_action = QAction("&Run power flow", self)
        self.run_action.setShortcuts([QKeySequence("F5"), QKeySequence("Ctrl+R")])
        self.run_action.triggered.connect(self.run_power_flow)
        self.addAction(self.run_action)   # F5 works anywhere in the window

        self.exit_action = QAction("E&xit", self)
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self.close)

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.open_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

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
        main.setSizes([600, 140])
        self.setCentralWidget(main)

    def _build_case_box(self):
        box = QGroupBox("Case data")
        box.setMinimumWidth(300)

        self.case_tabs = QTabWidget()
        self.input_models = {}
        for name in INPUT_TABLES:
            model = DataFrameModel()
            self.input_models[name] = model
            self.case_tabs.addTab(DataFrameView(model), name)

        placeholder = QLabel("Open a case with File → Open case (Ctrl+O),\n"
                             "or drop a JSON case file on this window.")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setStyleSheet("color: #757575;")

        self.case_stack = QStackedWidget()
        self.case_stack.addWidget(placeholder)     # page 0: nothing open
        self.case_stack.addWidget(self.case_tabs)  # page 1: the tables

        layout = QVBoxLayout(box)
        layout.addWidget(self.case_stack)
        return box

    def _build_right_side(self):
        right = QWidget()
        right.setMinimumWidth(360)
        layout = QVBoxLayout(right)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_solver_box())
        layout.addWidget(self._build_results_box(), stretch=1)
        return right

    def _build_solver_box(self):
        box = QGroupBox("Newton-Raphson Solver")
        form = QFormLayout(box)

        defaults = Settings()
        self.tol_edit = QLineEdit(f"{defaults.tol_pu:g}".replace("e-0", "e-"))   # "1e-6", not "1e-06"
        self.tol_edit.setToolTip("Convergence limit for the largest power mismatch, in pu (e.g. 1e-6).")
        self.tol_edit.textChanged.connect(lambda: self.tol_edit.setStyleSheet(""))
        form.addRow("Tolerance (pu)", self.tol_edit)

        self.iter_spin = QSpinBox()
        self.iter_spin.setRange(1, 1000)
        self.iter_spin.setValue(defaults.max_iter)
        form.addRow("Max iterations", self.iter_spin)

        # Voltage limits: each bus's own limits from the case, or one manual pair for every bus.
        self.limits_combo = QComboBox()
        self.limits_combo.addItems(["From case", "Manual"])
        self.limits_combo.setToolTip(
            "From case: each bus uses min_vm_pu / max_vm_pu from the case file\n"
            f"({DEFAULT_VMIN_PU}–{DEFAULT_VMAX_PU} pu where the case has none).\n"
            "Manual: the two values on the right apply to every bus.")
        self.vmin_spin = QDoubleSpinBox()
        self.vmax_spin = QDoubleSpinBox()
        for spin, value in [(self.vmin_spin, DEFAULT_VMIN_PU), (self.vmax_spin, DEFAULT_VMAX_PU)]:
            spin.setRange(0.5, 1.5)
            spin.setDecimals(3)
            spin.setSingleStep(0.01)
            spin.setValue(value)
            spin.setEnabled(False)
        self.limits_combo.currentTextChanged.connect(self._limits_mode_changed)
        limits_row = QHBoxLayout()
        limits_row.addWidget(self.limits_combo)
        limits_row.addWidget(self.vmin_spin)
        limits_row.addWidget(QLabel("–"))
        limits_row.addWidget(self.vmax_spin)
        form.addRow("Voltage limits (pu)", limits_row)

        self.run_button = QPushButton("Run power flow (F5)")
        self.run_button.clicked.connect(self.run_power_flow)
        form.addRow(self.run_button)
        return box

    def _build_results_box(self):
        box = QGroupBox("Results")
        self.result_tabs = QTabWidget()

        # Summary
        summary = QWidget()
        form = QFormLayout(summary)
        self.summary_labels = {}
        for key, text in [
            ("case", "Case"), ("status", "Status"),
            ("iterations", "Iterations"), ("mismatch", "Max mismatch"),
            ("time", "Solution time"), ("stages", "  by stage"),
            ("p_loss", "Total P losses"), ("q_loss", "Total Q losses"),
            ("v_min", "Lowest |V|"), ("v_max", "Highest |V|"),
            ("limits", "Voltage limits"), ("violations", "Violations"),
        ]:
            label = QLabel()
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
            self.summary_labels[key] = label
            form.addRow(text, label)
        self.result_tabs.addTab(summary, "Summary")

        # Buses, with a filter for voltage violations
        self.bus_results = None     # full bus table of the last run; the model may show a filtered part
        self.bus_model = DataFrameModel(
            headers={"bus": "Bus", "type": "Type", "vm_pu": "|V| (pu)", "va_degree": "Angle (deg)",
                     "vmin_pu": "Vmin (pu)", "vmax_pu": "Vmax (pu)", "status": "Status"},
            formats={"vm_pu": "{:.4f}", "va_degree": "{:.4f}", "vmin_pu": "{:.3f}", "vmax_pu": "{:.3f}"},
            background=self._bus_background,
        )
        self.violations_only = QCheckBox("Show violations only")
        self.violations_only.toggled.connect(self._fill_bus_table)
        buses_page = QWidget()
        buses_layout = QVBoxLayout(buses_page)
        buses_layout.setContentsMargins(4, 4, 4, 4)
        buses_layout.addWidget(self.violations_only)
        buses_layout.addWidget(DataFrameView(self.bus_model, stretch_last=False))
        self.result_tabs.addTab(buses_page, "Buses")

        # |V| and angle profiles
        self.plots = ProfilePlots()
        self.result_tabs.addTab(self.plots, "Profiles")

        # Convergence: largest mismatch at each iteration
        self.convergence_model = DataFrameModel(
            headers={"iteration": "Iteration", "max_mismatch_pu": "Max mismatch (pu)"},
            formats={"max_mismatch_pu": "{:.3e}"},
        )
        self.result_tabs.addTab(DataFrameView(self.convergence_model, stretch_last=False), "Convergence")

        layout = QVBoxLayout(box)
        layout.addWidget(self.result_tabs)
        return box

    def _build_status_bar(self):
        self.status_badge = QLabel()
        self.status_detail = QLabel()
        self.alarm_badge = QLabel()               # shown only when there are voltage violations
        self.alarm_badge.setStyleSheet(BADGE_STYLE.format(bg=BADGE_COLOURS["VIOLATIONS"]))
        self.alarm_badge.hide()
        self.case_label = QLabel("No case open")
        bar = self.statusBar()
        bar.addWidget(self.status_badge)          # left side
        bar.addWidget(self.status_detail)
        bar.addWidget(self.alarm_badge)
        bar.addPermanentWidget(self.case_label)   # right side

    def _set_badge(self, text, detail=""):
        self.status_badge.setText(text)
        self.status_badge.setStyleSheet(BADGE_STYLE.format(bg=BADGE_COLOURS[text]))
        self.status_detail.setText(detail)

    def _update_actions(self):
        running = self.worker is not None
        can_run = self.tables is not None and not running
        self.run_action.setEnabled(can_run)
        self.run_button.setEnabled(can_run)
        self.open_action.setEnabled(not running)

    # ------------------------------------------------------------------ case
    def open_case_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open case", self._start_folder(), "JSON case files (*.json);;All files (*)")
        if path:
            self.open_case(path)

    def open_case(self, path):
        path = Path(path)
        try:
            tables = load_case(path)
        except Exception as error:
            self._report_error("Could not open case", f"Could not read {path.name}: {error}")
            return

        missing = [name for name in ["Network"] + INPUT_TABLES if name not in tables]
        if missing:
            self._report_error("Could not open case",
                               f"{path.name} is missing these tables: {', '.join(missing)}.")
            return

        self.tables = tables
        self.case_path = path
        self.store.setValue("last_folder", str(path.parent))

        for name in INPUT_TABLES:
            self.input_models[name].set_dataframe(tables[name])
            self.case_tabs.setTabText(INPUT_TABLES.index(name), f"{name} ({len(tables[name])})")
        self.case_stack.setCurrentIndex(1)

        case_name = str(tables["Network"]["name"][0])
        n_buses = len(tables["Node"])
        self.setWindowTitle(f"Power Flow Analysis – {case_name}")
        self.case_label.setText(f"{case_name} · {n_buses} buses · {path.name}")
        self.messages.add("info", f"Opened {path.name}: {case_name}, {n_buses} buses, "
                                  f"{len(tables['Line'])} lines, {len(tables['Transformer'])} transformers.")

        self.show_result(None)   # results of the previous case no longer apply
        self._update_actions()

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
            self.tol_edit.setStyleSheet(INVALID_FIELD_STYLE)
            self.tol_edit.setFocus()
            self.messages.add("error", f"Tolerance '{text}' is not valid. "
                                       f"Enter a positive number such as 1e-6.")
            return None
        if tol > 1e-3:
            self.messages.add("warning", f"Tolerance {tol:g} pu is loose; the results may be inaccurate.")

        settings = Settings(tol_pu=tol, max_iter=self.iter_spin.value())
        if self.limits_combo.currentText() == "Manual":
            vmin, vmax = self.vmin_spin.value(), self.vmax_spin.value()
            if vmin >= vmax:
                self.messages.add("error", f"The lower voltage limit ({vmin:.3f} pu) must be below "
                                           f"the upper one ({vmax:.3f} pu).")
                return None
            settings.manual_vmin_pu, settings.manual_vmax_pu = vmin, vmax
        return settings

    def _limits_mode_changed(self, mode):
        manual = mode == "Manual"
        self.vmin_spin.setEnabled(manual)
        self.vmax_spin.setEnabled(manual)

    def run_power_flow(self):
        if self.tables is None:
            self.messages.add("warning", "Open a case first.")
            return
        if self.worker is not None:
            return
        settings = self._read_settings()
        if settings is None:
            return

        # The worker gets its own copy, so the tables can be edited while it runs.
        tables = {name: df.copy() for name, df in self.tables.items()}
        self.worker = PowerFlowWorker(tables, settings, self)
        self.worker.result_ready.connect(self._on_result)
        self.worker.crashed.connect(self._on_crash)
        self.worker.finished.connect(self._on_worker_finished)

        self._set_badge("RUNNING…", f"tolerance {settings.tol_pu:g} pu, "
                                    f"max {settings.max_iter} iterations")
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        self._update_actions()
        self.worker.start()

    def _on_result(self, result):
        self.result = result
        self.messages.add_messages(result.messages)
        self.show_result(result)
        errors = [m.text for m in result.messages if m.level == "error"]
        if errors:
            self._pending_dialog = ("warning", "\n\n".join(errors), None)

    def _on_crash(self, trace):
        last_line = trace.strip().splitlines()[-1]
        self.messages.add("error", f"Internal error: {last_line}")
        self.show_result(None)
        self._set_badge("NOT SOLVED", "internal error, see Messages")
        self._pending_dialog = ("critical", f"The power flow stopped with an error:\n{last_line}", trace)

    def _on_worker_finished(self):
        self.worker.deleteLater()
        self.worker = None
        QApplication.restoreOverrideCursor()
        self._update_actions()

        # Dialogs are shown only after the worker is cleaned up.
        dialog, self._pending_dialog = self._pending_dialog, None
        if dialog is not None:
            kind, text, details = dialog
            icon = QMessageBox.Icon.Critical if kind == "critical" else QMessageBox.Icon.Warning
            box = QMessageBox(icon, "Power flow", text, parent=self)
            if details:
                box.setDetailedText(details)
            box.exec()

    # ------------------------------------------------------------------ results
    def show_result(self, result):
        """Fill the results box and the status line. None clears them."""
        labels = self.summary_labels
        for label in labels.values():
            label.setText("–")
            label.setStyleSheet("")
        self.alarm_badge.hide()
        self.bus_results = None
        self._fill_bus_table()
        self.plots.show_result(result)     # clears itself unless the result converged

        if result is None:
            self.convergence_model.set_dataframe(None)
            self._set_badge("NO RESULTS")
            return

        if result.converged:
            status = "CONVERGED"
        elif result.mismatch_history:
            status = "NOT CONVERGED"
        else:
            status = "NOT SOLVED"

        time_ms = result.total_time_s * 1000
        labels["case"].setText(result.case_name)
        labels["status"].setText(status)
        labels["status"].setStyleSheet(f"color: {BADGE_COLOURS[status]}; font-weight: bold;")
        labels["time"].setText(f"{time_ms:.1f} ms")
        labels["stages"].setText(", ".join(f"{stage} {t * 1000:.1f} ms"
                                           for stage, t in result.timings_s.items()
                                           if stage != "total"))

        if result.mismatch_history:
            labels["iterations"].setText(str(result.iterations))
            labels["mismatch"].setText(f"{result.max_mismatch_pu:.3e} pu")
            self.convergence_model.set_dataframe(pd.DataFrame({
                "iteration": range(len(result.mismatch_history)),
                "max_mismatch_pu": result.mismatch_history,
            }))
            detail = (f"{plural(result.iterations, 'iteration')} · max mismatch "
                      f"{result.max_mismatch_pu:.2e} pu · {time_ms:.0f} ms")
        else:
            self.convergence_model.set_dataframe(None)
            detail = "see Messages"
        self._set_badge(status, detail)

        if not result.converged:
            return   # no bus results, losses or plots for a solution that did not converge

        labels["p_loss"].setText(f"{result.p_loss_mw:.3f} MW")
        labels["q_loss"].setText(f"{result.q_loss_mvar:.3f} MVAr")

        buses = result.bus_table()
        buses["type"] = buses["type"].map(BUS_TYPE_TEXT)
        buses["status"] = buses["status"].map(STATUS_TEXT)
        lowest = buses.loc[buses["vm_pu"].idxmin()]
        highest = buses.loc[buses["vm_pu"].idxmax()]
        labels["v_min"].setText(f"{lowest.vm_pu:.4f} pu at {lowest.bus}")
        labels["v_max"].setText(f"{highest.vm_pu:.4f} pu at {highest.bus}")

        if result.limits_source == "manual":
            labels["limits"].setText(f"manual, {result.vmin_pu[0]:.3f}–{result.vmax_pu[0]:.3f} pu for every bus")
        else:
            labels["limits"].setText("from the case, per bus")
        over, under = result.count_violations()
        if over or under:
            labels["violations"].setText(f"{over} overvoltage, {under} undervoltage")
            labels["violations"].setStyleSheet(f"color: {BADGE_COLOURS['VIOLATIONS']}; font-weight: bold;")
            self.alarm_badge.setText(f"⚠ {over + under} VOLTAGE VIOLATION{'S' if over + under > 1 else ''}")
            self.alarm_badge.show()
        else:
            labels["violations"].setText("none")
            labels["violations"].setStyleSheet(f"color: {BADGE_COLOURS['CONVERGED']};")

        self.bus_results = buses
        self._fill_bus_table()

    def _fill_bus_table(self):
        """Show all buses, or only the violating ones when the filter is ticked."""
        buses = self.bus_results
        n_violations = 0 if buses is None else int((buses["status"] != "").sum())
        self.violations_only.setText(f"Show violations only ({n_violations})")
        if buses is not None and self.violations_only.isChecked():
            buses = buses[buses["status"] != ""].reset_index(drop=True)
        self.bus_model.set_dataframe(buses)

    def _bus_background(self, row, column):
        """Light red behind |V| and status of a bus outside its voltage limits."""
        df = self.bus_model.dataframe()
        if column in ("vm_pu", "status") and df["status"].iat[row] != "":
            return VIOLATION_BACKGROUND
        return None

    # ------------------------------------------------------------------ helpers
    def _report_error(self, title, text):
        self.messages.add("error", text)
        QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self).exec()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if urls and urls[0].toLocalFile().lower().endswith(".json") and self.worker is None:
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.open_case(event.mimeData().urls()[0].toLocalFile())

    def _restore_window_state(self):
        geometry = self.store.value("geometry")
        if geometry is None or not self.restoreGeometry(geometry):
            self.resize(1280, 800)

    def closeEvent(self, event):
        if self.worker is not None:
            self.worker.wait()     # a run cannot be stopped half way; let it finish
        self.store.setValue("geometry", self.saveGeometry())
        super().closeEvent(event)
