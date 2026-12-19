"""Largest load under each outage: the load sweep of load_sweep.py, repeated with every line or
transformer (or generator) out of service in turn.

    n = run_outage_limits(tables, settings, start=1.0, stop=3.0, step=0.1, kinds=("Line", "Transformer"))
    n.base           the load sweep without any outage
    n.table          one row per outage, the one with the lowest largest load first
    n.limit          the N-1 load limit: the smallest of them. Up to this load the network still has
                     a solution after any one of these outages.

For every outage the largest load is found as in a load sweep: up in steps, then halving the step
between the last solution and the first failure. Two things make it much faster than a full sweep
per outage:
- Most outages lower the largest load only a little. So the outage is first solved at the highest
  step of the base sweep that is not above the base case's largest load, starting from the base
  case's solution there. If that works, the steps below it are skipped. If it doesn't, the steps
  are taken from the start, as in a normal sweep.
- An outage that leaves every bus connected changes only four entries of Ybus, and the
  injections at every load scale follow from the base case (they change linearly with the scale).
  So Newton-Raphson runs directly, without building the case again. The outages that split the
  network or take a generator out are solved with run_power_flow.
Only whether a solution is on the upper part of the PV curve is checked (from the sign of det J),
not sigma_min: that keeps every solve cheap.
"""

from dataclasses import dataclass, field, replace
from time import perf_counter

import numpy as np
import pandas as pd
import scipy.sparse as sp

from checks import name_list
from contingency import n_groups, outage_case, outages_of
from engine import Message, plural, run_power_flow
from load_sweep import RESOLUTION, grid, run_sweep
from network import branch_ends, start_angles
from solver import ZERO_VOLTAGE, newton_raphson, newton_raphson_q_limits
from stability import lower_branch, on_lower_branch
from topology import is_on

# WECC's planning criterion TPL-001-WECC-CRT-4 (WR3, part 3.3) asks for a positive reactive power
# margin at 105 % of the forecasted peak load for P0–P1 events (no outage, or one). A solution at
# 105 % is the least that this needs, so that is what is checked here.
MIN_MARGIN = 0.05
LOAD_CUT, LOW_MARGIN, OK = "Load must be cut", "Margin under 5 %", "OK"
NO_SOLUTION = "No solution"              # not even without any load
BEYOND = "Beyond the range"              # still solved at the end of the sweep's range
LOAD_LOST = "Load cut off"               # buses with load lose their supply, at any load level


@dataclass(eq=False)
class OutageLimits:
    base: object = None                      # load_sweep.SweepResult without any outage
    table: pd.DataFrame = None
    details: list = field(default_factory=list)   # for every row of the table: {"table": ..., "row": ...}
    limit: float = np.nan                    # the smallest largest load scale of all outages
    limit_outage: str = ""                   # the outage that has it
    limit_row: int = -1                      # its row in the table; -1 if there is none
    n_outages: int = 0                       # how many there are; the table has fewer if it was stopped
    stopped: bool = False
    time_s: float = 0.0
    messages: list = field(default_factory=list)


@dataclass
class Point:
    """What is reported about one solution of an outage."""
    vm_pu: np.ndarray                        # |V| of every bus; NaN where not supplied
    at_limit: list                           # names of the buses at a Q limit
    p_load_mw: float


class Injections:
    """The specified injections and Q limits of the base case at any load scale, from two solved
    runs of it. With the generators scaled or not, all of them change linearly with the scale."""

    def __init__(self, first, second):
        a, b = first.network, second.network
        self.scale_a, self.scale_b = first.load_scale, second.load_scale
        self.ok = (self.scale_a != self.scale_b and list(a.on) == list(b.on) and a.start_types == b.start_types
                   and np.array_equal(a.V_set, b.V_set))
        self.pairs = [(a.P_spec, b.P_spec), (a.Q_spec, b.Q_spec), (a.Q_min, b.Q_min), (a.Q_max, b.Q_max),
                      (np.array([first.p_load_mw]), np.array([second.p_load_mw]))]

    def at(self, scale):
        """P_spec, Q_spec, Q_min, Q_max (pu, energised buses) and the total load (MW)."""
        t = (scale - self.scale_a) / (self.scale_b - self.scale_a)
        with np.errstate(invalid="ignore"):              # inf - inf where a bus has no Q limit
            values = [np.where(x == y, x, x + t * (y - x)) for x, y in self.pairs]
        return values[0], values[1], values[2], values[3], float(values[4][0])


