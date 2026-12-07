import tkinter as tk
from tkinter import ttk, filedialog

from case_io import load_case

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

root.mainloop()