import json
from pathlib import Path

import pandas as pd


def load_case(path):
    """Read a case JSON file and return {table name: DataFrame}."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    tables = {}
    for name, columns in data.items():
        tables[name] = pd.DataFrame(columns)
    return tables


if __name__ == "__main__":
    pd.set_option("display.max_columns", None)
    pd.set_option("display.width", 250)

    case_path = Path(__file__).parent.parent / "cases" / "json" / "ieee14.json"
    tables = load_case(case_path)

    print(list(tables.keys()))
    print(tables["Node"])
    print(tables["Transformer"])