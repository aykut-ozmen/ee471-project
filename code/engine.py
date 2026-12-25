"""The one call between the power flow engine and the user interface.

    result = run_power_flow(tables, settings)

`tables` is the case as read by case_io.load_case (one DataFrame per table).
`settings` says when the Newton-Raphson iterations stop.
`result` holds everything the user interface shows, including a list of
messages. The engine decides what the messages say; the user interface only
displays them.

This file only calls the functions in checks.py, topology.py, network.py,
solver.py and results.py, times them and packs their outputs. The studies that go further
(sensitivity.py, contingency.py, load_sweep.py, compare.py) start from its results.
"""

import math
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
import pandas as pd

from checks import check_case, name_list
from network import (branch_admittances, bus_data, bus_index, bus_loads, build_ybus, q_limits,
                     start_angles)
from solver import (ZERO_VOLTAGE, QLimitResult, largest_mismatch, newton_raphson, newton_raphson_q_limits,
                    power_injections)
from results import branch_flows, total_losses
from stability import on_lower_branch
from topology import assign_bus_types, buses_in_service, find_islands, service_flags


DEFAULT_VMIN_PU = 0.95   # voltage limits for buses that have none in the case file
DEFAULT_VMAX_PU = 1.05
MAX_LOADING_PERCENT = 100.0   # a line or transformer above this is overloaded
LIMIT_MARGIN_PU = 1e-6   # a bus exactly at its limit (within rounding) is not a violation
LIMIT_MARGIN_MW = 1e-3   # the same for the P of the slack
LOW_VOLTAGE_PU = 0.5     # a solution with |V| below this, or with more than 90 degrees across a
MAX_ANGLE_DEG = 90.0     # branch, is probably not the normal operating point (see check_plausible)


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
    # P and Q of every load, and P of every generator, are multiplied by these.
    load_scale: float = 1.0
    gen_scale: float = 1.0
    # Every external grid of an island is a slack (otherwise the first one; the others are PQ).
    all_grids_slack: bool = False
    # A line with one end at a bus out of service stays connected at its other end (open at the
    # dead end), instead of going out with the bus. Settings → Network model. A transformer
    # always goes out with either of its buses.
    open_ended_branches: bool = True


@dataclass
class Message:
    """One line in the messages panel."""
    level: str                  # "info", "warning" or "error"
    text: str


@dataclass
class SolvedNetwork:
    """The network behind a converged result, for the studies that go on from it (sensitivities,
    N-1 sweep, closeness to collapse). Only the buses that were solved, all in pu and rad."""
    tables: dict             # the case, with the loads and generators already scaled
    settings: Settings
    idx: dict                # bus name -> bus number, for all the buses
    on: list                 # bus numbers of the solved buses; the arrays below are in this order
    branches: list           # network.Branch of every line and transformer that conducts
    Ybus: object
    Y_branch: object
    start_types: list        # bus types before the Q limits were looked at
    bus_type: list           # bus types at the end (a PV bus at a Q limit is "pq")
    at_limit: list           # "max", "min" or ""
    P_spec: np.ndarray
    Q_spec: np.ndarray
    Q_min: np.ndarray
    Q_max: np.ndarray
    V_set: np.ndarray        # start voltages: the set-points of the PV and slack buses, else 1
    V_mag: np.ndarray        # the solution
    V_ang: np.ndarray
    V_ang0: np.ndarray = None    # the flat-start angles (slack angle minus the phase shifts on the way)