class QuickOutage:
    """One branch out of a network that stays connected: Newton-Raphson on the base case's Ybus
    without the four stamps of the branch. A state to start from is (|V|, angle, at_limit) of the
    energised buses."""

    def __init__(self, base, injections, branch):
        net = self.net = base.network
        self.injections = injections
        self.names = base.bus_names
        position = {k: a for a, k in enumerate(net.on)}
        i, j = position[branch.i], position[branch.j]
        stamps = sp.csr_matrix(([branch.Yii, branch.Yij, branch.Yji, branch.Yjj], ([i, i, j, j], [i, j, i, j])),
                               shape=net.Ybus.shape)
        self.Ybus = (net.Ybus - stamps).tocsr()
        flat = np.zeros(len(net.idx))
        flat[net.on] = np.where(np.array(net.start_types) == "slack", net.V_ang, 0.0)
        kinds = ["off"] * len(net.idx)
        for k, kind in zip(net.on, net.start_types):
            kinds[k] = kind
        self.flat = (net.V_set, start_angles([br for br in net.branches if br is not branch], kinds, flat)[net.on], None)
        self.pv = np.array([kind == "pv" for kind in net.start_types])

    def from_snapshot(self, snapshot):
        on = self.net.on
        return (snapshot.vm_pu[on], np.deg2rad(snapshot.va_deg[on]), [snapshot.q_limit[k] for k in on])

    def solve(self, scale, warm, flat_too=True):
        net, settings = self.net, self.net.settings
        P, Q, Q_min, Q_max, p_load = self.injections.at(scale)
        failed = None
        for V_mag, V_ang, at_limit in ([warm] if warm is not None else []) + ([self.flat] if flat_too else []):
            try:
                if settings.enforce_q_limits:
                    V_mag, V_ang, _, converged, _, _, q_run = newton_raphson_q_limits(
                        self.Ybus, net.start_types, P, Q, Q_min, Q_max, V_mag, V_ang, settings.tol_pu,
                        settings.max_iter, V_set=net.V_set, at_limit=at_limit)
                    converged, types, limits = converged and q_run.settled, q_run.bus_type, q_run.at_limit
                else:
                    V_mag, V_ang, _, converged, *_ = newton_raphson(
                        self.Ybus, net.start_types, P, Q, np.where(self.pv, net.V_set, V_mag), V_ang,
                        settings.tol_pu, settings.max_iter)
                    types, limits = net.start_types, [""] * len(net.on)
            except np.linalg.LinAlgError:
                continue
            V = V_mag * np.exp(1j * V_ang)
            vm = np.full(len(net.idx), np.nan)
            vm[net.on] = np.abs(V)
            point = Point(vm, [self.names[net.on[a]] for a, limit in enumerate(limits) if limit], p_load)
            if (converged and np.abs(V).min() > ZERO_VOLTAGE
                    and not lower_branch(self.Ybus, types, np.abs(V), np.angle(V), net.V_ang0)):
                return True, (np.abs(V), np.angle(V), list(limits)), point
            failed = failed or point
        return False, None, failed


