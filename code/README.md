# PowerFlow IQ

EE471 Power System Analysis I, 2026–2027 Fall term project.

This program solves the AC power flow of a power system case with the Newton–Raphson method in polar form, and has a graphical user interface. Cases are read from the course's input files, JSON or Excel.

Newton–Raphson is the only solution method. The project definition first asked for a choice of method; the professor dropped that requirement on 13 Dec 2026 (see `docs/feedback`), so the solver box offers the method's parameters only.

For every case it reports:
- the voltage magnitude at each bus (pu)
- the voltage angle at each bus (degrees)
- the total active power losses (MW)
- the total reactive power losses (MVAr)

It also reports the P and Q of the generators, the flow and loading of every line and transformer, and the sensitivity of the voltages to P and Q injections. It can take every element out of service in turn (N−1 sweep), raise the load until the voltage collapses (load sweep with PV curves), and compare versions of a case side by side. Networks that are split into islands, have several slack buses or have buses out of service are solved too.

## Running the program

### Windows executable
`release/PowerFlowFirstReview.exe` is the build shown at the first review (8 Dec), with the old Tkinter interface. The current version runs from the source code (below) until the final executable, `release/PowerFlowIQ.exe`, is built.

Double-click the `.exe`. Python is not needed. The first start takes a few seconds while the program unpacks itself.

If Windows shows "Windows protected your PC", choose **More info → Run anyway**.

### From the source code
Requirements:
- Python 3.11 or higher
- the packages in `requirements.txt`: `numpy`, `scipy`, `pandas`, `PySide6`, `matplotlib`, `openpyxl` (for Excel files)

