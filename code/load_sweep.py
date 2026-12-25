"""Load sweep: raise the load in steps until there is no solution left (PV curves).

    s = run_sweep(tables, settings, start=1.0, stop=3.0, step=0.1)
    s.points         one SweepPoint per load scale that converged, in order
    s.scale_max      the largest load scale with a solution
    s.slack_limit    where the slack reaches its P limit, and s.gen_limit: where the first generators do
    s.table()        all the points as a DataFrame

Every run starts from the solution of the one before, and the steps get smaller near the
largest load. Stepping can't go past it, so the lower part of the PV curve isn't found.

The sweep goes on when a P limit is passed: the equations still have a solution there, but the
network can't run like that. So the two load scales are reported next to the largest load.
"""

from dataclasses import dataclass, field, replace
from time import perf_counter

import numpy as np
import pandas as pd

from checks import name_list
from engine import Message, PowerFlowResult, plural, run_power_flow
from stability import voltage_stability
from topology import service_flags

RESOLUTION = 0.001       # the largest load scale is found to within this
RESERVE_USED_UP = 0.01   # with less than this part of all Qmax left, the reserve counts as used up
PAST_P_LIMIT = "Past a P limit this dispatch isn't possible, although the equations still have a solution."
SMOOTH_NOSE = 0.25       # at a smooth nose sigma_min is below this part of its starting value


@dataclass
class Snapshot:
    """A solution, kept so that a later run can start from it (see engine.starting_point)."""
    bus_names: list
    vm_pu: np.ndarray
    va_deg: np.ndarray
    bus_types: list
    q_limit: list
    converged: bool = True

    @classmethod
    def of(cls, result):
        return cls(result.bus_names, result.vm_pu, result.va_deg, list(result.bus_types), list(result.q_limit))


@dataclass(eq=False)            # results are told apart by identity: their arrays can't be compared with ==
class SweepPoint:
    """One solved load scale."""
    scale: float
    p_load_mw: float
    vm_pu: np.ndarray            # |V| of every bus, in the order of the Node table
    at_limit: list               # names of the PV buses at a Q limit
    q_reserve_mvar: float
    sigma_min: float
    critical: list               # [(bus, weight)], see stability.py
    p_loss_mw: float
    iterations: int
    snapshot: Snapshot = field(default=None, repr=False)
    slack_p_mw: float = np.nan                             # what the slack supplies (all of them together)
    slack_outside: list = field(default_factory=list)      # PowerFlowResult.slack_p_outside


