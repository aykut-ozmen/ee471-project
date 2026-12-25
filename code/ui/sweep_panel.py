"""The Load sweep page: PV curves, how close the case is to voltage collapse, and the largest
load under each outage."""

import html

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QProgressBar, QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from engine import plural
from load_sweep import PAST_P_LIMIT, collapse_outlook, ended_by_limit, p_limit_text
from outage_limits import BEYOND, LOAD_CUT, LOAD_LOST, LOW_MARGIN, MIN_MARGIN, NO_SOLUTION
from ui.n1_panel import KIND_TEXT
from ui.plots import PlotToolbar, style_axes, style_legend
from ui.popout import PopOut
from ui.labels import out_of_date
from ui.table_model import DataFrameModel, DataFrameView
from ui.theme import C, fixed_width

MAX_CURVES = 8           # one per colour in the theme
MAX_BARS = 30            # outages in the bar chart; the table has all of them
BAR_PIXELS = 15          # height of one bar with its gap; fewer bars are drawn in a low plot


class SweepPanel(QWidget):
    run_requested = Signal(float, float, float, bool, bool)   # from, to, step, generators too, Q limits
    outages_requested = Signal(float, float, float, bool, bool, tuple)   # the same, and the kinds to take out
    outage_sweep_requested = Signal(str, int)                  # table and row of one outage to sweep
    stop_requested = Signal()
    csv_requested = Signal(object, str)                        # a DataFrame, and a name for the file

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.reference = None         # an earlier sweep, drawn dashed next to the new one
        self.outages = None           # outage_limits.OutageLimits
        self.outages_stale = False    # the case was edited after them
        self.case_edited = False      # ... after the sweep
        self.sweep_settings_differ = self.outage_settings_differ = False
        self.headline_text = self.outage_text = ""
        self.can_run = False
        self.progress_kind = "sweep"

        def spin(value, low, high, step, tip):
            box = QDoubleSpinBox()
            box.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            box.setRange(low, high)
            box.setDecimals(2)
            box.setSingleStep(step)
            box.setValue(value)
            fixed_width(box, 56)
            box.setToolTip(tip)
            return box
        self.start_spin = spin(1.0, 0.0, 50.0, 0.1, "The first load scale. 1 is the case as it is.")
        self.stop_spin = spin(5.0, 0.1, 100.0, 0.5, "The sweep ends here, or earlier if there is no solution any more.")
        self.step_spin = spin(0.1, 0.01, 10.0, 0.05, "The steps get smaller by themselves near the largest load.")
        self.generators_check = QCheckBox("Generators too")
        self.generators_check.setChecked(True)
        self.generators_check.setToolTip("P of the generators grows with the load. Without this, the slack supplies all of it.")
        self.limits_check = QCheckBox("Q limits")
        self.limits_check.setChecked(True)
        self.limits_check.setToolTip("Keeps the generators within their Q limits. Without them, the largest load comes\n"
                                     "out too high, because the generators can then supply any amount of Q.")
        self.run_button = QPushButton("Run load sweep")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self._run)
        top = QHBoxLayout()
        for widget in (QLabel("Loads × from"), self.start_spin, QLabel("to"), self.stop_spin, QLabel("step"),
                       self.step_spin, self.generators_check, self.limits_check):
            top.addWidget(widget)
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

        # PV curves, with the list of buses next to them
        self.pv_plot = SweepPlot(self._draw_pv)
        self.bus_list = QListWidget()
        fixed_width(self.bus_list, 128)
        self.bus_list.setToolTip(f"Tick the buses to draw, at most {MAX_CURVES}. The ones at the top are the critical buses.")
        self.bus_list.itemChanged.connect(self._bus_ticked)
        pv_page = QWidget()
        pv_layout = QHBoxLayout(pv_page)
        pv_layout.setContentsMargins(0, 0, 0, 0)
        pv_layout.addWidget(self.pv_plot, stretch=1)
        pv_layout.addWidget(self.bus_list)

        self.collapse_plot = SweepPlot(self._draw_collapse)

        self.model = DataFrameModel(
            headers={"load_scale": "Loads ×", "p_load_mw": "Load (MW)", "iterations": "Iterations",
                     "sigma_min": "σmin", "q_reserve_mvar": "Q reserve (MVAr)", "p_loss_mw": "P losses (MW)",
                     "slack_p_mw": "Slack P (MW)", "slack_limit": "Slack P limit",
                     "vm_min_pu": "Lowest |V| (pu)", "vm_min_bus": "At bus", "buses_at_q_limit": "At a Q limit",
                     "critical_buses": "Critical buses (weight)"},
            formats={"load_scale": "{:.4f}", "p_load_mw": "{:.1f}", "sigma_min": "{:.4f}", "q_reserve_mvar": "{:.1f}",
                     "p_loss_mw": "{:.2f}", "slack_p_mw": "{:.1f}", "vm_min_pu": "{:.4f}"})

        self.tabs = QTabWidget()
        # the list of buses goes to the window of the PV curves too
        self.tabs.addTab(PopOut(pv_page, "PV curves", toolbar=self.pv_plot.toolbar), "PV curves")
        self.tabs.addTab(PopOut(self.collapse_plot, "Closeness to collapse"), "Closeness to collapse")
        self.tabs.addTab(DataFrameView(self.model, stretch_last=False), "Table")
        self.tabs.addTab(self._outage_page(), "Under each outage")
        self.tabs.currentChanged.connect(self._tab_changed)

        self.reference_button = QPushButton("Keep as reference")
        self.reference_button.setToolTip("Keeps these curves as dashed lines. Change the case (add a capacitor, for example)\n"
                                         "and run the sweep again to see the difference.")
        self.reference_button.clicked.connect(self._toggle_reference)
        self.csv_button = QPushButton("Save table…")
        self.csv_button.setToolTip("All the points, with |V| of every bus.")
        self.csv_button.clicked.connect(lambda: self.csv_requested.emit(self.result.table(), "load sweep"))
        corner = QWidget()
        corner_layout = QHBoxLayout(corner)
        corner_layout.setContentsMargins(0, 0, 0, 2)
        corner_layout.addWidget(self.reference_button)
        corner_layout.addWidget(self.csv_button)
        self.tabs.setCornerWidget(corner)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.progress_row)
        layout.addWidget(self.headline)
        layout.addWidget(self.tabs, stretch=1)
        self.clear()

    def _outage_page(self):
        """The tab with the largest load under each outage: a bar chart and a table."""
        self.kind_checks = {kind: QCheckBox(text) for kind, text in KIND_TEXT.items()}
        for kind in ("Line", "Transformer"):
            self.kind_checks[kind].setChecked(True)
        self.outages_button = QPushButton("Find the largest load under each outage")
        self.outages_button.setObjectName("primary")
        self.outages_button.setToolTip("Runs the load sweep above without any outage, and then once with each element out\n"
                                       "of service in turn, with the same settings. The smallest of the largest loads is\n"
                                       "the N−1 load limit.")
        self.outages_button.clicked.connect(self._run_outages)
        top = QHBoxLayout()
        top.addWidget(QLabel("Take out in turn:"))
        for box in self.kind_checks.values():
            box.toggled.connect(lambda: self._update_run_buttons())
            top.addWidget(box)
        top.addStretch()
        top.addWidget(self.outages_button)

        self.outage_note = QLabel()
        self.outage_note.setObjectName("note")
        self.outage_note.setTextFormat(Qt.TextFormat.RichText)
        self.outage_note.setWordWrap(True)

        self.outage_plot = SweepPlot(self._draw_outages, redraw_on_resize=True)
        self.outage_model = DataFrameModel(
            headers={"outage": "Outage", "kind": "Kind", "from_bus": "From", "to_bus": "To", "result": "Result",
                     "scale_max": "Largest load ×", "p_load_mw": "Load there (MW)",
                     "change_mw": "Change (MW)", "margin_percent": "Margin (%)", "vm_min_pu": "Lowest |V| (pu)",
                     "vm_min_bus": "At bus", "q_limit_past": "Q limit reached just past it",
                     "cut_off_buses": "Buses cut off", "load_lost_mw": "Load cut off (MW)"},
            formats={"scale_max": "{:.3f}", "p_load_mw": "{:.1f}", "change_mw": "{:+.1f}", "margin_percent": "{:+.1f}",
                     "vm_min_pu": "{:.4f}", "cut_off_buses": "{:.0f}", "load_lost_mw": "{:.1f}"},
            background=self._outage_background)
        self.outage_view = DataFrameView(self.outage_model, stretch_last=False,
                                         front_columns=["outage", "from_bus", "to_bus", "result", "scale_max"])
        self.outage_view.setSelectionBehavior(DataFrameView.SelectionBehavior.SelectRows)
        self.outage_view.setSelectionMode(DataFrameView.SelectionMode.SingleSelection)
        self.outage_view.selectionModel().currentRowChanged.connect(lambda: self._update_outage_buttons())
        self.outage_view.doubleClicked.connect(lambda: self._sweep_outage())
        self.outage_view.setMinimumHeight(90)
        self.outage_plot.setMinimumHeight(160)

        self.outage_sweep_button = QPushButton("Sweep this outage")
        self.outage_sweep_button.setToolTip("Runs the full load sweep with the selected element out, and shows its PV curves\n"
                                            "with the ones without any outage as dashed lines. A double-click does the same.")
        self.outage_sweep_button.clicked.connect(self._sweep_outage)
        self.outage_csv_button = QPushButton("Save table…")
        self.outage_csv_button.clicked.connect(
            lambda: self.csv_requested.emit(self.outages.table, "largest load under each outage"))
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.outage_sweep_button)
        buttons.addWidget(self.outage_csv_button)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.addWidget(PopOut(self.outage_plot, "Largest load under each outage"))
        split.addWidget(self.outage_view)
        split.setSizes([300, 300])

        page = self.outage_page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.outage_note)
        layout.addWidget(split, stretch=1)
        layout.addLayout(buttons)
        return page

    # ------------------------------------------------------------------ state
    def _run(self):
        self.run_requested.emit(self.start_spin.value(), self.stop_spin.value(), self.step_spin.value(),
                                self.generators_check.isChecked(), self.limits_check.isChecked())

    def _run_outages(self):
        self.outages_requested.emit(self.start_spin.value(), self.stop_spin.value(), self.step_spin.value(),
                                    self.generators_check.isChecked(), self.limits_check.isChecked(),
                                    tuple(k for k, box in self.kind_checks.items() if box.isChecked()))

    def set_can_run(self, can_run):
        self.can_run = can_run
        self._update_run_buttons()
        self._update_outage_buttons()

    def _update_run_buttons(self):
        self.run_button.setEnabled(self.can_run)
        self.outages_button.setEnabled(self.can_run and any(box.isChecked() for box in self.kind_checks.values()))

    def set_counts(self, tables):
        """Show how many elements of each kind the case has."""
        for kind, box in self.kind_checks.items():
            n = 0 if tables is None else len(tables[kind])
            box.setText(f"{KIND_TEXT[kind]} ({n})")

    def start_progress(self, kind="sweep"):
        """kind: "sweep", or "outages" for the largest load under each outage."""
        self.progress_kind = kind
        self.progress.setRange(0, 0)
        self.progress.setFormat("Load sweep without any outage" if kind == "outages" else "")
        self.progress_row.show()

    def show_progress(self, done, total):
        if self.progress_kind == "outages":
            if done == 0:                             # still the sweep without any outage
                return
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.progress.setFormat(f"{done} of {total} outages")
            return
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.progress.setFormat("Looking for the largest load" if done == total else f"Step {done} of at most {total}")

    def end_progress(self):
        self.progress_row.hide()

    def clear(self):
        """No results, for a new case. The reference belongs to the old case, so it goes too."""
        self.result = self.reference = None
        self.case_edited = False
        self._set_headline("A load sweep raises all the loads together until the power flow has no solution. "
                           "It gives the PV curves and shows how close the case is to voltage collapse.")
        self.show_outages(None)
        self._refresh()

    def mark_stale(self):
        """The case was edited after the sweep and the outage study."""
        self.case_edited = self.result is not None
        self.outages_stale = self.outages is not None
        self._show_texts()

    def settings_changed(self, sweep_differs, outages_differ):
        """The solver settings are (or are again) not the ones of the sweep / of the outage study."""
        self.sweep_settings_differ, self.outage_settings_differ = sweep_differs, outages_differ
        self._show_texts()

    def _set_headline(self, text):
        self.headline_text = text
        self._show_texts()

    def _set_outage_text(self, text):
        self.outage_text = text
        self._show_texts()

    def _show_texts(self):
        shown = self.result is not None
        self.headline.setText(out_of_date(shown and self.case_edited, shown and self.sweep_settings_differ)
                              + self.headline_text)
        shown = self.outages is not None
        self.outage_note.setText(out_of_date(shown and self.outages_stale, shown and self.outage_settings_differ, "study")
                                 + self.outage_text)

    def _toggle_reference(self):
        self.reference = None if self.reference is not None else self.result
        self._headline()
        self._refresh(keep_buses=True)

    # ------------------------------------------------------------------ results
    def show_result(self, result):
        if not result.points:
            self.result = None
            self._set_headline(html.escape(result.messages[-1].text))
            self._refresh()
            return
        self.result = result
        self.case_edited = False
        self._headline()
        self._refresh()

    def _headline(self):
        s = self.result
        if s is None:
            return
        last = s.points[-1]
        label = f"With {html.escape(s.label)}: " if s.label else ""
        if not np.isfinite(s.scale_failed):
            text = (f"{label}<b>Solved up to loads × {s.scale_max:g}</b> ({last.p_load_mw:.1f} MW)"
                    f"{', stopped' if s.stopped else ', the end of the range'}. The largest load is higher than this.")
        else:
            text = (f"{label}<b>Largest load: × {s.scale_max:.3f}</b> ({last.p_load_mw:.1f} MW). Lowest |V| there: "
                    f"{np.nanmin(last.vm_pu):.4f} pu at {html.escape(s.critical_bus())}.")
            if last.critical:
                text += " Critical buses: " + ", ".join(html.escape(bus) for bus, _ in last.critical) + "."
            if ended_by_limit(s):
                text += (f" The curve ends abruptly, where {html.escape(', '.join(s.ended_at_limit))} "
                         f"reach{'es' if len(s.ended_at_limit) == 1 else ''} the Q limit.")
        limits = s.first_at_limit()
        if limits:
            shown = ", ".join(f"{html.escape(bus)} at {scale:.2f}" for bus, scale in limits[:6])
            text += f"<br>Q limits reached: {shown}{f' and {len(limits) - 6} more' if len(limits) > 6 else ''}."
        p_limits = p_limit_text(s)
        if p_limits:
            text += f"<br><b>P limits:</b> {html.escape(p_limits)}. {PAST_P_LIMIT}"
        r = self.reference
        if r is not None and r is not s:
            which = f" ({html.escape(r.label)})" if r.label else ""
            text += (f"<br>Reference{which}: × {r.scale_max:.3f} ({r.points[-1].p_load_mw:.1f} MW). "
                     f"Change: <b>{s.scale_max - r.scale_max:+.3f}</b> ({last.p_load_mw - r.points[-1].p_load_mw:+.1f} MW).")
        self._set_headline(text)

    def _refresh(self, keep_buses=False):
        s = self.result
        if not keep_buses:
            self._fill_bus_list()
        self.model.set_dataframe(None if s is None else s.table().iloc[:, :len(self.model.headers)])
        self.csv_button.setEnabled(s is not None)
        self.reference_button.setEnabled(s is not None)
        self.reference_button.setText("Forget the reference" if self.reference is not None else "Keep as reference")
        self.draw()

    def draw(self):
        self.pv_plot.draw()
        self.collapse_plot.draw()
        self.outage_plot.draw()

    def _tab_changed(self, index):
        """The buttons in the corner belong to the sweep, not to the outages."""
        corner = self.tabs.cornerWidget()
        on_outages = self.tabs.widget(index) is self.outage_page
        if corner is not None:
            corner.setVisible(not on_outages)
        # The outage tab has its own summary, which also gives the largest load without outages
        self.headline.setVisible(not on_outages)

    # ------------------------------------------------------------------ outages
    def show_outages(self, study):
        """Show the largest load under each outage, or nothing (None)."""
        self.outages = study if study is not None and study.table is not None else None
        self.outages_stale = False
        if study is None:
            self._set_outage_text(
                "Finds the largest load with each line or transformer out of service in turn, using the settings above. "
                "The smallest of them is the <b>N−1 load limit</b>: up to there the network has a solution after any "
                "one of these outages. Planning criteria ask for some margin: WECC asks for a positive reactive "
                f"power margin at {1 + MIN_MARGIN:.0%} of the forecasted peak load after a single outage, so a "
                f"solution there is the least needed.")
        elif self.outages is None:
            self._set_outage_text(html.escape(study.messages[-1].text))
        else:
            self._set_outage_text(self._outage_text(study))
        table = None if self.outages is None else self.outages.table.drop(columns=["above_range"])
        self.outage_model.set_dataframe(table)
        if table is not None and len(table):
            self.outage_view.selectRow(0)
        self.outage_csv_button.setEnabled(self.outages is not None)
        self._update_outage_buttons()
        self.outage_plot.draw()

    def _outage_text(self, study):
        table, base = study.table, study.base
        stopped = f" Stopped after {len(table)} of {study.n_outages}." if study.stopped else ""
        text = f"{plural(len(table), 'outage')} in {study.time_s:.0f} s.{stopped} "
        counts = table["result"].value_counts()
        n_lost = counts.get(LOAD_LOST, 0)
        lost = (f"<br>{plural(n_lost, 'outage')} {'cuts' if n_lost == 1 else 'cut'} off buses with load at any load "
                f"level, so {'it is' if n_lost == 1 else 'they are'} left out of the limit and the bars.") if n_lost else ""
        if study.limit_row < 0:
            return text + "<b>No N−1 load limit:</b> every outage cuts off buses with load." + lost
        worst = table.iloc[study.limit_row]
        if worst["result"] == NO_SOLUTION:
            return text + f"<b>With {html.escape(study.limit_outage)} out there is no solution even without load.</b>" + lost
        if worst["result"] == BEYOND:
            return text + (f"<b>Every outage still solves at loads × {study.limit:g}</b>, the end of the range. "
                           f"Raise the end to find the N−1 load limit.") + lost
        margin = f"{worst['margin_percent']:+.1f} % from loads × {base.start:g}"
        so_far = " of the outages done so far" if study.stopped else ""
        text += (f"<b>N−1 load limit{so_far}: × {study.limit:.3f}</b> ({worst['p_load_mw']:.1f} MW, {margin}), set by "
                 f"<b>{html.escape(study.limit_outage)}</b> out. Without any outage: × {base.scale_max:.3f} "
                 f"({base.points[-1].p_load_mw:.1f} MW).")
        n_cut, n_low = counts.get(LOAD_CUT, 0), counts.get(LOW_MARGIN, 0)
        if n_cut or n_low:
            text += (f"<br>{plural(n_cut, 'outage')} {'needs' if n_cut == 1 else 'need'} load to be cut, "
                     f"{plural(n_low, 'outage')} {'leaves' if n_low == 1 else 'leave'} less than "
                     f"{MIN_MARGIN:.0%} margin.")
        else:
            text += f"<br>Every {'other ' if n_lost else ''}outage leaves at least {MIN_MARGIN:.0%} margin."
        if base.start != 1:
            text += (f"<br>The margins (and \"Load must be cut\") are measured from loads × {base.start:g}, where "
                     f"the sweep starts, taken as the peak load.")
        return text + lost

    def _outage_background(self, row, column):
        if column != "result":
            return None
        colour = {NO_SOLUTION: C.BAD_BACKGROUND, LOAD_CUT: C.BAD_BACKGROUND, LOAD_LOST: C.BAD_BACKGROUND,
                  LOW_MARGIN: C.WARN_BACKGROUND}.get(self.outage_model.dataframe()["result"].iat[row])
        return QColor(colour) if colour else None

    def _selected_outage(self):
        """Row of outages.table that is selected, or None."""
        index = self.outage_view.currentIndex()
        if self.outages is None or not index.isValid() or not self.outage_view.selectionModel().hasSelection():
            return None
        return self.outage_view.proxy.mapToSource(index).row()

    def _update_outage_buttons(self):
        k = self._selected_outage()
        self.outage_sweep_button.setEnabled(self.can_run and k is not None
                                            and self.outages.table["result"].iat[k] != NO_SOLUTION)

    def _sweep_outage(self):
        k = self._selected_outage()
        if k is not None and self.outage_sweep_button.isEnabled():
            detail = self.outages.details[k]
            self.outage_sweep_requested.emit(detail["table"], detail["row"])

    def _outage_row(self, table, row):
        for k, detail in enumerate(self.outages.details):
            if detail["table"] == table and detail["row"] == row:
                return k
        return None

    def outage_label(self, table, row):
        """How a sweep of one outage is named, e.g. "Line 3 out"."""
        k = self._outage_row(table, row)
        return f"{table} {row} out" if k is None else f"{self.outages.table['outage'].iat[k]} out"

    def outage_value(self, table, row, column):
        """A value of the outage's row, e.g. its largest load scale; NaN if it isn't there."""
        k = self._outage_row(table, row)
        return np.nan if k is None else self.outages.table[column].iat[k]

    def _draw_outages(self, figure):
        n = self.outages
        if n is None:
            return "No results"
        room = int((figure.get_figheight() * figure.dpi - 75) // BAR_PIXELS)     # bars that fit
        drawable = n.table[np.isfinite(n.table["scale_max"]) & (n.table["result"] != LOAD_LOST)]
        shown = drawable.head(max(3, min(MAX_BARS, room)))
        if not len(shown):
            return "No outage to draw: see the table"
        start = n.base.start
        ax = figure.add_subplot()
        y = np.arange(len(shown))
        colours = [C.BAD if r == LOAD_CUT else C.WARN if r == LOW_MARGIN else C.SERIES[0] for r in shown["result"]]
        # Each bar starts at the starting load, so its length is the margin (to the left: load to be cut)
        ax.barh(y, shown["scale_max"] - start, left=start, color=colours, height=0.68, zorder=2)
        for k, (value, result, cut) in enumerate(zip(shown["scale_max"], shown["result"], shown["cut_off_buses"])):
            text = f"≥ {value:g}" if result == BEYOND else f"{value:.3f}"
            if cut > 0:
                text += f"  ({plural(int(cut), 'bus')} cut off)"
            ax.annotate(text, (value, k), xytext=(3 if value >= start else -3, 0), textcoords="offset points",
                        va="center", ha="left" if value >= start else "right", fontsize=6.5, color=C.TEXT)
        names = [f"{o}  ({f}–{t})" if t else f"{o}  ({f})"
                 for o, f, t in zip(shown["outage"], shown["from_bus"], shown["to_bus"])]
        ax.set_yticks(y, names, fontsize=7)
        ax.set_ylim(len(shown) - 0.5, -0.6)                     # the worst at the top
        ax.axvline(start, color=C.MUTED, lw=1.1, zorder=3, label=f"start, × {start:g}")
        ax.axvline(start * (1 + MIN_MARGIN), color=C.WARN, lw=1.0, ls="--", zorder=3,
                   label=f"{MIN_MARGIN:.0%} margin")
        base = n.base
        if np.isfinite(base.scale_failed):
            ax.axvline(base.scale_max, color=C.GOOD, lw=1.2, ls="-.", zorder=3,
                       label=f"no outage, × {base.scale_max:.3f}")
        low = min(start, shown["scale_max"].min())
        high = max(shown["scale_max"].max(), base.scale_max)
        pad = 0.08 * (high - low) or 0.1
        ax.set_xlim(low - pad, high + 2.5 * pad)                  # room for the labels at the right
        ax.set_xlabel("Largest load (loads ×)")
        title = (f"The lowest {len(shown)} of {plural(len(drawable), 'outage')}" if len(shown) < len(drawable)
                 else f"All {plural(len(drawable), 'outage')}")
        ax.set_title(title, fontsize=8, loc="left", pad=4, color=C.TEXT)
        style_axes(ax)
        ax.grid(False, axis="y")
        legend = ax.legend(fontsize=7, loc="lower right", bbox_to_anchor=(1, 1), ncol=3, frameon=False,
                           borderaxespad=0.2, handlelength=1.6, columnspacing=1.2)
        style_legend(legend)
        return ""

    def _fill_bus_list(self):
        """All buses, the critical ones first. The first five are ticked."""
        self.bus_list.blockSignals(True)
        self.bus_list.clear()
        if self.result is not None:
            last = self.result.points[-1]
            by_voltage = [self.result.bus_names[k] for k in np.argsort(np.where(np.isnan(last.vm_pu), 9, last.vm_pu))[:5]]
            top = [bus for bus, _ in last.critical] or by_voltage
            for bus in dict.fromkeys(top + by_voltage + self.result.bus_names):
                item = QListWidgetItem(bus)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if bus in top else Qt.CheckState.Unchecked)
                self.bus_list.addItem(item)
        self.bus_list.blockSignals(False)

    def _ticked_buses(self):
        items = [self.bus_list.item(k) for k in range(self.bus_list.count())]
        return [item.text() for item in items if item.checkState() == Qt.CheckState.Checked]

    def _bus_ticked(self, item):
        if len(self._ticked_buses()) > MAX_CURVES:            # more would be hard to tell apart
            self.bus_list.blockSignals(True)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.bus_list.blockSignals(False)
            return
        self.pv_plot.draw()

    # ------------------------------------------------------------------ plots
    def _mark_limits(self, ax, label=True):
        """A dotted line where generators first reached a Q limit."""
        groups = {}
        for bus, scale in self.result.first_at_limit():
            groups.setdefault(scale, []).append(bus[4:] if bus.startswith("Bus ") else bus)
        for scale, buses in groups.items():
            ax.axvline(scale, color=C.WARN, lw=0.9, ls=":", alpha=0.8)
        if label and len(groups) <= 12:                       # more would overlap
            for scale, buses in groups.items():
                text = ", ".join(buses[:3]) + ("…" if len(buses) > 3 else "")
                ax.annotate(f"Q limit {text}", (scale, 1.0), xycoords=ax.get_xaxis_transform(), xytext=(-2, -3),
                            textcoords="offset points", rotation=90, fontsize=6.5, va="top", ha="right", color=C.WARN)

    def _load_axis(self, ax):
        """A second scale on top: the total load in MW."""
        point = self.result.points[-1]
        mw = point.p_load_mw / point.scale if point.scale else 0
        if mw > 0:
            top = ax.secondary_xaxis("top", functions=(lambda x: x * mw, lambda p: p / mw))
            top.set_xlabel("Total load (MW)", color=C.TEXT)
            top.tick_params(colors=C.TEXT)
            for side in top.spines.values():
                side.set_color(C.MUTED)

    def _draw_pv(self, figure):
        s = self.result
        if s is None:
            return "No results"
        buses = self._ticked_buses()
        ax = figure.add_subplot()
        for k, bus in enumerate(buses):
            colour = C.SERIES[k % len(C.SERIES)]
            ax.plot(s.array("scale"), s.voltages()[:, s.bus_names.index(bus)], "-o", ms=2.5, lw=1.4, color=colour, label=bus)
            r = self.reference
            if r is not None and r is not s and bus in r.bus_names:
                ax.plot(r.array("scale"), r.voltages()[:, r.bus_names.index(bus)], "--", lw=1.1, color=colour, alpha=0.75)
        self._mark_limits(ax)
        if np.isfinite(s.scale_failed):
            ax.axvline(s.scale_max, color=C.BAD, lw=1.2, label=f"Largest load, × {s.scale_max:.3f}")
        p_limits = [limit[0] for limit in (s.slack_limit, s.gen_limit) if limit is not None]
        if p_limits and min(p_limits) >= s.start:                 # the first P limit reached: the slack or a generator
            ax.axvline(min(p_limits), color=C.BAD, lw=1.1, ls="--", label=f"First P limit, × {min(p_limits):.3f}")
        ax.set_xlabel("Loads ×")
        ax.set_ylabel("|V| (pu)")
        style_axes(ax)
        self._load_axis(ax)
        style_legend(ax.legend(fontsize=7, loc="lower left", framealpha=0.85))
        return ""

    def _draw_collapse(self, figure):
        s = self.result
        if s is None:
            return "No results"
        if len(s.points) < 2:
            return "At least two points are needed"
        x = s.array("scale")
        outlook = collapse_outlook(s)
        ax_q, ax_s, ax_e = figure.subplots(3, 1, sharex=True, height_ratios=[1, 1, 1.4])

        pairs = [(s, "-o", 1.0)] + ([(self.reference, "--", 0.75)] if self.reference is not None and self.reference is not s else [])
        for sweep, style, alpha in pairs:
            at = sweep.array("scale")
            reserve = sweep.array("q_reserve_mvar")
            reserve = np.where(np.abs(reserve) < 1e-3, 0.0, reserve)    # all at Qmax: rounding noise, not reserve
            ax_q.plot(at, reserve, style, ms=2.5, lw=1.4, color=C.SERIES[0], alpha=alpha)
            ax_s.plot(at, sweep.array("sigma_min"), style, ms=2.5, lw=1.4, color=C.SERIES[1], alpha=alpha)
        ax_q.set_ylabel("Q reserve\n(MVAr)")
        ax_q.set_ylim(bottom=0, top=max(1.0, ax_q.get_ylim()[1]))
        ax_s.set_ylabel("σmin")
        ax_s.set_ylim(bottom=0)

        # The estimate, coloured by what it is based on. Estimates far off the scale are left out.
        # They are not the same thing: while reserve is left, the estimate is where the reserve runs
        # out, which comes before the nose; after that, it is the nose itself.
        far = x[0] + 4 * (s.scale_max - x[0])
        outlook["expected"] = outlook["expected"].where(outlook["expected"] < far)
        for basis, colour, text in [("reserve", C.SERIES[0], "Q reserve used up at"), ("sigma", C.SERIES[1], "nose (from σmin²) at")]:
            rows = outlook[outlook["basis"] == basis]
            if len(rows):
                ax_e.plot(rows["scale"], rows["expected"], "o", ms=4, color=colour, label=text)
        ax_e.plot(x, outlook["expected"], "-", lw=0.9, color=C.MUTED, zorder=1)
        ax_e.plot([x[0], x[-1]], [x[0], x[-1]], "-", lw=0.9, color=C.PLOT_LIMIT, alpha=0.6, label="present load")
        if np.isfinite(s.scale_failed):
            ax_e.axhline(s.scale_max, color=C.BAD, lw=1.2, label=f"found: × {s.scale_max:.3f}")
        ax_e.set_ylabel("Estimated\nloads ×")
        ax_e.set_xlabel("Loads ×")
        for ax in (ax_q, ax_s, ax_e):
            self._mark_limits(ax, label=False)
            style_axes(ax)
        legend = ax_e.legend(fontsize=7, loc="lower left", bbox_to_anchor=(0, 0.98), ncol=4, frameon=False)
        style_legend(legend)
        return ""


class SweepPlot(QWidget):
    """A matplotlib plot with the toolbar, drawn by a function(figure) that returns a text to show
    instead if there is nothing to draw."""

    def __init__(self, drawer, parent=None, redraw_on_resize=False):
        super().__init__(parent)
        self.drawer = drawer
        self.figure = Figure(dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        if redraw_on_resize:                     # for a drawer that fits its content to the size
            self.resize_timer = QTimer(self)
            self.resize_timer.setSingleShot(True)
            self.resize_timer.setInterval(150)
            self.resize_timer.timeout.connect(self.draw)
            self.canvas.resizeEvent = self._canvas_resized
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, stretch=1)

    def redraw(self):
        self.draw()

    def _canvas_resized(self, event):
        FigureCanvasQTAgg.resizeEvent(self.canvas, event)
        self.resize_timer.start()

    def draw(self):
        self.figure.clear()
        self.figure.set_facecolor(C.SURFACE)
        text = self.drawer(self.figure)
        if text:
            self.figure.text(0.5, 0.5, text, ha="center", va="center", color=C.MUTED)
        self.toolbar.update()
        self.canvas.draw_idle()

    def _hide_hover(self):
        """Called by the toolbar before saving. There is no hover box here."""
