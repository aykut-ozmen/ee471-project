"""The one call between the power flow engine and the user interface.

    result = run_power_flow(tables, settings)

`tables` is the case as read by case_io.load_case (one DataFrame per table).
`settings` says when the Newton-Raphson iterations stop.
`result` holds everything the user interface shows, including a list of
messages. The engine decides what the messages say; the user interface only
displays them.

This file only calls the functions in checks.py, topology.py, network.py,
solver.py, results.py and sensitivity.py, times them and packs their outputs.
"""

import math
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
import pandas as pd

from checks import check_case, name_list
from network import branch_admittances, bus_data, bus_index, bus_loads, build_ybus, q_limits
from solver import (QLimitResult, largest_mismatch, newton_raphson, newton_raphson_q_limits,
                    power_injections)
from results import branch_flows, total_losses
from sensitivity import sensitivities
from topology import assign_bus_types, buses_in_service, find_islands, service_flags


DEFAULT_VMIN_PU = 0.95   # voltage limits for buses that have none in the case file
DEFAULT_VMAX_PU = 1.05
MAX_LOADING_PERCENT = 100.0   # a line or transformer above this is overloaded
LIMIT_MARGIN_PU = 1e-6   # a bus exactly at its limit (within rounding) is not a violation


@dataclass
class Settings:
    """What the user chose in the solver box."""
    tol_pu: float = 1e-6        # stop when the largest mismatch (pu) is below this
    max_iter: int = 20
    # Manual voltage limits for every bus. None: each bus uses its own limits from the case.
    manual_vmin_pu: float = None
    manual_vmax_pu: float = None
    # An island with a generator but no slack: make its largest generator the slack.
    auto_slack: bool = False
    # Keep the generators within min_q_mvar and max_q_mvar (PV buses become PQ at a limit).
    enforce_q_limits: bool = False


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
    # With Q limits the network is solved again after buses were switched between PV and PQ.
    n_solves: int = 0
    history_solve: list = field(default_factory=list)      # which solve each history entry belongs to

    # time taken by each stage, in seconds, in the order they ran
    timings_s: dict = field(default_factory=dict)

    # bus results, one entry per bus, in Ybus order
    bus_names: list = field(default_factory=list)
    bus_types: list = field(default_factory=list)          # "slack", "pv" or "pq", as used in this run;
                                                           # "off" for a bus that was not solved
    vm_pu: np.ndarray = None                               # NaN at "off" buses, like va_deg
    va_deg: np.ndarray = None
    in_service: np.ndarray = None                          # the bus's own in_service flag
    # what the generators and external grids of a bus supply together; NaN at buses without any
    p_gen_mw: np.ndarray = None
    q_gen_mvar: np.ndarray = None
    q_limit: list = field(default_factory=list)            # "max" or "min": PV bus made PQ at that limit, else ""

    # totals
    p_loss_mw: float = math.nan
    q_loss_mvar: float = math.nan

    # voltage limits and the check against them, one entry per bus
    vmin_pu: np.ndarray = None
    vmax_pu: np.ndarray = None
    limits_source: str = ""         # "case" or "manual"
    voltage_status: list = field(default_factory=list)   # "over", "under" or "ok";
                                    # "off" = de-energised, "out" = the bus is out of service

    # islands: groups of connected buses, as lists of bus names, and what happened to each
    islands: list = None
    island_status: list = field(default_factory=list)    # "solved", "no slack" or "no source"

    # flows, losses, currents and loading per line and transformer, see results.branch_flows.
    # Its column "status" is "over" (loading above 100%), "ok", or "off" (carries nothing).
    branch_flows: pd.DataFrame = None

    # what voltage_sensitivities needs from the solved network (only for a converged run)
    solved_network: dict = None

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

    def count_overloads(self):
        """Number of lines and transformers loaded above 100%."""
        return 0 if self.branch_flows is None else int((self.branch_flows["status"] == "over").sum())

    def bus_table(self):
        """Bus results as a DataFrame: bus, type, |V| (pu), angle (deg), limits, status."""
        return pd.DataFrame({
            "bus": self.bus_names,
            "type": self.bus_types,
            "vm_pu": self.vm_pu,
            "va_degree": self.va_deg,
            "p_gen_mw": self.p_gen_mw,
            "q_gen_mvar": self.q_gen_mvar,
            "vmin_pu": self.vmin_pu,
            "vmax_pu": self.vmax_pu,
            "status": self.voltage_status,
        })


