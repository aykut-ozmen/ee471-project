"""Costs of a change to the case: the investment it takes and what it gives back.

    investment_items(tables_a, tables_b, inputs)    what was added or enlarged in B, and its cost
    cost_rows(a, b, investment, inputs, ...)       savings, payback, NPV and the technical gains of B over A
    annuity_factor(rate, years)                     present value of 1 a year for `years` years

The cases have no cost data, so every price is an input (CostInputs). The investment is worked
out from what B has more than A:
    a new line                      length_km × cost per km
    a new or larger transformer     sn_mva (or its increase) × cost per MVA
    a new or larger shunt           |q_mvar| × sections (or its increase) × cost per MVAr
    a new or larger generator       max_p_mw (or its increase) × cost per MW
Set-points, taps, dispatch and switching are operation, not investment, so they cost nothing here;
they are listed so that every difference between A and B can be seen.

The losses of a solved case are those at its load level. Loss hours per year = hours × loss factor
(about 0.2-0.5 for a load that varies over the year, 1 if the case load lasts all year).
"""

import math
from dataclasses import dataclass, fields

import numpy as np
import pandas as pd

# Changes that are investment: table -> (size column, unit of the cost, CostInputs field)
SIZED = {
    "Line": ("length_km", "km", "line_per_km"),
    "Transformer": ("sn_mva", "MVA", "transformer_per_mva"),
    "Shunt": ("q_mvar", "MVAr", "shunt_per_mvar"),
    "Generator": ("max_p_mw", "MW", "generator_per_mw"),
}
# Columns compared for the list of other (operational) changes
COMPARED = {
    "Line": ["in_service", "from_node", "to_node", "length_km", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km",
             "max_i_ka"],
    "Transformer": ["in_service", "hv_node", "lv_node", "sn_mva", "vk_percent", "tap_pos", "shift_degree"],
    "Shunt": ["in_service", "node", "q_mvar", "p_mw", "sections"],
    "Generator": ["in_service", "node", "p_mw", "vm_pu", "max_p_mw", "min_q_mvar", "max_q_mvar"],
    "ExternalGrid": ["in_service", "vm_pu", "va_degree"],
    "Load": ["in_service", "node", "p_mw", "q_mvar"],
    "Node": ["in_service", "bus_type_override", "min_vm_pu", "max_vm_pu"],
}


@dataclass
class CostInputs:
    """Prices and unit costs. The defaults are placeholders, to be replaced by the figures given."""
    currency: str = "$"
    energy_price: float = 60.0          # per MWh of losses
    hours: float = 8760.0               # per year
    loss_factor: float = 1.0            # average losses / losses of the case
    rate_percent: float = 8.0           # discount rate
    years: int = 30                     # lifetime of the investment
    line_per_km: float = 400_000.0
    transformer_per_mva: float = 20_000.0
    shunt_per_mvar: float = 15_000.0
    generator_per_mw: float = 1_000_000.0

    @classmethod
    def field_names(cls):
        return [f.name for f in fields(cls)]


def annuity_factor(rate_percent, years):
    """Present value of 1 a year for `years` years at the discount rate: (1 - (1 + r)^-n) / r."""
    r = rate_percent / 100
    return float(years) if abs(r) < 1e-12 else (1 - (1 + r) ** -years) / r


def _size(table, row):
    """The size that is paid for: km, MVA, MVAr (all sections) or MW."""
    column = SIZED[table][0]
    if table == "Shunt":
        return abs(float(row.get("q_mvar", 0.0))) * float(row.get("sections", 1) or 0)
    if table == "Generator" and not np.isfinite(float(row.get(column, np.nan))):
        return float(row.get("p_mw", 0.0))
    return float(row.get(column, 0.0))


def _key(df):
    """Elements are matched by name (ids change when an element is deleted), and by which one of that
    name they are, should two share a name: {(name, 0): row, (name, 1): row, ...}."""
    names = df["name"].astype(str) if "name" in df.columns else df["id"].astype(str)
    number = names.groupby(names).cumcount()
    return dict(zip(zip(names, number), df.to_dict("records")))


def _same(x, y):
    if isinstance(x, (float, int, np.floating, np.integer)) and isinstance(y, (float, int, np.floating, np.integer)):
        return (math.isnan(x) and math.isnan(y)) if (math.isnan(x) or math.isnan(y)) else abs(x - y) <= 1e-9 * max(1, abs(x))
    return x == y


def investment_items(tables_a, tables_b, inputs: CostInputs):
    """Every element that differs between A and B: what changed and what it costs.
    Columns: element, table, change, amount, unit, cost."""
    rows = []
    for table, columns in COMPARED.items():
        if table not in tables_a or table not in tables_b:
            continue
        a, b = _key(tables_a[table]), _key(tables_b[table])
        for key, new in b.items():
            name, old = key[0], a.get(key)
            on = bool(new.get("in_service", True))
            if old is None:
                if table in SIZED and on:
                    size_column, unit, price = SIZED[table]
                    amount = _size(table, new)
                    rows.append((name, table, "new", amount, unit, amount * getattr(inputs, price)))
                else:
                    rows.append((name, table, "new" + ("" if on else ", out of service"), np.nan, "", 0.0))
                continue
            changed = [c for c in columns if c in new and c in old and not _same(old[c], new[c])]
            if not changed:
                continue
            if table in SIZED and on:
                size_column, unit, price = SIZED[table]
                more = _size(table, new) - (_size(table, old) if bool(old.get("in_service", True)) else _size(table, new))
                grows = set(changed) & {size_column, "sections"}
                if grows and more > 1e-9:
                    rows.append((name, table, "larger: " + ", ".join(changed), more, unit,
                                 more * getattr(inputs, price)))
                    continue
            rows.append((name, table, "changed: " + ", ".join(changed), np.nan, "", 0.0))
        for key in a:
            if key not in b:
                rows.append((key[0], table, "deleted", np.nan, "", 0.0))
    return pd.DataFrame(rows, columns=["element", "table", "change", "amount", "unit", "cost"])


