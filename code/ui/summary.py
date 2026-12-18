"""The Summary tab: the main numbers of a run as tiles."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from ui.theme import C


def stage_text(timings_s):
    """'Ybus 2.4 · bus data 1.1 · solve 1.2 (Jacobian 0.9, linear solve 0.2, mismatch 0.1) · losses 0.0'.
    The "NR ..." entries are parts of "solve", so they are shown inside it."""
    parts = {k[3:]: v for k, v in timings_s.items() if k.startswith("NR ")}
    order = ["Jacobian", "linear solve", "mismatch"]
    parts = sorted(parts.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order))
    texts = []
    for stage, seconds in timings_s.items():
        if stage == "total" or stage.startswith("NR "):
            continue
        text = f"{stage} {seconds * 1000:.1f}"
        if stage == "solve" and parts:
            text += " (" + ", ".join(f"{name} {s * 1000:.1f}" for name, s in parts) + ")"
        texts.append(text)
    return " · ".join(texts)


class Tile(QFrame):
    """A small card: caption on top, a large value, and a line below it."""

    def __init__(self, caption, parent=None):
        super().__init__(parent)
        self.setObjectName("tile")
        self.caption = QLabel(caption)
        self.caption.setObjectName("tileCaption")
        self.value = QLabel()
        self.value.setObjectName("tileValue")
        self.sub = QLabel()
        self.sub.setObjectName("tileSub")
        self.sub.setWordWrap(True)
        for label in (self.value, self.sub):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(1)
        layout.addWidget(self.caption)
        layout.addWidget(self.value)
        layout.addWidget(self.sub)
        self.set()

    def set(self, value="–", sub="", colour=None, tooltip=""):
        self.value.setText(value)
        self.sub.setText(sub)
        # The stylesheet sets the normal colour; a colour here overrides it.
        self.value.setStyleSheet(f"color: {colour};" if colour else "")
        self.setToolTip(tooltip)


class SummaryPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 11pt; font-weight: 600;")

        self.tiles = {}
        grid = QGridLayout()
        grid.setSpacing(8)
        layout_order = [
            [("status", "Status"), ("iterations", "Iterations"), ("mismatch", "Max mismatch")],
            [("p_loss", "Total P losses"), ("q_loss", "Total Q losses"), ("time", "Solution time")],
            [("v_min", "Lowest |V|"), ("v_max", "Highest |V|"), ("violations", "Voltage violations")],
        ]
        for r, row in enumerate(layout_order):
            for c, (key, caption) in enumerate(row):
                self.tiles[key] = Tile(caption)
                grid.addWidget(self.tiles[key], r, c)

        for c in range(3):
            grid.setColumnStretch(c, 1)          # three columns of the same width
        self.tiles["loading"] = Tile("Highest branch loading")
        grid.addWidget(self.tiles["loading"], len(layout_order), 0, 1, 2)
        self.tiles["reserve"] = Tile("Reactive power reserve")
        grid.addWidget(self.tiles["reserve"], len(layout_order), 2)

        self.footer = QLabel()
        self.footer.setObjectName("muted")
        self.footer.setWordWrap(True)
        self.footer.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(self.title)
        layout.addLayout(grid)
        layout.addWidget(self.footer)
        layout.addStretch()
        self.clear()

    def clear(self):
        self.title.setText("No results yet")
        for tile in self.tiles.values():
            tile.set()
        self.footer.setText("")

    def show_result(self, result, status_text, status_colour):
        """Fill the tiles from a PowerFlowResult."""
        self.clear()
        t = self.tiles
        scaled = result.load_scale != 1 or result.gen_scale != 1
        self.title.setText(result.case_name + (f"   (loads × {result.load_scale:g}, generator P × {result.gen_scale:g})"
                                               if scaled else ""))
        n_off = result.bus_types.count("off")
        t["status"].set(status_text, f"{n_off} of {len(result.bus_types)} buses not supplied" if n_off else "",
                        colour=status_colour)

        stages = stage_text(result.timings_s)
        timings = result.timings_s
        solve, jacobian = timings.get("solve"), timings.get("NR Jacobian")
        if solve is not None and jacobian is not None:
            sub = f"solve {solve * 1000:.1f} ms, of which Jacobian {jacobian * 1000:.1f} ms"
        elif solve is not None:
            sub = f"of which solve {solve * 1000:.1f} ms"
        else:
            sub = ""
        t["time"].set(f"{result.total_time_s * 1000:.0f} ms", sub,
                      tooltip=f"Time by stage (ms): {stages}")
        if result.mismatch_history:
            t["iterations"].set(str(result.iterations),
                                f"in {result.n_solves} solves (Q limits)" if result.n_solves > 1 else "")
            t["mismatch"].set(f"{result.max_mismatch_pu:.2e}", "pu")
        if not result.converged:
            return

        t["p_loss"].set(f"{result.p_loss_mw:.3f}", "MW")
        t["q_loss"].set(f"{result.q_loss_mvar:.3f}", "MVAr")
        k_min, k_max = np.nanargmin(result.vm_pu), np.nanargmax(result.vm_pu)   # NaN: bus not solved
        t["v_min"].set(f"{result.vm_pu[k_min]:.4f}", f"pu at {result.bus_names[k_min]}")
        t["v_max"].set(f"{result.vm_pu[k_max]:.4f}", f"pu at {result.bus_names[k_max]}")

        over, under = result.count_violations()
        if over or under:
            t["violations"].set(str(over + under), f"{over} over · {under} under", colour=C.BAD)
        else:
            t["violations"].set("0", "all buses within limits", colour=C.GOOD)

        flows = result.branch_flows
        if flows["loading_percent"].notna().any():
            top = flows.loc[flows["loading_percent"].idxmax()]
            n_over = result.count_overloads()
            t["loading"].set(f"{top['loading_percent']:.1f} %",
                             f"{top['branch']}, {top['from_bus']} – {top['to_bus']} · "
                             f"{n_over if n_over else 'no'} branch{'' if n_over == 1 else 'es'} above 100%",
                             colour=C.BAD if n_over else C.GOOD)

        if result.n_reserve_buses and result.q_capacity_mvar > 0:
            part = result.q_reserve_mvar / result.q_capacity_mvar
            n_max = result.q_limit.count("max")
            t["reserve"].set(f"{result.q_reserve_mvar:.1f}",
                             f"MVAr, {part * 100:.0f}% of all Qmax" + (f" · {n_max} at Qmax" if n_max else ""),
                             colour=C.BAD if part < 0.1 else None,
                             tooltip="Qmax − Q of the generators that hold a voltage, without the slack. When it is used up,\n"
                                     "nothing can hold the voltages any more. The Load sweep page shows how close that is.")

        if result.limits_source == "manual":
            limits = f"manual, {result.vmin_pu[0]:.3f}–{result.vmax_pu[0]:.3f} pu for every bus"
        else:
            limits = "from the case, per bus"
        self.footer.setText(f"Voltage limits: {limits}.   Time by stage (ms): {stages}.")
