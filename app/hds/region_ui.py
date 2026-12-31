# SPDX-License-Identifier: GPL-3.0-only
"""Regions page. Definitions live with the study. Changes never mutate other filters."""

from dataclasses import replace
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from .center import Mark, Title
from .center import panel as metric_panel
from .inspector import Inspector
from .region_io import import_rules
from .region_plot import COLORS, draw
from .regions import (
    LABELS,
    MAX_CUTS,
    MAX_REGIONS,
    Flow,
    Region,
    Rule,
    from_cuts,
    initial,
    selected_study,
)
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    font,
    label,
    line,
    stack,
    symbol,
)
from .widgets import FilterDialog


def flexible(w):
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.setMinimumWidth(0)
    return w


def fill(box, items, index):
    box.blockSignals(True)
    box.clear()
    box.addItems(items)
    box.setCurrentIndex(index)
    box.blockSignals(False)


def percent(n):
    return "—" if n is None else f"{n:.1%}"


def configure(t):
    t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    t.setShowGrid(False)
    t.setWordWrap(False)
    t.setTextElideMode(Qt.ElideRight)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(33)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.horizontalHeader().setFixedHeight(31)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)


def cell(t, i, j, txt, color=TEXT, tip=""):
    a = QTableWidgetItem(str(txt))
    a.setToolTip(tip or str(txt))
    a.setForeground(QColor(color))
    t.setItem(i, j, a)
    return a


class Fraction(QWidget):
    def __init__(self, fraction):
        super().__init__()
        self.f = fraction
        self.setToolTip("Fraction of all source rows that still pass")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(font(12, True))
        p.setPen(QColor(MINT))
        p.drawText(
            10, 0, 56, self.height(), Qt.AlignVCenter | Qt.AlignLeft, percent(self.f)
        )
        width = max(self.width() - 79, 0)
        y = (self.height() - 6) // 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#283242"))
        p.drawRoundedRect(70, y, width, 6, 3, 3)
        p.setBrush(QColor(MINT))
        p.drawRoundedRect(70, y, round(self.f * width), 6, 3, 3)
        p.end()


ROOT_INDEX = QModelIndex()


class Audit(QAbstractTableModel):
    def __init__(self, f, mode):
        super().__init__()
        self.f = f
        self.ids = (
            np.arange(f.src.size) if mode == 0 else np.flatnonzero(f.code == mode - 1)
        )
        self.names = [
            "Row",
            "Decision",
            *[f.region.rules[i].label for i in f.enabled],
            *f.src.raw.columns,
        ]
        self.cols = list(f.src.raw)

    def headerData(self, i, ori, role=Qt.DisplayRole):
        if ori == Qt.Horizontal and role in (Qt.ToolTipRole, Qt.DisplayRole):
            return self.names[i]

    def rowCount(self, p=ROOT_INDEX):
        return 0 if p.isValid() else len(self.ids)

    def columnCount(self, p=ROOT_INDEX):
        return 0 if p.isValid() else len(self.names)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or role not in (
            Qt.DisplayRole,
            Qt.ToolTipRole,
            Qt.ForegroundRole,
        ):
            return
        row = int(self.ids[index.row()])
        j = index.column()
        if j == 0:
            return str(row + 1) if role != Qt.ForegroundRole else QColor(SUB)
        if j < 2 + len(self.f.tests):
            code = self.f.code[row] if j == 1 else self.f.tests[j - 2][row]
            return LABELS[code] if role != Qt.ForegroundRole else QColor(COLORS[code])
        if role != Qt.ForegroundRole:
            return self.cols[j - 2 - len(self.f.tests)][row]


