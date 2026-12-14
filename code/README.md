# PowerFlow IQ

EE471 Power System Analysis I, 2026–2027 Fall term project.

This program solves the AC power flow of a power system case with the Newton–Raphson method in polar form, and has a graphical user interface. Cases are read from the course's JSON input format.

For every case it reports:
- the voltage magnitude at each bus (pu)
- the voltage angle at each bus (degrees)
- the total active power losses (MW)
- the total reactive power losses (MVAr)

## Running the program

### Windows executable
`release/PowerFlowFirstReview.exe` is the build shown at the first review (8 Dec), with the old Tkinter interface. The current version runs from the source code (below) until the final executable, `release/PowerFlowIQ.exe`, is built.

Double-click the `.exe`. Python is not needed. The first start takes a few seconds while the program unpacks itself.

If Windows shows "Windows protected your PC", choose **More info → Run anyway**.

### From the source code
Requirements:
- Python 3.11 or higher
- the packages in `requirements.txt`: `numpy`, `scipy`, `pandas`, `PySide6`, `matplotlib`

From the `code` folder:
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```
`python main.py ../cases/json/ieee14.json` opens a case straight away.

## Using the program
1. **File → Open case** (Ctrl+O) opens a case file, for example `cases/json/ieee14.json`. A JSON file can also be dropped on the window.
2. **Case data** shows the input tables, one tab per table (Node, ExternalGrid, Generator, Load, Shunt, Line, Transformer). Click a column header to sort. Ctrl+C copies the selected cells, ready to paste into Excel.
   - **Editing:** double-click a cell (or start typing) to change it. Numbers are checked. Bus references (`node`, `from_node`, `hv_node`, ...) are picked from a list of the existing buses. Grey columns can't be edited: ids, bus names (other tables refer to them) and Node's `bus_type` and `node_type` (the solver works the bus types out from the elements).
   - **In service:** tick or untick the checkbox of a bus, line or transformer. Lines and transformers out of service are left out of Ybus. Buses out of service are not handled by the engine yet; the Messages panel warns about them.
   - Every change is logged in Messages, the window title gets a `*`, and an orange **OUT OF DATE** badge shows that the results no longer match the case until you run it again. Edits are not saved to the file yet.
3. **Newton-Raphson Solver:**
   - **Tolerance (pu)** is the convergence limit for the largest power mismatch. The default is 1e-6 pu.
   - **Max iterations** is the iteration limit.
   - **Voltage limits (pu):** *From case* uses each bus's `min_vm_pu` and `max_vm_pu` from the case file (0.95–1.05 pu where the case has none). *Manual* applies the two values on the right to every bus.
4. **Run power flow** (or F5) solves the case. The **Results** box has four tabs:
   - **Summary:** tiles with the status, iterations, max mismatch, solution time, total P and Q losses, the lowest and highest |V|, and the number of voltage violations
   - **Buses:** the type, |V|, angle and voltage limits of every bus. A bus outside its limits has its |V| and status (Overvoltage or Undervoltage) in red. *Show violations only* hides the other buses.
   - **Profiles:** |V| (with the limits) and angle plotted against the buses. Hover over a bus to read its values. The toolbar zooms, pans and saves the plot as PNG, PDF or SVG.
   - **Convergence:** the largest mismatch at each iteration
5. The **status line** at the bottom left shows CONVERGED (green) or NOT CONVERGED (red), with the iterations, max mismatch and time. A red alarm next to it shows the number of voltage violations.
6. The **Messages** panel lists every info, warning and error message, newest at the bottom. Right-click a message to copy it or to clear the list. Errors also open a message window.

## Files in `code`

| File | Contents |
|---|---|
| `case_io.py` | `load_case`: reads a JSON case into one pandas DataFrame per table |
| `network.py` | `bus_index`, `build_branch_ybus`, `shunt_admittances`, `build_ybus`: network model and bus admittance matrix (sparse). `bus_data`: bus types, specified P and Q, starting voltages |
| `solver.py` | `power_injections`, `mismatch`, `jacobian_pattern`, `jacobian_sparse`, `newton_raphson`: the polar Newton–Raphson solver. `jacobian` builds the same Jacobian element by element with the textbook loops; it is kept so that the self-check can compare the two |
| `results.py` | `total_losses`, `bus_table`: post-processing of the solution |
| `engine.py` | `run_power_flow(tables, settings)`: the one call between the calculation modules and the user interface. Returns a `PowerFlowResult` with the results, stage timings, voltage-limit check and messages |
| `main.py` | Starts the program |
| `ui/main_window.py` | Main window (PySide6) |
| `ui/table_model.py` | Shows a DataFrame in a sortable, copyable, editable table |
| `ui/messages_panel.py` | Messages panel |
| `ui/plots.py` | \|V\| and angle profile plots |
| `ui/summary.py` | Summary tab (the tiles) |
| `ui/theme.py` | Colours and stylesheet of the whole program |

The calculation modules do not depend on the user interface. The user interface calls only `engine.run_power_flow`; the engine decides what the messages say and the user interface displays them.

Running `network.py`, `solver.py`, `results.py` or `engine.py` directly runs a check against the reference results stored in the five IEEE case files. `solver.py` also checks that `jacobian_sparse` gives the same matrix as `jacobian`.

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

**Ybus** is stored as a sparse matrix (scipy CSR). Each branch stamp is collected as (row, column, value), and stamps on the same position are added up when the matrix is built. In IEEE 300, 1118 of the 90,000 entries are nonzero (1.2%).

**Bus types** are derived from the connected elements:
- a bus with an external grid is the slack bus
- a bus with a generator is a PV bus
- all other buses are PQ buses

**Newton–Raphson:**
- The unknowns are the voltage angles of all non-slack buses and the voltage magnitudes of the PQ buses.
- The solver starts from a flat start, with the set-point magnitudes at the PV and slack buses and the slack angle from the case.
- It stops when the largest mismatch in pu is below the tolerance.
- The Jacobian is built only from the nonzero entries of Ybus: each J1–J4 formula is evaluated once for all of them, and the result is a sparse matrix. ∂P_i/∂θ_k and the other derivatives are zero unless buses i and k are connected, so J has the same pattern as Ybus (IEEE 300: 3736 entries of 280,900).
- Where each value goes in J depends only on Ybus and the bus types, not on the voltages. `jacobian_pattern` works it out once per solve, and each iteration only computes the values. This is still the exact Newton–Raphson Jacobian, recomputed in every iteration.
- Each iteration solves J · Δx = mismatch with a sparse LU factorisation (`scipy.sparse.linalg.spsolve`).
- If it doesn't converge, it reports whether it diverged or only needs more iterations, and names the bus with the largest mismatch at the iteration that came closest to a solution. It stops early, as diverged, when the largest mismatch grows past 10⁴ times its starting value or J becomes singular after the first iteration. A J that is singular from the start means a bus or a group of buses has no path to the slack.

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

With the sparse Ybus and Jacobian, IEEE 300 solves in about 10 ms in total (`python engine.py`), against about 160 ms with the dense matrices and element-by-element Jacobian of the first-review version.

## Building the executable
From the `code` folder, with the virtual environment active:
```
pip install pyinstaller
pyinstaller --onefile --windowed --name PowerFlowIQ main.py
```
The executable is created in `code/dist`. Copy it to `release/`, because `dist/` is excluded from the repository.

## Planned
- Adding and editing network components in the user interface