def plural(n, word):
    """plural(1, "iteration") -> "1 iteration", plural(4, "iteration") -> "4 iterations"."""
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word}es" if word.endswith(("s", "ch")) else f"{n} {word}s"


def case_voltage_limits(tables):
    """The |V| limits (pu) that "From case" gives each bus, in the order of the Node table.

    min_vm_pu / max_vm_pu, or the defaults where those are missing.
    Returns {column: (array of limits, number of buses that use the default)}.
    """
    node = tables["Node"]
    limits = {}
    for column, default in [("min_vm_pu", DEFAULT_VMIN_PU), ("max_vm_pu", DEFAULT_VMAX_PU)]:
        if column in node.columns:
            values = pd.to_numeric(node[column], errors="coerce")
        else:
            values = pd.Series(np.nan, index=node.index)
        limits[column] = (values.fillna(default).to_numpy(dtype=float), int(values.isna().sum()))
    return limits


def voltage_limits(tables, bus_names, settings, result):
    """Lower and upper |V| limits (pu) of every bus, in Ybus order.

    Manual limits from the settings apply to every bus. Otherwise each bus uses its own
    limits, see case_voltage_limits.
    """
    n = len(bus_names)
    if settings.manual_vmin_pu is not None:
        result.limits_source = "manual"
        result.info(f"Manual voltage limits for every bus: "
                    f"{settings.manual_vmin_pu:.3f}–{settings.manual_vmax_pu:.3f} pu.")
        return np.full(n, settings.manual_vmin_pu), np.full(n, settings.manual_vmax_pu)

    result.limits_source = "case"
    limits = case_voltage_limits(tables)          # Ybus order is the order of the Node table
    for (column, (_, missing)), default in zip(limits.items(), [DEFAULT_VMIN_PU, DEFAULT_VMAX_PU]):
        if missing:
            result.info(f"No {column} in the case for {plural(missing, 'bus')}; using {default} pu.")
    return limits["min_vm_pu"][0], limits["max_vm_pu"][0]


def check_voltage_limits(result):
    """Mark every bus as "over", "under" or "ok" and add a warning for each kind of violation."""
    vm, vmin, vmax = result.vm_pu, result.vmin_pu, result.vmax_pu
    in_service = result.in_service
    result.voltage_status = ["out" if not on else "off" if np.isnan(v)
                             else "over" if v > hi + LIMIT_MARGIN_PU
                             else "under" if v < lo - LIMIT_MARGIN_PU else "ok"
                             for v, lo, hi, on in zip(vm, vmin, vmax, in_service)]

    for kind, name, sign, limits in [("over", "Overvoltage", ">", vmax),
                                     ("under", "Undervoltage", "<", vmin)]:
        buses = [k for k, s in enumerate(result.voltage_status) if s == kind]
        if not buses:
            continue
        shown = [f"{result.bus_names[k]} ({vm[k]:.4f} {sign} {limits[k]:.3f} pu)" for k in buses[:5]]
        more = f" and {len(buses) - 5} more" if len(buses) > 5 else ""
        result.warning(f"{name} at {plural(len(buses), 'bus')}: {', '.join(shown)}{more}.")


def source_output(tables, idx, on, Ybus, V_mag, V_ang, P_load, Q_load, result):
    """Total P and Q supplied by the generators and external grids of each bus:
    what the bus injects into the network plus what its own loads take."""
    P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
    buses_with_source = {idx[bus] for t in ("Generator", "ExternalGrid")
                         for bus, in_service in zip(tables[t]["node"], service_flags(tables[t])) if in_service}
    result.p_gen_mw = np.full(len(idx), np.nan)
    result.q_gen_mvar = np.full(len(idx), np.nan)
    for a, k in enumerate(on):                 # a: number among the solved buses, k: bus number
        if k in buses_with_source or result.bus_types[k] in ("slack", "pv"):
            result.p_gen_mw[k] = (P_calc[a] + P_load[k]) * result.base_mva
            result.q_gen_mvar[k] = (Q_calc[a] + Q_load[k]) * result.base_mva


