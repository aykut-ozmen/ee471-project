# Evening session, 18 Dec 2026 (from 20:06)

Work done by Claude (Claude Opus 5.5) after your request to add next steps (7) and (8): saving the results and Ybus for other programs, settings changes marking the results out of date, and a convergence graph; and to make sure saved plots are always light. Nothing here was committed by Claude.
Starting point: the files as delivered after the review this morning (`review-2026-12-18.md`), not yet committed by you.

**Status: finished, and tested here and on your PC.**

## 1. Saving results for other programs (step 7)

- **File → Save results** (Ctrl+E), enabled when there are results. It saves the result tables either as one Excel workbook (sheets Summary, Buses, Branches, Convergence, Ybus, Messages; the default) or as one CSV file per table (`name_summary.csv`, `name_buses.csv`, ...).
- **Ybus** is listed as its nonzero elements, one per row: `row_bus_id, row_bus_name, column_bus_id, column_bus_name, real, imaginary`. These are the columns of NovaSIM's export, so the two can be compared in a few lines of Python. On IEEE 30, the 112 nonzeros match `Exp 1/ybus_original.csv` to 7e-9 pu (NovaSIM writes fewer digits).
- **Summary** holds the case, the settings of the run (tolerance, voltage limits, load scale, Q limits) and the main numbers, so a saved file says how it was obtained.
- CSV files are written as UTF-8 with a BOM, so that Excel shows "|V|" and "−" correctly when it opens them.
- The *Save CSV…* buttons of the N−1 sweep and Load sweep pages are now **Save table…**, and offer Excel (default) or CSV.

New module `export.py` (`summary_table`, `ybus_table`, `result_tables`, `save_results`, `save_table`). Its self-check compares Ybus with NovaSIM's file when given its path (`python export.py "...\ybus_original.csv"`). Changed: `ui/main_window.py`, `ui/n1_panel.py`, `ui/sweep_panel.py`, `README.md`.

## 2. Settings changes make the results out of date (step 8, first point)

The orange **OUT OF DATE** badge used to appear only when the case was edited. It now also appears when a solver setting differs from the last run: tolerance, max iterations, voltage limits (mode and values), Loads ×, Generator P ×, *same as loads*, Q limits and automatic slack. The tooltip says why ("The case was edited and the solver settings changed after this run"). Putting a setting back to its old value removes the badge again, because the badge compares the current settings with those of the last run rather than counting changes. The note at the top of a saved report says the same.

## 3. Convergence plot (step 8, second point)

The Convergence tab now has the table on the left and a plot on the right: the largest mismatch at each iteration on a log scale, with the tolerance as a dashed line. With Q limits, every solve after a PV bus became PQ has its own colour, separated by a dotted line, so the quadratic convergence of each solve can be seen (on IEEE 30 with Q limits: 3 solves, each below the 1e-6 pu tolerance after 3 iterations). The plot follows the theme and saves like the other plots.

## 4. Saved plots are always light

This was already the intent (the toolbar's Save redraws the figure in light colours, saves it, and redraws it dark), but it had not been tested for every plot. A new test switches to dark mode and saves each of the 8 plots through its toolbar: Profiles, Where to act, Sensitivity, Compare, PV curves, Closeness to collapse, Under each outage, Convergence. All 8 files have a white background and dark text, and every plot is dark again on the screen afterwards. The report's pictures were already drawn light.

## Tests

- Module self-checks (13 modules plus `outage_limits.py ieee14 ieee30`), the regression on the five cases, and 13 window tests: all passed.
- New window test `gui_export`: Save results to Excel and CSV, Save table, the badge on and off, the convergence plot with 3 solves, the 8 plots saved in dark mode.
- Random-click tests with the new save actions: 2 runs, about 4500 actions, no errors.
- `Claude outputs\pc-checks\pc_checks.py` covers the new parts too (Save results, the badge, a plot saved in dark mode). On your PC (`run_checks.bat`, 20:30–20:35): every module check ended with exit code 0, Ybus against NovaSIM's `ybus_original.csv` gave 112 and 112 nonzeros with a largest difference of 6.7e-9 pu, and `pc_checks.py` printed ALL CHECKS PASSED.

## Who wrote what

| Part | Written by |
|---|---|
| `export.py` | Claude |
| Save results, Save table, the out-of-date logic, the convergence plot (`ui/main_window.py`) | Claude |
| Button names (`ui/n1_panel.py`, `ui/sweep_panel.py`), README | Claude |