@dataclass(eq=False)
class SweepResult:
    case_name: str = ""
    label: str = ""                          # what was changed for this sweep, e.g. "Line 3 out"
    bus_names: list = field(default_factory=list)
    points: list = field(default_factory=list)
    q_capacity_mvar: float = np.nan          # sum of Qmax behind the reserve
    scale_max: float = np.nan                # the largest scale that converged
    scale_failed: float = np.nan             # the smallest scale that did not; NaN if the sweep never failed
    ended_at_limit: list = field(default_factory=list)   # generators that reach a Q limit just past scale_max
    q_limits_enforced: bool = False
    # Where a P limit is reached, as the largest load scale (rounded down to 0.001) that keeps to it.
    # None if it isn't reached. A scale below `start`: outside the limit from the first point on.
    slack_limit: tuple = None                # (load scale, bus, "above" or "below", the limit in MW)
    gen_limit: tuple = None                  # (load scale, [names of the generators])
    stopped: bool = False
    time_s: float = 0.0
    messages: list = field(default_factory=list)
    last: PowerFlowResult = None             # the result at scale_max
    first: PowerFlowResult = None            # the result at the first scale
    start: float = np.nan                    # the settings of the sweep
    stop: float = np.nan
    step: float = np.nan
    scale_generators: bool = True

    def array(self, name):
        return np.array([getattr(p, name) for p in self.points], dtype=float)

    def voltages(self):
        """|V| as a matrix: one row per point, one column per bus."""
        return np.array([p.vm_pu for p in self.points])

    def critical_bus(self):
        """The bus with the lowest |V| at the largest load."""
        return self.bus_names[int(np.nanargmin(self.points[-1].vm_pu))]

    def first_at_limit(self):
        """[(bus, the first scale at which its generators were at a Q limit)], in that order."""
        first = {}
        for p in self.points:
            for bus in p.at_limit:
                first.setdefault(bus, p.scale)
        return list(first.items())

    def table(self):
        """One row per point, with |V| of every bus, for a CSV file."""
        v = self.voltages()
        low = np.nanargmin(v, axis=1)
        table = pd.DataFrame({
            "load_scale": self.array("scale"), "p_load_mw": self.array("p_load_mw"),
            "iterations": [p.iterations for p in self.points], "sigma_min": self.array("sigma_min"),
            "q_reserve_mvar": self.array("q_reserve_mvar"), "p_loss_mw": self.array("p_loss_mw"),
            "slack_p_mw": self.array("slack_p_mw"),
            "slack_limit": ["; ".join(f"{side} {limit:g} MW at {bus}" for bus, _, side, limit in p.slack_outside)
                            for p in self.points],
            "vm_min_pu": np.nanmin(v, axis=1), "vm_min_bus": [self.bus_names[k] for k in low],
            "buses_at_q_limit": ["; ".join(p.at_limit) for p in self.points],
            "critical_buses": ["; ".join(f"{bus} ({w:.2f})" for bus, w in p.critical) for p in self.points]})
        return pd.concat([table, pd.DataFrame(v, columns=[f"V {name}" for name in self.bus_names])], axis=1)


def grid(start, stop, step):
    """The load scales a sweep tries before it looks for the largest load: start, start + step, ...
    and stop."""
    n_steps = int(np.floor((stop - start) / step + 1e-9)) + 1
    scales = [start + k * step for k in range(n_steps)]
    if scales[-1] < stop - 1e-9:
        scales.append(stop)
    return scales


