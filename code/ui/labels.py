"""Names of the case data columns on screen, their units, and the tooltips that give the JSON tag.

The case files keep the tags of the course's data format (p_mw, vn_hv_kv, ...). The tables show
a name instead, and the tag appears when the mouse rests on the column header.
"""

import html

# Units that can be chosen in Settings → Units, with the factor from the unit of the file.
UNIT_CHOICES = {"V": ["kV", "V"], "P": ["MW", "kW"], "Q": ["MVAr", "kVAr"], "S": ["MVA", "kVA"], "I": ["kA", "A"]}
DEFAULT_UNITS = {kind: units[0] for kind, units in UNIT_CHOICES.items()}
RESULT_UNIT_CHOICES = {"V": ["pu", "kV"], "P": ["MW", "kW"], "Q": ["MVAr", "kVAr"]}
DEFAULT_RESULT_UNITS = {kind: units[0] for kind, units in RESULT_UNIT_CHOICES.items()}


def factor(kind, unit):
    """1 for the unit of the file (MW, kV, ...), 1000 for kW, V, kVAr, kVA, A."""
    return 1.0 if unit == UNIT_CHOICES.get(kind, [unit])[0] else 1000.0


# tag: (name, unit). A unit given as a kind ("P", "V", ...) follows Settings → Units.
COLUMNS = {
    "id": ("ID", ""),
    "name": ("Name", ""),
    "in_service": ("In Service", ""),
    "bus_type_override": ("Bus Type Override", ""),
    "base_kv": ("Voltage Base", "V"),
    "node_type": ("Node Type", ""),
    "bus_type": ("Bus Type", ""),
    "min_vm_pu": ("Lower Voltage Limit", "p.u."),
    "max_vm_pu": ("Upper Voltage Limit", "p.u."),
    "node": ("Node", ""),
    "vm_pu": ("Voltage Setpoint", "p.u."),
    "va_degree": ("Angle Setpoint", "deg"),
    "p_mw": ("Active Power", "P"),
    "q_mvar": ("Reactive Power", "Q"),
    "min_p_mw": ("Min. P", "P"),
    "max_p_mw": ("Max. P", "P"),
    "min_q_mvar": ("Min. Q", "Q"),
    "max_q_mvar": ("Max. Q", "Q"),
    "nom_u_kv": ("Rated Voltage", "V"),
    "sections": ("Sections", ""),
    "maximum_sections": ("Max. Sections", ""),
    "from_node": ("From Node", ""),
    "to_node": ("To Node", ""),
    "length_km": ("Length", "km"),
    "r_ohm_per_km": ("Resistance per km", "Ω/km"),
    "x_ohm_per_km": ("Reactance per km", "Ω/km"),
    "c_nf_per_km": ("Capacitance per km", "nF/km"),
    "g_us_per_km": ("Conductance per km", "µS/km"),
    "max_i_ka": ("Rated Current", "I"),
    "hv_node": ("HV Node", ""),
    "lv_node": ("LV Node", ""),
    "sn_mva": ("Rated Apparent Power", "S"),
    "vn_hv_kv": ("HV Rated Voltage", "V"),
    "vn_lv_kv": ("LV Rated Voltage", "V"),
    "vk_percent": ("Short-Circuit Voltage", "%"),
    "vkr_percent": ("Resistive Short-Circuit Voltage", "%"),
    "pfe_kw": ("Iron Losses", "kW"),
    "i0_percent": ("No-Load Current", "%"),
    "shift_degree": ("Phase Shift", "deg"),
    "tap_side": ("Tap Side", ""),
    "tap_pos": ("Tap Position", ""),
    "tap_neutral": ("Neutral Tap", ""),
    "min_tap": ("Min. Tap Position", ""),
    "max_tap": ("Max. Tap Position", ""),
    "tap_step_percent": ("Step Size (Voltage)", "%"),
    "tap_step_degree": ("Step Size (Angle)", "deg"),
    "tap_changer_type": ("Tap Changer Type", ""),
}
# The same tag means something else in one table.
TABLE_COLUMNS = {
    ("Shunt", "p_mw"): ("Active Power per Section", "P"),
    ("Shunt", "q_mvar"): ("Reactive Power per Section", "Q"),
}

