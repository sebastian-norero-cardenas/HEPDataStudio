# SPDX-License-Identifier: GPL-3.0-only
"""Suite input mapping and the A/B comparison workbench."""

import csv
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QHeaderView,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from . import suite_compare as delta
from . import suite_inputs as inputs
from .appearance import pigment
from .constraint_ui import free, small, wrap
from .style import LAV, MINT, SUB, TEXT, Combo, btn, label, stack, symbol

EMPTY_INDEX = QModelIndex()
PINK = "#ff87a8"
AMBER = "#f8bf72"
BLUE = "#7ecbff"
COLORS = {
    "Enter": MINT,
    "Leave": PINK,
    "Same": SUB,
    "Only A": BLUE,
    "Only B": LAV,
    "Review": AMBER,
    "Pass": MINT,
    "Fail": PINK,
}
ERRORS = (OSError, ValueError, csv.Error, ArithmeticError)


def status(widget, message, error=False):
    widget.setText(str(message).replace("\n", " ")[:260])
    widget.setToolTip(str(message))
    widget.setStyleSheet(
        f"background:transparent;color:{pigment(PINK if error else MINT)}"
    )


def combo():
    c = Combo()
    c.setFixedHeight(32)
    return c


def init(dialog, title, icon, size):
    dialog.setWindowTitle(title + "   ·   HEP Data Studio")
    available = dialog.screen().availableGeometry()
    dialog.resize(
        min(available.width() - 28, size[0]), min(available.height() - 54, size[1])
    )
    col = QVBoxLayout(dialog)
    col.setContentsMargins(18, 16, 18, 16)
    col.setSpacing(10)
    head, row = stack(False, 0, 10)
    row.addWidget(symbol(icon, MINT, 24))
    row.addWidget(label(title, 21, TEXT, True, -0.6))
    col.addWidget(head)
    return col, row


