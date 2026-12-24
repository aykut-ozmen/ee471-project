"""The Sensitivity tab: a heatmap of how bus voltages respond to P and Q injections."""

from copy import copy

import numpy as np
from matplotlib.backend_bases import MouseButton
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from sensitivity import closeness_order, sensitivities_of
from ui.plots import PlotToolbar, label_buses, style_axes
from ui.theme import C, fixed_width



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


MAP_TIPS = {"Home": "Shows all the buses", "Pan": "Left button moves the map, right button zooms",
            "Zoom": "Left button zooms in to a square, right button zooms out"}


class MapToolbar(PlotToolbar):
    """The toolbar of the map. Zooming marks a square, so the cells keep their shape, and what is
    shown is always a range of whole buses (SensitivityPanel.show_range)."""
    toolitems = [(name, MAP_TIPS.get(name, tip), image, callback) for name, tip, image, callback in PlotToolbar.toolitems]

    def home(self, *args):
        self.parent().show_all()
        self.parent().redraw()                      # also the colours, if the colour bar was zoomed

    def _square(self, event):
        """The corner of the zoom square across from where the mouse was pressed: it follows the
        mouse, but stays inside the map."""
        box = self.parent().ax.bbox
        x, y = self._zoom_info.start_xy
        right, up = event.x >= x, event.y >= y
        room = min(box.x1 - x if right else x - box.x0, box.y1 - y if up else y - box.y0)
        side = max(0, min(max(abs(event.x - x), abs(event.y - y)), room))
        return x + (side if right else -side), y + (side if up else -side)

    def drag_zoom(self, event):
        if not self._zoom_info.cbar:                # on the colour bar, zooming changes the colours
            event = copy(event)
            event.x, event.y = self._square(event)
            event.key = None                        # x or y held down would zoom along one axis only
        super().drag_zoom(event)

    def release_zoom(self, event):
        if self._zoom_info is None or self._zoom_info.cbar:
            super().release_zoom(event)
            return
        (x0, y0), (x1, y1) = self._zoom_info.start_xy, self._square(event)
        zoom_in = self._zoom_info.button == MouseButton.LEFT
        self._cleanup_post_zoom()
        if abs(x1 - x0) >= 5:                       # less than 5 pixels is a click
            self.parent().zoom(min(x0, x1), max(y0, y1), abs(x1 - x0), zoom_in)

    def drag_pan(self, event):
        if self._pan_info.button == MouseButton.RIGHT:      # this zooms: the same along both axes
            event = copy(event)
            event.key = "control"
        super().drag_pan(event)
        self.parent().stay_inside()

    def release_pan(self, event):
        super().release_pan(event)
        self.parent().snap_to_buses()