class FullOutage:
    """An outage solved with run_power_flow: the case is built again for every solve. A state to
    start from is an earlier result, or a load_sweep.Snapshot."""

    def __init__(self, tables, settings, table, row, scale_generators):
        self.tables, self.settings = outage_case(tables, table, row), settings
        self.scale_generators = scale_generators

    def from_snapshot(self, snapshot):
        return snapshot

    def solve(self, scale, warm, flat_too=True):
        wanted = replace(self.settings, load_scale=scale, gen_scale=scale if self.scale_generators else 1.0)
        failed = None
        for start in ([warm] if warm is not None else []) + ([None] if flat_too else []):
            r = run_power_flow(self.tables, wanted, start=start)
            if not r.bus_names:                            # the data has an error: nothing was solved
                break
            point = Point(r.vm_pu, [bus for bus, limit in zip(r.bus_names, r.q_limit) if limit], r.p_load_mw)
            if r.converged and r.q_settled and not on_lower_branch(r.network):
                return True, r, point
            failed = failed or point
        return False, None, failed


def climb(outage, scales, k, state, point, fails_at=np.nan, failed=None):
    """From a solution at scales[k], take the next scales until one fails, then halve the step
    between the last solution and the failure, as run_sweep does. fails_at: a scale above the
    last one that is known to fail, with the Point of that failure.
    Returns (largest scale, smallest failed scale or NaN, Point there, Point of the last failure)."""
    low, high = scales[k], fails_at
    # Only from the last solution: a flat start never found a solution where that failed (tried on
    # the course's cases), and every failed try costs as much as several solutions.
    for scale in scales[k + 1:]:
        ok, new, new_point = outage.solve(scale, state, flat_too=False)
        if not ok:
            high, failed = scale, new_point
            break
        low, state, point = scale, new, new_point
    if np.isnan(high):
        return low, high, point, None
    while high - low > RESOLUTION * (1 + 1e-9):
        middle = (low + high) / 2
        ok, new, new_point = outage.solve(middle, state, flat_too=False)
        if ok:
            low, state, point = middle, new, new_point
        else:
            high, failed = middle, new_point
    return low, high, point, failed


def largest_load(outage, base):
    """(largest scale, smallest failed scale, Point at the largest scale, Point of the failure) of
    one outage. The largest scale is NaN if there is no solution even without any load."""
    scales = grid(base.start, base.stop, base.step)
    ok, state, point = outage.solve(base.start, outage.from_snapshot(base.points[0].snapshot))
    if not ok:
        # No solution at the starting load: how far must the load come down? From no load up.
        failed = point
        ok, state, point = outage.solve(0.0, None)
        if not ok or base.start <= 0:
            return np.nan, 0.0, None, point
        below = [scale for scale in grid(0.0, base.start, base.step) if scale < base.start - 1e-12]
        return climb(outage, below, 0, state, point, fails_at=base.start, failed=failed)

    # Straight to the highest step that the base case solved, starting from its solution there.
    top = max((k for k, scale in enumerate(scales) if scale <= base.scale_max + 1e-12), default=0)
    snapshot = next((p.snapshot for p in base.points if abs(p.scale - scales[top]) < 1e-12), None)
    if top > 0 and snapshot is not None:
        ok, jumped, jumped_point = outage.solve(scales[top], outage.from_snapshot(snapshot), flat_too=False)
        if ok:
            return climb(outage, scales, top, jumped, jumped_point)
    return climb(outage, scales, 0, state, point)