def report_q_limits(q_run, on, Q_min, Q_max, Q_load, result, settings):
    """Messages about the generator Q limits. Q_min, Q_max and Q_load are in pu, for the buses in `on`."""
    names = [result.bus_names[k] for k in on]
    q_gen = result.q_gen_mvar[on]
    low = (Q_min + Q_load) * result.base_mva           # limits of the generators themselves, in MVAr
    high = (Q_max + Q_load) * result.base_mva

    def outside(kinds):
        return [a for a in range(len(on)) if q_run.bus_type[a] in kinds
                and (q_gen[a] > high[a] + 1e-3 or q_gen[a] < low[a] - 1e-3)]

    def describe(a):
        return (f"{names[a]} ({q_gen[a]:.1f} > {high[a]:g} MVAr)" if q_gen[a] > high[a]
                else f"{names[a]} ({q_gen[a]:.1f} < {low[a]:g} MVAr)")

    if not settings.enforce_q_limits:
        buses = outside(("pv", "slack"))
        if buses:
            result.info(f"Generator Q is outside its limits at {plural(len(buses), 'bus')}: "
                        f"{name_list([describe(a) for a in buses])}. The limits are not enforced in this run.")
        return

    # every switch, one message per solve
    text = {"max": "PV → PQ at Qmax", "min": "PV → PQ at Qmin", "pv": "back to PV"}
    for solve in sorted({s for s, _, _ in q_run.switches}):
        parts = []
        for what in ("max", "min", "pv"):
            buses = [names[a] for s, a, w in q_run.switches if s == solve and w == what]
            if buses:
                parts.append(f"{text[what]}: {', '.join(buses)}")
        result.info(f"Q limits after solve {solve}: {'; '.join(parts)}.")
    held = [a for a in range(len(on)) if q_run.at_limit[a]]
    if held:
        result.warning(f"{plural(len(held), 'bus')} can't hold the voltage set-point because of a Q limit: " +
                       name_list([f"{names[a]} (Q{q_run.at_limit[a]} {q_gen[a]:.1f} MVAr)" for a in held]) + ".")
    if not q_run.settled:
        result.warning("The Q limits did not settle: some buses kept switching between PV and PQ.")
    slack = outside(("slack",))
    if slack:
        result.warning(f"The slack is outside its Q limits: {name_list([describe(a) for a in slack])}. "
                       f"The slack has to balance the network, so it is not limited.")


def check_loading(result):
    """Mark every branch as "over", "ok" or "off" and add a warning if any is overloaded."""
    flows = result.branch_flows
    loading = flows["loading_percent"]
    flows["status"] = np.where(flows["p_from_mw"].isna(), "off",
                               np.where(loading > MAX_LOADING_PERCENT, "over", "ok"))
    over = flows[flows["status"] == "over"].sort_values("loading_percent", ascending=False)
    if len(over):
        shown = [f"{b.branch}, {b.from_bus} – {b.to_bus} ({b.loading_percent:.0f}%)" for b in over.itertuples()]
        result.warning(f"{plural(len(over), 'branch')} loaded above {MAX_LOADING_PERCENT:g}%: {name_list(shown)}.")