def run_sweep(tables, settings, start=1.0, stop=3.0, step=0.1, scale_generators=True, progress=None, label=""):
    """Solve the case at start, start + step, ... up to stop, or until there is no solution.

    The scales are relative to the case as it is; the ones in the settings are not used.
    After the first failure the step is halved again and again between the last solution and the
    failure, until the largest load scale is known to within RESOLUTION.
    progress(done, total) may return False to stop the sweep.
    """
    t_start = perf_counter()
    sweep = SweepResult(label=label, start=start, stop=stop, step=step, scale_generators=scale_generators)
    previous = None

    def at(scale):
        return replace(settings, load_scale=scale, gen_scale=scale if scale_generators else 1.0)

    def solve(scale):
        """(result, stability, ok). ok: a solution at which the network can be operated. That means
        converged, on the upper part of the PV curve, and with Q limits that settled."""
        wanted = at(scale)
        failed = None
        for warm in ([previous, None] if previous is not None else [None]):
            result = run_power_flow(tables, wanted, start=warm)
            if result.converged:
                stability = voltage_stability(result)
                if result.q_settled and (stability is None or stability.normal_branch):
                    return result, stability, True
            failed = failed or result             # the one that started from the last solution
        return failed, None, False

    def add(scale, result, stability):
        nonlocal previous
        previous = result
        if sweep.first is None:
            sweep.first = result
        sweep.points.append(SweepPoint(
            scale=scale, p_load_mw=result.p_load_mw, vm_pu=result.vm_pu,
            at_limit=[bus for bus, limit in zip(result.bus_names, result.q_limit) if limit],
            q_reserve_mvar=result.q_reserve_mvar, sigma_min=np.nan if stability is None else stability.sigma_min,
            critical=[] if stability is None else stability.critical, p_loss_mw=result.p_loss_mw,
            iterations=result.iterations, snapshot=Snapshot.of(result),
            slack_p_mw=float(sum(p for p, kind in zip(result.p_gen_mw, result.bus_types) if kind == "slack")),
            slack_outside=result.slack_p_outside))

    scales = grid(start, stop, step)

    failed = None
    for k, scale in enumerate(scales):
        result, stability, ok = solve(scale)
        if not ok:
            failed = result
            break
        add(scale, result, stability)
        if progress is not None and progress(k + 1, len(scales)) is False:
            sweep.stopped = True
            break

    if not sweep.points:
        why = " Try it without the Q limits." if settings.enforce_q_limits else ""
        sweep.messages = [m for m in failed.messages if m.level == "error"]
        sweep.messages.append(Message("error", f"The load sweep can't start: the case has no solution at load "
                                               f"scale {start:g}.{why}"))
        return sweep

    if failed is not None:
        low, high = sweep.points[-1].scale, scale
        while high - low > RESOLUTION * (1 + 1e-9):
            middle = (low + high) / 2
            result, stability, ok = solve(middle)
            if ok:
                add(middle, result, stability)
                low = middle
            else:
                high, failed = middle, result
            if progress is not None and progress(len(scales), len(scales)) is False:
                sweep.stopped = True
                break
        sweep.scale_failed = high
        # Which generators reached a limit in the run that failed, but not in the last solution?
        sweep.ended_at_limit = [bus for bus, limit in zip(failed.bus_names, failed.q_limit)
                                if limit and bus not in sweep.points[-1].at_limit]

    sweep.case_name = previous.case_name
    sweep.bus_names = previous.bus_names
    sweep.q_capacity_mvar = previous.q_capacity_mvar
    sweep.scale_max = sweep.points[-1].scale
    sweep.last = previous
    sweep.q_limits_enforced = settings.enforce_q_limits
    sweep.slack_limit = find_slack_limit(sweep, lambda scale, near: run_power_flow(tables, at(scale), start=near))
    sweep.gen_limit = find_generator_limit(sweep, tables) if scale_generators else None
    sweep.time_s = perf_counter() - t_start
    sweep.messages.append(summary_message(sweep))
    return sweep


def round_down(scale):
    """To 0.001, so that a load scale shown as within a limit really is."""
    return float(np.floor(scale * 1000 + 1e-6) / 1000)


def find_slack_limit(sweep, solve):
    """SweepResult.slack_limit. The step in which the slack passes its P limit is halved, as at the
    largest load, until the load scale is known to within RESOLUTION. solve(scale, start) runs the case."""
    k = next((k for k, point in enumerate(sweep.points) if point.slack_outside), None)
    if k is None:
        return None
    bus, _, side, limit = sweep.points[k].slack_outside[0]
    if k == 0:                                           # from the start: no load scale keeps to it
        return -np.inf, bus, side, limit
    low, high, near = sweep.points[k - 1].scale, sweep.points[k].scale, sweep.points[k - 1].snapshot
    while high - low > RESOLUTION * (1 + 1e-9):
        middle = (low + high) / 2
        result = solve(middle, near)
        if not result.converged:                         # both ends have a solution, so this isn't expected
            break
        if result.slack_p_outside:
            high, (bus, _, side, limit) = middle, result.slack_p_outside[0]
        else:
            low = middle
    return round_down(low), bus, side, limit


def find_generator_limit(sweep, tables):
    """SweepResult.gen_limit: P of the generators grows with the load, so each one reaches its limit at
    limit / P. A generator at the slack bus is not counted, because the slack is checked as a whole."""
    kind = dict(zip(sweep.first.bus_names, sweep.first.bus_types))
    reached = {}
    for g, on in zip(tables["Generator"].itertuples(), service_flags(tables["Generator"])):
        if on and g.p_mw != 0 and kind[g.node] not in ("slack", "off"):
            limit = getattr(g, "max_p_mw" if g.p_mw > 0 else "min_p_mw", np.nan)
            reached[g.name] = limit / g.p_mw
    first = min((scale for scale in reached.values() if np.isfinite(scale)), default=np.inf)
    if first >= sweep.scale_max:
        return None
    return round_down(first), [name for name, scale in reached.items() if scale <= first + 1e-9]


