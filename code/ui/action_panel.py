"""The "Where to act" tab: at which buses a little more Q or P helps most with a given problem."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from checks import name_list
from compare import amount_to_reach
from engine import MAX_LOADING_PERCENT
from sensitivity import effect_on_loading, effect_on_losses, effect_on_voltage, sensitivities_of
from ui.plots import PlotToolbar, style_axes
from ui.theme import C, fixed_width

RAISE, LOWER, LOSSES, RELIEVE, WEAK = ("Raise a voltage", "Lower a voltage", "Reduce the P losses",
                                       "Relieve a line or transformer", "Find the weakest buses")
WITH_Q, WITH_P = "with Q (capacitor or reactor)", "with P (generation or less load)"
SHOWN = 12               # bars in the plot


class ActionPanel(QWidget):
    test_requested = Signal(str, str, float)      # bus, "Q" or "P", amount in MVAr or MW
    exact_requested = Signal()                    # find_amount should be called with the case

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.drawn = False
        self.best = []                # [(bus, effect of 1 MVAr or 1 MW in the wanted direction)]

        self.goal_combo = QComboBox()
        self.goal_combo.addItems([RAISE, LOWER, RELIEVE, LOSSES, WEAK])
        self.target_combo = QComboBox()
        self.target_combo.setMinimumWidth(190)
        self.with_combo = QComboBox()
        self.with_combo.addItems([WITH_Q, WITH_P])
        self.goal_combo.activated.connect(lambda: (self._fill_targets(), self.draw()))
        self.target_combo.activated.connect(lambda: self.draw())
        self.with_combo.activated.connect(lambda: self.draw())
        top = QHBoxLayout()
        for combo in (self.goal_combo, self.target_combo, self.with_combo):
            top.addWidget(combo)
        top.addStretch()

        self.figure = Figure(dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)

        self.advice = QLabel()
        self.advice.setWordWrap(True)

        self.bus_combo = QComboBox()
        self.bus_combo.setMinimumWidth(90)
        self.bus_combo.activated.connect(lambda: self._suggest_amount())
        self.amount_spin = QDoubleSpinBox()
        self.amount_spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.amount_spin.setRange(-1e5, 1e5)
        self.amount_spin.setDecimals(2)
        fixed_width(self.amount_spin, 80)
        self.unit_label = QLabel("MVAr")
        self.test_button = QPushButton("Test it")
        self.test_button.setToolTip("Solves a copy of the case with this injection, and shows it on the Compare page.\n"
                                    "The open case doesn't change.")
        self.test_button.clicked.connect(lambda: self.test_requested.emit(
            self.bus_combo.currentText(), self._quantity(), self.amount_spin.value()))
        self.exact_button = QPushButton("Find exact amount")
        self.exact_button.setToolTip("Finds the amount that just reaches the limit, with real power flows instead of a straight line.")
        self.exact_button.clicked.connect(self.exact_requested.emit)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Try"))
        bottom.addWidget(self.amount_spin)
        bottom.addWidget(self.unit_label)
        bottom.addWidget(QLabel("at"))
        bottom.addWidget(self.bus_combo)
        bottom.addWidget(self.exact_button)
        bottom.addWidget(self.test_button)
        bottom.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, stretch=1)
        layout.addWidget(self.advice)
        layout.addLayout(bottom)
        self.show_result(None)

    # ------------------------------------------------------------------ state
    def show_result(self, result):
        """Keep the result of a run. Everything is worked out when the tab is opened."""
        self.result = result if result is not None and result.converged else None
        self.drawn = False
        self._choose_goal()
        self._fill_targets()
        if self.isVisible() or self.result is None:
            self.draw()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.drawn:
            self.draw()

    def _quantity(self):
        return "Q" if self.with_combo.currentText() == WITH_Q else "P"

    def _choose_goal(self):
        """Start from a problem the case has: undervoltage, then overload, then overvoltage."""
        r = self.result
        if r is None:
            return
        over, under = r.count_violations()
        self.goal_combo.setCurrentText(RAISE if under else RELIEVE if r.count_overloads() else LOWER if over else LOSSES)

    def _fill_targets(self):
        """The buses or branches the goal can be about, the ones with a problem first."""
        self.target_combo.clear()
        goal, r = self.goal_combo.currentText(), self.result
        self.target_combo.setVisible(goal in (RAISE, LOWER, RELIEVE))
        self.with_combo.setEnabled(goal != WEAK)
        if goal == WEAK:
            self.with_combo.setCurrentText(WITH_Q)
        if r is None:
            return
        if goal in (RAISE, LOWER):
            free = [k for k, kind in enumerate(r.bus_types) if kind == "pq"]        # only these can move
            free.sort(key=lambda k: r.vm_pu[k], reverse=goal == LOWER)
            problem = [k for k in free if r.voltage_status[k] == ("under" if goal == RAISE else "over")]
            if len(problem) > 1:
                self.target_combo.addItem(f"all {len(problem)} buses {'below' if goal == RAISE else 'above'} "
                                          f"their limit (average)", [r.bus_names[k] for k in problem])
            for k in free:
                note = f" {r.voltage_status[k]}" if k in problem else ""
                self.target_combo.addItem(f"{r.bus_names[k]} ({r.vm_pu[k]:.4f} pu{note})", [r.bus_names[k]])
        elif goal == RELIEVE:
            loading = r.branch_flows["loading_percent"]
            for row in loading.dropna().sort_values(ascending=False).index:
                self.target_combo.addItem(f"{r.branch_flows['branch'][row]} ({loading[row]:.0f}%)", int(row))

    # ------------------------------------------------------------------ results
    def draw(self):
        """Work out the effects for the chosen goal, and draw them."""
        self.drawn = True
        self.best = []                                       # [(bus, effect of 1 MVAr or 1 MW)], the strongest first
        goal, quantity = self.goal_combo.currentText(), self._quantity()
        unit = "MVAr" if quantity == "Q" else "MW"
        self.unit_label.setText(unit)
        names, values = [], np.array([])
        self.y_unit, self.title = "", ""
        self.need = None                                     # how far the number is from its limit
        self.measure, self.limit = None, None                # the number itself in a result, and its limit
        r = self.result
        if r is not None and (goal in (LOSSES, WEAK) or self.target_combo.count()):
            if goal == WEAK:
                s = sensitivities_of(r)
                names, values = s.pq_names, np.diag(s.dv_dq) if len(s.pq_names) else np.array([])
                self.y_unit, self.title = "pu", "Change of a bus's own |V| for 1 MVAr: the larger, the weaker the bus"
            else:
                if goal in (RAISE, LOWER):
                    buses = self.target_combo.currentData()
                    effect = effect_on_voltage(r, buses)
                    self.y_unit = "pu"
                    what = f"|V| at {buses[0]}" if len(buses) == 1 else f"the average |V| of {len(buses)} buses"
                    if len(buses) == 1:
                        k = r.bus_names.index(buses[0])
                        gap = r.vmin_pu[k] - r.vm_pu[k] if goal == RAISE else r.vm_pu[k] - r.vmax_pu[k]
                        self.need = gap if gap > 0 else None
                        self.limit = float(r.vmin_pu[k] if goal == RAISE else r.vmax_pu[k])
                        self.measure = lambda result: result.vm_pu[k]
                elif goal == RELIEVE:
                    row = self.target_combo.currentData()
                    effect = effect_on_loading(r, row)
                    self.y_unit, what = "%", f"the loading of {r.branch_flows['branch'][row]}"
                    gap = r.branch_flows["loading_percent"][row] - MAX_LOADING_PERCENT
                    self.need = gap if gap > 0 else None
                    self.limit = MAX_LOADING_PERCENT
                    self.measure = lambda result: result.branch_flows["loading_percent"][row]
                else:
                    effect = effect_on_losses(r)
                    self.y_unit, what = "MW", "the total P losses"
                names = effect.q_buses if quantity == "Q" else effect.p_buses
                values = effect.per_mvar if quantity == "Q" else effect.per_mw
                self.title = f"Change of {what} for 1 {unit} more injected at a bus"
        self.wanted = 1 if goal in (RAISE, WEAK) else -1

        # The strongest first, whichever sign: where more injection makes it worse, less of it helps.
        self.best = [(names[k], float(values[k])) for k in np.argsort(-np.abs(values))[:SHOWN]]
        for widget in (self.bus_combo, self.amount_spin, self.test_button):
            widget.setEnabled(bool(self.best))
        self.exact_button.setEnabled(bool(self.best) and self.need is not None)
        self.bus_combo.clear()
        self.bus_combo.addItems([bus for bus, _ in self.best])
        self.advice.setText("")
        self._suggest_amount()
        self.redraw()

    def redraw(self):
        """Draw the bars."""
        self.figure.clear()
        self.figure.set_facecolor(C.SURFACE)
        if not self.best:
            text = "No results" if self.result is None else "No bus can change this: there are no PQ buses."
            self.figure.text(0.5, 0.5, text, ha="center", va="center", color=C.MUTED)
            self.canvas.draw_idle()
            return
        ax = self.figure.add_subplot()
        y = np.arange(len(self.best))
        shown = np.array([value for _, value in self.best])
        good = np.sign(shown) == self.wanted
        ax.barh(y, shown, height=0.7, color=[C.BLUES[3] if g else C.REDS[3] for g in good])
        ax.set_yticks(y, [bus for bus, _ in self.best])
        ax.invert_yaxis()
        ax.axvline(0, color=C.PLOT_LIMIT, lw=0.8)
        ax.set_xlabel(f"{'p.u.' if self.y_unit == 'pu' else self.y_unit} per {self.unit_label.text()}")
        ax.set_title(self.title, fontsize=9)
        style_axes(ax)
        ax.grid(axis="y", visible=False)
        self.toolbar.update()
        self.canvas.draw_idle()

    def _suggest_amount(self):
        """Fill in the amount that would reach the limit, by a straight line, and say it in words."""
        k = self.bus_combo.currentIndex()
        if k < 0 or not self.best:
            return
        bus, value = self.best[k]
        goal, unit = self.goal_combo.currentText(), self.unit_label.text()
        helps = np.sign(value) == self.wanted
        amount = 10.0 if helps else -10.0
        text = f"1 {unit} more at {bus}: {value:+.3g} {self.y_unit}."
        if goal == WEAK:
            text = (f"{bus}: 1 {unit} changes its own |V| by {value:.3g} pu, so it takes about "
                    f"{0.01 / value:.1f} {unit} to move it by 0.01 pu." if value > 0 else text)
        elif not helps:
            text += (f" So less injection there helps ({'a reactor' if unit == 'MVAr' else 'more load or less generation'}).")
        if self.need is not None and value != 0:
            amount = self.need / abs(value) * (1 if helps else -1)
            text += (f" To reach the limit, it takes about {amount:+.1f} {unit} there by a straight line. The effect "
                     f"changes along the way, so find the exact amount if this is a lot.")
        self.amount_spin.setValue(amount)
        if goal in (RAISE, LOWER):
            text += self._held_note(goal)
        self.advice.setText(text + " Blue bars: more injection helps. Red: it makes it worse." if goal != WEAK else text)

    def _held_note(self, goal):
        """The buses outside the limit that are not in the list: their voltage is held by a generator
        or an external grid, so an injection doesn't move it."""
        r, status = self.result, "under" if goal == RAISE else "over"
        held = [r.bus_names[k] for k, kind in enumerate(r.bus_types)
                if kind in ("pv", "slack") and r.voltage_status[k] == status]
        if not held:
            return ""
        side = "below" if goal == RAISE else "above"
        return (f" {name_list(held)} {'is' if len(held) == 1 else 'are'} {side} the limit too, but not in the list: "
                f"a generator or external grid holds {'its' if len(held) == 1 else 'their'} voltage, so change "
                f"the set-point (vm_pu) there instead.")

    def amount_job(self, tables, settings):
        """Finding the amount that really reaches the limit, to run in the background (up to 25 power
        flows): returns job(progress) and show(amount), which puts its answer on the page."""
        bus, unit = self.bus_combo.currentText(), self.unit_label.text()
        tolerance = 1e-5 if self.y_unit == "pu" else 0.01
        args = (tables, settings, self.result, bus, self._quantity(), self.measure, self.limit,
                self.amount_spin.value(), tolerance)
        return (lambda progress: amount_to_reach(*args)), (lambda amount: self.show_amount(amount, bus, unit))

    def find_amount(self, tables, settings):
        """Replace the straight-line estimate by the amount that really reaches the limit (in the foreground)."""
        job, show = self.amount_job(tables, settings)
        show(job(None))

    def show_amount(self, amount, bus, unit):
        """Show the amount that amount_job found, or that there is none."""
        if amount is None or abs(amount) > self.amount_spin.maximum():
            self.advice.setText(f"No amount at {bus} reaches the limit: the effect gets weaker the more is injected there. "
                                f"Try another bus, or {'P instead of Q' if unit == 'MVAr' else 'Q instead of P'}.")
            return
        amount = np.sign(amount) * np.ceil(abs(amount) * 100) / 100       # rounded up, so that it is enough
        self.amount_spin.setValue(amount)
        what = "a capacitor" if unit == "MVAr" and amount > 0 else "a reactor" if unit == "MVAr" else "an injection"
        self.advice.setText(f"With real power flows: {what} of {abs(amount):.2f} {unit} at {bus} just reaches the limit "
                            f"of {self.limit:g} {self.y_unit}."
                            + (" That is its rating at 1 pu." if unit == "MVAr" else ""))

    def _hide_hover(self):
        """Called by the toolbar before saving. There is no hover box here."""
