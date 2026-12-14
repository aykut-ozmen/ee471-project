"""The one call between the power flow engine and the user interface.

    result = run_power_flow(tables, settings)

`tables` is the case as read by case_io.load_case (one DataFrame per table).
`settings` says when the Newton-Raphson iterations stop.
`result` holds everything the user interface shows, including a list of
messages. The engine decides what the messages say; the user interface only
displays them.

This file only calls the functions in network.py, solver.py and results.py,
times them and packs their outputs. It does no power-system calculations
itself.
"""

import math
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
import pandas as pd

from network import bus_index, build_ybus, bus_data
from solver import largest_mismatch, newton_raphson
from results import total_losses


DEFAULT_VMIN_PU = 0.95   # voltage limits for buses that have none in the case file
DEFAULT_VMAX_PU = 1.05


@dataclass
class Settings:
    """What the user chose in the solver box."""
    tol_pu: float = 1e-6        # stop when the largest mismatch (pu) is below this
    max_iter: int = 20
    # Manual voltage limits for every bus. None: each bus uses its own limits from the case.
    manual_vmin_pu: float = None
    manual_vmax_pu: float = None


@dataclass
class Message:
    """One line in the messages panel."""
    level: str                  # "info", "warning" or "error"
    text: str


@dataclass
class PowerFlowResult:
    """Everything one power flow run produces."""
    case_name: str = ""
    base_mva: float = math.nan

    # convergence
    converged: bool = False
    iterations: int = 0
    max_mismatch_pu: float = math.nan
    mismatch_history: list = field(default_factory=list)   # largest mismatch at each iteration

    # time taken by each stage, in seconds, in the order they ran
    timings_s: dict = field(default_factory=dict)

    # bus results, one entry per bus, in Ybus order
    bus_names: list = field(default_factory=list)
    bus_types: list = field(default_factory=list)          # "slack", "pv" or "pq", as used in this run
    vm_pu: np.ndarray = None
    va_deg: np.ndarray = None

    # totals
    p_loss_mw: float = math.nan
    q_loss_mvar: float = math.nan

    # voltage limits and the check against them, one entry per bus
    vmin_pu: np.ndarray = None
    vmax_pu: np.ndarray = None
    limits_source: str = ""         # "case" or "manual"
    voltage_status: list = field(default_factory=list)   # "over", "under" or "ok"

    # filled in later by the engine track
    islands: list = None            # list of lists of bus names (T4)
    branch_flows: pd.DataFrame = None   # flows and loading per line and transformer (R11)

    messages: list = field(default_factory=list)

    # --- helpers for adding messages ---
    def info(self, text):
        self.messages.append(Message("info", text))

    def warning(self, text):
        self.messages.append(Message("warning", text))

    def error(self, text):
        self.messages.append(Message("error", text))

    def has_errors(self):
        return any(m.level == "error" for m in self.messages)

    @property
    def total_time_s(self):
        return self.timings_s.get("total", math.nan)

    def count_violations(self):
        """(number of overvoltage buses, number of undervoltage buses)."""
        return self.voltage_status.count("over"), self.voltage_status.count("under")

    def bus_table(self):
        """Bus results as a DataFrame: bus, type, |V| (pu), angle (deg), limits, status."""
        return pd.DataFrame({
            "bus": self.bus_names,
            "type": self.bus_types,
            "vm_pu": self.vm_pu,
            "va_degree": self.va_deg,
            "vmin_pu": self.vmin_pu,
            "vmax_pu": self.vmax_pu,
            "status": self.voltage_status,
        })


def plural(n, word):
    """plural(1, "iteration") -> "1 iteration", plural(4, "iteration") -> "4 iterations"."""
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word}es" if word.endswith("s") else f"{n} {word}s"


def voltage_limits(tables, bus_names, settings, result):
    """Lower and upper |V| limits (pu) of every bus, in Ybus order.

    Manual limits from the settings apply to every bus. Otherwise each bus uses
    min_vm_pu / max_vm_pu from the Node table, or the defaults where those are missing.
    """
    n = len(bus_names)
    if settings.manual_vmin_pu is not None:
        result.limits_source = "manual"
        result.info(f"Manual voltage limits for every bus: "
                    f"{settings.manual_vmin_pu:.3f}–{settings.manual_vmax_pu:.3f} pu.")
        return np.full(n, settings.manual_vmin_pu), np.full(n, settings.manual_vmax_pu)

    result.limits_source = "case"
    node = tables["Node"].set_index("name")
    limits = []
    for column, default in [("min_vm_pu", DEFAULT_VMIN_PU), ("max_vm_pu", DEFAULT_VMAX_PU)]:
        if column in node.columns:
            values = pd.to_numeric(node[column], errors="coerce").reindex(bus_names)
        else:
            values = pd.Series(np.nan, index=bus_names)
        missing = int(values.isna().sum())
        if missing:
            result.info(f"No {column} in the case for {plural(missing, 'bus')}; using {default} pu.")
        limits.append(values.fillna(default).to_numpy(dtype=float))
    return limits[0], limits[1]


