"""Settings: light or dark mode and font size, units, decimal places, the network model, and the base power
and frequency of a new case. Remembered between sessions (QSettings)."""

from dataclasses import dataclass, field

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QLabel, QListWidget, QRadioButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from ui.labels import DEFAULT_RESULT_UNITS, DEFAULT_UNITS, RESULT_UNIT_CHOICES, UNIT_CHOICES
from ui.number_fields import select_whole_numbers
from ui.theme import FONT_POINTS

UNIT_ROWS = {"V": "Voltage", "P": "Active power", "Q": "Reactive power", "S": "Apparent power", "I": "Current"}
UNIT_TEXT = {"pu": "p.u."}            # how a unit is written on its button
FREQUENCIES = [50.0, 60.0]


@dataclass
class Prefs:
    dark: bool = False                # dark mode (also Ctrl+D)
    font_size: str = "Medium"
    units: dict = field(default_factory=lambda: dict(DEFAULT_UNITS))                 # case data
    result_units: dict = field(default_factory=lambda: dict(DEFAULT_RESULT_UNITS))   # power flow results
    decimals: int = None              # None: each column keeps its own number of decimals
    base_mva: float = 100.0           # for a new case
    f_hz: float = 50.0
    open_ended_branches: bool = True  # a line at a bus out of service stays connected at its other end

    @classmethod
    def load(cls, store):
        prefs = cls()
        prefs.dark = store.value("dark_mode", "false") == "true"
        size = store.value("settings/font_size", prefs.font_size)
        prefs.font_size = size if size in FONT_POINTS else "Medium"
        for kind, choices in UNIT_CHOICES.items():
            unit = store.value(f"settings/units/{kind}", choices[0])
            prefs.units[kind] = unit if unit in choices else choices[0]
        for kind, choices in RESULT_UNIT_CHOICES.items():
            unit = store.value(f"settings/result_units/{kind}", choices[0])
            prefs.result_units[kind] = unit if unit in choices else choices[0]
        decimals = store.value("settings/decimals", "auto")
        prefs.decimals = int(decimals) if str(decimals).isdigit() else None
        prefs.open_ended_branches = store.value("settings/open_ended_branches", "true") != "false"
        try:
            prefs.base_mva = float(store.value("settings/base_mva", prefs.base_mva))
            f_hz = float(store.value("settings/f_hz", prefs.f_hz))
            prefs.f_hz = f_hz if f_hz in FREQUENCIES else 50.0
        except (TypeError, ValueError):
            pass
        return prefs

    def save(self, store):
        store.setValue("dark_mode", "true" if self.dark else "false")
        store.setValue("settings/font_size", self.font_size)
        for kind, unit in self.units.items():
            store.setValue(f"settings/units/{kind}", unit)
        for kind, unit in self.result_units.items():
            store.setValue(f"settings/result_units/{kind}", unit)
        store.setValue("settings/decimals", "auto" if self.decimals is None else str(self.decimals))
        store.setValue("settings/base_mva", self.base_mva)
        store.setValue("settings/f_hz", self.f_hz)
        store.setValue("settings/open_ended_branches", "true" if self.open_ended_branches else "false")


def choice_row(choices, current, texts=None, vertical=False):
    """A row (or column) of radio buttons; returns (widget, group). Each button keeps its choice in the
    property 'choice'."""
    row = QWidget()
    layout = QVBoxLayout(row) if vertical else QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    group = QButtonGroup(row)
    for choice in choices:
        button = QRadioButton((texts or {}).get(choice, str(choice)))
        button.setProperty("choice", choice)
        button.setChecked(choice == current)
        group.addButton(button)
        layout.addWidget(button)
    layout.addStretch()
    return row, group


def chosen(group):
    button = group.checkedButton()
    return None if button is None else button.property("choice")


def heading(text):
    label = QLabel(text)
    label.setStyleSheet("font-weight: 600;")
    return label


