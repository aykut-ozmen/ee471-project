import json
import math
from pathlib import Path

import pandas as pd

# The input tables and their columns (EE471 Case Data Format), with the value a new element
# starts from. A column in this list must be present in a case file, except the optional ones.
TABLE_FIELDS = {
    "Network": {"schema_version": "v2", "name": "New case", "base_mva": 100.0, "f_hz": 50.0},
    "Node": {"id": 0, "name": "", "base_kv": 154.0, "node_type": "b", "bus_type": "pq",
             "min_vm_pu": 0.95, "max_vm_pu": 1.05, "in_service": True},
    "ExternalGrid": {"id": 0, "node": "", "vm_pu": 1.0, "va_degree": 0.0, "min_p_mw": -1000.0,
                     "max_p_mw": 1000.0, "min_q_mvar": -1000.0, "max_q_mvar": 1000.0, "name": ""},
    "Generator": {"id": 0, "node": "", "p_mw": 50.0, "vm_pu": 1.0, "min_p_mw": 0.0, "max_p_mw": 100.0,
                  "min_q_mvar": -50.0, "max_q_mvar": 50.0, "name": ""},
    "Load": {"id": 0, "node": "", "p_mw": 10.0, "q_mvar": 3.0, "name": ""},
    "Shunt": {"id": 0, "node": "", "p_mw": 0.0, "q_mvar": -10.0, "nom_u_kv": 154.0, "sections": 1,
              "maximum_sections": 1, "name": ""},
    "Line": {"id": 0, "from_node": "", "to_node": "", "length_km": 10.0, "r_ohm_per_km": 0.06,
             "x_ohm_per_km": 0.4, "c_nf_per_km": 9.0, "g_us_per_km": 0.0, "max_i_ka": 0.8,
             "in_service": True, "name": ""},
    "Transformer": {"id": 0, "hv_node": "", "lv_node": "", "sn_mva": 100.0, "vn_hv_kv": 154.0,
                    "vn_lv_kv": 34.5, "vk_percent": 12.0, "vkr_percent": 0.5, "pfe_kw": 0.0,
                    "i0_percent": 0.0, "shift_degree": 0.0, "tap_side": "hv", "tap_pos": 0,
                    "tap_neutral": 0, "min_tap": -8, "max_tap": 8, "tap_step_percent": 1.25,
                    "tap_step_degree": 0.0, "tap_changer_type": "ratio", "in_service": True, "name": ""},
}

# Extra columns of this program, which are not in the course's data format. They are added with
# these values when a case is opened, and saved only if a value was changed.
#   bus_type_override  type of the bus set by the user: auto, slack, pv or pq
#   p_mw, q_mvar       what an external grid injects when it is not the slack
#   q_mvar             Q of a generator when its bus is PQ
OPTIONAL_FIELDS = {
    "Node": {"bus_type_override": "auto"},
    "ExternalGrid": {"p_mw": 0.0, "q_mvar": 0.0, "in_service": True},
    "Generator": {"q_mvar": 0.0, "in_service": True},
    "Load": {"in_service": True},
    "Shunt": {"in_service": True},
}


def load_case(path):
    """Read a case JSON file and return {table name: DataFrame}."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    tables = {}
    for name, columns in data.items():
        tables[name] = pd.DataFrame(columns)
    return tables


def tidy_columns(tables):
    """Give every column the kind of value it should have. Changes the tables themselves.

    Numbers written as text ("21.7") become numbers, true/false written as text or as 1/0 becomes
    True/False, and bus names become text. A column with anything else in it is left as it is,
    and checks.py then reports it.
    """
    flags = {"true": True, "1": True, "1.0": True, "false": False, "0": False, "0.0": False}
    for name, fields in TABLE_FIELDS.items():
        for column, default in {**fields, **OPTIONAL_FIELDS.get(name, {})}.items():
            if name not in tables or column not in tables[name].columns:
                continue
            values = tables[name][column]
            if isinstance(default, bool):
                if values.dtype != bool:
                    as_flags = values.map(lambda v: flags.get(str(v).lower()))
                    if as_flags.notna().all():
                        tables[name][column] = as_flags.astype(bool)
            elif isinstance(default, str):
                if pd.api.types.is_numeric_dtype(values) and values.notna().all():
                    tables[name][column] = values.map(lambda v: str(int(v)) if v == int(v) else str(v))
            elif not pd.api.types.is_numeric_dtype(values):
                numbers = pd.to_numeric(values, errors="coerce")
                if (numbers.notna() | values.isna()).all():
                    tables[name][column] = numbers.astype(float)


def add_optional_columns(tables):
    """Add the OPTIONAL_FIELDS columns that the case does not have, and tidy the other columns
    (see tidy_columns). Changes the tables themselves."""
    tidy_columns(tables)
    for name, fields in OPTIONAL_FIELDS.items():
        for column, value in fields.items():
            if column not in tables[name].columns:
                # pd.Series with a dtype, so that an empty table also gets the right kind of column
                tables[name][column] = pd.Series([value] * len(tables[name]), dtype=type(value),
                                                 index=tables[name].index)


def empty_case(name, base_mva, f_hz):
    """A new case without any elements."""
    tables = {}
    for table, fields in TABLE_FIELDS.items():
        tables[table] = pd.DataFrame({c: pd.Series(dtype=type(v)) for c, v in fields.items()})
    tables["Network"] = pd.DataFrame({"schema_version": ["v2"], "name": [name],
                                      "base_mva": [base_mva], "f_hz": [f_hz]})
    return tables


def save_case(tables, path, keep_results=False):
    """Write a case to a JSON file in the same format as the course's cases.

    The reference results (Result_... tables) are left out unless keep_results is True: they
    belong to the original case, not to an edited one.
    """
    data = {}
    for name, df in tables.items():
        if name.startswith("Result_") and not keep_results:
            continue
        columns = {}
        for column in df.columns:
            values = df[column].tolist()          # plain Python numbers, which json can write
            if column in OPTIONAL_FIELDS.get(name, {}):
                if all(v == OPTIONAL_FIELDS[name][column] for v in values):
                    continue                      # never used: keep to the course's format
            # JSON has no NaN, so an empty cell is written as null
            columns[column] = [None if isinstance(v, float) and math.isnan(v) else v for v in values]
        data[name] = columns
    text = json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    import tempfile

    pd.set_option("display.max_columns", None)
    pd.set_option("display.width", 250)

    case_path = Path(__file__).parent.parent / "cases" / "json" / "ieee14.json"
    tables = load_case(case_path)

    print(list(tables.keys()))
    print(tables["Node"])
    print(tables["Transformer"])

    # Saving and opening a case again must give back the same tables.
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(case_path.parent / f"{case}.json")
        with tempfile.TemporaryDirectory() as folder:
            copy_path = Path(folder) / "copy.json"
            with_extras = {name: df.copy() for name, df in tables.items()}
            add_optional_columns(with_extras)
            save_case(with_extras, copy_path, keep_results=True)
            again = load_case(copy_path)
        same = list(again) == list(tables) and all(again[name].equals(tables[name]) for name in tables)
        print(f"{case}: saved and opened again, identical: {same}")
