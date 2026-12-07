import tkinter as tk
from tkinter import ttk, filedialog

from case_io import load_case

state = {"tables": None}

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

# ----- window -----
root = tk.Tk()
root.title("Power Flow Analysis")

top = ttk.Frame(root, padding=10)
top.pack(fill="x")

load_button = ttk.Button(top, text="Load case", command=load_clicked)
load_button.pack(side="left")

status_label = ttk.Label(top, text="No case loaded")
status_label.pack(side="left", padx=10)

root.mainloop()