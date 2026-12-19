# Project feedback analysis: power flow tool (10 Dec 2026, updated 18 Dec)

The raw notes are in [`project-feedback-raw-notes.md`](project-feedback-raw-notes.md).

**Section tags:** **A** is the feedback for me, **P1–P7** are the peer notes, and **D5 / D7** are the final-demo notes under Peer 5 and Peer 7. A point is credited to the professor only where the notes say so (P1 zone analysis, P7 flat start).

**Status column:** checked against the repo on 14 Dec, after the PySide6 GUI, the engine interface (`engine.py`), voltage limits, profile plots, the new theme and editing in the case tables went in.

## 0. Decisions so far (updated 14 Dec)

- **Final demo: 26 Dec 2026.**
- **GUI: move from Tkinter to PySide6 (Qt).** Claude writes the GUI code directly. The professor and the assistant weren't much interested in the GUI code itself. The power-system code is still written by me.
- **Two parallel tracks:** I work on the engine while Claude builds the GUI (§5).
- **Newton–Raphson only** (13 Dec). No second solution method and no method choice in the GUI. The professor updated the requirement, so the "select a solution method" line in the project definition and the template README no longer applies.
- **Bus out of service / delete** (14 Dec, §4.2): out of service de-energises the attached elements but leaves their own flags alone; delete asks first, then removes the bus and everything attached.
- **Island with a generator but no slack** (14 Dec, §4.3): not solved by default, with a warning; optional checkbox to pick a slack automatically.
- **Voltage limits** (14 Dec, §4.5): from the case file, 0.95–1.05 pu where missing, plus a manual override. Done.
- **Transmission systems only** (14 Dec): IEEE33 isn't added as a test case. From the IEEE33 study: the sensitivity matrix comes after the solver work, the what-if overlay and injection window are noted, bus grouping is for later (`claude/ieee33-study-for-power-flow-tool.md`).
- **GUI look** (14 Dec): a clean light theme on Qt's Fusion style, the same on every PC.
- **Night session** (17 Dec, 01:30–03:00): for this session only, Claude writes the code in full, engine included, without skeletons. The plan and the log are in `docs/night-session-2026-12-17.md`, which also records what Claude wrote for the AI Usage Statement.
- **NovaSIM** (17 Dec): later on, bring over the NovaSIM capabilities used in the lab experiments. The list is in §2.8.
- **Night session** (18 Dec, from 01:05): again, Claude writes the code in full. N−1 sweep, what-if comparison, load scale, load sweep with PV curves and closeness to collapse, goal-based sensitivities, two reviews, dark mode. Log: `docs/night-session-2026-12-18.md`, with recommendations for what could come next.
- **Closeness to collapse** (18 Dec): starts with the reactive power reserve and switches to σmin, as concluded in the Experiment 3 report.
- **Morning session** (18 Dec, from 07:30): Excel cases, and the largest load under each outage with the N−1 load limit (recommendations 2 and 3 of the night log). Claude wrote the code in full again. Log: `claude/morning-session-2026-12-18.md` (also in the repo under `docs/`).
- **Name** (14 Dec): the program is **PowerFlow IQ** and the final executable `release/PowerFlowIQ.exe`. The first-review build stays as `release/PowerFlowFirstReview.exe`.

## 1. Themes that came up most

| Theme | Sections | Count |
|---|---|---:|
| Errors, warnings and a messages panel | A, P1, P2, P4, P6, P7 | 6 |
| Disconnected networks and islanding | P1, P2, P3, P6, P7 | 5 |
| Voltage limit violations | A, P1, P2, P7 | 4 |
| Speed and a sparse library | A, P1, P2, P4 | 4 |
| In-service toggles, add and delete | P2, P4, P6, P7 | 4 |
| Visuals and plots | P1, P2, P5, D7 | 4 |
| Handling of slack, external grids and bus types | P1, P3, P6 | 3 |
| Status line and solve time | A, P1, P4 | 3 |
| Q limits | P1, P4 | 2 |
| Generator/Load naming: physical element or bus type? | P3, P5 | 2 |

## 2. All requirements, merged and grouped

### 2.1 Solver and performance

