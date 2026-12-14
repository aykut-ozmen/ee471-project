"""|V| and angle profile plots (matplotlib inside the Qt window)."""

import matplotlib
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtWidgets import QVBoxLayout, QWidget

matplotlib.rcParams["savefig.dpi"] = 200      # saved plots are sharp enough for slides
matplotlib.rcParams["savefig.bbox"] = "tight"
matplotlib.rcParams["font.size"] = 8

V_COLOUR = "#1565c0"
ANGLE_COLOUR = "#2e7d32"
VIOLATION_COLOUR = "#c62828"
LIMIT_COLOUR = "#757575"


class PlotToolbar(NavigationToolbar2QT):
    """The matplotlib toolbar with only Home, Pan, Zoom and Save."""
    toolitems = [t for t in NavigationToolbar2QT.toolitems if t[0] in ("Home", "Pan", "Zoom", "Save")]


class ProfilePlots(QWidget):
    """Two plots sharing the bus axis: |V| with its limits on top, angle below.
    Hovering over a bus shows its values."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # dpi fixed at 100 so the plots look the same on every computer; on scaled
        # (high-DPI) screens the Qt backend multiplies it by the screen scaling itself.
        self.figure = Figure(dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = PlotToolbar(self.canvas, self, coordinates=False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)

        self.ax_v, self.ax_a = self.figure.subplots(2, 1, sharex=True)
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("figure_leave_event", lambda event: self._hide_hover())

        self.result = None
        self.clear()

    # ------------------------------------------------------------------ drawing
    def clear(self, text="No results"):
        """Empty plots with a short note in the middle."""
        self.result = None
        for ax in (self.ax_v, self.ax_a):
            ax.clear()
            ax.set_axis_off()
        for t in list(self.figure.texts):
            t.remove()
        self.figure.text(0.5, 0.5, text, ha="center", va="center", color=LIMIT_COLOUR)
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
        for t in list(self.figure.texts):
            t.remove()

        n = len(result.bus_names)
        x = np.arange(1, n + 1)
        vm, va = result.vm_pu, result.va_deg
        violation = np.array([s != "ok" for s in result.voltage_status])
        marker = 3 if n <= 60 else 2

        ax = self.ax_v
        ax.clear()
        ax.set_axis_on()
        ax.plot(x, result.vmax_pu, "--", color=LIMIT_COLOUR, lw=1, drawstyle="steps-mid", label="Limits")
        ax.plot(x, result.vmin_pu, "--", color=LIMIT_COLOUR, lw=1, drawstyle="steps-mid")
        ax.plot(x, vm, "-o", color=V_COLOUR, lw=1, ms=marker, label="|V|")
        if violation.any():
            ax.plot(x[violation], vm[violation], "o", color=VIOLATION_COLOUR, ms=marker + 2,
                    label=f"Violation ({violation.sum()})")
        ax.set_ylabel("|V| (pu)")
        ax.set_title(f"{result.case_name}: bus voltage profile", fontsize=9)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7, loc="best", ncol=3, framealpha=0.8)

        ax = self.ax_a
        ax.clear()
        ax.set_axis_on()
        ax.plot(x, va, "-o", color=ANGLE_COLOUR, lw=1, ms=marker)
        ax.set_ylabel("Angle (deg)")
        ax.set_xlabel("Bus (in case order)")
        ax.grid(alpha=0.3)
        if n <= 30:
            ax.set_xticks(x)
        ax.set_xlim(0.5, n + 0.5)

        # Hover marks, hidden until the mouse is over a bus.
        self.hover_lines = [a.axvline(1, color=LIMIT_COLOUR, lw=0.8, visible=False)
                            for a in (self.ax_v, self.ax_a)]
        self.hover_box = self.ax_v.annotate(
            "", xy=(1, vm[0]), xytext=(12, -12), textcoords="offset points", va="top",
            fontsize=7.5, visible=False, annotation_clip=False, zorder=10,
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec="0.6", alpha=0.95))
        self.hover_bus = None

        self.toolbar.update()          # Home returns to this view
        self.canvas.draw_idle()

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
        self.hover_box.set_text(
            f"{r.bus_names[k]} ({bus_type})\n"
            f"|V| = {r.vm_pu[k]:.4f} pu{status}\n"
            f"Angle = {r.va_deg[k]:.3f}°\n"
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
        self.canvas.draw_idle()

    def _hide_hover(self):
        if self.result is None or self.hover_bus is None:
            return
        self.hover_bus = None
        self.hover_box.set_visible(False)
        for line in self.hover_lines:
            line.set_visible(False)
        self.canvas.draw_idle()