class Details(StudioDialog):
    def __init__(self, f, row, parent):
        super().__init__(parent)
        self.setWindowTitle("Review source record")
        self.resize(min(800, parent.width() - 20), min(640, parent.height() - 15))
        l = QVBoxLayout(self)
        l.setContentsMargins(18, 16, 18, 16)
        l.setSpacing(9)
        l.addWidget(
            label(
                f"Source row {row + 1:,}    /    {LABELS[f.code[row]]}",
                18,
                COLORS[f.code[row]],
                True,
            )
        )
        t = QTableWidget(len(f.tests), 3)
        configure(t)
        t.setHorizontalHeaderLabels(["Active condition", "Value", "Decision"])
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.setColumnWidth(1, 200)
        t.setColumnWidth(2, 115)
        for i, j in enumerate(f.enabled):
            r = f.region.rules[j]
            c = f.tests[i][row]
            cell(t, i, 0, r.label)
            cell(t, i, 1, f.src.raw.item(row, r.name) or "—")
            cell(t, i, 2, LABELS[c], COLORS[c])
        if f.tests:
            l.addWidget(t, 2)
        l.addWidget(label("Original fields & observables", 13, TEXT, True))
        a = QTableWidget(f.src.raw.width, 2)
        configure(a)
        a.setHorizontalHeaderLabels(["Column", "Value"])
        a.setColumnWidth(0, 236)
        a.horizontalHeader().setStretchLastSection(True)
        for i, (name, value) in enumerate(
            zip(f.src.raw.columns, f.src.raw.row(row), strict=True)
        ):
            cell(a, i, 0, name, SUB)
            cell(a, i, 1, value)
        l.addWidget(a, 3)
        close = btn("Close", kind="border")
        close.clicked.connect(self.accept)
        l.addWidget(close, 0, Qt.AlignRight)


