"""Writes the results of a run to one HTML file (opens in a browser, prints to PDF)."""

import base64
import html
from datetime import datetime

import pandas as pd

STYLE = """
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; color: #1f2933; max-width: 1050px;
       margin: 24px auto; padding: 0 16px; }
h1 { font-size: 18pt; margin-bottom: 0; } h2 { font-size: 13pt; margin-top: 28px; }
table { border-collapse: collapse; margin-top: 8px; }
th, td { border-bottom: 1px solid #d9dee5; padding: 3px 10px; text-align: right; white-space: nowrap; }
th { background: #f0f2f5; } td.text, th.text { text-align: left; }
td.bad { background: #ffcdd2; } .muted { color: #6b7480; } li.warning { color: #8a5a00; } li.error { color: #b71c1c; }
img { max-width: 100%; } thead { display: table-header-group; } tr { break-inside: avoid; }
"""

# Column titles as in the window; they are HTML (<sub>), written into the page as they are.
BUS_COLUMNS = {"bus": "Bus", "type": "Type used", "vm_pu": "|V| (p.u.)", "va_degree": "Angle (°)",
               "status": "Status", "p_gen_mw": "P<sub>gen</sub> (MW)", "q_gen_mvar": "Q<sub>gen</sub> (MVAr)",
               "vmin_pu": "Lower Voltage Limit (p.u.)", "vmax_pu": "Upper Voltage Limit (p.u.)"}
BRANCH_COLUMNS = {"branch": "Branch", "from_bus": "From", "to_bus": "To", "p_from_mw": "P<sub>from</sub> (MW)",
                  "q_from_mvar": "Q<sub>from</sub> (MVAr)", "p_to_mw": "P<sub>to</sub> (MW)",
                  "q_to_mvar": "Q<sub>to</sub> (MVAr)", "p_loss_mw": "P<sub>loss</sub> (MW)",
                  "q_loss_mvar": "Q<sub>loss</sub> (MVAr)", "loading_percent": "Loading (%)", "status": "Status"}
DECIMALS = {"vm_pu": 4, "va_degree": 4, "vmin_pu": 3, "vmax_pu": 3, "loading_percent": 1, "p_loss_mw": 3,
            "q_loss_mvar": 3}
TYPE_TEXT = {"slack": "Slack", "pv": "PV", "pq": "PQ", "off": "–"}
STATUS_TEXT = {"ok": "", "off": "De-energised", "out": "Out of service"}
BUS_STATUS = {**STATUS_TEXT, "over": "Overvoltage", "under": "Undervoltage"}
BRANCH_STATUS = {**STATUS_TEXT, "off": "Not energised", "over": "Overloaded"}


