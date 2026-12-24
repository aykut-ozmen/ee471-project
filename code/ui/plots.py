"""|V| and angle profile plots (matplotlib inside the Qt window)."""

import warnings
from contextlib import contextmanager
from io import BytesIO

import matplotlib
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.layout_engine import ConstrainedLayoutEngine
from matplotlib.ticker import FuncFormatter, Locator
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ui.theme import C, light_colours

matplotlib.rcParams["savefig.dpi"] = 200      # saved plots are sharp enough for slides
matplotlib.rcParams["savefig.bbox"] = "tight"
matplotlib.rcParams["font.size"] = 8
# In a very low window a plot may have no room. It is drawn again when there is.
warnings.filterwarnings("ignore", message="constrained_layout not applied")


def style_axes(ax, grid=True):
    """Background, text, frame and grid in the colours of the theme. Call it after the labels are set."""
    ax.set_facecolor(C.SURFACE)
    ax.tick_params(colors=C.TEXT, which="both")
    # ax.title is the centred title; set_title(loc="left") writes into _left_title instead
    for label in (ax.xaxis.label, ax.yaxis.label, ax.title, ax._left_title, ax._right_title):
        label.set_color(C.TEXT)
    for side in ax.spines.values():
        side.set_color(C.MUTED)
    if grid:
        ax.grid(color=C.PLOT_GRID, alpha=0.3)


def style_legend(legend):
    legend.get_frame().set(facecolor=C.SURFACE, edgecolor=C.BORDER)
    for text in legend.get_texts():
        text.set_color(C.TEXT)


class BusLocator(Locator):
    """Axis ticks at whole buses: as many as fit next to each other. Zooming in shows more of
    them, down to every bus."""

    def __init__(self, first, count, spacing):
        """Buses are at first, first + 1, ... on the axis. spacing: room for one label, in points."""
        self.first, self.count, self.spacing = first, count, spacing

    def __call__(self):
        low, high = sorted(self.axis.get_view_interval())
        low = max(int(np.ceil(low)), self.first)
        high = min(int(np.floor(high)), self.first + self.count - 1)
        if high < low:
            return []
        box = self.axis.axes.bbox
        length = box.width if self.axis.axis_name == "x" else box.height
        room = max(1, int(length * 72 / self.axis.axes.figure.dpi / self.spacing))     # labels that fit
        visible = high - low + 1
        step = next(s * 10 ** p for p in range(9) for s in (1, 2, 3, 4, 5) if visible <= room * s * 10 ** p)
        # the 5th, 10th, 15th ... bus, at the same places wherever the view is
        ticks = np.arange(self.first + step - 1, high + 1, step)
        return ticks[ticks >= low]

    def tick_values(self, vmin, vmax):
        return self()


def label_buses(axis, names, first, rotated):
    """Label an axis with bus names. rotated: the labels are side by side along their height
    (a y axis, or an x axis with vertical text)."""
    if all(name.startswith("Bus ") for name in names):
        names = [name[4:] for name in names]            # the axis title already says "Bus"
    size = axis.get_major_ticks(1)[0].label1.get_fontsize()
    longest = max(len(name) for name in names)
    spacing = 1.3 * size if rotated else (0.6 * longest + 0.6) * size

    def text(position, _):
        k = int(round(position)) - first
        return names[k] if 0 <= k < len(names) else ""

    axis.set_major_locator(BusLocator(first, len(names), spacing))
    axis.set_major_formatter(FuncFormatter(text))


def window_icon(back):
    """A window with an arrow going out of it, or into it (back), in the text colour of the theme."""
    pixmap = QPixmap(96, 96)                    # drawn large and scaled down, so it is sharp on any screen
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(4, 4)                         # from here on in a box of 24 by 24
    painter.setPen(QPen(QColor(C.TEXT), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPointF(11, 5), QPointF(4, 5), QPointF(4, 20), QPointF(19, 20), QPointF(19, 13)])
    painter.drawLine(QPointF(11, 13), QPointF(21, 3))
    tip = [(11, 6.5), (11, 13), (17.5, 13)] if back else [(14.5, 3), (21, 3), (21, 9.5)]
    painter.drawPolyline([QPointF(x, y) for x, y in tip])
    painter.end()
    return QIcon(pixmap)