class RegionView(QWidget):
    create = Signal(object)
    message = Signal(str)

    def __init__(self, menu):
        super().__init__()
        self.s = None
        self.flow = None
        self.plane = None
        self.mode = 0
        self.sizing = QTimer(self)
        self.sizing.setSingleShot(True)
        self.sizing.timeout.connect(self.plot)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        main, self.body = stack(True, (20, 17, 20, 0), 12)
        root.addWidget(main, 1)
        self.side = Inspector(8)
        col = self.side.form
        self.side.set_panel_width(299)
        root.addWidget(self.side)
        scroll = QScrollArea()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        col.addWidget(scroll)
        inner, self.form = stack(True, (16, 14, 16, 14), 10)
        scroll.setWidget(inner)
        self.sidebar(menu)
        self.header()
        self.chart()
        self.table()

    def sidebar(self, menu):
        l = self.form
        row, h = stack(False, 0, 3)
        h.addWidget(label("STUDY", 11, MUTE, True, 1.35))
        h.addStretch()
        ex = btn(" Examples", "library", "Open an example", size=27, isize=15)
        from .discovery import bind_examples
        bind_examples(ex, menu)
        h.addWidget(ex)
        self.open = btn("", "folder", "Open project   ·   Ctrl+Shift+O", size=27)
        self.save = btn(
            "", "save", "Save all regions and source data   ·   Ctrl+S", size=27
        )
        h.addWidget(self.open)
        h.addWidget(self.save)
        l.addWidget(row)
        row, h = stack(False, 0, 4)
        self.sources = Combo()
        h.addWidget(self.sources, 1)
        self.close_btn = btn("", "close", "Close this study   ·   Ctrl+W", size=26)
        h.addWidget(self.close_btn)
        l.addWidget(row)
        self.scope = label("", 11, SUB)
        l.addWidget(self.scope)
        l.addWidget(line())
        row, h = stack(False, 0, 7)
        h.addWidget(symbol("regions", MINT, 17))
        h.addWidget(label("Named regions", 14, TEXT, True, -0.25))
        h.addStretch()
        self.manage = btn(
            " Manage",
            "adjust",
            "Rename, import, copy filters or remove",
            size=27,
            isize=15,
        )
        self.manage.clicked.connect(self.options)
        h.addWidget(self.manage)
        l.addWidget(row)
        self.choice = Combo()
        self.choice.currentIndexChanged.connect(self.switch)
        l.addWidget(self.choice)
        row, h = stack(False, 0, 6)
        self.add = btn(" New", "plus", "Start an empty region", "tiny", 30, 15)
        self.add.clicked.connect(lambda: self.name_dialog("new"))
        self.copy = btn(" Duplicate", "copy", "Copy all constraints", "tiny", 30, 15)
        self.copy.clicked.connect(lambda: self.name_dialog("copy"))
        h.addWidget(self.add, 1)
        h.addWidget(self.copy, 1)
        l.addWidget(row)
        l.addWidget(line())
        row, h = stack(False, 0, 7)
        h.addWidget(symbol("filter", LAV, 17))
        h.addWidget(label("Constraints", 14, TEXT, True, -0.2))
        h.addStretch()
        self.plus = btn(
            " Add cut",
            "plus",
            "Append a numeric constraint   ·   Ctrl+L",
            "action",
            29,
            15,
            LAV,
        )
        self.plus.clicked.connect(lambda: self.edit())
        h.addWidget(self.plus)
        l.addWidget(row)
        self.rulebox, self.list = stack(gap=6)
        l.addWidget(self.rulebox)
        note = label(
            "All active conditions must pass. Missing or nonfinite values require review.",
            11,
            SUB,
        )
        note.setWordWrap(True)
        l.addWidget(note)
        l.addWidget(line())
        row, h = stack(False, 0, 7)
        h.addWidget(symbol("axes", "#81ccff", 17))
        h.addWidget(label("Projection", 14, TEXT, True, -0.2))
        h.addStretch()
        self.swap = btn("", "swap", "Swap axis fields and scales", size=25)
        self.swap.clicked.connect(self.swap_axes)
        h.addWidget(self.swap)
        l.addWidget(row)
        self.axes = []
        self.logs = []
        for k in ("X", "Y"):
            row, h = stack(False, 0, 5)
            h.addWidget(label(k, 12, SUB, True))
            box = Combo()
            box.setFixedHeight(33)
            box.currentIndexChanged.connect(self.remap)
            h.addWidget(box, 1)
            self.axes.append(box)
            log = btn("Log", hint=f"Logarithmic {k} axis", kind="tiny", size=32)
            log.setCheckable(True)
            log.clicked.connect(self.remap)
            h.addWidget(log)
            self.logs.append(log)
            l.addWidget(row)
        l.addStretch()
        self.load_btn = btn(
            " Import rules",
            "folder",
            "Add a region from an exported rules.json",
            "border",
            34,
        )
        self.load_btn.clicked.connect(self.load_rules)
        l.addWidget(self.load_btn)

    def header(self):
        row, h = stack(False, 0, 8)
        h.addWidget(Mark(8))
        self.title = flexible(Title())
        h.addWidget(self.title, 1)
        self.use = btn(
            " Use selection",
            "arrow",
            "New study with passing rows as its current selection",
            "primary",
            36,
        )
        self.use.clicked.connect(self.use_selection)
        h.addWidget(self.use)
        self.body.addWidget(row)
        self.stats, h = stack(False, 0, 6)
        self.totals = []
        for j, (t, c) in enumerate(
            zip(("Source rows", *LABELS), (TEXT, *COLORS), strict=True)
        ):
            part, v = metric_panel(c, True, (9, 7, 6, 7), 3)
            v.addWidget(flexible(label(t.upper(), 10, MUTE, True, 0.5)))
            n = label("0", 21, c, True, -0.45)
            self.totals.append(n)
            v.addWidget(flexible(n))
            h.addWidget(part, 1)
        self.body.addWidget(self.stats)

    def chart(self):
        box, v = stack(True, (13, 9, 13, 8), 3, "card")
        row, h = stack(False, 0, 6)
        self.diagram = btn(
            " Plot", "scatter", "Overlay all four populations", size=28, isize=15
        )
        self.records = btn(
            " Records", "table", "Review individual decisions", size=28, isize=15
        )
        for i, button in enumerate((self.diagram, self.records)):
            button.setCheckable(True)
            button.clicked[bool].connect(lambda _, i=i: self.view(i))
            h.addWidget(button)
        self.diagram.setChecked(True)
        h.addStretch()
        self.legend, k = stack(False, 0, 13)
        for g, name, c in zip(("●", "×", "◇", "▲"), LABELS, COLORS, strict=True):
            k.addWidget(label(g + "  " + name, 12, c, True))
        h.addWidget(self.legend)
        self.selector = Combo()
        self.selector.addItems(["All records", *LABELS])
        self.selector.setFixedSize(159, 28)
        self.selector.currentIndexChanged.connect(self.audit)
        self.selector.hide()
        h.addWidget(self.selector)
        v.addWidget(row)
        self.display = QStackedWidget()
        self.fig = Figure(dpi=100, facecolor="#111520")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.canvas.mpl_connect("resize_event", lambda e: self.sizing.start(90))
        self.display.addWidget(self.canvas.pane())
        self.rows = QTableView()
        configure(self.rows)
        self.rows.doubleClicked.connect(
            lambda i: self.inspect(int(self.rows.model().ids[i.row()]))
        )
        self.display.addWidget(self.rows)
        v.addWidget(self.display, 1)
        self.info = flexible(label("", 11, SUB))
        v.addWidget(self.info)
        self.body.addWidget(box, 5)

    def table(self):
        box, v = stack(True, (13, 9, 13, 7), 6, "card")
        row, h = stack(False, 0, 10)
        h.addWidget(label("Cutflow", 15, TEXT, True, -0.3))
        self.num = label("", 12, SUB)
        h.addWidget(self.num)
        h.addStretch()
        self.foot = label("Step relative to previous survivors", 11, SUB)
        h.addWidget(self.foot)
        v.addWidget(row)
        self.grid = QTableWidget(0, 6)
        configure(self.grid)
        self.grid.setHorizontalHeaderLabels(
            ["Condition", "Pass", "New fail", "To review", "Step", "Total efficiency"]
        )
        self.grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.grid.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.grid.setColumnWidth(1, 72)
        self.grid.setColumnWidth(2, 83)
        self.grid.setColumnWidth(3, 95)
        self.grid.setColumnWidth(4, 79)
        self.grid.cellDoubleClicked.connect(
            lambda i, _: (
                self.edit(self.flow.enabled[i]) if i < len(self.flow.enabled) else None
            )
        )
        v.addWidget(self.grid, 1)
        self.flow_card = box
        self.body.addWidget(box, 3)

    def show_study(self, s, names, index):
        self.s = s
        if s.regions is None:
            try:
                s.regions = initial(s)
            except ValueError:
                s.regions = initial(replace(s, cuts=[]))
                self.warn(
                    "These study filters exceed region limits. A new empty region is active."
                )
        fill(self.sources, names, index)
        self.close_btn.setEnabled(len(names) > 1)
        self.scope.setText(f"Full source    ·    {s.src.size:,} unweighted rows")
        self.set_book(s.regions)

    def set_book(self, b):
        try:
            b.check(self.s.src)
        except ValueError as e:
            self.warn(str(e))
            return
        self.s.regions = b
        f = self.flow = Flow(self.s.src, b.region)
        self.title.setText(b.region.name)
        self.title.setToolTip(b.region.name)
        fill(self.choice, [item.name for item in b.items], b.active)
        self.add.setEnabled(len(b.items) < MAX_REGIONS)
        self.copy.setEnabled(self.add.isEnabled())
        self.plus.setEnabled(len(b.region.rules) < MAX_CUTS)
        self.load_btn.setEnabled(self.add.isEnabled())
        self.use.setEnabled(bool(f.steps))
        for widget, n in zip(self.totals, (self.s.src.size, *f.totals), strict=True):
            widget.setText(f"{n:,}")
        self.axis_controls()
        self.rule_list()
        self.fill_grid()
        self.view(self.mode)

    def axis_controls(self):
        b = self.s.regions
        cols = self.s.src.numeric.columns
        for j, (k, log) in enumerate(((b.x, b.logx), (b.y, b.logy))):
            fill(
                self.axes[j],
                cols if j else ["Source row", *cols],
                (cols.index(k) + (1 - j)) if k is not None else 0,
            )
            self.logs[j].setChecked(log)
        self.swap.setEnabled(b.x is not None)

    def remap(self):
        i = self.axes[0].currentIndex()
        self.s.regions = replace(
            self.s.regions,
            x=self.s.src.numeric.columns[i - 1] if i else None,
            y=self.axes[1].currentText(),
            logx=self.logs[0].isChecked(),
            logy=self.logs[1].isChecked(),
        )
        self.swap.setEnabled(bool(i))
        if not self.mode:
            self.plot()

    def swap_axes(self):
        b = self.s.regions
        if b.x is None:
            return
        self.s.regions = replace(b, x=b.y, y=b.x, logx=b.logy, logy=b.logx)
        self.axis_controls()
        if not self.mode:
            self.plot()

    def rule_list(self):
        while self.list.count():
            old = self.list.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.controls = []
        for i, r in enumerate(self.flow.region.rules):
            row, h = stack(False, (4, 3, 2, 3), 3, "tool")
            enable = btn(
                "",
                "check" if r.enabled else "plus",
                "Disable rule" if r.enabled else "Enable rule",
                size=24,
                isize=16,
                color=MINT if r.enabled else MUTE,
            )
            enable.clicked[bool].connect(lambda _, i=i: self.action(i, "toggle"))
            h.addWidget(enable)
            field = btn(" ", hint=r.label + "    ·    Edit", size=44)
            field.setStyleSheet("padding:0")
            field.setAccessibleName("Edit " + r.label)
            vl = QVBoxLayout(field)
            vl.setContentsMargins(3, 0, 1, 0)
            vl.setSpacing(0)
            for t, size, c in [(r.name, 13, TEXT), (f"{r.op}  {r.text}", 12, MINT)]:
                txt = flexible(label(t, size, c if r.enabled else MUTE, size == 13))
                txt.setAttribute(Qt.WA_TransparentForMouseEvents)
                vl.addWidget(txt)
            field.clicked[bool].connect(lambda _, i=i: self.edit(i))
            h.addWidget(field, 1)
            order = btn("", "adjust", "Reorder, edit or remove", size=27, isize=16)
            order.clicked[bool].connect(lambda _, i=i, w=order: self.rule_options(i, w))
            h.addWidget(order)
            self.controls.append((enable, field, order))
            self.list.addWidget(row)
        if not self.controls:
            self.list.addWidget(label("No cuts. All source rows pass.", 12, SUB))

    def fill_grid(self):
        f = self.flow
        self.num.setText(
            f"{len(f.steps)} active    ·    {len(f.ids):,} / {f.src.size:,} pass"
        )
        self.grid.clearContents()
        self.grid.setRowCount(len(f.steps))
        for i, d in enumerate(f.steps):
            r = f.region.rules[d["rule"] - 1]
            cell(
                self.grid,
                i,
                0,
                r.label,
                TEXT,
                r.label + "    ·    Double-click to edit",
            )
            cell(self.grid, i, 1, f"{d['passed']:,}", MINT)
            cell(
                self.grid,
                i,
                2,
                f"{d['new_fail']:,}",
                COLORS[1] if d["new_fail"] else SUB,
                "New failures among previous survivors",
            )
            cell(
                self.grid,
                i,
                3,
                f"{d['new_review']:,}",
                COLORS[2] if d["new_review"] else SUB,
                "New missing values among previous survivors",
            )
            cell(self.grid, i, 4, percent(d["efficiency"]), SUB)
            self.grid.setCellWidget(i, 5, Fraction(d["acceptance"]))
        self.grid.scrollToTop()
        self.size_grid()

    def size_grid(self):
        height = self.grid.verticalHeader().defaultSectionSize()
        budget = max(4, (self.height() - 560) // (height * 2))
        n = min(budget, self.grid.rowCount())
        self.flow_card.setFixedHeight(78 + height * n)

    def view(self, mode):
        self.mode = mode
        self.diagram.setChecked(not mode)
        self.records.setChecked(bool(mode))
        self.legend.setVisible(not mode)
        self.selector.setVisible(bool(mode))
        self.display.setCurrentIndex(mode)
        if mode:
            self.audit()
        else:
            self.rows.setModel(None)
            self.plot()

    def plot(self):
        if not self.flow or self.mode or not self.isVisible():
            return
        self.plane = draw(self.fig, self.s, self.flow)
        self.canvas.draw_idle()
        n = int(self.plane[-1].sum())
        self.info.setText(
            f"  {n:,} / {self.s.src.size:,} plotted     ·     Click a point to inspect     ·     Dashed lines mark axis cuts"
        )

    def showEvent(self, event):
        super().showEvent(event)
        self.sizing.start(55)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "grid"):
            return
        narrow = self.width() < 1150
        small = self.height() < 720
        self.side.set_panel_width(258 if narrow else 299)
        self.body.setSpacing(6 if small else 12)
        self.body.setContentsMargins(
            10 if narrow else 19, 8 if small else 17, 10 if narrow else 19, 0
        )
        self.form.setContentsMargins(
            12 if narrow else 16, 9 if small else 14, 12 if narrow else 16, 10
        )
        self.form.setSpacing(7 if small else 11)
        self.title.setFont(font(17 if narrow else 22, True, -0.5))
        self.grid.verticalHeader().setDefaultSectionSize(27 if small else 35)
        self.size_grid()
        for j, width in enumerate([0, 67, 76, 86, 72]):
            if j:
                self.grid.setColumnWidth(j, width if narrow else width + 10)
        self.grid.setFont(font(11 if narrow else 13))
        self.grid.horizontalHeader().setFont(font(11 if narrow else 12, True))
        self.foot.setVisible(not narrow or self.width() > 1010)
        self.sizing.start(90)

    def audit(self):
        if not self.flow or not self.mode:
            return
        model = Audit(self.flow, self.selector.currentIndex())
        self.rows.setModel(model)
        self.rows.setColumnWidth(0, 79)
        self.rows.setColumnWidth(1, 143)
        for j, col in enumerate(model.names[2:], 2):
            self.rows.setColumnWidth(j, min(265, max(145, 10 * len(col) + 25)))
        self.info.setText(
            f"  {len(model.ids):,} rows    ·    Double-click for full details    ·    Display filter only"
        )

    def pick(self, event):
        if not self.plane or event.button != 1:
            return
        ax, x, y, ok = self.plane
        if ax is None or event.inaxes is not ax:
            return
        ids = np.flatnonzero(ok)
        p = ax.transData.transform(np.column_stack((x[ids], y[ids])))
        distances = np.hypot(p[:, 0] - event.x, p[:, 1] - event.y)
        j = int(np.argmin(distances))
        if distances[j] < 12:
            self.inspect(int(ids[j]))

    def inspect(self, row):
        d = Details(self.flow, row, self)
        d.exec()
        d.deleteLater()

    def warn(self, text):
        QMessageBox.warning(self, "Regions", text)

    def switch(self, i):
        if self.s and i >= 0:
            self.set_book(replace(self.s.regions, active=i))

    def name_dialog(self, mode):
        b = self.s.regions
        old = b.region.name
        title, proposal = {
            "new": ("New region", "Region"),
            "copy": ("Duplicate region", old),
            "rename": ("Rename region", old),
            "filters": ("Copy study filters", "Study filters"),
        }[mode]
        name, ok = QInputDialog.getText(
            self,
            title,
            "Region name",
            text=proposal if mode == "rename" else b.unique(proposal),
        )
        if not ok:
            return
        name = name.strip()
        if mode == "rename":
            self.set_book(b.edit(replace(b.region, name=name)))
        elif mode == "filters":
            self.set_book(b.append(from_cuts(name, self.s.cuts)))
        else:
            self.set_book(
                b.append(Region(name, b.region.rules if mode == "copy" else ()))
            )

    def options(self):
        b = self.s.regions
        menu = QMenu(self)
        rename = menu.addAction("Rename region…")
        filters = menu.addAction(f"Copy current study filters ({len(self.s.cuts)})…")
        filters.setEnabled(bool(self.s.cuts) and self.add.isEnabled())
        delete = menu.addAction("Remove region…")
        delete.setEnabled(len(b.items) > 1)
        choice = menu.exec(self.manage.mapToGlobal(self.manage.rect().bottomRight()))
        if choice == rename:
            self.name_dialog("rename")
        if choice == filters:
            self.name_dialog("filters")
        if (
            choice == delete
            and QMessageBox.question(
                self, "Remove region", "Remove the selected region and its constraints?"
            )
            == QMessageBox.Yes
        ):
            self.set_book(b.remove())
        menu.deleteLater()

    def rule_options(self, i, button):
        menu = QMenu(self)
        actions = []
        for key, text, enabled in [
            ("edit", "Edit…", True),
            ("up", "Move up", i > 0),
            ("down", "Move down", i + 1 < len(self.controls)),
            ("remove", "Remove", True),
        ]:
            a = menu.addAction(text)
            a.setEnabled(enabled)
            actions.append((a, key))
        chosen = menu.exec(button.mapToGlobal(button.rect().bottomRight()))
        menu.deleteLater()
        for a, key in actions:
            if chosen == a:
                self.action(i, key)

    def update_rules(self, rules):
        b = self.s.regions
        self.set_book(b.edit(replace(b.region, rules=tuple(rules))))

    def action(self, i, key):
        rules = list(self.flow.region.rules)
        if key == "edit":
            return self.edit(i)
        if key == "toggle":
            rules[i] = replace(rules[i], enabled=not rules[i].enabled)
        elif key == "remove":
            rules.pop(i)
        elif key in ("up", "down"):
            j = i + (-1 if key == "up" else 1)
            if not 0 <= j < len(rules):
                return
            rules[i], rules[j] = rules[j], rules[i]
        self.update_rules(rules)

    def edit(self, i=None):
        rules = list(self.flow.region.rules)
        if i is None and len(rules) >= MAX_CUTS:
            return
        tmp = replace(
            self.s,
            cuts=[r.cut for j, r in enumerate(rules) if r.enabled and j != i],
            focus=None,
        )
        tmp.x, tmp.y = self.s.regions.x, self.s.regions.y
        if i is not None:
            tmp.cuts.append(rules[i].cut)
        tmp.refresh()
        d = FilterDialog(tmp, self, None if i is None else len(tmp.cuts) - 1)
        d.setWindowTitle("Region constraint")
        d.apply.setText(
            "Apply & enable" if i is not None and not rules[i].enabled else "Apply cut"
        )
        if d.exec() == QDialog.Accepted:
            r = Rule(d.cut.name, d.cut.op, d.cut.text.strip())
            if i is None:
                rules.append(r)
            else:
                rules[i] = r
            self.update_rules(rules)
        d.deleteLater()

    def load_rules(self):
        p, _ = QFileDialog.getOpenFileName(
            self, "Add rules to this study", str(Path.home()), "Region rules (*.json)"
        )
        if not p:
            return
        try:
            b = import_rules(self.s, p)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
        ) as e:
            self.warn(str(e))
            return
        self.set_book(b)
        self.message.emit(
            "Rules imported   ·   Verify column units and conventions before interpretation"
        )

    def use_selection(self):
        target = selected_study(self.s)
        self.create.emit(target)
        self.message.emit(
            f"Independent selection    ·    {len(target.ids):,} passing rows    ·    Original study unchanged"
        )