From the `code` folder:
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```
`python main.py ../cases/json/ieee14.json` opens a case straight away (an `.xlsx` file works too).

## Using the program
1. **Open or create a case**
   - **File → Open case** (Ctrl+O) opens a case file, JSON (`cases/json/ieee14.json`) or Excel (`cases/excel/ieee14.xlsx`). A case file can also be dropped on the window. In an Excel workbook every table is a sheet with the same name and columns as in the JSON file, like the course's workbooks; rows and columns that only look used are ignored.
   - **File → New case** (Ctrl+N) starts an empty case, with its name, base power (apparent, MVA) and frequency (50 or 60 Hz; it sets the line susceptance B = 2π·f·C). They start from Settings → New case. Add the buses first, then the elements.
   - **File → Save case as** (Ctrl+S) saves the case in the course's format, as JSON or as an Excel workbook (one sheet per table). A case opened from Excel is offered as Excel again. The reference results (`Result_...` tables) are left out of an edited case, because they belong to the original one.
2. **Case data** shows the input tables, one tab per table (Node, ExternalGrid, Generator, Load, Shunt, Line, Transformer). The columns have names with units ("Active Power (MW)"); rest the mouse on a column header to see its tag in the case file (`p_mw`) and what it means. Click a column header to sort. Ctrl+C copies the selected cells, ready to paste into Excel.
   - **Editing:** double-click a cell (or start typing) to change it. Bus references (`node`, `from_node`, `hv_node`, ...) are picked from a list of the existing buses. Grey columns can't be edited.
   - **In service:** tick or untick the checkbox of any element. Taking a bus out of service also takes out its loads, generators, shunts and transformers, but they keep their own checkboxes, so they come back with the bus. Its lines stay in service, open at that end, by default (Settings → Network model; see Modelling).
   - **Names** must be different within a table, because results and Compare find elements by name. A name that is already used is refused, with a message.
   - **Add** opens a dialog with the columns of the table. The values start from the selected row, or from typical defaults.
   - **Delete** (or the Delete key) removes the selected elements after asking. Deleting a bus also deletes everything attached to it, and the question lists it all.
   - **Bus type:** the tables list physical elements, and the type of each bus follows from them. *Bus Type Override* (`bus_type_override`, next to *Bus Type* in the Node table) sets the type of a bus to slack, pv or pq instead. *Bus Type* is the type written in the case file; the type used in a run is in the results. *Node Type* (`node_type`) is pandapower's kind of bus, shown as a word ("busbar" for "b"; the file keeps the letter). It doesn't affect the power flow.
   - A value still being typed in a cell counts when the case is run or saved (F5 doesn't need Enter first).
   - Every change is checked and logged in Messages, the window title gets a `*`, and an orange **OUT OF DATE** badge shows that the results no longer match the case until you run it again. The badge also shows when a solver setting (tolerance, voltage limits, Loads ×, Q limits, ...) differs from the last run; its tooltip says which, and it goes away if the setting is put back.
3. **Newton-Raphson Solver:**
   - **Tolerance (pu)** is the convergence limit for the largest power mismatch. The default is 1e-6 pu. **Max iterations** is the iteration limit.
   - **Voltage limits (pu):** *From case* uses each bus's `min_vm_pu` and `max_vm_pu` (0.95–1.05 pu where the case has none). The boxes on the right show them, or "varies" if the buses have different limits. *Manual* applies the values typed in the boxes to every bus, and remembers them when you switch back to *From case*.
   - **Loads ×** and **Generator P ×** multiply P and Q of every load, and P of every generator, in each run. The tables don't change. The generators follow the loads unless *same as loads* is unticked; then the slack supplies the difference.
   - **Enforce generator Q limits:** keeps the generators within `min_q_mvar` and `max_q_mvar`. Off by default, as in the reference results.
   - **Pick a slack automatically:** an island with a generator but no slack is not solved. With this option, the bus of its largest generator becomes the slack.
   - **Every external grid is a slack:** by default only the first external grid of an island is its slack, and the others inject their `p_mw` and `q_mvar` (PQ). With this option every external grid is a slack, holding its own |V| and angle.
4. **Run power flow** (or F5) solves the case. The **Results** page has seven tabs:
   - **Summary:** tiles with the status, iterations, max mismatch, solution time, total P and Q losses, the lowest and highest |V|, the number of voltage violations, the highest branch loading, and the reactive power reserve
   - **Buses:** the type used, |V|, angle, generator P and Q, and voltage limits of every bus. A bus outside its limits has its |V| and status (Overvoltage or Undervoltage) in red. *Show violations only*, *Show overvoltages only* and *Show undervoltages only* hide the other buses (one filter at a time).
   - **Branches:** P and Q at both ends, losses, currents and loading of every line and transformer. Loadings above 100% are red. *Show overloads only* hides the others.
   - **Profiles:** voltage magnitude (with the limits) and angle plotted against the buses. Hover over a bus to read its values (θ is the angle). The toolbar zooms, pans and saves the plot as PNG, PDF or SVG. Zooming in labels more buses, down to every one.
   - **Where to act:** choose a goal (raise or lower a voltage, relieve a branch, reduce the losses, find the weakest buses), and see at which buses 1 MVAr or 1 MW more helps most. *Find exact amount* works out how much it takes to reach the limit, and *Test it* shows the result on the Compare page. Both run in the background, like the studies. The open case doesn't change. Buses whose voltage a generator or external grid holds are not in the list, because an injection doesn't move it; if one of them is outside its limits, the text says to change its set-point instead.
   - **Sensitivity:** a heatmap of how |V| or the angle of each bus changes when another bus injects 1 MVAr or 1 MW more. Blue means it goes up, red means it goes down, in every case. The map is always square, and so is the zoom: it marks a square (the right button zooms out) and shows whole buses. The boxes next to the toolbar show the range of buses on the x and y axes, and can be used to choose it; the range stays after a new run, and Home shows all the buses again. Hover over a cell to read it. *Group buses that move together* reorders the buses so that areas show up as blocks along the diagonal. *Relative* shows how far the influence of a bus reaches, whatever its strength. *Copy as table* copies the matrix for Excel. In a case of more than 1500 buses the matrix (dense, n² numbers) is worked out only after *Work it out* is pressed.
   - **Convergence:** the largest mismatch at each iteration, as a table and as a plot on a log scale with the tolerance dashed. With Q limits, each solve after a PV bus became PQ has its own colour.
   - **Pop out**, next to Save in the toolbar of every plot, moves the plot to its own window, together with the choices that belong to it. It still follows every run there. *Put back*, Esc or closing the window returns it.
5. **Load sweep** raises all the loads together, step by step, until the power flow has no solution.
   - The generators grow with the loads and keep to their Q limits, unless the boxes are unticked. The steps get smaller near the largest load, which is found to within 0.001.
   - The summary also gives the load at which the slack, or the first generator, reaches its P limit (dashed red in the PV curves). Past it the equations still have a solution, but the dispatch isn't possible, so this is often the limit that counts.
   - **PV curves:** |V| of the ticked buses against the load. The critical buses are ticked to begin with. Dotted lines show where generators reach a Q limit.
   - **Closeness to collapse:** the reactive power reserve, σmin, and at each load an estimate of where the trouble starts: where the Q reserve is used up (blue, while reserve is left) or where the nose is (orange, from σmin²). They are different things: the reserve runs out before the nose (see Modelling).
   - *Keep as reference* keeps the curves as dashed lines, to see what a change of the case does. *Save table* saves every point with |V| of every bus (Excel or CSV).
   - **Under each outage:** the same sweep, once without any outage and then with each line or transformer (or generator) out of service in turn. The smallest of the largest loads is the **N−1 load limit**: up to there, the network has a solution after any one of these outages. The bars show the worst outages, starting at the first load scale, so their length is the margin. Red: no solution even at the first scale, so load would have to be cut. Orange: less than 5% margin. WECC's criterion TPL-001-WECC-CRT-4 (WR3, part 3.3) asks for a positive reactive power margin at 105% of the forecasted peak load for P0–P1 events, so a solution at 105% is the least it needs. The margins are measured from the first load scale of the sweep, taken as the peak load. An outage that cuts off buses with load is marked *Load cut off* and left out of the limit and the bars, because no load level avoids it. The table lists every outage with its largest load, the change from no outage, the lowest |V| there, the generators that reach a Q limit just past it, and the buses cut off. *Sweep this outage* (or a double-click) runs the full sweep with that element out and shows its PV curves, with the ones without any outage dashed. On the development PC it takes about 3 s for IEEE 30, 30 s for IEEE 118 and 2 minutes for IEEE 300 (without Q limits).
6. **N−1 sweep** takes every line, transformer or generator out in turn and solves the case again with the same settings.
   - The worst outages come first: no solution, then part of the network cut off (with the load lost), then new voltage violations, overloads and a slack outside its P limits. "New" means that the base case doesn't have them.
   - Select an outage to read which buses and branches are outside their limits. *Compare with base case* shows it on the Compare page. *Save table* saves the whole table as an Excel workbook or a CSV file.
   - The summary says **Out of date** when the case was edited after the sweep, or when the solver settings are no longer the ones it was run with (the note goes away if they are put back). The Load sweep page does the same, for the settings it uses (not Loads × or Q limits, which it sets itself).
7. **Compare** puts results side by side.
   - *Keep the latest run as…* stores a run under a name, together with its case. Change the case, run it again, and compare. There is no limit on the number of versions. A run without a solution can be kept too: Totals then gives the reason.
   - Opening another case, or starting a new one, asks whether to keep the versions. So a scenario saved as its own file can be opened and compared with the earlier ones.
   - The versions are saved each time they change, in the user's application data folder. After the program was closed, the Compare page offers to bring the versions of the last time back (*Bring them back*).
   - A name that is already used is replaced only after asking. Versions made by the program ("Before", "Line 3 out") get a number instead, such as "Before (2)".
   - **Totals** shows the main numbers of every version, with the settings they depend on (Q limits, voltage limits, load scale), so that versions run differently aren't compared by mistake. *Save table* saves it as an Excel workbook or a CSV file, with the numbers as numbers and the bus or branch they belong to in rows of their own. The other tabs compare version A with version B: the voltage profile, the buses, and the lines and transformers.
   - *Go back to version B* makes the case of that version the open case again and puts the solver settings of its run back, so F5 gives the same result.
8. **File → Save report** (Ctrl+P) saves the results as one HTML file, which opens in a browser and can be printed to PDF. **File → Save results** (Ctrl+E) saves the result tables for other programs: as one Excel workbook (sheets Summary, Buses, Branches, Convergence, Ybus, Messages) or as one CSV file per table (`name_buses.csv`, ...). Ybus is listed as its nonzero elements, one per row (`row_bus_id, row_bus_name, column_bus_id, column_bus_name, real, imaginary`), the same columns as NovaSIM's export, so the two can be compared directly.
9. The **status line** at the bottom left shows CONVERGED (green) or NOT CONVERGED (red), with the iterations, max mismatch and time. With Q limits on, a run whose PV↔PQ switching did not settle shows an amber CONVERGED · Q LIMITS UNSETTLED: the equations are solved, but some generator is still outside its Q limit, so it isn't a valid operating point. The Summary tile and the report say so too. A red alarm next to it shows the number of voltage violations and overloaded branches, and SLACK P LIMIT when a slack is outside its P limits.
10. **Settings** on the top bar (Ctrl+,), remembered between sessions:
    - *View:* light or dark mode (also Ctrl+D at any time), and the window font size (Small, Medium, Large, Extra large). Saved plots and reports always have a white background.
    - *Units:* kV or V, MW or kW, MVAr or kVAr, MVA or kVA, kA or A for the case data (the tables and the Add dialog; values are typed in these units too), and p.u. or kV, MW or kW, MVAr or kVAr for the Buses and Branches results. Files are always saved in the course's units.
    - *Number format:* decimal places in the tables, or Auto (a suitable number for each column). In the case data a value too small for that many decimals is shown with an exponent (1.4e-05), so that it doesn't look like zero.
    - *Network model:* what a bus out of service does to its lines: they stay in service, open at that end (default), or go out of service with it.
    - *New case:* the base power and frequency File → New case starts with.
11. The **Messages** panel lists every info, warning and error message, newest at the bottom. Right-click a message to copy it or to clear the list. Errors also open a message window.
12. **User's Manual** on the top bar (F1) opens the manual in its own window, at the part about the page in use: every function, the models and equations, what the messages mean, troubleshooting, a "How do I…?" chapter and the keyboard shortcuts. It has contents, search (Ctrl+F, F3) and **Save as PDF…**. The text is `manual/user_manual.md` (Markdown) with its pictures in `manual/images`; it is packed into the executable.

## Files in `code`

| File | Contents |
|---|---|
| `case_io.py` | `load_case`, `save_case`, `empty_case`: reading and writing cases as JSON files or Excel workbooks, one pandas DataFrame per table. Also the list of columns and their default values |
| `checks.py` | `check_case`, `check_table`: errors and warnings about the input data, before a run and while editing |
| `topology.py` | `find_islands`: groups of connected buses. `assign_bus_types`: slack, PV or PQ for every bus in this run |
| `network.py` | `branch_admittances`: the four admittances of every line and transformer. `build_ybus`: bus admittance matrix (sparse). `bus_data`: specified P and Q, starting voltages. `start_angles`: starting angles. `q_limits`: generator Q limits per bus |
| `solver.py` | `power_injections`, `mismatch`, `jacobian_pattern`, `jacobian_sparse`, `newton_raphson`: the polar Newton–Raphson solver. `newton_raphson_q_limits`: the same with generator Q limits. `jacobian` builds the same Jacobian element by element with the textbook loops; it is kept so that the self-check can compare the two |
| `results.py` | `total_losses`, `branch_flows`, `bus_table`: post-processing of the solution |
| `sensitivity.py` | `sensitivities`: the inverse of the Jacobian at the solution, split into its blocks. `effect_on_voltage`, `effect_on_losses`, `effect_on_loading`: the effect of 1 MW or 1 MVAr at every bus on one number. `closeness_order`: groups buses for the map |
| `engine.py` | `run_power_flow(tables, settings)`: the one call between the calculation modules and the user interface. Returns a `PowerFlowResult` with the results, stage timings, limit checks and messages |
| `contingency.py` | `run_n1`: the N−1 sweep. `solve_without_branch`: one branch out of Ybus, starting from the solved case |
| `load_sweep.py` | `run_sweep`: the load sweep. `collapse_outlook`: where the collapse would be expected |
| `outage_limits.py` | `run_outage_limits`: the largest load under each outage, and the N−1 load limit |
| `stability.py` | `voltage_stability`: smallest singular value of the Jacobian, and the critical buses. `determinant_sign`, `lower_branch`: which part of the PV curve a solution is on |
| `compare.py` | `compare_buses`, `compare_branches`, `totals_table`, `totals_for_file`: two or more results side by side. `with_injection`, `amount_to_reach`: testing a capacitor or an injection at a bus |
| `versions_file.py` | `save_versions`, `read_versions`, `solve_again`: the versions of the Compare page in a file, for the next time |
| `report.py` | `save_report`: the HTML report |
| `export.py` | `save_results`: the result tables (and Ybus) as an Excel workbook or CSV files. `save_table`: one table |
| `main.py` | Starts the program |
| `PowerFlowIQ.spec` | Settings for building the executable |
| `ui/main_window.py` | Main window (PySide6) |
| `ui/add_dialog.py` | Dialog for adding an element |
| `ui/table_model.py` | Shows a DataFrame in a sortable, copyable, editable table |
| `ui/number_fields.py` | A double-click in a number field selects the whole number, not only the digits after the point |
| `ui/messages_panel.py` | Messages panel |
| `ui/plots.py` | \|V\| and angle profile plots |
| `ui/popout.py` | The windows of the plots that are popped out |
| `ui/action_panel.py` | Where to act tab |
| `ui/sensitivity_panel.py` | Sensitivity tab (the heatmap) |
| `ui/n1_panel.py` | N−1 sweep page |
| `ui/sweep_panel.py` | Load sweep page |
| `ui/compare_panel.py` | Compare page |
| `ui/worker.py` | Runs a calculation in the background, with progress and Stop |
| `ui/summary.py` | Summary tab (the tiles) |
| `ui/theme.py` | Colours, stylesheet and font size of the whole program |
| `ui/labels.py` | Names, units and tooltips of the case data columns |
| `ui/settings_dialog.py` | Settings (font size, units, decimal places, new case) |
| `ui/manual.py` | The User's Manual window (contents, search, Save as PDF) |
| `manual/user_manual.md`, `manual/images/` | The User's Manual |

The calculation modules do not depend on the user interface. The user interface solves a case only through `engine.run_power_flow`; the engine decides what the messages say and the user interface displays them.

Running a calculation module directly (`python solver.py`, for example) runs its self-check. `network.py`, `solver.py` and `results.py` compare with the reference results stored in the five IEEE case files, branch flows included. `solver.py` also checks that `jacobian_sparse` gives the same matrix as `jacobian`, and `sensitivity.py` compares the sensitivities with full power flows.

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
- A phase shift (`shift_degree`) makes t complex. The admittance stamps use t and conj(t), so phase-shifting transformers are supported. The data format's formula for n_tap has no `tap_step_degree`. The format follows pandapower's data model, which reads `tap_step_degree` of a ratio tap changer as the angle θ of each step's voltage: n_tap = 1 + (tap_pos − tap_neutral)·(tap_step_percent/100)·e^(jθ), so a step changes the magnitude and the angle of t a little. The program does the same. With θ = 0, as in all the provided cases, this is exactly the format's formula; a case with θ ≠ 0 (and a step size and tap position that use it) gets a warning.

**Shunts:** y = sections · (p − jq) / base_mva · (base_kv / nom_u_kv)², added to the diagonal of Ybus.

**Ybus** is stored as a sparse matrix (scipy CSR). Each branch stamp is collected as (row, column, value), and stamps on the same position are added up when the matrix is built. In IEEE 300, 1118 of the 90,000 entries are nonzero (1.2%).

**Islands:** the buses are grouped by the lines and transformers in service (connected components of the network graph). Each island that has a slack is solved. They are solved together in one Newton–Raphson run, because no branch connects them and the Jacobian is block diagonal. An island without any source is de-energised.

**A bus out of service** takes its loads, generators, shunts and transformers out with it. The data format only says such elements are "ignored", so two readings are possible for a line from a live bus to the dead one; the program follows the reference results (pandapower) by default:
- *Open at the dead end* (default): the line stays in service. No current flows into the open end, I_j = Y_ji·V_i + Y_jj·V_j = 0, so V_j = −Y_ji·V_i / Y_jj, and seen from the live bus the line is a shunt Y_ii − Y_ij·Y_ji / Y_jj (its charging). That is added to the diagonal of the live bus. On IEEE 30 with Bus 7 out, this matches the reference to 1e-8 pu; leaving the lines out instead differs by 4e-4 pu and 3.9 MVAr of Q losses.
- *Out with the bus* (Settings → Network model): the line is left out.
- A transformer always goes out with either of its buses, as in the reference. Messages lists the lines and transformers affected.

**Bus types** are worked out again for every run, island by island:
- a bus with `bus_type_override` set gets that type
- otherwise, the first external grid is the slack bus, unless another bus of the island was set to slack. With *Every external grid is a slack* ticked, every external grid (without an override) is a slack.
- any other bus with an external grid is a PQ bus, with the grid's `p_mw` and `q_mvar`
- a bus with a generator in service is a PV bus
- all other buses are PQ buses

Several slack buses in one island are allowed, with a warning. Each one holds its own |V| and angle.

**Generator Q limits** (optional): after a solution, a PV bus whose generators are outside their Q limits becomes a PQ bus with Q fixed at that limit. It goes back to PV if its voltage passes the set-point again (|V| above it at Qmax, below it at Qmin). The network is solved again after each change until nothing switches. The slack is never limited.

**P limits:** the P of a generator is an input, and a value outside `min_p_mw`–`max_p_mw` gives a warning. The P of the slack is a result, because the slack balances the network. After every run it is compared with the sum of the limits of the external grids and generators in service at its bus (`check_slack_p` in `engine.py`), and a slack outside them gives a warning. The solution is not changed. The N−1 sweep makes the same check for every outage. The load sweep halves the step in which the slack passes its limit until the load scale is known to within 0.001 (`find_slack_limit` in `load_sweep.py`); a generator whose P grows with the load reaches its limit at limit / P (`find_generator_limit`). *Under each outage* looks only for a solution, not at P limits.

**Newton–Raphson:**
- The unknowns are the voltage angles of all non-slack buses and the voltage magnitudes of the PQ buses.
- The solver starts from a flat start, with the set-point magnitudes at the PV and slack buses. Every bus starts at the angle of its slack, minus the phase shifts of the transformers on the way there (`start_angles`). Starting at 0° when the slack is not at 0° can end in no solution, or in a wrong one.
- The equations have more than one solution. A warning says so if the one found is probably not the normal operating point: |V| below 0.5 pu, more than 90° across a branch, or a Jacobian whose determinant has the other sign than at the flat start (the lower part of the PV curve). det J keeps its sign along the upper part of the curve and changes it at the nose, where J is singular. The sign it starts with is usually positive, but not always: a line with a strongly negative reactance (a series capacitor) makes it negative already without load. So the program compares with the sign of J at the flat start (|V| = 1 at the PQ buses, the set-points elsewhere, the flat-start angles), with the same bus types.
- It stops when the largest mismatch in pu is below the tolerance.
- The Jacobian is built only from the nonzero entries of Ybus: each J1–J4 formula is evaluated once for all of them, and the result is a sparse matrix. ∂P_i/∂θ_k and the other derivatives are zero unless buses i and k are connected, so J has the same pattern as Ybus (IEEE 300: 3736 entries of 280,900).
- Where each value goes in J depends only on Ybus and the bus types, not on the voltages. `jacobian_pattern` works it out once per solve, and each iteration only computes the values. This is still the exact Newton–Raphson Jacobian, recomputed in every iteration.
- Each iteration solves J · Δx = mismatch with a sparse LU factorisation (`scipy.sparse.linalg.spsolve`).
- If it doesn't converge, it reports whether it diverged or only needs more iterations, and names the bus with the largest mismatch at the iteration that came closest to a solution. It stops early, as diverged, when the largest mismatch grows past 10⁴ times its starting value or J becomes singular after the first iteration.

**Losses:** Ybus is kept in two parts, branches (lines and transformers) and shunts. The total branch loss is the sum of V · conj(Y_branch · V) over all buses.

**Branch flows:** with the four admittances of a branch, I_i = Y_ii·V_i + Y_ij·V_j and S_i = V_i · conj(I_i), and the same for the other end. Powers are positive when they flow into the branch. The loading of a line is its larger end current over `max_i_ka`. The loading of a transformer is its larger winding current over its rated current, from `sn_mva`.

**N−1 sweep:** when an outage leaves every bus connected, the bus types and injections stay the same. Only the four stamps of the branch are taken out of Ybus, and Newton–Raphson starts from the voltages of the base case, or from a flat start if that fails. Otherwise (the network splits, or a generator goes) the whole case is worked out again.

**Load sweep:** P and Q of every load, and P of every generator, are multiplied by the load scale. Each run starts from the solution before it. After the first failure, the interval between the last solution and the failure is halved until it is below 0.001. A solution counts only if it is on the upper part of the PV curve (the sign of det J as at the flat start) and the Q limits settled. The lower part of the curve is not traced.

**Largest load under each outage:** for every outage the largest load is found as in the load sweep, but each solve is kept cheap:
- Most outages lower the largest load only a little. So each outage is first solved at the highest step that the sweep without outages reached, starting from that sweep's solution there. If it solves, the steps below it are skipped; if not, the steps are taken from the start as usual.
- When the outage leaves every bus connected, Newton–Raphson runs directly on Ybus without the branch's four stamps (as in the N−1 sweep). The injections and Q limits at any load scale follow from two solved runs of the case, because they change linearly with the scale. Outages that split the network or take a generator out are solved with the whole case.
- Only the sign of det J is checked (upper part of the PV curve, compared with the flat start), not σmin. A failed step is not tried again from a flat start: on the course's cases that never found a solution.
- An outage without a solution at the first scale is swept up from no load, to find how far the load would have to come down.

**Closeness to collapse:**
- *Reactive power reserve:* the sum of Qmax − Q over the generators that hold a voltage. The slack is left out, because it is never limited.
- *σmin:* the smallest singular value of the Jacobian. It is zero at the nose of the PV curve. The largest voltage entries of its right singular vector show the critical buses. It is found with the LU factors of J (the largest eigenvalue of J⁻¹J⁻ᵀ), so it stays fast for large networks.
- *Estimates:* two straight lines through the last two points, one through the reserve and one through σmin², each extended to zero. While there is reserve left, the one that gets there first counts, and the plot calls it "Q reserve used up at": it is where the generators can no longer hold their voltages, which comes before the nose (on Experiment 3 Task 2: 2.445 at loads × 2.3, with the nose at 2.853). After that, only σmin² counts ("nose (from σmin²) at"). The reserve warns early but says nothing about where the problem is. σmin² is accurate only near the nose.
- If σmin is still far from zero at the last solution, the curve ended where a generator reached its Q limit (a limit-induced bifurcation), and the program says so.

**Sensitivities:** at the solution, [Δθ; Δ|V|] = J⁻¹ · [ΔP; ΔQ]. The blocks of J⁻¹ give ∂θ/∂P, ∂|V|/∂P and ∂|V|/∂Q without any extra power flow.
- *Where to act:* the effect of every injection on one number y (a voltage, the losses, a loading) is gᵀ·J⁻¹, where g has the derivatives of y with respect to the angles and voltages. It is one solve with Jᵀ, so it takes no longer for large networks than one Newton–Raphson step.
- *Grouping:* the electrical distance between buses i and j is −log(a_ij · a_ji), with a_ij = S_ij / S_jj from the sensitivity matrix S. The buses are then grouped by average-linkage clustering.

**Reading cases:** a JSON file may start with a byte-order mark (some Windows editors save it so). Only Network and Node must be in a case; a missing element table, or one given as `{}`, is read as an empty table.

**Extra columns:** besides the course's data format, the program uses `bus_type_override` (Node), `p_mw` and `q_mvar` (ExternalGrid, used when the grid is not the slack), `q_mvar` (Generator, used when its bus is PQ), and `in_service` in every element table. They are added when a case is opened, and saved only if they are used.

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

The branch flows, currents and loadings, and the P and Q of the generators and the slack, agree with the reference tables to better than 1e-6 MW, MVAr, kA and %.

The following were checked against other programs (pandapower 3.5.6 unless it says NovaSIM) or exact formulas:
- generator Q limits on IEEE 14, 30, 57 and 118: same voltages and losses. IEEE 300 does not converge with Q limits in either program.
- the load sweep against NovaSIM, on the IEEE 30-bus example of Experiment 3 with Q limits: |V|, σmin and the reserve agree to all the digits given at every load scale, and so do the critical buses at the largest one.
- the load sweep of a two-bus system against the exact Pmax for three power factors: within 0.001.
- the N−1 sweep on all five cases, 874 outages of lines, transformers and generators: both programs agree on which have a solution, with lowest voltages within 1e-6 pu and loadings within 1e-4 %.
- 300 random combinations of line and transformer outages on IEEE 30 and 118, many of them with de-energised buses: both programs converge on the same cases, with voltages within 2e-7 pu.
- the largest load under each outage against a full load sweep of each outage case (this program): 665 outages of IEEE 14, 30, 57, 118 and 300, with and without Q limits. 664 are identical; one (IEEE 57, Line 11, without Q limits) is 0.0008 lower, below the 0.001 resolution.
- the Excel workbooks in `cases/excel` give the same tables as the JSON files, and the same results. A case saved as a workbook opens again unchanged.

With the sparse Ybus and Jacobian, IEEE 300 takes about 20 ms in total on the development machine (`python engine.py`), input checks and branch flows included. The solve itself is about 5 ms. The dense matrices and element-by-element Jacobian of the first-review version took about 160 ms.

## Building the executable
From the `code` folder, with the virtual environment active:
```
pip install pyinstaller
pyinstaller PowerFlowIQ.spec
```
The executable is created in `code/dist`. Copy it to `release/`, because `dist/` is excluded from the repository.

`PowerFlowIQ.spec` leaves out the parts of Qt and scipy that the program doesn't use, because GitHub refuses files over 100 MB. It also adds the two matplotlib modules that save plots as PDF and SVG, which PyInstaller doesn't find by itself, and the `manual` folder for the User's Manual.
