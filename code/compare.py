"""What changed between two versions of a case: the same network before and after a change.

    compare_buses(a, b)       |V| and angle of every bus in both, and the change
    compare_branches(a, b)    loading, flow and losses of every line and transformer in both
    totals_table({...})       the main numbers of any number of versions, side by side

a and b are PowerFlowResult objects. Buses and branches are matched by name, so elements may have
been added or deleted in between. One that is missing on one side has NaN there.
"""

import numpy as np
import pandas as pd

from case_io import OPTIONAL_FIELDS, TABLE_FIELDS
from engine import PowerFlowResult, run_power_flow


def compare_buses(a, b):
    """One row per bus: |V| and angle in a and b, the change (b - a), and the status in both."""
    tables = []
    for result, side in [(a, "a"), (b, "b")]:
        table = result.bus_table()[["bus", "vm_pu", "va_degree", "status"]]
        tables.append(table.rename(columns={c: f"{c}_{side}" for c in table.columns if c != "bus"}))
    both = tables[0].merge(tables[1], on="bus", how="outer", sort=False)
    # merge can change the order: buses of a first, in their own order, then the new ones of b
    order = {bus: k for k, bus in enumerate(dict.fromkeys(list(a.bus_names) + list(b.bus_names)))}
    both = both.sort_values("bus", key=lambda s: s.map(order)).reset_index(drop=True)
    both.insert(3, "dvm_pu", both["vm_pu_b"] - both["vm_pu_a"])
    both["dva_degree"] = (both["va_degree_b"] - both["va_degree_a"] + 180) % 360 - 180
    return both[["bus", "vm_pu_a", "vm_pu_b", "dvm_pu", "va_degree_a", "va_degree_b", "dva_degree",
                 "status_a", "status_b"]]


def compare_branches(a, b):
    """One row per line and transformer: loading, P and P loss in a and b, and the changes."""
    key = ["kind", "branch", "number"]
    tables = []
    for result, side in [(a, "a"), (b, "b")]:
        table = result.branch_flows[["kind", "branch", "from_bus", "to_bus", "loading_percent", "p_from_mw",
                                     "p_loss_mw", "status"]].copy()
        table["number"] = table.groupby(["kind", "branch"]).cumcount()       # in case two have the same name
        tables.append(table.rename(columns={c: f"{c}_{side}" for c in table.columns if c not in key}))
    both = tables[0].merge(tables[1], on=key, how="outer", sort=False)
    order = {name: k for k, name in enumerate(dict.fromkeys(
        [tuple(r) for t in tables for r in t[key].itertuples(index=False)]))}
    both["_order"] = [order[tuple(r)] for r in both[key].itertuples(index=False)]
    both = both.sort_values("_order").reset_index(drop=True)
    both["from_bus"] = both["from_bus_a"].fillna(both["from_bus_b"])
    both["to_bus"] = both["to_bus_a"].fillna(both["to_bus_b"])
    # a branch that carries nothing on one side counts as 0 in the change of P and of the loading
    for column, change in [("loading_percent", "dloading"), ("p_from_mw", "dp_from_mw"), ("p_loss_mw", "dp_loss_mw")]:
        one_side = both[f"{column}_a"].notna() | both[f"{column}_b"].notna()
        both[change] = (both[f"{column}_b"].fillna(0) - both[f"{column}_a"].fillna(0)).where(one_side)
    return both[["branch", "from_bus", "to_bus", "loading_percent_a", "loading_percent_b", "dloading",
                 "p_from_mw_a", "p_from_mw_b", "dp_from_mw", "p_loss_mw_a", "p_loss_mw_b", "dp_loss_mw",
                 "status_a", "status_b", "kind"]]


def with_injection(tables, bus, quantity, amount, load_scale=1.0):
    """A version of the case with a little more power injected at one bus, to test a suggestion.

    quantity "Q": a shunt capacitor of `amount` MVAr (a reactor if negative), rated at the base
    voltage of the bus. quantity "P": a negative load of `amount` MW, which stands for new
    generation or for less load. It is divided by the load scale of the run, which multiplies it again.
    """
    node = tables["Node"]
    table = "Shunt" if quantity == "Q" else "Load"
    df = tables[table]
    row = {**TABLE_FIELDS[table], **OPTIONAL_FIELDS.get(table, {}), "node": bus,
           "id": int(df["id"].max()) + 1 if len(df) else 0}
    if quantity == "Q":
        row.update(name=f"{'Capacitor' if amount > 0 else 'Reactor'} at {bus}", q_mvar=-float(amount),
                   nom_u_kv=float(node.loc[node["name"] == bus, "base_kv"].iloc[0]))
    else:
        row.update(name=f"Injection at {bus}", p_mw=-float(amount) / (load_scale or 1.0), q_mvar=0.0)
    new = pd.DataFrame([{c: row.get(c) for c in df.columns}])
    return {**tables, table: new if len(df) == 0 else pd.concat([df, new], ignore_index=True)}