| # | Requirement | From | Status |
|---|---|---|---|
| S1 | Sparse Ybus, Jacobian and linear solve | A, P1, P2, P4 | **Done** (15 Dec): sparse Ybus (scipy CSR), `jacobian_sparse` with a fixed pattern, `spsolve`. The loop `jacobian` stays as the reference |
| S2 | Show the solve time | A, P1 | **Done**: total and by stage (Summary tab, status line). Since 14 Dec evening `timings_s` also has the parts of `"solve"`: `"NR mismatch"`, `"NR Jacobian"`, `"NR linear solve"`, summed over the iterations |
| S3 | IEEE300 times from the notes: 354 ms with LU but no sparse library, 20 ms with one | P1, P4 | Reference target. Met on Claude's machine: ~16 ms in total with everything added on 17 Dec, of which the solve is ~5 ms. Still to be measured on my PC |
| S4 | Default tolerance of 1e-6 pu | P1 | **Done** in the GUI and `engine.Settings` (`newton_raphson`'s own default is still 1e-8) |
| S5 | Q limits: a PV bus that exceeds its limit becomes PQ, and may later switch back to PV | P1, P4 | **Done** (17 Dec): `newton_raphson_q_limits`, a checkbox in the GUI, off by default. Matches pandapower on IEEE14–118; IEEE300 has no solution within its limits that either program finds |
| S6 | Performance vs. accuracy matters, and the final demo will most likely use a large case | A | — |
| S7 | Flat start: the professor wasn't much interested | P7 | Low priority |

### 2.2 Network topology: slack, external grids, islands

| # | Requirement | From | Status |
|---|---|---|---|
| T1 | Change the slack bus, and make any bus the slack | P1, P3 | **Done** (17 Dec): `bus_type_override` column in the Node table |
| T2 | Scenario: the network disconnected from the external grid | P1 | **Done** (17 Dec): not solved, with a warning; or the largest generator becomes the slack (checkbox) |
| T3 | Two or more slacks: allow the run, show a warning, and say which one is the reference (ENTSO-E given as an example) | P1, P2 | **Done** (17 Dec): solved, with a warning that gives the angle each slack holds. Until 19 Dec only with overrides: two external grids gave one slack and a PQ bus. Now the tick box *Every external grid is a slack* makes them all slacks (review M1) |
| T4 | Detect islands, require a slack in each, and solve disconnected networks with a warning | P1, P2, P3, P6, P7 | **Done** (17 Dec): `topology.py`. Islands with a slack are solved together, the others are reported |
| T5 | Slack ≠ external grid. Non-slack external grids default to PQ and can be switched to PV or slack (example: for Turkey, Syria acts as PQ and Europe as PV) | P3 | **Done** (17 Dec): one slack per island, other external grids are PQ with `p_mw` and `q_mvar`, and can be set to PV or slack |
| T6 | Warn about buses left unconnected, and/or take them out of service | P6 | **Done** (17 Dec): de-energised, with a warning that also gives the load not supplied |
| T7 | Test scenarios: two slacks, a disconnected graph, no PV buses | P1 | **Tested** (17 Dec), plus 3000 random outages and 300 compared with pandapower |

### 2.3 Elements, bus types and editing

| # | Requirement | From | Status |
|---|---|---|---|
| E1 | Add, delete, enable and disable elements | P2 | **Done** (17 Dec): add dialog, delete, in-service checkboxes for every element |
| E2 | In-service checkboxes for buses and lines (a line checkbox acts like a circuit breaker) | P4, P6, P7 | **Done**; buses out of service are handled by the engine since 17 Dec |
| E3 | When a bus goes out of service, what happens to its loads, generators and branches? Is the whole substation out? | P4, P6 | **Done** (17 Dec), as decided in §4.2 |
| E4 | When a bus is deleted, are its connected elements deleted too? | P4 | **Done** (17 Dec), as decided in §4.2 |
| E5 | Bus type can be changed (e.g. a dam that is running vs. one that isn't) | P6 | **Done** (17 Dec): `bus_type_override` |
| E6 | Unticking a PV bus makes it PQ ("how though?") | P6 | **Done** (17 Dec): untick the generator and its bus is PQ in the next run |
| E7 | A physical generator can be added as a PQ bus | P3 | **Done** (17 Dec): set the bus to PQ; the generator then supplies `p_mw` and `q_mvar` |
| E8 | Make it clear whether "Generator"/"Load" means the physical element or the PV/PQ bus, e.g. "Generator (PV buses)" | P3, P5 | **Done** (17 Dec): tables list elements (with tooltips), the results show "Type used" |
| E9 | Edit in a pop-up or directly in the table? | P3 | **Done**: edited directly in the table (§4.7) |
| E10 | Adding something that refers to buses that don't exist → alert | A | **Done** (17 Dec): buses are picked from the existing ones, and `checks.py` refuses a file that refers to others |
| E11 | "Load angle setting?" | P3 | Meaning unclear |

### 2.4 Validation, errors and messages

| # | Requirement | From | Status |
|---|---|---|---|
| V1 | Lots of errors and alerts, and a proper feedback structure ("more the merrier") | A, P2 | Structure done: the engine returns messages, the GUI shows them. Errors for invalid settings, no slack, non-convergence, unreadable files, internal errors, and rejected edits (text in a number column, a bus that doesn't exist). Non-convergence says whether it diverged or needs more iterations, and names the worst bus (15 Dec). Input checks done 17 Dec (`checks.py`) |
| V2 | Error when an input voltage magnitude isn't appropriate | A | **Done** (17 Dec): error outside 0.5–1.5 pu, warning outside 0.9–1.1 pu |
| V3 | Alert on references to buses that don't exist | A | **Done** (17 Dec): error when the file is opened and when it is run |
| V4 | A messages screen | P4, P7 | **Done** (Messages panel) |
| V5 | Warnings for multiple slacks, a disconnected network and unconnected buses | P1, P2, P6 | **Done** (17 Dec) |

### 2.5 Results and visualisation

| # | Requirement | From | Status |
|---|---|---|---|
| R1 | Colour-coded voltage limit violations (red) with an alarm, and a filter for them | A, P1, P2 | **Done**: red cells, red alarm in the status line, "Show violations only" |
| R2 | Label violations as overvoltage or undervoltage | P7 | **Done** |
| R3 | Where do the voltage limits come from? | P2 | **Done** (§4.5) |
| R4 | Status line at the bottom left: CONVERGED in green or NOT CONVERGED in red, plus iterations, time and max mismatch | P1, P4 | **Done**, plus an OUT OF DATE badge when the case or a solver setting is changed after a run (settings since 18 Dec evening) |
| R5 | Lowest and highest \|V\| | P4 | **Done** (Summary tab) |
| R6 | Mismatch at each iteration (a convergence graph is optional) | P1 | **Done** as numbers (Convergence tab), and since 18 Dec evening also as a log-scale plot next to them |
| R7 | \|V\| and angle profile plots | P1 | **Done** (Profiles tab, with the limits and violations marked) |
| R8 | Hover over a point on the profile plot to read that bus's values | P5 | **Done** (fast hover since 14 Dec evening) |
| R9 | Profile plots stay blank when the solution doesn't converge | P4 | **Done** (bus table too) |
| R10 | Plots can be saved or exported for the presentation | P5 | **Done**: PNG, PDF or SVG at 200 dpi |
| R11 | Branch loading, transformers included | P2 | **Done** (17 Dec): Branches tab with flows, losses, currents and loading, and an overload filter. Every transformer in the five cases is rated about 100 MVA, so the overloads there aren't realistic |
| R12 | Layout works full screen, half screen, etc. | P7 | Splitters resize; checked at half-screen width |

### 2.6 Data and reports

| # | Requirement | From | Status |
|---|---|---|---|
| D1 | Open JSON and Excel files (Excel isn't required) | P4 | **Done** (18 Dec): `.json` and `.xlsx` (one sheet per table, as the course's workbooks), needs `openpyxl` |
| D2 | Build a case in the GUI and export it as JSON or Excel | P3 | **Done**: *New case* and *Save case as*, JSON (17 Dec) or Excel (18 Dec) |
| D3 | Save a report | P4 | **Done** (17 Dec): *Save report* writes one HTML file |

### 2.7 Extra analyses

| # | Item | From |
|---|---|---|
| X1 | Location/zone analysis: grouping buses using extra data. The professor and the assistant will look into it. Since 18 Dec the sensitivity map can order the buses by electrical distance, so areas show up as blocks; there are no zones yet | P1 |
| X2 | Bring over the methods from the IEEE 33-bus study done with Somayyeh Hoca, applied to the transmission cases (IEEE33 itself isn't a test case; see `claude/ieee33-study-for-power-flow-tool.md`). **Done:** the sensitivity matrix (17 Dec), the what-if overlay (18 Dec, Compare page) and, instead of the injection window, the exact injection that reaches a limit (18 Dec, Where to act). Bus grouping only as an order in the map | P2 |
| X3 | The tool is framed as a situational awareness tool | P5 |

### 2.8 NovaSIM capabilities used in the lab (noted 17 Dec)

Source: the manuals and exported files of Experiments 1–3 in `G:\My Drive\EE\ee471\Lab`. N1–N3 are done (18 Dec), checked against the Experiment 3 files.

| # | NovaSIM capability | Used in | In PowerFlow IQ now |
|---|---|---|---|
| N1 | Continuation power flow: scale the loads and the generator P by λ from a start to an end value in steps. Loads and generators can be chosen, rows add up over several runs, failed steps stay in the table | Exp 2, 3 | **Done** (18 Dec): Load sweep page, and Loads × in the solver box. Only all loads together, not chosen ones |
| N2 | PV curves for chosen ("watched") buses, λmax and the critical bus | Exp 3 | **Done** (18 Dec) |
| N3 | Closeness to collapse at each λ: smallest singular value of the Jacobian (σmin), reactive reserve Σ(Qmax − Qg), lowest \|V\|, generators at a Q limit | Exp 3 | **Done** (18 Dec), plus an estimate of where the collapse comes |
| N4 | Iteration log as CSV: largest ΔP and ΔQ with their buses, largest Δθ and Δ\|V\|, lowest and highest \|V\|, time per part, Q-limit switches | Exp 2, 3 | Partly: largest mismatch per iteration and the Q-limit switches, on screen |
| N5 | Export the Ybus as CSV (used to find wrong parameters by comparing two matrices) | Exp 1 | **Done** (18 Dec evening): *File → Save results*, with NovaSIM's columns; matches `ybus_original.csv` of IEEE 30 |
| N6 | Export the power flow results as CSV | Exp 3 | **Done** (18 Dec evening): *File → Save results* as an Excel workbook or CSV files; *Save table* on the N−1 and Load sweep pages |

Left out: the fast decoupled method of Experiment 2, because the tool uses Newton–Raphson only.

## 3. Final demo: what the notes say

- Date: 26 Dec 2026.
- It takes 4–5 hours, with a presentation at the end. (P5)
- There won't be time to add features during the demo, so everything has to be built beforehand. (P5)
- It will most likely use a large case. (A)
- Work is in groups of two, each person with their own solver app. Tools get compared once the groups are announced. (P5, D5)
- Presentations and evaluation are individual. (P5, D7)
- It's an open design problem with no unique answer. Cost and investment details will be needed, with analyses such as investment-decision and other planning problems. (D5)
- There are more issues than long-term planning. (D7)
- Treat it like two competing firms working on a common job. Competitiveness matters, and you should be ready to "sell" your tool and the difference it makes. (D5, D7)
- Visuals matter, and plots you can export will help. (P5, D7)
- For anything you didn't implement, say "I didn't", not "I don't know". (D7)

## 4. Decisions and recommendations

### 4.1 Bus types: derive them from the elements, with overrides
Keep the physical elements (ExternalGrid, Generator, Load) separate from the bus types (slack, PV, PQ), and work out the types again on every run:
- In each island, one external grid is the slack, and the user can choose which. Other external grids default to PQ, and the user can switch them to PV or slack (T5).
- A bus with an in-service generator is PV. Any other bus is PQ.
- Any bus can be overridden to slack, PV or PQ (T1, E5, E7).

This handles several notes at once. Untick a generator and its bus is PQ on the next run, with no special code (E6). The input tables show elements and the results show the bus type actually used, which settles the naming question (E8).

### 4.2 Taking a bus out of service vs. deleting it (decided 14 Dec)
- **Out of service:** the bus and everything attached to it are de-energised, like a substation going out. The attached elements keep their own in-service flags and are shown as "de-energised" in the results, so ticking the bus back on restores them as they were.
- **Delete:** ask for confirmation, list the attached elements, then delete them together with the bus.
- Why: every program de-energises the attached elements. PSS/E refuses to solve with an in-service branch at a disconnected (type 4) bus. PowerFactory shows elements on a dead part of the network as "unsupplied" without switching them out, and SKM leaves the in-service attributes unchanged.
- **Changed on 19 Dec (independent review, M3):** "every program" was wrong. pandapower, which made the reference `Result_*` tables, keeps a line to a bus out of service in service, open at the dead end, so its charging still loads the live end (IEEE 30 with Bus 7 out: up to 4e-4 pu and 3.9 MVAr different). The program now does the same by default, with Settings → Network model to take such lines out with the bus. Transformers still go out with either bus, as in pandapower. Loads, generators and shunts at the bus are unchanged: de-energised, flags kept.

### 4.3 Islands
Find the islands from the in-service branches (`scipy.sparse.csgraph.connected_components`). Then:
- An island with a slack gets solved.
- An island with a generator but no slack (decided 14 Dec) is **not solved by default**, and a warning names its buses and generators. The fix is to make one of its buses the slack with the bus-type override (T1). An optional checkbox, "Pick a slack automatically in islands without one", off by default, promotes the largest generator and logs which one it chose. This follows PSS/E (refuses: "use activity TREE") by default and PowerWorld (picks the largest generator) as the option. PowerFactory needs a reference in each isolated area.
- An island with no source is shown as de-energised, with a warning.

All the islands that have a slack can be solved in one Newton–Raphson run. The Jacobian is block diagonal, so the sparse solver handles them together.

### 4.4 Several slacks in one island
Each slack holds its own |V| and angle, so they all act as references, and the network decides how the power splits between them. Show a warning but allow the run. Distributed slack, where participation factors share the imbalance, could be a later extra.

### 4.5 Voltage limits (decided and done 14 Dec)
Each bus uses `min_vm_pu` / `max_vm_pu` from the Node table (0.94–1.06 pu in all five cases), or 0.95–1.05 pu where a case has none. "Voltage limits: Manual" in the solver box applies one pair to every bus. The reference solutions already violate the case limits: IEEE14 3 over, IEEE30 2 over, IEEE57 39 under, IEEE300 4 over and 26 under; the tool finds exactly these.

### 4.6 Q limits
A PV bus that goes beyond Qmax or Qmin becomes PQ, with Q fixed at that limit. It goes back to PV if its voltage passes the setpoint again: at Qmax when V > V_set, at Qmin when V < V_set. Log every switch in the messages panel. The Generator and ExternalGrid tables have `min_q_mvar` and `max_q_mvar`.

### 4.7 How editing works (updated for Qt; editing done 14 Dec)
Values are edited directly in the table cells, and in-service is a checkbox column (shown next to the name). Numbers are checked, bus references are picked from a list of the existing buses, and ids, bus names and Node's `bus_type` / `node_type` are read-only. Adding a new element will use a small dialog, so the required fields and bus references can be checked before the row is created.

### 4.8 Excel
It's optional. Do JSON export first and add Excel later through pandas. **Done 18 Dec** (pandas with openpyxl), both opening and saving.

### 4.9 Measure before switching to sparse
Time the Ybus build, the Jacobian build and the linear solve separately on IEEE300 ("Try and see", P1). With the explicit textbook loops, building the Jacobian may cost more than solving it. A sparse, vectorised Jacobian still uses the same J1–J4 maths.

**Measured 14 Dec** (dense code, IEEE300, 5 iterations, on Claude's machine): Ybus 4–9 ms, mismatch ~1 ms, **Jacobian 130–200 ms**, linear solve ~20 ms. The Jacobian loops are about 85% of the solve, and only 1.2% of Ybus is nonzero (1118 of 90,000). So the vectorised Jacobian built from Ybus's nonzeros comes first; `spsolve` alone saves about 20 ms.

## 5. Plan to 26 Dec: two parallel tracks

**The interface comes first.** The engine and the GUI meet at one call, `run_power_flow(case, settings) → result`. The result holds: converged, iterations, max mismatch and mismatch history, time per stage, |V| and θ, the bus type used for each bus, islands, branch flows and loading, losses, and a list of messages (level + text). Once it's fixed, both tracks can work at the same time. The engine fills the messages list and the GUI only displays it, which is the "feedback structure" P2 asked for.

| Dates | Engine track (you) | GUI track (Claude, PySide6) |
|---|---|---|
| 11–13 Dec | Agree the interface. Timing, then sparse Ybus, Jacobian and `spsolve`, IEEE300 benchmark, default tolerance 1e-6 pu (S1–S4) | Main window that loads cases and runs the current solver, matching what the Tkinter GUI does now |
| 14–17 Dec | Bus-type model, slack selection, islands, several slacks or none (T1–T7, E5–E7). Then Q limits (S5) | Status line, messages panel, results tables with coloured cells and a filter, min/max \|V\|, profile plots with hover and save, blank when it doesn't converge (R1–R10, R12) |
| 18–21 Dec | Branch flows and loading (R11). Validation checks, with Claude supplying the skeleton (V1–V5, E10) | In-service checkboxes, editing in the table, add/delete with the cascade rules, bus-type overrides, clear element vs. bus-type labels (E1–E9). Save the case as JSON, export a report (D1–D3) |
| 22–24 Dec | Extras: N−1 sweep, load scaling, sensitivity matrix and injection window from the IEEE33 study, zone analysis if it's defined by then | GUI for the extras, what-if comparison view, plot export for the presentation |
| 25 Dec | **Feature freeze.** Build the .exe, test from a fresh clone, rehearse | — |
| 26 Dec | Final demo | — |

**Progress on 14 Dec:** the GUI track has done its 11–13 Dec and 14–17 Dec items, and from 18–21 Dec the in-service checkboxes and editing in the table, plus the new theme and Summary tiles. On the engine track, `engine.py` (the interface), the 1e-6 pu default and timing inside `newton_raphson` are in (§4.9 has the numbers). The sparse solver was done on 15 Dec.

**Progress on 17 Dec (night session):** everything planned for 14–21 Dec on both tracks is in, plus the sensitivity matrix. Left for 18–24 Dec: going through tonight's code, the other extras (N−1 sweep, load scaling, what-if view, injection window), the AI Usage Statement and the `.exe`.

**Progress on 18 Dec (night session):** the extras planned for 22–24 Dec are in: N−1 sweep, load scaling and load sweep, what-if comparison. Also goal-based sensitivities and dark mode. Left: going through the code of both nights, a build of the `.exe` on Windows, the AI Usage Statement, and the recommendations in the log, if any.
**Progress on 18 Dec (morning):** Excel cases (D1, D2) and the largest load under each outage (N−1 load limit) are in. Open recommendations: costs on the Compare page (the demo's investment questions), reserve near the weak area, zones (X1).
**Review on 18 Dec (09:10, on the user's PC):** every function was used in the window; 6 bugs and 5 confusing points found and fixed (the worst: F5 right after a cell edit ran the old value; outages that cut off load counted as secure). Log: `claude/review-2026-12-18.md` (also in the repo under `docs/`), with what was left for the user to decide.
**Evening of 18 Dec (from 20:06):** saving results and Ybus for other programs (N5, N6), solver settings changes mark the results out of date, a convergence plot (R6), and a test that every plot saves in light colours from dark mode. From 21:45: names for the case data columns (tags as tooltips), overvoltage/undervoltage filters, NovaSIM-style Settings (font size, units, decimal places, new case), and costs on the Compare page (the demo's investment questions, D5). Log: `claude/evening-session-2026-12-18.md` (also in the repo under `docs/`).
**19 Dec (independent review):** a review from scratch by another Claude session found 3 major and 11 minor findings and 10 nits. All confirmed findings are fixed: open-ended lines at a bus out of service (M3), the lower-branch test (M2), a tick box for several external-grid slacks (M1), and m1–m11. Log: `claude/review-fixes-2026-12-19.md` (also in the repo under `docs/`).

### Ideas that aren't in the notes (Claude's, for the final demo; all done on 18 Dec)
- What-if comparison: solve, change something, solve again, and see the two results side by side.
- An N−1 sweep: take each line out in turn and list the violations it causes. This fits "situational awareness".
- Load scaling, to see how far the case can be pushed.

## 6. Open questions

- P3 "Load angle setting?": the meaning isn't clear.
- P1's last bullet is cut off. It's read here as a list of test scenarios.
- P7 "the flat start issue": it's not clear what the issue was.
- The zone analysis waits on the professor and the assistant.

## 7. Reminders

- IEEE 33-bus study done with Somayyeh Hoca: the sensitivity matrix is in (17 Dec). The what-if overlay and the injection window are still only noted. See `claude/ieee33-study-for-power-flow-tool.md`.
- GenAI policy: you write the power-system code, and Claude explains it and supplies the plumbing. The GUI is now written by Claude, so the AI Usage Statement in the README should say so. Neither README has one yet.
