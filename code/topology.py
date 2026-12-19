"""Which buses are connected, and what type each bus is in this run.

    find_islands        groups of connected buses
    assign_bus_types    "slack", "pv", "pq" or "off" for every bus

The bus types are worked out again for every run, from the elements that are in
service. The user can override the type of any bus (Node column bus_type_override).
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components


def is_on(row):
    """True if the element is in service. Tables without an in_service column are always in service."""
    return bool(getattr(row, "in_service", True))


def service_flags(table):
    """The in_service column of a table as a True/False array (all True if it has no such column)."""
    if "in_service" in table.columns:
        return table["in_service"].to_numpy(dtype=bool)
    return np.ones(len(table), dtype=bool)


@dataclass
class Island:
    """A group of connected buses."""
    buses: list              # bus numbers, in Ybus order
    status: str = ""         # "solved", "no slack" (has a source, but no slack) or "no source"


def buses_in_service(tables, idx):
    """True/False for every bus, in Ybus order (the order of the Node table)."""
    return service_flags(tables["Node"])


def find_islands(tables, idx):
    """Groups of buses connected by lines and transformers in service.

    Buses out of service belong to no island, and a branch counts only if both
    of its buses are in service.
    """
    n = len(idx)
    on = buses_in_service(tables, idx)

    ends = []                                # (bus number, bus number) of every branch that conducts
    for table, from_column, to_column in [("Line", "from_node", "to_node"),
                                          ("Transformer", "hv_node", "lv_node")]:
        df = tables[table]
        for from_bus, to_bus, in_service in zip(df[from_column], df[to_column], service_flags(df)):
            i, j = idx[from_bus], idx[to_bus]
            if in_service and on[i] and on[j]:
                ends.append((i, j))

    # Graph of the network: entry (i, j) = 1 where a branch connects buses i and j.
    # connected_components gives every bus the number of the group it belongs to.
    i = [a for a, b in ends]
    j = [b for a, b in ends]
    graph = sp.coo_matrix((np.ones(len(ends)), (i, j)), shape=(n, n))
    n_groups, group = connected_components(graph, directed=False)

    members = [[] for _ in range(n_groups)]
    for k in range(n):
        if on[k]:
            members[group[k]].append(k)
    return [Island(buses) for buses in members if buses]


def bus_type_overrides(tables, idx):
    """Bus type set by the user for every bus: "auto", "slack", "pv" or "pq"."""
    node = tables["Node"]
    override = ["auto"] * len(idx)
    if "bus_type_override" in node.columns:
        for name, choice in zip(node["name"], node["bus_type_override"]):
            override[idx[name]] = choice
    return override


def assign_bus_types(tables, idx, islands, auto_slack=False, all_grids_slack=False):
    """Type of every bus for this run. Also fills in the status of each island.

    In each island:
    1. A bus with an override gets that type.
    2. If no bus was set to slack, the first external grid (that has no override) is the slack;
       with all_grids_slack, every external grid (that has no override) is.
    3. Any other bus with an external grid is PQ.
    4. A bus with a generator is PV, and every other bus is PQ.
    5. An island left without a slack is not solved: its buses are "off". With auto_slack,
       the bus of its largest generator (that has no override) becomes the slack instead.
    Buses out of service are "off".

    Returns the list of bus types and a list of (level, text) messages.
    """
    names = list(idx.keys())
    override = bus_type_overrides(tables, idx)
    grids = {}                               # bus number -> names of its external grids in service
    for eg in tables["ExternalGrid"].itertuples():
        if is_on(eg):
            grids.setdefault(idx[eg.node], []).append(eg.name)
    generators = {}                          # bus number -> its generators in service
    for g in tables["Generator"].itertuples():
        if is_on(g):
            generators.setdefault(idx[g.node], []).append(g)

    bus_type = ["off"] * len(idx)
    messages = []

    for island in islands:
        has_slack_override = any(override[k] == "slack" for k in island.buses)
        # External grids in the order of the table, not of the buses.
        here = set(island.buses)
        free_grids = [k for k in grids if k in here and override[k] == "auto"]
        grid_slacks = set() if has_slack_override else set(free_grids if all_grids_slack else free_grids[:1])

        for k in island.buses:
            if override[k] != "auto":
                bus_type[k] = override[k]
            elif k in grid_slacks:
                bus_type[k] = "slack"
            elif k in grids:
                bus_type[k] = "pq"
            elif k in generators:
                bus_type[k] = "pv"
            else:
                bus_type[k] = "pq"

        slacks = [k for k in island.buses if bus_type[k] == "slack"]
        sources = [k for k in island.buses if k in generators or k in grids]

        candidates = [k for k in island.buses if k in generators and override[k] == "auto"]
        if not slacks and auto_slack and candidates:
            k, size = largest_generator(generators, candidates)
            bus_type[k] = "slack"
            slacks = [k]
            messages.append(("warning", f"No slack in the island of {bus_list(names, island.buses)}: "
                                        f"{names[k]} was picked automatically (largest generator, {size:g} MW)."))

        if slacks:
            island.status = "solved"
            if len(slacks) > 1:
                angle = {idx[eg.node]: eg.va_degree for eg in tables["ExternalGrid"].itertuples() if is_on(eg)}
                held = ", ".join(f"{names[k]} at {angle.get(k, 0):g}°" for k in slacks[:5])
                messages.append(("warning",
                                 f"{len(slacks)} slack buses are connected to each other: "
                                 f"{bus_list(names, slacks)}. Together they are the angle reference ({held}): "
                                 f"each one holds its own |V| and angle, and the network decides how they "
                                 f"share the power."))
            no_source = [k for k in island.buses if bus_type[k] in ("slack", "pv")
                         and k not in generators and k not in grids]
            if no_source:
                messages.append(("info", f"{bus_list(names, no_source)}: set to hold |V|, but there is no "
                                         f"generator or external grid to take the set-point from, so 1 pu is used."))
            for k in island.buses:
                if k in grids and bus_type[k] != "slack":
                    messages.append(("warning", grid_not_slack_text(tables, names[k], grids[k], bus_type[k])))
            continue

        # No slack: this part of the network cannot be solved.
        island.status = "no slack" if sources else "no source"
        for k in island.buses:
            bus_type[k] = "off"
        load = load_mw(tables, {names[k] for k in island.buses})
        lost = f" Load not supplied: {load:.1f} MW." if load else ""
        where = bus_list(names, island.buses)
        if sources:
            messages.append(("warning",
                             f"Island without a slack, not solved: {where} (sources at "
                             f"{bus_list(names, sources)}). Set the type of one of its buses to Slack, "
                             f"or tick \"Pick a slack automatically\".{lost}"))
        elif len(island.buses) == 1:
            messages.append(("warning", f"{where} is not connected to the rest of the network and has "
                                        f"no source, so it is de-energised.{lost}"))
        else:
            messages.append(("warning", f"Island without a source, de-energised: {where}.{lost}"))

    solved = [island for island in islands if island.status == "solved"]
    if len(solved) > 1:
        parts = "; ".join(bus_list(names, island.buses) for island in solved)
        messages.insert(0, ("warning", f"The network is split into {len(solved)} islands that are solved "
                                       f"separately, each with its own slack: {parts}."))

    out = [k for k, on in enumerate(buses_in_service(tables, idx)) if not on]
    if out:
        load = load_mw(tables, {names[k] for k in out})
        lost = f" Load not supplied: {load:.1f} MW." if load else ""
        messages.insert(0, ("info", f"Out of service: {bus_list(names, out)}, with the loads, generators "
                                    f"and shunts there.{lost}"))
    return bus_type, messages


# --------------------------------------------------------------------------- helpers
def bus_list(names, buses, shown=5):
    """'Bus 4, Bus 7 and Bus 8'; long lists are cut: 'Bus 1, ..., Bus 5 and 20 more'."""
    text = [names[k] for k in buses]
    if len(text) > shown:
        return f"{', '.join(text[:shown])} and {len(text) - shown} more"
    return " and ".join([", ".join(text[:-1]), text[-1]]) if len(text) > 1 else text[0]


def largest_generator(generators, buses):
    """(bus number, size in MW) of the largest generator at these buses.
    Size is max_p_mw, or p_mw where the case has no max_p_mw."""
    best_bus, best_size = None, -np.inf
    for k in buses:
        for g in generators.get(k, []):
            size = getattr(g, "max_p_mw", np.nan)
            if pd.isna(size):
                size = g.p_mw
            if size > best_size:
                best_bus, best_size = k, size
    return best_bus, best_size


def load_mw(tables, bus_names):
    """Total P of the loads in service at these buses (MW)."""
    return sum(ld.p_mw for ld in tables["Load"].itertuples() if is_on(ld) and ld.node in bus_names)


def grid_not_slack_text(tables, bus, grid_names, bus_type):
    """Says what an external grid that is not the slack does in this run."""
    rows = [eg for eg in tables["ExternalGrid"].itertuples() if eg.name in grid_names and eg.node == bus]
    p = sum(getattr(eg, "p_mw", 0.0) for eg in rows)
    q = sum(getattr(eg, "q_mvar", 0.0) for eg in rows)
    what = (f"injects {p:g} MW and {q:g} MVAr (PQ)" if bus_type == "pq"
            else f"injects {p:g} MW and holds |V| (PV)")
    return (f"{', '.join(grid_names)} at {bus} is not the slack: it {what}. Set its p_mw and q_mvar in "
            f"the ExternalGrid table, set the type of {bus} in the Node table, or tick \"Every external grid "
            f"is a slack\".")


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from network import bus_index

    # In the five cases every bus is connected, and the types must match Node.bus_type.
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        idx = bus_index(tables)
        islands = find_islands(tables, idx)
        bus_type, messages = assign_bus_types(tables, idx, islands)
        print(f"{case}: {len(islands)} island, {len(messages)} messages, "
              f"types match Node.bus_type: {bus_type == list(tables['Node']['bus_type'])}")
