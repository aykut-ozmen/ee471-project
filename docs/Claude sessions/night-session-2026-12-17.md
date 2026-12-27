# Night session, 17 Dec 2026 (01:30–03:00)

Work done by Claude (Claude Opus 5.5) while you were away. Nothing here was committed by Claude.
Starting point: the last commit of 15 Dec 00:38 (no uncommitted changes in the files Claude edits).

**Status: finished. All six steps are done, tested and in the repo. Nothing was committed.**

## Rules for the session
- Only features already agreed in `docs/feedback/` (section numbers below refer to the analysis document).
- Work goes in steps. A step is written into the repo only after all five IEEE cases still match their reference results and the GUI passes its checks, so the repo is usable wherever the session stops.
- Every step is logged below: what changed, which functions are new, the equations used, how it was tested, and what to check in the morning.
- No git commits.

## Plan, in order

| # | Step | Items |
|---|---|---|
| 1 | Engine: buses out of service, islands, bus types worked out from the elements with overrides, several slacks, external grids that aren't the slack | T1–T6, E3, E5–E7, V5 (§4.1–4.4) |
| 2 | GUI: bus-type override, "pick a slack automatically" checkbox, add and delete elements, save the case as JSON | E1, E4, E8, E10, D2 |
| 3 | Input checks before the solve, with clear messages | V1–V3 |
| 4 | Generator Q limits (PV → PQ and back) | S5 (§4.6) |
| 5 | Branch flows and loading, transformers included | R11 |
| 6 | If time is left: save a report, then the sensitivity matrix | D3, X2 |

Not in this session: N−1 sweep, load scaling, what-if view, bus grouping, Excel, and the final `.exe` (it has to be built on Windows).

## Log

All code below was written by Claude, unless a line says otherwise.

### Step 1: buses out of service, islands and bus types (T1–T6, E3, E5–E7, V5)

**New file `topology.py`**
- `find_islands`: makes a graph with one link per line or transformer in service (both end buses must be in service too) and groups the connected buses with `scipy.sparse.csgraph.connected_components`.
- `assign_bus_types`: the rules of §4.1 and §4.3, per island:
  1. A bus with an override gets that type.
  2. If no bus was set to Slack, the first external grid without an override is the slack.
  3. Any other external grid bus is PQ.
  4. A bus with a generator is PV, and the rest are PQ.
  5. No slack: the island is not solved. With `auto_slack`, the bus of its largest generator (`max_p_mw`) becomes the slack.

**Changed**
- `network.py`: `build_branch_ybus` was split in two. `branch_admittances` works out the four admittances of each branch (your per-unit and T-to-π lines, moved without changes), and `build_branch_ybus` stamps them. The branch flows need the same four numbers, so they're now worked out in one place.
- `network.py`, `bus_data`: takes the bus types as an input. It sets |V| only at PV and slack buses, and skips elements that are out of service.
- `engine.py`: runs the topology step first, then solves only the energised buses: `Ybus[on][:, on]`. Islands with a slack are solved together in one Newton-Raphson run, because no branch connects them and the Jacobian is block diagonal. New settings field `auto_slack`; new result fields `in_service` and `island_status`. Buses that weren't solved have type `"off"` and NaN for |V| and angle.
- `solver.py`: one line, so a network with no unknowns (every energised bus is a slack) doesn't crash.
- GUI: shows "De-energised" and "Out of service", and leaves gaps in the plots. The old "not handled yet" warnings are gone.
- A voltage exactly at its limit (within 1e-6 pu) no longer counts as a violation.

**Optional columns the engine now reads**, not in the course's data format: `bus_type_override` (Node), `p_mw` and `q_mvar` (ExternalGrid, used when the grid isn't the slack), `q_mvar` (Generator, used when its bus is PQ), and `in_service` in any table. Without them everything works as before.

**Tests**
- All five cases match the reference voltages and losses as before.
- Slack moved to Bus 2 on IEEE14, with the external grid set to the power it had as slack: the voltages match the reference within 2.2e-8 pu. The same network state, solved from another slack.
- Two copies of IEEE14 in one case: two islands, identical results in both.
- Also run: Bus 8 cut off (with and without `auto_slack`), Bus 5 out, the slack bus out, two slacks, a second external grid, a PV bus set to PQ, every branch open.

