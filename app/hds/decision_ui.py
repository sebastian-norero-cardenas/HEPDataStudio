# SPDX-License-Identifier: GPL-3.0-only
"""Decision Studio. Edits to a predicate or expression are committed together."""

from dataclasses import replace

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTableView,
    QWidget,
)

from . import decision_io
from .center import Mark, Title, ViewTab
from .readouts import count_panel, ReadoutLabel
from .constraint_ui import Edit, combo, field, free, small, wrap
from .constraints import Test, catalogue
from .decision_import import TableDialog
from .decision_plot import BG, PALETTE, draw, heading, short
from .decisions import (
    COLOURS,
    NAMES,
    STATES,
    VIEWS,
    Decisions,
    Reference,
    compile_logic,
    conjunction,
    coord,
    count,
    initial,
)
from .decisions import label as rule_name
from .hepdata import read_file
from .inspector import Chapter, Inspector
from .style import MINT, SUB, TEXT, btn, font, icon, label, line, stack


def fmt(x):
    return f"{x:.5g}" if np.isfinite(x) else "—"


def info(r, j):
    if r.state[j] == 2:
        return r.why(j)
    lo, hi = r.low[j], r.high[j]
    val = fmt(r.y[j])
    units = coord(r.rule)[3]
    if np.isfinite(lo) and np.isfinite(hi):
        mark = "edge" if r.edge[j] else ("inside" if lo < r.y[j] < hi else "outside")
        return f"{val}  ·  {mark}  [{fmt(lo)}, {fmt(hi)}] {units}"
    if np.isfinite(lo) or np.isfinite(hi):
        lim = lo if np.isfinite(lo) else hi
        mark = "=" if r.edge[j] else ("<" if r.y[j] < lim else ">")
        return f"{val}   {mark}   {fmt(lim)} {units}"
    return r.why(j)