@dataclass
class PowerFlowResult:
    """Everything one power flow run produces."""
    case_name: str = ""
    base_mva: float = math.nan
    settings: Settings = None                              # the settings of this run

    # convergence
    converged: bool = False
    failure: str = ""                                      # in a few words, why Newton-Raphson did not converge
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
    q_settled: bool = True                                 # False: buses kept switching between PV and PQ
    # every slack whose P is outside the limits of its sources: (bus, P, "above" or "below", the limit), in MW
    slack_p_outside: list = field(default_factory=list)

    # totals
    p_loss_mw: float = math.nan
    q_loss_mvar: float = math.nan
    p_load_mw: float = math.nan                            # the loads that are supplied, after scaling
    q_load_mvar: float = math.nan
    load_scale: float = 1.0
    gen_scale: float = 1.0

    # Reactive power reserve: what the generators that hold a voltage can still add, the sum of
    # Qmax - Q. The slack is left out, because it is never limited. See q_reserve.
    q_reserve_mvar: float = math.nan
    q_capacity_mvar: float = math.nan                      # sum of the Qmax of the same generators
    n_reserve_buses: int = 0                               # number of buses in the two sums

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

    # the network the results belong to (only for a converged run)
    network: SolvedNetwork = None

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
        result.warning("The Q limits did not settle: some buses kept switching between PV and PQ. There may be no "
                       "operating point with these limits and this load.")
    slack = outside(("slack",))
    if slack:
        result.warning(f"The slack is outside its Q limits: {name_list([describe(a) for a in slack])}. "
                       f"The slack has to balance the network, so it is not limited.")


def source_p_limits(tables, idx, k):
    """(lowest, highest) P in MW that the external grids and generators in service at bus k can supply
    together. NaN where one of them has no limit in the case; None if there is no source at the bus."""
    low, high, found = 0.0, 0.0, False
    for table in ("ExternalGrid", "Generator"):
        df = tables[table]
        here = service_flags(df) & np.array([idx[bus] == k for bus in df["node"]], dtype=bool)
        if not here.any():
            continue
        found = True
        # skipna=False: one source without a limit leaves the whole bus without one
        limits = [pd.to_numeric(df[column][here], errors="coerce").sum(skipna=False) if column in df.columns else np.nan
                  for column in ("min_p_mw", "max_p_mw")]
        low, high = low + limits[0], high + limits[1]
    return (float(low), float(high)) if found else None


def outside_p_limits(bus, p, limits):
    """(bus, p, "above" or "below", the limit passed) if p is outside limits = (lowest, highest), all in
    MW; None if it is inside, or if there is no limit (NaN, or limits None)."""
    if limits is None:
        return None
    low, high = limits
    if p > high + LIMIT_MARGIN_MW:               # never true if the limit is NaN
        return bus, p, "above", high
    if p < low - LIMIT_MARGIN_MW:
        return bus, p, "below", low
    return None


def check_slack_p(tables, idx, result):
    """Warn when a slack has to supply more P than the sources at its bus can, or less than they must.

    The slack balances the network, so its P is a result of the run. The P of every other source is
    an input, and checks.py compares that with its limits.
    """
    for k, kind in enumerate(result.bus_types):
        if kind != "slack":
            continue
        # no limits at a bus set to slack without a source
        found = outside_p_limits(result.bus_names[k], float(result.p_gen_mw[k]), source_p_limits(tables, idx, k))
        if found is None:
            continue
        result.slack_p_outside.append(found)
        bus, p, side, limit = found
        advice = "raise the P of other generators, or lower the load" if side == "above" else "lower the P of other generators"
        result.warning(f"The slack at {bus} supplies {p:.1f} MW, {side} its limit of {limit:g} MW "
                       f"({'max_p_mw' if side == 'above' else 'min_p_mw'}). It can't run like this: {advice}.")


def q_reserve(on, start_types, Q_max, Q_load, result):
    """Reactive power reserve of the buses that started as PV, see PowerFlowResult.q_reserve_mvar.
    A generator beyond its Qmax (the limits are not enforced) counts as zero."""
    held = [a for a, kind in enumerate(start_types) if kind == "pv" and np.isfinite(Q_max[a])]
    q_max = (Q_max[held] + Q_load[held]) * result.base_mva
    q_gen = result.q_gen_mvar[[on[a] for a in held]]
    result.n_reserve_buses = len(held)
    result.q_capacity_mvar = float(q_max.sum())
    result.q_reserve_mvar = float(np.maximum(q_max - q_gen, 0.0).sum())


