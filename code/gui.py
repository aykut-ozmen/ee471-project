import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from case_io import load_case
from network import bus_index, build_ybus, bus_data
from solver import newton_raphson
from results import total_losses, bus_table


state = {"tables": None}
INPUT_TABLES = ["Node", "ExternalGrid", "Generator", "Load", "Shunt", "Line", "Transformer"]


def load_clicked():
    """Ask for a case file, load it and show its name."""
    path = filedialog.askopenfilename(
        title="Open case",
        filetypes=[("JSON case files", "*.json")],
    )
    if not path:            # user pressed Cancel
        return

    tables = load_case(path)
    state["tables"] = tables

    name = tables["Network"]["name"][0]
    n_buses = len(tables["Node"])
    status_label.config(text=f"{name}: {n_buses} buses")
    show_table()   # show the first table by default


def show_table(event=None):
    """Fill the grid with the table chosen in the dropdown."""
    if state["tables"] is None:     # nothing loaded yet
        return

    df = state["tables"][table_choice.get()]

    tree.delete(*tree.get_children())   # remove the rows of the previous table
    tree["columns"] = list(df.columns) # one grid column per table column

    for col in df.columns:
        tree.heading(col, text=col)
        tree.column(col, width=100, anchor="center", stretch=False)

    for row_number, row in enumerate(df.itertuples(index=False)):
        tree.insert("", "end", iid=str(row_number), values=list(row))


def run_clicked():
    """Read the solver settings, run the power flow and show the results."""
    if state["tables"] is None:
        messagebox.showwarning("No case", "Load a case first.")
        return

    # 1. Read and check the settings typed by user
    try:
        tol = float(tol_entry.get())
        max_iter = int(iter_entry.get())
    except ValueError:
        messagebox.showerror("Invalid settings",
                             "Tolerance must be a number and max iterations a positive integer.")
        return

    if tol <= 0 or max_iter < 1:
        messagebox.showerror("Invalid settings",
                             "Tolerance must be a number and max iterations a positive integer.")
        return

    # 2. build the network and solve it
    tables = state["tables"]
    try:
        idx = bus_index(tables)
        Ybus, Y_branch = build_ybus(tables, idx)
        bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)
        if "slack" not in bus_type:
            messagebox.showerror("No slack bus", "The case needs an external grid (slack bus).")
            return

        V_mag, V_ang, iters, converged, history = newton_raphson(
            Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang, tol=tol, max_iter=max_iter)
    except Exception as error:
        messagebox.showerror("Error", f"The power flow could not be run:\n{error}")
        return

    # 3. Show the results
    result_tree.delete(*result_tree.get_children())
    if not converged:
        summary_label.config(text=f"NOT converged after {iters} iterations")
        messagebox.showerror("Not converged",
                             f"No convergence after {iters} iterations.\n"
                             f"Max. mismatch: {history[-1]:.4e} pu")
        return

    base_mva = tables["Network"]["base_mva"][0]
    P_loss, Q_loss = total_losses(Y_branch, V_mag, V_ang, base_mva)
    summary_label.config(text=f"Converged in {iters} iterations\n"
                              f"P losses: {P_loss:.3f} MW\n"
                              f"Q losses: {Q_loss:.3f} MVAr")

    df = bus_table(idx, V_mag, V_ang)
    for bus_name, row in df.iterrows():
        result_tree.insert("", "end", values=(bus_name, f"{row.vm_pu:.4f}", f"{row.va_degree:.4f}"))


# ----- window -----
root = tk.Tk()
root.title("Power Flow Analysis")
root.geometry("1200x650")

top = ttk.Frame(root, padding=10)
top.pack(fill="x")

load_button = ttk.Button(top, text="Load case", command=load_clicked)
load_button.pack(side="left")

status_label = ttk.Label(top, text="No case loaded")
status_label.pack(side="left", padx=10)

# main area below the top bar
main = ttk.Frame(root, padding=(10, 0, 10, 10))
main.pack(fill="both", expand=True)

# left box: the case data
left = ttk.LabelFrame(main, text="Case data", padding=5)
left.pack(side="left", fill="both", expand=True)

table_choice = ttk.Combobox(left, values=INPUT_TABLES, state="readonly")
table_choice.set("Node")
table_choice.bind("<<ComboboxSelected>>", show_table)
table_choice.pack(anchor="w", pady=(0, 5))

table_frame = ttk.Frame(left)
table_frame.pack(fill="both", expand=True)

yscroll = ttk.Scrollbar(table_frame, orient="vertical")
xscroll = ttk.Scrollbar(table_frame, orient="horizontal")
tree = ttk.Treeview(table_frame, show="headings",
                    yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
yscroll.config(command=tree.yview)
xscroll.config(command=tree.xview)

yscroll.pack(side="right", fill="y")
xscroll.pack(side="bottom", fill="x")
tree.pack(side="left", fill="both", expand=True)

right = ttk.Frame(main, padding=(10, 0, 0, 0))
right.pack(side="right", fill="y", before=left)

solver_box = ttk.LabelFrame(right, text="Solver", padding=5)
solver_box.pack(fill="x")

ttk.Label(solver_box, text="Tolerance (pu)").grid(row=0, column=0, sticky="w")
tol_entry = ttk.Entry(solver_box, width=18)
tol_entry.insert(0, "1e-8")
tol_entry.grid(row=0, column=1, pady=2)

ttk.Label(solver_box, text="Max iterations").grid(row=1, column=0, sticky="w")
iter_entry = ttk.Entry(solver_box, width=18)
iter_entry.insert(0, "20")
iter_entry.grid(row=1, column=1, pady=2)

run_button = ttk.Button(solver_box, text="Run power flow", command=run_clicked)
run_button.grid(row=2, column=0, columnspan=2, pady=(8, 0), sticky="ew")

results_box = ttk.LabelFrame(right, text="Results", padding=5)
results_box.pack(fill="both", expand=True, pady=(10, 0))

summary_label = ttk.Label(results_box, text="No results yet", justify="left")
summary_label.pack(anchor="w", pady=(0, 5))

result_scroll = ttk.Scrollbar(results_box, orient="vertical")
result_tree = ttk.Treeview(results_box, columns=("bus", "vm_pu", "va_degree"),
                           show="headings", yscrollcommand=result_scroll.set)
result_scroll.config(command=result_tree.yview)
for col, title in [("bus", "Bus"), ("vm_pu", "|V| (pu)"), ("va_degree", "∠V (deg)")]:
    result_tree.heading(col, text=title)
    result_tree.column(col, width=90, anchor="center")

result_scroll.pack(side="right", fill="y")
result_tree.pack(side="left", fill="both", expand=True)

root.mainloop()