**Worth knowing for the demo**
- If you make another bus the slack, the external grid becomes PQ with 0 MW until you enter its `p_mw` and `q_mvar`. A message says so.
- Two slacks in one island both hold their own angle. With both at 0°, power flows between them differently from the one-slack solution. That's expected.

### Steps 2 and 3: editing the case in the GUI, and input checks (E1, E4, E8, E10, D2, V1–V3)

**New file `checks.py`**
- `check_table`: the rules for one table. Used before every solve, after every edit and by the Add dialog, so they always agree.
- `check_case`: missing tables and columns, the base values, repeated bus names, then `check_table` for every table, then sources at one bus with different voltage set-points.
- An **error** stops the solve. Examples: a bus that doesn't exist, text or an empty cell where a number is needed, zero impedance, both ends at one bus, `vm_pu` outside 0.5–1.5 pu (usually kV typed by mistake).
- A **warning** doesn't. Examples: `vm_pu` outside 0.9–1.1 pu, a line between two voltage levels, `p_mw` outside its limits, a tap outside its range.
- The 0.5–1.5 and 0.9–1.1 ranges are Claude's choice. They're two constants at the top of the file.

**New file `ui/add_dialog.py`**: the Add dialog. Its fields are the columns of the table, and the values start from the selected row, or from typical defaults if none is selected. Rated voltages follow the bus you pick.

**`case_io.py`**: `save_case`, `empty_case`, `add_optional_columns`, and the lists of columns with their default values.

**`ui/main_window.py`**
- *Add* and *Delete* under the case tables (or the Delete key). Deleting a bus lists everything connected to it and asks first (§4.2).
- *File → New case* and *Save case as* (Ctrl+S). Unsaved changes are asked about before opening another case or closing.
- Node column `bus_type_override`: auto, slack, pv or pq. In-service checkboxes for generators, external grids, loads and shunts too.
- "Pick a slack automatically in islands without one", off by default.
- The results column is now "Type used", and each table has a tooltip saying that it lists physical elements.

**Saved files** keep the course's format. The extra columns are written only if you used them. The `Result_...` tables are left out of an edited case, because they belong to the original one.

**Tests**
- All five cases: no false alarms from the checks; saved and opened again, the tables are identical.
- 18 cases with wrong or unusual data, each giving the expected message, and a case without any shunts, which solves normally.
- In the GUI: override and back (same voltages as before), adding one of every element, refused values in the dialog, saving and reopening (same results), cancelling and confirming a bus deletion, unsaved-changes questions, and a 2-bus case built from nothing.

### Step 4: generator Q limits (S5, §4.6)

**`solver.py`, `newton_raphson_q_limits`**: calls your `newton_raphson` (unchanged apart from the one line in step 1), and then looks at every bus that started as PV:
- PV and Q above Qmax or below Qmin: the bus becomes PQ, with Q fixed at that limit.
- PQ at Qmax and |V| above its set-point: back to PV (it needs less Q than Qmax).
- PQ at Qmin and |V| below its set-point: back to PV (it needs more Q than Qmin).
- If anything switched, it solves again from the voltages it already has.

Two guards against endless switching: a bus may go back to PV at most 3 times, and there are at most 30 solves.

**`network.py`**
- `q_limits`: the limits in terms of injected Q: the sum of the generators' limits minus the Q of the loads at that bus.
- `bus_loads`: your load loop, moved out of `bus_data` so that it can be used twice.

**`engine.py`**: new setting `enforce_q_limits`, off by default because the reference results ignore the limits. New results: P and Q supplied by the generators of each bus, the slack included (`p_gen_mw`, `q_gen_mvar`), `q_limit`, `n_solves` and `history_solve`.
- With the limits off, a message lists the generators that are outside them.
- With the limits on, every switch is listed.
- The slack is never limited. A warning says when it's outside its limits.

**GUI**: a "Q limits" checkbox, P gen and Q gen columns in the Buses table, types such as "PQ (at Qmax)", and a Solve column in the Convergence tab when there was more than one solve.

**Tests**
- Generator and slack P and Q match `Result_Generator` and `Result_ExternalGrid` in all five cases (limits off).
- With the limits on, the three conditions above hold at every generator in IEEE14, 30, 57 and 118.
- The same four cases match pandapower 3.5.6 with `enforce_q_lims=True`: voltages within 1e-14 pu, and the same losses (IEEE30: 19.055 MW, IEEE118: 132.788 MW).

