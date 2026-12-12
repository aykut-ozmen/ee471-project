# Project feedback analysis: power flow tool (10 Dec 2026, updated 11 Dec)

The raw notes are in [`project-feedback-raw-notes.md`](project-feedback-raw-notes.md).

**Section tags:** **A** is the feedback for me, **P1–P7** are the peer notes, and **D5 / D7** are the final-demo notes under Peer 5 and Peer 7. A point is credited to the professor only where the notes say so (P1 zone analysis, P7 flat start).

**Status column:** this is the first-review build as described in earlier sessions: `case_io`, `network`, `solver`, `results` and `gui`. I couldn't open the repo folder this time, so check each status before relying on it.

## 0. Decisions so far (11 Dec)

- **Final demo: 26 Dec 2026.**
- **GUI: move from Tkinter to PySide6 (Qt).** Claude writes the GUI code directly. The professor and the assistant weren't much interested in the GUI code itself. The power-system code is still written by me.
- **Two parallel tracks:** I work on the engine while Claude builds the GUI (§5).
- Still open: §4.2 (bus out of service / delete), §4.3 (island with a generator but no slack), §4.5 (where the voltage limits come from).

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
| S1 | Sparse Ybus, Jacobian and linear solve | A, P1, P2, P4 | Not started (dense numpy) |
| S2 | Show the solve time | A, P1 | Not started |
| S3 | IEEE300 times from the notes: 354 ms with LU but no sparse library, 20 ms with one | P1, P4 | Reference target |
| S4 | Default tolerance of 1e-6 pu | P1 | Check the current default |
| S5 | Q limits: a PV bus that exceeds its limit becomes PQ, and may later switch back to PV | P1, P4 | Not started (postponed at first review) |
| S6 | Performance vs. accuracy matters, and the final demo will most likely use a large case | A | — |
| S7 | Flat start: the professor wasn't much interested | P7 | Low priority |

### 2.2 Network topology: slack, external grids, islands

| # | Requirement | From | Status |
|---|---|---|---|
| T1 | Change the slack bus, and make any bus the slack | P1, P3 | Not started |
| T2 | Scenario: the network disconnected from the external grid | P1 | Not started |
| T3 | Two or more slacks: allow the run, show a warning, and say which one is the reference (ENTSO-E given as an example) | P1, P2 | Not started |
| T4 | Detect islands, require a slack in each, and solve disconnected networks with a warning | P1, P2, P3, P6, P7 | Not started |
| T5 | Slack ≠ external grid. Non-slack external grids default to PQ and can be switched to PV or slack (example: for Turkey, Syria acts as PQ and Europe as PV) | P3 | **Conflicts with current code**: every ExternalGrid becomes a slack |
| T6 | Warn about buses left unconnected, and/or take them out of service | P6 | Not started |
| T7 | Test scenarios: two slacks, a disconnected graph, no PV buses | P1 | — |

### 2.3 Elements, bus types and editing