class PlotToolbar(NavigationToolbar2QT):
    """The matplotlib toolbar with only Home, Pan, Zoom and Save, and Pop out (see ui/popout.py)."""
    toolitems = [t for t in NavigationToolbar2QT.toolitems if t[0] in ("Home", "Pan", "Zoom", "Save")]
    pop_action = None
    popped_out = False

    def add_pop_out(self, slot):
        """The button that moves the plot to its own window, and back."""
        self.pop_action = self.addAction("", slot)
        self.widgetForAction(self.pop_action).setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.show_popped_out(False)

    def show_popped_out(self, popped_out):
        self.popped_out = popped_out
        self.pop_action.setText("Put back" if popped_out else "Pop out")
        self.pop_action.setToolTip("Puts the plot back in the main window (so does closing this window)" if popped_out
                                   else "Opens the plot in its own window. It still follows every run.")
        self.pop_action.setIcon(window_icon(back=popped_out))

    def save_figure(self, *args):
        # Save can also be pressed with S or Ctrl+S.
        with saved_look(self.parent()):
            return super().save_figure(*args)

    def update_icons(self):
        """Draw the icons again after the theme changed (matplotlib makes them light on a dark toolbar)."""
        for text, _, image, callback in self.toolitems:
            if text is not None and callback in self._actions:
                self._actions[callback].setIcon(self._icon(image + ".png"))
        if self.pop_action is not None:
            self.pop_action.setIcon(window_icon(back=self.popped_out))


@contextmanager
def saved_look(panel):
    """How a plot is saved: in the light colours, without the hover box, zoomed in as it is on the screen.

    panel has figure, redraw() and _hide_hover().
    """
    panel._hide_hover()
    view = [(ax.get_xlim(), ax.get_ylim()) for ax in panel.figure.axes]

    def redraw():
        panel.redraw()
        for ax, (x, y) in zip(panel.figure.axes, view):
            ax.set_xlim(x)
            ax.set_ylim(y)
    with light_colours():
        redraw()
        yield
    redraw()