**IEEE300 does not converge with Q limits, and pandapower doesn't converge either.** 23 generators pass a limit at once. Moving their Q towards the limits step by step, the solution is lost about 58% of the way, with Bus 236 down to 0.72 pu. This looks like a voltage collapse from too little reactive power, not a fault in the solver. Switching the buses one at a time diverges too.

### Step 5: branch flows and loading (R11)

**`results.py`, `branch_flows`**: for every line and transformer, with the four admittances from `branch_admittances`:
- I_i = Y_ii·V_i + Y_ij·V_j and S_i = V_i·conj(I_i), and the same for the other end.
- The loss is S_i + S_j, because both are counted as flowing into the branch.
- Current in kA: |I| in pu × base_mva / (√3 · base_kv).
- Line loading: the larger end current / `max_i_ka`.
- Transformer loading: the larger winding current / its rated current, S_n / (√3 · V_n).

**`engine.py`**: fills `branch_flows`, and `check_loading` marks branches above 100% and adds a warning with the worst ones first.

**GUI**: a Branches tab with a "Show overloads only" filter, and a "Highest branch loading" tile. The Summary tab now scrolls on low windows, and the tolerance and iteration limit share a row. The window's minimum height went from 751 to 584 pixels.

**Tests**
- P and Q at both ends, both currents and the loading match `Result_Line` and `Result_Transformer` in all five cases (largest difference 3e-7).
- The branch losses add up to the total losses, also with a bus out of service and with Q limits on.

**Worth knowing for the demo:** the transformer loadings are very high in IEEE118 (up to 355%) and IEEE300 (up to 1273%). These are the reference values too. Every transformer in the five cases has `sn_mva` of about 100, which looks like a placeholder rating. The line ratings look like placeholders too: no line is above 9%. So don't read the overloads in these cases as real ones. The final case may have proper ratings.

### Step 6: report and sensitivity matrix (D3, X2)

**New file `sensitivity.py`**: from your IEEE33 study, applied to the transmission cases.
- At the solution, J·[Δθ; Δ|V|] = [ΔP; ΔQ], so [Δθ; Δ|V|] = J⁻¹·[ΔP; ΔQ].
- One LU factorisation of the final Jacobian gives all four blocks: ∂θ/∂P, ∂θ/∂Q, ∂|V|/∂P and ∂|V|/∂Q. No extra power flows are needed.
- PV buses have no |V| row and no Q column, and the slack has no row or column at all.
- The Jacobian uses Δ|V| directly, not Δ|V|/|V|, so there's nothing to multiply back.

**New file `ui/sensitivity_panel.py`**: the Sensitivity tab, a heatmap of ∂|V|/∂Q, ∂|V|/∂P or ∂θ/∂P.
- Point at a cell to read it in words.
- "Copy as table" pastes the whole matrix into Excel, and the toolbar saves the plot.
- The matrix is worked out when the tab is opened, so a normal run doesn't take longer (IEEE300: about 12 ms).
- The colours stop at the 99th percentile, because a few very sensitive buses would otherwise make the rest look the same. The text under the plot always gives the real value.

**New file `report.py`**: *File → Save report* (Ctrl+P) writes one HTML file with the summary, settings, messages, profile plots, and the bus and branch tables. It opens in a browser, where it can be printed to PDF. If the case was edited after the run, the report says so.

**Tests**
- Every column of all four blocks was compared with real power flows on IEEE14, 30, 57 and 118: inject 0.01 MW or MVAr more and less at one bus, solve again, and divide. The largest difference is 7e-8. Buses are compared by name, which covers the "bus 18 was really bus 19" trap from the study.
- Also run: a bus out of service, Q limits on, every bus a slack, and reports for converged, diverged and rejected cases.

**An easy way to explain it in the demo:** on IEEE14, 1 MVAr more at Bus 14 raises |V| there by 0.0021 pu, more than anywhere else. So Bus 14 is where a capacitor would raise its own voltage the most.

### Review of tonight's code

After step 6 I went back over everything. These were fixed:
- A case file with a missing column opened without any message, and one without a case name crashed. Such a file is now refused, with the missing parts named. Other problems are listed as soon as a case is opened.
- "Pick a slack automatically" could choose a bus whose type you had set yourself. It now leaves those alone.
- A bus set to PV or slack without any generator or grid held 1 pu silently. A message says so now.
- The message about several slacks now gives the angle each one holds.

