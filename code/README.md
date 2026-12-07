# Power Flow Analysis

EE471 Power System Analysis I, 2026–2027 Fall term project.

This program solves the AC power flow of a power system case with the Newton–Raphson method in polar form, and has a graphical user interface. Cases are read from the course's JSON input format.

For every case it reports:
- the voltage magnitude at each bus (pu)
- the voltage angle at each bus (degrees)
- the total active power losses (MW)
- the total reactive power losses (MVAr)

## Running the program

### Windows executable
Double-click `release/PowerFlow.exe`. Python is not needed. The first start takes a few seconds while the program unpacks itself.

If Windows shows "Windows protected your PC", choose **More info → Run anyway**.

### From the source code
Requirements:
- Python 3.11 or higher (Tkinter is included with the standard Windows installer)
- `numpy`
- `pandas`

From the `code` folder:
```
python -m venv .venv
.venv\Scripts\activate
pip install numpy pandas
python gui.py
```

## Using the program
1. **Load case** opens a case file, for example `cases/json/ieee14.json`.
2. **Case data** shows the input tables. Choose a table (Node, ExternalGrid, Generator, Load, Shunt, Line or Transformer) in the dropdown.
3. **Solver settings:**
   - **Tolerance (pu)** is the convergence limit for the largest power mismatch.
   - **Max iterations** is the iteration limit.
4. **Run power flow** solves the case. The **Results** box shows:
   - whether the solution converged, and in how many iterations
   - the total P and Q losses
   - |V| and the angle of every bus

Invalid settings, a case without a slack bus and non-convergence are each reported in a message window.

## Files in `code`

| File | Contents |
|---|---|
| `case_io.py` | `load_case`: reads a JSON case into one pandas DataFrame per table |
| `network.py` | `bus_index`, `build_branch_ybus`, `shunt_admittances`, `build_ybus`: network model and bus admittance matrix. `bus_data`: bus types, specified P and Q, starting voltages |
| `solver.py` | `power_injections`, `mismatch`, `jacobian`, `newton_raphson`: the polar Newton–Raphson solver |
| `results.py` | `total_losses`, `bus_table`: post-processing of the solution |
| `gui.py` | Tkinter user interface |

The calculation modules do not depend on the user interface.

Running `network.py`, `solver.py` or `results.py` directly runs a check against the reference results stored in the five IEEE case files.

## Modelling
All quantities are converted to per unit:
- The system base is `base_mva`.
- Each bus has its own voltage base, `base_kv`.
- Z_base = base_kv² / base_mva.

**Lines:** π model.
- The series impedance is (r + jx) · length.
- The charging admittance is (g + jωc) · length, split equally between the two ends.

**Transformers:**
- The T model from the data-format document: series impedance from `vk_percent` and `vkr_percent`, and magnetizing admittance from `i0_percent` and `pfe_kw`, both referred to the LV side.
- The T is converted to a π equivalent with a star–delta transformation.
- An ideal t:1 transformer on the HV side represents the off-nominal ratio. It includes the tap position, and mismatches between the rated and the base voltages.
- A phase shift (`shift_degree`, plus `tap_step_degree` per tap step) makes t complex. The admittance stamps use t and conj(t), so phase-shifting transformers are supported.

**Shunts:** y = sections · (p − jq) / base_mva · (base_kv / nom_u_kv)², added to the diagonal of Ybus.

**Bus types** are derived from the connected elements:
- a bus with an external grid is the slack bus
- a bus with a generator is a PV bus
- all other buses are PQ buses

**Newton–Raphson:**
- The unknowns are the voltage angles of all non-slack buses and the voltage magnitudes of the PQ buses.
- The solver starts from a flat start, with the set-point magnitudes at the PV and slack buses and the slack angle from the case.
- It stops when the largest mismatch in pu is below the tolerance.

**Losses:** Ybus is kept in two parts, branches (lines and transformers) and shunts. The total branch loss is the sum of V · conj(Y_branch · V) over all buses.

## Verification
All five provided cases were solved from a flat start with tolerance 1e-8 pu.
- Bus voltage magnitudes and angles agree with the reference results in the case files to better than 1e-8 pu and 1e-6 degrees.
- The losses agree with the reference as shown below.

| Case | Iterations | P loss (MW) | Q loss (MVAr) |
|---|---:|---:|---:|
| IEEE 14 | 4 | 13.393 | 30.122 |
| IEEE 30 | 4 | 17.557 | 32.983 |
| IEEE 57 | 5 | 30.290 | 14.550 |
| IEEE 118 | 4 | 133.170 | −228.032 |
| IEEE 300 | 5 | 424.887 | 577.683 |

## Building the executable
From the `code` folder, with the virtual environment active:
```
pip install pyinstaller
pyinstaller --onefile --windowed --name PowerFlow gui.py
```
The executable is created in `code/dist`. Copy it to `release/`, because `dist/` is excluded from the repository.

## Planned
- Adding and editing network components in the user interface