class Records(QAbstractTableModel):
    def __init__(self, a, idx, parent):
        super().__init__(parent)
        self.a = a
        self.idx = idx
        self.headers = [
            "Row",
            "Decision",
            a.cfg.px,
            a.cfg.py,
            *[f"{k} · {rule_name(r.rule)}" for k, r in a.results.items()],
        ]

    def rowCount(self, parent=None):
        return len(self.idx)

    def columnCount(self, parent=None):
        return len(self.headers)

    def headerData(self, i, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[i]

    def data(self, index, role):
        if not index.isValid():
            return None
        i = self.idx[index.row()]
        k = index.column()
        a = self.a
        if k == 1 or k >= 4:
            r = a.results[NAMES[k - 4]] if k >= 4 else None
            state = int(r.state[i] if r else a.joint[i])
            if role == Qt.ForegroundRole:
                return QColor(COLOURS[state])
            if role == Qt.ToolTipRole:
                return r.why(i) if r else a.root.text
            if role == Qt.DisplayRole:
                return STATES[state] + (" *" if not r and a.partial[i] else "")
        elif role == Qt.DisplayRole:
            return str(a.rows[i] + 1) if k == 0 else fmt((a.x if k == 2 else a.y)[i])
        return None


class Panel(QWidget):
    switch = Signal(int)
    create = Signal(object)
    locate = Signal(int)
    message = Signal(str)

    def __init__(self, menu):
        super().__init__()
        self.s = self.a = self.model = self.cursor = self.axes = self.points = (
            self.j
        ) = None
        self.busy = self.immersive = False
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body, l = stack(True, (18, 14, 18, 12), 9)
        outer.addWidget(body, 1)
        top, t = stack(False, 0, 9)
        t.addWidget(Mark(19))
        t.addWidget(Title("Decision Studio"))
        self.size_text = ReadoutLabel(12, SUB)
        t.addWidget(self.size_text, 1)
        self.sources = combo()
        self.sources.setMaximumWidth(244)
        self.sources.currentIndexChanged.connect(
            lambda i: self.switch.emit(i) if i >= 0 and not self.busy else None
        )
        t.addWidget(self.sources, 2)
        self.big = btn("", "expand", "Focus   ·   F11")
        self.big.clicked.connect(self.focus_mode)
        t.addWidget(self.big)
        l.addWidget(top)
        tabs, t = stack(False, 0, 5)
        self.views = QButtonGroup(self)
        for i, v in enumerate(VIEWS):
            b = ViewTab(v, 19, size=31)
            b.setCheckable(True)
            b.setFont(font(13, True))
            self.views.addButton(b, i)
            t.addWidget(b, 3 if i == 0 else 2)
        self.views.idClicked.connect(lambda i: self.update_plan(view=VIEWS[i]))
        l.addWidget(tabs)
        self.totals, t = stack(False, 0, 8)
        self.cards = []
        for i, title in enumerate(STATES):
            mark = label(("●", "×", "◆")[i], 14, COLOURS[i], True)
            card, _, value = count_panel(COLOURS[i], mark, title)
            self.cards.append(value)
            t.addWidget(card, 1)
        l.addWidget(self.totals)
        plot, p = stack(True, (12, 9, 12, 7), 5, "card")
        head, t = stack(False, (5, 0, 5, 0), 7)
        self.title = free(label("", 16, TEXT, True, -0.32))
        self.scope = free(label("", 12, MINT))
        self.scope.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        t.addWidget(self.title, 3)
        t.addWidget(self.scope, 2)
        self.filter = combo(("All rows", *STATES, "Resolved with unknown"))
        self.filter.currentIndexChanged.connect(self.refresh_table)
        t.addWidget(self.filter)
        p.addWidget(head)
        self.fig = Figure(facecolor=BG, layout="constrained")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.pick)
        p.addWidget(self.canvas, 1)
        p.addWidget(self.canvas.bar)
        self.table = QTableView()
        self.table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)

        self.table.doubleClicked.connect(
            lambda it: self.locate.emit(int(self.a.rows[self.model.idx[it.row()]]))
        )
        p.addWidget(self.table, 1)
        self.problem = wrap("", "#ffc489")
        self.problem.setAlignment(Qt.AlignCenter)
        p.addWidget(self.problem, 1)
        # Only the plot occupies this row until the first view is selected.
        self.table.hide()
        self.filter.hide()
        self.problem.hide()
        self.caption = free(label("", 12, SUB))
        p.addWidget(self.caption)
        l.addWidget(plot, 1)
        self.inspector, t = stack(True, (13, 9, 13, 10), 4, "card")
        r, b = stack(False, 0, 5)
        b.addWidget(small("INSPECT"))
        self.row = free(label("", 13, TEXT, True))
        b.addWidget(self.row, 1)
        self.prev = btn("", "left", "Previous record", size=26)
        self.next = btn("", "right", "Next record", size=26)
        self.prev.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        b.addWidget(self.prev)
        b.addWidget(self.next)
        self.original = btn(
            " View row", "table", "Locate original record", "border", 28, 14
        )
        self.original.clicked.connect(
            lambda: self.locate.emit(int(self.a.rows[self.j]))
        )
        b.addWidget(self.original)
        t.addWidget(r)
        self.trace = QScrollArea()
        self.trace.setFixedHeight(25 * 3 + 4)
        self.trace.setWidgetResizable(True)
        self.trace.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inside, self.details = stack(True, 0, 2)
        self.trace.setWidget(inside)
        t.addWidget(self.trace)
        self.lines = []
        for i in range(8):
            r, b = stack(False, (2, 0, 5, 0), 6)
            r.setFixedHeight(23)
            b.addWidget(label(NAMES[i], 12, PALETTE[i], True))
            name = free(label("", 12, TEXT))
            status = free(label("", 12, SUB, True))
            value = free(label("", 12, SUB))
            value.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
            b.addWidget(name, 3)
            b.addWidget(status, 2)
            b.addWidget(value, 6)
            self.details.addWidget(r)
            self.lines.append((r, name, status, value))
        self.details.addStretch()
        l.addWidget(self.inspector)
        self.side = Inspector(19)
        scroll = self.side.scroller()
        self.side.set_panel_width(310)
        outer.addWidget(self.side)
        right, g = stack(True, (14, 12, 14, 14), 7)
        scroll.setWidget(right)
        r, b = stack(False, 0, 3)
        b.addWidget(small("STUDY"))
        b.addStretch()
        ex = btn(" Examples", "library", "Example studies", size=28)
        from .discovery import bind_examples
        bind_examples(ex, menu)
        self.open = btn("", "folder", "Open project   ·   Ctrl+Shift+O", size=28)
        self.save = btn("", "save", "Save project   ·   Ctrl+S", size=28)
        for bt in (ex, self.open, self.save):
            b.addWidget(bt)
        g.addWidget(r)
        r, b = stack(False, 0, 5)
        self.hdms = btn(" HDMS", "folder", "Open an HDMS analysis.json", "border", 30)
        self.hdms.clicked.connect(self.open_hdms)
        self.table_btn = btn(" Table", "table", "Current study", "border", 30, 15)
        self.cut = btn(" Cut", "plus", "Add a study cut", "border", 30, 14)
        for bt in (self.hdms, self.table_btn, self.cut):
            b.addWidget(bt, 1)
        g.addWidget(r)
        g.addWidget(line())
        r, b = stack(False, 0, 3)
        b.addWidget(small("RULES"))
        b.addStretch()
        self.sync = btn(
            " From Constraints",
            "bounds",
            "Replace with enabled bounds from Constraints",
            size=25,
            isize=14,
        )
        self.sync.clicked.connect(self.copy_bounds)
        b.addWidget(self.sync)
        g.addWidget(r)
        self.buttons = []
        for i, k in enumerate(NAMES):
            r, b = stack(False, 0, 6)
            pos = label(k, 13, PALETTE[i], True)
            pos.setFixedWidth(15)
            b.addWidget(pos)
            bt = btn(k, kind="tiny", size=32)
            bt.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            bt.setCheckable(True)
            bt.setFont(font(12, True))
            bt.clicked[bool].connect(lambda _, ix=i: self.update_plan(focus=ix))
            b.addWidget(bt, 1)
            self.buttons.append((r, bt))
            g.addWidget(r)
        r, b = stack(False, 0, 5)
        self.add = btn(
            " HEPData",
            "plus",
            "Import a local .yaml, .yml or .json data table",
            "border",
            31,
            14,
        )
        self.add.clicked.connect(self.import_table)
        self.std = btn(" Limit", "bounds", "SI catalogue", "border", 31, 15)
        options = QMenu(self.std)
        for curve in catalogue():
            options.addAction(curve.name).triggered[bool].connect(
                lambda _, v=curve: self.edit_native(curve=v)
            )
        self.std.setMenu(options)
        self.edit = btn("", "edit", "Edit active rule", size=30)
        self.edit.clicked.connect(self.edit_rule)
        self.drop = btn("", "trash", "Remove final rule", size=30)
        self.drop.clicked.connect(self.remove)
        for bt in (self.add, self.std, self.edit, self.drop):
            b.addWidget(bt)
        g.addWidget(r)
        self.meta = wrap()
        self.meta.setMaximumHeight(66)
        g.addWidget(self.meta)
        g.addWidget(line())
        g.addWidget(Chapter("Logic", "decision", "#b6e77c"))
        self.expr = field("")
        self.expr.setAccessibleName("Boolean expression for decision rules")
        self.expr.setPlaceholderText("A AND (B OR NOT C)")
        self.expr.returnPressed.connect(self.apply)
        self.expr.textChanged.connect(self.draft)
        g.addWidget(self.expr)
        r, b = stack(False, 0, 3)
        for tok in ("AND", "OR", "NOT", "(", ")"):
            key = btn(tok, kind="tiny", size=26)
            key.clicked[bool].connect(
                lambda _, v=tok: self.expr.insert(v if len(v) == 1 else f" {v} ")
            )
            b.addWidget(key, 2 if len(tok) > 1 else 1)
        g.addWidget(r)
        r, b = stack(False, 0, 5)
        self.reset = btn("All rules", kind="border", size=31)
        self.reset.clicked.connect(
            lambda: self.expr.setText(conjunction(len(self.s.decisions.rules)))
        )
        self.apply_btn = btn(" Apply", "check", "Apply expression", "primary", 31)
        self.apply_btn.clicked.connect(self.apply)
        b.addWidget(self.reset, 1)
        b.addWidget(self.apply_btn, 1)
        g.addWidget(r)
        self.note = wrap()
        g.addWidget(self.note)
        g.addWidget(line())
        g.addWidget(Chapter("Parameter map", "scatter", "#6dc8ec"))
        self.fields = []
        for i in range(2):
            r, b = stack(False, 0, 7)
            b.addWidget(label("XY"[i], 12, SUB, True))
            box = combo()
            box.currentIndexChanged.connect(self.axis)
            log = QCheckBox("Log")
            log.toggled.connect(self.axis)
            b.addWidget(box, 1)
            b.addWidget(log)
            self.fields.append((box, log))
            g.addWidget(r)
        self.passing = btn(
            " New study from passing rows",
            "right",
            "Keep the original study open",
            "border",
            32,
        )
        self.passing.clicked.connect(self.subset)
        g.addWidget(self.passing)
        g.addWidget(
            wrap(
                "Unknown means missing evidence. Combining tests does not compute a joint confidence level."
            )
        )
        g.addStretch()

    def focus_mode(self):
        self.immersive = not self.immersive
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))
        self.side.setVisible(not self.immersive)
        self.inspector.setVisible(not self.immersive and self.a is not None)

    def show_study(self, s, names, current):
        self.busy = True
        self.s = s
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(current)
        self.filter.setCurrentIndex(0)
        self.size_text.present(f"{len(s.ids):,} selected", f"{len(s.ids):,} sel.")
        self.j = None
        for w, _ in self.fields:
            w.clear()
            w.addItems(s.src.numeric.columns)
        if s.decisions is None:
            s.decisions = initial(s)
        self.sync.setEnabled(bool(s.constraints and s.constraints.tests))
        self.busy = False
        draft = s.pending_edits.get(19)
        self.load(s.decisions)
        if draft is not None:
            self.expr.setText(draft)
        self.side.area.verticalScrollBar().setValue(0)

    def load(self, cfg):
        self.busy = True
        self.s.decisions = cfg
        self.views.button(VIEWS.index(cfg.view)).setChecked(True)
        for i, (b, log) in enumerate(self.fields):
            b.setCurrentText((cfg.px, cfg.py)[i])
            log.setChecked((cfg.logx, cfg.logy)[i])
        self.expr.setText(cfg.expression)
        self.expr.setCursorPosition(0)
        for i, (r, b) in enumerate(self.buttons):
            r.setVisible(i < len(cfg.rules))
            if i < len(cfg.rules):
                t = cfg.rules[i]
                b.setText(short(rule_name(t), 29))
                b.setToolTip(rule_name(t))
                b.setAccessibleName(NAMES[i] + " · " + rule_name(t))
                b.setChecked(i == cfg.focus)
        self.a = None
        self.meta.clear()
        if cfg.rules:
            t = cfg.rules[cfg.focus]
            if isinstance(t, Test):
                txt = f"{t.op}   ·   {t.mode}   ·   {t.curve.cl}    {t.curve.ref}"
                self.meta.setToolTip(t.curve.assumption)
            else:
                txt = f"{t.mapping.kind}   ·   {t.mapping.mode}   ·   {t.selection.error or t.file}"
                self.meta.setToolTip(t.mapping.citation + "\n" + t.mapping.note)
            self.meta.setText(txt)
        self.busy = False
        try:
            self.a = Decisions(self.s, cfg)
            if self.j is None or self.j >= len(self.a.rows):
                mixed = np.flatnonzero(
                    np.any(
                        [r.state != self.a.joint for r in self.a.results.values()],
                        axis=0,
                    )
                )
                self.j = int(mixed[0]) if len(mixed) else 0
            self.render()
        except Exception as e:  # noqa: BLE001 - show data and mapping errors without stale results
            self.a = None
            self.blank(
                str(e)
                if cfg.rules
                else "Add a HEPData reference or an SI limit.\nYou can also copy the enabled tests from Constraints."
            )
        self.draft()

    def blank(self, txt):
        self.title.setText("Decision rules")
        self.scope.clear()
        self.caption.clear()
        for w in (self.canvas, self.table, self.filter, self.inspector, self.totals):
            w.hide()
        self.problem.setText(txt)
        self.problem.show()

    def draft(self):
        if self.busy or not self.s:
            return
        c = self.s.decisions
        dirty = self.expr.text() != c.expression
        if dirty:
            self.s.pending_edits[19] = self.expr.text()
        else:
            self.s.pending_edits.pop(19, None)
        self.apply_btn.setEnabled(bool(c.rules))
        self.passing.setEnabled(not dirty and bool(self.a and self.a.summary[0]))
        self.edit.setEnabled(bool(c.rules) and not dirty)
        self.drop.setEnabled(
            bool(c.rules) and not dirty and c.focus == len(c.rules) - 1
        )
        self.add.setEnabled(not dirty)
        for pair in self.fields:
            for w in pair:
                w.setEnabled(not dirty)
        self.std.setEnabled(not dirty and len(c.rules) < 8)
        self.sync.setEnabled(
            not dirty and bool(self.s.constraints and self.s.constraints.tests)
        )
        self.note.setStyleSheet(
            f"color:{'#ffbf7d' if dirty else SUB};background:transparent"
        )
        if dirty:
            self.note.setText(
                "Draft only. Apply to update the figure and enable saving."
            )
        elif self.a:
            ignored = " ".join(k for k in self.a.keys if k not in self.a.used)
            self.note.setText(
                f"{self.a.partial.sum():,} resolved despite an unknown"
                + (f"   ·   Unused {ignored}" if ignored else "")
            )
        else:
            self.note.setText("Enter rule letters with AND, OR, NOT and parentheses.")

    def ready(self):
        ok = self.a is not None and self.expr.text() == self.s.decisions.expression
        if not ok:
            self.message.emit("Apply a valid expression first.")
        return ok

    def update_plan(self, **edits):
        if not self.s or self.busy:
            return
        c = self.s.decisions
        if self.expr.text() != c.expression and "expression" not in edits:
            self.views.button(VIEWS.index(c.view)).setChecked(True)
            for i, (_, b) in enumerate(self.buttons):
                b.setChecked(i == c.focus)
            self.message.emit("Apply or restore the expression first.")
            return
        self.load(replace(c, **edits))

    def apply(self):

        try:
            s = self.expr.text().strip().upper()
            compile_logic(s, len(self.s.decisions.rules))
            self.update_plan(expression=s)
        except ValueError as e:
            self.note.setText(str(e))
            self.message.emit(str(e))

    def axis(self, *_):
        if self.busy:
            return
        (a, x), (b, y) = self.fields
        self.update_plan(
            px=a.currentText(),
            py=b.currentText(),
            logx=x.isChecked(),
            logy=y.isChecked(),
        )

    def render(self):
        a = self.a
        self.problem.hide()
        self.totals.show()
        self.inspector.setVisible(not self.immersive)
        self.trace.setFixedHeight(25 * min(3, len(a.keys)) + 4)
        view = a.cfg.view
        self.title.setText(heading(a, view))
        self.scope.setText(
            "Rule " + a.keys[a.cfg.focus] + "   ·   individual"
            if view == "Boundary"
            else short(a.root.text, 47)
        )
        self.scope.setToolTip(a.root.text)
        for w, n in zip(
            self.cards,
            count(a.current.state) if view == "Boundary" else a.summary,
            strict=True,
        ):
            w.setText(f"{n:,}")
        self.canvas.setVisible(view != "Records")
        self.filter.setVisible(view == "Records")
        self.table.setVisible(view == "Records")
        self.fig.clear()
        self.axes = self.cursor = self.points = None
        if view == "Records":
            self.refresh_table()
            self.caption.setText(
                "Double-click for the source row    ·    * Resolved with an unknown operand"
            )
        else:
            self.axes, self.points = draw(self.fig, a, view, True, self.j)
            self.canvas.draw_idle()
            if self.points:
                n = len(a.rows) - self.points[2].sum()
                self.caption.setText(
                    "Click a point to inspect"
                    + (
                        f"    ·    {n:,} off scale or unavailable"
                        if n
                        else "    ·    All selected rows plotted"
                    )
                )
            else:
                self.caption.setText(
                    "Rule totals. Export trace.csv to inspect all subexpressions."
                    if not self.axes.patches
                    else "Colours show the selected row at each node. The three totals refer to all rows."
                )
        self.select(self.j)

    def refresh_table(self, *_):
        if self.busy or not self.a:
            return
        a = self.a
        i = self.filter.currentIndex()
        indices = (
            np.arange(len(a.rows))
            if i == 0
            else np.flatnonzero(a.partial if i == 4 else a.joint == i - 1)
        )
        if self.model:
            self.model.deleteLater()
        self.model = Records(a, indices, self)
        self.table.setModel(self.model)
        self.table.selectionModel().currentRowChanged.connect(
            lambda cur, _prev: (
                self.select(self.model.idx[cur.row()])
                if cur.isValid() and self.model.idx[cur.row()] != self.j
                else None
            )
        )
        self.table.setColumnWidth(0, 70)
        for k in range(1, 4 + len(a.keys)):
            self.table.setColumnWidth(k, 124 if k < 4 else 152)
        if len(indices):
            if self.j not in indices:
                self.j = indices[0]
            self.inspector.setVisible(not self.immersive)
            self.select(self.j)
        else:
            self.inspector.hide()

    def select(self, j):
        a = self.a
        if not a:
            return
        self.j = j = int(j)
        result = STATES[a.joint[j]] + (" *" if a.partial[j] else "")
        txt = (
            f"#{a.rows[j] + 1:,}    ·    {result}    ·    {fmt(a.x[j])},  {fmt(a.y[j])}"
        )
        self.row.setText(txt)
        self.row.setToolTip(txt + "\n" + a.root.text)
        for i, (w, name, status, value) in enumerate(self.lines):
            w.setVisible(i < len(a.keys))
            if i >= len(a.keys):
                continue
            k = a.keys[i]
            r = a.results[k]
            name.setText(rule_name(r.rule))
            status.setText(STATES[r.state[j]] + ("  (off)" if k not in a.used else ""))
            status.setStyleSheet(f"color:{COLOURS[r.state[j]]};background:transparent")
            value.setText(info(r, j))
            x, y, xu, yu = coord(r.rule)
            tip = f"{rule_name(r.rule)}   ·   {r.why(j)}\n{x} = {r.x[j]:.12g} {xu}    {y} (mapped) = {r.y[j]:.12g} {yu}\nLower {fmt(r.low[j])}    Upper {fmt(r.high[j])}"
            for wid in (name, status, value):
                wid.setToolTip(tip)
        if self.points:
            if self.cursor:
                self.cursor.remove()
                self.cursor = None
            x, y, mask = self.points
            if mask[j]:
                self.cursor = self.axes.plot(
                    x[j],
                    y[j],
                    ls="none",
                    marker="o",
                    ms=13,
                    mfc="none",
                    mec="#ffffff",
                    mew=1.4,
                    zorder=7,
                )[0]
            self.canvas.draw_idle()
        elif a.cfg.view == "Logic tree":
            from .decision_plot import tree

            tree(self.axes, a, COLOURS, "#edf2ff", SUB, "#293244", True, j)
            self.canvas.draw_idle()
        elif a.cfg.view == "Records":
            pos = np.flatnonzero(self.model.idx == j)
            if pos.size and self.table.currentIndex().row() != int(pos[0]):
                self.table.selectRow(int(pos[0]))

    def step(self, k):
        if self.a.cfg.view == "Records":
            ids = self.model.idx
            if not len(ids):
                return
            self.select(ids[(int(np.flatnonzero(ids == self.j)[0]) + k) % len(ids)])
        else:
            self.select((self.j + k) % len(self.a.rows))

    def pick(self, e):
        if not self.a or not self.points or e.inaxes is not self.axes:
            return
        x, y, mask = self.points
        idx = np.flatnonzero(mask)
        if not len(idx):
            return
        pts = self.axes.transData.transform(np.column_stack((x[idx], y[idx])))
        dist = np.hypot(pts[:, 0] - e.x, pts[:, 1] - e.y)
        if min(dist) < 16:
            self.select(idx[np.argmin(dist)])

    def store(self, rule, edit=False):
        c = self.s.decisions
        if edit:
            rules = list(c.rules)
            rules[c.focus] = rule
            self.update_plan(rules=tuple(rules))
            return
        n = len(c.rules)
        if n >= 8:
            self.message.emit("A study supports up to eight rules.")
            return
        expr = (
            conjunction(n + 1)
            if c.expression == conjunction(n)
            else f"({c.expression}) AND {NAMES[n]}"
        )
        try:
            compile_logic(expr, n + 1)
        except ValueError as e:
            self.message.emit(str(e))
            return
        self.update_plan(
            rules=(*c.rules, rule), expression=expr, focus=n, view="Boundary"
        )

    def remove(self):
        c = self.s.decisions
        if c.focus != len(c.rules) - 1:
            return
        if c.expression != conjunction(len(c.rules)) and (
            not self.a or NAMES[c.focus] in self.a.used
        ):
            self.message.emit(
                "Use All rules, then Apply before removing a referenced rule."
            )
            return
        self.update_plan(
            rules=c.rules[:-1],
            expression=conjunction(len(c.rules) - 1)
            if c.expression == conjunction(len(c.rules))
            else c.expression,
            focus=max(0, c.focus - 1),
        )

    def copy_bounds(self):
        if (
            self.s.decisions.rules
            and QMessageBox.question(
                self,
                "Copy active constraints",
                "Replace the current decision rules with the active constraints?",
            )
            != QMessageBox.Yes
        ):
            return
        self.load(initial(self.s))

    def open_hdms(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open HDMS export", "", "HDMS (analysis.json)"
        )
        if path:
            try:
                self.create.emit(decision_io.from_hdms(path))
            except Exception as e:  # noqa: BLE001 - file errors leave the study intact
                QMessageBox.warning(self, "HDMS", str(e))

    def import_table(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select HEPData table", "", "Data table (*.yaml *.yml *.json)"
        )
        if path:
            try:
                name, b, _ = read_file(path)
                self.map_table(name, b)
            except Exception as e:  # noqa: BLE001 - show file error
                QMessageBox.warning(self, "HEPData", str(e))

    def map_table(self, name, raw, existing=None):
        dialog = TableDialog(self, name, raw, existing)
        if dialog.exec() == QDialog.Accepted:
            if dialog.study:
                self.create.emit(dialog.study)
            else:
                self.store(dialog.result_rule, existing is not None)
        dialog.deleteLater()

    def edit_rule(self):
        t = self.s.decisions.rules[self.s.decisions.focus]
        if isinstance(t, Reference):
            self.map_table(t.file, t.raw, t)
        else:
            self.edit_native(test=t)

    def edit_native(self, test=None, curve=None):
        dialog = Edit(self, test, curve)
        if dialog.exec() == QDialog.Accepted:
            self.store(dialog.output, test is not None)
        dialog.deleteLater()

    def subset(self):
        if self.ready():
            try:
                self.create.emit(decision_io.passing(self.s, self.a))
            except Exception as e:  # noqa: BLE001 - original retained on error
                QMessageBox.warning(self, "Decision Studio", str(e))
