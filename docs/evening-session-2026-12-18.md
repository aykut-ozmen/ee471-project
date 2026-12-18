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

---

# Part 2, from 21:45

Work done by Claude (Claude Opus 5.5) after your request of 21:45: voltage filters, names for the case data columns (with the tags as tooltips), Bus Type Override next to Bus Type, NovaSIM's settings (font size, units, decimal places), base power and frequency for a new case, the result labels you listed, the costs on the Compare page, and a check of every page in light and dark mode. Nothing here was committed by Claude.

**Status: finished, and tested here and on your PC.**

## 1. Case data column names

- Every column has the name from your list, with its unit; resting the mouse on a header shows the JSON tag in bold and a one-line meaning from the course's format document. The Add dialog uses the same names.
- Two corrections to the list: `tap_step_degree` is in degrees, so it is "Step Size (Angle) (deg)", not (%). In the Shunt table `p_mw` and `q_mvar` are per section (the shunt's power is sections × these), so there they are "Active Power per Section (MW)" and "Reactive Power per Section (MVAr)".
- Not in the list, named the same way: Min. Q, Max. Q, Node Type.
- Bus Type Override now sits right after Bus Type in the Node table (on screen only; files keep their order).
- `node_type` is pandapower's kind of bus: "b" = busbar ("n" node and "m" muff in pandapower; the course's cases only have "b"). It doesn't affect the power flow.
- `sections` / `maximum_sections`: a capacitor or reactor bank is made of sections that are switched in steps; `sections` is how many are in operation, `maximum_sections` how many are installed.

## 2. Result labels

- Buses: P<sub>gen</sub>, Q<sub>gen</sub> (drawn as subscripts in the header), Lower Voltage Limit (pu), Upper Voltage Limit (pu). Branches: P<sub>from</sub>, Q<sub>from</sub>, P<sub>to</sub>, Q<sub>to</sub>, P<sub>loss</sub>, Q<sub>loss</sub>, I<sub>from</sub>, I<sub>to</sub>. The HTML report uses the same titles.
- Profiles: "Voltage Magnitude (p.u.)" and "Voltage Angle (deg)"; θ in the hover box.
- Where to act: "p.u. per MVAr" (other goals keep MW, % per MVAr or MW).
- Convergence plot: p.u. N−1 sweep: "On branch" (and "At bus", also on the Load sweep page). Compare page: p.u. in the Totals, Buses, plot and readout.

## 3. Voltage filters

*Show overvoltages only* and *Show undervoltages only* next to *Show violations only*, each with its count. One works at a time: ticking one unticks the others.

## 4. Settings (View → Settings, Ctrl+,)

As in NovaSIM, remembered between sessions:
- **General:** window font size Small / Medium / Large / Extra large (8, 9, 10.5, 12 pt; Medium is the usual Windows size). The tiles, table rows and fixed-width boxes follow it.
- **Units:** case data kV/V, MW/kW, MVAr/kVAr, MVA/kVA, kA/A; results p.u./kV, MW/kW, MVAr/kVAr. Case values are shown and typed in the chosen units and kept in the course's units, so files don't change. |V| in kV is |V| × the bus's base kV.
- **Number format:** decimal places in the tables, or Auto. NovaSIM's "Diagram" significant figures are left out, because PowerFlow IQ has no single-line diagram.
- **New case:** base power (apparent) (MVA) and 50 or 60 Hz, which File → New case starts with.

The New case dialog already asked for the base power and the frequency (50 or 60 Hz), and the frequency was already used where it matters: the line susceptance B = 2π·f·C in your `branch_admittances`. It is the only place frequency enters, because the reactances in the case are given at the system frequency. The status line now shows the base power and frequency of the open case (the IEEE cases are 100 MVA, 60 Hz).

## 5. Costs on the Compare page

A **Costs** tab compares every kept version with A:
- **Investment**, from what the version has more than A: a new line (length × cost per km), a new or larger transformer (MVA × cost per MVA), a new or larger capacitor or reactor (MVAr × sections × cost per MVAr), a new or larger generator (MW × cost per MW). Set-points, taps, dispatch and switching are operation, so they cost nothing, but they are listed so every difference can be seen. Double-click a cost in the list to type another.
- **Losses saved** in MW, MWh a year (× hours × loss factor) and money (× energy price), the **annuity** of the investment, the **simple payback** and the **NPV** over the lifetime at the discount rate.
- Voltage violations, overloads and lowest |V|, A → version.
- **Work out N−1 load limits** runs *Under each outage* for every version, with the settings of the Load sweep page, in the background (with Stop), and adds the N−1 load limit, the MW gained and the investment per MW gained.
- A note when the load differs between A and the version, because then part of the loss change comes from the load.
- *Prices and unit costs…* opens the inputs. They start as placeholders (60 $/MWh, 8 %, 30 years, 400,000 $/km, 20,000 $/MVA, 15,000 $/MVAr, 1,000,000 $/MW), are remembered, and are shown in one line above the table. *Save table…* saves it as Excel or CSV.
- In the IEEE cases every line is 1 km long (the per-km values are the whole line), so the cost per km is the cost of one line there.