Stress tests:
- 3000 random combinations of outages, bus types and settings on IEEE14, 30, 57 and 118: no crashes. Where it converged, P and Q balanced at every bus within 1e-4 MW/MVAr (the 1e-6 pu tolerance).
- 300 random line and transformer outages on IEEE30 and IEEE118, compared with pandapower 3.5.6: both converged on the same cases, with the same buses de-energised and voltages within 2e-7 pu. 145 of them had de-energised buses.
- All of this ran with the same pandas (3.1.2), numpy (2.5.5), scipy, PySide6 and matplotlib versions as your `.venv`, but on Linux. **It has not been run on your PC yet.**

## What changed for the speed

IEEE300 (`python engine.py` on Claude's machine) went from about 11 ms to about 16 ms. The solve is still about 5 ms. The rest is new work: input checks (2.3 ms), topology (1.5 ms), Q limits and generator output (about 1 ms) and branch flows (1 ms).

## Who wrote what, for the AI Usage Statement

The course policy requires a statement with the tool, the purpose and the extent. For tonight:

| File | Tonight |
|---|---|
| `topology.py`, `checks.py`, `sensitivity.py`, `report.py`, `ui/add_dialog.py`, `ui/sensitivity_panel.py` | New, written by Claude |
| `network.py` | Your per-unit and T-to-π lines were moved into `branch_admittances` without changes. `Branch`, `bus_loads`, `q_limits`, `element_bus_types` and the handling of out-of-service elements are by Claude |
| `solver.py` | `newton_raphson_q_limits` and `QLimitResult` are by Claude. `newton_raphson` changed by one line. Your formulas in `mismatch`, `jacobian` and `jacobian_sparse` didn't change. Neither did `power_injections` and `jacobian_pattern`, which Claude had supplied in earlier sessions |
| `results.py` | `branch_flows` is by Claude. `total_losses` and `bus_table` didn't change |
| `engine.py` | Extended by Claude: topology, checks, Q limits, generator output, loading, sensitivities |
| `case_io.py` | `save_case`, `empty_case`, `add_optional_columns` and the column lists are by Claude. `load_case`, which Claude had supplied for the first review, didn't change |
| `ui/` and `README.md` | By Claude |

The policy also says that AI may not "complete programming work with minimal personal contribution" unless the instructor allows it, and that you must be able to explain and change every line. This session covered only tonight's changes: the table above is not a statement for the whole project.

## Before the demo: what to be able to explain and change

The power-system parts, in the order I would read them:
1. `topology.py`, `assign_bus_types`: the five rules. *Try:* make the last external grid the slack instead of the first.
2. `solver.py`, `newton_raphson_q_limits`: why a bus at Qmax goes back to PV when |V| is **above** its set-point. *Try:* switch only the worst bus after each solve.
3. `network.py`, `q_limits`: why the load's Q is subtracted from the limits.
4. `results.py`, `branch_flows`: why the loss is S_i + S_j and not S_i − S_j. *Try:* add the angle difference across each branch as a column.
5. `sensitivity.py`: which rows and columns of J⁻¹ belong to which bus, and why PV buses have no |V| row.
6. `checks.py`: *Try:* add a rule of your own, such as a warning for lines longer than 500 km.

## Not done

- N−1 sweep, load scaling, what-if view, injection window, bus grouping, Excel: not part of tonight's plan.
- `release/PowerFlowIQ.exe`: it has to be built on Windows. The command is in the README.
- The AI Usage Statement itself.
- E11, "Load angle setting?": the meaning is still unclear.
- `solver.py`, line 31, still has an old "TODO 14" comment above two finished lines. I left it because it's in your code.

## Choices I made that you may want to change

- `vm_pu` outside 0.5–1.5 pu is an error, and outside 0.9–1.1 pu a warning (`checks.py`).
- Making another bus the slack leaves the external grid as PQ with 0 MW until you enter its `p_mw` and `q_mvar`. This follows §4.1, but someone changing the slack in the demo may not expect it.
- A bus without a generator that is set to PV or slack holds 1 pu.
- "Largest generator" means the largest `max_p_mw`.
- The report is HTML, not PDF.
