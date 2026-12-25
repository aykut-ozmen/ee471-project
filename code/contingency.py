"""N-1 sweep: take every line, transformer or generator out in turn, solve again, and list what
goes wrong.

    n = run_n1(tables, settings, kinds=("Line", "Transformer"))
    n.table          one row per outage, the worst first
    n.details        for every row of the table: the buses and branches outside their limits

"New" problems are the ones that are not there in the base case (the case as it is): voltages outside
their limits, overloads, and a slack outside its P limits.
"""

from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

from checks import name_list
from engine import (LIMIT_MARGIN_PU, MAX_LOADING_PERCENT, Message, PowerFlowResult, outside_p_limits, plural,
                    run_power_flow, source_p_limits)
from network import branch_ends, bus_loads, start_angles
from results import branch_flows
from solver import ZERO_VOLTAGE, newton_raphson, newton_raphson_q_limits, power_injections
from topology import is_on, service_flags

KINDS = ("Line", "Transformer", "Generator")
NO_SOLUTION, CUT_OFF, PROBLEMS, OK = "No solution", "Part cut off", "New problems", "OK"


@dataclass
class N1Result:
    base: PowerFlowResult = None             # the case as it is
    table: pd.DataFrame = None
    details: list = field(default_factory=list)
    n_outages: int = 0                       # how many there are; the table has fewer if it was stopped
    time_s: float = 0.0
    messages: list = field(default_factory=list)


def outage_case(tables, table, row):
    """The case with one element out of service. The original tables are not changed."""
    df = tables[table].copy()
    flags = service_flags(df).copy()
    flags[row] = False
    df["in_service"] = flags
    return {**tables, table: df}


def n_groups(branches, n):
    """Number of groups of connected buses, with these branches between n buses."""
    i = [br.i for br in branches]
    j = [br.j for br in branches]
    graph = sp.coo_matrix((np.ones(len(branches)), (i, j)), shape=(n, n))
    return connected_components(graph, directed=False)[0]


def solve_without_branch(net, branch):
    """Voltages of all buses with one branch of a solved network out, or None without a solution.

    Only for a branch whose outage leaves every bus connected: then the bus types and the
    injections stay the same, and only the four stamps of the branch have to leave Ybus.
    Returns |V| (pu), the angles (rad) and the P injected (pu), in the order of the Node table.
    """
    position = {k: a for a, k in enumerate(net.on)}          # bus number -> row in net.Ybus
    i, j = position[branch.i], position[branch.j]
    stamps = sp.csr_matrix(([branch.Yii, branch.Yij, branch.Yji, branch.Yjj],
                            ([i, i, j, j], [i, j, i, j])), shape=net.Ybus.shape)
    Ybus = (net.Ybus - stamps).tocsr()

    # Start from the solution of the base case. If that fails, try a flat start.
    flat = np.full(len(net.idx), 0.0)
    flat[net.on] = np.where(np.array(net.start_types) == "slack", net.V_ang, 0.0)
    kinds = ["off"] * len(net.idx)
    for k, kind in zip(net.on, net.start_types):
        kinds[k] = kind
    flat = start_angles([br for br in net.branches if br is not branch], kinds, flat)[net.on]
    for V_mag, V_ang, at_limit in [(net.V_mag, net.V_ang, net.at_limit), (net.V_set, flat, None)]:
        try:
            if net.settings.enforce_q_limits:
                V_mag, V_ang, _, converged, _, _, q_run = newton_raphson_q_limits(
                    Ybus, net.start_types, net.P_spec, net.Q_spec, net.Q_min, net.Q_max, V_mag, V_ang,
                    net.settings.tol_pu, net.settings.max_iter, V_set=net.V_set, at_limit=at_limit)
                converged = converged and q_run.settled
            else:
                V_mag, V_ang, _, converged, *_ = newton_raphson(
                    Ybus, net.start_types, net.P_spec, net.Q_spec, V_mag, V_ang,
                    net.settings.tol_pu, net.settings.max_iter)
        except np.linalg.LinAlgError:
            continue
        if converged and np.abs(V_mag).min() > ZERO_VOLTAGE:
            vm, va, p = (np.full(len(net.idx), np.nan) for _ in range(3))
            vm[net.on], va[net.on] = np.abs(V_mag), np.angle(V_mag * np.exp(1j * V_ang))
            p[net.on] = power_injections(Ybus, V_mag, V_ang)[0]
            return vm, va, p
    return None


