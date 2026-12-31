# SPDX-License-Identifier: GPL-3.0-only
"""Compare ordered event selections with an editable right-hand inspector."""

from dataclasses import replace
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import cutflow as cf
from . import cutflow_io as io
from . import cutflow_plot as plot
from . import ratio_inputs
from .appearance import light, pigment
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .data import number
from .instrument import workbench
from .scale_ui import fmt
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, combo, status
from .suite_inputs import read_limited


def launch(parent, message, prior=None):
    try:
        d = Cutflow(parent, io.transfer(prior) if prior else None)
        try:
            d.exec()
        finally:
            d.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


def columns(t, head):
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.verticalHeader().hide()
    if head:
        t.setColumnCount(len(head))
        t.setHorizontalHeaderLabels(head)


class Events(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.ids = []
        self.header = []

    def reset(self, r, kind, search, k, i):
        self.beginResetModel()
        self.r = r
        a, b = [r.mask(j, len(c)) for j, c in enumerate(r.cfg.chains)]
        self.header = [
            "Event ID",
            "Final",
            "Last A",
            "Last B",
            "Raw weight",
            *r.s.fields,
        ]
        masks = [
            a & b,
            a & ~b,
            b & ~a,
            ~a & ~b,
            r.mask(k, i),
            r.depth[k] == i - 1,
            np.ones(len(a), bool),
        ]
        self.ids = np.flatnonzero(masks[kind])
        if search:
            self.ids = [j for j in self.ids if search in r.s.keys[j].casefold()]
        self.endResetModel()

    def columnCount(self, parent=None):
        return len(self.header)

    def rowCount(self, parent=None):
        return len(self.ids)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.header[section]
        return None

    def data(self, index, role):
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        r = self.r
        i = self.ids[index.row()]
        j = index.column()
        a, b = r.depth[0][i], r.depth[1][i]
        if j == 0:
            return r.s.keys[i]
        if j == 1:
            return ("Neither", "B only", "A only", "Both")[
                2 * int(a == len(r.cfg.a)) + int(b == len(r.cfg.b))
            ]
        if j == 2:
            return f"A{a}"
        if j == 3:
            return f"B{b}"
        value = r.s.nominal[i] if j == 4 else r.s.fields[self.header[j]][i]
        return fmt(value) if role == Qt.DisplayRole else str(value)


class Cutflow(StudioDialog):
    def __init__(self, parent, initial=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.samples = {}
        self.active = 0
        self.k = 0
        self.i = 0
        self.history = []
        col, top = workbench(self, "Cutflow Studio", (1380, 864))
        top.addStretch()
        self.importer = btn(
            " Import", "plus", "Read absolute event weights or MadGraph LHE", "border"
        )
        self.reload = btn(
            " Open ZIP", "folder", "Open a study and replay its inputs", "border"
        )
        self.csv = btn(" CSV", "table", "Both cutflow tables", "action")
        self.tex = btn(" LaTeX", "file", "LaTeX tabular fragment", "action")
        self.save = btn(
            " Save ZIP",
            "save",
            "Both strategies, event identities, covariances and inputs",
            "primary",
        )
        for button, action in [
            (self.importer, self.read),
            (self.reload, self.load),
            (self.csv, lambda: self.export("csv")),
            (self.tex, lambda: self.export("tex")),
            (self.save, lambda: self.export("zip")),
        ]:
            top.addWidget(button)
            button.clicked.connect(action)
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        main, left = stack(True, 0, 10)
        row.addWidget(main, 1)
        bar, h = stack(False, 0, 6)
        left.addWidget(bar)
        bar.setObjectName("viewStrip")
        h.setContentsMargins(4, 3, 4, 3)
        self.views = QButtonGroup(self)
        for j, (name, icon) in enumerate(
            [
                ("Survival", "bars"),
                ("Trends", "curves"),
                ("Table", "data"),
                ("Events", "profile"),
            ]
        ):
            b = self.workbench.tab(name, icon)
            b.setCheckable(True)
            self.views.addButton(b, j)
            h.addWidget(b, 1)
        self.views.button(0).setChecked(True)
        self.views.idClicked.connect(self.render)
        self.figure = btn(" Figure", "download", "Save PDF, SVG or PNG", "border", 34)
        self.figure.clicked.connect(self.save_plot)
        h.addWidget(self.figure)
        bar, h = stack(False, 0, 8)
        left.addWidget(bar)
        self.cards = []
        for color in (MINT, LAV, AMBER):
            card, l = metric_panel(color, True, (12, 9, 12, 9), 4)
            group = [
                free(label("", size, ink, weight))
                for size, ink, weight in [
                    (11, SUB, True),
                    (20, color, True),
                    (12, TEXT, False),
                ]
            ]
            for a in group:
                l.addWidget(a)
            h.addWidget(card, 1)
            self.cards.append(group)
        card, center = stack(True, (12, 10, 12, 10), 6, "card")
        left.addWidget(card, 1)
        self.title = free(label("", 14, TEXT, True))
        center.addWidget(self.title)
        self.options, h = stack(False, 0, 9)
        center.addWidget(self.options)
        self.measure = combo()
        self.measure.addItems(plot.METRICS)
        self.measure.setCurrentIndex(2)
        self.measure.currentIndexChanged.connect(self.render)
        h.addWidget(self.measure, 1)
        self.layers = []
        for name in ("MC", "PDF", "Scale"):
            b = QCheckBox(name)
            b.setChecked(True)
            b.toggled.connect(self.render)
            h.addWidget(b)
            self.layers.append(b)
        self.filterbar, h = stack(False, 0, 6)
        center.addWidget(self.filterbar)
        self.filter = combo()
        self.filter.addItems(
            [
                "Both final sets",
                "A only",
                "B only",
                "Neither",
                "Pass this stage",
                "Rejected here",
                "All events",
            ]
        )
        self.filter.currentIndexChanged.connect(self.refresh_events)
        self.search = field("")
        self.search.setPlaceholderText("Search event ID")
        self.search.textChanged.connect(self.refresh_events)
        h.addWidget(self.filter, 1)
        h.addWidget(self.search, 1)
        self.deck = QStackedWidget()
        center.addWidget(self.deck, 1)
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.inspect)
        self.deck.addWidget(self.canvas.pane())
        self.table = QTableWidget()
        columns(
            self.table,
            [
                "Stage",
                "Selection",
                "Events",
                "Lost",
                "Raw Σw",
                "Yield",
                "MC σ",
                "Step %",
                "MC pp",
                "Total %",
                "MC pp",
                "PDF pp",
                "Scale min %",
                "Scale max %",
                "Negative",
            ],
        )
        self.table.cellClicked.connect(self.inspect_row)
        self.deck.addWidget(self.table)
        self.events = QTableView()
        self.model = Events(self.events)
        self.events.setModel(self.model)
        columns(self.events, None)
        self.deck.addWidget(self.events)
        foot, f = stack(True, (12, 9, 12, 9), 4, "card")
        left.addWidget(foot)
        self.detail = free(label("", 13, TEXT, True))
        self.sub = free(label("", 12, SUB))
        self.delta = free(label("", 12, AMBER))
        for a in (self.detail, self.sub, self.delta):
            f.addWidget(a)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedWidth(314)
        side, s = stack(True, (12, 12, 12, 12), 8, "card")
        self.scroll.setWidget(side)
        self.workbench.place(row, self.scroll, side)
        s.addWidget(self.workbench.section("Event sample"))
        self.sample = combo()
        self.sample.addItems(
            [
                "JJ01    ·    pp → jj   /   MG5",
                "Control    ·    signed weights",
                "JJ01    ·    equal counts",
            ]
        )
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.source = wrap()
        s.addWidget(self.source)
        self.presets, h = stack(False, 0, 6)
        s.addWidget(self.presets)
        self.policy = combo()
        self.policy.addItems(["7 scale points", "9 scale points"])
        self.policy.activated.connect(self.change_policy)
        self.gen = field("")
        self.gen.setToolTip("Original generated count before cuts")
        self.gen.setFixedWidth(83)
        self.gen.returnPressed.connect(self.change_gen)
        self.gen.textEdited.connect(self.draft_gen)
        self.changing_gen = False
        h.addWidget(self.policy, 1)
        h.addWidget(self.gen)
        s.addWidget(line())
        bar, h = stack(False, 0, 6)
        s.addWidget(bar)
        self.sides = QButtonGroup(self)
        for j, color in enumerate((MINT, LAV)):
            b = btn(" Strategy " + "AB"[j], "filter", kind="tiny", color=color)
            b.setCheckable(True)
            h.addWidget(b, 1)
            self.sides.addButton(b, j)
        self.sides.idClicked.connect(self.switch)
        self.editor = QTableWidget()
        columns(self.editor, ["On", "Selection"])
        self.editor.setFixedHeight(161)
        self.editor.verticalHeader().setDefaultSectionSize(32)
        self.editor.setColumnWidth(0, 48)
        self.editor.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.editor.itemChanged.connect(self.toggle)
        self.editor.currentCellChanged.connect(self.choose_row)
        s.addWidget(self.editor)
        bar, h = stack(False, 0, 6)
        s.addWidget(bar)
        self.up = btn("", "up", "Move earlier", "border")
        self.down = btn("", "down", "Move later", "border")
        self.remove = btn("", "trash", "Remove this cut", "border")
        self.reverse = btn(" Reverse", "swap", "Reverse current strategy", "action")
        self.undo = btn(" Undo", None, "Undo the last change", "tiny")
        for b, fn in [
            (self.up, lambda: self.move_cut(-1)),
            (self.down, lambda: self.move_cut(1)),
            (self.remove, self.delete),
            (self.reverse, self.flip),
            (self.undo, self.restore),
        ]:
            b.clicked.connect(fn)
            h.addWidget(b)
        s.addWidget(line())
        s.addWidget(small("CUT DEFINITION"))
        self.obs = combo()
        self.obs.activated.connect(self.draft)
        s.addWidget(self.obs)
        bar, h = stack(False, 0, 6)
        s.addWidget(bar)
        self.op = combo()
        for op in cf.OPS:
            self.op.addItem(cf.SYMBOL.get(op, op), op)
        self.op.activated.connect(self.draft)
        self.value = field("")
        self.value.setPlaceholderText("Threshold")
        self.value.textChanged.connect(self.draft)
        h.addWidget(self.op, 1)
        h.addWidget(self.value, 2)
        bar, h = stack(False, 0, 6)
        s.addWidget(bar)
        self.add = btn(" Add", "plus", "Append the displayed condition", "action")
        self.update_cut = btn(
            " Update", "check", "Replace the highlighted cut", "primary"
        )
        self.cancel = btn("", "close", "Discard draft", "border")
        for b, fn in [
            (self.add, lambda: self.edit(True)),
            (self.update_cut, lambda: self.edit(False)),
            (self.cancel, self.revert),
        ]:
            b.clicked.connect(fn)
            h.addWidget(b, 0 if b == self.cancel else 1)
        self.copy = btn(
            " Copy to B",
            "columns",
            "Replace the other strategy with this one. Undo restores it.",
            "border",
        )
        self.copy.clicked.connect(self.duplicate)
        s.addWidget(self.copy)
        self.diagnostics = btn(
            " Cut Diagnostics",
            "bars",
            "Inspect the active strategy and its N−1 selections",
            "action",
        )
        self.diagnostics.clicked.connect(self.open_diagnostics)
        s.addWidget(self.diagnostics)
        self.summary = wrap("", AMBER)
        s.addWidget(self.summary)
        s.addStretch()
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if initial is None:
            self.select(0)
        else:
            self.register(initial)

    def open_diagnostics(self):
        from .diagnostics_ui import launch

        if not self.pending:
            launch(self, self.message, self.r, self.k, self.i)

    def register(self, r):
        j = self.sample.count()
        self.sample.addItem(r.s.name)
        self.samples[j] = r
        self.select(j)

    def select(self, j):
        try:
            if j not in self.samples:
                if j == 2:
                    base = cf.example(0)
                    self.samples[j] = cf.run(
                        base.s, replace(base.cfg, b=cf.alternative())
                    )
                else:
                    self.samples[j] = cf.example(j)
            self.active = j
            self.history = []
            self.loading = True
            self.sample.setCurrentIndex(j)
            self.filter.setCurrentIndex(0)
            self.search.clear()
            self.obs.clear()
            self.obs.addItems(self.samples[j].s.fields.keys())
            self.present(self.samples[j], 0, len(self.samples[j].cfg.a))
        except ERRORS as exc:
            self.sample.setCurrentIndex(self.active)
            self.loading = False
            status(self.message, exc, True)

    def present(self, r, k, i):
        self.loading = True
        self.changing_gen = False
        rebuild = getattr(self, "r", None) is not r or self.k != k
        self.r = r
        self.samples[self.active] = r
        self.k = k
        self.i = i
        self.pending = False
        self.source.setText(
            f"{len(r.s.keys):,} events    ·    {r.s.members} PDF replicas    /    {r.unit}"
        )
        self.policy.setVisible(bool(r.s.scales))
        self.policy.setCurrentIndex(int(r.cfg.points == 9))
        self.gen.setVisible(r.s.mode == "average")
        self.gen.setReadOnly(r.s.kind == "lhe")
        self.gen.setText(str(r.cfg.generated))
        self.presets.setVisible(bool(r.s.scales) or r.s.mode == "average")
        self.sides.button(k).setChecked(True)
        self.copy.setText(" Copy " + "AB"[k] + " to " + "BA"[k])
        c = r.cfg.chains[k]
        if rebuild:
            self.editor.setRowCount(len(c))
            for row, cut in enumerate(c):
                on = QTableWidgetItem()
                on.setFlags(
                    Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
                )
                on.setCheckState(Qt.Checked if cut.enabled else Qt.Unchecked)
                self.editor.setItem(row, 0, on)
                cell = QTableWidgetItem(cut.label())
                cell.setToolTip(cut.label())
                cell.setForeground(
                    QColor(pigment((MINT, LAV)[k] if cut.enabled else SUB))
                )
                self.editor.setItem(row, 1, cell)
        self.editor.setCurrentCell(i - 1, 1)
        if i and c:
            cut = c[i - 1]
            self.obs.setCurrentText(cut.field)
            self.op.setCurrentIndex(self.op.findData(cut.op))
            self.value.setText(str(cut.value))
        else:
            self.op.setCurrentIndex(0)
            self.value.setText("")
        self.loading = False
        self.controls()
        self.render()

    def controls(self):
        for w in [
            self.editor,
            self.sample,
            self.importer,
            self.reload,
            self.copy,
            self.diagnostics,
            self.csv,
            self.tex,
            self.save,
            self.policy,
            *self.sides.buttons(),
        ]:
            w.setEnabled(not self.pending)
        n = len(self.r.cfg.chains[self.k])
        self.up.setEnabled(not self.pending and self.i > 1)
        self.down.setEnabled(not self.pending and 0 < self.i < n)
        self.remove.setEnabled(not self.pending and self.i > 0)
        self.reverse.setEnabled(not self.pending and n > 1)
        self.undo.setEnabled(not self.pending and bool(self.history))
        self.figure.setEnabled(not self.pending and self.views.checkedId() < 2)
        self.update_cut.setEnabled(self.i > 0)
        self.add.setEnabled(n < cf.MAX_CUTS)
        self.cancel.setEnabled(self.pending)
        for w in [self.obs, self.op, self.value]:
            w.setEnabled(not self.changing_gen)
        self.gen.setEnabled(not self.pending or self.changing_gen)
        if self.changing_gen:
            self.add.setEnabled(False)
            self.update_cut.setEnabled(False)

    def draft(self, *_):
        if self.loading:
            return
        self.pending = True
        self.controls()
        status(
            self.message,
            "Draft   ·   Choose Update, Add or ×. The previous results remain visible.",
            True,
        )

    def revert(self):
        self.present(self.r, self.k, self.i)

    def draft_gen(self, *_):
        self.changing_gen = True
        self.draft()
        status(
            self.message,
            "Press Enter to apply the generated count or × to cancel.",
            True,
        )

    def change_gen(self):
        if self.loading or self.gen.isReadOnly():
            return
        try:
            self.commit(replace(self.r.cfg, generated=int(self.gen.text())), self.i)
        except ValueError as exc:
            self.revert()
            status(self.message, exc, True)

    def commit(self, cfg, i):
        try:
            r = cf.run(self.r.s, cfg)
            self.history = (self.history + [(self.r.cfg, self.k, self.i)])[-25:]
            self.present(r, self.k, i)
        except ERRORS as exc:
            if not self.pending:
                self.revert()
            status(self.message, exc, True)

    def change_policy(self, i):
        self.commit(replace(self.r.cfg, points=9 if i else 7), self.i)

    def restore(self):
        if self.history:
            c, k, i = self.history.pop()
            self.present(cf.run(self.r.s, c), k, i)

    def choose_row(self, row, *_):
        if not self.loading and not self.pending and row >= 0 and self.i != row + 1:
            self.present(self.r, self.k, row + 1)

    def switch(self, k):
        self.present(self.r, k, min(self.i, len(self.r.cfg.chains[k])))

    def set_chain(self, chain, i):
        self.commit(replace(self.r.cfg, **{"ab"[self.k]: tuple(chain)}), i)

    def toggle(self, item):
        if self.loading or self.pending or item.column() != 0:
            return
        j = item.row()
        chain = list(self.r.cfg.chains[self.k])
        chain[j] = replace(chain[j], enabled=item.checkState() == Qt.Checked)
        self.set_chain(chain, j + 1)

    def edit(self, append):
        try:
            cut = cf.Cut(
                self.obs.currentText(),
                self.op.currentData(),
                number(self.value.text().strip()),
            )
            chain = list(self.r.cfg.chains[self.k])
            if append:
                chain.append(cut)
                i = len(chain)
            elif self.i:
                i = self.i
                chain[i - 1] = replace(cut, enabled=chain[i - 1].enabled)
            else:
                return
            self.set_chain(chain, i)
        except ERRORS as exc:
            status(self.message, exc, True)

    def move_cut(self, step):
        chain = list(self.r.cfg.chains[self.k])
        i = self.i - 1
        if i >= 0 and 0 <= i + step < len(chain):
            chain[i], chain[i + step] = chain[i + step], chain[i]
            self.set_chain(chain, i + step + 1)

    def delete(self):
        chain = list(self.r.cfg.chains[self.k])
        if self.i:
            del chain[self.i - 1]
            self.set_chain(chain, min(self.i, len(chain)))

    def flip(self):
        c = self.r.cfg.chains[self.k]
        self.set_chain(c[::-1], len(c) - self.i + 1 if self.i else 0)

    def duplicate(self):
        self.commit(
            replace(self.r.cfg, **{"ba"[self.k]: self.r.cfg.chains[self.k]}), self.i
        )

    def view(self):
        return plot.View(
            self.views.checkedId() == 1,
            self.measure.currentIndex(),
            *[b.isChecked() for b in self.layers],
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "timer"):
            self.timer.start(70)

    def redraw(self):
        if self.loading or self.views.checkedId() >= 2:
            return
        self.ax = plot.draw(
            self.fig, self.r, self.view(), light(), selected=(self.k, self.i)
        )
        self.canvas.draw_idle()

    def render(self, *_):
        if self.loading:
            return
        r = self.r
        m = self.views.checkedId()
        self.figure.setEnabled(m < 2 and not self.pending)
        self.options.setVisible(m == 1)
        self.filterbar.setVisible(m == 3)
        self.layers[1].setVisible(bool(r.s.members))
        self.layers[2].setVisible(bool(r.s.scales))
        self.deck.setCurrentIndex(max(0, m - 1))
        items = []
        for k, j in enumerate(r.ends):
            items.append(
                (
                    f"STRATEGY  {'AB'[k]}   /   {len(r.cfg.chains[k])} STEPS",
                    f"{r.count[j]:,} events",
                    f"{fmt(r.yield_.central[j] / r.factor)} {r.display}   ·   {fmt(100 * r.cumulative.central[j])}%",
                )
            )
        items.append(
            (
                "FINAL OVERLAP",
                f"{r.shared:,} shared",
                "Same event IDs"
                if r.identical
                else f"{r.only[0]:,} A only   ·   {r.only[1]:,} B only",
            )
        )
        for card, values in zip(self.cards, items, strict=True):
            for w, v in zip(card, values, strict=True):
                w.setText(v)
                w.setToolTip(v)
        self.title.setText(
            [
                "Survival   /   events after each cut",
                plot.METRICS[self.measure.currentIndex()] + "   /   by stage",
                f"Cutflow   /   {r.unit}   ·   efficiencies in %",
                "Event identity",
            ][m]
        )
        j = (0 if self.k == 0 else r.ends[0] + 1) + self.i
        self.detail.setText(
            f"{r.tags[j]}    {r.names[j]}    ·    {r.count[j]:,} retained    /    {r.lost[j]:,} rejected"
        )
        self.sub.setText(
            f"Step   {fmt(100 * r.step.central[j])}%     ·     Total   {fmt(100 * r.cumulative.central[j])}%     ·     {fmt(r.yield_.central[j] / r.factor)} ± {fmt(r.yield_.stat[j] / r.factor)} {r.display}  MC"
        )
        self.delta.setText(
            f"Final  B − A     {fmt(r.difference.central[0] / r.factor)} ± {fmt(r.difference.stat[0] / r.factor)} {r.display}  MC"
            + (
                f"    ·    PDF σ   {fmt(r.difference.sd[0] / r.factor)} {r.display}"
                if r.s.members
                else ""
            )
        )
        for w in [self.sub, self.detail, self.delta]:
            w.setToolTip(w.text())
        self.summary.setText(
            (
                "Signed weights   ·   ratios can exceed 100%."
                if r.signed
                else "Cuts use AND in the displayed order."
            )
            + "\n"
            + (
                "A dash marks an undefined ratio."
                if not np.isfinite(r.step.central).all()
                else "Disabled rows keep the previous set."
            )
        )
        if m < 2:
            self.redraw()
        elif m == 2:
            self.table.setRowCount(len(r.tags))
            for pos, tag in enumerate(r.tags):
                nums = [
                    r.raw[pos],
                    r.yield_.central[pos],
                    r.yield_.stat[pos],
                    100 * r.step.central[pos],
                    100 * r.step.stat[pos],
                    100 * r.cumulative.central[pos],
                    100 * r.cumulative.stat[pos],
                    100 * r.cumulative.sd[pos],
                    100 * r.cumulative.low[pos],
                    100 * r.cumulative.high[pos],
                ]
                texts = [
                    tag,
                    r.names[pos],
                    str(r.count[pos]),
                    str(r.lost[pos]),
                    *map(fmt, nums),
                    str(r.negative[pos]),
                ]
                for col, t in enumerate(texts):
                    cell = QTableWidgetItem(t)
                    if col < 2:
                        cell.setForeground(
                            QColor(pigment((MINT, LAV)[r.stages[pos][0]]))
                        )
                    cell.setToolTip(t)
                    self.table.setItem(pos, col, cell)
            self.table.resizeColumnsToContents()
            self.table.selectRow(j)
        else:
            self.refresh_events()
        if not self.pending:
            status(
                self.message,
                [
                    "Select a bar to inspect a cut. Use Events to identify survivors and rejections.",
                    "The horizontal axis follows each sequence. Dotted limits show scales. PDF bands use replica mean ± σ.",
                    "The MC errors of efficiencies are in percentage points. Scroll across for PDF and scale variations.",
                    "Last A and Last B identify the last stage passed. Event IDs are local to this sample.",
                ][m],
            )

    def inspect(self, e):
        if self.pending or e.inaxes != self.ax or e.xdata is None or e.ydata is None:
            return
        if self.view().trend:
            i = round(e.xdata)
            k = self.k
            if i > len(self.r.cfg.chains[k]):
                k = 1 - k
        else:
            i = round(e.ydata)
            k = int(e.ydata > i)
        if 0 <= i <= len(self.r.cfg.chains[k]):
            self.present(self.r, k, i)

    def inspect_row(self, j, _):
        if not self.pending:
            self.present(self.r, *self.r.stages[j])

    def refresh_events(self, *_):
        if self.loading or self.views.checkedId() != 3:
            return
        self.model.reset(
            self.r,
            self.filter.currentIndex(),
            self.search.text().casefold(),
            self.k,
            self.i,
        )
        self.events.horizontalHeader().setDefaultSectionSize(122)
        tag = "AB"[self.k] + str(self.i)
        self.title.setText(
            f"Event identity    /    {len(self.model.ids):,} events   ·   stage {tag}"
        )

    def read(self):
        path = QFileDialog.getOpenFileName(
            self, "Import an event sample", "", "Events (*.lhe *.lhe.gz *.csv *.tsv)"
        )[0]
        if not path:
            return
        try:
            s = ratio_inputs.parse(Path(path).name, read_limited(path))
            self.register(cf.run(s, cf.default(s)))
        except ERRORS as exc:
            status(self.message, exc, True)

    def load(self):
        path = QFileDialog.getOpenFileName(
            self, "Open cutflow or previous event study", "", "Studies (*.zip)"
        )[0]
        if not path:
            return
        try:
            self.register(io.reopen(path))
            status(self.message, "Study reconstructed from the embedded event sample.")
        except ERRORS as exc:
            status(self.message, exc, True)

    def export(self, kind):
        if self.pending:
            return
        path = QFileDialog.getSaveFileName(
            self,
            "Export cutflow",
            "Cutflow." + kind,
            kind.upper() + " (*." + kind + ")",
        )[0]
        if not path:
            return
        try:
            if kind == "zip":
                io.save(path, self.r)
            else:
                Path(path).write_bytes(
                    io.tex(self.r) if kind == "tex" else io.stages(self.r)
                )
            status(self.message, "Exported both strategies.")
        except ERRORS as exc:
            status(self.message, exc, True)

    def save_plot(self):
        if self.pending or self.views.checkedId() >= 2:
            return
        path = QFileDialog.getSaveFileName(
            self, "Save figure", "Cutflow.pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"
        )[0]
        if path:
            try:
                plot.save(path, self.r, self.view())
                status(self.message, "Figure saved.")
            except ERRORS as exc:
                status(self.message, exc, True)
