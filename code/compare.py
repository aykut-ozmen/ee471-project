"""What changed between two versions of a case: the same network before and after a change.

    compare_buses(a, b)       |V| and angle of every bus in both, and the change
    compare_branches(a, b)    loading, flow and losses of every line and transformer in both
    totals_table({...})       the main numbers of any number of versions, side by side, as shown
    totals_for_file({...})    the same for Excel or CSV

a and b are PowerFlowResult objects. Buses and branches are matched by name, so elements may have
been added or deleted in between. One that is missing on one side has NaN there.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from case_io import OPTIONAL_FIELDS, TABLE_FIELDS
from engine import PowerFlowResult, run_power_flow, source_p_limits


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


# The rows of the Totals table, in this order. A row is left out when no version has it.
TOTAL_ROWS = ["Case", "Status", "Why it has no solution", "Generator Q limits", "Voltage limits", "Load scale",
              "Load supplied (MW)", "P losses (MW)", "Q losses (MVAr)", "Slack P (MW)", "Slack Q (MVAr)",
              "Lowest |V| (p.u.)", "Highest |V| (p.u.)", "Overvoltages", "Undervoltages", "Overloaded branches",
              "Highest loading (%)", "Reactive reserve (MVAr)", "Buses not supplied"]


@dataclass
class Total:
    """One number (or word) in the Totals table."""
    text: str                    # as shown in the window
    value: object = None         # for a file: the number, rounded as it is shown; None: the text itself
    detail: tuple = None         # for a file: (name of an extra row, what goes in it), e.g. the bus of the lowest |V|


def number(value, digits, after="", detail=None):
    """A Total for a number. after: what is shown behind it, e.g. " at Bus 3"."""
    return Total(f"{value:.{digits}f}{after}", round(float(value), digits), detail)


def totals(result: PowerFlowResult):
    """The main numbers of one result: {row of TOTAL_ROWS: Total}. A run without a solution has its
    settings and the reason instead of numbers."""
    settings = result.settings
    manual = settings.manual_vmin_pu is not None
    rows = {
        "Case": Total(result.case_name),
        "Status": Total("Converged" if result.converged else "Not converged" if result.mismatch_history else "Not solved"),
        # The settings that the numbers below depend on, so that two versions compare fairly
        "Generator Q limits": Total("enforced" if settings.enforce_q_limits else "not enforced"),
        "Voltage limits": Total(f"{settings.manual_vmin_pu:.3f}–{settings.manual_vmax_pu:.3f} p.u." if manual
                                else "from the case"),
        "Load scale": Total(f"× {settings.load_scale:g}", settings.load_scale),
    }
    if not result.converged:
        errors = [m.text for m in result.messages if m.level == "error"]
        rows["Why it has no solution"] = Total(result.failure or (errors[0] if errors else ""))
        return rows

    over, under = result.count_violations()
    flows = result.branch_flows
    slack = [k for k, kind in enumerate(result.bus_types) if kind == "slack"]
    low, high = int(np.nanargmin(result.vm_pu)), int(np.nanargmax(result.vm_pu))
    outside = result.slack_p_outside
    limits = ", ".join(f"{limit:g}" for _, _, _, limit in outside)
    against = "; ".join(f"{side} {limit:g} MW at {bus}" for bus, _, side, limit in outside)
    if not against:
        given = [source_p_limits(result.network.tables, result.network.idx, k) for k in slack]
        against = "within its limits" if all(g is not None and np.isfinite(g).all() for g in given) else "no limits in the case"
    rows.update({
        "Load supplied (MW)": number(result.p_load_mw, 1),
        "P losses (MW)": number(result.p_loss_mw, 3),
        "Q losses (MVAr)": number(result.q_loss_mvar, 3),
        "Slack P (MW)": number(result.p_gen_mw[slack].sum(), 1, f" (limit {limits})" if outside else "",
                               ("Slack P against its limits", against)),
        "Slack Q (MVAr)": number(result.q_gen_mvar[slack].sum(), 1),
        "Lowest |V| (p.u.)": number(result.vm_pu[low], 4, f" at {result.bus_names[low]}",
                                    ("Bus with the lowest |V|", result.bus_names[low])),
        "Highest |V| (p.u.)": number(result.vm_pu[high], 4, f" at {result.bus_names[high]}",
                                     ("Bus with the highest |V|", result.bus_names[high])),
        "Overvoltages": Total(str(over), over),
        "Undervoltages": Total(str(under), under),
        "Overloaded branches": Total(str(result.count_overloads()), result.count_overloads()),
        "Reactive reserve (MVAr)": number(result.q_reserve_mvar, 1),
        "Buses not supplied": Total(str(result.bus_types.count("off")), result.bus_types.count("off")),
    })
    if flows["loading_percent"].notna().any():
        top = flows.loc[flows["loading_percent"].idxmax()]
        rows["Highest loading (%)"] = number(top["loading_percent"], 1, f" on {top['branch']}",
                                             ("Most loaded branch", top["branch"]))
    return rows


def rows_used(columns):
    """The rows of TOTAL_ROWS that at least one version has. The name of the case only if it differs."""
    same_case = len({column["Case"].text for column in columns.values()}) < 2
    return [row for row in TOTAL_ROWS if any(row in column for column in columns.values())
            and not (row == "Case" and same_case)]


def totals_table(results):
    """{version name: PowerFlowResult} -> a DataFrame of texts, one column per version."""
    columns = {name: totals(result) for name, result in results.items()}
    names = rows_used(columns)
    table = pd.DataFrame({"": names})
    for version, column in columns.items():
        table[version] = [column[row].text if row in column else "–" for row in names]
    return table


def totals_for_file(results):
    """The same table for Excel or CSV: numbers stay numbers, so that they can be sorted and charted,
    and the bus or branch a number belongs to has a row of its own. Empty where a version has none."""
    columns = {name: totals(result) for name, result in results.items()}
    labels, lines = [], []
    for row in rows_used(columns):
        cells = [column.get(row) for column in columns.values()]
        labels.append(row)
        lines.append([None if c is None else c.text if c.value is None else c.value for c in cells])
        details = [None if c is None else c.detail for c in cells]
        extra = next((d[0] for d in details if d), None)
        if extra:
            labels.append(extra)
            lines.append([d[1] if d else None for d in details])
    table = pd.DataFrame({"Quantity": labels})
    for k, version in enumerate(columns):
        table[version] = pd.Series([line[k] for line in lines], dtype=object)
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
