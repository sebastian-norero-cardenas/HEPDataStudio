# SPDX-License-Identifier: GPL-3.0-only
"""Interactive draft, applied columns, paired preview and per-row diagnostics."""

from dataclasses import replace

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QTableView,
    QWidget,
)

from .center import Mark, Title
from .expressions import REASONS, Formula, derive, reference
from .inspector import Inspector
from .navigation import ink
from .observable_plot import fmt, plot
from .observable_editor import FormulaEditor, templates
from .spectrum import default_spec
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    font,
    icon,
    label,
    stack,
    symbol,
)

GOLD = "#ffc583"
WARN = "#ff9cae"


def flexible(widget):
    widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return widget


def edit(placeholder, n):
    w = QLineEdit()
    w.setFixedHeight(35)
    w.setMaxLength(n)
    w.setPlaceholderText(placeholder)
    w.setAccessibleName(placeholder)
    w.setMinimumWidth(0)
    return w


class FormulaCard(QWidget):
    def __init__(self, f, active):
        super().__init__()
        self.f = f
        self.active = active
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setToolTip(f"{f.label} = {f.expression}")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.active:
            p.setBrush(QColor(ink("#2a2643", "#efeafa")))
            p.setPen(QColor(ink("#514573", "#cabbea")))
            p.drawRoundedRect(1, 2, self.width() - 3, self.height() - 5, 8, 8)
        p.setPen(QColor(ink(LAV, "#5942a8") if self.active else ink(SUB, "#526681")))
        p.setFont(font(15, True))
        p.drawText(10, 23, "ƒ")
        for value, y, sz, clr in (
            (self.f.label, 22, 13, ink(TEXT, "#182842")),
            (self.f.expression, 41, 11, ink(SUB, "#526681")),
        ):
            p.setFont(font(sz, y == 22))
            p.setPen(QColor(clr))
            p.drawText(
                30,
                y,
                p.fontMetrics().elidedText(value, Qt.ElideMiddle, self.width() - 40),
            )
        p.end()


ROOT_INDEX = QModelIndex()


