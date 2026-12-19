"""Checks of the input data, before the power flow and when an element is added or edited.

    check_table     problems in one table (or in one new row)
    check_case      problems in the whole case
    missing_parts   tables and columns that are missing (such a file can't be opened)

A problem is (level, text). An "error" means the case cannot be solved with this value;
a "warning" means it can, but the value is unusual or probably a mistake.
"""

import numpy as np
import pandas as pd

from case_io import OPTIONAL_FIELDS, TABLE_FIELDS
from topology import service_flags

# |V| set-points outside the first range are refused, outside the second one they give a warning.
VM_ERROR_RANGE = (0.5, 1.5)
VM_WARNING_RANGE = (0.9, 1.1)

BUS_COLUMNS = ["node", "from_node", "to_node", "hv_node", "lv_node"]
BUS_TYPE_CHOICES = ["auto", "slack", "pv", "pq"]

# The calculation cannot run if one of these is empty or not a number.
NEEDED_NUMBERS = {
    "Node": ["base_kv"],
    "ExternalGrid": ["vm_pu", "va_degree", "p_mw", "q_mvar"],
    "Generator": ["p_mw", "vm_pu", "q_mvar"],
    "Load": ["p_mw", "q_mvar"],
    "Shunt": ["p_mw", "q_mvar", "nom_u_kv", "sections"],
    "Line": ["length_km", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "g_us_per_km"],
    "Transformer": ["sn_mva", "vn_hv_kv", "vn_lv_kv", "vk_percent", "vkr_percent", "pfe_kw", "i0_percent",
                    "shift_degree", "tap_pos", "tap_neutral", "tap_step_percent", "tap_step_degree"],
}


def name_list(names, shown=5):
    """'Line 1, Line 2'; long lists are cut after `shown` names."""
    names = [str(n) for n in names]
    more = f" and {len(names) - shown} more" if len(names) > shown else ""
    return ", ".join(names[:shown]) + more


