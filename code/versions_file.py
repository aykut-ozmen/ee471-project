"""The versions kept on the Compare page, in a file, so that they are still there after the program was closed.

    save_versions(versions, path)     name, case, settings and voltages of every version
    read_versions(path)               the same back, as StoredVersion objects
    solve_again(stored)               (PowerFlowResult, True if it is the solution that was stored)

Only the case and the settings are needed to get a result back: it is worked out again, which takes
milliseconds. The voltages are stored to check that it is the same solution, and to start from if a
flat start doesn't lead to it (an outage that was solved from its base case, for example).
"""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np
import pandas as pd

from case_io import add_optional_columns, as_columns, fill_empty_tables, tables_to_save
from engine import PowerFlowResult, Settings, run_power_flow
from load_sweep import Snapshot

FORMAT = 1                # changes when an older program could not read the file any more
SAME_PU = 1e-4            # |V| this close (pu) is the same solution


@dataclass
class StoredVersion:
    name: str
    case_file: str            # the file the case was opened from; "" for a new case
    settings: Settings
    tables: dict
    solution: Snapshot        # None for a run without a solution


def save_versions(versions, path):
    """Write the versions (name, tables, result, settings, path) to one JSON file. The old file is
    replaced only once the new one is complete."""
    def numbers(values):                                   # JSON has no NaN (a bus that was not solved)
        return [None if np.isnan(v) else float(v) for v in values]

    data = []
    for v in versions:
        r = v.result
        data.append({
            "name": v.name, "case_file": "" if v.path is None else str(v.path), "settings": asdict(v.settings),
            "tables": as_columns(tables_to_save(v.tables, keep_results=False)),
            "solution": {"vm_pu": numbers(r.vm_pu), "va_deg": numbers(r.va_deg), "bus_types": list(r.bus_types),
                         "q_limit": list(r.q_limit)} if r.converged else None})
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(path.name + ".part")
    unfinished.write_text(json.dumps({"format": FORMAT, "versions": data}, allow_nan=False), encoding="utf-8")
    os.replace(unfinished, path)


def read_versions(path):
    """The versions in a file, or an empty list if there is no file. Raises ValueError if it can't be read."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["format"] != FORMAT:
            raise ValueError(f"format {data['format']}")
        known = {f.name for f in fields(Settings)}
        versions = []
        for v in data["versions"]:
            tables = fill_empty_tables({name: pd.DataFrame(columns) for name, columns in v["tables"].items()})
            add_optional_columns(tables)
            s = v["solution"]
            solution = None if s is None else Snapshot(
                list(tables["Node"]["name"]), np.array(s["vm_pu"], dtype=float), np.array(s["va_deg"], dtype=float),
                s["bus_types"], s["q_limit"])
            versions.append(StoredVersion(v["name"], v["case_file"], Settings(**{k: x for k, x in v["settings"].items()
                                                                                if k in known}), tables, solution))
        return versions
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise ValueError(f"{path.name} is damaged ({error})") from error


def is_solution(result: PowerFlowResult, solution):
    """True if the result has the stored voltages at every bus."""
    if solution is None or not result.converged:
        return solution is None and not result.converged
    return np.allclose(result.vm_pu, solution.vm_pu, rtol=0, atol=SAME_PU, equal_nan=True)


def solve_again(stored):
    """Run a stored version again, from a flat start and, if that ends somewhere else, from its voltages."""
    result = run_power_flow(stored.tables, stored.settings)
    if not is_solution(result, stored.solution) and stored.solution is not None:
        from_there = run_power_flow(stored.tables, stored.settings, start=stored.solution)
        if from_there.converged:
            result = from_there
    return result, is_solution(result, stored.solution)


if __name__ == "__main__":
    import tempfile
    from types import SimpleNamespace

    from case_io import load_case

    # The five cases, one without a solution and one with a bus out of service, saved and solved again.
    kept = []
    for case, settings in [("ieee14", Settings()), ("ieee30", Settings(enforce_q_limits=True)), ("ieee57", Settings()),
                           ("ieee118", Settings(load_scale=1.1, gen_scale=1.1)), ("ieee300", Settings()),
                           ("ieee30", Settings(enforce_q_limits=True, load_scale=1.6, gen_scale=1.6))]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        add_optional_columns(tables)
        if case == "ieee57":
            tables["Node"].loc[32, "in_service"] = False
        kept.append(SimpleNamespace(name=f"{case} x {settings.load_scale:g}", tables=tables, settings=settings, path=None,
                                    result=run_power_flow(tables, settings)))
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "versions.json"
        save_versions(kept, file)
        back = read_versions(file)
        print(f"{len(back)} versions, {file.stat().st_size / 1e6:.1f} MB")
    for old, new in zip(kept, back):
        result, same = solve_again(new)
        assert same and new.settings == old.settings and new.name == old.name, old.name
        print(f"{new.name}: {'converged' if result.converged else 'no solution'}, the same as before: {same}, "
              f"P losses {old.result.p_loss_mw:.6f} and {result.p_loss_mw:.6f} MW")
    print("versions_file: ok")