def check_plausible(branches, result):
    """Warn if the solution is probably not the normal operating point.

    The power flow equations have more than one solution. The normal one has voltages near 1 pu
    and small angles across the branches, and a Jacobian whose determinant has the same sign as
    at the flat start (usually positive).
    Newton-Raphson can also end at another one, where the network can't be operated.
    """
    low = [k for k, v in enumerate(result.vm_pu) if v < LOW_VOLTAGE_PU]
    i = np.array([br.i for br in branches], dtype=int)
    j = np.array([br.j for br in branches], dtype=int)
    shift = np.rad2deg([br.shift for br in branches])
    across = (result.va_deg[i] - result.va_deg[j] - shift + 180) % 360 - 180      # within -180 ... 180
    wide = np.flatnonzero(np.abs(across) > MAX_ANGLE_DEG)            # NaN (not energised) is never wide
    reasons = []
    if low:
        reasons.append(f"|V| is below {LOW_VOLTAGE_PU} pu at {name_list([result.bus_names[k] for k in low])}")
    if len(wide):
        pairs = [f"{result.bus_names[i[b]]} – {result.bus_names[j[b]]}" for b in wide]
        reasons.append(f"the angle across {name_list(pairs)} is more than {MAX_ANGLE_DEG:g}°")
    if on_lower_branch(result.network):
        reasons.append("it is on the lower part of the PV curve (the determinant of the Jacobian has the "
                       "other sign than at the flat start)")
    if reasons:
        result.warning(f"This solution is probably not the normal operating point: {', and '.join(reasons)}. "
                       f"The equations have more than one solution, and Newton-Raphson can end at the wrong one.")


def open_branch_note(tables, idx, branches, open_ends, result):
    """Say what happens to the lines and transformers that end at a bus out of service."""
    bus_on = buses_in_service(tables, idx)
    names = list(tables["Node"]["name"])
    dead = {"Line": {}, "Transformer": {}}       # dead bus -> branches that end there
    for table, a, b in [("Line", "from_node", "to_node"), ("Transformer", "hv_node", "lv_node")]:
        df = tables[table]
        for name, from_bus, to_bus, on in zip(df["name"], df[a], df[b], service_flags(df)):
            i, j = idx[from_bus], idx[to_bus]
            if on and bus_on[i] != bus_on[j]:
                dead[table].setdefault(names[j] if bus_on[i] else names[i], []).append(name)
    lines = "; ".join(f"{name_list(found)} at {bus}" for bus, found in dead["Line"].items())
    if lines and open_ends:
        result.info(f"Lines open at a bus out of service, still connected at the other end: {lines}. Their "
                    f"charging still loads the live end. Settings → Network model changes this.")
    elif lines:
        result.info(f"Lines out of service with their bus: {lines}. Settings → Network model can keep them "
                    f"connected at the live end instead.")
    transformers = "; ".join(f"{name_list(found)} at {bus}" for bus, found in dead["Transformer"].items())
    if transformers:
        result.info(f"Transformers out of service with their bus: {transformers}.")


def scaled_case(tables, settings, result):
    """The case with its loads and generators multiplied by the scales in the settings.
    The tables themselves are not changed."""
    result.load_scale, result.gen_scale = settings.load_scale, settings.gen_scale
    if settings.load_scale == 1 and settings.gen_scale == 1:
        return tables
    load, gen = tables["Load"].copy(), tables["Generator"].copy()
    load["p_mw"] = load["p_mw"] * settings.load_scale
    load["q_mvar"] = load["q_mvar"] * settings.load_scale
    gen["p_mw"] = gen["p_mw"] * settings.gen_scale
    result.info(f"Scaled for this run: loads × {settings.load_scale:g}, generator P × {settings.gen_scale:g}. "
                f"The case itself is not changed.")
    if settings.gen_scale > 1 and "max_p_mw" in gen.columns:
        above = service_flags(gen) & (gen["p_mw"] > gen["max_p_mw"]).to_numpy(dtype=bool) \
                & ~(tables["Generator"]["p_mw"] > gen["max_p_mw"]).to_numpy(dtype=bool)
        if above.any():
            texts = [f"{g.name} ({g.p_mw:.1f} > {g.max_p_mw:g} MW)" for g in gen[above].itertuples()]
            result.warning(f"At this scale {plural(len(texts), 'generator')} would be above max_p_mw: {name_list(texts)}.")
    return {**tables, "Load": load, "Generator": gen}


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