def check_table(table, df, base_kv):
    """Problems in the rows of one table, as a list of (level, text).

    df may be the whole table or only the rows to check.
    base_kv: {bus name: base voltage in kV} of every bus in the case.
    """
    problems = []
    column_of = {c: df[c].to_numpy() for c in df.columns}      # taken out of pandas once, for speed
    labels = column_of.get("name", np.array([f"{table} {i}" for i in df.index]))
    on = service_flags(df)

    def flag(bad, level, text, everywhere=False):
        """Report the rows where `bad` is True. Elements out of service are skipped unless `everywhere`."""
        bad = np.asarray(bad, dtype=bool)
        if not everywhere:
            bad = bad & on
        if bad.any():
            problems.append((level, f"{name_list(labels[bad])}: {text}"))

    def number(column):
        """A column as numbers; NaN where a cell is empty or not a number, or the column is missing."""
        if column not in column_of:
            return np.full(len(df), np.nan)
        values = column_of[column]
        if values.dtype.kind not in "iuf":                      # not an int or float column
            values = pd.to_numeric(pd.Series(values), errors="coerce").to_numpy()
        return values.astype(float)

    # Buses that don't exist. Also checked for elements out of service.
    for column in BUS_COLUMNS:
        if column in column_of:
            unknown = np.array([bus not in base_kv for bus in column_of[column]], dtype=bool)
            if unknown.any():
                wrong = name_list(list(dict.fromkeys(column_of[column][unknown])))
                flag(unknown, "error", f"{column} refers to a bus that doesn't exist ({wrong}).", everywhere=True)

    for column in NEEDED_NUMBERS.get(table, []):
        if column in column_of:
            flag(~np.isfinite(number(column)), "error", f"{column} is empty or not a number.")
    # Columns with the wrong kind of value, e.g. text where a number belongs. case_io.tidy_columns
    # has already corrected the ones that could be corrected.
    for column, default in {**TABLE_FIELDS[table], **OPTIONAL_FIELDS.get(table, {})}.items():
        if column not in column_of or isinstance(default, str):
            continue
        kind = column_of[column].dtype.kind
        if isinstance(default, bool) and kind != "b":
            flag([not isinstance(v, (bool, np.bool_)) for v in column_of[column]], "error",
                 f"{column} must be true or false.", everywhere=True)
        elif not isinstance(default, bool) and kind not in "iuf":
            flag([isinstance(v, str) for v in column_of[column]], "error",
                 f"{column} has text where a number is needed.", everywhere=True)

    if table == "Node":
        flag(number("base_kv") <= 0, "error", "base_kv must be positive.")
        flag(number("min_vm_pu") >= number("max_vm_pu"), "warning",
             "min_vm_pu is not below max_vm_pu, so the voltage check means nothing there.")
        if "bus_type_override" in column_of:
            flag([t not in BUS_TYPE_CHOICES for t in column_of["bus_type_override"]], "error",
                 f"bus_type_override must be one of {', '.join(BUS_TYPE_CHOICES)}.")

    if table in ("Generator", "ExternalGrid"):
        vm = number("vm_pu")
        lo, hi = VM_ERROR_RANGE
        refused = (vm < lo) | (vm > hi)
        flag(refused, "error", f"the voltage set-point vm_pu ({number_list(vm[refused & on])} pu) is outside "
                               f"{lo}–{hi} pu. It must be in per unit, not kV.")
        lo, hi = VM_WARNING_RANGE
        unusual = ((vm < lo) | (vm > hi)) & ~refused
        flag(unusual, "warning", f"unusual voltage set-point vm_pu ({number_list(vm[unusual & on])} pu).")
        flag(number("min_q_mvar") > number("max_q_mvar"), "error", "min_q_mvar is above max_q_mvar.")

    if table == "Generator":
        p = number("p_mw")
        flag((p < number("min_p_mw")) | (p > number("max_p_mw")), "warning",
             "p_mw is outside min_p_mw–max_p_mw.")

    if table == "Shunt":
        flag(number("nom_u_kv") <= 0, "error", "nom_u_kv must be positive.")
        sections = number("sections")
        flag((sections < 0) | (sections > number("maximum_sections")), "warning",
             "sections is outside 0–maximum_sections.")

    if table == "Line":
        flag(column_of["from_node"] == column_of["to_node"], "error", "both ends are at the same bus.")
        flag(number("length_km") <= 0, "error", "length_km must be positive.")
        flag((number("r_ohm_per_km") == 0) & (number("x_ohm_per_km") == 0), "error",
             "r and x are both zero. A line needs a series impedance.")
        flag(number("r_ohm_per_km") < 0, "warning", "negative resistance.")
        kv_from = np.array([base_kv.get(bus, np.nan) for bus in column_of["from_node"]], dtype=float)
        kv_to = np.array([base_kv.get(bus, np.nan) for bus in column_of["to_node"]], dtype=float)
        both_known = np.isfinite(kv_from) & np.isfinite(kv_to)
        flag((kv_from != kv_to) & both_known, "warning", "its two buses have different base voltages. "
                                          "Use a transformer between two voltage levels.")

    if table == "Transformer":
        flag(column_of["hv_node"] == column_of["lv_node"], "error", "both sides are at the same bus.")
        for column in ["sn_mva", "vn_hv_kv", "vn_lv_kv"]:
            flag(number(column) <= 0, "error", f"{column} must be positive.")
        vk, vkr = number("vk_percent"), number("vkr_percent")
        flag(vk == 0, "error", "vk_percent is zero. A transformer needs a series impedance.")
        flag(np.abs(vkr) > np.abs(vk), "error", "vkr_percent is larger than vk_percent.")
        # magnetizing branch: the iron losses cannot be more than the total no-load power
        no_load_kw = np.abs(number("i0_percent")) / 100 * number("sn_mva") * 1000
        flag(number("pfe_kw") > no_load_kw * (1 + 1e-9), "error",
             "pfe_kw is larger than the no-load power given by i0_percent.")
        flag([side not in ("hv", "lv") for side in column_of["tap_side"]], "error", "tap_side must be hv or lv.")
        tap = number("tap_pos")
        flag((tap < number("min_tap")) | (tap > number("max_tap")), "warning",
             "tap_pos is outside min_tap–max_tap.")
        n_tap = 1 + (tap - number("tap_neutral")) * number("tap_step_percent") / 100
        flag(n_tap <= 0, "error", "the tap position gives a zero or negative turns ratio.")
        # The course's formula has no tap_step_degree; network.py reads it as pandapower does.
        flag((number("tap_step_degree") != 0) & (tap != number("tap_neutral")) & (number("tap_step_percent") != 0),
             "warning", "tap_step_degree is not zero, which the course's formula doesn't allow for. It is "
             "taken as the angle of each tap step's voltage, so the tap also turns the transformer a little "
             "(as in pandapower's data model, which the format follows).")
        for rated, bus in [("vn_hv_kv", "hv_node"), ("vn_lv_kv", "lv_node")]:
            ratio = number(rated) / np.array([base_kv.get(b, np.nan) for b in column_of[bus]], dtype=float)
            flag((ratio < 0.7) | (ratio > 1.3), "warning",
                 f"{rated} is more than 30% away from the base voltage of {bus}.")

    return problems


