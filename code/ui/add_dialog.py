"""The dialog for adding an element. Its fields are the columns of the table."""

import math

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QScrollArea, QVBoxLayout, QWidget)

from case_io import OPTIONAL_FIELDS, TABLE_FIELDS
from checks import check_table
from ui.labels import column as column_label
from ui.number_fields import select_whole_numbers

ELEMENT_WORDS = {"Node": "bus", "ExternalGrid": "external grid", "Generator": "generator", "Load": "load",
                 "Shunt": "shunt", "Line": "line", "Transformer": "transformer"}
NAME_PREFIX = {"Node": "Bus", "ExternalGrid": "ExtGrid", "Generator": "Gen", "Load": "Load",
               "Shunt": "Shunt", "Line": "Line", "Transformer": "Transformer"}

# Rated voltages that follow the base voltage of the bus chosen in the dialog.
VOLTAGE_FOLLOWS_BUS = {("Shunt", "node"): "nom_u_kv", ("Transformer", "hv_node"): "vn_hv_kv",
                       ("Transformer", "lv_node"): "vn_lv_kv"}
# Not asked for: the id is given automatically, and the solver works the bus types out itself.
HIDDEN = {"id", "bus_type", "node_type"}


def unused_name(table, existing):
    """'Bus 15' if the case has Bus 1 ... Bus 14. Never a name that is already there."""
    existing = set(existing)
    number = len(existing) + (1 if table == "Node" else 0)      # the cases count elements from 0, buses from 1
    while f"{NAME_PREFIX[table]} {number}" in existing:
        number += 1
    return f"{NAME_PREFIX[table]} {number}"


def number_text(value):
    """All the digits of a number, without a pointless ".0"."""
    return str(int(value)) if math.isfinite(value) and float(value).is_integer() else str(value)


class AddElementDialog(QDialog):
    """Asks for the values of a new row of `table`. After exec(), `row` holds the accepted values.

    template: values to start from (a row of the table, as a dict), or None for the defaults.
    choices:  {column name: function returning the allowed values}, as in DataFrameModel.
    units:    Settings → Units; the values are typed in these units and stored in the file's.
    """

    def __init__(self, table, tables, choices, template=None, parent=None, units=None):
        super().__init__(parent)
        self.scales = {}
        self.table = table
        self.df = tables[table]
        node = tables["Node"]
        self.base_kv = dict(zip(node["name"], node["base_kv"]))
        self.row = None
        self.warnings = []          # what check_table says about the accepted row
        self.setWindowTitle(f"Add {ELEMENT_WORDS[table]}")

        self.values = {**TABLE_FIELDS[table], **OPTIONAL_FIELDS.get(table, {}), **(template or {})}
        self.values["name"] = unused_name(table, self.df["name"])
        self.values["in_service"] = True
        if "bus_type_override" in self.values:
            self.values["bus_type_override"] = "auto"

        form_widget = QWidget()
        form = QFormLayout(form_widget)
        self.editors = {}
        columns = [c for c in self.df.columns if c not in HIDDEN]
        columns.sort(key=lambda c: c != "name")                 # the name first, the rest in file order
        for column in columns:
            value = self.values.get(column, "")
            text, scale, tip = column_label(table, column, units)
            if scale is not None:
                self.scales[column] = scale
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    value = float(value) * scale
            if column in choices:
                editor = QComboBox()
                editor.addItems([str(v) for v in choices[column]()])
                editor.setCurrentText(str(value))
                if (table, column) in VOLTAGE_FOLLOWS_BUS:
                    editor.currentTextChanged.connect(
                        lambda bus, c=column: self._bus_changed(c, bus))
            elif isinstance(TABLE_FIELDS[table].get(column, OPTIONAL_FIELDS.get(table, {}).get(column, value)), bool):
                editor = QCheckBox()
                editor.setChecked(bool(value))
            else:
                editor = QLineEdit(number_text(value) if isinstance(value, float) else str(value))
            self.editors[column] = editor
            label = QLabel(text)
            label.setToolTip(tip)
            editor.setToolTip(tip)
            form.addRow(label, editor)
        # A new line or transformer starts between two different buses, not from a bus to itself
        ends = {"Line": ("from_node", "to_node"), "Transformer": ("hv_node", "lv_node")}.get(table)
        if ends and template is None:
            first, second = (self.editors.get(column) for column in ends)
            if (isinstance(first, QComboBox) and isinstance(second, QComboBox) and second.count() > 1
                    and first.currentText() == second.currentText()):
                second.setCurrentIndex((first.currentIndex() + 1) % second.count())
        for (owner, column) in VOLTAGE_FOLLOWS_BUS:              # start from the buses shown
            if owner == table and template is None:
                self._bus_changed(column, self.editors[column].currentText())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(form_widget)

        self.hint = QLabel("The values start from the selected row." if template
                           else "The values are typical defaults. Change them as needed.")
        self.hint.setObjectName("muted")
        self.problem_label = QLabel()
        self.problem_label.setWordWrap(True)
        self.problem_label.setObjectName("problem")
        self.problem_label.hide()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.hint)
        layout.addWidget(scroll)
        layout.addWidget(self.problem_label)
        layout.addWidget(buttons)
        self.resize(500, min(640, 170 + 38 * len(columns)))
        select_whole_numbers(self)

    def _bus_changed(self, column, bus):
        """The rated voltage on this side starts from the base voltage of the bus."""
        if bus in self.base_kv:
            target = VOLTAGE_FOLLOWS_BUS[(self.table, column)]
            self.editors[target].setText(number_text(float(self.base_kv[bus]) * self.scales.get(target, 1.0)))

    def _read(self):
        """(row, problems): the values typed in, and what is wrong with them."""
        # ids stay unique: one more than the largest
        row = {"id": int(self.df["id"].max()) + 1 if len(self.df) else 0} if "id" in self.df.columns else {}
        problems = []
        for column in self.df.columns:
            if column == "id":
                continue
            if column not in self.editors:                       # node_type and bus_type
                row[column] = TABLE_FIELDS[self.table].get(column, "")
                continue
            editor = self.editors[column]
            if isinstance(editor, QCheckBox):
                row[column] = editor.isChecked()
            elif isinstance(editor, QComboBox):
                row[column] = editor.currentText()
            else:
                text = editor.text().strip()
                start = self.values.get(column, "")
                if isinstance(start, str):                        # a text column
                    row[column] = text
                    continue
                try:
                    number = float(text)
                    if not math.isfinite(number):
                        raise ValueError
                except ValueError:
                    problems.append(f"{column_label(self.table, column)[0]}: '{text}' is not a number.")
                    continue
                number /= self.scales.get(column, 1.0)                # typed in kW, kept in MW
                whole = pd.api.types.is_integer_dtype(self.df[column]) or isinstance(start, int)
                row[column] = int(number) if whole and number.is_integer() else number
        return row, problems

    def accept(self):
        """Add was pressed: check the values, and close only if there are no errors."""
        row, problems = self._read()
        self.warnings = []
        if row.get("name", "x") == "":
            problems.append("name is empty.")
        elif row["name"] in set(self.df["name"]):
            problems.append(f"'{row['name']}' already exists. Names must be different.")
        if not problems:
            buses = dict(self.base_kv)
            if self.table == "Node":
                buses[row["name"]] = row["base_kv"]
            found = check_table(self.table, pd.DataFrame([row]), buses)
            problems = [text for level, text in found if level == "error"]
            self.warnings = [text for level, text in found if level == "warning"]
        if problems:
            self.problem_label.setText("\n".join(problems))
            self.problem_label.show()
            return
        self.row = row
        super().accept()