def starting_point(start, islands, bus_type, V_mag, V_ang):
    """Starting voltages and Q limits taken from an earlier result of the same network.

    |V| is taken over only at the PQ buses and the angle everywhere except at the slack, because
    the set-points belong to this run. Also says which PV buses were at a Q limit there.
    An island whose slack was not the slack before keeps its flat start: the old angles belong
    to another reference.
    """
    V_mag, V_ang = V_mag.copy(), V_ang.copy()
    solved = np.isfinite(start.vm_pu)
    for island in islands:
        slacks = [k for k in island.buses if bus_type[k] == "slack"]
        if any(start.bus_types[k] != "slack" or abs(start.va_deg[k] - np.rad2deg(V_ang[k])) > 1e-6 for k in slacks):
            solved[island.buses] = False
    pq = np.array([kind == "pq" for kind in bus_type])
    free = np.array([kind in ("pq", "pv") for kind in bus_type])
    V_mag[pq & solved] = start.vm_pu[pq & solved]
    V_ang[free & solved] = np.deg2rad(start.va_deg[free & solved])
    at_limit = [limit if kind == "pv" and s else "" for kind, limit, s in zip(bus_type, start.q_limit, solved)]
    for k, limit in enumerate(at_limit):
        if limit:
            V_mag[k] = start.vm_pu[k]
    return V_mag, V_ang, at_limit