def table_html(df, columns, marked):
    """A DataFrame as an HTML table. marked: {column: True/False for every row} = cells in red."""
    head = "".join(f'<th{"" if pd.api.types.is_numeric_dtype(df[c]) else " class=text"}>{title}</th>'
                   for c, title in columns.items())
    rows = []
    for k in range(len(df)):
        cells = []
        for c in columns:
            value = df[c].iat[k]
            if pd.api.types.is_numeric_dtype(df[c]):
                digits = DECIMALS.get(c, 2)
                text = "" if pd.isna(value) else f"{round(value, digits) + 0.0:.{digits}f}"   # + 0.0: no "-0.00"
                kind = ""
            else:
                text, kind = html.escape(str(value)), "text"
            if c in marked and marked[c][k]:
                kind += " bad"
            cells.append(f'<td class="{kind.strip()}">{text}</td>' if kind else f"<td>{text}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>\n" + "\n".join(rows) + "\n</tbody></table>"


def report_html(result, settings, plot_png=None, note=""):
    """The whole report as text.

    result: a PowerFlowResult (converged or not). settings: the Settings of that run.
    plot_png: the profile plots as PNG bytes. note: a remark shown at the top.
    """
    over, under = result.count_violations()
    if result.converged:
        status = "Converged" if result.q_settled else "Converged, but the Q limits did not settle"
    else:
        status = "Not converged" if result.mismatch_history else "Not solved"
    if settings.manual_vmin_pu is not None:
        limits = f"manual, {settings.manual_vmin_pu:.3f}–{settings.manual_vmax_pu:.3f} pu for every bus"
    else:
        limits = "from the case, per bus"

    facts = [("Status", status), ("Method", "Newton-Raphson, polar form"),
             ("Tolerance", f"{settings.tol_pu:g}".replace("e-0", "e-") + f" pu, at most {settings.max_iter} iterations"),
             ("Scale", f"loads × {settings.load_scale:g}, generator P × {settings.gen_scale:g}"),
             ("Generator Q limits", "enforced" if settings.enforce_q_limits else "not enforced"),
             ("Voltage limits", limits)]
    if result.mismatch_history:
        facts += [("Iterations", f"{result.iterations}" + (f" in {result.n_solves} solves" if result.n_solves > 1 else "")),
                  ("Max mismatch", f"{result.max_mismatch_pu:.2e} p.u."),
                  ("Solution time", f"{result.total_time_s * 1000:.0f} ms")]
    if result.converged:
        facts += [("Load supplied", f"{result.p_load_mw:.1f} MW, {result.q_load_mvar:.1f} MVAr"),
                  ("Total P losses", f"{result.p_loss_mw:.3f} MW"),
                  ("Total Q losses", f"{result.q_loss_mvar:.3f} MVAr"),
                  ("Voltage violations", f"{over} over, {under} under"),
                  ("Overloaded branches", f"{result.count_overloads()}"),
                  ("Reactive power reserve", f"{result.q_reserve_mvar:.1f} MVAr of {result.q_capacity_mvar:.1f} MVAr (all Qmax, "
                                             f"without the slack)")]

    name = html.escape(result.case_name or "Power flow")
    parts = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{name}: power flow report</title>"
             f"<style>{STYLE}</style></head><body>",
             f"<h1>{name}: power flow report</h1>",
             f"<p class='muted'>PowerFlow IQ, {datetime.now():%d %B %Y, %H:%M}</p>"]
    if note:
        parts.append(f"<p><b>Note:</b> {html.escape(note)}</p>")
    parts.append("<h2>Summary</h2><table><tbody>" + "".join(
        f"<tr><td class='text muted'>{html.escape(k)}</td><td class='text'>{html.escape(v)}</td></tr>"
        for k, v in facts) + "</tbody></table>")
    parts.append("<h2>Messages</h2><ul>" + "".join(
        f"<li class='{m.level}'>{html.escape(m.text)}</li>" for m in result.messages) + "</ul>")

    if result.converged:
        if plot_png:
            image = base64.b64encode(plot_png).decode("ascii")       # inside the file, so it stays one file
            parts.append(f"<h2>Voltage and angle profiles</h2><img alt='Voltage and angle profiles' "
                         f"src='data:image/png;base64,{image}'>")
        buses = result.bus_table()
        violated = buses["status"].isin(["over", "under"]).tolist()
        buses["type"] = [TYPE_TEXT[t] + (f" (at Q{q})" if q else "") for t, q in zip(buses["type"], result.q_limit)]
        buses["status"] = buses["status"].map(BUS_STATUS)
        parts.append("<h2>Buses</h2>" + table_html(buses, BUS_COLUMNS, {"vm_pu": violated, "status": violated}))

        branches = result.branch_flows.copy()
        overloaded = (branches["status"] == "over").tolist()
        branches["status"] = branches["status"].map(BRANCH_STATUS)
        parts.append("<h2>Lines and transformers</h2><p class='muted'>Positive P and Q flow into the branch. "
                     "From is the HV side of a transformer.</p>"
                     + table_html(branches, BRANCH_COLUMNS, {"loading_percent": overloaded, "status": overloaded}))
    parts.append("</body></html>")
    return "\n".join(parts)


def save_report(path, result, settings, plot_png=None, note=""):
    with open(path, "w", encoding="utf-8") as f:
        f.write(report_html(result, settings, plot_png, note))