New modules: `costs.py` (calculation, with a self-check) and `ui/costs_panel.py`.

## 6. Light and dark mode

Every page, tab and dialog was captured in both themes (42 screenshots, plus the Settings pages) and looked at. Found and fixed:
- Radio buttons (new in Settings and New case) were almost invisible in dark mode: they now have their own style in both themes.
- The decimal places box had broken arrows in dark mode: it is a list now (Auto, 0–8).
- The Settings page list overlapped when opened in dark mode: fixed row heights.
- Closeness to collapse: when every generator is at Qmax, the reactive reserve plot showed rounding noise on a 10⁻⁷ scale; values under 0.001 MVAr are now 0, and the axis goes to at least 1 MVAr.
- The legends of the voltage profile plots (Profiles and Compare) covered some buses: they are now above the plot, at the right of the title.

## Tests

- Module self-checks (14, with `costs.py`), `outage_limits.py ieee14 ieee30`, the regression on the five cases, and 16 window tests (new: `gui_labels`, `gui_costs`, `gui_themes`): all passed.
- Random-click tests with Settings, filters, costs and Add in the mix: 2 runs, about 3800 actions, no errors.
- `pc_checks.py` covers the names and tooltips, the undervoltage filter, kW and kV in Settings, and the costs with N−1 load limits. On your PC (`run_checks.bat`, 22:20–22:26): every module check, `costs.py` included, ended with exit code 0, and `pc_checks.py` printed ALL CHECKS PASSED.

## Who wrote what

| Part | Written by |
|---|---|
| `costs.py`, `ui/costs_panel.py`, `ui/labels.py`, `ui/settings_dialog.py` | Claude |
| Rich-text headers, tooltips, units and decimals in `ui/table_model.py`; font size in `ui/theme.py` | Claude |
| Filters, labels, Settings and costs wiring in `ui/main_window.py`; labels in the other `ui/` files, `compare.py`, `report.py`; README | Claude |
| Column names | You (list), Claude (two corrections, the missing ones, the tooltips) |

---

# Part 3, from 22:41

Work done by Claude (Claude Opus 5.5) after your request of 22:41. Nothing here was committed by Claude.

**Status: finished, and tested here and on your PC.**

- **Tap limits:** "Min. Tap Position" and "Max. Tap Position".
- **Node Type:** shown as "busbar" (the file keeps "b"; "n" and "m" would show as node and muff). The column is read-only, so nothing else changes.
- **p.u.:** the Summary tiles (Max mismatch, Lowest and Highest |V|, the manual-limits line) and the Buses tab (|V|, Lower and Upper Voltage Limit) now say p.u.; so do the report's bus table and max mismatch, which mirror them. Settings → Units shows "p.u." too.
- **Dark-mode plot title:** the Profiles title was black in dark mode, because a left-aligned title is a different text object in matplotlib, and the colouring only reached the centred one. All title positions follow the theme now.
- **Top bar:** File, **Settings** and **User's Manual**. The View menu is gone: Settings opens straight from the bar (Ctrl+,), and its first page, **View**, has Light/Dark mode (Ctrl+D still switches at any time) and the window font size.
- **User's Manual** (F1, or the top bar): a separate window, so it can stay open next to the program, with:
  - contents (18 chapters, 75 headings), search (Ctrl+F, F3, Shift+F3), and **Save as PDF…** (A4, always black on white)
  - opening at the part about the page in use (Results tab, N−1 sweep, Load sweep tab, Compare, Costs)
  - chapters: introduction and conventions; getting started with a numbered picture of the window; "How do I…?" (15 recipes for demo tasks); cases and files; case data with a reference of every column (name, tag, unit, meaning); solver settings; running; every Results tab; N−1 sweep; load sweep with Under each outage; Compare and Costs; Settings; messages and what to do; models and equations (per unit, lines, transformers with the T–π conversion and tap, shunts, Ybus, Newton–Raphson with every Jacobian element, Q limits, flows and losses, N−1, load sweep and collapse, sensitivities, costs); troubleshooting; verification; keyboard shortcuts; glossary
  - the text is `code/manual/user_manual.md` (Markdown, easy to edit) and `code/manual/images/main_window.png`; `PowerFlowIQ.spec` packs the folder into the executable (checked in a test build)
  - a copy: `docs/PowerFlow IQ User Manual.pdf` (16 pages)

## Tests

- Module self-checks, the regression and 16 window tests (new: `gui_manual`: opening, F1 per page, search, PDF, closing with the program): all passed.
- Random-click tests with the manual in the mix: 2 runs, about 2400 actions, no errors.
- `pc_checks.py` covers the top bar, F1 at the page in use, the PDF, the picture, busbar, and p.u. in the Buses tab. On your PC (`run_checks.bat`, 23:07–23:13): every module check ended with exit code 0, and `pc_checks.py` printed ALL CHECKS PASSED.

## Who wrote what

| Part | Written by |
|---|---|
| `ui/manual.py`, `manual/user_manual.md`, the manual picture | Claude |
| Top bar and Settings → View, labels, dark-mode title fix | Claude |