def run_power_flow(tables, settings=None, start=None):
    """Solve the case in `tables` with `settings` and return a PowerFlowResult.

    start: an earlier converged result of a case with the same buses. The iterations then start
    from its voltages instead of the flat start, which helps close to the largest possible load.

    Problems the user can fix (no slack bus, no convergence, ...) are returned
    as error or warning messages. Programming errors are raised as exceptions.
    """
    if settings is None:
        settings = Settings()

    result = PowerFlowResult(settings=settings)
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
    if not all(np.isfinite(s) and s >= 0 for s in (settings.load_scale, settings.gen_scale)):
        result.error(f"The load and generator scales must be zero or positive numbers "
                     f"(loads × {settings.load_scale:g}, generator P × {settings.gen_scale:g}).")
        result.timings_s["total"] = perf_counter() - t_start
        return result
    tables = scaled_case(tables, settings, result)

    # 1. Topology: which buses are connected, and the type of each bus
    t = perf_counter()
    idx = bus_index(tables)
    result.bus_names = list(idx.keys())
    result.in_service = buses_in_service(tables, idx)
    islands = find_islands(tables, idx)
    bus_type, notes = assign_bus_types(tables, idx, islands, settings.auto_slack, settings.all_grids_slack)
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
    branches = branch_admittances(tables, idx, settings.open_ended_branches)
    Ybus, Y_branch = build_ybus(tables, idx, branches)
    open_branch_note(tables, idx, branches, settings.open_ended_branches, result)
    result.timings_s["Ybus"] = perf_counter() - t

    # 3. Specified injections and starting voltages
    t = perf_counter()
    P_load, Q_load = bus_loads(tables, idx)
    bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx, bus_type, (P_load, Q_load))
    V_ang = start_angles(branches, bus_type, V_ang)
    V_ang0 = V_ang.copy()                    # the flat start, for telling the two branches of the PV curve apart
    V_set, at_limit = V_mag, None
    if start is not None and start.converged and start.bus_names == result.bus_names:
        V_mag, V_ang, at_limit = starting_point(start, islands, bus_type, V_mag, V_ang)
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
                tol=settings.tol_pu, max_iter=settings.max_iter, V_set=V_set[on],
                at_limit=None if at_limit is None else [at_limit[k] for k in on])
        else:
            V_mag = np.where([kind == "pv" for kind in bus_type], V_set, V_mag)   # no limits: PV buses hold |V|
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
    result.q_settled = q_run.settled
    result.q_limit = [""] * len(bus_type)
    for k, kind, limit in zip(on, q_run.bus_type, q_run.at_limit):
        result.bus_types[k] = kind
        result.q_limit[k] = limit
    # |V| >= 0 and angles within -180 ... 180 degrees, whatever values the iterations ended with
    V_mag, V_ang = np.abs(V_mag), np.angle(V_mag * np.exp(1j * V_ang))
    result.vm_pu = np.full(len(bus_type), np.nan)       # NaN stays at the buses that were not solved
    result.va_deg = np.full(len(bus_type), np.nan)
    result.vm_pu[on] = V_mag
    result.va_deg[on] = np.rad2deg(V_ang)

    zero = [result.bus_names[k] for k in on if result.vm_pu[k] < ZERO_VOLTAGE]
    if result.converged and zero:
        result.converged = False
        result.timings_s["total"] = perf_counter() - t_start
        result.error(f"Newton-Raphson ended at a solution with |V| = 0 at {name_list(zero)}. It satisfies the equations, "
                     f"but no network can run like that. The case may have no real solution, e.g. too much load, "
                     f"or wrong data.")
        return result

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
            how = "Diverged"
        else:
            text = (f"Newton-Raphson did not converge in {plural(iterations, 'iteration')}: "
                    f"the max mismatch went down from {first:.2e} to {last:.2e} pu, but not below "
                    f"the tolerance. More iterations may help.")
            how = "Tolerance not reached"

        # Where the mismatch is largest, as a hint to the cause. The solver returns the
        # voltages of the iteration that came closest to a solution.
        best = int(np.nanargmin(history)) if np.isfinite(history).any() else 0
        Q_used = np.where([limit == "max" for limit in q_run.at_limit], Q_max, Q_on)
        Q_used = np.where([limit == "min" for limit in q_run.at_limit], Q_min, Q_used)
        k, kind, dS = largest_mismatch(Ybus, q_run.bus_type, P_on, Q_used, V_mag, V_ang)
        unit = "MW" if kind == "P" else "MVAr"
        text += (f" Closest to a solution at iteration {best}: largest mismatch at "
                 f"{result.bus_names[on[k]]}, Δ{kind} = {dS * result.base_mva:.1f} {unit}.")
        result.failure = (f"{how} after {plural(iterations, 'iteration')}; largest mismatch at {result.bus_names[on[k]]}, "
                          f"Δ{kind} = {dS * result.base_mva:.1f} {unit}")
        if result.n_solves > 1:
            text += (f" This was solve {result.n_solves}, after {plural(sum(1 for q in result.q_limit if q), 'bus')} "
                     f"reached a Q limit. Without the limits the case converges, so the generators may not "
                     f"have enough reactive power for this load.")
        result.error(text)
        return result

    result.network = SolvedNetwork(
        tables=tables, settings=settings, idx=idx, on=on, branches=branches, Ybus=Ybus, Y_branch=Y_branch,
        start_types=on_types, bus_type=q_run.bus_type, at_limit=q_run.at_limit, P_spec=P_on, Q_spec=Q_on,
        Q_min=Q_min, Q_max=Q_max, V_set=V_set[on], V_mag=V_mag, V_ang=V_ang, V_ang0=V_ang0[on])

    # 6. Generator output and Q limits
    result.p_load_mw = float(P_load[on].sum() * result.base_mva)
    result.q_load_mvar = float(Q_load[on].sum() * result.base_mva)
    source_output(tables, idx, on, Ybus, V_mag, V_ang, P_load, Q_load, result)
    report_q_limits(q_run, on, Q_min, Q_max, Q_load[on], result, settings)
    check_slack_p(tables, idx, result)
    q_reserve(on, on_types, Q_max, Q_load[on], result)
    check_plausible(branches, result)

    # 7. Branch flows and loading
    result.branch_flows = flows
    check_loading(result)

    # 8. Voltage limits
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
              f"{over} over / {under} under, {r.count_overloads()} overloaded | {stages}")
        for m in r.messages:
            print(f"   [{m.level}] {m.text}")
