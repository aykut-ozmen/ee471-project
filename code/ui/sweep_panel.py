"""The Load sweep page: PV curves, and how close the case is to voltage collapse."""

import html

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QProgressBar, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from load_sweep import collapse_outlook, ended_by_limit
from ui.plots import PlotToolbar, style_axes, style_legend
from ui.table_model import DataFrameModel, DataFrameView
from ui.theme import C

MAX_CURVES = 8           # one per colour in the theme


class SweepPanel(QWidget):
    run_requested = Signal(float, float, float, bool, bool)   # from, to, step, generators too, Q limits
    stop_requested = Signal()
    csv_requested = Signal(object, str)                        # a DataFrame, and a name for the file

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.reference = None         # an earlier sweep, drawn dashed next to the new one

        def spin(value, low, high, step, tip):
            box = QDoubleSpinBox()
            box.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            box.setRange(low, high)
            box.setDecimals(2)
            box.setSingleStep(step)
            box.setValue(value)
            box.setFixedWidth(56)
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
        self.bus_list.setFixedWidth(128)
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
                     "vm_min_pu": "Lowest |V| (pu)", "vm_min_bus": "at bus", "buses_at_q_limit": "At a Q limit",
                     "critical_buses": "Critical buses (weight)"},
            formats={"load_scale": "{:.4f}", "p_load_mw": "{:.1f}", "sigma_min": "{:.4f}", "q_reserve_mvar": "{:.1f}",
                     "p_loss_mw": "{:.2f}", "vm_min_pu": "{:.4f}"})

        self.tabs = QTabWidget()
        self.tabs.addTab(pv_page, "PV curves")
        self.tabs.addTab(self.collapse_plot, "Closeness to collapse")
        self.tabs.addTab(DataFrameView(self.model, stretch_last=False), "Table")

        self.reference_button = QPushButton("Keep as reference")
        self.reference_button.setToolTip("Keeps these curves as dashed lines. Change the case (add a capacitor, for example)\n"
                                         "and run the sweep again to see the difference.")
        self.reference_button.clicked.connect(self._toggle_reference)
        self.csv_button = QPushButton("Save CSV…")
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

    # ------------------------------------------------------------------ state
    def _run(self):
        self.run_requested.emit(self.start_spin.value(), self.stop_spin.value(), self.step_spin.value(),
                                self.generators_check.isChecked(), self.limits_check.isChecked())

    def set_can_run(self, can_run):
        self.run_button.setEnabled(can_run)

    def start_progress(self):
        self.progress.setRange(0, 0)
        self.progress_row.show()

    def show_progress(self, done, total):
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.progress.setFormat("Looking for the largest load" if done == total else f"Step {done} of at most {total}")

    def end_progress(self):
        self.progress_row.hide()

    def clear(self):
        """No results, for a new case. The reference belongs to the old case, so it goes too."""
        self.result = self.reference = None
        self.headline.setText("A load sweep raises all the loads together until the power flow has no solution. "
                              "It gives the PV curves and shows how close the case is to voltage collapse.")
        self._refresh()

    def mark_stale(self):
        if self.result is not None and "Out of date" not in self.headline.text():
            self.headline.setText("<b>Out of date:</b> the case was edited after this sweep. " + self.headline.text())

    def _toggle_reference(self):
        self.reference = None if self.reference is not None else self.result
        self._headline()
        self._refresh(keep_buses=True)

    # ------------------------------------------------------------------ results
    def show_result(self, result):
        if not result.points:
            self.result = None
            self.headline.setText(html.escape(result.messages[-1].text))
            self._refresh()
            return
        self.result = result
        self._headline()
        self._refresh()

    def _headline(self):
        s = self.result
        if s is None:
            return
        last = s.points[-1]
        if not np.isfinite(s.scale_failed):
            text = (f"<b>Solved up to loads × {s.scale_max:g}</b> ({last.p_load_mw:.1f} MW)"
                    f"{', stopped' if s.stopped else ', the end of the range'}. The largest load is higher than this.")
        else:
            text = (f"<b>Largest load: × {s.scale_max:.3f}</b> ({last.p_load_mw:.1f} MW). Lowest |V| there: "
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
        r = self.reference
        if r is not None and r is not s:
            text += (f"<br>Reference: × {r.scale_max:.3f} ({r.points[-1].p_load_mw:.1f} MW). "
                     f"Change: <b>{s.scale_max - r.scale_max:+.3f}</b> ({last.p_load_mw - r.points[-1].p_load_mw:+.1f} MW).")
        self.headline.setText(text)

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

        pairs = [(s, "-o", 1.0)] + ([(self.reference, "--", 0.75)] if self.reference not in (None, s) else [])
        for sweep, style, alpha in pairs:
            at = sweep.array("scale")
            ax_q.plot(at, sweep.array("q_reserve_mvar"), style, ms=2.5, lw=1.4, color=C.SERIES[0], alpha=alpha)
            ax_s.plot(at, sweep.array("sigma_min"), style, ms=2.5, lw=1.4, color=C.SERIES[1], alpha=alpha)
        ax_q.set_ylabel("Q reserve\n(MVAr)")
        ax_q.set_ylim(bottom=0)
        ax_s.set_ylabel("σmin")
        ax_s.set_ylim(bottom=0)

        # The estimate, coloured by what it is based on. Estimates far off the scale are left out.
        far = x[0] + 4 * (s.scale_max - x[0])
        outlook["expected"] = outlook["expected"].where(outlook["expected"] < far)
        for basis, colour, text in [("reserve", C.SERIES[0], "from the Q reserve"), ("sigma", C.SERIES[1], "from σmin²")]:
            rows = outlook[outlook["basis"] == basis]
            if len(rows):
                ax_e.plot(rows["scale"], rows["expected"], "o", ms=4, color=colour, label=text)
        ax_e.plot(x, outlook["expected"], "-", lw=0.9, color=C.MUTED, zorder=1)
        ax_e.plot([x[0], x[-1]], [x[0], x[-1]], "-", lw=0.9, color=C.PLOT_LIMIT, alpha=0.6, label="present load")
        if np.isfinite(s.scale_failed):
            ax_e.axhline(s.scale_max, color=C.BAD, lw=1.2, label=f"found: × {s.scale_max:.3f}")
        ax_e.set_ylabel("Collapse\nexpected at ×")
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

    def __init__(self, drawer, parent=None):
        super().__init__(parent)
        self.drawer = drawer
        self.figure = Figure(dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, stretch=1)

    def redraw(self):
        self.draw()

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
