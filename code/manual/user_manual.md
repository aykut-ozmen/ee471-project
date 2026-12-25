# PowerFlow IQ — User's Manual

EE471 Power System Analysis I term project, METU, December 2026.

This manual describes every part of PowerFlow IQ: how to open and edit a case, run a power flow, read the results, use the studies (N−1 sweep, load sweep, outage limits), and what the models and equations are. Press **F1** in the program to open it at the page you are on. **Ctrl+F** searches, and **Save as PDF…** makes a copy to print or keep on a phone.

## 1 Introduction

### 1.1 What the program does

PowerFlow IQ solves the AC power flow of a transmission network with the Newton–Raphson method in polar form. For every case it gives:

- the voltage magnitude (p.u.) and angle (degrees) of every bus
- the total active and reactive power losses (MW, MVAr)
- the P and Q of every generator and external grid
- the flow, losses, current and loading of every line and transformer

On top of a single power flow it can:

- take every line, transformer or generator out in turn (**N−1 sweep**)
- raise the load step by step until there is no solution (**load sweep**, PV curves, closeness to collapse)
- find the largest load the network can carry after any single outage (**N−1 load limit**)
- show where an injection of P or Q helps most (**Where to act**, **Sensitivity**)
- keep versions of a case and compare them

Networks split into islands, with several slack buses, or with buses out of service are solved too.

### 1.2 Conventions

- **Per unit:** the system base is the case's base power (normally 100 MVA); every bus has its own voltage base (`base_kv`). Voltages are line-to-line, powers three-phase.
- **Signs:** P and Q of a generator or external grid are positive when injected into the bus; a load's are positive when consumed. A shunt with negative Q is a capacitor, with positive Q a reactor. Branch flows are positive when they flow **into** the branch at that end.
- **Angles** are in degrees on screen and in radians in the equations.
- **Bus names** link the tables: an element's Node column holds the name of its bus.
- **Tags:** the case files use the course's tags (`p_mw`, `vn_hv_kv`, ...). The tables show names instead ("Active Power (MW)"); rest the mouse on a column header to see the tag.

## 2 Getting started

### 2.1 Starting the program

- **Executable:** double-click `PowerFlowIQ.exe`. Python is not needed. The first start takes a few seconds. If Windows shows "Windows protected your PC", choose **More info → Run anyway**.
- **From the source code:** in the `code` folder, with the virtual environment active, run `python main.py`. `python main.py ..\cases\json\ieee14.json` opens a case straight away.

### 2.2 The main window

![The main window](images/main_window.png)

1. **Case data:** the input tables, one tab per table. Edit them here.
2. **Newton–Raphson Solver:** tolerance, iterations, voltage limits, load scale and options, and **Run power flow (F5)**.
3. **Pages:** Results, Load sweep, N−1 sweep and Compare.
4. **Messages:** every information, warning and error, newest at the bottom.
5. **Status line:** CONVERGED (green), CONVERGED · Q LIMITS UNSETTLED (amber) or NOT CONVERGED (red), iterations, max mismatch and time; a red alarm with the number of voltage violations and overloads, and SLACK P LIMIT when the slack is outside its P limits; OUT OF DATE (orange) when the results no longer match the case or the settings.
6. **Top bar:** File, **Settings** and **User's Manual**.

The splitters between the parts can be dragged.

### 2.3 A first power flow

1. **File → Open case** (Ctrl+O) and choose `cases\json\ieee14.json`, or drop the file on the window.
2. Leave the solver settings as they are (tolerance 1e-6 p.u., 20 iterations).
3. Press **F5**.
4. Read the **Summary** tab: losses, lowest and highest |V|, violations.
5. Open **Buses**, **Branches** and **Profiles** for the details.

## 3 How do I…?

Short recipes for common tasks. The chapters after this one explain each part in full.

### 3.1 …take a line or transformer out of service?
Untick its **In Service** box in the Line or Transformer table and press F5. For a bus, untick it in the Node table: everything connected to it is de-energised too, and comes back when the bus is ticked again.

### 3.2 …make another bus the slack?
In the Node table, set **Bus Type Override** of that bus to `slack`. If the old slack should stop being one, set its override to `pv` or `pq`. Press F5. The results show the type each bus had in the run (Buses tab, "Type used").

### 3.3 …change a load, a generator set-point or a tap?
Double-click the cell (Load: Active Power; Generator: Voltage Setpoint or Active Power; Transformer: Tap Position), type the new value and press F5. Enter is not needed before F5.

### 3.4 …scale all the loads?
Type the factor in **Loads ×** in the solver box (1.2 = 20 % more). The generators follow unless *same as loads* is unticked; then type their own factor in **Generator P ×**, and the slack supplies the rest. The tables don't change.

### 3.5 …enforce the generator Q limits?
Tick **Enforce generator Q limits** and press F5. Buses that reach a limit become PQ; the Buses tab shows them as "PQ (at Qmax)" or "PQ (at Qmin)", and Messages lists them.

### 3.6 …add a capacitor, line or other element?
Open its table's tab and press **Add…**. The values start from the selected row, or from typical defaults. A shunt with a negative Reactive Power per Section is a capacitor.

### 3.7 …find where a capacitor helps most, and how big it should be?
Results → **Where to act**. Choose the goal (e.g. *Raise a voltage* and the bus, or *Reduce the P losses*) and *with Q*. The bars show the best buses. Select a bus, press **Find exact amount** to get the size that just reaches the limit, then **Test it** to see the result on the Compare page. The open case doesn't change.

### 3.8 …see what a change does?
Run the case, Compare → **Keep the latest run as…** ("Base case"). Make the change, press F5, and keep it again (also when it has no solution). Compare A = Base case with B = the new version: Totals, Voltage profile, Buses, and Lines and transformers.

### 3.9 …check N−1 security?
**N−1 sweep** page → tick Lines, Transformers (and Generators) → **Run N−1 sweep**. The worst outages come first. Select one to read which buses and branches go outside their limits.

### 3.10 …find how much more load the network can carry?
**Load sweep** page → **Run load sweep**. The headline gives the largest load (loads × and MW), the lowest |V| there and the critical buses, and the load at which the slack or a generator reaches its P limit, which often comes first. **Under each outage** gives the largest load after any single outage, the **N−1 load limit**.

### 3.11 …save plots for slides?
Use the disk icon above any plot: PNG, PDF or SVG at 200 dpi. Saved plots are always light, even in dark mode.

