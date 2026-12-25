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


EXCEL_SUFFIXES = (".xlsx", ".xlsm")
NEED_OPENPYXL = "Excel files need the openpyxl package. Install it with: pip install openpyxl"


def load_case(path):
    """Read a case file, JSON or Excel, and return {table name: DataFrame}.

    In an Excel workbook every table is a sheet with the same name and the same columns as in
    the JSON file, like the course's workbooks in cases/excel.
    """
    path = Path(path)
    if path.suffix.lower() in EXCEL_SUFFIXES:
        return fill_empty_tables(load_excel(path))
    with open(path, encoding="utf-8-sig") as f:    # -sig: also a file that starts with a byte-order mark
        data = json.load(f)

    tables = {}
    for name, columns in data.items():
        tables[name] = pd.DataFrame(columns)
    return fill_empty_tables(tables)


def empty_table(name):
    """A table of the format with no rows, its columns of the right kind (numbers, text, true/false)."""
    fields = TABLE_FIELDS[name]
    kind = {bool: bool, str: object, int: "int64", float: float}
    return pd.DataFrame({column: pd.Series(dtype=kind[type(default)]) for column, default in fields.items()})


def fill_empty_tables(tables):
    """A case without loads, shunts, ... may leave out that table or give it no columns. Only Network
    and Node can't be left out (checks.missing_parts says so); the others become empty tables."""
    for name in TABLE_FIELDS:
        if name in ("Network", "Node"):
            continue
        if name not in tables or (len(tables[name]) == 0 and not set(TABLE_FIELDS[name]) <= set(tables[name].columns)):
            tables[name] = empty_table(name)
    return tables


def load_excel(path):
    """Read a case workbook: one sheet per table. Empty cells become NaN, as null does in JSON."""
    try:
        sheets = pd.read_excel(path, sheet_name=None, engine="openpyxl")
    except ImportError as error:
        raise ImportError(NEED_OPENPYXL) from error
    tables = {}
    for name, df in sheets.items():
        # A workbook edited in Excel can have rows and columns that only look used
        keep = [not (str(c).startswith("Unnamed:") and df[c].isna().all()) for c in df.columns]
        tables[str(name).strip()] = df.loc[:, keep].dropna(how="all").reset_index(drop=True)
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


def tables_to_save(tables, keep_results):
    """The tables as they are saved: without the optional columns that were never used, and
    without the reference results (Result_... tables) unless keep_results is True, because those
    belong to the original case, not to an edited one."""
    saved = {}
    for name, df in tables.items():
        if name.startswith("Result_") and not keep_results:
            continue
        unused = [column for column, value in OPTIONAL_FIELDS.get(name, {}).items()
                  if column in df.columns and (df[column] == value).all()]
        saved[name] = df.drop(columns=unused)       # never used: keep to the course's format
    return saved


def as_columns(tables):
    """Tables as JSON can hold them: {table: {column: [values]}}, the course's format."""
    data = {}
    for name, df in tables.items():
        columns = {}
        for column in df.columns:
            values = df[column].tolist()          # plain Python numbers, which json can write
            # JSON has no NaN, so an empty cell is written as null
            columns[column] = [None if isinstance(v, float) and math.isnan(v) else v for v in values]
        data[name] = columns
    return data


def save_case(tables, path, keep_results=False):
    """Write a case in the same format as the course's cases: JSON, or an Excel workbook if the
    file name ends in .xlsx."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        save_excel(tables_to_save(tables, keep_results), path)
        return
    data = as_columns(tables_to_save(tables, keep_results))
    text = json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def save_excel(tables, path):
    """One sheet per table, like the course's workbooks. NaN becomes an empty cell."""
    try:
        import openpyxl  # noqa: F401  (pandas needs it; checked first so no empty file is left)
    except ImportError as error:
        raise ImportError(NEED_OPENPYXL) from error
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in tables.items():
            df.to_excel(writer, sheet_name=name, index=False)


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

    # The course's workbooks must give the same case as its JSON files, and so must a saved workbook.
    def same_values(a, b):
        if list(a) != list(b):
            return False
        for name in a:
            x, y = a[name], b[name]
            if list(x.columns) != list(y.columns) or len(x) != len(y):
                return False
            for column in x.columns:
                u, v = x[column], y[column]
                numbers = [pd.api.types.is_numeric_dtype(w) and not pd.api.types.is_bool_dtype(w) for w in (u, v)]
                if all(numbers):
                    if (u.isna() != v.isna()).any() or (u - v).abs().max() > 1e-12 * max(1.0, u.abs().max()):
                        return False
                elif not ((u == v) | (u.isna() & v.isna())).all():
                    return False
        return True

    excel_folder = case_path.parent.parent / "excel"
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        from_json = load_case(case_path.parent / f"{case}.json")
        from_excel = load_case(excel_folder / f"{case}.xlsx")
        with tempfile.TemporaryDirectory() as folder:
            copy_path = Path(folder) / "copy.xlsx"
            save_case(from_json, copy_path, keep_results=True)
            again = load_case(copy_path)
        print(f"{case}: workbook same as JSON: {same_values(from_json, from_excel)}, "
              f"saved as a workbook and opened again: {same_values(from_json, again)}")
