# Night session, 18 Dec 2026 (from 01:05)

Work done by Claude (Claude Opus 5.5) while you were away. Nothing here was committed by Claude.
Starting point: the commit of 17 Dec 23:38 (`cb7ad2d`).

**Status: finished. Everything planned is done, tested and in the repo. Nothing was committed.**

## Plan, in order

| # | Step | State |
|---|---|---|
| 1 | Review of all the code, and fixes | done |
| 2 | N−1 sweep | done |
| 3 | What-if comparison | done |
| 4 | Load scaling, load sweep, PV curves and closeness to collapse | done |
| 5 | More meaningful sensitivity maps | done |
| 6 | Second review from scratch | done |
| 7 | Dark mode | done |
| 8 | Trial build of the executable (not in the plan) | done, on Linux |

## Log

All code below was written by Claude, unless a line says otherwise. The equations in your own lines were not changed; where one of your files was touched, it says exactly what.

### Step 1: review of all the code

I read every file and then tried to break the engine with unusual cases. These were wrong, and are fixed:

1. **Wrong results when the slack angle isn't near 0° (the most important one).** The data format says the slack angle is "not necessarily 0", but every other bus started at 0°. With the slack at 90°, IEEE14 said CONVERGED with 2265 MW of losses instead of 13.4: a real solution of the equations, but not one a network can run at. IEEE57, 118 and 300 didn't converge at all from 90°.
   - `network.py`, new function `start_angles`: every bus now starts at the angle of its slack, minus the phase shifts of the transformers on the way. With the slack at 0° and no phase shifts, nothing changes.
   - All five cases now give the right solution at every slack angle tried (−150° to 180°), and IEEE14 also with phase shifts of 30°, 60°, 150° and 180°.
2. **No warning for such a solution.** New `check_plausible` in `engine.py`: a warning if |V| is below 0.5 pu, or the angle across a branch is above 90°.
3. **Text in a number column crashed the run** (for example `"21.7"` instead of `21.7`), and `"false"` written as text in `in_service` counted as true. New `tidy_columns` in `case_io.py` corrects what can be corrected when a case is opened. The rest is reported by `checks.py`.
4. **OUT OF DATE was missing** when the case was edited while a run was still going.
5. **Q limits, rare cases** (`newton_raphson_q_limits`): if the buses were still switching after the last allowed solve, the bus types returned didn't belong to the voltages returned. And a Jacobian that became singular after a switch was reported as wrong impedances.
6. **A transformer with `pfe_kw` exactly equal to its no-load power** could give a square root of −1e-20 (NaN). In your T-model lines, `xk` and `bm` now use `max(..., 0.0)` inside the square root. The formula is the same.

Also changed in your files: the old "TODO 14" comment in `solver.py` is gone.

**Tests:** the five cases against the reference (voltages, angles, loading, losses), Q limits against pandapower on IEEE14 to 118 (largest difference 5e-15 pu), all self-checks, and the GUI.

### Step 2: N−1 sweep

**New file `contingency.py`**
- `run_n1`: solves the base case, then takes every line and transformer (and every generator, if ticked) out in turn.
- `solve_without_branch`: the quick way for most outages. If every bus is still connected, the bus types and injections don't change, so only the four stamps of that branch leave Ybus. Newton-Raphson starts from the base case's voltages, and tries a flat start if that fails.
- If the outage splits the network, or a generator goes, the whole case is worked out again with `run_power_flow`.
- "New" violations and overloads are the ones the base case doesn't have. This matters, because IEEE57 already has 39 undervoltages to begin with.
- The worst come first: no solution, then part of the network cut off (most load first), then the number of new problems, then the highest loading.

**New files `ui/n1_panel.py` and `ui/worker.py`**: the N−1 page, and a general background thread with progress and Stop. The sweep can be stopped, and the outages solved so far stay.

**Tests**
- All 874 outages in the five cases (lines, transformers and generators) against pandapower: both agree on which ones have a solution, and on which buses are cut off. Lowest voltage within 1e-6 pu, highest loading within 1e-4 %, losses within 1e-4 MW.
- The quick way against a full run of the changed case: |V| within 2e-8 pu.
- Time on Claude's machine: IEEE118 0.8 s (186 outages), IEEE300 about 6 s (411 outages).