class MapDialog(StudioDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = Path(path)
        self.raw = inputs.read_limited(self.path)
        columns, rows = inputs.header(self.raw)
        self.columns = columns
        self.preview = next(rows, None)
        if not self.preview:
            raise ValueError("Expected at least one dimuon record.")
        col, h = init(self, "Import dimuons", "distribution", (825, 565))
        h.addWidget(free(label(" /   HEP Collider Studio", 13, SUB)), 1)
        col.addWidget(free(label(self.path.name, 14, LAV, True)))
        col.addWidget(
            wrap(
                "Map one row per event. GeV conversions use the selected input units. The original table is preserved in the comparison ZIP."
            )
        )
        card, body = stack(True, 15, 6, "card")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        body.addLayout(grid)
        col.addWidget(card)
        for j, t in enumerate(
            ("OBSERVABLE", "INPUT FIELD", "UNIT", "FIRST RECORD  /  HDS")
        ):
            grid.addWidget(small(t), 0, j)
        grid.setColumnStretch(1, 4)
        grid.setColumnStretch(3, 3)
        self.fields = []
        for i, (name, u) in enumerate(inputs.suggest(columns), 1):
            c, unit = combo(), combo()
            c.addItems(["Choose…", *columns])
            c.setCurrentIndex(columns.index(name) + 1 if name else 0)
            if i in (1, 3):
                unit.addItem(u)
                unit.setEnabled(False)
            else:
                unit.addItems(["Unit…", *inputs.SCALE])
                unit.setCurrentIndex(max(0, unit.findText(u)))
                unit.setMinimumWidth(96)
            v = free(label("", 13, MINT, True))
            for j, w in enumerate(
                (label(inputs.TITLES[i - 1], 13, TEXT, True), c, unit, v)
            ):
                grid.addWidget(w, i, j)
            self.fields.append((c, unit, v))
            c.currentIndexChanged.connect(lambda _, j=i - 1: self.auto(j))
            unit.currentIndexChanged.connect(self.show_values)
        self.weight = combo()
        self.weight.addItems(["One per event", *columns])
        self.weight_mode = combo()
        self.weight_mode.addItems(["Σw", "pb"])
        self.weight_value = free(label("", 13, MINT, True))
        for j, w in enumerate(
            (
                label("Weight", 13, TEXT, True),
                self.weight,
                self.weight_mode,
                self.weight_value,
            )
        ):
            grid.addWidget(w, 6, j)
        self.weight.currentIndexChanged.connect(self.weight_changed)
        self.weight_mode.currentIndexChanged.connect(self.weight_changed)
        self.ack = QCheckBox("Count every row once. No event weights are applied.")
        self.ack.toggled.connect(self.show_values)
        col.addWidget(self.ack)
        self.message = wrap()
        col.addWidget(self.message, 1)
        bar, h = stack(False, 0, 10)
        cancel = btn("Cancel", kind="border")
        cancel.clicked.connect(self.reject)
        self.go = btn(" Import study", "plus", kind="primary", size=35)
        self.go.clicked.connect(self.apply)
        h.addStretch()
        h.addWidget(cancel)
        h.addWidget(self.go)
        col.addWidget(bar)
        self.show_values()

    def auto(self, j):
        c, u, _ = self.fields[j]
        if u.isEnabled():
            u.setCurrentIndex(max(0, u.findText(inputs.declared(c.currentText()))))
        self.show_values()

    def weight_changed(self, *_):
        self.ack.setChecked(False)
        self.show_values()

    def selection(self):
        return [
            (c.currentText() if c.currentIndex() else "", u.currentText())
            for c, u, _ in self.fields
        ] + (
            [
                (
                    self.weight.currentText(),
                    ("sum", "pb")[self.weight_mode.currentIndex()],
                )
            ]
            if self.weight.currentIndex()
            else []
        )

    def show_values(self, *_):
        for c, u, v in self.fields:
            text = "—"
            if c.currentIndex() and (u.currentIndex() or not u.isEnabled()):
                try:
                    value = inputs.convert(
                        self.preview[c.currentIndex() - 1], u.currentText()
                    )
                    text = (
                        value
                        if u.currentText() == "ID"
                        else f"{float(value):.9g}" + (" GeV" if u.isEnabled() else "")
                    )
                except ValueError:
                    text = "Check value"
            v.setText(text)
            v.setToolTip(text)
        try:
            j = self.weight.currentIndex()
            self.weight_mode.setEnabled(bool(j))
            self.ack.setText(
                "Use direct signed weights as supplied. For MG average weights use Weighted events → Import CSV."
                if j
                else "Count every row once. No event weights are applied."
            )
            self.weight_value.setText(self.preview[j - 1] if j else "1")
            cols = self.columns
            inputs.validate_mapping(cols, self.selection())
            if j:
                inputs.convert(self.preview[j - 1], "sum")
            self.go.setEnabled(self.ack.isChecked())
            status(
                self.message,
                "All records will be checked before adding this study."
                if self.ack.isChecked()
                else "Confirm the weight convention.",
            )
        except ValueError as exc:
            status(self.message, exc, True)
            self.go.setEnabled(False)

    def apply(self):
        try:
            self.source = inputs.collider(self.path.name, self.raw, self.selection())
            self.accept()
        except ERRORS as exc:
            status(self.message, exc, True)


class Bar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(7)
        self.data = None

    def paintEvent(self, event):
        if not self.data:
            return
        p = QPainter(self)
        try:
            total = len(self.data.states)
            x = 0
            for n, color in (
                (self.data.passed, MINT),
                (total - self.data.passed - self.data.review, PINK),
                (self.data.review, AMBER),
            ):
                w = self.width() * n / total
                if w > 0:
                    p.fillRect(QRectF(x, 0, max(1, w - 1), 7), QColor(pigment(color)))
                x += w
        finally:
            p.end()


class Changes(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.result = None
        self.visible = []
        self.headers = []

    def filter(self, result, tag, query):
        self.beginResetModel()
        self.result = result
        self.visible = []
        self.headers = []
        if result:
            self.headers = [
                "Change",
                "A",
                "B",
                *(["Run ID", "Contact ID"] if result.mode else ["Event ID"]),
                "Row A",
                "Row B",
                "m A [GeV]",
                "m B [GeV]",
            ]
            for side, view in (("A", result.left), ("B", result.right)):
                self.headers.extend([f"{field} · {side}" for field in view.fields])
            needle = query.casefold().strip()
            self.visible = [
                r
                for r in result.rows
                if (tag == "All" or r[0] == tag)
                and (not needle or needle in str(r[3]).casefold())
            ]
        self.endResetModel()

    def rowCount(self, parent=EMPTY_INDEX):
        return 0 if parent.isValid() else len(self.visible)

    def columnCount(self, parent=EMPTY_INDEX):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role):
        if not index.isValid() or role not in (
            Qt.DisplayRole,
            Qt.ForegroundRole,
            Qt.ToolTipRole,
        ):
            return
        r = self.result
        change, a, b, key, i, j = self.visible[index.row()]
        col = index.column()
        cells = [
            change,
            a,
            b,
            *(key if r.mode else [key]),
            str(i + 1) if i is not None else "",
            str(j + 1) if j is not None else "",
        ]
        left, right = r.left.details(i), r.right.details(j)
        cells.extend([left[0], right[0], *left[1:], *right[1:]])
        text = cells[col]
        if role == Qt.ForegroundRole:
            if col < 3 or col >= 8 + r.mode:
                return QColor(pigment(COLORS.get(text, TEXT)))
            return
        if role == Qt.ToolTipRole:
            return text
        if col in (3, 4) and r.mode and len(text) > 18:
            return text[:8] + "…" + text[-6:]
        if col >= 6 + r.mode and len(text) > 11:
            try:
                return f"{float(text):.7g}"
            except ValueError:
                pass
        return text or "—"


class CompareDialog(StudioDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.owner = parent
        m = parent.mode
        self.pool = list(parent.library[m])
        self.result = None
        self.target = None
        col, h = init(self, "Compare studies", "match", (1160, 748))
        h.addWidget(
            free(
                label(
                    " /   HDMS   ·   SI limits" if m else " /   HCS   ·   Dimuons",
                    13,
                    SUB,
                )
            ),
            1,
        )
        self.weights = btn(
            " Weights", "statistics", "Compare weighted yields and covariance", "action"
        )
        self.weights.setVisible(not m)
        self.weights.clicked.connect(self.show_weights)
        h.addWidget(self.weights)
        self.reload = btn(" Open ZIP", "results", kind="border")
        self.reload.clicked.connect(self.load)
        h.addWidget(self.reload)
        row, h = stack(False, 0, 10)
        col.addWidget(row)
        self.pickers = []
        for i, title in enumerate(("A    /    BASELINE", "B    /    VARIANT")):
            box, c = stack(True, (13, 10, 13, 12), 7, "card")
            line, t = stack(False, 0, 8)
            t.addWidget(label(title, 12, (BLUE, LAV)[i], True))
            info = free(label("", 12, TEXT, True))
            info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.addWidget(info, 1)
            c.addWidget(line)
            a, b = combo(), combo()
            c.addWidget(a)
            c.addWidget(b)
            bar = Bar()
            c.addWidget(bar)
            h.addWidget(box, 1)
            self.pickers.append((a, b, info, bar))
            a.activated.connect(lambda _, idx=i: self.change_source(idx))
            b.activated.connect(self.compute)
        self.confirm = QCheckBox(
            "Both tables use the same event numbering for the same physical events."
        )
        self.confirm.toggled.connect(self.compute)
        col.addWidget(self.confirm)
        self.filters = QButtonGroup(self)
        tags, h = stack(False, 0, 6)
        for i, tag in enumerate(("All", *delta.KINDS)):
            button = btn(tag, kind="tiny", size=38)
            button.setCheckable(True)
            self.filters.addButton(button, i)
            h.addWidget(button, 1)
        self.filters.idClicked.connect(self.show_rows)
        col.addWidget(tags)
        row, h = stack(False, 0, 9)
        self.stats = free(label("", 13, SUB))
        h.addWidget(self.stats, 1)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find run or contact ID" if m else "Find event ID")
        self.find.setClearButtonEnabled(True)
        self.find.setFixedSize(210, 31)
        self.find.textChanged.connect(self.show_rows)
        h.addWidget(self.find)
        col.addWidget(row)
        self.model = Changes(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(31)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setHorizontalScrollMode(QTableView.ScrollPerPixel)
        col.addWidget(self.table, 1)
        self.detail = free(label("", 12, LAV))
        col.addWidget(self.detail)
        self.table.selectionModel().currentRowChanged.connect(self.inspect)
        bottom, h = stack(False, 0, 8)
        self.message = wrap()
        h.addWidget(self.message, 1)
        close = btn("Close", kind="border")
        close.clicked.connect(self.reject)
        self.save = btn(
            " Save ZIP",
            "save",
            "Save all rows, hypotheses and original inputs",
            "border",
            35,
        )
        self.save.clicked.connect(self.export)
        self.apply = btn(
            " Use B", "right", "Show the variant in Suite studies", "primary", 35
        )
        self.apply.clicked.connect(self.use)
        for b in (close, self.save, self.apply):
            h.addWidget(b)
        col.addWidget(bottom)
        idx = parent.active[m]
        src = self.pool[idx]
        current = parent.settings[m][idx]
        alt = ("ABC"[: len(src.names)][1:] or src.default) if m else 30
        self.choose(
            idx, src.default, idx, current if current != src.default else alt, False
        )

    def show_weights(self):
        from .weight_ui import launch

        launch(self, self.result, self.message)

    def choose(self, idx, k, other, v, agree):
        for j, (i, setting) in enumerate(((idx, k), (other, v))):
            a, b, *_ = self.pickers[j]
            a.clear()
            a.addItems([self.owner.display(src, h) for h, src in enumerate(self.pool)])
            a.setCurrentIndex(i)
            self.populate(j)
            b.setCurrentIndex(b.findData(setting))
        self.confirm.blockSignals(True)
        self.confirm.setChecked(agree)
        self.confirm.blockSignals(False)
        self.compute()

    def populate(self, j):
        a, b, *_ = self.pickers[j]
        b.clear()
        for k, text in delta.choices(self.pool[a.currentIndex()]):
            b.addItem(text, k)

    def change_source(self, j):
        self.populate(j)
        self.confirm.blockSignals(True)
        self.confirm.setChecked(False)
        self.confirm.blockSignals(False)
        self.compute()

    def compute(self, *_):
        a, b = [
            (self.pool[x.currentIndex()], y.currentData()) for x, y, *_ in self.pickers
        ]
        self.confirm.setVisible(delta.requires_confirmation(a[0], b[0]))
        self.result = None
        try:
            self.result = delta.Comparison(*a, *b, self.confirm.isChecked())
            r = self.result
            status(
                self.message,
                (
                    "No shared IDs. Only source membership can be compared."
                    if not r.matched
                    else "Review includes any matched pair with an unresolved verdict."
                    if r.mode
                    else "Entries and exits count only matched events."
                ),
            )
        except ERRORS as exc:
            status(self.message, exc, True)
        r = self.result
        for j, (_, _, info, bar) in enumerate(self.pickers):
            d = (r.left, r.right)[j] if r else None
            bar.data = d
            bar.update()
            info.setText(
                f"{d.passed:,} pass   ·   {len(d.states) - d.passed - d.review:,} fail"
                + (f"   ·   {d.review:,} review" if r.mode else "")
                if d
                else ""
            )
        self.weights.setEnabled(bool(r))
        self.save.setEnabled(bool(r))
        self.apply.setEnabled(bool(r))
        for i, tag in enumerate(("All", *delta.KINDS)):
            btn_ = self.filters.button(i)
            n = (r.counts[tag] if i else len(r.rows)) if r else 0
            btn_.setText(f"{tag}   {n:,}")
            btn_.setEnabled(bool(n))
            btn_.setStyleSheet(
                "padding:0 1px"
                + (";color:" + pigment(COLORS.get(tag, TEXT)) if n else "")
            )
        choice = next(
            (j for j in (1, 2, 4, 5, 0) if self.filters.button(j).isEnabled()), 0
        )
        self.filters.button(choice).setChecked(True)
        self.find.clear()
        self.show_rows()
        for j in range(self.model.columnCount()):
            widths = (
                [104, 78, 78, 154, 154] if self.owner.mode else [104, 78, 78, 133]
            ) + [85, 85, 121, 121]
            self.table.setColumnWidth(j, widths[j] if j < len(widths) else 165)
        self.table.horizontalScrollBar().setValue(0)

    def show_rows(self, *_):
        r = self.result
        self.detail.clear()
        tag = ("All", *delta.KINDS)[self.filters.checkedId()]
        self.model.filter(r, tag, self.find.text())
        self.stats.setText(
            f"{r.matched:,} matched   /   {len(self.model.visible):,} shown    ·    {tag}"
            if r
            else "Pairing pending"
        )
        if self.model.visible:
            self.table.selectRow(0)
            self.table.scrollToTop()

    def inspect(self, index, *_):
        if not index.isValid() or not self.result:
            return
        _, _, _, key, i, j = self.model.visible[index.row()]
        text = "    /    ".join(key) if self.result.mode else f"Event {key}"
        if not self.result.mode:
            for side, d, n in (("A", self.result.left, i), ("B", self.result.right, j)):
                if n is not None:
                    text += (
                        f"     ·     {side}   min pT  {float(d.values[0][n]):.6g} GeV"
                    )
        self.detail.setText(text)
        self.detail.setToolTip(text)

    def use(self):
        self.target = self.result.right
        current = self.table.currentIndex()
        self.target_index = None
        if current.isValid():
            i = self.model.visible[current.row()][5]
            if i is not None:
                if self.result.mode:
                    self.target_index = i
                else:
                    mass = float(self.target.mass[i])
                    if 66 < mass < 116:
                        self.target_index = int(mass) - 66
        self.accept()

    def export(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Save all comparison records", "HDS-Comparison.zip", "ZIP (*.zip)"
        )
        if not name:
            return
        try:
            self.result.save(name)
            status(self.message, "Saved all rows and both original inputs.")
        except ERRORS as exc:
            status(self.message, exc, True)

    def load(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Reopen comparison", "", "ZIP (*.zip)"
        )
        if not name:
            return
        try:
            r = delta.reopen(name)
            if r.mode != self.owner.mode:
                raise ValueError("Switch to the corresponding Suite channel first.")
            indices = []
            for source in (r.left.source, r.right.source):
                j = self.owner.index_for(self.pool, source)
                if j == len(self.pool):
                    self.pool.append(source)
                indices.append(j)
            self.choose(
                indices[0], r.left.setting, indices[1], r.right.setting, r.confirmed
            )
            status(self.message, "Replay verified. All saved rows match.")
        except ERRORS as exc:
            status(self.message, exc, True)