class SettingsDialog(QDialog):
    """The pages on the left, their settings on the right. Apply (or OK) sends `applied` with the new Prefs."""

    applied = Signal(object)

    def __init__(self, prefs: Prefs, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.pages = QListWidget()
        self.pages.setObjectName("settingsPages")
        self.pages.setFixedWidth(150)
        self.stack = QStackedWidget()

        # View
        view = QWidget()
        form = QFormLayout(view)
        row, self.theme_group = choice_row([False, True], prefs.dark, {False: "Light", True: "Dark"})
        row.setToolTip("Ctrl+D switches between them at any time. Saved plots and reports are always light.")
        form.addRow("Mode", row)
        row, self.font_group = choice_row(list(FONT_POINTS), prefs.font_size, vertical=True)
        form.addRow("Window font size", row)
        self._add_page("View", view)

        # Units
        units = QWidget()
        form = QFormLayout(units)
        form.addRow(heading("Case data"))
        self.unit_groups = {}
        for kind, label in UNIT_ROWS.items():
            row, self.unit_groups[kind] = choice_row(UNIT_CHOICES[kind], prefs.units[kind])
            form.addRow(label, row)
        form.addRow(heading("Power flow results"))
        self.result_unit_groups = {}
        for kind in RESULT_UNIT_CHOICES:
            row, self.result_unit_groups[kind] = choice_row(RESULT_UNIT_CHOICES[kind], prefs.result_units[kind],
                                                            UNIT_TEXT)
            form.addRow(UNIT_ROWS[kind], row)
        note = QLabel("Case data: the columns of the case tables and the Add dialog; values are typed in these "
                      "units too. Results: the Buses and Branches tables. Files are always saved in the "
                      "course's units (MW, kV, ...).")
        note.setObjectName("muted")
        note.setWordWrap(True)
        form.addRow(note)
        self._add_page("Units", units)

        # Decimal places
        numbers = QWidget()
        form = QFormLayout(numbers)
        form.addRow(heading("Tables"))
        self.decimals = QComboBox()
        self.decimals.addItems(["Auto"] + [str(n) for n in range(9)])   # Auto: each column keeps its own
        self.decimals.setCurrentIndex(0 if prefs.decimals is None else prefs.decimals + 1)
        self.decimals.setMaximumWidth(120)
        self.decimals.setToolTip("Auto: a number of decimals that suits each column (4 for |V|, 2 for MW, ...).\n"
                                 "A number: that many decimals in every table. Columns shown as 1.2e-07 keep "
                                 "that form, and in the case data a value too small for that many decimals\n"
                                 "gets an exponent too (r = 1.4e-05 Ω/km), so that it doesn't look like zero.")
        form.addRow("Decimal places", self.decimals)
        self._add_page("Number format", numbers)

        # Network model
        network = QWidget()
        form = QFormLayout(network)
        form.addRow(heading("A bus out of service"))
        row, self.open_group = choice_row(
            [True, False], prefs.open_ended_branches,
            {True: "Its lines stay in service, open at that end", False: "Its lines go out of service with it"},
            vertical=True)
        form.addRow("Lines", row)
        note = QLabel("Open at one end, a line still draws its charging current from the bus at its other end, "
                      "so it still affects the voltages and the reactive power there. Its loads, generators, "
                      "shunts and transformers always go out of service with the bus. A change here makes the "
                      "results out of date.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        form.addRow(note)
        self._add_page("Network model", network)

        # New case
        model = QWidget()
        form = QFormLayout(model)
        self.base_mva = QDoubleSpinBox()
        self.base_mva.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.base_mva.setRange(0.001, 1e6)
        self.base_mva.setDecimals(3)
        self.base_mva.setValue(prefs.base_mva)
        self.base_mva.setMaximumWidth(140)
        form.addRow("Base power (apparent) (MVA)", self.base_mva)
        row, self.f_group = choice_row(FREQUENCIES, prefs.f_hz, {50.0: "50 Hz", 60.0: "60 Hz"})
        form.addRow("Frequency", row)
        note = QLabel("What File → New case starts with. The frequency sets the susceptance of the lines, "
                      "B = 2π·f·C. An opened case keeps its own base power and frequency (IEEE cases: 100 MVA, 60 Hz).")
        note.setObjectName("muted")
        note.setWordWrap(True)
        form.addRow(note)
        self._add_page("New case", model)

        select_whole_numbers(self.stack)
        self.pages.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.pages.setCurrentRow(0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.Apply)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(lambda: self.applied.emit(self.prefs()))
        body = QHBoxLayout()
        body.addWidget(self.pages)
        body.addWidget(self.stack, stretch=1)
        layout = QVBoxLayout(self)
        layout.addLayout(body)
        layout.addWidget(buttons)
        self.resize(620, 400)

    def _add_page(self, name, widget):
        self.pages.addItem(name)
        item = self.pages.item(self.pages.count() - 1)
        item.setSizeHint(QSize(0, self.pages.fontMetrics().height() + 14))    # room for the padding
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(widget)
        layout.addStretch()
        self.stack.addWidget(page)

    def prefs(self):
        decimals = self.decimals.currentIndex() - 1
        return Prefs(dark=bool(chosen(self.theme_group)), font_size=chosen(self.font_group),
                     units={kind: chosen(group) for kind, group in self.unit_groups.items()},
                     result_units={kind: chosen(group) for kind, group in self.result_unit_groups.items()},
                     decimals=None if decimals < 0 else decimals,
                     base_mva=self.base_mva.value(), f_hz=chosen(self.f_group),
                     open_ended_branches=bool(chosen(self.open_group)))

    def accept(self):
        self.applied.emit(self.prefs())
        super().accept()