def run_outage_limits(tables, settings, start=1.0, stop=3.0, step=0.1, scale_generators=True,
                      kinds=("Line", "Transformer"), progress=None):
    """The load sweep without outages, then the largest load with each outage. progress(done, total)
    is called after every outage (done = 0 during the base sweep); the study stops if it returns False."""
    t_start = perf_counter()
    study = OutageLimits()
    study.base = base = run_sweep(tables, settings, start, stop, step, scale_generators,
                                  None if progress is None else lambda done, total: progress(0, 1))
    if not base.points or base.stopped:
        study.stopped = base.stopped
        study.messages = [m for m in base.messages if m.level == "error"] or base.messages[-1:]
        if base.points:
            study.messages.append(Message("info", "Stopped during the load sweep without outages."))
        return study

    first = base.first
    net = first.network
    second = base.last if base.scale_max != start else None
    if second is None:                                    # only one step solved: another scale is needed
        lower = start / 2
        second = run_power_flow(tables, replace(settings, load_scale=lower,
                                                gen_scale=lower if scale_generators else 1.0), start=first)
    injections = Injections(first, second) if second.converged else None
    quick = injections is not None and injections.ok

    branch_at = {(br.table, br.row): br for br in net.branches}
    groups = n_groups(net.branches, len(net.idx))
    load_mw = np.zeros(len(net.idx))                      # at the starting scale; real loads only
    for ld in net.tables["Load"].itertuples():
        if is_on(ld) and ld.p_mw > 0:
            load_mw[net.idx[ld.node]] += ld.p_mw
    base_mw = base.points[-1].p_load_mw
    outages = outages_of(first, tables, kinds)
    study.n_outages = len(outages)

    rows = []
    for done, (table, row) in enumerate(outages, start=1):
        element = tables[table].iloc[row]
        branch = branch_at.get((table, row))
        if branch is not None:
            buses = branch_ends(table, element)          # also right for a branch open at one end
            whole = n_groups([br for br in net.branches if br is not branch], len(net.idx)) == groups
        else:
            buses, whole = (element["node"], ""), False
        if quick and whole:
            outage = QuickOutage(first, injections, branch)
        else:
            outage = FullOutage(tables, settings, table, row, scale_generators)
        scale_max, scale_failed, point, failed = largest_load(outage, base)

        info = {"outage": element["name"], "kind": table, "from_bus": buses[0], "to_bus": buses[1],
                "scale_max": scale_max, "above_range": bool(np.isnan(scale_failed) and np.isfinite(scale_max))}
        if point is None:
            info["result"] = NO_SOLUTION
        else:
            cut_off = np.isnan(point.vm_pu) & ~np.isnan(first.vm_pu)
            lost = load_mw[cut_off].sum()
            k_min = int(np.nanargmin(point.vm_pu))
            info.update(
                result=(LOAD_LOST if lost > 0 else LOAD_CUT if scale_max < start
                        else LOW_MARGIN if scale_max < start * (1 + MIN_MARGIN)
                        else BEYOND if info["above_range"] else OK),
                p_load_mw=point.p_load_mw, change_mw=point.p_load_mw - base_mw,
                margin_percent=100 * (scale_max / start - 1) if start > 0 else np.nan,
                vm_min_pu=point.vm_pu[k_min], vm_min_bus=first.bus_names[k_min],
                q_limit_past=name_list([bus for bus in failed.at_limit if bus not in point.at_limit])
                if failed is not None else "",
                cut_off_buses=int(cut_off.sum()), load_lost_mw=lost)
        info["detail"] = {"table": table, "row": row}
        rows.append(info)
        if progress is not None and progress(done, len(outages)) is False:
            study.stopped = True
            break

    columns = ["outage", "kind", "from_bus", "to_bus", "result", "scale_max", "above_range", "p_load_mw",
               "change_mw", "margin_percent", "vm_min_pu", "vm_min_bus", "q_limit_past", "cut_off_buses",
               "load_lost_mw", "detail"]
    table = pd.DataFrame(rows, columns=columns)
    numbers = ["scale_max", "p_load_mw", "change_mw", "margin_percent", "vm_min_pu", "cut_off_buses", "load_lost_mw"]
    table[numbers] = table[numbers].astype(float)         # also when the table is empty
    # No solution at all first, then the lowest largest load (the outages that cut off load among the rest)
    table["_rank"] = (table["result"] != NO_SOLUTION).astype(int)
    table = table.sort_values(["_rank", "scale_max"], kind="stable").reset_index(drop=True)
    study.details = table.pop("detail").tolist()
    study.table = table.drop(columns=["_rank"])
    # An outage that cuts off load does so at any load level, so it doesn't set the N-1 load limit
    counted = np.flatnonzero((study.table["result"] != LOAD_LOST).to_numpy())
    if len(counted):
        study.limit_row = int(counted[0])
        study.limit = float(study.table["scale_max"].iat[study.limit_row])
        study.limit_outage = str(study.table["outage"].iat[study.limit_row])
    study.time_s = perf_counter() - t_start
    study.messages.append(summary_message(study))
    return study


