# Morning session, 18 Dec 2026 (from 07:30)

Work done by Claude (Claude Opus 5.5) after your request "Now add 'largest load under each outage' and 'opening Excel cases'", which were recommendations 2 and 3 in `night-session-2026-12-18.md`. Nothing here was committed by Claude.
Starting point: your commit of 07:25 ("Add N-1 sweep, load sweep, compare page and dark mode; fix slack angle").

**Status: finished, and tested here and on your PC.** It needs one more package, openpyxl, which is now in `requirements.txt` and installed in your `code\.venv`.

## 1. Excel cases

- **File → Open case** opens `.xlsx` workbooks as well as JSON, and so does dropping a file on the window. The course's workbooks in `cases/excel` work as they are: every table is a sheet with the same name and columns as in the JSON file.
- **Save case as** can write a workbook too (one sheet per table). A case opened from Excel is offered as Excel again.
- A workbook edited by hand is tidied as a JSON file is: blank rows, empty columns, 1/0 for true/false, numbers typed as text, numbers as bus names. Extra sheets (notes, say) are kept but not used.
- Without openpyxl, opening a workbook gives an error that says `pip install openpyxl`. Saving over a workbook that Excel has open says to close it there first.
- `PowerFlowIQ.spec` no longer excludes openpyxl. The executable grows by about 0.5 MB.

Changed: `case_io.py` (`load_case` and `save_case` choose by the file extension; new `load_excel`, `save_excel`, `tables_to_save`), `ui/main_window.py` (open and save dialogs, drop), `requirements.txt`, `PowerFlowIQ.spec`, `main.py` (docstring).

## 2. Largest load under each outage

On the **Load sweep** page, a new tab **Under each outage**. It runs the load sweep without any outage, and then once with each line or transformer (or generator) out of service in turn, with the settings at the top of the page.

- The smallest of the largest loads is the **N−1 load limit**: up to there, the network has a solution after any one of these outages. It shows directly how much more load an investment makes possible: add the line or capacitor, run it again, and compare.
- **Bars:** the worst outages, each starting at the first load scale, so their length is the margin. Red: no solution even at the first scale, so load would have to be cut (the bar goes to the left). Orange: less than 5 % margin. WECC's planning criterion asks for a solution at 105 % of the peak load after a single outage (TPL-001-WECC-CRT-4, WR3.3); the constant is `MIN_MARGIN` in `outage_limits.py`. As many bars are drawn as fit; the table has all outages.
- **Table:** largest load (scale and MW), change from no outage, margin, lowest |V| there, generators that reach a Q limit just past it, buses and load cut off. Sortable, and *Save CSV…*.
- **Sweep this outage** (or a double-click on a row) runs the full sweep with that element out and shows its PV curves and closeness to collapse, with the curves without any outage dashed. An outage without a solution at the first scale is swept from no load.
- Progress bar and Stop, as for the other studies. Stopped half way, the limit is "of the outages done so far".

The new module is `outage_limits.py`. Three things make it much faster than a full sweep per outage:

1. **Jump.** Most outages lower the largest load only a little. So each outage is first solved at the highest step that the sweep without outages reached, starting from that sweep's solution there. If that works, the steps below it are skipped. If not, the steps are taken from the start, as in a normal sweep.
2. **No rebuilding.** When the outage leaves every bus connected, Newton–Raphson runs directly on Ybus without the branch's four stamps, as in the N−1 sweep. The injections and Q limits at any load scale are worked out from two solved runs of the case, because they change linearly with the scale (`Injections`). Outages that split the network or take a generator out are solved with `run_power_flow`.
3. **Cheap checks.** Only the sign of det J is checked (upper part of the PV curve), not σmin. A failed step is not tried again from a flat start: in about 1500 failed steps on IEEE118, a flat start never found a solution, and every failure costs as much as several solutions.

Time on your PC: IEEE 30 about 3 s, IEEE 118 about 27 s with Q limits, IEEE 300 about 110 s (without Q limits; it has no solution with them). Claude's test computer is about 1.5 times faster.

**Results on the course's cases** (loads × from 1 to 5, step 0.1, generators following the loads, lines and transformers):

| Case | Q limits | Largest load, no outage | N−1 load limit | Set by |
|---|---|---:|---:|---|
| IEEE 14 | on | 1.777 | 0.977 | Line 0, Bus 1–Bus 2 |
| IEEE 14 | off | 4.060 | 1.344 | Line 0, Bus 1–Bus 2 |
| IEEE 30 | on | 1.366 | 0.758 | Line 0, Bus 1–Bus 2 |
| IEEE 30 | off | 2.959 | 1.257 | Line 0, Bus 1–Bus 2 |
| IEEE 57 | on | 1.414 | 0.528 | Line 39, Bus 35–Bus 36 |
| IEEE 57 | off | 1.471 | 0.519 | Line 39, Bus 35–Bus 36 |
| IEEE 118 | on | 2.078 | 1.262 | Transformer 0, Bus 8–Bus 5 |
| IEEE 118 | off | 3.188 | 1.853 | Line 6, Bus 8–Bus 9 (cuts off Bus 9 and Bus 10 with its 450 MW generator) |
| IEEE 300 | off | 1.415 | 0.516 | Line 87, Bus 54–Bus 56 |