def amount_to_reach(tables, settings, result, bus, quantity, measure, target, guess, tolerance, tries=25):
    """The amount (MVAr or MW) at a bus that brings a number to its target, from real power flows.

    measure(result) is the number, for example |V| at some bus. The secant method is used: a straight
    line through the last two tries says what to try next. guess is the first try, from the
    sensitivities. Returns None if no amount is found, for example because none is enough.
    """
    last_x, last_y = 0.0, measure(result) - target
    x = guess
    for _ in range(tries):
        new = run_power_flow(with_injection(tables, bus, quantity, x, settings.load_scale), settings, start=result)
        if not new.converged:
            x = (x + last_x) / 2                         # too far: go half the way back
            continue
        y = measure(new) - target
        if abs(y) < tolerance:
            return x
        if y == last_y:
            return None
        step = -y * (x - last_x) / (y - last_y)
        step = float(np.clip(step, -2 * abs(guess) - abs(x), 2 * abs(guess) + abs(x)))     # no wild jumps
        last_x, last_y, x = x, y, x + step
    return None


def totals(result: PowerFlowResult):
    """The main numbers of one result: {name: (value, text)}. The value is None where a number
    makes no sense, and the text is what to show."""
    if not result.converged:
        return {"Status": (None, "Not converged" if result.mismatch_history else "Not solved")}
    over, under = result.count_violations()
    flows = result.branch_flows
    slack = [k for k, kind in enumerate(result.bus_types) if kind == "slack"]
    low, high = int(np.nanargmin(result.vm_pu)), int(np.nanargmax(result.vm_pu))
    off = result.bus_types.count("off")

    settings = result.network.settings
    manual = settings.manual_vmin_pu is not None
    rows = {
        "Status": (None, "Converged"),
        # The settings that the numbers below depend on, so that two versions compare fairly
        "Generator Q limits": (None, "enforced" if settings.enforce_q_limits else "not enforced"),
        "Voltage limits": (None, f"{settings.manual_vmin_pu:.3f}–{settings.manual_vmax_pu:.3f} p.u." if manual
                           else "from the case"),
        "Load scale": (result.load_scale, f"× {result.load_scale:g}"),
        "Load supplied (MW)": (result.p_load_mw, f"{result.p_load_mw:.1f}"),
        "P losses (MW)": (result.p_loss_mw, f"{result.p_loss_mw:.3f}"),
        "Q losses (MVAr)": (result.q_loss_mvar, f"{result.q_loss_mvar:.3f}"),
        "Slack P (MW)": (result.p_gen_mw[slack].sum(), f"{result.p_gen_mw[slack].sum():.1f}"),
        "Slack Q (MVAr)": (result.q_gen_mvar[slack].sum(), f"{result.q_gen_mvar[slack].sum():.1f}"),
        "Lowest |V| (p.u.)": (result.vm_pu[low], f"{result.vm_pu[low]:.4f} at {result.bus_names[low]}"),
        "Highest |V| (p.u.)": (result.vm_pu[high], f"{result.vm_pu[high]:.4f} at {result.bus_names[high]}"),
        "Overvoltages": (over, str(over)),
        "Undervoltages": (under, str(under)),
        "Overloaded branches": (result.count_overloads(), str(result.count_overloads())),
    }
    if flows["loading_percent"].notna().any():
        top = flows.loc[flows["loading_percent"].idxmax()]
        rows["Highest loading (%)"] = (top["loading_percent"], f"{top['loading_percent']:.1f} on {top['branch']}")
    rows["Reactive reserve (MVAr)"] = (result.q_reserve_mvar, f"{result.q_reserve_mvar:.1f}")
    rows["Buses not supplied"] = (off, str(off))
    return rows


def totals_table(results):
    """{version name: PowerFlowResult} -> a DataFrame of texts, one column per version."""
    columns = {name: totals(result) for name, result in results.items()}
    names = list(dict.fromkeys(row for column in columns.values() for row in column))
    table = pd.DataFrame({"": names})
    for version, column in columns.items():
        table[version] = [column[row][1] if row in column else "–" for row in names]
    return table


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from engine import Settings

    # IEEE 14 before and after taking a line out: the changes must add up to the change of the totals.
    tables = load_case(Path(__file__).parent.parent / "cases" / "json" / "ieee14.json")
    before = run_power_flow(tables, Settings())
    changed = {name: df.copy() for name, df in tables.items()}
    changed["Line"].loc[0, "in_service"] = False
    after = run_power_flow(changed, Settings())
    print(totals_table({"Before": before, "Line 0 out": after}).to_string(index=False))
    buses, branches = compare_buses(before, after), compare_branches(before, after)
    print(f"sum of the loss changes {branches['dp_loss_mw'].sum():.6f} MW, "
          f"change of the total {after.p_loss_mw - before.p_loss_mw:.6f} MW")
    print(f"largest |V| change {buses['dvm_pu'].abs().max():.4f} pu")