class Values(QAbstractTableModel):
    def __init__(self, parent, study, mode):
        super().__init__(parent)
        self.src = study.src
        self.key = study.active_formula
        self.result = self.src.results[self.key]
        self.cols = [*self.result.inputs, self.key]
        self.head = ["Row", *self.cols, "Calculation"]
        self.ids = (
            study.ids
            if mode == 1
            else np.flatnonzero(self.result.status)
            if mode == 2
            else np.arange(self.src.size)
        )
        self.pick = np.zeros(self.src.size, dtype=bool)
        self.pick[study.ids] = True

    def rowCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.ids)

    def columnCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.head)

    def headerData(self, i, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.head[i]

    def data(self, i, role=Qt.DisplayRole):
        if not i.isValid():
            return
        row = int(self.ids[i.row()])
        c = i.column()
        reason = self.result.status[row]
        if role == Qt.ForegroundRole:
            if c == 0:
                return QColor(ink(MINT, "#006e61") if self.pick[row] else ink(MUTE, "#53627c"))
            if c == len(self.head) - 1:
                return QColor(ink(GOLD, "#884b08") if reason else ink(SUB, "#526681"))
            if c == len(self.head) - 2:
                return QColor(ink(GOLD, "#884b08") if reason else ink(LAV, "#5942a8"))
        if role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return
        if c == 0:
            return str(row + 1)
        if c == len(self.head) - 1:
            return REASONS[reason]
        key = self.cols[c - 1]
        text = self.src.raw.item(row, key)
        if key in self.src.integers and role == Qt.DisplayRole:
            return text or "—"
        if role == Qt.ToolTipRole:
            from html import escape

            return escape(text or "Blank")
        return (
            fmt(self.src.numeric.item(row, key))
            if text and self.src.numeric.item(row, key) is not None
            else "—"
        )


class Observables(QWidget):
    changed = Signal()
    locate = Signal(int)
    use = Signal(int)
    feedback = Signal(str)

    def __init__(self, menu):
        super().__init__()
        self.study = None
        self.draft = None
        self.active = None
        self.busy = False
        self.traces = list
        self.artist = None
        self.data = None
        self.focus = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        self.sizing = QTimer(self)
        self.sizing.setSingleShot(True)
        self.sizing.timeout.connect(self.draw)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.side = Inspector(6, (16, 14, 16, 12), 10)
        l = self.side.form
        root.addWidget(self.side)
        self.side.set_panel_width(270)
        w, h = stack(False, 0, 3)
        h.addWidget(label("STUDY", 11, MUTE, True, 1.2))
        h.addStretch()
        examples = btn(" Examples", "library", "Open example", size=27, isize=15)
        from .discovery import bind_examples
        bind_examples(examples, menu)
        h.addWidget(examples)
        self.open = btn(
            "", "folder", "Open project   ·   Ctrl+Shift+O", size=26, isize=15
        )
        self.save = btn("", "save", "Save project   ·   Ctrl+S", size=26, isize=15)
        h.addWidget(self.open)
        h.addWidget(self.save)
        l.addWidget(w)
        w, h = stack(False, 0, 4)
        self.sources = Combo()
        h.addWidget(self.sources, 1)
        self.close_btn = btn("", "close", "Close study", size=26, isize=15)
        h.addWidget(self.close_btn)
        l.addWidget(w)
        l.addSpacing(3)
        w, h = stack(False, 0, 7)
        h.addWidget(symbol("fx", LAV, 17))
        self.ncols = label("Observables", 14, TEXT, True)
        h.addWidget(self.ncols)
        h.addStretch()
        self.new = btn(" New", "plus", "Create a derived column", "action", 29, 15)
        self.builder = FormulaEditor(self)
        self.new.clicked.connect(lambda: self.builder.start(fresh=True))
        h.addWidget(self.new)
        l.addWidget(w)
        self.cards = QListWidget()
        self.cards.setMinimumHeight(64)
        self.cards.setStyleSheet(
            "QListWidget{border:0;background:transparent} QListWidget::item{border-radius:7px;height:54px} QListWidget::item:hover{background:#20263a}"
        )
        self.cards.setSelectionMode(QAbstractItemView.NoSelection)
        self.cards.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cards.itemClicked.connect(lambda item: self.switch(item.data(Qt.UserRole)))
        self.cards.itemActivated.connect(
            lambda item: self.switch(item.data(Qt.UserRole))
        )
        l.addWidget(self.cards, 4)
        self.details, info = stack(True, 0, 9)
        self.explanation = label("", 12, SUB)
        self.explanation.setWordWrap(True)
        self.explanation.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.explanation.setMinimumWidth(0)
        self.explanation.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        info.addWidget(self.explanation)
        self.details_note = label("", 12, MINT)
        self.details_note.setWordWrap(True)
        self.details_note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        info.addWidget(self.details_note)
        row, bar = stack(False, 0, 5)
        self.edit_button = btn("Edit", kind="action")
        self.edit_button.clicked.connect(lambda: self.builder.start())
        bar.addWidget(self.edit_button, 1)
        self.duplicate = btn("Duplicate", kind="border")
        self.duplicate.clicked.connect(lambda: self.builder.start(fresh=True, duplicate=True))
        bar.addWidget(self.duplicate, 1)
        self.remove = btn("", "trash", "Remove an unused observable", size=30, isize=16)
        self.remove.clicked.connect(self.delete)
        bar.addWidget(self.remove)
        info.addWidget(row)
        self.hist_action = btn(" Open histogram", "hist", "Plot the applied observable", "border", 34)
        self.hist_action.clicked.connect(lambda: self.send(3))
        info.addWidget(self.hist_action)
        self.summary_box, v = stack(True, (12, 12, 12, 12), 8, "card")
        v.addWidget(label("SELECTED VALUES", 11, MUTE, True, 1.1))
        self.stats_values = []
        for title in ("Finite", "Minimum", "Mean", "Maximum"):
            row, h = stack(False, 0, 4)
            value = flexible(label("", 12, TEXT, True))
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.stats_values.append(value)
            h.addWidget(label(title, 12, SUB))
            h.addWidget(value, 1)
            v.addWidget(row)
        info.addWidget(self.summary_box)
        l.addWidget(self.details)
        self.empty_hint = label("Create a column from source fields or existing observables.", 12, SUB)
        self.empty_hint.setWordWrap(True)
        l.addWidget(self.empty_hint)
        l.addStretch(1)
        l = self.builder.fields
        w, h = stack(False, 0, 6)
        h.addWidget(symbol("columns", LAV, 16))
        h.addWidget(label("Insert column", 14, TEXT, True))
        h.addStretch()
        self.num = label("", 12, SUB)
        h.addWidget(self.num)
        l.addWidget(w)
        self.search = edit("Find numeric fields…", 150)
        self.search.textChanged.connect(self.fields)
        l.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMinimumHeight(42)
        self.list.setStyleSheet(
            "QListWidget{border:0;background:transparent} QListWidget::item{height:29px;padding-left:7px;color:#c4cde0} QListWidget::item:hover{background:#222b3a} QListWidget::item:selected{background:#282b43}"
        )
        self.list.itemClicked.connect(
            lambda i: self.insert(reference(i.data(Qt.UserRole)))
        )
        l.addWidget(self.list, 5)
        self.foot = label("Click a field to insert at cursor", 11, MUTE)
        l.addWidget(self.foot)
        main, self.body = stack(True, (20, 15, 20, 0), 12)
        root.insertWidget(0, main, 1)
        self.heading()
        self.editor()
        self.builder.complete()
        self.introduction()
        self.chart()
        self.inspector()

    def heading(self):
        w, h = stack(False, 0, 9)
        h.addWidget(Mark(6))
        self.heading_label = flexible(Title())
        h.addWidget(self.heading_label, 1)
        self.filter = btn(
            " Filter", "filter", "Edit filters   ·   Ctrl+L", "action", 32, 16
        )
        self.filter.setMinimumWidth(99)
        self.filter.setMaximumWidth(185)
        h.addWidget(self.filter)
        self.access = btn(
            " Use in…",
            "arrow",
            "Open this observable in another view",
            "border",
            32,
            16,
        )
        m = QMenu(self.access)
        self.actions = {}
        for text, pic, k in (
            ("Scans", "matrix", 5),
            ("Scatter", "scatter", 0),
            ("Histogram", "hist", 3),
            ("Table", "table", 1),
        ):
            a = m.addAction(icon(pic, LAV), text)
            a.triggered.connect(lambda _=False, i=k: self.send(i))
            self.actions[k] = a
        self.access.setMenu(m)
        h.addWidget(self.access)
        self.body.addWidget(w)

    def editor(self):
        w, self.top = stack(True, (16, 12, 16, 10), 8, "card")
        self.builder.work.addWidget(w)
        box, h = stack(False, 0, 8)
        h.addWidget(label("Column", 12, SUB))
        self.name = edit("Name", 41)
        h.addWidget(self.name, 3)
        h.addSpacing(4)
        h.addWidget(label("Unit", 12, SUB))
        self.unit = edit("Optional", 21)
        self.unit.setToolTip(
            "Display label only. Check the dimensions of your expression."
        )
        self.unit.setMaximumWidth(114)
        h.addWidget(self.unit, 1)
        self.msg = label("", 12, MINT)
        self.msg.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.reset = btn("", "reset", "Discard draft", size=28, isize=15)
        self.reset.clicked.connect(self.revert)
        h.addWidget(self.reset)
        self.top.addWidget(box)
        box, h = stack(False, 0, 8)
        border, eq = stack(False, (12, 0, 5, 0), 9, "tool")
        eq.addWidget(label("ƒ(x)", 18, LAV, True))
        eq.addWidget(label("=", 17, MUTE))
        self.expr = edit("Enter an expression, e.g. sqrt(px^2 + py^2)", 513)
        self.expr.setFixedHeight(42)
        self.expr.setStyleSheet(
            "background:transparent;border:0;padding:0;color:#85efde"
        )
        mono = QFont("DejaVu Sans Mono")
        mono.setPixelSize(16)
        self.expr.setFont(mono)
        eq.addWidget(self.expr, 1)
        self.func = btn(
            " Functions", "down", "Insert a function or operator", "quiet", 30, 14
        )
        fm = QMenu(self.func)
        for title, names in (
            ("Algebra", ("sqrt", "abs", "min", "max", "hypot")),
            ("Logarithms and exponential", ("ln", "log10", "exp")),
            (
                "Angles in radians",
                (
                    "sin",
                    "cos",
                    "tan",
                    "asin",
                    "acos",
                    "atan",
                    "atan2",
                    "sinh",
                    "cosh",
                    "tanh",
                ),
            ),
        ):
            if fm.actions():
                fm.addSeparator()
            fm.addSection(title)
            for key in names:
                args = (
                    "y, x"
                    if key == "atan2"
                    else "a, b"
                    if key in ("min", "max", "hypot")
                    else "x"
                )
                fm.addAction(f"{key}({args})").triggered.connect(
                    lambda _=False, k=key: self.insert(k, True)
                )
        self.func.setMenu(fm)
        eq.addWidget(self.func)
        h.addWidget(border, 1)
        self.apply = btn(
            " Apply", "check", "Commit this column   ·   Enter", "primary", 42
        )
        self.apply.clicked.connect(self.commit)
        self.top.addWidget(box)
        self.note = flexible(label("", 12, SUB))
        for item in [self.name, self.unit, self.expr]:
            item.textChanged.connect(self.modified)
            item.returnPressed.connect(self.commit)

    def introduction(self):
        self.intro, v = stack(True, 22, 13, "card")
        v.addStretch(2)
        v.addWidget(symbol("fx", MINT, 38), 0, Qt.AlignCenter)
        v.addWidget(label("Build your first observable", 22, TEXT, True), 0, Qt.AlignCenter)
        hint = label("Combine numeric columns and preview each result before adding it to the study.", 13, SUB)
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        v.addWidget(hint)
        self.create = btn(" New observable", "plus", "Create a derived column", "primary", 37)
        self.create.clicked.connect(self.new.click)
        self.create.setMinimumWidth(181)
        v.addWidget(self.create, 0, Qt.AlignCenter)
        v.addSpacing(9)
        self.matching = label("FORMULAS FOR THIS STUDY", 11, MUTE, True, 1.2)
        v.addWidget(self.matching, 0, Qt.AlignCenter)
        self.suggestions = []
        for _ in range(3):
            b = btn("Template", "fx", kind="border", size=37, color=MINT)
            b.setFixedWidth(295)
            b.clicked[bool].connect(lambda _, item=b: self.builder.start(fresh=True, recipe=item.recipe))
            self.suggestions.append(b)
            v.addWidget(b, 0, Qt.AlignCenter)
        v.addStretch(3)
        self.body.addWidget(self.intro, 1)

    def summary(self):
        active = bool(self.active or self.dirty())
        self.intro.setVisible(not active)
        self.chart_card.setVisible(active)
        self.rows_card.setVisible(active)
        self.empty_hint.setVisible(not active)
        self.details.setVisible(active)
        self.new.setEnabled(not self.dirty())
        self.new.setToolTip("Resume the current draft before creating a new column."
                            if self.dirty() else "Create a derived column")
        if not active:
            items = templates(self.study.src.numeric.columns)
            self.matching.setVisible(bool(items))
            for i, button in enumerate(self.suggestions):
                button.setVisible(i < len(items))
                if i < len(items):
                    button.recipe = items[i]
                    button.setText("  " + items[i][0])
                    button.setToolTip(items[i][3])
            return
        self.summary_box.setVisible(self.draft is not None)
        if self.draft is not None:
            values = self.draft.src.values(self.draft.active_formula)[self.draft.ids]
            values = values[np.isfinite(values)]
            metrics = [f"{len(values):,}"]
            if len(values):
                metrics.extend((fmt(values.min()), fmt(np.mean(values, dtype=np.longdouble)), fmt(values.max())))
            else:
                metrics.extend(["—"] * 3)
            for field, text in zip(self.stats_values, metrics):
                field.setText(text)
        f = self.input()
        self.edit_button.setText("Resume draft" if self.dirty() else "Edit")
        self.duplicate.setVisible(not self.dirty())
        self.remove.setVisible(not self.dirty())
        self.hist_action.setEnabled(self.access.isEnabled())
        self.explanation.setText(f"{f.label or 'Draft'}   =   {f.expression}")
        self.explanation.setToolTip(self.explanation.text())

    def chart(self):
        card, v = stack(True, (14, 10, 14, 8), 3, "card")
        w, h = stack(False, 0, 8)
        self.plotname = flexible(label("Preview", 15, TEXT, True))
        h.addWidget(self.plotname, 1)
        self.log = btn("Log Y", None, "Only show positive Y values", "tiny", 30)
        self.log.setCheckable(True)
        h.addWidget(self.log)
        h.addWidget(label("against", 12, SUB))
        self.axis = Combo()
        self.ref = Combo()
        for combo in (self.axis, self.ref):
            combo.setFixedHeight(31)
            combo.setFixedWidth(162)
            h.addWidget(combo)
            if combo is self.axis:
                self.compare_label = label("Compare", 12, GOLD)
                h.addWidget(self.compare_label)
            combo.currentIndexChanged.connect(self.scale)
        self.ref.setToolTip("Optional reference. Choose the same units as the result.")
        self.log.toggled.connect(self.scale)
        v.addWidget(w)
        self.fig = Figure(figsize=(7, 2.7), dpi=100, facecolor="#111520")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.setMinimumHeight(85)
        self.canvas.mpl_connect("button_press_event", self.plot_click)
        v.addWidget(self.canvas, 1)
        v.addWidget(self.canvas.bar)
        w, h = stack(False, 0, 14)
        self.other = label("●   Other rows", 11, LAV)
        self.sel = label("●   Selected", 11, MINT)
        self.reference = label("○   Reference", 11, GOLD)
        self.pairs = flexible(label("", 11, SUB))
        self.pairs.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for t in (self.other, self.sel, self.reference):
            h.addWidget(t)
        h.addWidget(self.pairs, 1)
        v.addWidget(w)
        self.chart_card = card
        self.body.addWidget(card, 5)

    def inspector(self):
        card, v = stack(True, (13, 8, 13, 6), 5, "card")
        w, h = stack(False, 0, 6)
        h.addWidget(symbol("table", LAV, 16))
        h.addWidget(label("Row inspector", 14, TEXT, True))
        self.rownote = flexible(label("", 12, SUB))
        h.addWidget(self.rownote, 1)
        self.modes = []
        for i, text in enumerate(("All", "Selected", "Issues")):
            m = btn(text, None, text + " rows", "quiet", 28)
            m.setCheckable(True)
            m.clicked.connect(lambda _=False, j=i: self.mode(j))
            h.addWidget(m)
            self.modes.append(m)
        self.modes[1].setChecked(True)
        v.addWidget(w)
        self.table = QTableView()
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.horizontalHeader().setMinimumSectionSize(103)
        self.table.horizontalHeader().setDefaultAlignment(
            Qt.AlignLeft | Qt.AlignVCenter
        )
        self.table.horizontalHeader().setFixedHeight(26)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setMinimumHeight(52)
        self.table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.clicked.connect(self.row_click)
        self.table.doubleClicked.connect(self.jump)
        v.addWidget(self.table, 1)
        self.rows_card = card
        self.body.addWidget(card, 3)
        self.which = 1

    def resizeEvent(self, event):
        slim = self.width() < 1160
        small = self.height() < 620
        self.side.set_panel_width(239 if slim else 270)
        self.foot.setVisible(not small)
        mono = self.expr.font()
        mono.setPixelSize(14 if slim else 16)
        self.expr.setFont(mono)
        self.heading_label.setFont(font(17 if slim else 21, True, -0.6))
        self.body.setSpacing(7 if small else 12)
        self.body.setContentsMargins(
            11 if slim else 20, 7 if small else 15, 11 if slim else 20, 0
        )
        self.top.setContentsMargins(
            10 if slim else 16,
            6 if small else 12,
            10 if slim else 16,
            6 if small else 10,
        )
        self.top.setSpacing(4 if small else 8)
        self.axis.setFixedWidth(125 if slim else 162)
        self.ref.setFixedWidth(125 if slim else 162)
        self.sizing.start(95)
        self.reveal()
        super().resizeEvent(event)

    def fields(self):
        if self.study is None:
            return
        self.list.clear()
        fields = self.study.src.numeric.columns
        key = self.search.text().casefold()
        for name in fields:
            if key not in name.casefold() or self.active == name:
                continue
            derived = name in self.study.src.results
            item = QListWidgetItem(
                icon("fx" if derived else "plus", LAV if derived else MUTE, 14), name
            )
            item.setData(Qt.UserRole, name)
            item.setToolTip(reference(name))
            self.list.addItem(item)
        self.num.setText(str(self.list.count()))

    def insert(self, name, fn=False):
        if fn:
            a = self.expr.selectedText()
            extra = ", " if name in ("min", "max", "hypot", "atan2") else ""
            self.expr.insert(f"{name}({a}{extra})")
            self.expr.cursorBackward(False, 1)
        else:
            self.expr.insert(name)
        self.expr.setFocus()

    def show_study(self, s, choices, i):
        self.busy = True
        self.timer.stop()
        same_study = self.study is s
        self.study = s
        self.focus = s.focus
        self.sources.blockSignals(True)
        self.sources.clear()
        self.sources.addItems(choices)
        self.sources.setCurrentIndex(i)
        self.sources.blockSignals(False)
        self.close_btn.setEnabled(len(choices) > 1)
        title = s.src.path.stem + "   /   Observables"
        self.heading_label.setText(title)
        self.heading_label.setToolTip(title)
        self.filter.setText(f" {len(s.ids):,} / {s.src.size:,} rows")
        self.filter.setToolTip(
            "Change selection   ·   Ctrl+L\n"
            + ("\n".join(f"{c.name} {c.op} {c.text}" for c in s.cuts) or "All rows")
        )
        self.axis.clear()
        self.ref.clear()
        self.axis.addItem("Source row", None)
        self.ref.addItem("None", None)
        for name in s.src.numeric.columns:
            self.axis.addItem(name, name)
            self.ref.addItem(name, name)
        self.axis.setCurrentIndex(max(0, self.axis.findData(s.preview_axis)))
        self.ref.setCurrentIndex(max(0, self.ref.findData(s.preview_ref)))
        self.log.setChecked(s.preview_log)
        if not same_study:
            self.search.clear()
        self.busy = False
        if not s.active_formula and s.formula_draft is None and s.src.formulas:
            s.active_formula = s.src.formulas[-1].name
        self.switch(s.active_formula, True)

    def switch(self, name, loading=False):
        s = self.study
        if not loading:
            if self.active == name and name is not None:
                return
            if (
                self.dirty()
                and QMessageBox.question(
                    self, "Discard draft", "Discard the pending formula changes?"
                )
                != QMessageBox.Yes
            ):
                return
            s.formula_draft = None
            s.preview_ref = None
            s.preview_log = False
            self.busy = True
            self.log.setChecked(False)
            self.ref.setCurrentIndex(0)
            self.busy = False
        self.busy = True
        self.active = s.active_formula = name
        self.cards.clear()
        self.cards.setVisible(bool(s.src.formulas))
        self.ncols.setText(f"Observables   {len(s.src.formulas)}")
        self.saved = Formula("", "", "")
        for f in s.src.formulas:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, f.name)
            item.setToolTip(f"{f.name} = {f.expression}")
            self.cards.addItem(item)
            self.cards.setItemWidget(item, FormulaCard(f, f.name == name))
            if f.name == name:
                self.saved = f
                self.cards.scrollToItem(item)
                QTimer.singleShot(0, self, self.reveal)
        self.name.setReadOnly(name is not None)
        self.name.setToolTip(
            "Use New to create a different name." if name else "New column name"
        )
        self.fields()
        self.fill(s.formula_draft or self.saved)
        if name is None and not loading:
            self.name.setFocus()

    def reveal(self):
        for i in range(self.cards.count()):
            item = self.cards.item(i)
            if item.data(Qt.UserRole) == self.active:
                self.cards.scrollToItem(item)
                return

    def fill(self, f):
        self.timer.stop()
        self.busy = True
        self.name.setText(f.name)
        self.unit.setText(f.unit)
        self.expr.setText(f.expression)
        self.expr.setCursorPosition(len(f.expression))
        self.busy = False
        self.preview()

    def input(self):
        return Formula(
            self.name.text().strip(), self.expr.text().strip(), self.unit.text().strip()
        )

    def dirty(self):
        return self.study is not None and self.input() != self.saved

    def revert(self):
        self.study.formula_draft = None
        self.fill(self.saved)

    def modified(self):
        if self.busy or not self.study:
            return
        self.study.formula_draft = self.input() if self.dirty() else None
        self.builder.keep.setEnabled(self.dirty())
        self.apply.setEnabled(False)
        self.reset.setEnabled(self.dirty())
        self.remove.setEnabled(False)
        self.access.setEnabled(False)
        self.timer.start(210)

    def scale(self):
        if self.busy or self.study is None:
            return
        self.study.preview_log = self.log.isChecked()
        self.study.preview_axis = self.axis.currentData()
        self.study.preview_ref = self.ref.currentData()
        self.preview()

    def tell(self, text, color=SUB):
        self.details_note.setText(text)
        self.details_note.setStyleSheet("color:" + color)
        self.note.setText(text)
        self.note.setToolTip(text)
        self.note.setStyleSheet("color:" + color)

    def preview(self):
        self.timer.stop()
        s = self.study
        if s is None or self.busy:
            return
        f = self.input()
        dirty = self.dirty()
        self.reset.setEnabled(dirty)
        self.remove.setEnabled(not dirty and self.active is not None)
        self.apply.setEnabled(False)
        self.access.setEnabled(not dirty and bool(self.active))
        self.actions[5].setEnabled(s.src.numeric.width >= 2)
        self.msg.setText(
            "Draft" if dirty else "Applied" if self.active else "New observable"
        )
        self.msg.setStyleSheet("color:" + (GOLD if dirty else MINT))
        self.draft = None
        try:
            if dirty:
                fs = [
                    f if item.name == self.active else item for item in s.src.formulas
                ]
                if self.active is None:
                    fs.append(f)
                src = derive(s.src, fs)
                for series in self.traces():
                    if (
                        series.study is s
                        and series.group in src.results
                        and not src.raw[series.group].equals(s.src.raw[series.group])
                    ):
                        raise ValueError(
                            "This changes an active Curves grouping. Remove those series before editing."
                        )
            else:
                src = s.src
            if dirty or self.active:
                candidate = replace(s, src=src, active_formula=f.name)
                candidate.x, candidate.y, candidate.color = s.x, s.y, s.color
                candidate.refresh()
                self.draft = candidate
                res = src.results[f.name]
                valid = int((res.status == 0).sum())
                self.apply.setEnabled(dirty)
                details = "   ·   ".join(
                    f"{v:,} {k.lower()}" for k, v in list(res.stats().items())[1:] if v
                )
                count = f"{valid:,} valid" + ("   ·   " + details if details else "")
                changed = (
                    f"   ·   {len(candidate.ids):,} selected after Apply"
                    if dirty
                    else ""
                )
                self.tell(
                    count + changed + "   ·   Inputs   " + ", ".join(res.inputs), SUB
                )
                self.plotname.setText(candidate.label(f.name))
                self.plotname.setToolTip(candidate.label(f.name))
            else:
                self.tell("Choose a column or a template. Use operators, parentheses and functions.")
        except (ValueError, ArithmeticError) as exc:
            self.tell(str(exc), WARN)
            self.msg.setText("Check formula")
            self.msg.setStyleSheet("color:" + WARN)
        if self.draft is None:
            self.plotname.setText("Preview")
        self.summary()
        self.mode(self.which)
        self.draw()

    def mode(self, j):
        self.which = j
        for n, b in enumerate(self.modes):
            b.setChecked(n == j)
        prev = self.table.model()
        if self.draft is None:
            self.table.setModel(None)
            self.rownote.clear()
            for m, t in zip(self.modes, ("All", "Selected", "Issues")):
                m.setText(t)
        else:
            d = self.draft
            m = Values(self.table, d, j)
            self.table.setModel(m)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
            self.table.horizontalHeader().resizeSection(0, 76)
            header = self.table.horizontalHeader()
            header.moveSection(header.visualIndex(m.columnCount() - 2), 1)
            for b, t, n in zip(
                self.modes,
                ("All", "Selected", "Issues"),
                (m.src.size, len(d.ids), np.count_nonzero(m.result.status)),
            ):
                b.setText(f"{t}  {n:,}")
            self.rownote.setText(
                "   /   " + ("Preview" if self.dirty() else "Source rows")
            )
        self.builder.refresh(self.table.model())
        if prev is not None:
            prev.deleteLater()

    def draw(self):
        self.artist = None
        self.data = None
        self.pairs.clear()
        self.reference.hide()
        self.sel.hide()
        self.other.hide()
        if self.draft is None:
            self.blank("Resume the draft to complete this observable")
        else:
            s = self.draft
            try:
                a, x, y, idx = plot(self.fig, s)
                self.data = a, x, y, idx
                n = int(np.isin(idx, s.ids).sum())
                self.pairs.setText(
                    f"{len(idx):,} plotted   /   {n:,} of {len(s.ids):,} selected"
                )
                self.reference.setVisible(bool(s.preview_ref))
                self.sel.setVisible(n > 0)
                self.other.setVisible(n < len(idx))
                self.highlight(self.focus)
            except (ArithmeticError, ValueError) as exc:
                self.blank(str(exc))
        self.canvas.draw_idle()

    def blank(self, text):
        self.fig.clear()
        self.fig.text(
            0.5,
            0.5,
            text,
            ha="center",
            va="center",
            fontsize=10,
            color=SUB,
            parse_math=False,
        )

    def highlight(self, row):
        if self.artist is not None:
            self.artist.remove()
            self.artist = None
        if row is None or self.data is None:
            return
        self.focus = row
        a, x, y, idx = self.data
        if row in idx:
            self.artist = a.scatter(
                [x[row]],
                [y[row]],
                s=140,
                facecolors="none",
                edgecolors="white",
                linewidths=1,
                zorder=7,
            )
        self.canvas.draw_idle()

    def row_click(self, index):
        self.highlight(int(self.table.model().ids[index.row()]))

    def jump(self, index):
        row = int(self.table.model().ids[index.row()])
        if self.dirty():
            self.feedback.emit("Apply or reset the formula before opening Table.")
        elif row in self.study.ids:
            self.locate.emit(row)
        else:
            self.feedback.emit(
                f"Source row {row + 1:,} is outside the current selection. Change the filters to open it in Table."
            )

    def plot_click(self, event):
        if self.data is None or event.button != 1:
            return
        a, x, y, idx = self.data
        if not len(idx) or event.inaxes != a:
            return
        delta = a.transData.transform(np.column_stack([x[idx], y[idx]])) - [
            event.x,
            event.y,
        ]
        distance = np.sum(delta**2, axis=1)
        j = distance.argmin()
        if distance[j] > (12 * self.canvas.devicePixelRatioF()) ** 2:
            return
        row = int(idx[j])
        if row not in self.table.model().ids:
            self.mode(0)
        m = self.table.model()
        pos = int(np.searchsorted(m.ids, row))
        self.table.selectRow(pos)
        self.table.scrollTo(m.index(pos, 0))
        self.highlight(row)
        self.feedback.emit(
            f"Source row {row + 1:,}   ·   {self.draft.active_formula} = {self.draft.src.raw.item(row, self.draft.active_formula)}"
        )

    def commit(self):
        self.preview()
        if not self.dirty() or self.draft is None:
            return
        s = self.study
        # Row-derived cut provenance cannot survive a change in the referenced value.
        def updated(c):
            if (c.row is not None and c.name in s.src.results
                    and not self.draft.src.raw[c.name].equals(s.src.raw[c.name])):
                return replace(c, row=None)
            return c

        s.set_filter_rows((i is not None, updated(c)) for i, c in s.filter_rows())
        s.src = self.draft.src
        s.active_formula = self.draft.active_formula
        if self.builder.isVisible():
            self.builder.accept()
        self.finish()

    def finish(self):
        s = self.study
        s.formula_draft = None
        s.scan_undo.clear()
        s.refresh()
        self.changed.emit()

    def delete(self):
        s = self.study
        name = self.active
        if not name or self.dirty():
            return
        uses = [k for k, r in s.src.results.items() if name in r.inputs]
        if name in (s.x, s.y, s.color):
            uses.append("Scatter")
        if s.hist and s.hist.field == name:
            uses.append("Histogram")
        if s.regions and name in s.regions.fields:
            uses.append("Regions")
        if s.scan and name in s.scan.fields:
            uses.append("Scans")
        if any(c.name == name for _, c in s.filter_rows()):
            uses.append("Filters")
        if any(
            c.study is s and name in (c.x, c.y, c.group, c.errors.low, c.errors.high)
            for c in self.traces()
        ):
            uses.append("Curves")
        if uses:
            self.tell(
                "In use by "
                + ", ".join(uses)
                + ". Change these references before removing.",
                GOLD,
            )
            return
        if (
            QMessageBox.question(
                self, "Remove observable", f"Remove {name} from this study?"
            )
            != QMessageBox.Yes
        ):
            return
        fs = [f for f in s.src.formulas if f.name != name]
        s.src = derive(s.src, fs)
        s.active_formula = fs[-1].name if fs else None
        if s.preview_axis == name:
            s.preview_axis = None
        s.preview_ref = None
        s.preview_log = False
        self.finish()

    def send(self, page):
        if self.dirty() or not self.active:
            return
        s = self.study
        if page == 0:
            s.x, s.y = s.preview_axis, self.active
            s.logx, s.logy = False, s.preview_log
            s.color = None
            s.refresh()
        if page == 3:
            try:
                s.hist = default_spec(s, self.active)
            except ValueError as exc:
                self.tell(str(exc), WARN)
                return
        if page == 5:
            from .scans import Scan

            other = next(
                (
                    k
                    for k in (s.preview_axis, *s.src.numeric.columns)
                    if k is not None and k != self.active
                ),
                None,
            )
            if other is None:
                return
            prev = s.scan
            keys = [other, self.active]
            logs = [False, s.preview_log]
            if prev:
                for k, l in zip(prev.fields, prev.logs):
                    if k not in keys and len(keys) < 6:
                        keys.append(k)
                        logs.append(l)
            s.scan = (
                replace(prev, fields=tuple(keys), logs=tuple(logs), x=0, y=1)
                if prev
                else Scan(tuple(keys), tuple(logs))
            )
        self.use.emit(page)