class SensitivityPanel(QWidget):
    """The matrix is worked out only when the tab is visible, so a normal run is not slowed down."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.sensitivities = None
        self.matrix = None            # the values of the whole map, in the unit of the colour bar
        self.rows, self.columns = [], []          # bus names along the y and the x axis
        self.shown = (0, 0, 0, 0)     # the range shown: first column, last column, first row, last row
        self.range_note = ""          # second line of the text below the map: the strongest effect in the range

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

        self.figure = Figure(dpi=100, layout="compressed")      # keeps the colour bar next to the square map
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = MapToolbar(self.canvas, self, coordinates=False)

        # The range shown, next to the toolbar: it follows the zoom, and can be chosen here
        self.range_combos = []                    # x from, x to, y from, y to, in the order of self.shown
        range_row = QHBoxLayout()
        range_row.addWidget(self.toolbar, stretch=1)
        for axis, what in [("x", "where the power is injected"), ("y", "whose voltage or angle changes")]:
            range_row.addWidget(QLabel(f"{axis} axis"))
            for end in ("First", "Last"):
                combo = QComboBox()
                combo.setToolTip(f"{end} bus shown on the {axis} axis (the buses {what}).\n"
                                 f"Home in the toolbar shows all the buses again.")
                combo.setStyleSheet("QComboBox { combobox-popup: 0; }")      # a list that scrolls, for large cases
                combo.setMaxVisibleItems(15)
                fixed_width(combo, 66)
                combo.activated.connect(self._range_chosen)
                self.range_combos.append(combo)
                range_row.addWidget(combo)
                if end == "First":
                    range_row.addWidget(QLabel("–"))
            range_row.addSpacing(6)

        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("figure_leave_event", lambda event: self._show_hint())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addLayout(range_row)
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
        buses_before = (self.rows, self.columns)
        self.rows, self.columns = [], []
        for combo in self.range_combos:
            combo.setEnabled(False)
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

        self.rows = list(getattr(self.sensitivities, rows_name))
        self.columns = list(getattr(self.sensitivities, columns_name))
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
        ax.set_box_aspect(1)               # a square map, whatever the shape of the window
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
        if (self.rows, self.columns) == buses_before:
            self.show_range(*self.shown)           # the same buses (a new run, Relative): the range stays
        else:
            self._fill_range_combos()
            self.show_all()

    # ------------------------------------------------------------------ range shown
    def show_all(self):
        """The whole map (Home in the toolbar)."""
        self.show_range(0, len(self.columns) - 1, 0, len(self.rows) - 1)

    def show_range(self, first_column, last_column, first_row, last_row):
        """Show these columns and rows of the map, the last ones included."""
        if self.matrix is None:
            return
        self.shown = (first_column, last_column, first_row, last_row)
        self.ax.set_xlim(first_column - 0.5, last_column + 0.5)
        self.ax.set_ylim(last_row + 0.5, first_row - 0.5)          # the first row is at the top
        for combo, k in zip(self.range_combos, self.shown):
            combo.setCurrentIndex(k)
            combo.setEnabled(True)
        self.range_note = self._note_on_range()    # here, and not at every mouse move: slow in large cases
        self._show_hint()
        self.canvas.draw_idle()

    def _fill_range_combos(self):
        for combo, names in zip(self.range_combos, (self.columns, self.columns, self.rows, self.rows)):
            combo.clear()
            combo.addItems([name.removeprefix("Bus ") for name in names])      # as on the axes
            combo.view().setMinimumWidth(combo.view().sizeHintForColumn(0) + 30)       # long names, scroll bar

    def _range_chosen(self):
        x0, x1, y0, y1 = [combo.currentIndex() for combo in self.range_combos]
        self.show_range(min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1))

    def zoom(self, left, top, side, zoom_in):
        """Zoom to a square of the map, given in pixels of the figure. Zooming out does the
        opposite: what is shown now goes into the square."""
        if self.matrix is None:
            return
        box = self.ax.bbox
        part = side / box.width                          # the map is square, so also side / box.height
        ends = []
        for first, last, total, start in [(*self.shown[:2], len(self.columns), (left - box.x0) / box.width),
                                          (*self.shown[2:], len(self.rows), (box.y1 - top) / box.height)]:
            count = last - first + 1
            if zoom_in:
                n = max(1, round(count * part))          # the same for x and y if as many are shown now
                middle = first + (start + part / 2) * count
            else:
                n = min(total, round(count / part))
                middle = first + (0.5 - start) / part * count
            new_first = min(max(round(middle - n / 2), 0), total - n)
            ends += [new_first, new_first + n - 1]
        self.show_range(*ends)

    def stay_inside(self):
        """While the map is dragged: don't go past its edges."""
        for limits, set_limits, total in [(self.ax.get_xlim(), self.ax.set_xlim, len(self.columns)),
                                          (self.ax.get_ylim()[::-1], lambda low, high: self.ax.set_ylim(high, low),
                                           len(self.rows))]:
            low, high = limits
            size = min(high - low, total)
            low = min(max(low, -0.5), total - 0.5 - size)
            set_limits(low, low + size)

    def snap_to_buses(self):
        """After dragging: show whole buses again."""
        if self.matrix is None:
            return
        ends = []
        for (low, high), total in [(self.ax.get_xlim(), len(self.columns)), (self.ax.get_ylim()[::-1], len(self.rows))]:
            n = min(max(1, round(high - low)), total)
            first = min(max(round((low + high) / 2 + 0.5 - n / 2), 0), total - n)
            ends += [first, first + n - 1]
        self.show_range(*ends)

    # ------------------------------------------------------------------ reading values
    def _note_on_range(self):
        """The strongest effect in the range shown."""
        if self.relative:       # every column reaches 100 % at its own strongest effect, so there is no single one
            return ("Relative: each column is scaled to the strongest effect of its bus, so the map shows how far "
                    "each bus's influence reaches, not how strong it is.")
        x0, x1, y0, y1 = self.shown
        part = np.abs(self.matrix[y0:y1 + 1, x0:x1 + 1])
        a, b = np.unravel_index(np.argmax(part), part.shape)
        return f"Strongest{'' if part.size == self.matrix.size else ' in this range'}: {self._describe(a + y0, b + x0)}"

    def _show_hint(self):
        """The text below the map while the mouse is not on it."""
        if self.matrix is None:
            return
        quantity = VIEWS[self.view_combo.currentIndex()][7]
        self._show_text(f"Blue: the {'angle' if quantity == 'angle' else 'voltage'} goes up. Red: it goes down. "
                        f"Hover over a cell to read it.")

    def _show_text(self, first_line):
        """Only the first line follows the mouse. The second one stays, so the text keeps its height and
        the map above it doesn't change size."""
        self.readout.setText(f"{first_line}\n{self.range_note}")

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
            self._show_text(self._describe(a, b))

    def copy_table(self):
        """The matrix in its real unit (pu or degrees per MW or MVAr, or % if relative), tab separated."""
        factor = 1.0 if self.relative else VIEWS[self.view_combo.currentIndex()][5]
        lines = ["\t".join(["bus"] + list(self.columns))]
        for name, row in zip(self.rows, self.matrix / factor):
            lines.append("\t".join([name] + [f"{v:.8g}" for v in row]))
        QGuiApplication.clipboard().setText("\n".join(lines))