def outages_of(base, tables, kinds):
    """(table, row) of every element that carries something in the base case, in the order of the case."""
    solved = set(base.network.on)                     # an island without a slack conducts, but isn't solved
    outages = [(br.table, br.row) for br in base.network.branches if br.table in kinds and br.i in solved]
    if "Generator" in kinds:
        solved = {base.bus_names[k] for k in base.network.on}
        gen = tables["Generator"]
        outages += [("Generator", row) for row, (bus, on) in enumerate(zip(gen["node"], service_flags(gen)))
                    if on and bus in solved]
    return outages


def run_n1(tables, settings, kinds=("Line", "Transformer"), progress=None):
    """Run the sweep. progress(done, total) is called after every outage; the sweep stops if it
    returns False, and the result then has the outages solved so far."""
    t_start = perf_counter()
    result = N1Result()
    result.base = base = run_power_flow(tables, settings)
    if not base.converged:
        result.messages = [m for m in base.messages if m.level == "error"]
        result.messages.append(Message("error", "The N−1 sweep needs a case that solves without any outage."))
        return result

    net = base.network
    branch_at = {(br.table, br.row): br for br in net.branches}
    groups = n_groups(net.branches, len(net.idx))
    vmin, vmax = base.vmin_pu, base.vmax_pu
    base_flows = base.branch_flows
    base_over = (base_flows["status"] == "over").to_numpy()
    base_status = np.array(base.voltage_status)
    load_mw = np.zeros(len(net.idx))                         # real loads only: a negative load is generation
    for ld in net.tables["Load"].itertuples():
        if is_on(ld) and ld.p_mw > 0:
            load_mw[net.idx[ld.node]] += ld.p_mw
    # The slack: with a branch out, its limits and the loads at its bus stay those of the base case
    P_load = bus_loads(net.tables, net.idx)[0]
    slack_limits = {k: source_p_limits(net.tables, net.idx, k)
                    for k, kind in zip(net.on, net.start_types) if kind == "slack"}
    base_slack = {(bus, side) for bus, _, side, _ in base.slack_p_outside}
    outages = outages_of(base, tables, kinds)
    result.n_outages = len(outages)

    rows = []
    for done, (table, row) in enumerate(outages, start=1):
        element = tables[table].iloc[row]
        branch = branch_at.get((table, row))
        if branch is not None:
            buses = branch_ends(table, element)          # also right for a branch open at one end
            rest = [br for br in net.branches if br is not branch]
            whole = n_groups(rest, len(net.idx)) == groups       # every bus is still connected
        else:
            buses, whole = (element["node"], ""), False

        vm, loading, loss, slack_p, slack_outside = None, None, np.nan, np.nan, []
        if whole:
            solution = solve_without_branch(net, branch)
            if solution is not None:
                vm, va, p = solution
                supplied = {k: float((p[k] + P_load[k]) * base.base_mva) for k in slack_limits}     # MW
                slack_p = sum(supplied.values())
                slack_outside = [found for k, limits in slack_limits.items()
                                 if (found := outside_p_limits(base.bus_names[k], supplied[k], limits))]
                flows = branch_flows(net.tables, net.idx, rest, vm, va)
                loading, loss = flows["loading_percent"].to_numpy(), flows["p_loss_mw"].sum()
        else:
            # The network splits, or a generator goes: the bus types have to be worked out again.
            r = run_power_flow(outage_case(tables, table, row), settings, start=base)
            if not (r.converged and r.q_settled):                 # once more, from a flat start
                r = run_power_flow(outage_case(tables, table, row), settings)
            if r.converged and r.q_settled:
                vm, loading = r.vm_pu, r.branch_flows["loading_percent"].to_numpy()
                loss = r.p_loss_mw
                slack_p = sum(p for p, kind in zip(r.p_gen_mw, r.bus_types) if kind == "slack")
                slack_outside = r.slack_p_outside

        info = {"outage": element["name"], "kind": table, "from_bus": buses[0], "to_bus": buses[1]}
        detail = {"table": table, "row": row, "buses": [], "branches": [], "slack": []}
        if vm is None:
            info["result"] = NO_SOLUTION
        else:
            under = vm < vmin - LIMIT_MARGIN_PU                   # NaN (not supplied) is never outside
            over = vm > vmax + LIMIT_MARGIN_PU
            overloaded = loading > MAX_LOADING_PERCENT
            new_bus = (under & (base_status != "under")) | (over & (base_status != "over"))
            new_branch = overloaded & ~base_over
            detail["buses"] = [(base.bus_names[k], vm[k], vmin[k] if under[k] else vmax[k],
                                "under" if under[k] else "over", bool(new_bus[k]), base.vm_pu[k])
                               for k in np.flatnonzero(under | over)]
            detail["branches"] = [(base_flows["branch"].iat[b], base_flows["from_bus"].iat[b],
                                   base_flows["to_bus"].iat[b], loading[b], bool(new_branch[b]),
                                   base_flows["loading_percent"].iat[b]) for b in np.flatnonzero(overloaded)]
            detail["slack"] = [(bus, p, side, limit, (bus, side) not in base_slack)
                               for bus, p, side, limit in slack_outside]
            new_slack = sum(new for *_, new in detail["slack"])
            cut_off = np.isnan(vm) & ~np.isnan(base.vm_pu)        # buses that lost their supply
            n_new = int(new_bus.sum() + new_branch.sum()) + new_slack
            info["result"] = CUT_OFF if cut_off.any() else PROBLEMS if n_new else OK
            k_min = int(np.nanargmin(vm))
            info.update(cut_off_buses=int(cut_off.sum()), load_lost_mw=load_mw[cut_off].sum(),
                        new_violations=int(new_bus.sum()), new_overloads=int(new_branch.sum()), _new=n_new,
                        slack_p_mw=slack_p,
                        slack_limit="; ".join(f"{side} {limit:g} MW at {bus}" for bus, _, side, limit in slack_outside),
                        violations=int((under | over).sum()), overloads=int(overloaded.sum()),
                        vm_min_pu=vm[k_min], vm_min_bus=base.bus_names[k_min], p_loss_mw=loss)
            if np.isfinite(loading).any():
                b_max = int(np.nanargmax(loading))
                info.update(max_loading_percent=loading[b_max], max_loading_branch=base_flows["branch"].iat[b_max])
        info["detail"] = detail
        rows.append(info)
        if progress is not None and progress(done, len(outages)) is False:
            break

    columns = ["outage", "kind", "from_bus", "to_bus", "result", "cut_off_buses", "load_lost_mw",
               "new_violations", "new_overloads", "vm_min_pu", "vm_min_bus", "max_loading_percent",
               "max_loading_branch", "slack_p_mw", "slack_limit", "violations", "overloads", "p_loss_mw",
               "_new", "detail"]
    table = pd.DataFrame(rows, columns=columns)

    # The worst first: no solution, then part of the network cut off (most load first), then the
    # number of new problems, then the highest loading.
    table["_rank"] = table["result"].map({NO_SOLUTION: 0, CUT_OFF: 1, PROBLEMS: 2, OK: 3})
    table["_new"] = table["_new"].fillna(0)
    table = table.sort_values(["_rank", "load_lost_mw", "_new", "max_loading_percent"],
                              ascending=[True, False, False, False], kind="stable").reset_index(drop=True)
    result.details = table.pop("detail").tolist()
    result.table = table.drop(columns=["_rank", "_new"])
    result.time_s = perf_counter() - t_start
    result.messages.append(summary_message(result))
    return result