def number_list(values, shown=3):
    """'1.2, 154' for use inside a message."""
    return name_list([f"{v:g}" for v in values], shown)


def missing_parts(tables):
    """Texts about tables and columns the program can't do without. Empty if all are there."""
    texts = []
    for table, fields in TABLE_FIELDS.items():
        if table not in tables:
            texts.append(f"The table {table} is missing.")
            continue
        missing = [c for c in fields if c not in tables[table].columns and needed_column(c)]
        if missing:
            texts.append(f"{table}: missing column{'s' if len(missing) > 1 else ''} {', '.join(missing)}.")
    if not texts and len(tables["Network"]) != 1:
        texts.append("The table Network must have one row.")
    return texts


def check_case(tables):
    """Problems in the whole case, as a list of (level, text)."""
    # Without these nothing else can be checked.
    problems = [("error", text) for text in missing_parts(tables)]
    if problems:
        return problems

    network = tables["Network"]
    for column in ["base_mva", "f_hz"]:
        value = pd.to_numeric(network[column], errors="coerce")
        if len(value) != 1 or not value.iloc[0] > 0:
            problems.append(("error", f"Network: {column} must be one positive number."))

    node = tables["Node"]
    if len(node) == 0:
        return problems + [("error", "The case has no buses.")]
    repeated = node["name"][node["name"].duplicated()].unique()
    if len(repeated):
        problems.append(("error", f"More than one bus is called {name_list(repeated)}. "
                                  f"Bus names must be different."))

    base_kv = dict(zip(node["name"], pd.to_numeric(node["base_kv"], errors="coerce")))
    for table in TABLE_FIELDS:
        if table != "Network" and len(tables[table]):
            problems += check_table(table, tables[table], base_kv)

    # Several sources at one bus that want different voltages: only one of them can be held.
    setpoints = {}                           # bus -> the different vm_pu values asked for there
    for table in ("Generator", "ExternalGrid"):
        df = tables[table]
        for bus, vm, on in zip(df["node"], df["vm_pu"], service_flags(df)):
            if on:
                setpoints.setdefault(bus, set()).add(vm)
    for bus, values in setpoints.items():
        if len(values) > 1:
            problems.append(("warning", f"The sources at {bus} have different voltage set-points. Only one can "
                                        f"be held: an external grid's if there is one, otherwise the last "
                                        f"generator's in the case."))
    return problems


def needed_column(column):
    """False for the columns the program can do without: ids, notes and limits."""
    return column not in {"id", "schema_version", "node_type", "bus_type", "min_vm_pu", "max_vm_pu",
                          "min_p_mw", "max_p_mw", "min_q_mvar", "max_q_mvar", "max_i_ka", "min_tap",
                          "max_tap", "maximum_sections", "tap_changer_type", "in_service"}


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    # The five cases have no errors. Any warning printed here is about the case data itself.
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        problems = check_case(load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json"))
        print(f"{case}: {len(problems)} problems")
        for level, text in problems:
            print(f"   [{level}] {text}")