| # | Requirement | From | Status |
|---|---|---|---|
| E1 | Add, delete, enable and disable elements | P2 | Add/edit dialog planned for first review (confirm); no delete |
| E2 | In-service checkboxes for buses and lines (a line checkbox acts like a circuit breaker) | P4, P6, P7 | Ybus skips `in_service = false`; no checkbox in the GUI |
| E3 | When a bus goes out of service, what happens to its loads, generators and branches? Is the whole substation out? | P4, P6 | Decision needed (§4.2) |
| E4 | When a bus is deleted, are its connected elements deleted too? | P4 | Decision needed (§4.2) |
| E5 | Bus type can be changed (e.g. a dam that is running vs. one that isn't) | P6 | Not started |
| E6 | Unticking a PV bus makes it PQ ("how though?") | P6 | Covered by §4.1 |
| E7 | A physical generator can be added as a PQ bus | P3 | Covered by §4.1 |
| E8 | Make it clear whether "Generator"/"Load" means the physical element or the PV/PQ bus, e.g. "Generator (PV buses)" | P3, P5 | Not started |
| E9 | Edit in a pop-up or directly in the table? | P3 | Settled by the move to Qt (§4.7) |
| E10 | Adding something that refers to buses that don't exist → alert | A | Not started |
| E11 | "Load angle setting?" | P3 | Meaning unclear |

### 2.4 Validation, errors and messages

| # | Requirement | From | Status |
|---|---|---|---|
| V1 | Lots of errors and alerts, and a proper feedback structure ("more the merrier") | A, P2 | Some input checks and error boxes exist |
| V2 | Error when an input voltage magnitude isn't appropriate | A | Not started |
| V3 | Alert on references to buses that don't exist | A | Not started |
| V4 | A messages screen | P4, P7 | Not started |
| V5 | Warnings for multiple slacks, a disconnected network and unconnected buses | P1, P2, P6 | Not started |

### 2.5 Results and visualisation

| # | Requirement | From | Status |
|---|---|---|---|
| R1 | Colour-coded voltage limit violations (red) with an alarm, and a filter for them | A, P1, P2 | Not started |
| R2 | Label violations as overvoltage or undervoltage | P7 | Not started |
| R3 | Where do the voltage limits come from? | P2 | Decision needed (§4.5) |
| R4 | Status line at the bottom left: CONVERGED in green or NOT CONVERGED in red, plus iterations, time and max mismatch | P1, P4 | Converged flag and iteration count shown; no colours, time or fixed position |
| R5 | Lowest and highest \|V\| | P4 | Not started |
| R6 | Mismatch at each iteration (a convergence graph is optional) | P1 | The solver already returns the mismatch history |
| R7 | \|V\| and angle profile plots | P1 | Not started |
| R8 | Hover over a point on the profile plot to read that bus's values | P5 | Not started |
| R9 | Profile plots stay blank when the solution doesn't converge | P4 | Not started |
| R10 | Plots can be saved or exported for the presentation | P5 | Not started |
| R11 | Branch loading, transformers included | P2 | Not started (no line flows yet) |
| R12 | Layout works full screen, half screen, etc. | P7 | Check |

### 2.6 Data and reports

| # | Requirement | From | Status |
|---|---|---|---|
| D1 | Open JSON and Excel files (Excel isn't required) | P4 | JSON only |
| D2 | Build a case in the GUI and export it as JSON or Excel | P3 | Not started |
| D3 | Save a report | P4 | Not started |

### 2.7 Extra analyses

| # | Item | From |
|---|---|---|
| X1 | Location/zone analysis: grouping buses using extra data. The professor and the assistant will look into it | P1 |
| X2 | **Reminder:** add the distribution network analyses done with Somayyeh Hoca (the IEEE31 graphs) | P2 |
| X3 | The tool is framed as a situational awareness tool | P5 |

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

## 4. Decisions to make before coding (my recommendations)

### 4.1 Bus types: derive them from the elements, with overrides
Keep the physical elements (ExternalGrid, Generator, Load) separate from the bus types (slack, PV, PQ), and work out the types again on every run:
- In each island, one external grid is the slack, and the user can choose which. Other external grids default to PQ, and the user can switch them to PV or slack (T5).
- A bus with an in-service generator is PV. Any other bus is PQ.
- Any bus can be overridden to slack, PV or PQ (T1, E5, E7).

This handles several notes at once. Untick a generator and its bus is PQ on the next run, with no special code (E6). The input tables show elements and the results show the bus type actually used, which settles the naming question (E8).

### 4.2 Taking a bus out of service vs. deleting it
- **Out of service:** the bus and everything attached to it are de-energised, like a substation going out. The attached elements keep their own in-service flags, so ticking the bus back on restores them as they were.
- **Delete:** ask for confirmation, list the attached elements, then delete them together with the bus. The alternative is to refuse the delete while anything is still attached.

### 4.3 Islands
Find the islands from the in-service branches (`scipy.sparse.csgraph.connected_components`). Then:
- An island with a slack gets solved.
- An island with a generator but no slack gets a warning. Choose between promoting its largest generator to slack and leaving the island unsolved.
- An island with no source is shown as de-energised, with a warning.

All the islands that have a slack can be solved in one Newton–Raphson run. The Jacobian is block diagonal, so the sparse solver handles them together.

### 4.4 Several slacks in one island
Each slack holds its own |V| and angle, so they all act as references, and the network decides how the power splits between them. Show a warning but allow the run. Distributed slack, where participation factors share the imbalance, could be a later extra.

### 4.5 Voltage limits
Check whether the case data format has per-bus limits. If it doesn't, default to 0.95–1.05 pu and make it editable.

### 4.6 Q limits
A PV bus that goes beyond Qmax or Qmin becomes PQ, with Q fixed at that limit. It goes back to PV if its voltage passes the setpoint again: at Qmax when V > V_set, at Qmin when V < V_set. Log every switch in the messages panel. Check that the generator data has the Q limits.

### 4.7 How editing works (updated for Qt)
Qt tables can be edited directly in the cell, so values are edited in the table and in-service is a checkbox column. Adding a new element still uses a small dialog, so the required fields and bus references can be checked before the row is created.

### 4.8 Excel
It's optional. Do JSON export first and add Excel later through pandas.

### 4.9 Measure before switching to sparse
Time the Ybus build, the Jacobian build and the linear solve separately on IEEE300 ("Try and see", P1). With the explicit textbook loops, building the Jacobian may cost more than solving it. A sparse, vectorised Jacobian still uses the same J1–J4 maths.

## 5. Plan to 26 Dec: two parallel tracks

**The interface comes first.** The engine and the GUI meet at one call, `run_power_flow(case, settings) → result`. The result holds: converged, iterations, max mismatch and mismatch history, time per stage, |V| and θ, the bus type used for each bus, islands, branch flows and loading, losses, and a list of messages (level + text). Once it's fixed, both tracks can work at the same time. The engine fills the messages list and the GUI only displays it, which is the "feedback structure" P2 asked for.

| Dates | Engine track (you) | GUI track (Claude, PySide6) |
|---|---|---|
| 11–13 Dec | Agree the interface. Timing, then sparse Ybus, Jacobian and `spsolve`, IEEE300 benchmark, default tolerance 1e-6 pu (S1–S4) | Main window that loads cases and runs the current solver, matching what the Tkinter GUI does now |
| 14–17 Dec | Bus-type model, slack selection, islands, several slacks or none (T1–T7, E5–E7). Then Q limits (S5) | Status line, messages panel, results tables with coloured cells and a filter, min/max \|V\|, profile plots with hover and save, blank when it doesn't converge (R1–R10, R12) |
| 18–21 Dec | Branch flows and loading (R11). Validation checks, with Claude supplying the skeleton (V1–V5, E10) | In-service checkboxes, editing in the table, add/delete with the cascade rules, bus-type overrides, clear element vs. bus-type labels (E1–E9). Save the case as JSON, export a report (D1–D3) |
| 22–24 Dec | Extras: fast decoupled method, N−1 sweep, load scaling, IEEE31 distribution analyses, zone analysis if it's defined by then | GUI for the extras, what-if comparison view, plot export for the presentation |
| 25 Dec | **Feature freeze.** Build the .exe, test from a fresh clone, rehearse | — |
| 26 Dec | Final demo | — |

### Ideas that aren't in the notes (Claude's, for the final demo)
- A second solution method (fast decoupled) to show the performance vs. accuracy trade-off on the large case. Your Exp 2 lab already compared NR and FDLF on a 300-bus system.
- What-if comparison: solve, change something, solve again, and see the two results side by side.
- An N−1 sweep: take each line out in turn and list the violations it causes. This fits "situational awareness".
- Load scaling, to see how far the case can be pushed.

## 6. Open questions

- P3 "Load angle setting?": the meaning isn't clear.
- P1's last bullet is cut off. It's read here as a list of test scenarios.
- P7 "the flat start issue": it's not clear what the issue was.
- Does the case data include voltage limits and generator Q limits? Check the data format document.
- The zone analysis waits on the professor and the assistant.

## 7. Reminders

- Add the distribution network analyses done with Somayyeh Hoca (IEEE31 graphs) before the final demo.
- GenAI policy: you write the power-system code, and Claude explains it and supplies the plumbing. The GUI is now written by Claude, so the AI Usage Statement in the README should say so.
