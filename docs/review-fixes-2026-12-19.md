# Review fixes, 19 Dec 2026

The user had the whole code reviewed from scratch by another Claude session (Claude Fable 5.2, a new chat outside the project, given `code`, `cases`, the Project Definition, the Case Data Format and the raw feedback notes). Its report, *PowerFlow IQ independent review* (15 pages), lists 3 major findings (M1–M3, plus M4 withdrawn), 11 minor ones (m1–m11) and 10 nits (n1–n10). This session (Claude, in the EE471 project) checked each one and fixed the confirmed ones. Nothing was committed: the user commits.

The user's decisions (asked before any change):
- **M1:** keep the default (first external grid is the slack, the others PQ) and add a tick box *Every external grid is a slack*.
- **M3:** match pandapower by default, with a setting to switch between the two readings, preferably in Settings, without naming pandapower there.
- **Submission items** (AI Usage Statement, the `.exe`): not yet.

## What changed

| ID | Finding | Fix | Files |
|---|---|---|---|
| M1 | Two external grids gave one slack and a 0 MW PQ bus; several slacks only with overrides | Tick box *Every external grid is a slack* in the solver box (engine `Settings.all_grids_slack`). Default unchanged. The "not the slack" warning names the tick box. Part of the run state, so ticking it makes the results OUT OF DATE | `topology.py`, `engine.py`, `ui/main_window.py` |
| M2 | The lower-branch test assumed det J > 0 on the upper part of the PV curve. With a strong series capacitor det J < 0 even without load: the normal solution was flagged and the load sweep stopped | det J at the solution is compared with det J at the flat start (|V| = 1 at PQ buses, set-points elsewhere, the flat-start angles, same bus types). Flagged only when the signs differ; at a singular J, not judged. The flat-start angles are kept in `SolvedNetwork.V_ang0` | `stability.py`, `engine.py`, `outage_limits.py` |
| M3 | A line or transformer with one end at a bus out of service was left out; pandapower keeps a line in service, open at the dead end | Default: the line is kept, folded to a shunt at the live bus, Y_ii − Y_ij·Y_ji/Y_jj (stored as a `Branch` with both ends at the live bus, `open_end` set). Transformers still go out with either bus, as in pandapower (checked: a transformer to a dead bus carries nothing there). Settings → **Network model** switches to "lines go out of service with it" (`Settings.open_ended_branches`, `Prefs.open_ended_branches`). An info message lists the lines and transformers affected. N−1 and outage-limit tables take the bus names of an outage from the case rows, so an open line still shows both ends | `network.py`, `engine.py`, `contingency.py`, `outage_limits.py`, `ui/settings_dialog.py`, `ui/main_window.py` |
| m1 | `tap_step_degree` turned the transformer by (tap_pos − tap_neutral) × `tap_step_degree`, against the format's formula | First (morning) dropped. In the evening, at the user's request, changed to pandapower's reading: the review's "pandapower ignores it" holds only when `tap_step_percent` is 0. For a ratio tap changer pandapower takes `tap_step_degree` as the angle θ of each step's voltage, n_tap = 1 + n·Δu·e^(jθ), so a step changes |t| and its angle a little. The program now does the same; with θ = 0, as in all the provided cases, this is exactly the course's formula. A nonzero θ that has an effect gets a warning. README Modelling, manual 5.5 and 14.3, the message table and the column tooltip updated | `network.py`, `checks.py`, `ui/labels.py` |
| m2 | Unsettled Q limits still showed a green CONVERGED | Amber badge **CONVERGED · Q LIMITS UNSETTLED**; Summary status tile "Converged, Q limits unsettled" in amber; the report says "Converged, but the Q limits did not settle" | `ui/main_window.py`, `report.py` |
| m3 | The N−1 page was not marked out of date when solver settings changed | The solver state is stored with each study. The N−1 page compares the whole state; the Load sweep page (sweep and outage study separately) compares the part it uses (not Loads × or Q limits, which it sets itself). The note says "the case was edited", "the solver settings changed" or both, and the settings part goes away when they are put back | `ui/main_window.py`, `ui/n1_panel.py`, `ui/sweep_panel.py`, `ui/labels.py` |
| m4 | Closing the window during a study froze it until the study ended | Ask about unsaved changes first, then `worker.stop()` before `wait()`. IEEE 118 outage study: closes in 0.1 s | `ui/main_window.py` |
| m5 | Fixed decimal places showed small impedances as 0.00 | In the case data, a nonzero value below half the last decimal is shown with an exponent (4.1e-05). Results are left alone (there such numbers are rounding noise). Tooltip and manual updated | `ui/table_model.py`, `ui/settings_dialog.py` |
| m6 | Duplicate element names were accepted; Costs then mispriced | Typing a name that another element of the table has (or an empty name) is refused with a message. Costs matches elements by name and occurrence | `ui/table_model.py`, `costs.py` |
| m7 | A JSON file with a byte-order mark could not be opened | `encoding="utf-8-sig"` | `case_io.py` |
| m8 | A missing or `{}` element table blocked opening | Only Network and Node are essential; a missing or column-less element table is read as an empty table with the format's columns and the right kinds (numbers, text, true/false) | `case_io.py` |
| m9 | "Collapse expected at ×" was the reserve running out, not the nose | Legend: "Q reserve used up at" (blue) and "nose (from σmin²) at" (orange); axis "Estimated loads ×"; README and manual explain the difference | `ui/sweep_panel.py` |
| m10 | Find exact amount, Test it and Compare with base case ran on the GUI thread | All three run through `_start_job`, with RUNNING… in the status line; another calculation can't start meanwhile | `ui/main_window.py`, `ui/action_panel.py` |
| m11 | Large cases slow to open; dense J⁻¹ on the Sensitivity tab | Column widths from the first 200 rows and fixed row heights. Above 1500 buses the Sensitivity tab shows the size of the matrix and a *Work it out* button. PEGASE 2869 (converted from pandapower): open 2.6 → 0.8 s, run and show 1.75 → 0.94 s, Sensitivity tab 2.6 s → only on request | `ui/table_model.py`, `ui/sensitivity_panel.py` |

