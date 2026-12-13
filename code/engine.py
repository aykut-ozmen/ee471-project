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
from solver import newton_raphson
from results import total_losses


@dataclass
class Settings:
    """What the user chose in the solver box."""
    tol_pu: float = 1e-6        # stop when the largest mismatch (pu) is below this
    max_iter: int = 20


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

    # filled in later by the engine track
    vmin_pu: np.ndarray = None      # voltage limits per bus (decision 4.5)
    vmax_pu: np.ndarray = None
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

    def bus_table(self):
        """Bus results as a DataFrame: bus, type, |V| (pu), angle (deg)."""
        return pd.DataFrame({
            "bus": self.bus_names,
            "type": self.bus_types,
            "vm_pu": self.vm_pu,
            "va_degree": self.va_deg,
        })


def plural(n, word):
    """plural(1, "iteration") -> "1 iteration", plural(4, "iteration") -> "4 iterations"."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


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
    V_mag, V_ang, iters, converged, history = newton_raphson(
        Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang,
        tol=settings.tol_pu, max_iter=settings.max_iter)
    result.timings_s["solve"] = perf_counter() - t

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
        result.error(f"Newton-Raphson did not converge in {plural(result.iterations, 'iteration')}. "
                     f"Max mismatch {result.max_mismatch_pu:.2e} pu.")
    return result


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        r = run_power_flow(tables, Settings(tol_pu=1e-8))
        stages = ", ".join(f"{k} {v * 1000:.1f} ms" for k, v in r.timings_s.items())
        print(f"{case}: converged={r.converged}, {r.iterations} it, "
              f"P loss {r.p_loss_mw:.3f} MW, Q loss {r.q_loss_mvar:.3f} MVAr | {stages}")
        for m in r.messages:
            print(f"   [{m.level}] {m.text}")
