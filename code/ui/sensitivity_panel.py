"""The Sensitivity tab: a heatmap of how bus voltages respond to P and Q injections."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.figure import Figure
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from engine import voltage_sensitivities
from ui.plots import LIMIT_COLOUR, PlotToolbar, label_buses

# The same colours in every case and view: grey is zero, blue is positive (the voltage or angle
# goes up), red is negative (it goes down). Darker means stronger.
ZERO = "#eef0f3"
BLUES = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#1757ac", "#0e3d7e"]
REDS = ["#fbd9d7", "#f4b3b0", "#ea8784", "#da5653", "#b3282a", "#7d1517"]
COLOURS = LinearSegmentedColormap.from_list("down_up", REDS[::-1] + [ZERO] + BLUES)

# text in the box, attributes of Sensitivities (matrix, row names, column names), unit, what is injected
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
        top = QHBoxLayout()
        top.addWidget(self.view_combo)
        top.addStretch()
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
        if self.isVisible() or self.result is None:
            self._draw()

    def showEvent(self, event):
        super().showEvent(event)
        if self.result is not None and self.sensitivities is None:
            self._draw()

    def _hide_hover(self):
        """Called by the toolbar before saving. There is no hover box here."""

    def _draw(self):
        self.figure.clear()
        self.matrix = None
        self.copy_button.setEnabled(False)
        if self.result is not None and self.sensitivities is None:
            self.sensitivities = voltage_sensitivities(self.result)
        _, matrix_name, rows_name, columns_name, unit, factor, injected, quantity = VIEWS[self.view_combo.currentIndex()]
        values = None if self.sensitivities is None else getattr(self.sensitivities, matrix_name) * factor
        if values is None or values.size == 0:
            text = "No results" if values is None else "No bus can change here: there are no PQ buses."
            self.figure.text(0.5, 0.5, text, ha="center", va="center", color=LIMIT_COLOUR)
            self.readout.setText("")
            self.canvas.draw_idle()
            return

        self.matrix = values
        self.rows = getattr(self.sensitivities, rows_name)
        self.columns = getattr(self.sensitivities, columns_name)

        # A few very sensitive buses would make all the others look the same, so the colours
        # stop at the 99th percentile. The readout always shows the real value.
        top = float(np.percentile(np.abs(values), 99)) or float(np.abs(values).max()) or 1.0
        above, below = values.max() > top * 1.001, values.min() < -top * 1.001
        extend = {(True, True): "both", (True, False): "max", (False, True): "min"}.get((above, below), "neither")

        ax = self.figure.add_subplot()
        image = ax.imshow(values, cmap=COLOURS, norm=Normalize(-top, top), aspect="auto", interpolation="nearest")
        bar = self.figure.colorbar(image, ax=ax, extend=extend, pad=0.02)
        if values.min() > -0.01 * top:
            bar.ax.set_ylim(0, top)            # nothing visibly red: show only the blue half of the scale
        bar.set_label(unit)
        bar.outline.set_visible(False)
        ax.set_title(f"{self.result.case_name}: change of {quantity} for 1 "
                     f"{'MVAr' if injected == 'Q' else 'MW'} more injected", fontsize=9)
        ax.set_xlabel(f"Bus where {injected} is injected")
        ax.set_ylabel(f"Bus whose {quantity} changes")
        ax.tick_params(axis="x", labelrotation=90, labelsize=7)
        ax.tick_params(axis="y", labelsize=7)
        label_buses(ax.xaxis, self.columns, first=0, rotated=True)
        label_buses(ax.yaxis, self.rows, first=0, rotated=True)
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
        self.readout.setText(f"Blue: the {'angle' if quantity == 'angle' else 'voltage'} goes up. Red: it goes down. "
                             f"Hover over a cell to read it.\nStrongest: {self._describe(a, b)}")

    def _describe(self, a, b):
        view = VIEWS[self.view_combo.currentIndex()]
        unit, injected, quantity = view[4], view[6], view[7]
        what = "MVAr" if injected == "Q" else "MW"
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
        """The matrix in its real unit (pu or degrees per MW or MVAr), tab separated."""
        factor = VIEWS[self.view_combo.currentIndex()][5]
        lines = ["\t".join(["bus"] + list(self.columns))]
        for name, row in zip(self.rows, self.matrix / factor):
            lines.append("\t".join([name] + [f"{v:.8g}" for v in row]))
        QGuiApplication.clipboard().setText("\n".join(lines))