def money(value, currency):
    if value is None or not np.isfinite(value):
        return "–"
    return f"{value:,.0f} {currency}".strip()


def cost_rows(a, b, investment, inputs: CostInputs, limit_a=np.nan, limit_b=np.nan):
    """What B gives over A for its investment. a, b: PowerFlowResult (converged); limit_a, limit_b:
    N−1 load limits (load scale), NaN if not worked out. Returns {row name: text}."""
    cur = inputs.currency
    saved_mw = a.p_loss_mw - b.p_loss_mw
    loss_hours = inputs.hours * inputs.loss_factor
    saved_mwh = saved_mw * loss_hours
    saving = saved_mwh * inputs.energy_price
    factor = annuity_factor(inputs.rate_percent, inputs.years)
    npv = saving * factor - investment
    if saving <= 0:
        payback = "never (no saving)" if investment > 0 else "–"
    elif investment <= 0:
        payback = "at once"
    else:
        years = investment / saving
        payback = f"{years:.1f} years" + (" (beyond the lifetime)" if years > inputs.years else "")

    rows = {
        "Investment": money(investment, cur),
        "Losses (MW)": f"{a.p_loss_mw:.3f} → {b.p_loss_mw:.3f}",
        "Losses saved (MW)": f"{saved_mw:+.3f}",
        "Energy saved (MWh/year)": f"{saved_mwh:+,.0f}",
        "Saving per year": money(saving, cur),
        "Investment per year (annuity)": money(investment / factor if factor > 0 else np.nan, cur),
        "Simple payback": payback,
        f"NPV over {inputs.years} years at {inputs.rate_percent:g} %": money(npv, cur),
    }
    va, vb = sum(a.count_violations()), sum(b.count_violations())
    rows["Voltage violations"] = f"{va} → {vb}"
    rows["Overloaded branches"] = f"{a.count_overloads()} → {b.count_overloads()}"
    low_a, low_b = np.nanmin(a.vm_pu), np.nanmin(b.vm_pu)
    rows["Lowest |V| (p.u.)"] = f"{low_a:.4f} → {low_b:.4f}"
    load_a = a.p_load_mw / a.load_scale if a.load_scale else np.nan        # load at loads × 1
    load_b = b.p_load_mw / b.load_scale if b.load_scale else np.nan
    if np.isfinite(limit_a) or np.isfinite(limit_b):
        text = lambda x: f"× {x:.3f}" if np.isfinite(x) else ("above the sweep range" if x > 0 else "not worked out")
        rows["N−1 load limit"] = f"{text(limit_a)} → {text(limit_b)}"
        if np.isfinite(limit_a) and np.isfinite(limit_b):
            gain = (limit_b - limit_a) * load_b
            rows["N−1 load limit gained (MW)"] = f"{gain:+,.1f}"
            rows["Investment per MW gained"] = money(investment / gain, cur) if gain > 0.05 and investment > 0 else "–"
    if abs(a.p_load_mw - b.p_load_mw) > 1e-3 * max(1.0, abs(a.p_load_mw)) or abs(load_a - load_b) > 1e-6 * max(1, load_a):
        rows["Note"] = (f"The load differs ({a.p_load_mw:.1f} → {b.p_load_mw:.1f} MW), so part of the loss "
                        f"change comes from the load, not from the investment.")
    return rows


if __name__ == "__main__":
    from pathlib import Path

    from case_io import add_optional_columns, load_case
    from engine import Settings, run_power_flow

    # IEEE 30 with a capacitor at its weakest bus and a second line next to Line 0
    case = Path(__file__).parent.parent / "cases" / "json" / "ieee30.json"
    a_tables = load_case(case)
    add_optional_columns(a_tables)
    b_tables = {name: df.copy() for name, df in a_tables.items()}
    shunt = b_tables["Shunt"].iloc[[0]].copy()
    shunt[["id", "node", "q_mvar", "name"]] = [len(b_tables["Shunt"]), "Bus 30", -10.0, "Capacitor at Bus 30"]
    b_tables["Shunt"] = pd.concat([b_tables["Shunt"], shunt], ignore_index=True)
    line = b_tables["Line"].iloc[[0]].copy()
    line[["id", "name"]] = [len(b_tables["Line"]), "Line 0 second circuit"]
    b_tables["Line"] = pd.concat([b_tables["Line"], line], ignore_index=True)
    b_tables["Generator"].loc[0, "vm_pu"] += 0.01
    inputs = CostInputs()
    items = investment_items(a_tables, b_tables, inputs)
    print(items.to_string(index=False))
    a, b = run_power_flow(a_tables, Settings()), run_power_flow(b_tables, Settings())
    for name, text in cost_rows(a, b, items["cost"].sum(), inputs, 0.758, 0.80).items():
        print(f"  {name}: {text}")
    expected = 10 * 15_000 + a_tables["Line"].loc[0, "length_km"] * 400_000
    assert abs(items["cost"].sum() - expected) < 1e-6, (items["cost"].sum(), expected)
    assert abs(annuity_factor(8, 30) - 11.2578) < 1e-3
    assert annuity_factor(0, 30) == 30
    print("costs: ok")