So with Q limits, IEEE 14, 30 and 57 are not N−1 secure even at their own load: at least one outage leaves no solution at loads × 1. Without Q limits, IEEE 57 and IEEE 300 aren't either. IEEE 118 keeps 26 % margin with Q limits.

Small changes elsewhere: `load_sweep.py` keeps a `Snapshot` of every solution (to start from), the sweep's settings and its first result, and has `grid()` for the steps. `stability.py` has `lower_branch` for a solution given by its arrays. `ui/sweep_panel.py` has the new tab, `ui/main_window.py` the two new jobs.

## 3. Bugs found on the way, all fixed

1. **Crash with a kept reference (from last night).** With *Keep as reference* on, running the same sweep again without changing the case crashed with "The truth value of an array … is ambiguous". The panel compared two sweeps with `==`, which compares their arrays. Now it compares by identity, and the result classes can't be compared with `==` at all (`eq=False`). Found by the random GUI test; checked on your commit to be sure it was there before.
2. **A load scale that is not a number** (only possible from code, not from the window) crashed `run_power_flow` while it wrote its error message. It now gives a clear error, and the message code copes with a mismatch history that has no number in it.
3. In the new code: a study with no outages to take out drew an empty table that the chart couldn't read. Fixed before delivery.

## 4. Tests

- **Excel:** all five workbooks give the same tables as the JSON files and exactly the same power flow results; saving as a workbook and opening again gives the same tables; a hand-edited workbook opens and solves; the window opens, saves and accepts dropped workbooks; without openpyxl the error says what to install. `python case_io.py` now checks the workbooks too.
- **Largest load under each outage against a full load sweep of every outage case:** 665 outages of IEEE 14, 30, 57, 118 and 300, with and without Q limits. 664 identical to every digit; one (IEEE 57, Line 11, no Q limits) is 0.0008 lower, below the 0.001 resolution. `python outage_limits.py ieee14 ieee30` repeats this check.
- **Window:** the new tab on IEEE 14, 30, 118 and 300, light and dark, small and full-HD windows; Stop half way; edited case (out of date, and *Sweep this outage* refuses until the study is run again); new case clears it.
- **Random GUI test:** about 10 000 random actions over 9 runs, now including Excel files, the outage study and *Sweep this outage*. No errors after the fixes above.
- **Unchanged:** regression on the five cases, Q limits against pandapower, N−1 against pandapower (874 outages), Experiment 3 (every digit), the earlier GUI tests.
- **Packaged program:** built with `PowerFlowIQ.spec` on Linux; Excel and the outage study work in it.
- **On your PC** (08:42–08:48, at your request): openpyxl 3.1.5 installed in `code\.venv`; every module's self-check, the outage limits against full sweeps on IEEE 14 and 30, and `Claude outputs\pc-checks\pc_checks.py` (Excel against JSON on all five cases, the outage study on IEEE 30, 118 and 300, and the window off screen: open and save a workbook, drop, the new tab, *Sweep this outage*, the reference fix, dark mode) all passed. The log is `Claude outputs\pc-checks\log.txt`; the folder is ignored by git.

## 5. Who wrote what, for the AI Usage Statement

| File | This morning |
|---|---|
| `outage_limits.py` | New, written by Claude |
| `case_io.py` | `load_excel`, `save_excel`, `tables_to_save` and the Excel part of `load_case` / `save_case` are by Claude. The JSON reading, which Claude had supplied for the first review, is unchanged |
| `load_sweep.py`, `stability.py`, `engine.py`, `ui/sweep_panel.py`, `ui/main_window.py`, `README.md`, `PowerFlowIQ.spec`, `requirements.txt`, `main.py` | Extended by Claude (see above). In `engine.py` only the check of the scales and the message fix |
| Everything else | Not changed |

As in the night sessions, I wrote it all in full, without skeletons.

## 6. What to be able to explain

1. `largest_load` and `climb` (`outage_limits.py`): the same stepping and halving as `run_sweep`, and why the jump to the base case's last step gives the same answer: a solution on the upper part of the curve there means the outage would normally have solved at the steps below too. The check against full sweeps found no case where the jump changed the result.
2. `Injections` (`outage_limits.py`): why P, Q and the Q limits are straight lines in the load scale, and why two solved runs are enough. *Try:* print P at two scales and at their midpoint.
3. `QuickOutage`: the same four stamps as in the N−1 sweep, now at any load scale.
4. Why the N−1 load limit is the minimum, and what WECC's 5 % means.

## 7. Choices you may want to change

- **5 % margin** for the orange colour, from WECC. Another utility may use another number: `MIN_MARGIN`.
- **Lines and transformers** are ticked by default, generators not (as on the N−1 page). With generators, IEEE 118 takes about 1.7 times as long, because each generator outage rebuilds the case, and its limit drops a little, to 1.255 (Gen 38 out).
- **No flat-start retry** after a failed step (see 2.3). Measured, not assumed, but only on the course's cases.
- An outage with no solution at the first scale is swept **from no load**, to show how far the load would have to come down.
- **"Change (MW)"** compares the load at each outage's largest scale with the largest load without outages. With part of the network cut off, it includes the load that was cut off.

## 8. Recommendations still open (from the night log)

1. Costs on the Compare page (investment and cost of losses). Still the biggest gap for the demo's planning questions.
4. Reserve near the weak area.
5. Zones, once the professor says what is meant.
