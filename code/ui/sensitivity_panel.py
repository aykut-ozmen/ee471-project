"""The Sensitivity tab: a heatmap of how bus voltages respond to P and Q injections."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from sensitivity import closeness_order, sensitivities_of
from ui.plots import PlotToolbar, label_buses, style_axes
from ui.theme import C



def heat_colours():
    """The same colours in every case and view: grey is zero, blue is positive (the voltage or angle
    goes up), red is negative (it goes down). The further from grey, the stronger."""
    return LinearSegmentedColormap.from_list("down_up", C.REDS[::-1] + [C.ZERO] + C.BLUES)


# text in the box, attributes of Sensitivities (matrix, row names, column names), unit, what is injected
LARGE_CASE = 1500         # buses: above this the dense matrix is worked out only when asked for

VIEWS = [
    ("∂|V|/∂Q: voltage per MVAr", "dv_dq", "pq_names", "pq_names", "10⁻³ pu per MVAr", 1e3, "Q", "|V|"),
    ("∂|V|/∂P: voltage per MW", "dv_dp", "pq_names", "non_slack_names", "10⁻³ pu per MW", 1e3, "P", "|V|"),
    ("∂θ/∂P: angle per MW", "dtheta_dp", "non_slack_names", "non_slack_names", "degrees per MW", 1.0, "P", "angle"),
]


class SensitivityPanel(QWidget):
    """The matrix is worked out only when the tab is visible, so a normal run is not slowed down."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.sensitivities = None
        self.matrix = None            # the values shown, in the unit of the colour bar

        self.view_combo = QComboBox()
        self.view_combo.addItems([view[0] for view in VIEWS])
        self.view_combo.currentIndexChanged.connect(self._draw)
        self.copy_button = QPushButton("Copy as table")
        self.copy_button.setToolTip("Copies the whole matrix with the bus names. It can be pasted into Excel.")
        self.copy_button.clicked.connect(self.copy_table)
        self.group_check = QCheckBox("Group buses that move together")
        self.group_check.setToolTip("Reorders the buses so that the ones that influence each other strongly are next to each\n"
                                    "other. Areas of the network then show up as blocks along the diagonal.")
        self.group_check.toggled.connect(self._draw)
        self.relative_check = QCheckBox("Relative")
        self.relative_check.setToolTip("Shows every effect as a percentage of the strongest effect of the same injection\n"
                                       "(normally the one at the injection bus itself), so that you see how far the influence\n"
                                       "of a bus reaches, whatever its strength.")
        self.relative_check.toggled.connect(self._draw)
        top = QHBoxLayout()
        top.addWidget(self.view_combo)
        top.addWidget(self.group_check)
        top.addWidget(self.relative_check)
        top.addStretch()
        self.large_button = QPushButton("Work it out")
        self.large_button.setToolTip("Large case: the matrix is worked out only when asked for.")
        self.large_button.clicked.connect(self._work_out_large)
        self.large_button.hide()
        top.addWidget(self.large_button)
        top.addWidget(self.copy_button)

        self.figure = Figure(dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)
        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("figure_leave_event", lambda event: self._show_hint())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, stretch=1)
        layout.addWidget(self.readout)
        self.show_result(None)

    def show_result(self, result):
        """Keep the result of a run. The matrix is worked out when the tab is opened."""
        self.result = result if result is not None and result.converged else None
        self.sensitivities = None
        self.large_ok = False                     # a large case is worked out only when asked for
        if self.isVisible() or self.result is None:
            self._draw()

    def showEvent(self, event):
        super().showEvent(event)
        if self.result is not None and self.sensitivities is None:
            self._draw()

    def _work_out_large(self):
        self.large_ok = True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._draw()
        finally:
            QApplication.restoreOverrideCursor()

    def _hide_hover(self):
        """Called by the toolbar before saving. There is no hover box here."""

    def redraw(self):
        if self.sensitivities is not None or self.result is None:       # else it is drawn when the tab opens
            self._draw()

    def _draw(self):
        self.figure.clear()
        self.figure.set_facecolor(C.SURFACE)
        self.matrix = None
        self.copy_button.setEnabled(False)
        self.large_button.hide()
        if self.result is not None and self.sensitivities is None:
            n = len(self.result.network.on)
            if n > LARGE_CASE and not self.large_ok:
                size_mb = (2 * n) ** 2 * 8 * 2 / 1e6          # J⁻¹ and the identity it is solved from
                self.figure.text(0.5, 0.5, f"This case has {n} buses. The matrix is dense: about {size_mb:,.0f} MB of "
                                 f"memory and a few seconds.\nPress \"Work it out\" to see it.",
                                 ha="center", va="center", color=C.PLOT_LIMIT)
                self.readout.setText("")
                self.large_button.show()
                self.canvas.draw_idle()
                return
            self.sensitivities = sensitivities_of(self.result)
        _, matrix_name, rows_name, columns_name, unit, factor, injected, quantity = VIEWS[self.view_combo.currentIndex()]
        values = None if self.sensitivities is None else getattr(self.sensitivities, matrix_name) * factor
        if values is None or values.size == 0:
            text = "No results" if values is None else "No bus can change here: there are no PQ buses."
            self.figure.text(0.5, 0.5, text, ha="center", va="center", color=C.PLOT_LIMIT)
            self.readout.setText("")
            self.canvas.draw_idle()
            return

        self.rows = getattr(self.sensitivities, rows_name)
        self.columns = getattr(self.sensitivities, columns_name)
        self.relative = self.relative_check.isChecked()
        if self.relative:
            # each column as a percentage of its strongest effect (normally at the bus itself)
            strongest = np.abs(values).max(axis=0)
            values = values / np.where(strongest > 0, strongest, 1.0) * 100
            unit = "% of the strongest effect of the bus"
        if self.group_check.isChecked():
            order = {}
            for names, square in [("pq_names", self.sensitivities.dv_dq), ("non_slack_names", self.sensitivities.dtheta_dp)]:
                if names in (rows_name, columns_name):
                    order[names] = closeness_order(square)
            values = values[np.ix_(order[rows_name], order[columns_name])]
            self.rows = [self.rows[k] for k in order[rows_name]]
            self.columns = [self.columns[k] for k in order[columns_name]]
        self.matrix = values

        # A few very sensitive buses would make all the others look the same, so the colours
        # stop at the 99th percentile. The readout always shows the real value.
        top = float(np.percentile(np.abs(values), 99)) or float(np.abs(values).max()) or 1.0
        above, below = values.max() > top * 1.001, values.min() < -top * 1.001
        extend = {(True, True): "both", (True, False): "max", (False, True): "min"}.get((above, below), "neither")

        ax = self.figure.add_subplot()
        image = ax.imshow(values, cmap=heat_colours(), norm=Normalize(-top, top), aspect="auto", interpolation="nearest")
        bar = self.figure.colorbar(image, ax=ax, extend=extend, pad=0.02)
        if values.min() > -0.01 * top:
            bar.ax.set_ylim(0, top)            # nothing visibly red: show only the blue half of the scale
        bar.set_label(unit, color=C.TEXT)
        bar.ax.tick_params(colors=C.TEXT)
        bar.outline.set_visible(False)
        ax.set_title(f"{self.result.case_name}: change of {quantity} for 1 "
                     f"{'MVAr' if injected == 'Q' else 'MW'} more injected", fontsize=9)
        ax.set_xlabel(f"Bus where {injected} is injected")
        ax.set_ylabel(f"Bus whose {quantity} changes")
        ax.tick_params(axis="x", labelrotation=90, labelsize=7)
        ax.tick_params(axis="y", labelsize=7)
        label_buses(ax.xaxis, self.columns, first=0, rotated=True)
        label_buses(ax.yaxis, self.rows, first=0, rotated=True)
        style_axes(ax, grid=False)
        for side in ax.spines.values():
            side.set_visible(False)
        ax.tick_params(length=0)
        self.ax = ax
        self.copy_button.setEnabled(True)
        self.toolbar.update()
        self._show_hint()
        self.canvas.draw_idle()

    def _show_hint(self):
        if self.matrix is None:
            return
        a, b = np.unravel_index(np.argmax(np.abs(self.matrix)), self.matrix.shape)
        quantity = VIEWS[self.view_combo.currentIndex()][7]
        # Relative: every column reaches 100 % at its own strongest effect, so a "strongest" cell says nothing
        last = ("Relative: each column is scaled to the strongest effect of its bus, so the map shows how far "
                "each bus's influence reaches, not how strong it is." if self.relative
                else f"Strongest: {self._describe(a, b)}")
        self.readout.setText(f"Blue: the {'angle' if quantity == 'angle' else 'voltage'} goes up. Red: it goes down. "
                             f"Hover over a cell to read it.\n{last}")

    def _describe(self, a, b):
        view = VIEWS[self.view_combo.currentIndex()]
        injected, quantity = view[6], view[7]
        what = "MVAr" if injected == "Q" else "MW"
        if self.relative:
            return (f"1 {what} more at {self.columns[b]}: the effect on {quantity} at {self.rows[a]} is "
                    f"{self.matrix[a, b]:.1f}% of its strongest effect.")
        value = self.matrix[a, b] / view[5]
        amount = f"{value:+.6f} pu" if quantity == "|V|" else f"{value:+.5f}°"
        return f"1 {what} more at {self.columns[b]} changes {quantity} at {self.rows[a]} by {amount}."

    def _on_mouse_move(self, event):
        if self.matrix is None or event.inaxes is not self.ax or event.xdata is None:
            return
        a, b = int(round(event.ydata)), int(round(event.xdata))
        if 0 <= a < self.matrix.shape[0] and 0 <= b < self.matrix.shape[1]:
            self.readout.setText(self._describe(a, b))

    def copy_table(self):
        """The matrix in its real unit (pu or degrees per MW or MVAr, or % if relative), tab separated."""
        factor = 1.0 if self.relative else VIEWS[self.view_combo.currentIndex()][5]
        lines = ["\t".join(["bus"] + list(self.columns))]
        for name, row in zip(self.rows, self.matrix / factor):
            lines.append("\t".join([name] + [f"{v:.8g}" for v in row]))
        QGuiApplication.clipboard().setText("\n".join(lines))