# What each column means (from the EE471 Case Data Format), shown under the tag.
DESCRIPTIONS = {
    "id": "Index, unique within the table. Can't be edited.",
    "name": "Name of the element; different from the others in the table.",
    "in_service": "Unticked: the element is left out of the analysis.",
    "bus_type_override": "Not in the course's format; added by this program. auto: the type follows from the "
                         "elements at the bus. slack, pv or pq: this type instead.",
    "base_kv": "Nominal (base) line-to-line voltage of the bus.",
    "node_type": "Kind of bus, from pandapower: \"b\" busbar, \"n\" node, \"m\" muff (cable joint). Shown as a word; "
                 "the file keeps the letter. It doesn't affect the power flow.",
    "bus_type": "Bus type written in the case file. The program works the types out from the elements "
                "(Bus Type Override changes them), and shows the type used in the results.",
    "min_vm_pu": "Lower operating limit of |V|, for checking the results (not a constraint of the power flow).",
    "max_vm_pu": "Upper operating limit of |V|, for checking the results (not a constraint of the power flow).",
    "node": "Bus the element is connected to.",
    "vm_pu": "Voltage magnitude set-point.",
    "va_degree": "Voltage angle set-point of the slack (reference angle; not necessarily 0).",
    "p_mw": "Active power: injected by a generator or external grid, consumed by a load.",
    "q_mvar": "Reactive power: consumed by a load; for a generator or external grid, injected when its bus is PQ.",
    "min_p_mw": "Active power limit.",
    "max_p_mw": "Active power limit.",
    "min_q_mvar": "Reactive power limit (used when generator Q limits are enforced).",
    "max_q_mvar": "Reactive power limit (used when generator Q limits are enforced).",
    "nom_u_kv": "Rated voltage of the shunt; its power changes with the square of the actual voltage.",
    "sections": "Number of sections in operation. The shunt's power is sections × the power per section.",
    "maximum_sections": "Number of sections installed (the most that can be switched in).",
    "from_node": "Bus at the from-end.",
    "to_node": "Bus at the to-end.",
    "length_km": "Line length. The per-km values are multiplied by it.",
    "r_ohm_per_km": "Series resistance.",
    "x_ohm_per_km": "Series reactance.",
    "c_nf_per_km": "Shunt capacitance (total, line-to-ground). B = 2π·f·C, with f the case's frequency.",
    "g_us_per_km": "Shunt conductance (total).",
    "max_i_ka": "Thermal current rating, used for the loading.",
    "hv_node": "Bus on the high-voltage side.",
    "lv_node": "Bus on the low-voltage side.",
    "sn_mva": "Rated apparent power.",
    "vn_hv_kv": "Rated voltage of the HV winding.",
    "vn_lv_kv": "Rated voltage of the LV winding.",
    "vk_percent": "Short-circuit voltage: magnitude of the series impedance, on the transformer rating.",
    "vkr_percent": "Real part of the short-circuit voltage: the series resistance, on the transformer rating.",
    "pfe_kw": "Iron (no-load) losses.",
    "i0_percent": "No-load (magnetising) current, on the transformer rating.",
    "shift_degree": "Phase shift angle.",
    "tap_side": "Winding with the tap changer: hv or lv.",
    "tap_pos": "Current tap position.",
    "tap_neutral": "Tap position with no voltage change.",
    "min_tap": "Lowest tap position.",
    "max_tap": "Highest tap position.",
    "tap_step_percent": "Voltage change per tap step.",
    "tap_step_degree": "Angle of each tap step's voltage (0: in phase, as in the course's formula). Has an effect only with a nonzero Step Size (Percentage).",
    "tap_changer_type": "Tap changer type (\"ratio\").",
}
TABLE_DESCRIPTIONS = {
    ("Node", "name"): "Name of the bus. Other tables refer to a bus by its name, so it can't be edited.",
    ("Shunt", "p_mw"): "Active power consumed per section at the rated voltage.",
    ("Shunt", "q_mvar"): "Reactive power consumed per section at the rated voltage: negative for a capacitor, "
                         "positive for a reactor.",
    ("ExternalGrid", "min_p_mw"): "Active power limit. A run warns when the slack supplies less.",
    ("ExternalGrid", "max_p_mw"): "Active power limit. A run warns when the slack supplies more.",
    ("ExternalGrid", "p_mw"): "Not in the course's format; added by this program. P injected when the external "
                              "grid is not the slack (its bus is PQ).",
    ("ExternalGrid", "q_mvar"): "Not in the course's format; added by this program. Q injected when the external "
                                "grid is not the slack (its bus is PQ).",
    ("Generator", "q_mvar"): "Not in the course's format; added by this program. Q injected when the bus is "
                             "made PQ.",
    ("Generator", "p_mw"): "Active power injection set-point.",
    ("Load", "p_mw"): "Active power consumption (may be negative).",
    ("Load", "q_mvar"): "Reactive power consumption.",
}


# Codes in the file that are shown as words (read-only columns only)
DISPLAY_TEXTS = {"node_type": {"b": "busbar", "n": "node", "m": "muff"}}


def column(table, tag, units=None):
    """(header text, factor, tooltip) of a case data column, with the units of Settings.

    factor is None when the column is shown in its own unit."""
    units = units or DEFAULT_UNITS
    name, unit = TABLE_COLUMNS.get((table, tag)) or COLUMNS.get(tag, (tag, ""))
    scale = None
    if unit in UNIT_CHOICES:
        kind = unit
        unit = units.get(kind, UNIT_CHOICES[kind][0])
        scale = factor(kind, unit)
        scale = None if scale == 1.0 else scale
    text = f"{name} ({unit})" if unit else name
    description = TABLE_DESCRIPTIONS.get((table, tag)) or DESCRIPTIONS.get(tag, "")
    tip = f"<b>{html.escape(tag)}</b>" + (f"<br>{html.escape(description)}" if description else "")
    return text, scale, tip


def table_columns(table, tags, units=None):
    """headers, scales and tooltips of a whole case table, for a DataFrameModel."""
    headers, scales, tips = {}, {}, {}
    for tag in tags:
        text, scale, tip = column(table, tag, units)
        headers[tag], tips[tag] = text, tip
        if scale is not None:
            scales[tag] = scale
    return headers, scales, tips


def out_of_date(case_edited, settings_changed, what="sweep"):
    """The note in front of a study's summary when it no longer matches the case or the settings."""
    reasons = (["the case was edited"] if case_edited else []) + (["the solver settings changed"] if settings_changed else [])
    return f"<b>Out of date:</b> {' and '.join(reasons)} after this {what}. " if reasons else ""