class ProfilePlots(QWidget):
    """Two plots sharing the bus axis: |V| with its limits on top, angle below.
    Hovering over a bus shows its values.

    Speed: a full redraw of both plots takes tens of milliseconds on IEEE300, so
    - the layout (margins, label positions) is worked out only for a new result or
      a resize, not on every redraw, and
    - the hover line and box are "blitted": a snapshot of the finished plots is kept,
      and moving the mouse only redraws the hover marks on top of it.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # dpi fixed at 100 so the plots look the same on every computer; on scaled
        # (high-DPI) screens the Qt backend multiplies it by the screen scaling itself.
        self.figure = Figure(dpi=100)
        self.layout_engine = ConstrainedLayoutEngine()
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)

        self.ax_v, self.ax_a = self.figure.subplots(2, 1, sharex=True)
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("figure_leave_event", lambda event: self._hide_hover())
        self.canvas.mpl_connect("resize_event", lambda event: self._update_layout())
        self.canvas.mpl_connect("draw_event", self._on_draw)

        self.result = None
        self.background = None      # snapshot of the plots without the hover marks
        self.hover_artists = []
        self.clear()

    # ------------------------------------------------------------------ drawing
    def clear(self, text="No results"):
        """Empty plots with a short note in the middle."""
        self.result = None
        self.empty_text = text
        self.figure.set_facecolor(C.SURFACE)
        self.hover_artists = []
        for ax in (self.ax_v, self.ax_a):
            ax.clear()
            ax.set_axis_off()
        for t in list(self.figure.texts):
            t.remove()
        self.figure.text(0.5, 0.5, text, ha="center", va="center", color=C.PLOT_LIMIT)
        self.canvas.draw_idle()

    def show_result(self, result):
        """Draw the profiles of a converged result; anything else clears the plots."""
        if result is None:
            self.clear()
            return
        if not result.converged:
            self.clear("No results: the solution did not converge")
            return

        self.result = result
        self.figure.set_facecolor(C.SURFACE)
        for t in list(self.figure.texts):
            t.remove()

        n = len(result.bus_names)
        x = np.arange(1, n + 1)
        vm, va = result.vm_pu, result.va_deg
        violation = np.array([s in ("over", "under") for s in result.voltage_status])
        marker = 3 if n <= 60 else 2

        ax = self.ax_v
        ax.clear()
        ax.set_axis_on()
        ax.plot(x, result.vmax_pu, "--", color=C.PLOT_LIMIT, lw=1, drawstyle="steps-mid", label="Limits")
        ax.plot(x, result.vmin_pu, "--", color=C.PLOT_LIMIT, lw=1, drawstyle="steps-mid")
        ax.plot(x, vm, "-o", color=C.PLOT_V, lw=1, ms=marker, label="|V|")
        if violation.any():
            ax.plot(x[violation], vm[violation], "o", color=C.BAD, ms=marker + 2,
                    label=f"Violation ({violation.sum()})")
        ax.set_ylabel("Voltage Magnitude (p.u.)")
        ax.set_title(f"{result.case_name}: bus voltage profile", fontsize=9, loc="left")
        style_axes(ax)
        # above the plot, at the right of the title, so that it never covers a bus
        style_legend(ax.legend(fontsize=7, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=3, frameon=False,
                               borderaxespad=0.2))

        ax = self.ax_a
        ax.clear()
        ax.set_axis_on()
        ax.plot(x, va, "-o", color=C.PLOT_ANGLE, lw=1, ms=marker)
        ax.set_ylabel("Voltage Angle (deg)")
        ax.set_xlabel("Bus")
        style_axes(ax)
        long_names = max(len(name) for name in result.bus_names) > 8
        ax.tick_params(axis="x", labelrotation=90 if long_names else 0)
        label_buses(ax.xaxis, result.bus_names, first=1, rotated=long_names)     # both plots share this axis
        ax.set_xlim(0.5, n + 0.5)

        # Hover marks, hidden until the mouse is over a bus. animated=True keeps them
        # out of normal redraws; they are drawn on top of the snapshot instead.
        self.hover_lines = [a.axvline(1, color=C.PLOT_LIMIT, lw=0.8, visible=False, animated=True)
                            for a in (self.ax_v, self.ax_a)]
        self.hover_box = self.ax_v.annotate(
            "", xy=(1, np.nanmax(vm)), xytext=(12, -12), textcoords="offset points", va="top",
            fontsize=7.5, visible=False, annotation_clip=False, zorder=10, animated=True,
            color=C.TEXT, bbox=dict(boxstyle="round,pad=0.4", fc=C.SURFACE, ec=C.MUTED, alpha=0.95))
        self.hover_artists = self.hover_lines + [self.hover_box]
        self.hover_bus = None

        self.toolbar.update()          # Home returns to this view
        self._update_layout()
        self.canvas.draw_idle()

    def png(self):
        """The plots as PNG bytes, for the report. None if there are no results."""
        if self.result is None:
            return None
        buffer = BytesIO()
        with saved_look(self):
            self.figure.savefig(buffer, format="png", dpi=150)
        return buffer.getvalue()

    def redraw(self):
        """Draw the same again, in the colours that are in use."""
        if self.result is None:
            self.clear(self.empty_text)
        else:
            self.show_result(self.result)

    def _update_layout(self):
        """Work out the margins so titles and labels fit (only needed when the content or size changes)."""
        if self.result is not None:
            self.layout_engine.execute(self.figure)

    def _on_draw(self, event):
        """After every full redraw: keep a snapshot and put the hover marks back on top."""
        if event.canvas is not self.canvas:
            return   # a redraw for saving to a file (PNG/PDF/SVG), not the screen
        self.background = self.canvas.copy_from_bbox(self.figure.bbox)
        for artist in self.hover_artists:
            if artist.get_visible():
                self.figure.draw_artist(artist)

    def _redraw_hover(self):
        """Redraw only the hover marks on top of the snapshot."""
        if self.background is None:
            self.canvas.draw_idle()
            return
        self.canvas.restore_region(self.background)
        for artist in self.hover_artists:
            if artist.get_visible():
                self.figure.draw_artist(artist)
        self.canvas.blit(self.figure.bbox)

    # ------------------------------------------------------------------ hover
    def _on_mouse_move(self, event):
        r = self.result
        if r is None or event.inaxes not in (self.ax_v, self.ax_a) or event.xdata is None:
            self._hide_hover()
            return
        k = int(round(event.xdata)) - 1
        if not 0 <= k < len(r.bus_names):
            self._hide_hover()
            return
        if k == self.hover_bus:
            return
        self.hover_bus = k

        status = {"over": "  OVERVOLTAGE", "under": "  UNDERVOLTAGE"}.get(r.voltage_status[k], "")
        bus_type = {"slack": "Slack", "pv": "PV", "pq": "PQ"}.get(r.bus_types[k], r.bus_types[k])
        if r.q_limit[k]:
            bus_type += f", at Q{r.q_limit[k]}"
        if np.isnan(r.vm_pu[k]):       # not solved: a gap in the plots
            state = "out of service" if r.voltage_status[k] == "out" else "de-energised"
            self.hover_box.set_text(f"{r.bus_names[k]}\n{state}")
            self.hover_box.xy = (k + 1, np.nanmean(r.vm_pu))
        else:
            self.hover_box.set_text(
                f"{r.bus_names[k]} ({bus_type})\n"
                f"|V| = {r.vm_pu[k]:.4f} pu{status}\n"
                f"θ = {r.va_deg[k]:.3f}°\n"
                f"Limits {r.vmin_pu[k]:.3f}–{r.vmax_pu[k]:.3f} pu")
            self.hover_box.xy = (k + 1, r.vm_pu[k])
        # Open the box towards the middle so it is not cut off at the edges.
        right_half = k + 1 > len(r.bus_names) / 2
        self.hover_box.set_position((-12 if right_half else 12, -12))
        self.hover_box.set_horizontalalignment("right" if right_half else "left")
        self.hover_box.set_visible(True)
        for line in self.hover_lines:
            line.set_xdata([k + 1, k + 1])
            line.set_visible(True)
        self._redraw_hover()

    def _hide_hover(self):
        if self.result is None or self.hover_bus is None:
            return
        self.hover_bus = None
        self.hover_box.set_visible(False)
        for line in self.hover_lines:
            line.set_visible(False)
        self._redraw_hover()
