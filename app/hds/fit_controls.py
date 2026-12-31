# SPDX-License-Identifier: GPL-3.0-only
"""Parameter settings and model comparison controls for Statistics."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QVBoxLayout

from .dialogs import StudioDialog
from .data import number
from .inference import POISSON, Limit
from .statistics import LORENTZ, MODELS, NONE, POLY
from .studio_ui import field
from .style import LAV, MINT, SUB, TEXT, btn, label, line


class Check(QCheckBox):
    def __init__(self, text=""):
        super().__init__(text)
        self.setStyleSheet("""
            QCheckBox{spacing:8px;color:#dae3f3}
            QCheckBox:disabled{color:#8d99b1}
            QCheckBox::indicator{width:15px;height:15px;border-radius:4px;border:1px solid #5e6984;background:#171d2a}
            QCheckBox::indicator:hover{border-color:#baabfc}
            QCheckBox::indicator:checked{background:#b8a4ff;border-color:#b8a4ff}
            QCheckBox::indicator:checked:disabled{background:#61dac5;border-color:#61dac5}
            QCheckBox::indicator:unchecked:disabled{background:#151924;border-color:#2b3242}
        """)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor("#141b27"), 2))
            y = self.height() // 2
            p.drawLine(4, y, 7, y + 3)
            p.drawLine(7, y + 3, 13, y - 3)
            p.end()


INFO = {
    "S": "Signal area",
    "μ": "Centre",
    "Γ": "Full width",
    "γ": "Half width",
    "σ": "Gaussian σ",
    "H": "Peak height",
    "A": "Level at pivot",
    "B": "Background",
    "k": "Slope",
}


def footer(layout, accept, close):
    h = QHBoxLayout()
    h.setSpacing(10)
    layout.addLayout(h)
    reset = btn("Clear", kind="border", size=34)
    cancel = btn("Cancel", kind="border", size=34)
    cancel.clicked.connect(close)
    submit = btn("Apply settings", kind="primary", size=34)
    submit.clicked.connect(accept)
    h.addWidget(reset)
    h.addStretch()
    h.addWidget(cancel)
    h.addWidget(submit)
    return reset, submit


def parameter_count(total, fixed):
    return f"{total - fixed} free · {fixed} fixed"


class ParameterDialog(StudioDialog):
    def __init__(self, parent, names, limits, result, model):
        super().__init__(parent)
        self.setWindowTitle("Fit parameters")
        self.resize(708, 415)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        heading = QHBoxLayout()
        heading.addWidget(label("Fit parameters    /    " + model, 18, TEXT, True))
        heading.addStretch()
        self.free_count = label("", 12, MINT, True)
        heading.addWidget(self.free_count)
        layout.addLayout(heading)
        hint = label(
            "Leave Fixed unchecked to fit a parameter. To hold it constant, enter a value and check Fixed. "
            "Leave any Auto field blank to use the default.",
            12, SUB,
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(line())
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        layout.addLayout(grid)
        self.entries = {}
        for i, title in enumerate(
            ("Parameter", "Last fit", "Initial / fixed", "Minimum", "Maximum", "Fixed")
        ):
            grid.addWidget(label(title, 11, SUB, True), 0, i)
        for i, key in enumerate(names, 1):
            rule = next((a for a in limits if a.name == key), Limit(key))
            grid.addWidget(
                label(key + "    " + INFO.get(key, "Coefficient"), 13, LAV, True), i, 0
            )
            last = "—"
            if result and result.names == names and model == result.spec.model:
                last = f"{result.parameters[i - 1]:.6g}"
            grid.addWidget(label(last, 12, MINT), i, 1)
            edit = []
            for j, value in enumerate((rule.initial, rule.low, rule.high), 2):
                box = field("Auto")
                box.setAccessibleName(key + " " + ("initial or fixed value", "minimum", "maximum")[j-2])
                if value is not None:
                    box.setText(repr(value))
                box.setMaximumWidth(106)
                grid.addWidget(box, i, j)
                edit.append(box)
            fix = Check()
            fix.setChecked(rule.fixed)
            fix.setAccessibleName("Fix " + key)
            fix.toggled.connect(self.show_count)
            grid.addWidget(fix, i, 5, Qt.AlignCenter)
            self.entries[key] = (*edit, fix)
        self.show_count()
        layout.addStretch()
        self.status = label("", 12, "#ffb576")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(label("Apply settings, then click Run fit in the sidebar to update results.", 12, SUB))
        clear, self.submit = footer(layout, self.accept, self.reject)
        clear.clicked.connect(self.clear)

    def show_count(self):
        fixed = sum(f.isChecked() for *_, f in self.entries.values())
        self.free_count.setText(parameter_count(len(self.entries), fixed))

    def clear(self):
        for a, b, c, d in self.entries.values():
            for q in (a, b, c):
                q.clear()
            d.setChecked(False)
        self.status.clear()

    def accept(self):
        try:
            rules = []
            for key, (a, b, c, d) in self.entries.items():
                values = [
                    number(w.text()) if w.text().strip() else None for w in (a, b, c)
                ]
                new = Limit(key, *values, d.isChecked())
                new.check()
                if new.initial is not None and (
                    (new.low is not None and new.initial < new.low)
                    or (new.high is not None and new.initial > new.high)
                ):
                    raise ValueError(
                        f"{key} initial value is outside the specified bounds."
                    )
                if new != Limit(key):
                    rules.append(new)
            if sum(a.fixed for a in rules) == len(self.entries):
                raise ValueError("Release at least one parameter.")
        except (ValueError, OverflowError) as exc:
            self.status.setText(str(exc))
            return
        self.rules = tuple(rules)
        super().accept()


class ComparisonDialog(StudioDialog):
    def __init__(self, parent, model, degree, objective, choices):
        super().__init__(parent)
        self.setWindowTitle("Compare models")
        self.resize(595, 367)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(13)
        outer.addWidget(label("Model comparison", 19, TEXT, True))
        outer.addWidget(
            label(
                "Active fit    /    " + model + "    ·    " + objective, 13, LAV, True
            )
        )
        outer.addWidget(line())
        grid = QGridLayout()
        grid.setVerticalSpacing(13)
        outer.addLayout(grid)
        self.checks = {}
        for i, m in enumerate(k for k in MODELS if k != NONE):
            title = m if m != POLY else m + f"  ·  degree {degree}"
            box = Check(title)
            box.setChecked(m == model or m in choices)
            box.setEnabled(m != model)
            if m == POLY and objective == POISSON and degree != 0 and m != model:
                box.setChecked(False)
                box.setEnabled(False)
                box.setToolTip(
                    "Only a constant polynomial is available for Poisson likelihood."
                )
            if m == LORENTZ:
                box.setToolTip(
                    "The same profile as Breit–Wigner + constant, with a different parameterization."
                )
            grid.addWidget(box, i // 2, i % 2)
            self.checks[m] = box
        outer.addStretch()
        note = label(
            "All fits use the same observations and objective. Custom starts, bounds and fixed values apply only to the active fit. The other models use automatic settings.",
            12,
            SUB,
        )
        note.setWordWrap(True)
        outer.addWidget(note)
        clear, self.submit = footer(outer, self.accept, self.reject)
        clear.clicked.connect(self.clear)
        self.active = model

    def clear(self):
        for k, b in self.checks.items():
            if k != self.active:
                b.setChecked(False)

    @property
    def choices(self):
        return tuple(
            k for k, b in self.checks.items() if k != self.active and b.isChecked()
        )
