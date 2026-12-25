"""The results of a run as tables to save: an Excel workbook with one sheet per table, or one CSV
file per table.

    save_results(result, settings, "ieee30 results.xlsx")   -> [the file written]
    save_results(result, settings, "ieee30 results.csv")    -> ieee30 results_summary.csv,
                                                               ..._buses.csv, ..._branches.csv, ...

The Ybus table has the same columns as NovaSIM's Ybus export (Experiment 1), one row per nonzero
element, so the two can be put side by side in Excel and compared.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from case_io import NEED_OPENPYXL


def summary_table(result, settings=None):
    """The main numbers of a run, one per row: quantity, value, unit."""
    rows = [("Case", result.case_name, ""),
            ("Status", "Converged" if result.converged else "Not converged", ""),
            ("Iterations", result.iterations, ""),
            ("Solves (Q limits)", result.n_solves, ""),
            ("Largest mismatch", result.max_mismatch_pu, "pu")]
    if settings is not None:
        manual = settings.manual_vmin_pu is not None
        rows += [("Tolerance", settings.tol_pu, "pu"),
                 ("Max iterations", settings.max_iter, ""),
                 ("Generator Q limits", "enforced" if settings.enforce_q_limits else "not enforced", ""),
                 ("Voltage limits", f"{settings.manual_vmin_pu:.3f}-{settings.manual_vmax_pu:.3f} for every bus"
                  if manual else "from the case", "pu")]
    rows += [("Load scale", result.load_scale, ""),
             ("Generator P scale", result.gen_scale, ""),
             ("Base power", result.base_mva, "MVA")]
    if result.converged:
        over, under = result.count_violations()
        k_min, k_max = int(np.nanargmin(result.vm_pu)), int(np.nanargmax(result.vm_pu))
        rows += [("Generation P", float(np.nansum(result.p_gen_mw)), "MW"),
                 ("Generation Q", float(np.nansum(result.q_gen_mvar)), "MVAr"),
                 ("Load supplied P", result.p_load_mw, "MW"),
                 ("Load supplied Q", result.q_load_mvar, "MVAr"),
                 ("Losses P", result.p_loss_mw, "MW"),
                 ("Losses Q", result.q_loss_mvar, "MVAr"),
                 ("Lowest |V|", f"{result.vm_pu[k_min]:.6f} at {result.bus_names[k_min]}", "pu"),
                 ("Highest |V|", f"{result.vm_pu[k_max]:.6f} at {result.bus_names[k_max]}", "pu"),
                 ("Overvoltages", over, "buses"),
                 ("Undervoltages", under, "buses"),
                 ("Overloaded branches", result.count_overloads(), ""),
                 ("Reactive power reserve", result.q_reserve_mvar, "MVAr")]
    rows.append(("Solution time", 1000 * result.total_time_s, "ms"))
    return pd.DataFrame(rows, columns=["quantity", "value", "unit"])


def ybus_table(result):
    """Nonzero elements of Ybus, in pu, with NovaSIM's columns. Empty if the run didn't converge."""
    columns = ["row_bus_id", "row_bus_name", "column_bus_id", "column_bus_name", "real", "imaginary"]
    net = result.network
    if net is None:
        return pd.DataFrame(columns=columns)
    ids = dict(zip(net.tables["Node"]["name"], net.tables["Node"]["id"]))
    Y = net.Ybus.tocoo()
    order = np.lexsort((Y.col, Y.row))                  # row by row, as NovaSIM writes it
    rows, cols, values = Y.row[order], Y.col[order], Y.data[order]
    names = [result.bus_names[k] for k in net.on]
    return pd.DataFrame({
        "row_bus_id": [ids.get(names[r]) for r in rows], "row_bus_name": [names[r] for r in rows],
        "column_bus_id": [ids.get(names[c]) for c in cols], "column_bus_name": [names[c] for c in cols],
        "real": values.real, "imaginary": values.imag})


def result_tables(result, settings=None):
    """{name: DataFrame} of everything that is saved."""
    tables = {"summary": summary_table(result, settings)}
    if result.converged:
        tables["buses"] = result.bus_table()
        if result.branch_flows is not None:
            tables["branches"] = result.branch_flows
    if result.mismatch_history:
        history = pd.DataFrame({"solve": result.history_solve, "max_mismatch_pu": result.mismatch_history})
        history.insert(1, "iteration", history.groupby("solve").cumcount())
        tables["convergence"] = history
    tables["ybus"] = ybus_table(result)
    tables["messages"] = pd.DataFrame([(m.level, m.text) for m in result.messages], columns=["level", "text"])
    return tables


def save_results(result, settings, path):
    """Save to an .xlsx workbook, or to one .csv file per table (name_summary.csv, ...).
    Returns the paths written."""
    path = Path(path)
    tables = result_tables(result, settings)
    if path.suffix.lower() == ".xlsx":
        try:
            import openpyxl  # noqa: F401  (checked first, so that no empty file is left)
        except ImportError as error:
            raise ImportError(NEED_OPENPYXL) from error
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for name, df in tables.items():
                df.to_excel(writer, sheet_name=name.capitalize(), index=False)
        return [path]
    written = []
    for name, df in tables.items():
        file = path.with_name(f"{path.stem}_{name}.csv")
        df.to_csv(file, index=False, encoding="utf-8-sig")   # with a BOM, so that Excel reads "°" and "|V|"
        written.append(file)
    return written


def save_table(table, path):
    """One table of results (N-1 sweep, load sweep, ...) as .xlsx or .csv. Returns the path written."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        try:
            import openpyxl  # noqa: F401
        except ImportError as error:
            raise ImportError(NEED_OPENPYXL) from error
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            table.to_excel(writer, index=False)
            sheet = writer.sheets["Sheet1"]
            for cells in sheet.columns:                       # as wide as the longest text, within reason
                longest = max((len(str(cell.value)) for cell in cells if cell.value is not None), default=8)
                sheet.column_dimensions[cells[0].column_letter].width = min(longest + 2, 60)
    else:
        table.to_csv(path, index=False, encoding="utf-8-sig")
    return path


if __name__ == "__main__":
    # Check the Ybus table against NovaSIM's export of IEEE 30 (Experiment 1), if it is there.
    import sys
    from case_io import load_case
    from engine import Settings, run_power_flow
    here = Path(__file__).parent
    result = run_power_flow(load_case(here.parent / "cases" / "json" / "ieee30.json"), Settings())
    tables = result_tables(result, Settings())
    print({name: df.shape for name, df in tables.items()})
    novasim = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if novasim is not None and novasim.exists():
        theirs = pd.read_csv(novasim).iloc[:, :6]
        ours = tables["ybus"]
        merged = ours.merge(theirs, on=["row_bus_name", "column_bus_name"], how="outer", suffixes=("", "_novasim"))
        difference = np.hypot(merged["real"] - merged["real_novasim"], merged["imaginary"] - merged["imaginary_novasim"])
        print(f"Ybus against NovaSIM: {len(ours)} and {len(theirs)} nonzeros, "
              f"{int(difference.isna().sum())} only in one of them, largest difference {difference.max():.2e} pu")