def summary_message(result):
    """One message that says how the sweep went."""
    table = result.table
    count = table["result"].value_counts()
    text = f"N−1 sweep: {plural(len(table), 'outage')} in {result.time_s:.1f} s"
    if len(table) < result.n_outages:
        text += f" (stopped, {result.n_outages} in all)"
    parts = []
    for kind, words in [(NO_SOLUTION, "no solution"), (CUT_OFF, "part of the network cut off"), (PROBLEMS, "new problems")]:
        if kind in count:
            names = table.loc[table["result"] == kind, "outage"]
            parts.append(f"{words} after {plural(len(names), 'outage')} ({name_list(names)})")
    if not parts:
        return Message("info", f"{text}. No outage causes a new violation or overload.")
    return Message("warning", f"{text}: {'; '.join(parts)}.")


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from engine import Settings

    # The quick way (one branch out of Ybus, starting from the base case) must give the same as
    # solving the changed case from scratch.
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        settings = Settings(tol_pu=1e-8)
        n1 = run_n1(tables, settings)
        net = n1.base.network
        groups, worst, quick = n_groups(net.branches, len(net.idx)), 0.0, 0
        for br in net.branches:
            rest = [b for b in net.branches if b is not br]
            solution = solve_without_branch(net, br) if n_groups(rest, len(net.idx)) == groups else None
            if solution is not None:
                full = run_power_flow(outage_case(tables, br.table, br.row), settings)
                if full.converged:
                    quick += 1
                    worst = max(worst, np.abs(solution[0] - full.vm_pu).max())
        print(f"{case}: {n1.messages[-1].text}")
        print(f"   {quick} outages compared with full runs, largest |V| difference {worst:.1e} pu")