### 3.12 …save results for Excel, MATLAB or NovaSIM?
**File → Save results** (Ctrl+E): one Excel workbook, or one CSV file per table. The Ybus sheet uses NovaSIM's columns. Tables on the study pages have their own **Save table…** button.

### 3.13 …make a report?
**File → Save report** (Ctrl+P): one HTML file with the settings, summary, bus and branch tables, plots and messages. Open it in a browser and print it to PDF if needed.

### 3.14 …show values in kW, kV or with more decimals?
**Settings → Units** and **Settings → Number format**. Files are always saved in the course's units.

## 4 Cases and files

### 4.1 Opening a case

**File → Open case** (Ctrl+O) reads a case in the course's format, as a JSON file or an Excel workbook (`.xlsx`, one sheet per table, with the same names and columns). A file can also be dropped on the window. Blank rows and columns in a workbook are ignored, and 1/0 is read as true/false. A JSON file saved with a byte-order mark opens too. Only Network and Node must be in a case: a missing element table (e.g. no Shunt), or one given as `{}`, is read as an empty table.

Every case is checked when it is opened and before each run. Errors (e.g. a line to a bus that doesn't exist) stop the run and are listed in Messages; warnings (e.g. an unusual set-point) don't.

### 4.2 New case

**File → New case** (Ctrl+N) asks for the name, the **base power (apparent, MVA)** and the **frequency (50 or 60 Hz)**. They start from Settings → New case. The frequency sets the susceptance of the lines, B = 2π·f·C. Add the buses first (Node table), then the elements connected to them. A case needs at least one slack: an external grid, or a bus whose Bus Type Override is `slack`.

The status line shows the base power and frequency of the open case. The IEEE cases are 100 MVA, 60 Hz.

### 4.3 Saving

| What | How | Format |
|---|---|---|
| The case | File → Save case as (Ctrl+S) | JSON or Excel, the course's format. The reference results (`Result_...` tables) are left out of an edited case. |
| A report | File → Save report (Ctrl+P) | One HTML file with the plots inside. |
| All result tables | File → Save results (Ctrl+E) | One Excel workbook (Summary, Buses, Branches, Convergence, Ybus, Messages), or one CSV file per table. |
| One study table | Save table… on the N−1 sweep and Load sweep pages | Excel or CSV. |
| The scenarios side by side | Compare → Totals → Save table… | Excel or CSV. |
| A plot | The disk icon above it | PNG, PDF or SVG, always light. |

If Windows says the file is in use, close it in Excel and save again.

### 4.4 The tables of a case

| Table | What it holds |
|---|---|
| Network | Name, base power (`base_mva`) and frequency (`f_hz`) of the case. Not shown as a tab. |
| Node | The buses: base voltage, limits, in service. |
| ExternalGrid | Connections to another network. The first in each island is the slack. |
| Generator | Voltage-controlled generators (PV buses). |
| Load | Constant-power loads. |
| Shunt | Capacitors and reactors (constant admittance). |
| Line | Lines, π model, values per km. |
| Transformer | Two-winding transformers with a tap changer. |

## 5 Case data

### 5.1 Editing

- **Double-click** a cell, or start typing, to change it. **Grey** columns can't be edited (IDs, bus names, Bus Type, Node Type).
- Columns that refer to a bus (Node, From Node, HV Node, ...) are picked from a list of the existing buses. Tap Side and Bus Type Override have their own lists.
- A number is checked as it is typed; a wrong value is refused and the reason appears in Messages.
- A value still being typed counts when F5 is pressed or the case is saved.
- Every change is logged in Messages, the window title gets a `*`, and **OUT OF DATE** shows until the next run.
- Click a column header to sort. **Ctrl+C** copies the selected cells (with headers) for Excel.
- Rest the mouse on a column header for its tag in the file and what it means.

### 5.2 Adding and deleting

- **Add…** (under the tables) opens a dialog with every column. The values start from the selected row, or from typical defaults. A new line or transformer starts between two different buses; the rated voltages of a new shunt or transformer follow the buses chosen.
- **Delete** (or the Delete key) removes the selected elements after asking. Deleting a bus deletes everything connected to it, and the question lists it all.
- **Names** must be different within a table (results and Compare find elements by name): typing a name that is already used is refused, with a message.

### 5.3 In service

- Untick **In Service** to leave an element out. A line's box works like a circuit breaker.
- A bus out of service takes its loads, generators, shunts and transformers out with it. They keep their own boxes, so they come back with the bus.
- Its **lines** stay in service by default, open at that end: a line open at one end still draws its charging current from the other end, as in the reference results. **Settings → Network model** can take them out with the bus instead (14.6). Messages lists the lines and transformers affected.
- A part of the network that loses its connection to every source is de-energised, with a warning that gives the load not supplied.

### 5.4 Bus types

The tables list physical elements; the type of each bus follows from them in every run:

- a bus with **Bus Type Override** set to `slack`, `pv` or `pq` gets that type
- otherwise, the first external grid in each island is the slack (unless another bus of the island was set to slack); with **Every external grid is a slack** ticked, every external grid is
- any other bus with an external grid is PQ, with the grid's Active and Reactive Power
- a bus with a generator in service is PV
- all other buses are PQ

**Bus Type** is the type written in the case file; the type actually used is in the results ("Type used"). Several slacks in one island are allowed, with a warning; each holds its own |V| and angle.

An island with a generator but no slack is not solved, with a warning, unless **Pick a slack automatically** is ticked; then its largest generator becomes the slack.

### 5.5 Column reference

Units follow Settings → Units; the table shows the default ones.

#### Node (buses)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| Name | `name` | – | Name of the bus. Other tables refer to a bus by its name, so it can't be edited. |
| Voltage Base | `base_kv` | kV | Nominal (base) line-to-line voltage of the bus. |
| Node Type | `node_type` | – | Kind of bus, from pandapower: "b" busbar, "n" node, "m" muff (cable joint). Shown as a word; the file keeps the letter. It doesn't affect the power flow. |
| Bus Type | `bus_type` | – | Bus type written in the case file. The program works the types out from the elements (Bus Type Override changes them), and shows the type used in the results. |
| Lower Voltage Limit | `min_vm_pu` | p.u. | Lower operating limit of \|V\|, for checking the results (not a constraint of the power flow). |
| Upper Voltage Limit | `max_vm_pu` | p.u. | Upper operating limit of \|V\|, for checking the results (not a constraint of the power flow). |
| In Service | `in_service` | – | Unticked: the element is left out of the analysis. |
| Bus Type Override | `bus_type_override` ¹ | – | auto: the type follows from the elements at the bus. slack, pv or pq: this type instead. |

#### ExternalGrid (connections to another network)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| Node | `node` | – | Bus the element is connected to. |
| Voltage Setpoint | `vm_pu` | p.u. | Voltage magnitude set-point. |
| Angle Setpoint | `va_degree` | deg | Voltage angle set-point of the slack (reference angle; not necessarily 0). |
| Min. P | `min_p_mw` | MW | Active power limit. A run warns when the slack supplies less. |
| Max. P | `max_p_mw` | MW | Active power limit. A run warns when the slack supplies more. |
| Min. Q | `min_q_mvar` | MVAr | Reactive power limit (used when generator Q limits are enforced). |
| Max. Q | `max_q_mvar` | MVAr | Reactive power limit (used when generator Q limits are enforced). |
| Name | `name` | – | Name of the element; different from the others in the table. |
| Active Power | `p_mw` ¹ | MW | P injected when the external grid is not the slack (its bus is PQ). |
| Reactive Power | `q_mvar` ¹ | MVAr | Q injected when the external grid is not the slack (its bus is PQ). |
| In Service | `in_service` ¹ | – | Unticked: the element is left out of the analysis. |

#### Generator (voltage-controlled generators)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| Node | `node` | – | Bus the element is connected to. |
| Active Power | `p_mw` | MW | Active power injection set-point. |
| Voltage Setpoint | `vm_pu` | p.u. | Voltage magnitude set-point. |
| Min. P | `min_p_mw` | MW | Active power limit. |
| Max. P | `max_p_mw` | MW | Active power limit. |
| Min. Q | `min_q_mvar` | MVAr | Reactive power limit (used when generator Q limits are enforced). |
| Max. Q | `max_q_mvar` | MVAr | Reactive power limit (used when generator Q limits are enforced). |
| Name | `name` | – | Name of the element; different from the others in the table. |
| Reactive Power | `q_mvar` ¹ | MVAr | Q injected when the bus is made PQ. |
| In Service | `in_service` ¹ | – | Unticked: the element is left out of the analysis. |

#### Load (constant-power loads)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| Node | `node` | – | Bus the element is connected to. |
| Active Power | `p_mw` | MW | Active power consumption (may be negative). |
| Reactive Power | `q_mvar` | MVAr | Reactive power consumption. |
| Name | `name` | – | Name of the element; different from the others in the table. |
| In Service | `in_service` ¹ | – | Unticked: the element is left out of the analysis. |

#### Shunt (capacitors and reactors)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| Node | `node` | – | Bus the element is connected to. |
| Active Power per Section | `p_mw` | MW | Active power consumed per section at the rated voltage. |
| Reactive Power per Section | `q_mvar` | MVAr | Reactive power consumed per section at the rated voltage: negative for a capacitor, positive for a reactor. |
| Rated Voltage | `nom_u_kv` | kV | Rated voltage of the shunt; its power changes with the square of the actual voltage. |
| Sections | `sections` | – | Number of sections in operation. The shunt's power is sections × the power per section. |
| Max. Sections | `maximum_sections` | – | Number of sections installed (the most that can be switched in). |
| Name | `name` | – | Name of the element; different from the others in the table. |
| In Service | `in_service` ¹ | – | Unticked: the element is left out of the analysis. |

#### Line (π model, values per km)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| From Node | `from_node` | – | Bus at the from-end. |
| To Node | `to_node` | – | Bus at the to-end. |
| Length | `length_km` | km | Line length. The per-km values are multiplied by it. |
| Resistance per km | `r_ohm_per_km` | Ω/km | Series resistance. |
| Reactance per km | `x_ohm_per_km` | Ω/km | Series reactance. |
| Capacitance per km | `c_nf_per_km` | nF/km | Shunt capacitance (total, line-to-ground). B = 2π·f·C, with f the case's frequency. |
| Conductance per km | `g_us_per_km` | µS/km | Shunt conductance (total). |
| Rated Current | `max_i_ka` | kA | Thermal current rating, used for the loading. |
| In Service | `in_service` | – | Unticked: the element is left out of the analysis. |
| Name | `name` | – | Name of the element; different from the others in the table. |

In the IEEE cases every line is 1 km long, so the per-km values are those of the whole line.

#### Transformer (two-winding, with a tap changer)

| Column | Tag | Unit | Meaning |
|---|---|---|---|
| ID | `id` | – | Index, unique within the table. Can't be edited. |
| HV Node | `hv_node` | – | Bus on the high-voltage side. |
| LV Node | `lv_node` | – | Bus on the low-voltage side. |
| Rated Apparent Power | `sn_mva` | MVA | Rated apparent power. |
| HV Rated Voltage | `vn_hv_kv` | kV | Rated voltage of the HV winding. |
| LV Rated Voltage | `vn_lv_kv` | kV | Rated voltage of the LV winding. |
| Short-Circuit Voltage | `vk_percent` | % | Short-circuit voltage: magnitude of the series impedance, on the transformer rating. |
| Resistive Short-Circuit Voltage | `vkr_percent` | % | Real part of the short-circuit voltage: the series resistance, on the transformer rating. |
| Iron Losses | `pfe_kw` | kW | Iron (no-load) losses. |
| No-Load Current | `i0_percent` | % | No-load (magnetising) current, on the transformer rating. |
| Phase Shift | `shift_degree` | deg | Phase shift angle. |
| Tap Side | `tap_side` | – | Winding with the tap changer: hv or lv. |
| Tap Position | `tap_pos` | – | Current tap position. |
| Neutral Tap | `tap_neutral` | – | Tap position with no voltage change. |
| Min. Tap Position | `min_tap` | – | Lowest tap position. |
| Max. Tap Position | `max_tap` | – | Highest tap position. |
| Step Size (Voltage) | `tap_step_percent` | % | Voltage change per tap step. |
| Step Size (Angle) | `tap_step_degree` | deg | Angle of each tap step's voltage: 0 (in phase) in the course's formula and in all the provided cases. A nonzero value also turns the transformer a little at a tap position other than neutral (14.3), with a warning. |
| Tap Changer Type | `tap_changer_type` | – | Tap changer type ("ratio"). |
| In Service | `in_service` | – | Unticked: the element is left out of the analysis. |
| Name | `name` | – | Name of the element; different from the others in the table. |

¹ Not in the course's data format; added by this program when a case is opened, and saved only if it is used.

## 6 Solver settings

The box at the top right. Every run uses what it shows; a change after a run turns on **OUT OF DATE**, with the reason in its tooltip, until the next run (putting the value back turns it off). A double-click in a number field selects the whole number, so the new one can be typed straight away.

| Setting | Meaning |
|---|---|
| Tolerance (pu) | The run stops when the largest P or Q mismatch is below this, in p.u. Default 1e-6 (0.0001 MW on 100 MVA). |
| Max iterations | Iterations allowed per solve. Default 20. |
| Voltage limits (pu) | *From case:* each bus uses its Lower and Upper Voltage Limit (0.95–1.05 p.u. where a case has none); the boxes show them, or "varies". *Manual:* the two values typed apply to every bus. The limits only judge the results; they don't change the solution. |
| Loads × | Multiplies P and Q of every load in each run. The tables don't change. |
| Generator P × | Multiplies P of every generator. Follows Loads × while *same as loads* is ticked; otherwise the slack supplies the difference. |
| Enforce generator Q limits | Keeps the generators within Min. Q and Max. Q (a PV bus at a limit becomes PQ). Off by default, as in the reference results. The slack is never limited. |
| Pick a slack automatically | An island with a generator but no slack gets its largest generator as the slack, instead of not being solved. |
| Every external grid is a slack | By default only the first external grid of an island is its slack; the others inject their Active and Reactive Power (PQ). Ticked, every external grid is a slack, each holding its own \|V\| and angle. |

## 7 Running a power flow

Press **Run power flow** or **F5** (also Ctrl+R) from anywhere in the window. The run checks the case, finds the islands and bus types, builds Ybus, solves with Newton–Raphson, and works out flows and losses. Large cases run in the background; the status line says RUNNING….

After the run:

- **CONVERGED** (green) or **NOT CONVERGED** / **NOT SOLVED** (red), with iterations, max mismatch and time
- **CONVERGED · Q LIMITS UNSETTLED** (amber), with Q limits on: the equations are solved, but buses kept switching between PV and PQ, so some generator is still outside its Q limit. It is not a valid operating point; the Summary tile and the report say so too.
- a red alarm with the number of voltage violations and overloads, and SLACK P LIMIT when the slack is outside its P limits, if there are any
- every message of the run in Messages; errors also open a window
- the Results page filled in

## 8 Results

### 8.1 Summary tab

Tiles with the main numbers:

| Tile | Meaning |
|---|---|
| Status | Converged (green), Converged, Q limits unsettled (amber, see 7), Not converged or Not solved. |
| Iterations | Newton–Raphson iterations; with Q limits, of all the solves together, and how many solves. |
| Max mismatch | Largest P or Q mismatch at the end, p.u. |
| Total P / Q losses | Sum of the losses of all lines and transformers. |
| Solution time | Time of the whole run, and of the solve and the Jacobian. |
| Lowest / Highest \|V\| | With the bus. |
| Voltage violations | Buses outside their limits (over and under). |
| Highest branch loading | With the branch; overloads above 100 %. |
| Reactive power reserve | Σ(Max. Q − Q) of the generators that hold a voltage (slack excluded), and how many are at Max. Q. Zero means no generator can raise its Q any more. |

The line under the tiles gives the voltage limits used and the time of each stage.

### 8.2 Buses tab

One row per bus: the type used (with "(at Qmax)"/"(at Qmin)" for a PV bus held at a Q limit), \|V\|, angle, status, P<sub>gen</sub> and Q<sub>gen</sub> (what the generators and external grids at the bus supply), and the lower and upper voltage limits. A bus outside its limits has its \|V\| and status (Overvoltage or Undervoltage) in red.

**Show violations only**, **Show overvoltages only** and **Show undervoltages only** hide the other buses; one filter works at a time, and each shows its count.

### 8.3 Branches tab

One row per line and transformer: from and to bus, loading (%), status, P and Q at both ends (into the branch), losses, and the current at both ends. For a transformer, From is the HV side. Loadings above 100 % are red; **Show overloads only** hides the others.

Loading of a line = larger end current ÷ Rated Current. Loading of a transformer = larger winding current ÷ its rated current (from Rated Apparent Power).

### 8.4 Profiles tab

Voltage magnitude (with the limits, dashed) and voltage angle against the buses. Violations are red points. **Hover** over a bus to read its name, type, \|V\|, θ and limits. The toolbar zooms (magnifier), pans (arrows), goes back to the whole view (home) and saves (disk). Zooming in labels more buses.

**Pop out**, next to the disk in the toolbar of every plot in the program, moves the plot to its own window, together with the choices that belong to it. There it can be made larger, or put next to other plots or on a second screen, and it still follows every run (F5 works there too). **Put back**, Esc or closing the window returns it to its page.

### 8.5 Where to act tab

Shows at which buses a little more Q (or P) helps most for a goal, from the sensitivities at the solution:

| Goal | The bars show |
|---|---|
| Raise a voltage | the change of the chosen bus's \|V\| for 1 MVAr (or MW) more at each bus |
| Lower a voltage | the same, for lowering it |
| Relieve a line or transformer | the change of its loading |
| Reduce the P losses | the change of the total P losses |
| Find the weakest buses | the change of each bus's own \|V\| for 1 MVAr: the larger, the weaker |

*with Q* means a capacitor or reactor; *with P* means new generation or less load. Blue bars help, red ones make it worse. The text under the plot says how much it takes by a straight line.

- **Find exact amount** finds the amount that just reaches the limit with real power flows, not a straight line. It runs in the background (RUNNING… in the status line), as does **Test it**.
- **Test it** solves a copy of the case with the amount typed in **Try** at the chosen bus, and shows "Before" and the tested version on the Compare page. The open case doesn't change.

Buses whose voltage a generator or external grid holds are not in the list, because an injection there doesn't move it; if one of them is outside its limits, the text says to change its set-point instead.

### 8.6 Sensitivity tab

A heatmap of how one quantity at each bus (rows) changes when another bus (columns) injects 1 MVAr or 1 MW more:

- **∂\|V\|/∂Q:** voltage per MVAr (10⁻³ p.u. per MVAr)
- **∂\|V\|/∂P:** voltage per MW
- **∂θ/∂P:** angle per MW (degrees per MW)

Blue means it goes up, red down. Hover over a cell to read it. The map is always square, and so is the zoom: the magnifier marks a square, and the right button zooms out. The boxes next to the toolbar show which buses are on the **x axis** and the **y axis**, in whole buses; choose others there to go straight to a part of the map. If the two ranges differ in length, the cells are stretched to keep the map square. The range stays after a new run and with **Relative**; **Home** shows all the buses again. The text below gives the strongest effect in the range shown. **Group buses that move together** orders the buses by electrical distance, so areas show up as blocks on the diagonal. **Relative** shows each column as a percentage of its strongest effect, to see how far a bus's influence reaches. **Copy as table** copies the matrix for Excel. In a case of more than 1500 buses the matrix (dense: n² numbers) is worked out only when **Work it out** is pressed.

### 8.7 Convergence tab

The largest mismatch at each iteration, as a table and as a plot on a log scale with the tolerance dashed. With Q limits, each solve after a PV bus became PQ has its own colour. Newton–Raphson near the solution roughly squares the mismatch at each step (quadratic convergence).

## 9 Load sweep

Raises P and Q of all the loads together (and P of the generators, with **Generators too**) from **Loads × from** to **to**, in steps of **step**, until there is no solution. Near the end the steps are halved until the largest load is found to within 0.001. **Q limits** keeps the generators within their limits; without them the largest load comes out too high. Defaults: from 1.00 to 5.00, step 0.10, both ticked.

The headline gives the **largest load** (loads × and MW), the lowest \|V\| there, the **critical buses** (those that move most near the nose) and the generators that reached a Q limit on the way.

**Keep as reference** keeps the curves as dashed lines, to see what a change of the case does.

### 9.1 PV curves

\|V\| of the ticked buses against the load scale (bottom axis) and the total load in MW (top axis). The critical buses are ticked to begin with; tick others in the list on the right. A red line marks the largest load, and a dashed red one the first P limit reached (9.5); dotted lines mark where generators reach a Q limit.

### 9.2 Closeness to collapse

Three indicators against the load scale:

- **Q reserve (MVAr):** Σ(Max. Q − Q) of the generators that hold a voltage.
- **σmin:** the smallest singular value of the Jacobian; it reaches zero at the nose of the PV curve.
- **Estimated loads ×:** at each point, from straight lines through the last two points (14.11): while reserve is left, where the **Q reserve is used up** (blue); after that, where the **nose** is, from σmin² (orange). They are not the same: the reserve runs out before the nose, so the blue estimate comes early (Experiment 3 Task 2: 2.445 at loads × 2.3, nose at 2.853). The red line is the largest load found.

### 9.3 Table

Every point of the sweep: load scale, load (MW), iterations, σmin, reserve, losses, the P of the slack and the limit it has passed, the lowest \|V\| and where, and the generators at a Q limit. **Save table…** saves it with \|V\| of every bus.

### 9.4 Under each outage

The load sweep without any outage, then with each line, transformer (or generator) out in turn. The smallest of the largest loads is the **N−1 load limit**: up to there the network has a solution after any one of these outages.

| Result | Meaning |
|---|---|
| Load must be cut | No solution even at the first load scale (red bar, to the left). |
| Margin under 5 % | Solved at the first scale but less than 5 % above it (orange). WECC's criterion TPL-001-WECC-CRT-4 (WR3, part 3.3) asks for a positive reactive power margin at 105 % of the forecasted peak load for P0–P1 events; a solution at 105 % is the least that needs. |
| OK | At least 5 % margin. |
| Beyond the range | Still solved at the end of the sweep range; raise **to** to find its limit. |
| Load cut off | The outage cuts off buses with load at any load level; left out of the limit and the bars. |
| No solution | No solution even without load. |

The bars show the worst outages, each from the first load scale, so their length is the margin. The margins, and *Load must be cut*, are measured from the first load scale of the sweep (**from**), taken as the peak load; the summary says so when it isn't 1. The table lists every outage with its largest load (× and MW), the change from no outage, the lowest \|V\| there, the generators that reach a Q limit just past it and the buses cut off. **Sweep this outage** (or a double-click) runs the full sweep with that element out and shows its PV curves, with the curves without any outage dashed.

Time on the development PC (with Q limits where they have a solution): about 3 s for IEEE 30, 30 s for IEEE 118 and 2 minutes for IEEE 300 (without Q limits). **Stop** keeps what is done so far.

### 9.5 P limits

The largest load is where the power flow stops having a solution. The slack or a generator often reaches its P limit before that. The headline gives the load scale of both:

- **the slack:** the largest load scale (to 0.001) at which its P is still inside Min. P – Max. P
- **the generators:** with **Generators too**, their P grows with the load, so each one reaches Max. P at Max. P / P. The first one is named.

Past a P limit the equations still have a solution, but this dispatch isn't possible: other generators would have to supply more. *Under each outage* looks only for a solution, not at P limits.

## 10 N−1 sweep

Takes every line, transformer (and generator, if ticked) out in turn and solves the case again with the same settings.

| Result | Meaning |
|---|---|
| No solution | Newton–Raphson finds no solution without this element. |
| Part cut off | Some buses lose their supply; the table gives how many and the load lost. |
| New problems | Voltage violations, overloads or a slack outside its P limits that the base case doesn't have. |
| OK | Nothing new outside its limits. What the base case already has isn't counted. |

**Slack P (MW)** and **Slack P limit** in the table show what the slack supplies after the outage, and the limit it has passed. This matters most for generators: the slack replaces all of the lost P.

The worst outages come first. **Show only outages with problems** hides the OK ones. Select an outage to read, below the table, which buses and branches go outside their limits. **Compare with base case** puts it on the Compare page (it runs in the background). **Save table…** saves the table.

The headline starts with **Out of date** when the case was edited after the sweep, or when the solver settings differ from the ones it was run with (the note goes away if they are put back). The Load sweep page does the same for the settings it uses (not Loads × or Q limits, which it sets itself).

## 11 Compare

### 11.1 Versions

**Keep the latest run as…** stores the last result under a name, together with its case and settings. The latest run is always there as "Latest run". Choose **A** and **B** at the top. **Go back to version B** makes B's case the open case again and puts the solver settings of its run back (loads ×, Q limits, voltage limits, tolerance and so on), so F5 gives the same result; **Forget version B** removes it.

- There is no limit on the number of versions. If the name is already used, the program asks whether to replace that version. The versions it makes itself ("Before", "N−1 base case", "Line 3 out") never replace a different one: they get a number, such as "Before (2)".
- A run without a solution can be kept too. Totals gives the reason; the other tabs need two versions that converged.
- Opening another case, or starting a new one, asks whether to keep the versions. **Keep** lets you open a scenario that was saved as its own file and compare it with the earlier ones. Buses and branches are matched by name, so this makes sense only for versions of the same network.
- The versions are saved every time they change. When the program is opened again, the Compare page offers them: **Bring them back** solves them again and puts them on the page; **Hide** puts the offer away until the next start. Only the versions of the last time are offered, so bring them back before you keep new ones.

### 11.2 Totals, Voltage profile, Buses, Lines and transformers

- **Totals:** the main numbers of every version side by side, with the settings they depend on (Q limits, voltage limits, load scale), so that versions run differently aren't compared by mistake. A slack outside its P limits shows the limit next to its P. **Save table…** saves the totals of every version as an Excel workbook or a CSV file: numbers are saved as numbers, and the bus or branch they belong to has a row of its own.
- **Voltage profile:** \|V\| of A (grey) and B (blue) with the limits, and the change B − A below. Hover to read a bus.
- **Buses** and **Lines and transformers:** A, B and the change for every bus and branch. **Hide what didn't change** shows only the differences.

## 12 Settings

**Settings** on the top bar (Ctrl+,). Everything is remembered between sessions. **Apply** shows a change at once; **OK** applies and closes.

| Page | Setting |
|---|---|
| View | **Mode:** light or dark (also Ctrl+D at any time). **Window font size:** Small, Medium, Large, Extra large. |
| Units | **Case data:** kV or V, MW or kW, MVAr or kVAr, MVA or kVA, kA or A. Values are shown and typed in these units in the tables and the Add dialog. **Power flow results:** p.u. or kV, MW or kW, MVAr or kVAr in the Buses and Branches tables. Files are always saved in the course's units. |
| Number format | **Decimal places** in the tables, or Auto (a suitable number for each column). Columns shown as 1.2e-07 keep that form, and in the case data a value too small for that many decimals gets an exponent too (r = 1.4e-05 Ω/km), so that it doesn't look like zero. |
| Network model | What a bus out of service does to its **lines**: they stay in service, open at that end (default, as in the reference results), or go out of service with it. A change makes the results out of date. |
| New case | **Base power (apparent) (MVA)** and **Frequency** (50 or 60 Hz) that File → New case starts with. |

Saved plots and reports are always light, whatever the mode.

## 13 Messages

Every message has a level, shown by its icon: **info** (blue icon, normal text), **warning** (orange: the run went on, but look at it) or **error** (red: the run stopped, or a value was refused; a window also opens). Right-click the list to copy a message or clear the list.

| Message (beginning) | Meaning | What to do |
|---|---|---|
| Newton-Raphson converged in … | Solved. | – |
| Newton-Raphson did not converge in … iterations: the max mismatch went down … | It was getting there. | Raise Max iterations, or loosen the tolerance. |
| Newton-Raphson diverged after … | The mismatch grew; the case may have no solution. | Check recent edits, lower Loads ×, check set-points and impedances (chapter 15). The message names the bus with the largest mismatch. |
| No part of the network has a slack bus | Nothing can be solved. | Add an external grid, or set a bus's Bus Type Override to slack. |
| Island without a slack, not solved: … | An island with generators but no slack is not solved. | Set a slack there, or tick Pick a slack automatically. |
| No slack in the island of …: … was picked automatically | With Pick a slack automatically, the largest generator became the slack. | Information. |
| Lines open at a bus out of service … | Lines to a bus out of service stay in service, open at that end (Settings → Network model). | Information. |
| tap_step_degree is not zero, which the course's formula doesn't allow for … | Each tap step's voltage is taken at that angle (14.3). | Set it to 0 for the course's formula; a fixed phase shift goes in Phase Shift. |
| … already exists in this table | A name typed in a table is used by another element. | Choose another name. |
| The network is split into … islands | Several parts are solved together. | Normal after outages; check it is intended. |
| Island without a source, de-energised | Buses cut off from every source. | Load there is not supplied. |
| … can't hold the voltage set-point because of a Q limit | With Q limits, these PV buses became PQ at a limit. | Normal under heavy load; more reactive support is needed there. |
| The Q limits did not settle | Buses kept switching between PV and PQ. | There may be no operating point with these limits and this load. |
| The slack is outside its Q limits | The slack has to balance the network, so it isn't limited. | Information. |
| The slack at … supplies … MW, above (or below) its limit | The slack has to supply more P than Max. P, or less than Min. P. The equations are solved, but the network can't run like this. | Move generation to or from the other generators, or change the load. |
| This solution is probably not the normal operating point | \|V\| below 0.5 p.u., more than 90° across a branch, or the lower part of the PV curve (det J has the other sign than at the flat start). | Check the data and the load level. |
| P limits: the slack at … reaches its limit … at loads × … | Load sweep: from this load scale on, the dispatch isn't possible. | Share the load growth among the other generators (their Active Power), or reinforce. |
| The Compare page can bring back … versions | Versions were kept the last time the program was open. | Compare → Bring them back. |
| … loaded above 100% | Overloaded branches. | See the Branches tab. |
| Overvoltage / Undervoltage at … | Buses outside their limits. | See the Buses tab and Where to act. |
| The Jacobian is singular at the starting voltages | Newton–Raphson can't start. | Check line and transformer impedances (zero or huge). |
| … refers to a bus that doesn't exist | An element names a missing bus. | Pick an existing bus, or add the bus. |
| the voltage set-point vm_pu … is outside … | A set-point is not in p.u. or not plausible (error outside 0.5–1.5 p.u., warning outside 0.9–1.1). | Correct the set-point; it must be in p.u., not kV. |
| OUT OF DATE (status line) | The case or a solver setting changed after the run; the tooltip says which. | Press F5. |

## 14 Models and equations

### 14.1 Per unit

The system base is S_base = `base_mva`. Each bus has its own voltage base, `base_kv`:

```
Z_base = base_kv² / S_base        (Ω)
P_pu = P_MW / S_base,   Q_pu = Q_MVAr / S_base
```

### 14.2 Lines

π model with the values per km times the length, in p.u. on the from-bus base:

```
z = (r + j·x) · length / Z_base
y_charge = (g·10⁻⁶ + j·2π·f·c·10⁻⁹) · length · Z_base     (half at each end)
Y_ii = Y_jj = 1/z + y_charge/2,   Y_ij = Y_ji = −1/z
```

### 14.3 Transformers

Series impedance and magnetising admittance from the nameplate, referred to the LV side:

```
|z_k| = vk% /100 · (S_base / S_n) · (V_n,LV / V_base,LV)²
r_k   = vkr%/100 · (S_base / S_n) · (V_n,LV / V_base,LV)²
x_k   = √(|z_k|² − r_k²)
|Y_m| = |i0%|/100 · (S_n / S_base) · (V_base,LV / V_n,LV)²
g_m   = pfe_kW / (1000 · S_base) · (V_base,LV / V_n,LV)²
b_m   = √(|Y_m|² − g_m²)
Y_m   = g_m − j·b_m
```

The T model (z_k/2 on each side, Y_m in the middle) becomes a π with a star–delta transformation:

```
z_a = z_k/2,  z_m = 1/Y_m
z_series = (z_a² + 2·z_a·z_m) / z_m,   y_shunt = 1 / (z_a + 2·z_m)
```

An ideal t:1 transformer on the HV side holds the off-nominal ratio, the tap and the phase shift:

```
n = 1 + (tap_pos − tap_neutral) · tap_step_percent / 100 · e^(jθ)   (tap side; θ = tap_step_degree)
V_r = V_n · n on the tap side
t = (V_r,HV / V_base,HV) / (V_r,LV / V_base,LV) · e^(j·shift_degree)
y = 1/z_series
Y_HH = (y + y_shunt)/|t|²,  Y_HL = −y/t*,  Y_LH = −y/t,  Y_LL = y + y_shunt
```

With θ = 0, as in all the provided cases, this is the data format's formula. A nonzero θ (Step Size (Angle)) makes n complex, as in pandapower's data model, which the format follows: each tap step adds a voltage at angle θ, so the tap changes the angle of t a little as well as its magnitude.

### 14.4 Shunts

```
y = sections · (p − j·q) / S_base · (base_kv / nom_u_kv)²      added to Y_ii
```

### 14.5 Ybus

Each branch adds four stamps (Y_ii, Y_ij, Y_ji, Y_jj); stamps on the same position add up. Ybus is a sparse matrix: in IEEE 300, 1118 of the 90,000 entries are nonzero. It is kept in two parts, branches and shunts, so that the losses can be taken from the branches alone.

### 14.6 Islands and bus types

The buses are grouped by the lines and transformers in service (connected components). Every island with a slack is solved; all of them in one Newton–Raphson run, because the Jacobian is block diagonal. Bus types follow 5.4.

A **line open at one end** (its other bus out of service, with Settings → Network model at its default) carries no current into the open end, so with bus i live:

```
I_j = Y_ji·V_i + Y_jj·V_j = 0   →   V_j = −Y_ji·V_i / Y_jj
I_i = (Y_ii − Y_ij·Y_ji / Y_jj) · V_i
```

Seen from bus i the line is a shunt Y_ii − Y_ij·Y_ji/Y_jj (its charging), added to Y_ii. A transformer goes out with either of its buses.

### 14.7 Newton–Raphson

Power injected at bus i, with θ_ik = θ_i − θ_k and Y_ik = G_ik + j·B_ik:

```
P_i = Σ_k |V_i||V_k| (G_ik cos θ_ik + B_ik sin θ_ik)
Q_i = Σ_k |V_i||V_k| (G_ik sin θ_ik − B_ik cos θ_ik)
```

Unknowns: θ of every bus except the slack, |V| of every PQ bus. Mismatches: ΔP_i = P_i,spec − P_i for every non-slack bus, ΔQ_i = Q_i,spec − Q_i for every PQ bus. Each iteration solves

```
[ J1  J2 ] [ Δθ  ]   [ ΔP ]
[ J3  J4 ] [ Δ|V|] = [ ΔQ ]

J1 = ∂P/∂θ,  J2 = ∂P/∂|V|,  J3 = ∂Q/∂θ,  J4 = ∂Q/∂|V|
```

with, for k ≠ i,

```
∂P_i/∂θ_k  = |V_i||V_k| (G_ik sin θ_ik − B_ik cos θ_ik)
∂P_i/∂|V_k| = |V_i| (G_ik cos θ_ik + B_ik sin θ_ik)
∂Q_i/∂θ_k  = −|V_i||V_k| (G_ik cos θ_ik + B_ik sin θ_ik)
∂Q_i/∂|V_k| = |V_i| (G_ik sin θ_ik − B_ik cos θ_ik)
```

and on the diagonal

```
∂P_i/∂θ_i = −Q_i − B_ii |V_i|²        ∂P_i/∂|V_i| = P_i/|V_i| + G_ii |V_i|
∂Q_i/∂θ_i =  P_i − G_ii |V_i|²        ∂Q_i/∂|V_i| = Q_i/|V_i| − B_ii |V_i|
```

then θ ← θ + Δθ and |V| ← |V| + Δ|V|. It stops when the largest |ΔP| or |ΔQ| is below the tolerance (p.u.).

- **Start:** |V| = 1 at PQ buses and the set-point at PV and slack buses; every angle starts at its slack's angle minus the phase shifts of the transformers on the way.
- **Which solution:** the equations have more than one. det J keeps its sign along the upper part of the PV curve and changes it at the nose, where J is singular. The sign is usually positive at the start, but a line with a strongly negative reactance (series capacitor) makes it negative already without load. So a solution counts as the lower part of the curve when det J has the other sign than J at the flat start (same bus types).
- **Sparse:** J has the pattern of Ybus. Where each value goes is worked out once per solve; each iteration computes the values and solves with a sparse LU factorisation. It is the exact Jacobian in every iteration.
- **Stopping as diverged:** when the mismatch grows past 10⁴ times its start, or J becomes singular after the first iteration.

### 14.8 Generator Q limits

After a solution, a PV bus whose generators need more than Max. Q (less than Min. Q) becomes PQ with Q fixed at that limit, and the network is solved again from the voltages it has. A PQ bus at Max. Q goes back to PV if its |V| rises above the set-point (at Min. Q, if it falls below). This repeats until nothing switches (a bus may go back at most 3 times; at most 30 solves). The slack is never limited.

**P of the slack:** it is a result, P_slack = Σ load + losses − Σ other generation. After every run it is compared with the sum of Min. P and of Max. P of the external grids and generators in service at the slack bus. Outside them there is a warning; the solution doesn't change. The N−1 sweep makes the same check after every outage, and the load sweep finds the load scale at which the limit is reached (9.5).

### 14.9 Losses, flows and loading

```
Total branch losses = Σ_i V_i · conj((Y_branch · V)_i)
I_i = Y_ii·V_i + Y_ij·V_j,   S_i = V_i · conj(I_i)   (into the branch at i)
Branch loss = S_i + S_j
Current (kA) = |I| · S_base / (√3 · base_kv)
Line loading = max(|I_from|, |I_to|) / I_rated
Transformer loading = larger winding current / (S_n / (√3 · V_n))
```

### 14.10 N−1 sweep

When an outage leaves every bus connected, the bus types and injections stay the same: only the four stamps of the branch are taken out of Ybus, and Newton–Raphson starts from the base-case voltages (from a flat start if that fails). When the network splits or a generator goes, the whole case is worked out again.

### 14.11 Load sweep and closeness to collapse

- Loads (P and Q) and, with Generators too, generator P are multiplied by the scale λ. Each step starts from the solution before it. After the first failure the interval to the last solution is halved until it is below 0.001. A point counts only if the Q limits settled and it is on the upper part of the PV curve (det J with the same sign as at the flat start, 14.7).
- **σmin:** the smallest singular value of J, found from the LU factors (the largest eigenvalue of J⁻¹J⁻ᵀ). The largest |V| entries of its right singular vector are the critical buses.
- **Estimates:** straight lines through the last two points of the Q reserve and of σmin², extended to zero. While there is reserve left, the first of the two counts: it is where the reserve is used up, before the nose. After that, σmin² counts: the nose. If σmin is still far from zero at the last point, the curve ended where a generator reached its Q limit (a limit-induced bifurcation).
- **Under each outage:** each outage is first tried at the highest step the sweep without outages reached, from that sweep's solution there; if it solves, the steps below are skipped. Outages that keep every bus connected run directly on Ybus without the branch's stamps, with injections that change linearly with λ.

### 14.12 Sensitivities

At the solution, `[Δθ; Δ|V|] = J⁻¹ · [ΔP; ΔQ]`. The blocks of J⁻¹ give ∂θ/∂P, ∂|V|/∂P and ∂|V|/∂Q without extra power flows. For one quantity y (a voltage, the losses, a loading), the effect of every injection is `gᵀ · J⁻¹`, where g holds the derivatives of y with respect to θ and |V|: one solve with Jᵀ. Buses are grouped by the electrical distance −log(a_ij · a_ji), with a_ij = S_ij / S_jj.

## 15 Troubleshooting

| Problem | What to try |
|---|---|
| NOT CONVERGED, "did not converge … more iterations may help" | Raise Max iterations. |
| NOT CONVERGED, "diverged" | Undo the last edit; lower Loads ×; check set-points (0.9–1.1 p.u.), impedances and the units of what was typed (Settings → Units). The message names the bus with the largest mismatch. |
| Converges without Q limits but not with them | The generators can't supply the reactive power for this load. Lower the load or add reactive support (Where to act). IEEE 300 has no solution with its Q limits, in pandapower too. |
| "No slack" | Add an external grid, or set Bus Type Override = slack on a bus. |
| Part of the network shows "–" or De-energised | It lost its connection to every source; check the In Service boxes of lines, transformers and buses. |
| A warning about "not the normal operating point" | The solution is on the lower part of the PV curve or has an implausible angle; check the data and the load. |
| Results look odd after editing | Check for OUT OF DATE in the status line and press F5. |
| Can't save a file | It is open in Excel; close it there. |
| An Excel case doesn't open | The openpyxl package is missing: `pip install openpyxl` (the executable has it). |
| Windows protected your PC | More info → Run anyway. |
| Text too small or too big | Settings → View → Window font size. |

## 16 Verification

All five course cases were solved from a flat start with tolerance 1e-8 p.u.:

| Case | Iterations | P loss (MW) | Q loss (MVAr) |
|---|---:|---:|---:|
| IEEE 14 | 4 | 13.393 | 30.122 |
| IEEE 30 | 4 | 17.557 | 32.983 |
| IEEE 57 | 5 | 30.290 | 14.550 |
| IEEE 118 | 4 | 133.170 | −228.032 |
| IEEE 300 | 5 | 424.887 | 577.683 |

- Voltages agree with the reference results in the case files to better than 1e-8 p.u. and 1e-6°; branch flows, currents, loadings and generator P and Q to better than 1e-6.
- Generator Q limits, the N−1 sweep (874 outages) and 300 random multiple outages agree with pandapower 3.5.6.
- The load sweep agrees with NovaSIM on the IEEE 30 example of Experiment 3 (|V|, σmin, reserve and critical buses), and with the exact Pmax of a two-bus system to within 0.001.
- Ybus agrees with NovaSIM's export of IEEE 30 (Experiment 1) to 7e-9 p.u.
- The largest load under each outage agrees with a full load sweep of each outage in 664 of 665 outages; the other is 0.0008 lower, below the 0.001 resolution.

On the test computer IEEE 300 takes about 20 ms in total; the solve itself about 5 ms.

## 17 Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+O | Open case |
| Ctrl+N | New case |
| Ctrl+S | Save case as |
| Ctrl+P | Save report |
| Ctrl+E | Save results |
| F5 or Ctrl+R | Run power flow |
| Ctrl+D | Dark or light mode |
| Ctrl+, | Settings |
| F1 | User's Manual, at the page in use |
| Delete | Delete the selected elements |
| Ctrl+C | Copy the selected cells |
| Ctrl+F, F3, Shift+F3, Esc | In the manual: search, next, previous, close |
| Esc | In the window of a popped-out plot: put it back |

## 18 Glossary

| Term | Meaning |
|---|---|
| Slack bus | The reference bus: holds \|V\| and angle, and supplies whatever P and Q balance the network. |
| PV bus | A bus whose P and \|V\| are held (a generator). |
| PQ bus | A bus whose P and Q are given (loads, or a generator at a Q limit). |
| Mismatch | Specified minus calculated P or Q at a bus; zero at the solution. |
| Flat start | All \|V\| = 1 p.u. and all angles 0 (here: set-points at PV and slack buses, angles from the slack). |
| Jacobian | The matrix of the derivatives of P and Q with respect to the angles and magnitudes. |
| Island | A part of the network connected within itself but not to the rest. |
| Q reserve | How much more reactive power the generators can supply before their Max. Q. |
| σmin | Smallest singular value of the Jacobian; zero at voltage collapse. |
| Nose (of the PV curve) | The largest load with a solution. |
| N−1 | The network after any single outage. |
| N−1 load limit | The largest load scale with a solution after every single outage. |