def summary_message(study):
    table, base = study.table, study.base
    stopped = f" Stopped after {len(table)} of {study.n_outages}." if study.stopped else ""
    text = f"Largest load under each outage: {plural(len(table), 'outage')} in {study.time_s:.1f} s.{stopped} "
    if not len(table):
        return Message("info", text + "There is nothing to take out.")
    start = base.start
    n_lost = int((table["result"] == LOAD_LOST).sum())
    lost = (f"{plural(n_lost, 'outage')} {'cuts' if n_lost == 1 else 'cut'} off buses with load, whatever the "
            f"load level, so {'it does' if n_lost == 1 else 'they do'} not count for the N−1 load limit. ") if n_lost else ""
    if study.limit_row < 0:
        return Message("warning", text + lost.strip())
    if np.isnan(study.limit):
        text += f"Without {study.limit_outage} there is no solution even without load. " + lost
        return Message("warning", text.strip())
    worst = table.iloc[study.limit_row]
    if worst["result"] == BEYOND:
        text += (f"Every outage still has a solution at loads × {study.limit:g}, the end of the range. "
                 f"Run it again with a higher end to find the N−1 load limit. " + lost)
        return Message("warning" if n_lost else "info", text.strip())
    so_far = " of the outages done so far" if study.stopped else ""
    text += (f"The N−1 load limit{so_far} is loads × {study.limit:.3f} ({worst['p_load_mw']:.1f} MW), set by "
             f"{study.limit_outage} out (without any outage: × {base.scale_max:.3f}). ")
    n_cut, n_low = int((table["result"] == LOAD_CUT).sum()), int((table["result"] == LOW_MARGIN).sum())
    if n_cut:
        text += (f"{plural(n_cut, 'outage')} {'leaves' if n_cut == 1 else 'leave'} no solution at loads × {start:g}, "
                 f"so load would have to be cut. ")
    if n_low:
        text += f"{plural(n_low, 'outage')} {'leaves' if n_low == 1 else 'leave'} less than {MIN_MARGIN:.0%} margin. "
    if not n_cut and not n_low:
        text += f"Every other outage leaves at least {MIN_MARGIN:.0%} margin above loads × {start:g}. " if n_lost else \
            f"Every outage leaves at least {MIN_MARGIN:.0%} margin above loads × {start:g}. "
    text += lost
    return Message("warning" if n_cut or n_low or n_lost else "info", text.strip())


if __name__ == "__main__":
    # Compare with a full load sweep of every outage case: the largest loads must be the same.
    import sys
    from pathlib import Path
    from case_io import load_case
    from engine import Settings

    cases = sys.argv[1:] or ["ieee14", "ieee30"]
    for case in cases:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        for enforce in (True, False):
            settings = Settings(enforce_q_limits=enforce)
            study = run_outage_limits(tables, settings, 1.0, 5.0, 0.1, kinds=("Line", "Transformer", "Generator"))
            if study.table is None:
                print(f"{case}, Q limits {enforce}: {study.messages[-1].text}")
                continue
            t = perf_counter()
            worst = 0.0
            for k, detail in enumerate(study.details):
                full = run_sweep(outage_case(tables, detail["table"], detail["row"]), settings, 1.0, 5.0, 0.1)
                expected = full.scale_max if full.points else np.nan
                found = study.table["scale_max"].iat[k]
                if not (np.isnan(expected) and (np.isnan(found) or found < 1)):
                    worst = max(worst, abs(found - expected))
            print(f"{case}, Q limits {enforce}: {study.messages[-1].text}\n"
                  f"    full sweeps of every outage took {perf_counter() - t:.1f} s; largest difference "
                  f"{worst:.4f}")