**Worth knowing for the demo:** the overloads depend on the ratings, and the ones in the five cases look like placeholders (see last night's log). The voltage results don't have that problem.

### Step 3: what-if comparison and load scale

**New file `compare.py`**: `compare_buses`, `compare_branches` (matched by name, so elements may be added or deleted in between) and `totals_table`.

**New file `ui/compare_panel.py`**: the Compare page. "Keep the latest run as…" stores a result with its case. Every version is a column in Totals, and A and B are compared bus by bus and branch by branch. "Go back to version B" makes that case the open one again, so it also works as an undo.

**Load scale** (`Loads ×` and `Generator P ×` in the solver box): `scaled_case` in `engine.py` multiplies P and Q of every load and P of every generator for that run only. The generators follow the loads by default, as in Experiment 3. A warning lists the generators that the scale pushes above `max_p_mw`.

**GUI:** the right side now has pages: Results, N−1 sweep and Compare. The two options share a row, so that the load scale fits. All colours are now in one place in `ui/theme.py`.

### Step 4: load sweep, PV curves and closeness to collapse

**New file `load_sweep.py`**
- `run_sweep`: solves at 1.0, 1.1, 1.2, ... Each run starts from the solution before it. After the first failure, the interval is halved until the largest load is known to within 0.001, so you don't have to run it twice as in NovaSIM.
- A solution counts only if it is on the upper part of the PV curve (positive determinant of J) and the Q limits settled.
- `collapse_outlook`: where the collapse would be expected, worked out at every point from what is known so far.

**New file `stability.py`**: σmin, the critical buses (right singular vector) and the sign of the determinant. The last one now also gives a warning after a normal run.

**Closeness to collapse, from your Experiment 3 report.** You found that the reserve warns earliest and falls almost linearly, that σmin is useful only close to the nose, and that a line through σmin² hits it almost exactly. So the estimate uses two straight lines, one through the reserve and one through σmin²:
- While there is reserve left, the line that reaches zero **first** counts. This starts with the reserve, as you suggested.
- Once the reserve is used up (below 1% of all Qmax), only σmin² counts.

I added the "first" rule because switching only when the reserve is used up doesn't work on larger cases. IEEE118 collapses with 48% of its total reserve left, and IEEE57 with 7%, because one area runs short while generators elsewhere still have plenty. With the rule, the estimate switches to σmin² earlier there.

| Case (with Q limits) | Largest load | Estimate on the way |
|---|---|---|
| Experiment 3 (`ieee30` of NovaSIM) | 2.853 | 2.2–2.5 from the reserve (early, on the safe side), 2.88 at 2.70 and 2.862 at 2.80 from σmin² |
| IEEE57 | 1.414 | 1.48 at 1.10, 1.42 at 1.20 |
| IEEE118 | 2.078 | 4.3 at 1.10, 2.9 at 1.80, 2.6 at 2.00: too optimistic, because 33 generators reach their limits one after another |

**New file `ui/sweep_panel.py`**: the Load sweep page. *Keep as reference* draws an earlier sweep dashed, for comparisons like Task 2 against Task 3.

**Summary tab:** new tile with the reactive power reserve.

**Tests**
- Against your Experiment 3 files: at all 24 converged load scales of Task 2 and all 27 of Task 3, |V| of the watched buses, σmin, the reserve and the lowest voltage agree to every digit in the CSV. The critical buses at 2.85 are the same too: 19 (1.00), 18 (0.99), 20 (0.96), 14 (0.91).
- Task 3 (10 MVAr at Bus 30): 2.882 against your 2.88. Bus 27 reaches its limit at 2.70 instead of 2.50, as in your report.
- Two-bus system of Task 1: 2.500, 1.566 and 3.453 pu, against the exact 2.500, 1.567 and 3.453.
- σmin and the determinant against numpy on all five cases.

**Worth knowing for the demo**
- IEEE300 has no solution with Q limits at its normal load (see last night's log), so untick *Q limits* there. Without them it goes up to 1.415.
- On IEEE118 the curve doesn't end in a smooth nose. It ends where the generator at Bus 10 reaches its Q limit, with σmin still at 0.10. This is the limit-induced bifurcation of your Preliminary Reading, Section 4.

### Step 5: more meaningful sensitivities

A map of every bus against every bus doesn't answer a question by itself. So there are two changes.

**New tab "Where to act"** (`ui/action_panel.py`). You choose a goal, and it ranks the buses where 1 MVAr or 1 MW helps most:
- raise or lower a voltage (one bus, or the average of all buses outside their limit)
- relieve a line or transformer
- reduce the P losses
- find the weakest buses (the largest change of a bus's own |V|)

It starts with a problem the case has, if there is one. *Find exact amount* uses real power flows, because the straight line is off for large gaps. *Test it* puts the result on the Compare page. If you like it, "Go back to version B" there makes it the open case.

Example on IEEE57: Bus 31 is at 0.720 pu. The straight line says 15.1 MVAr, which really gives only 0.850 pu. The exact amount for 0.94 pu is 23.7 MVAr. With P it isn't possible at all: |V| at Bus 31 peaks at 0.834 pu and then falls again.

**`sensitivity.py`**
- `effect_on_voltage`, `effect_on_losses`, `effect_on_loading`: the derivatives of one number with respect to the angles and voltages, g. The effect of all the injections is gᵀ·J⁻¹, found with one solve of Jᵀ·e = g.
- `closeness_order`: an order of the buses by electrical distance.

**`compare.py`**: `with_injection` (adds a capacitor, a reactor or a negative load to a copy of the case) and `amount_to_reach` (secant method).

**The map** has two new boxes. *Group buses that move together* puts electrically close buses next to each other, so areas show up as blocks: on IEEE57, for example, Buses 25 and 30 to 33. *Relative* shows how far the influence of a bus reaches.

**Tests:** the three effects against power flows with ±0.01 MW or MVAr on IEEE14 to 118, largest difference 3e-8. The exact amounts were solved again, and every one reaches its limit.

### Step 6: second review from scratch

I read the engine, the studies and the window again from the start, then ran random tests. Found and fixed:

1. **Starting from an earlier solution could go wrong when the slack changes.** If an outage splits the network and the new island gets another slack, the old angles don't fit any more. Newton-Raphson then found the solution |V| = 0, which satisfies the equations at a bus without load but means nothing. `starting_point` in `engine.py` now uses the earlier voltages only in islands that keep their slack.
2. **A solution with |V| = 0 was accepted** in such rare cases. It now counts as not converged, with a message that says why (`ZERO_VOLTAGE` in `solver.py`).
3. **An infinite Q limit** could be used when a generator at its limit was taken out, while its bus was set to PV by hand.
4. **The N−1 sweep stopped with an error** if part of the base case was an island without a slack. Such branches are now left out.
5. **Going back to a version while a calculation was running** could have shown the results of one case with the tables of another. It now waits.
6. Going back to a version no longer throws away the N−1 sweep, the load sweep and its reference. They're marked as out of date.
7. The report, the Summary tab and the Compare page now show the load scale.

In `solver.py`, one change is inside `newton_raphson`: it now also stops when a voltage reaches exactly 0, because the Jacobian divides by it. `mismatch` (apart from the comment), `jacobian`, `jacobian_sparse`, `jacobian_pattern` and `power_injections` didn't change.

**Tests**
- 3000 random cases on IEEE14, 30, 57 and 118: elements out of service, bus types, slack angles, phase shifts, load scales, Q limits. No crash. In all 2012 that converged, P and Q balance at every bus within 1e-6 MW.
- In 75 of these cases also a load sweep and an N−1 sweep (9809 outages). 689 of the outages were solved again from scratch, with no differences.
- About 1900 random clicks and edits in the window: no errors.
- The comparisons with pandapower and with your Experiment 3 files again, with the same results.

### Step 7: dark mode

**View → Dark mode** (Ctrl+D). It's remembered for the next start. All the colours are in two lists in `ui/theme.py`, `LIGHT` and `DARK`, and every plot is drawn again when you switch. Saved plots and the report always use the light colours, so they fit on slides. Checkboxes have a new look in both modes, because the old ones were almost invisible in the dark.

### Step 8: trial build of the executable

I built the program with PyInstaller on Linux, to see whether anything is missing. Two problems came up that the Windows build would have had too:
- **Saving a plot as PDF or SVG failed** in the packaged program. Matplotlib loads those parts only when they're needed, so PyInstaller doesn't find them.
- **Size:** 147 MB with the old command. GitHub refuses files over 100 MB.

**New file `code/PowerFlowIQ.spec`** fixes both. The command is now `pyinstaller PowerFlowIQ.spec`. From the Windows versions of the packages, I estimate about 80 MB for the `.exe`. The packaged program ran through every page here, PDF and SVG export included. `.gitignore` excluded all `.spec` files, so I added an exception for this one.

**Please build it once on Windows soon**, not on the 25th. That's the one thing I can't do from here.

## All tests at the end

- The five reference cases: |V| within 4e-9 pu, angles within 2e-7 degrees, loadings within 3e-7 %.
- pandapower: Q limits on four cases, and 874 single outages.
- NovaSIM: 51 load scales from your Experiment 3 files.
- Exact formula: Pmax of the two-bus system.
- 3000 random cases, 9809 random outages, about 3500 random clicks and edits: no errors.
- Speed: the same as before tonight. IEEE300 takes about 21 ms here, against 22 ms for your last commit on the same machine.
- All of this ran on Linux with the same package versions as your `.venv`. **It has not been run on your PC yet.** Start with `python main.py` and click through the pages.

## Who wrote what, for the AI Usage Statement

| File | Tonight |
|---|---|
| `contingency.py`, `compare.py`, `load_sweep.py`, `stability.py`, `PowerFlowIQ.spec`, `ui/n1_panel.py`, `ui/compare_panel.py`, `ui/sweep_panel.py`, `ui/action_panel.py`, `ui/worker.py` | New, written by Claude |
| `engine.py`, `checks.py`, `sensitivity.py`, `report.py`, the rest of `ui/`, `README.md` | Extended by Claude |
| `network.py` | `start_angles` and the `shift` of a branch are by Claude. In your T-model lines, `max(..., 0.0)` was added inside two square roots. Nothing else changed |
| `solver.py` | `newton_raphson_q_limits` (by Claude, from last night) can now start from an earlier solution. `newton_raphson` also stops when a voltage is exactly 0. The formulas didn't change |
| `case_io.py` | `tidy_columns` is by Claude. `load_case`, which Claude had supplied for the first review, didn't change |
| `results.py`, `topology.py`, `main.py` | Not changed |

As last night, I wrote all of this in full, without skeletons. The policy wants you to be able to explain and change every line, and tonight added a lot of lines. So the list below matters more than any new feature.

## What to be able to explain, in this order

1. `start_angles` (`network.py`): why every bus starts at the slack's angle. *Try:* set the slack to 90° in IEEE14, with and without it.
2. `solve_without_branch` (`contingency.py`): why only four numbers leave Ybus, and when that isn't enough.
3. `run_sweep` (`load_sweep.py`): why each run starts from the one before, and why stepping can't pass the nose. You know the theory from Experiment 3.
4. `collapse_outlook` (`load_sweep.py`): the two straight lines, and why the first to reach zero counts. *Try:* use σmin instead of σmin².
5. `voltage_stability` (`stability.py`): σmin, the right singular vector, and the sign of the determinant.
6. `_effect` (`sensitivity.py`): why one solve with Jᵀ gives the effect of every bus. *Try:* rank the buses by their effect on the Q losses.

## Recommendations

For you to pick from. The first three are the most useful for a planning problem, I think. **2 and 3 were done on the morning of 18 Dec: see `morning-session-2026-12-18.md`.**

1. **Costs on the Compare page.** An investment cost per version, and the cost of the losses per year from a price and an hours figure. Your notes say the demo needs cost and investment details, and the tool has nothing for them yet. *Small.*
2. **Largest load for every outage.** Run the load sweep under each N−1 outage. The smallest result is how far the load can grow with the network still safe after any single failure, so it shows directly how much more load an investment makes possible. *Medium. The two parts exist already.*
3. **Reading the Excel files.** The project definition says "two input files for each case", and the course gives each case as JSON and Excel. Your notes say that Excel isn't mandatory, but if the demo case comes only as `.xlsx`, you couldn't open it. *Small, needs `openpyxl`.*
4. **Reserve near the weak area.** The total reserve hides local shortages (IEEE118 collapses with 48% left). Weighting each generator by its effect on the critical bus would give an earlier and more honest warning. *Medium.*
5. **Zones.** "Group buses that move together" already orders the buses by electrical distance. Cutting that order into areas would give a zone analysis (X1), with the reserve, load and losses per zone. *Medium. Better to wait for what the professor means by zones.*
6. **The studies in the report.** N−1 table, PV curves and version comparison in the HTML report. *Small.*
7. **The lower part of the PV curve** with a real continuation power flow. It looks complete, but adds little to the decisions. *Large.*

I would not add anything after the 23rd.

## Not done

- The `.exe` itself, which has to be built on Windows.
- The AI Usage Statement.
- From NovaSIM: CSV files of the iteration log, the Ybus and a single power flow. N−1 and the load sweep do have *Save CSV*.

## Choices I made that you may want to change

- Generators follow the load scale by default, as in NovaSIM. In the load sweep, Q limits are on by default; in the normal run they're off.
- "New" problems in the N−1 sweep are compared with the base case. An overload that was already there and gets worse isn't counted as new.
- The reserve counts as used up below 1% of all Qmax (`RESERVE_USED_UP`).
- Opening another case forgets the versions on the Compare page.