Nits:
- **n1, n2:** manual message table quotes the real texts ("Island without a slack, not solved"); info messages have a blue icon and normal text. New rows for the new messages.
- **n3:** README "first review (8 Dec)": not changed. The definition's window is 23 Nov–4 Dec, but the review meeting itself may have been on 8 Dec; the user should check.
- **n4:** the old `PowerFlow.spec` (built `gui.py`, which no longer exists): deleted by the user. `bus_table`, `element_bus_types` and `solver.jacobian` are kept for the self-checks (the last one as the textbook version).
- **n5:** `requirements.txt` pinned to the versions in the PC log (Python 3.13.3): numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, PySide6 6.12.1, matplotlib 3.11.2, openpyxl 3.1.5.
- **n6:** the Relative tooltip says what the code does (percentage of the column's strongest effect).
- **n7:** the tolerance is compared as a number, so "0.000001" and "1e-6" are the same.
- **n8:** "Only one can be held: an external grid's if there is one, otherwise the last generator's in the case."
- **n9:** the outage note says the margins are measured from the start of the sweep, taken as the peak load, when it isn't × 1.
- **n10:** WECC quoted as a positive reactive power margin at 105 % of the forecasted peak load for P0–P1 events (TPL-001-WECC-CRT-4, WR3 part 3.3); a solution at 105 % is the least that needs.
- README: Newton–Raphson is the only method; the professor dropped the method choice on 13 Dec (M4, withdrawn).

The feedback analysis (§4.2, T3, progress lines) records where the review contradicted it.

Found while checking m1, not changed: **a tap on the LV side.** The format refers z_k to the rated `vn_lv_kv` (untapped); pandapower uses the tapped LV voltage. So with `tap_side = "lv"` at a position other than neutral, the program and pandapower differ (IEEE 30, Transformer 0 at LV tap +2: 1.2e-4 pu, 0.16°). The program follows the format. All provided transformers have `tap_side = "hv"`, where the two agree to 1e-8 pu.

## Checks

- `r_fixes.py` (workspace, with pandapower 3.5.6 in its own venv):
  - M3 IEEE 30 with Bus 7 out: |V| matches pandapower to 1.3e-8 pu and Q losses to 4e-7 MVAr (old reading: 3.8e-4 pu). Bus 5 out: 1.3e-8 pu (old: 2.2e-3). The two lines to Bus 7 carry −2.08 and −1.75 MVAr of charging, as in the review's pandapower numbers.
  - M1 ticked vs pandapower (every grid a slack): 9.7e-9 pu, 3e-7°.
  - M2 series capacitor (Line 0 at −0.3 … −1.2 × x): det J −1 at the solution and at the flat start, not flagged, no warning; the load sweep runs (15 points, × 3.668). Two-bus case: the high solution (0.922) is not flagged, the low one (0.224) is, for an inductive and a capacitive link.
  - m1 against pandapower (pp_conv now passes `tap_step_degree` through): IEEE 30, Transformer 0 at HV tap +2 with θ = 5° and 90°, Transformer 1 with θ = 30° and a 10° shift, and θ = 0: within 3.1e-8 pu and 9e-7°. With the tap on the LV side the change θ = 5° makes matches pandapower's to 0.0035° (of 0.124°); the rest of the difference is the LV-side point above.
  - m7, m8 and the Costs duplicate: as in the table.
- Every module self-check exits 0; `regress.py` matches pandapower with Q limits (1e-15).
- GUI tests, all 0 errors: review, pending, excel, outages, base, sweep, n1, act, click, dark, exact, scale, export, labels, costs, manual, themes, and the new `gui_fixes.py` (29 checks: tick box, Settings page, both network models, amber badge, out-of-date notes and their removal, tolerance as a number, duplicate names, decimals, closing during a study).
- Random-action test, seeds 31 and 32 (now also toggling the tick box and the network model): about 1950 actions each, 0 errors.
- PC (`run_checks.bat`, 19 Dec 11:52–11:59): ALL CHECKS PASSED. The 15 module self-checks exit 0; Ybus against NovaSIM 112/112 nonzeros, largest difference 6.68e-09 pu; the 18 Dec checks pass as before (N−1 load limits 0.7578, 1.2617, 0.5156; IEEE 300 outage study 120 s); the 21 new checks of `pc_checks.py` section 4 pass: M3 Bus 7 out matches the pandapower reference (1.7e-8 pu, Q losses 25.0446 MVAr), the other reading gives 28.905 MVAr; m1, M1, M2 (load sweep on the series-capacitor case: 15 points, × 3.668), m7, m8, m6 (Costs and table), m2 amber badge, the Network model page, the tick box, m3, n7, and m4 (closes in 0.1 s during the IEEE 118 outage study). Again after the step-angle change (21:19–21:25): ALL CHECKS PASSED; m1 now compares IEEE 30 with a 5° step angle at Transformer 0 with pandapower's values (1.1e-8 pu, 2.1e-7°).

## Who wrote what (for the AI Usage Statement)

All changes in this log were written by Claude in this session, from the review's findings and the user's three decisions above. In `network.py` (a file the user wrote), Claude added `branch_ends` and `open_ended`, the open-end handling in `branch_admittances` and the `open_ends` parameter, and made n_tap complex with `tap_step_degree` (the step angle, evening of 19 Dec); the per-unit, line and T-to-π code is unchanged. The independent review itself was written by another Claude session; the user chose the model, the prompt and the documents.