def check_voltage_limits(result):
    """Mark every bus as "over", "under" or "ok" and add a warning for each kind of violation."""
    vm, vmin, vmax = result.vm_pu, result.vmin_pu, result.vmax_pu
    result.voltage_status = ["over" if v > hi else "under" if v < lo else "ok"
                             for v, lo, hi in zip(vm, vmin, vmax)]

    for kind, name, sign, limits in [("over", "Overvoltage", ">", vmax),
                                     ("under", "Undervoltage", "<", vmin)]:
        buses = [k for k, s in enumerate(result.voltage_status) if s == kind]
        if not buses:
            continue
        shown = [f"{result.bus_names[k]} ({vm[k]:.4f} {sign} {limits[k]:.3f} pu)" for k in buses[:5]]
        more = f" and {len(buses) - 5} more" if len(buses) > 5 else ""
        result.warning(f"{name} at {plural(len(buses), 'bus')}: {', '.join(shown)}{more}.")


def run_power_flow(tables, settings=None):
    """Solve the case in `tables` with `settings` and return a PowerFlowResult.

    Problems the user can fix (no slack bus, no convergence, ...) are returned
    as error or warning messages. Programming errors are raised as exceptions.
    """
    if settings is None:
        settings = Settings()

    result = PowerFlowResult()
    result.case_name = str(tables["Network"]["name"][0])
    result.base_mva = float(tables["Network"]["base_mva"][0])
    t_start = perf_counter()

    # 1. Network model: bus numbering and Ybus
    t = perf_counter()
    idx = bus_index(tables)
    Ybus, Y_branch = build_ybus(tables, idx)
    result.timings_s["Ybus"] = perf_counter() - t
    result.bus_names = list(idx.keys())

    # 2. Bus types, specified injections, starting voltages
    t = perf_counter()
    bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)
    result.timings_s["bus data"] = perf_counter() - t
    result.bus_types = list(bus_type)

    if "slack" not in bus_type:
        result.error("The case has no slack bus. Add an external grid.")
        result.timings_s["total"] = perf_counter() - t_start
        return result

    # 3. Solve
    t = perf_counter()
    V_mag, V_ang, iters, converged, history, nr_timings = newton_raphson(
        Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang,
        tol=settings.tol_pu, max_iter=settings.max_iter)
    result.timings_s["solve"] = perf_counter() - t
    # the parts of "solve", summed over all iterations: NR mismatch, NR Jacobian, NR linear solve
    result.timings_s.update(nr_timings)

    result.converged = bool(converged)
    result.iterations = int(iters)
    result.mismatch_history = [float(m) for m in history]
    result.max_mismatch_pu = result.mismatch_history[-1]
    result.vm_pu = V_mag
    result.va_deg = np.rad2deg(V_ang)

    # 4. Losses (only meaningful for a converged solution)
    if result.converged:
        t = perf_counter()
        result.p_loss_mw, result.q_loss_mvar = total_losses(
            Y_branch, V_mag, V_ang, result.base_mva)
        result.timings_s["losses"] = perf_counter() - t

    result.timings_s["total"] = perf_counter() - t_start

    if result.converged:
        result.info(f"Newton-Raphson converged in {plural(result.iterations, 'iteration')} "
                    f"(max mismatch {result.max_mismatch_pu:.2e} pu, "
                    f"{result.total_time_s * 1000:.0f} ms).")
    else:
        first, last = result.mismatch_history[0], result.max_mismatch_pu
        stopped_early = result.iterations < settings.max_iter
        if stopped_early or not np.isfinite(last) or last > first:
            text = (f"Newton-Raphson diverged after {plural(result.iterations, 'iteration')} "
                    f"(max mismatch {first:.2e} pu at the start, {last:.2e} pu at the end). "
                    f"The case may have no solution, e.g. too much load, or wrong data.")
        else:
            text = (f"Newton-Raphson did not converge in {plural(result.iterations, 'iteration')}: "
                    f"the max mismatch went down from {first:.2e} to {last:.2e} pu, but not below "
                    f"the tolerance. More iterations may help.")

        # Where the mismatch is largest, as a hint to the cause. The solver returns the
        # voltages of the iteration that came closest to a solution.
        best = int(np.nanargmin(result.mismatch_history))
        k, kind, dS = largest_mismatch(Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang)
        unit = "MW" if kind == "P" else "MVAr"
        text += (f" Closest to a solution at iteration {best}: largest mismatch at "
                 f"{result.bus_names[k]}, Δ{kind} = {dS * result.base_mva:.1f} {unit}.")
        result.error(text)
        return result

    # 5. Voltage limits
    result.vmin_pu, result.vmax_pu = voltage_limits(tables, result.bus_names, settings, result)
    check_voltage_limits(result)
    return result


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        r = run_power_flow(tables, Settings(tol_pu=1e-8))
        stages = ", ".join(f"{k} {v * 1000:.1f} ms" for k, v in r.timings_s.items())
        over, under = r.count_violations()
        print(f"{case}: converged={r.converged}, {r.iterations} it, "
              f"P loss {r.p_loss_mw:.3f} MW, Q loss {r.q_loss_mvar:.3f} MVAr, "
              f"{over} over / {under} under | {stages}")
        for m in r.messages:
            print(f"   [{m.level}] {m.text}")