def p_limit_text(sweep):
    """What the sweep says about P limits, e.g. "the slack at Bus 1 reaches its limit of 332.4 MW at loads
    × 1.386; Gen 3 reaches its P limit at loads × 1.222". Empty if none is reached."""
    parts = []
    if sweep.slack_limit is not None:
        scale, bus, side, limit = sweep.slack_limit
        parts.append((scale, f"the slack at {bus} reaches its limit of {limit:g} MW at loads × {scale:.3f}" if scale >= sweep.start
                      else f"the slack at {bus} is {side} its limit of {limit:g} MW already at loads × {sweep.start:g}"))
    if sweep.gen_limit is not None:
        scale, names = sweep.gen_limit
        many = len(names) > 1
        parts.append((scale, f"{name_list(names)} {'reach their P limits' if many else 'reaches its P limit'} at loads × {scale:.3f}"
                      if scale >= sweep.start else
                      f"{name_list(names)} {'are outside their P limits' if many else 'is outside its P limit'} "
                      f"already at loads × {sweep.start:g}"))
    return "; ".join(text for _, text in sorted(parts))


def collapse_outlook(sweep):
    """At every point of a sweep, where the collapse would be expected from what is known so far.

    Two straight lines, each through the last two points:
    - the reactive power reserve, down to zero: the generators then can't hold any voltage.
      It warns early, because it falls almost linearly with the load.
    - sigma_min squared, down to zero: the nose of the PV curve. It is accurate near the nose,
      where sigma_min falls like the square root of the distance, and far too optimistic before.

    While there is reserve left, the line that reaches zero first counts. So the estimate starts
    with the reserve. It switches to sigma_min once the reserve is used up, or earlier if one area
    runs short while generators elsewhere still have reserve.

    Returns a DataFrame with one row per point: scale, reserve_line, sigma_line, expected, and
    basis ("reserve", "sigma" or "").
    """
    scale, reserve, sigma = (sweep.array(name) for name in ("scale", "q_reserve_mvar", "sigma_min"))
    rows = [{"scale": scale[0], "reserve_line": np.nan, "sigma_line": np.nan, "expected": np.nan, "basis": ""}]
    for k in range(1, len(scale)):
        step = scale[k] - scale[k - 1]
        reserve_line = sigma_line = np.nan
        if sweep.q_limits_enforced and reserve[k] > RESERVE_USED_UP * sweep.q_capacity_mvar:
            slope = (reserve[k] - reserve[k - 1]) / step
            reserve_line = scale[k] - reserve[k] / slope if slope < 0 else np.nan
        slope = (sigma[k] ** 2 - sigma[k - 1] ** 2) / step
        sigma_line = scale[k] - sigma[k] ** 2 / slope if slope < 0 else np.nan
        expected, basis = np.nan, ""
        if np.isfinite(reserve_line) and not reserve_line > sigma_line:        # also if there is no sigma line
            expected, basis = reserve_line, "reserve"
        elif np.isfinite(sigma_line):
            expected, basis = sigma_line, "sigma"
        rows.append({"scale": scale[k], "reserve_line": reserve_line, "sigma_line": sigma_line,
                     "expected": expected, "basis": basis})
    return pd.DataFrame(rows)


def ended_by_limit(sweep):
    """True if the curve ends where a generator reaches its Q limit, instead of at a smooth nose
    (a limit-induced bifurcation): sigma_min is then still far from zero at the last solution."""
    return (np.isfinite(sweep.scale_failed) and bool(sweep.ended_at_limit)
            and sweep.points[-1].sigma_min > SMOOTH_NOSE * sweep.points[0].sigma_min)