def run_power_flow(tables, settings=None):
    """Solve the case in `tables` with `settings` and return a PowerFlowResult.

    Problems the user can fix (no slack bus, no convergence, ...) are returned
    as error or warning messages. Programming errors are raised as exceptions.
    """
    if settings is None:
        settings = Settings()

    result = PowerFlowResult()
    t_start = perf_counter()

    network = tables.get("Network", {})
    if "name" in network and len(network["name"]):
        result.case_name = str(network["name"][0])

    # 0. Check the input data. With an error in it, the case is not solved.
    for level, text in check_case(tables):
        result.messages.append(Message(level, text))
    result.timings_s["checks"] = perf_counter() - t_start
    if result.has_errors():
        result.timings_s["total"] = perf_counter() - t_start
        return result
    result.base_mva = float(tables["Network"]["base_mva"][0])

    # 1. Topology: which buses are connected, and the type of each bus
    t = perf_counter()
    idx = bus_index(tables)
    result.bus_names = list(idx.keys())
    result.in_service = buses_in_service(tables, idx)
    islands = find_islands(tables, idx)
    bus_type, notes = assign_bus_types(tables, idx, islands, settings.auto_slack)
    result.timings_s["topology"] = perf_counter() - t
    result.bus_types = list(bus_type)
    result.islands = [[result.bus_names[k] for k in island.buses] for island in islands]
    result.island_status = [island.status for island in islands]
    for level, text in notes:
        result.messages.append(Message(level, text))

    if "slack" not in bus_type:
        result.error("No part of the network has a slack bus, so nothing can be solved. Add an external "
                     "grid, or set the type of a bus to Slack in the Node table.")
        result.timings_s["total"] = perf_counter() - t_start
        return result

    # 2. Network model: Ybus
    t = perf_counter()
    branches = branch_admittances(tables, idx)
    Ybus, Y_branch = build_ybus(tables, idx, branches)
    result.timings_s["Ybus"] = perf_counter() - t

    # 3. Specified injections and starting voltages
    t = perf_counter()
    P_load, Q_load = bus_loads(tables, idx)
    bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx, bus_type, (P_load, Q_load))
    Q_min, Q_max = q_limits(tables, idx, Q_load)
    result.timings_s["bus data"] = perf_counter() - t

    # 4. Solve the energised buses only. All islands that have a slack are solved together:
    # no branch connects them, so the Jacobian is block diagonal.
    on = [k for k, kind in enumerate(bus_type) if kind != "off"]       # bus numbers being solved
    if len(on) < len(bus_type):
        Ybus, Y_branch = Ybus[on][:, on], Y_branch[on][:, on]
    on_types = [bus_type[k] for k in on]
    P_on, Q_on = P_spec[on], Q_spec[on]
    t = perf_counter()
    Q_min, Q_max = Q_min[on], Q_max[on]
    try:
        if settings.enforce_q_limits:
            V_mag, V_ang, iters, converged, history, nr_timings, q_run = newton_raphson_q_limits(
                Ybus, on_types, P_on, Q_on, Q_min, Q_max, V_mag[on], V_ang[on],
                tol=settings.tol_pu, max_iter=settings.max_iter)
        else:
            V_mag, V_ang, iters, converged, history, nr_timings = newton_raphson(
                Ybus, on_types, P_on, Q_on, V_mag[on], V_ang[on],
                tol=settings.tol_pu, max_iter=settings.max_iter)
            q_run = QLimitResult(on_types, [""] * len(on), [], [1] * len(history), True)
    except np.linalg.LinAlgError:
        result.error("The Jacobian is singular at the starting voltages, so Newton-Raphson can't start. "
                     "Check the impedances of the lines and transformers.")
        result.timings_s["total"] = perf_counter() - t_start
        return result
    result.timings_s["solve"] = perf_counter() - t
    # the parts of "solve", summed over all iterations: NR mismatch, NR Jacobian, NR linear solve
    result.timings_s.update(nr_timings)

    result.converged = bool(converged)
    result.iterations = int(iters)
    result.mismatch_history = [float(m) for m in history]
    result.max_mismatch_pu = result.mismatch_history[-1]
    result.n_solves = q_run.solve_of[-1]
    result.history_solve = q_run.solve_of
    result.q_limit = [""] * len(bus_type)
    for k, kind, limit in zip(on, q_run.bus_type, q_run.at_limit):
        result.bus_types[k] = kind
        result.q_limit[k] = limit
    result.vm_pu = np.full(len(bus_type), np.nan)       # NaN stays at the buses that were not solved
    result.va_deg = np.full(len(bus_type), np.nan)
    result.vm_pu[on] = V_mag
    result.va_deg[on] = np.rad2deg(V_ang)

    # 5. Losses (only meaningful for a converged solution)
    if result.converged:
        t = perf_counter()
        result.p_loss_mw, result.q_loss_mvar = total_losses(
            Y_branch, V_mag, V_ang, result.base_mva)
        result.timings_s["losses"] = perf_counter() - t
        t = perf_counter()
        flows = branch_flows(tables, idx, branches, result.vm_pu, np.deg2rad(result.va_deg))
        result.timings_s["flows"] = perf_counter() - t

    result.timings_s["total"] = perf_counter() - t_start

    if result.converged:
        solves = f", {plural(result.n_solves, 'solve')}" if result.n_solves > 1 else ""
        result.info(f"Newton-Raphson converged in {plural(result.iterations, 'iteration')}{solves} "
                    f"(max mismatch {result.max_mismatch_pu:.2e} pu, "
                    f"{result.total_time_s * 1000:.0f} ms).")
    else:
        # With Q limits only the last solve matters here: the ones before it converged.
        history = [m for m, solve in zip(result.mismatch_history, result.history_solve)
                   if solve == result.n_solves]
        iterations = len(history) - 1
        first, last = history[0], history[-1]
        stopped_early = iterations < settings.max_iter
        if stopped_early or not np.isfinite(last) or last > first:
            text = (f"Newton-Raphson diverged after {plural(iterations, 'iteration')} "
                    f"(max mismatch {first:.2e} pu at the start, {last:.2e} pu at the end). "
                    f"The case may have no solution, e.g. too much load, or wrong data.")
        else:
            text = (f"Newton-Raphson did not converge in {plural(iterations, 'iteration')}: "
                    f"the max mismatch went down from {first:.2e} to {last:.2e} pu, but not below "
                    f"the tolerance. More iterations may help.")

        # Where the mismatch is largest, as a hint to the cause. The solver returns the
        # voltages of the iteration that came closest to a solution.
        best = int(np.nanargmin(history))
        Q_used = np.where([limit == "max" for limit in q_run.at_limit], Q_max, Q_on)
        Q_used = np.where([limit == "min" for limit in q_run.at_limit], Q_min, Q_used)
        k, kind, dS = largest_mismatch(Ybus, q_run.bus_type, P_on, Q_used, V_mag, V_ang)
        unit = "MW" if kind == "P" else "MVAr"
        text += (f" Closest to a solution at iteration {best}: largest mismatch at "
                 f"{result.bus_names[on[k]]}, Δ{kind} = {dS * result.base_mva:.1f} {unit}.")
        if result.n_solves > 1:
            text += (f" This was solve {result.n_solves}, after {plural(sum(1 for q in result.q_limit if q), 'bus')} "
                     f"reached a Q limit. Without the limits the case converges, so the generators may not "
                     f"have enough reactive power for this load.")
        result.error(text)
        return result

    result.solved_network = {"Ybus": Ybus, "bus_type": q_run.bus_type,
                             "bus_names": [result.bus_names[k] for k in on],
                             "V_mag": V_mag, "V_ang": V_ang, "base_mva": result.base_mva}

    # 6. Generator output and Q limits
    source_output(tables, idx, on, Ybus, V_mag, V_ang, P_load, Q_load, result)
    report_q_limits(q_run, on, Q_min, Q_max, Q_load[on], result, settings)

    # 7. Branch flows and loading
    result.branch_flows = flows
    check_loading(result)

    # 8. Voltage limits
    result.vmin_pu, result.vmax_pu = voltage_limits(tables, result.bus_names, settings, result)
    check_voltage_limits(result)
    return result


def voltage_sensitivities(result):
    """Sensitivities of the voltages to P and Q injections, for a converged result.
    Kept out of run_power_flow so that a run does not take longer. See sensitivity.py."""
    return sensitivities(**result.solved_network)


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
              f"{over} over / {under} under, {r.count_overloads()} overloaded | {stages}")
        for m in r.messages:
            print(f"   [{m.level}] {m.text}")
