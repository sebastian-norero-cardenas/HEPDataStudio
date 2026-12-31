# SPDX-License-Identifier: GPL-3.0-only
"""Fit-dependent calculation editor inside Statistics."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMenu,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import appearance
from .expressions import Formula
from .quantities import (
    ENERGY_FACTORS,
    FUNCTIONS,
    MAX_ROWS,
    WIDTH_PRESETS,
    energy_unit,
    evaluate,
    formulas,
    names,
    preset_key,
    records,
    resolved,
    width_recipe,
)
from .studio_ui import field, flexible
from .style import LAV, MINT, SUB, TEXT, btn, label, stack


class Values(QTableWidget):
    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            QGuiApplication.clipboard().setText(
                "\n".join(
                    "\t".join(
                        self.item(i, j).data(Qt.UserRole)
                        for j in range(self.columnCount())
                    )
                    for i in sorted({idx.row() for idx in self.selectedIndexes()})
                )
            )
            return
        super().keyPressEvent(event)


class Quantities(QWidget):
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.study = self.result = self.editing = None
        self.binding = None
        self.unit_issue = ""
        self.refreshing = False
        self.pending = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        line, h = stack(False, 0, 5)
        self.templates = btn(
            "Presets",
            "down",
            color=LAV,
            isize=14,
            hint="Fill in an example, then click Add",
            kind="action",
            size=31,
        )
        self.name = flexible(field("Name"))
        self.formula = flexible(field("Formula using fitted parameters"))
        self.unit = flexible(field("Unit"))
        self.insert = btn(
            "Insert",
            "down",
            color=SUB,
            isize=14,
            hint="Insert a fit parameter, constant or function",
            kind="border",
            size=31,
        )
        self.add = btn(
            " Add ", hint="Calculate and keep this quantity", kind="primary", size=31
        )
        self.unit.setMinimumWidth(57)
        self.name.setMinimumWidth(68)
        self.clear_btn = btn(
            "Clear", hint="Clear fields and cancel editing", kind="tiny", size=31
        )
        for w, n, size in (
            (self.name, "Quantity name", 40),
            (self.formula, "Formula", 512),
            (self.unit, "Unit label", 20),
        ):
            w.setAccessibleName(n)
            w.setMaxLength(size)
            w.setToolTip(
                n
                if w is not self.unit
                else "Output label. For custom formulas, convert the inputs yourself."
            )
            w.textChanged.connect(self.preview)
            w.returnPressed.connect(self.commit)
        for w, k in (
            (self.templates, 0),
            (self.name, 2),
            (self.formula, 6),
            (self.insert, 0),
            (self.unit, 1),
            (self.add, 0),
            (self.clear_btn, 0),
        ):
            h.addWidget(w, k)
        layout.addWidget(line)
        self.add.clicked.connect(self.commit)
        self.clear_btn.clicked.connect(self.clear)
        self.table = Values(0, 7)
        t = self.table
        t.setAccessibleName("Derived results with propagated statistical errors")
        t.setHorizontalHeaderLabels(
            (
                "Quantity",
                "Expression",
                "Estimate",
                "Std. error",
                "Lower",
                "Upper",
                "Interval method",
            )
        )
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(26)
        t.horizontalHeader().setFixedHeight(24)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.horizontalHeader().setMinimumSectionSize(119)
        t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        t.setMinimumHeight(40)
        t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        t.setShowGrid(False)
        t.setStyleSheet(
            "QTableWidget{font-size:12px} QHeaderView::section{font-size:11px;padding:1px 3px} QTableView::item{padding:0 4px}"
        )
        t.itemSelectionChanged.connect(self.selection)
        t.cellDoubleClicked.connect(lambda *_: self.edit())
        layout.addWidget(t, 1)
        line, h = stack(False, 0, 6)
        self.status = flexible(label("", 12, SUB))
        self.resize_timer = QTimer(self, singleShot=True)
        self.resize_timer.timeout.connect(self.elide)
        h.addWidget(self.status, 1)
        self.edit_btn = btn(
            "Edit", hint="Load this row in the editor", kind="tiny", size=26
        )
        self.delete = btn(
            "Remove", hint="Remove the selected quantity", kind="tiny", size=26
        )
        self.edit_btn.clicked.connect(self.edit)
        self.delete.clicked.connect(self.remove)
        appearance.on_change(self.recolor)
        h.addWidget(self.edit_btn)
        h.addWidget(self.delete)
        layout.addWidget(line)

    @property
    def rows(self):
        return formulas(self.study, self.result)

    def bind(self, study, result):
        self.study, self.result = study, result
        self.pending = False
        self.setEnabled(True)
        for button in (self.templates, self.insert):
            if button.menu():
                button.menu().deleteLater()
            button.setMenu(QMenu(button))
        keys = names(result)
        params = self.insert.menu()
        params.addSection("Fitted parameters")
        for key, value in zip(keys, result.parameters, strict=True):
            params.addAction(f"{key}    ·    {value:.6g}", lambda k=key: self.put(k))
        params.addSection("Constants")
        for key, unit in (
            ("hbar", "GeV s"),
            ("hbarc", "GeV fm"),
            ("c_light", "m/s"),
            ("pi", ""),
        ):
            params.addAction(f"{key}    {unit}", lambda k=key: self.put(k))
        functions = params.addMenu("Functions")
        for name in FUNCTIONS:
            functions.addAction(name, lambda k=name: self.put(k + "("))
        options = []
        if "Gamma" in keys:
            unit = energy_unit(study, result.spec.x)
            for key, (title, *_) in WIDTH_PRESETS.items():
                if unit:
                    self.templates.menu().addAction(
                        f"{title} · Γ in {unit}", lambda k=key, u=unit: self.choose_width(k, u)
                    )
                else:
                    choose = self.templates.menu().addMenu(f"{title} · choose Γ unit")
                    choose.addSection("Set Γ for all width presets on this X")
                    for token in ENERGY_FACTORS:
                        choose.addAction(
                            f"Γ in {token}", lambda k=key, u=token: self.choose_width(k, u)
                        )
            options += [
                ("Quality factor", "Q", "mu / Gamma", ""),
                ("Relative width", "width_pct", "100 * Gamma / mu", "%"),
            ]
        if "sigma" in keys:
            options.append(("Gaussian FWHM", "FWHM", "2 * sqrt(2 * ln(2)) * sigma", ""))
        if "sigma" in keys and "Gamma" in keys:
            options.append(("Resolution / width", "ratio", "sigma / Gamma", ""))
        if "gamma" in keys:
            options.append(("Lorentzian FWHM", "FWHM", "2 * gamma", ""))
        if "k" in keys:
            options.append(("Exponential scale · k < 0", "scale", "-1 / k", ""))
        options.append(("Square of " + keys[0], "squared", keys[0] + "^2", ""))
        for title, key, expression, unit in options:
            self.templates.menu().addAction(
                title, lambda v=(key, expression, unit): self.fill(None, *v)
            )
        self.populate()
        self.fill(*study.quantity_drafts.get(result.spec.model, (None, "", "", "")))

    def choose_width(self, key, unit):
        """Replace only a previously bound preset. Never overwrite a custom row."""
        matching = [i for i, row in enumerate(self.rows) if preset_key(row) == key]
        idx = self.editing if self.editing in matching else (
            matching[0] if len(matching) == 1 else None
        )
        name = self.rows[idx].name if idx is not None else None
        q = width_recipe(key, self.result.spec.x, unit, name)
        self.fill(idx, q.name, q.expression, q.unit, q)

    def put(self, text):
        self.formula.insert(text)
        self.formula.setFocus()

    def fill(self, editing, key, expression, unit, binding=None):
        self.refreshing = True
        self.editing = editing
        if binding is not None:
            try:
                binding = resolved(binding, self.study, self.result)
            except ValueError:
                pass  # Preview will report the missing unit and disable Add.
            expression = binding.expression
        self.binding = binding
        self.add.setText("Update" if editing is not None else " Add ")
        self.name.setText(key)
        self.formula.setText(expression)
        self.unit.setText(unit)
        self.refreshing = False
        self.preview()

    def clear(self):
        self.fill(None, "", "", "")

    def recipe(self):
        q = Formula(
            self.name.text().strip(),
            self.formula.text().strip(),
            self.unit.text().strip(),
        )
        if not q.name:
            raise ValueError("Enter a name, for example tau.")
        if any(t.name == q.name and j != self.editing for j, t in enumerate(self.rows)):
            raise ValueError(
                "Name already used. Select the original row and click Edit."
            )
        if self.editing is None and len(self.rows) >= MAX_ROWS:
            raise ValueError(f"Keep up to {MAX_ROWS} quantities per fit.")
        if self.binding is not None:
            bound = resolved(self.binding, self.study, self.result)
            q = width_recipe(bound.preset, bound.input_column, bound.input_unit, q.name)
        return q, evaluate(q, self.result, self.study)

    def notice(self, text, color=SUB):
        self.status.setStyleSheet("color:" + color + ";background:transparent")
        self.status.setToolTip(text)
        self.elide()

    def elide(self):
        text = self.status.toolTip()
        if self.status.width() > 10:
            self.status.setText(
                self.status.fontMetrics().elidedText(
                    text, Qt.ElideRight, self.status.width()
                )
            )
        else:
            self.status.setText(text)

    def preview(self, *_):
        if self.refreshing or self.result is None:
            return
        self.selection()
        self.add.setEnabled(False)
        if self.pending:
            self.notice(
                "Fit settings changed. Run the fit or reset to use these quantities.",
                "#ffb576",
            )
            return
        inputs = self.name.text(), self.formula.text(), self.unit.text()
        if self.binding is not None and inputs[1:] != (
            self.binding.expression, self.binding.unit
        ):
            self.binding = None  # A manual formula keeps its own conversion.
        self.study.quantity_drafts[self.result.spec.model] = (
            self.editing, *inputs, self.binding
        )
        if not any(inputs) and self.editing is None:
            if self.unit_issue:
                self.notice(self.unit_issue, "#ffb576")
            elif not self.rows:
                self.notice(
                    "Choose a preset or enter a formula. Available parameters   ·   "
                    + ", ".join(names(self.result))
                )
            else:
                bindings = [row for row in self.rows if preset_key(row)]
                if bindings:
                    q = resolved(bindings[0], self.study, self.result)
                    self.notice(self.unit_note(q) + "    ·    Select a row to edit or copy.")
                else:
                    self.notice("Select a row to edit or copy with Ctrl+C.")
            return
        try:
            q, value = self.recipe()
        except ValueError as exc:
            self.notice(str(exc), "#ffb576")
            return
        self.add.setEnabled(True)
        self.notice(
            f"Preview · not saved    {value.value:.7g} ± {value.error:.5g} {q.unit}    ·    "
            + (self.unit_note(q, preview=True) + "    ·    " if self.binding else "")
            + f"{value.method}    ·    Click {self.add.text().strip()} to keep.",
            MINT,
        )

    def unit_note(self, q, preview=False):
        source = "X label" if energy_unit(self.study, self.result.spec.x) else (
            "all width presets" if preview else "confirmed"
        )
        note = f"Γ in {q.input_unit} ({source})"
        if q.input_unit != "GeV":
            note += f"    ·    1 GeV = {ENERGY_FACTORS[q.input_unit]} {q.input_unit}"
        return note

    def proposed_rows(self):
        q, _ = self.recipe()
        rows = list(self.rows)
        idx = len(rows) if self.editing is None else self.editing
        rows[idx : idx + 1] = [q]
        if preset_key(q) and not energy_unit(self.study, self.result.spec.x):
            rows = [
                width_recipe(preset_key(t), q.input_column, q.input_unit, t.name)
                if preset_key(t) else t
                for t in rows
            ]
        return tuple(rows)

    def commit(self):
        if self.pending or not self.add.isEnabled():
            return
        idx = len(self.rows) if self.editing is None else self.editing
        self.study.fit_quantities[self.result.spec.model] = self.proposed_rows()
        self.populate()
        self.clear()
        self.table.selectRow(idx)
        self.table.scrollToItem(self.table.item(idx, 0))

    def selection(self):
        active = (
            bool(self.table.selectedIndexes())
            and self.editing is None
            and not self.pending
        )
        self.edit_btn.setEnabled(active)
        self.delete.setEnabled(active)

    def edit(self):
        if self.edit_btn.isEnabled():
            idx = self.table.currentRow()
            q = self.rows[idx]
            self.fill(idx, q.name, q.expression, q.unit, q if preset_key(q) else None)
            self.formula.setFocus()

    def remove(self):
        if self.delete.isEnabled():
            idx = self.table.currentRow()
            self.study.fit_quantities[self.result.spec.model] = (
                self.rows[:idx] + self.rows[idx + 1 :]
            )
            self.populate()
            self.preview()

    def recolor(self):
        for i in range(self.table.rowCount()):
            for j in range(self.table.columnCount()):
                cell = self.table.item(i, j)
                if cell is not None:
                    cell.setForeground(
                        QColor(appearance.pigment(cell.data(Qt.UserRole + 1)))
                    )

    def populate(self):
        t = self.table
        t.clearSelection()
        t.setRowCount(len(self.rows))
        self.unit_issue = ""
        for i, (q, v, issue) in enumerate(records(self.study, self.result)):
            missing = issue.startswith("Confirm Γ unit")
            if missing:
                self.unit_issue = issue
            data = (
                (v.value, v.error, v.lower, v.upper, v.method)
                if v is not None
                else (None, None, None, None, "Confirm Γ unit" if missing else "Check formula")
            )
            for j, val in enumerate((q.label, None if missing else q.expression, *data)):
                raw = "—" if val is None else str(val)
                cell = QTableWidgetItem(f"{val:.7g}" if isinstance(val, float) else raw)
                cell.setData(Qt.UserRole, raw)
                hint = self.unit_note(q) if preset_key(q) and not issue else ""
                cell.setToolTip(issue or (f"{raw}\n{hint}" if hint else raw))
                if j >= 2:
                    cell.setTextAlignment(Qt.AlignCenter)
                cell.setData(
                    Qt.UserRole + 1,
                    "#ffb576"
                    if issue or (j == 6 and v.lower is None)
                    else MINT
                    if j == 2
                    else LAV
                    if j in (4, 5)
                    else TEXT,
                )
                t.setItem(i, j, cell)
        self.recolor()

    def freeze(self):
        self.pending = True
        self.setEnabled(False)
        self.preview()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < 680
        for w in (self.templates, self.insert, self.clear_btn, self.add):
            w.setFont(self.status.font())
        self.formula.setPlaceholderText(
            "Formula" if compact else "Formula using fitted parameters"
        )
        self.table.horizontalHeader().setMinimumSectionSize(106)
        self.resize_timer.start(0)