def summary_message(sweep):
    last = sweep.points[-1]
    text = f"Load sweep: {plural(len(sweep.points), 'solution')} in {sweep.time_s:.1f} s. "
    limits = p_limit_text(sweep)
    level = "warning" if limits else "info"
    limits = f" P limits: {limits}. {PAST_P_LIMIT}" if limits else ""
    if not np.isfinite(sweep.scale_failed):
        why = "stopped" if sweep.stopped else "the end of the range"
        return Message(level, f"{text}Solved up to load scale {sweep.scale_max:g} ({last.p_load_mw:.1f} MW), {why}.{limits}")
    text += (f"The largest load scale with a solution is {sweep.scale_max:.3f} ({last.p_load_mw:.1f} MW). "
             f"Lowest |V| there: {np.nanmin(last.vm_pu):.4f} pu at {sweep.critical_bus()}.")
    if ended_by_limit(sweep):
        text += (f" The curve ends abruptly, because {name_list(sweep.ended_at_limit)} "
                 f"{'reaches its Q limit' if len(sweep.ended_at_limit) == 1 else 'reach their Q limits'} there.")
    return Message(level, text + limits)


if __name__ == "__main__":
    from pathlib import Path
    from case_io import add_optional_columns, empty_case, load_case
    from engine import Settings

    # 1. Two buses, E = 1 pu, X = 0.2 pu (Experiment 3, Task 1): the largest load is known exactly,
    #    Pmax = E^2 / (2 X) * cos(phi) / (1 + sin(phi)), with phi < 0 for a leading load.
    for pf, sign in [(1.0, 1), (0.9, 1), (0.95, -1)]:
        tables = empty_case("Two buses", 100.0, 50.0)
        tables["Node"] = pd.DataFrame({"id": [0, 1], "name": ["Bus 1", "Bus 2"], "base_kv": [100.0, 100.0],
                                       "node_type": ["b", "b"], "bus_type": ["slack", "pq"], "min_vm_pu": [0.95] * 2,
                                       "max_vm_pu": [1.05] * 2, "in_service": [True, True]})
        tables["ExternalGrid"] = pd.DataFrame({"id": [0], "node": ["Bus 1"], "vm_pu": [1.0], "va_degree": [0.0],
                                               "name": ["Grid"]})
        tan = sign * np.tan(np.arccos(pf))
        tables["Load"] = pd.DataFrame({"id": [0], "node": ["Bus 2"], "p_mw": [100.0], "q_mvar": [100.0 * tan],
                                       "name": ["Load"]})
        tables["Line"] = pd.DataFrame({"id": [0], "from_node": ["Bus 1"], "to_node": ["Bus 2"], "length_km": [1.0],
                                       "r_ohm_per_km": [0.0], "x_ohm_per_km": [20.0], "c_nf_per_km": [0.0],
                                       "g_us_per_km": [0.0], "max_i_ka": [10.0], "in_service": [True], "name": ["Line"]})
        add_optional_columns(tables)
        s = run_sweep(tables, Settings(max_iter=30), 1.0, 5.0, 0.25)
        sin = sign * np.sqrt(1 - pf ** 2)
        exact = 2.5 * pf / (1 + sin)
        print(f"power factor {pf} {'leading' if sign < 0 else 'lagging' if pf < 1 else ''}: largest load "
              f"{s.scale_max:.4f} pu (exact {exact:.4f}), |V| {s.points[-1].vm_pu[1]:.4f} pu "
              f"(exact {1 / np.sqrt(2 * (1 + sin)):.4f})")

    # 2. The course's cases
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        for enforce in (True, False):
            s = run_sweep(tables, Settings(enforce_q_limits=enforce), 1.0, 6.0, 0.1)
            print(f"{case}, {'with' if enforce else 'without'} Q limits: {s.messages[-1].text}")
