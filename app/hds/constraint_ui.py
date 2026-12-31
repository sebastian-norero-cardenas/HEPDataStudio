# SPDX-License-Identifier: GPL-3.0-only
"""Constraint inspector. Config changes are applied atomically, including the preview."""

import json
from dataclasses import replace
from pathlib import Path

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
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from .center import Mark, Title, ViewTab
from .center import panel as metric_panel
from .constraint_io import hcs, hdms, subset
from .constraint_plot import draw
from .constraints import (
    COLORS,
    MODES,
    PALETTE,
    REASONS,
    STATES,
    UNITS,
    VIEWS,
    Assessment,
    Config,
    Test,
    catalogue,
    custom,
    initial,
)
from .inspector import Chapter, Inspector
from .press import csv_input
from .project import require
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


def combo(seq=(), value=None):
    b = Combo()
    b.setFixedHeight(31)
    b.addItems(list(seq))
    if value is not None:
        b.setCurrentText(value)
    return b


def small(t):
    a = label(t, 11, MUTE, True, 0.8)
    return a


def wrap(t="", color=SUB):
    a = label(t, 12, color)
    a.setWordWrap(True)
    a.setMinimumWidth(1)
    return a


def field(t):
    a = QLineEdit(t)
    a.setFixedHeight(31)
    return a


def free(w):
    w.setMinimumWidth(0)
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    return w


def value(v):
    return f"{v:.6g}" if np.isfinite(v) else "—"


class Edit(StudioDialog):
    def __init__(self, parent, test=None, curve=None, table=None):
        super().__init__(parent)
        self.setWindowTitle("Map constraint")
        self.resize(530, min(710, self.screen().availableGeometry().height() - 50))
        self.src = parent.s.src
        self.table = table
        self.test = test
        self.curve = c = test.curve if test else curve
        self.output = None
        names = self.src.numeric.columns
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 16, 19, 15)
        layout.addWidget(
            label(c.name if c else "Import a reference curve", 19, TEXT, True)
        )
        area = QScrollArea()
        area.setWidgetResizable(True)
        page, p = stack(True, (0, 8, 12, 8), 10)
        area.setWidget(page)
        layout.addWidget(area, 1)

        def form():
            f = QFormLayout()
            f.setHorizontalSpacing(16)
            f.setVerticalSpacing(6)
            p.addLayout(f)
            return f

        if c:
            p.addWidget(wrap(c.ref + "   ·   " + c.cl + "   ·   " + c.assumption))
            p.addWidget(
                wrap(
                    f"{c.source}   ·   {len(c.x)} nodes   ·   {c.span[0]:.6g} – {c.span[1]:.6g} {c.xu}",
                    MINT,
                )
            )
        else:
            keys, _, fn, _ = table
            p.addWidget(wrap(fn))
            f = form()
            self.name = field(Path(fn).stem[:50])
            self.cx = combo(keys)
            self.cy = combo(keys, keys[1])
            self.cxu = combo(UNITS)
            self.cyu = combo(UNITS)
            self.ref = field("")
            self.ref.setPlaceholderText("Paper, DOI or analysis version")
            self.hyp = field("")
            self.hyp.setPlaceholderText("Observable, assumptions and validity")
            self.cl = field("")
            self.cl.setPlaceholderText("Optional, e.g. 90% observed")
            for name, w in [
                ("Name", self.name),
                ("Curve X", self.cx),
                ("X unit", self.cxu),
                ("Curve Y", self.cy),
                ("Y unit", self.cyu),
                ("Reference", self.ref),
                ("Assumptions", self.hyp),
                ("Confidence", self.cl),
            ]:
                f.addRow(name, w)
        p.addWidget(line())
        p.addWidget(small("STUDY COLUMNS"))
        f = form()

        def best(options, default):
            return next((k for k in options if k in names), default)

        self.x = combo(names, test.x if test else best(("mass_GeV", "Mdm"), names[0]))
        self.y = combo(
            names,
            test.y
            if test
            else best(("SI_mean_pb", "sigma_pb"), names[min(1, len(names) - 1)]),
        )
        self.xu = combo(UNITS, test.xu if test else c.xu if c else "1")
        self.yu = combo(
            UNITS,
            test.yu
            if test
            else "pb"
            if c and c.native and self.y.currentText().endswith("_pb")
            else c.yu
            if c
            else "1",
        )
        self.weight = combo(["None"] + names)
        self.gate = combo(["None"] + names)
        for box, key in (
            (
                self.weight,
                test.weight if test else "fraction" if c and c.native else "",
            ),
            (
                self.gate,
                test.gate if test else "SI_applicable" if c and c.native else "",
            ),
        ):
            if key in names:
                box.setCurrentIndex(names.index(key) + 1)
        self.mode = combo(c.modes if c else MODES, test.mode if test else None)
        self.op = combo(
            ["≤"] if c and c.native else ["≤", "≥", "<", ">"], test.op if test else None
        )
        for name, w in [
            ("Source X", self.x),
            ("Source X unit", self.xu),
            ("Source Y", self.y),
            ("Source Y unit", self.yu),
            ("Fraction × Y", self.weight),
            ("Valid if 1", self.gate),
            ("Keep Y  ⋯  curve", self.op),
            ("Interpolation", self.mode),
        ]:
            f.addRow(name, w)
        p.addWidget(
            wrap(
                "Use the fraction only with unscaled Y. The validity flag must equal 1. Without a flag, you assume the bound applies to every row. Values outside the curve domain remain in review."
            )
        )
        p.addStretch()
        self.warning = wrap("", COLORS[1])
        layout.addWidget(self.warning)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.commit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def commit(self):
        try:
            c = self.curve or custom(
                self.table,
                [self.cx.currentText(), self.cy.currentText()],
                self.name.text().strip(),
                self.cxu.currentText(),
                self.cyu.currentText(),
                self.ref.text().strip(),
                self.hyp.text().strip(),
                self.cl.text().strip(),
            )

            def option(b):
                return b.currentText() if b.currentIndex() else ""

            self.output = Test(
                c,
                self.x.currentText(),
                self.y.currentText(),
                self.xu.currentText(),
                self.yu.currentText(),
                self.op.currentText(),
                self.mode.currentText(),
                option(self.weight),
                option(self.gate),
            ).check(self.src)
            self.accept()
        except Exception as e:  # noqa: BLE001 - present data and drawing failures in the dialog
            self.warning.setText(str(e))


class Rows(QAbstractTableModel):
    def __init__(self, a, indices, parent):
        super().__init__(parent)
        self.a = a
        self.ids = indices
        self.titles = [
            "Row",
            "Joint",
            "X",
            "Value",
            "Bound",
            "Ratio",
            "Selected test",
        ] + [r.test.curve.name for r in a.results.values()]

    def rowCount(self, parent=None):
        return len(self.ids)

    def columnCount(self, parent=None):
        return len(self.titles)

    def headerData(self, k, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.titles[k]

    def data(self, index, role):
        if not index.isValid():
            return None
        j = self.ids[index.row()]
        i = index.column()
        a = self.a
        r = a.current
        if role == Qt.ForegroundRole and (i == 1 or i >= 6):
            return QColor(
                COLORS[
                    a.joint[j]
                    if i == 1 or not r
                    else (r if i == 6 else list(a.results.values())[i - 7]).state[j]
                ]
            )
        if role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        if i == 0:
            return str(a.rows[j] + 1)
        if i == 1:
            return STATES[a.joint[j]]
        if not r:
            return "—"
        if i >= 7:
            return STATES[list(a.results.values())[i - 7].state[j]]
        if i == 6:
            return REASONS[r.reason[j]]
        v = (r.x, r.y, r.limit, r.ratio)[i - 2][j]
        return str(v) if role == Qt.ToolTipRole else value(v)


class Constraints(QWidget):
    message = Signal(str)
    create = Signal(object)
    publish = Signal()
    locate = Signal(int)

    def __init__(self, examples):
        super().__init__()
        self.s = None
        self.a = None
        self.j = 0
        self.immersive = False
        self.marker = None
        self.cursor_x = None
        self.busy = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        body, b = stack(True, (17, 14, 17, 12), 11)
        layout.addWidget(body, 1)
        top, t = stack(False, 0, 6)
        t.addWidget(Mark(13))
        t.addWidget(Title("Constraints"))
        t.addStretch()
        self.sources = combo()
        self.sources.setMaximumWidth(280)
        t.addWidget(self.sources, 2)
        self.transfer = btn(
            " Plot Studio",
            "studio",
            "Design the point comparison",
            "action",
            30,
            15,
            MINT,
        )
        self.transfer.clicked.connect(self.publish)
        t.addWidget(self.transfer)
        self.big = btn("", "expand", "Focus plot   ·   F11")
        self.big.clicked.connect(self.focus_mode)
        t.addWidget(self.big)
        b.addWidget(top)
        self.metrics, m = stack(False, 0, 7)
        self.cards = []
        for i, (key, color) in enumerate(zip(STATES, COLORS)):
            card, l = metric_panel(color, True, (9, 6, 9, 7), 3)
            heading = free(
                label(
                    ("●  ", "×  ", "◇  ", "+  ")[i] + key.upper(), 10, color, True, 0.3
                )
            )
            heading.setToolTip(key)
            l.addWidget(heading)
            rr, rl = stack(False, 0, 5)
            num = free(label("0", 23, color, True, -0.4))
            pct = label("", 12, SUB)
            rl.addWidget(num, 1)
            rl.addWidget(pct)
            l.addWidget(rr)
            bar, linebox = stack(False, 0, 0, "rail")
            bar.setFixedHeight(3)
            bar.setStyleSheet("QFrame#rail{background:#293045;}")
            fill, _ = stack()
            fill.setStyleSheet(f"background:{color}")
            linebox.addWidget(fill, 0)
            linebox.addStretch(1)
            l.addWidget(bar)
            self.cards.append((num, pct, linebox, fill))
            m.addWidget(card, 1)
        b.addWidget(self.metrics)
        pane, g = stack(True, (10, 9, 10, 6), 2, "plane")
        pane.setStyleSheet(
            "QFrame#plane{background:#111520;border:1px solid #292f41;border-radius:10px;}"
        )
        b.addWidget(pane, 1)
        row, r = stack(False, 0, 3)
        self.pages = QButtonGroup(self)
        for i, name in enumerate(VIEWS):
            button = ViewTab(name, 13, size=29)
            button.setCheckable(True)
            self.pages.addButton(button, i)
            r.addWidget(button)
        self.pages.idClicked.connect(lambda i: self.update_config(view=VIEWS[i]))
        r.addStretch()
        self.info = free(label("", 11, SUB))
        r.addWidget(self.info, 1)
        g.addWidget(row)
        self.area = QStackedWidget()
        g.addWidget(self.area, 1)
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.area.addWidget(self.canvas.pane())
        records, content = stack(True, 5, 6)
        self.filter = combo(["All decisions", *STATES])
        self.filter.currentIndexChanged.connect(self.records)
        content.addWidget(self.filter)
        self.table = QTableView()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.clicked.connect(lambda k: self.select(self.model.ids[k.row()]))
        self.table.doubleClicked.connect(
            lambda k: self.locate.emit(int(self.a.rows[self.model.ids[k.row()]]))
        )
        content.addWidget(self.table)
        self.area.addWidget(records)
        self.note = free(label("", 11, SUB))
        g.addWidget(self.note)
        self.details, dd = stack(True, (13, 10, 13, 10), 6, "inspect")
        self.details.setStyleSheet(
            "QFrame#inspect{background:#131824;border:1px solid #2a3041;border-radius:9px;}"
        )
        b.addWidget(self.details)
        row, r = stack(False, 0, 5)
        self.prev = btn("", "left", "Previous record", size=25)
        self.next = btn("", "right", "Next record", size=25)
        self.prev.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        r.addWidget(self.prev)
        r.addWidget(self.next)
        self.row_name = free(label("", 13, TEXT, True))
        r.addWidget(self.row_name, 1)
        self.original = btn(" Source row", "table", "Go to source row", size=26)
        self.original.clicked.connect(
            lambda: self.locate.emit(int(self.a.rows[self.j]))
        )
        r.addWidget(self.original)
        dd.addWidget(row)
        self.evidence = free(label("", 12, SUB))
        dd.addWidget(self.evidence)
        self.side = Inspector(13)
        scroll = self.side.scroller()
        self.side.set_panel_width(307)
        layout.addWidget(self.side)
        panel, p = stack(True, (14, 14, 14, 14), 9)
        scroll.setWidget(panel)
        row, r = stack(False, 0, 4)
        r.addWidget(small("STUDY"))
        r.addStretch()
        ex = btn(" Examples", "library", "Select a study", size=28)
        from .discovery import bind_examples
        bind_examples(ex, examples)
        r.addWidget(ex)
        self.open = btn("", "folder", "Open project", size=28)
        self.save = btn("", "save", "Save constraints", size=28)
        r.addWidget(self.open)
        r.addWidget(self.save)
        p.addWidget(row)
        self.imports = btn(
            " Import from suite", "data", "Read an HDMS or HCS export", "border"
        )
        menu = QMenu(self)
        for key, tag in [
            (0, "HDMS   ·   SI analysis.json"),
            (5, "HCS   ·   EW22 at 5 GeV"),
            (10, "HCS   ·   EW22 at 10 GeV"),
        ]:
            menu.addAction(tag).triggered[bool].connect(lambda _, k=key: self.from_suite(k))
        self.imports.setMenu(menu)
        p.addWidget(self.imports)
        p.addWidget(line())
        row, r = stack(False, 0, 4)
        r.addWidget(symbol("bounds", "#79d8ff"))
        r.addWidget(label("Active tests", 15, TEXT, True))
        r.addStretch()
        self.total = label("", 12, SUB)
        r.addWidget(self.total)
        p.addWidget(row)
        self.bank, bank = stack(True, 0, 5)
        p.addWidget(self.bank)
        self.entries = []
        for i in range(8):
            w, h = stack(False, 0, 4)
            mark = QCheckBox()
            mark.setToolTip("Include this test in the intersection")
            mark.clicked[bool].connect(lambda checked, j=i: self.toggle(j, checked))
            h.addWidget(mark)
            box = free(btn("", kind="border", size=34))
            box.setMinimumWidth(1)
            box.setMaximumWidth(1000)
            box.setCheckable(True)
            box.clicked[bool].connect(lambda _, j=i: self.activate(j))
            h.addWidget(box, 1)
            ct = label("", 12, SUB, True)
            ct.setFixedWidth(35)
            ct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            h.addWidget(ct)
            bank.addWidget(w)
            self.entries.append((w, mark, box, ct))
        self.hint = wrap(
            "Select a curve to inspect it. Counts show points outside each test."
        )
        p.addWidget(self.hint)
        row, r = stack(False, 0, 5)
        self.add = btn(
            " Library", "plus", "Add a built-in or saved curve", "action", 31
        )
        menu = QMenu(self)
        for c in catalogue():
            menu.addAction(c.name + "  ·  SI").triggered[bool].connect(
                lambda _, t=c: self.edit(curve=t)
            )
        menu.addSeparator()
        menu.addAction("Open saved constraints.json…").triggered.connect(self.library)
        self.add.setMenu(menu)
        r.addWidget(self.add, 1)
        self.csv = btn(" CSV", "folder", "Import digitized points", "border", 31)
        self.csv.clicked.connect(self.import_csv)
        r.addWidget(self.csv, 1)
        p.addWidget(row)
        p.addWidget(line())
        self.mapping, ml = stack(True, 0, 7)
        p.addWidget(self.mapping)
        row, r = stack(False, 0, 4)
        r.addWidget(small("SELECTED TEST"))
        r.addStretch()
        self.modify = btn(
            " Edit",
            "edit",
            "Edit mapping, fraction, units and operator",
            "quiet",
            25,
            14,
        )
        self.modify.clicked.connect(lambda: self.edit(test=self.a.current.test))
        r.addWidget(self.modify)
        self.remove = btn("", "trash", "Remove selected test", size=26)
        self.remove.clicked.connect(self.drop)
        r.addWidget(self.remove)
        ml.addWidget(row)
        self.title = wrap("", TEXT)
        self.title.setFont(font(15, True))
        self.caption = wrap("", MINT)
        self.mapping_text = wrap()
        self.domain = wrap()
        self.assumption = wrap()
        for w in (self.title, self.caption, self.domain, self.mapping_text):
            ml.addWidget(w)
        row, r = stack(False, 0, 6)
        r.addWidget(label("Interpolation", 12, SUB))
        self.mode = combo()
        self.mode.currentTextChanged.connect(self.set_mode)
        r.addWidget(self.mode, 1)
        ml.addWidget(row)
        ml.addWidget(self.assumption)
        p.addWidget(line())
        p.addWidget(Chapter("Projection", "axes", "#87caff"))
        self.axes = []
        self.logs = []
        for j, name in enumerate(("X", "Y")):
            row, r = stack(False, 0, 6)
            r.addWidget(label(name, 12, LAV, True))
            val = combo()
            val.currentTextChanged.connect(lambda t, k=j: self.axis(k, t))
            r.addWidget(val, 1)
            self.axes.append(val)
            flag = QCheckBox("Log")
            flag.clicked[bool].connect(lambda t, k=j: self.axis(k, t, True))
            self.logs.append(flag)
            r.addWidget(flag)
            p.addWidget(row)
        self.within = btn(
            " Open within as study",
            "arrow",
            "Open a copy of all passing rows in Scans",
            "action",
            32,
            15,
            MINT,
        )
        self.within.clicked.connect(self.passing)
        p.addWidget(self.within)
        p.addWidget(line())
        p.addWidget(
            wrap(
                "Pointwise tests only. Their intersection has no combined confidence level."
            )
        )
        p.addStretch()

    def passing(self):
        try:
            self.create.emit(subset(self.s, self.a))
        except ValueError as e:
            self.notice(e)

    def notice(self, e):
        self.message.emit(str(e))
        QMessageBox.warning(self, "Constraints", str(e))

    def edit(self, test=None, curve=None, table=None):
        d = Edit(self, test, curve, table)
        if d.exec() == QDialog.Accepted:
            tests = list(self.a.cfg.tests)
            i = self.a.cfg.focus if test else len(tests)
            tests[i : i + int(bool(test))] = [d.output]
            self.update_config(tests=tuple(tests), focus=i, view="Limits")
        d.deleteLater()

    def from_suite(self, k):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select the original export",
            "",
            "EW22 events (*.csv)" if k else "HDMS analysis (analysis.json)",
        )
        if path:
            try:
                self.create.emit(hcs(path, k) if k else hdms(path))
            except Exception as e:  # noqa: BLE001 - present data and drawing failures in the dialog
                self.notice(e)

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import digitized curve", "", "Table (*.csv *.tsv *.txt)"
        )
        if path:
            try:
                self.edit(table=csv_input(path))
            except Exception as e:  # noqa: BLE001 - present data and drawing failures in the dialog
                self.notice(e)

    def library(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select the exported catalogue", "", "Study (*.json)"
        )
        if path:
            try:
                require(
                    Path(path).stat().st_size < 8 * 1024**2,
                    "Choose a smaller catalogue.",
                )
                doc = json.loads(Path(path).read_bytes())
                require(
                    doc["format"] == "hds.constraints/1", "Choose constraints.json."
                )
                tests = Config.unpack(doc["config"]).tests
                require(1 <= len(tests) <= 8, "Empty or unsupported catalogue.")
                menu = QMenu(self)
                for t in tests:
                    c = t.curve.check()
                    menu.addAction(c.name).triggered[bool].connect(
                        lambda _, k=c: self.edit(curve=k)
                    )
                menu.exec(self.add.mapToGlobal(self.add.rect().bottomLeft()))
                menu.deleteLater()
            except Exception as e:  # noqa: BLE001 - present data and drawing failures in the dialog
                self.notice(e)

    def activate(self, i):
        self.toggle(i, True)

    def toggle(self, i, checked):
        t = list(self.a.cfg.tests)
        t[i] = replace(t[i], enabled=checked)
        focus = i if checked else next((j for j, q in enumerate(t) if q.enabled), None)
        if focus is None:
            self.entries[i][1].setChecked(True)
            self.message.emit("Keep one test active or remove the last test.")
            return
        self.update_config(tests=tuple(t), focus=focus)

    def drop(self):
        t = list(self.a.cfg.tests)
        t.pop(self.a.cfg.focus)
        if t and not any(f.enabled for f in t):
            t[0] = replace(t[0], enabled=True)
        self.update_config(
            tests=tuple(t),
            focus=next((i for i, x in enumerate(t) if x.enabled), 0),
            view=self.a.cfg.view if t else "Projection",
        )

    def axis(self, k, v, log=False):
        if not self.busy:
            self.update_config(
                **{
                    (("logx", "logy") if log else ("px", "py"))[k]: v,
                    "view": "Projection",
                }
            )

    def set_mode(self, text):
        if not self.busy and text:
            t = list(self.a.cfg.tests)
            i = self.a.cfg.focus
            t[i] = replace(t[i], mode=text)
            self.update_config(tests=tuple(t))

    def show_study(self, s, names, index):
        self.s = s
        self.cursor_x = None
        self.sources.blockSignals(True)
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(index)
        self.sources.blockSignals(False)
        self.filter.blockSignals(True)
        self.filter.setCurrentIndex(0)
        self.filter.blockSignals(False)
        self.j = int(np.searchsorted(s.ids, s.focus)) if s.focus is not None else 0
        try:
            a = Assessment(s, s.constraints or initial(s))
        except ValueError as e:
            a = Assessment(s, initial(s))
            self.notice(str(e) + " Resetting the mapping because the source changed.")
        self.refresh(a)

    def update_config(self, **edits):
        if self.busy:
            return
        old = self.a
        try:
            self.refresh(Assessment(self.s, replace(old.cfg, **edits)))
        except Exception as e:  # noqa: BLE001 - present data and drawing failures in the dialog
            self.refresh(old)
            self.notice(e)

    def refresh(self, a):
        self.busy = True
        try:
            cfg = a.cfg
            self.a = a
            n = len(a.rows)
            self.marker = None
            self.mapping.setVisible(bool(a.current))
            self.within.setEnabled(a.summary[0] > 0)
            self.within.setText(f" Open {a.summary[0]:,} within as study")
            self.transfer.setEnabled(
                bool(a.current and n and cfg.view not in ("Atlas", "Records"))
            )
            self.transfer.setToolTip(
                "Publish Limits, Ratio or Projection in Plot Studio"
            )
            self.save.setEnabled(bool(a.current))
            for i, (num, pct, bar, fill) in enumerate(self.cards):
                k = a.summary[i]
                num.setText(f"{k:,}")
                num.setToolTip(str(k))
                pct.setText(f"{100 * k / n:.1f}%" if n else "—")
                fill.setVisible(bool(k))
                bar.setStretch(0, k)
                bar.setStretch(1, n - k)
            self.total.setText(f"{len(a.results)} / {len(cfg.tests)}")
            self.hint.setText(
                "Counts show points outside each bound."
                if a.current
                else "Add a reference from the library or map X and Y to a digitized CSV."
            )
            for i, (w, check, box, ct) in enumerate(self.entries):
                w.setVisible(i < len(cfg.tests))
                if i >= len(cfg.tests):
                    continue
                t = cfg.tests[i]
                c = t.curve
                check.setChecked(t.enabled)
                box.setText(c.name)
                box.setToolTip(c.name + "   ·   " + c.ref)
                box.setChecked(i == cfg.focus)
                box.setStyleSheet(
                    "text-align:left;color:"
                    + (PALETTE[i] if t.enabled else MUTE)
                    + ";padding-left:9px;"
                )
                v = int((a.results[i].state == 1).sum()) if t.enabled else None
                ct.setText(str(v) if v is not None else "—")
                ct.setToolTip(f"{v} outside" if v is not None else "Disabled")
            for button in (self.add, self.csv):
                button.setEnabled(len(cfg.tests) < 8)
            for i, v in enumerate(VIEWS):
                self.pages.button(i).setEnabled(
                    bool(a.current or v in ("Projection", "Records"))
                )
            self.pages.button(VIEWS.index(cfg.view)).setChecked(True)
            if a.current:
                t = a.current.test
                c = t.curve
                self.title.setText(c.name + ("  ·  " + c.cl if c.cl else ""))
                self.caption.setText(c.ref)
                self.caption.setToolTip(f"{c.source}\nSHA-256  {c.sha}")
                self.mapping_text.setText(
                    f"X   {t.x}   [{t.xu}]\nY   "
                    + (t.weight + " × " if t.weight else "")
                    + f"{t.y}   [{t.yu}]\nKeep   Y {t.op} bound   [{c.yu}]"
                    + (f"\nValid   {t.gate} = 1" if t.gate else "")
                )
                self.domain.setText(
                    f"{len(c.x)} nodes   ·   {c.span[0]:.5g} – {c.span[1]:.6g} {c.xu}"
                )
                self.mode.clear()
                self.mode.addItems(t.curve.modes)
                self.mode.setCurrentText(t.mode)
                self.assumption.setText(c.assumption)
            for combo, key, check, log in zip(
                self.axes, (cfg.px, cfg.py), self.logs, (cfg.logx, cfg.logy)
            ):
                combo.clear()
                combo.addItems(self.s.src.numeric.columns)
                combo.setCurrentText(key)
                check.setChecked(log)
            self.area.setCurrentIndex(int(cfg.view == "Records"))
            self.info.setText(f"{n:,} selected")
            self.info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if cfg.view == "Records":
                self.records()
                self.note.setText(
                    "Double-click a record to locate it in Table. Values use the selected curve’s units."
                )
            else:
                self.ax, self.x, self.y, self.valid = draw(
                    self.fig, self.s, a, cfg.view
                )
                text = f"{sum(self.valid):,} drawn   ·   {n - sum(self.valid):,} omitted   /   Marker colours show the joint decision."
                if cfg.view == "Atlas":
                    text = "Reference nodes   /   All curves sharing the selected axes and units. No extrapolation."
                if not a.results:
                    text = "Map a constraint to start classifying the selected rows."
                if cfg.view == "Atlas":
                    text = "Click to compare interpolated bounds at X. Arrows step through the selected curve’s nodes."
                self.note.setText(text)
                self.note.setToolTip(text)
                self.canvas.draw_idle()
            self.s.constraints = cfg
            self.select(self.j)
            self.message.emit(
                "Atlas   ·   Dots mark the table nodes. Curves stop at the domain boundaries."
                if cfg.view == "Atlas"
                else "Constraints   ·   Click a point to inspect it   /   Review includes missing or inapplicable inputs."
                if a.results
                else "Choose an observed curve or import a reference CSV."
            )
        finally:
            self.busy = False

    def records(self, *_):
        f = self.filter.currentIndex()
        rows = (
            np.flatnonzero(self.a.joint == f - 1) if f else np.arange(len(self.a.rows))
        )
        old = self.table.model()
        self.model = Rows(self.a, rows, self.table)
        self.table.setModel(self.model)
        if old:
            old.deleteLater()
        for i, w in enumerate((66, 145, 110, 114, 114, 106, 168)):
            self.table.setColumnWidth(i, w)
        if len(rows):
            self.select(self.j if self.j in rows else rows[0])
        elif self.a.cfg.view == "Records":
            self.details.hide()

    def probe(self, x):
        if self.marker is not None:
            self.marker.remove()
        self.cursor_x = x
        c = self.a.current.test.curve
        self.marker = self.ax.axvline(x, color=SUB, alpha=0.76, lw=0.9, ls=":")
        values = [
            f"{r.test.curve.name}   {value(r.test.curve.sample([x], r.test.mode)[0])}"
            for r in self.a.lines.values()
        ]
        self.row_name.setText(f"X    {value(x)} {c.xu}     /     Bounds   [{c.yu}]")
        self.evidence.setText("      ·      ".join(values))
        self.evidence.setToolTip(self.evidence.text())
        self.canvas.draw_idle()

    def step(self, delta):
        if self.a.cfg.view == "Atlas":
            c = self.a.current.test.curve
            xx = np.asarray(c.x)
            xx = xx[(xx >= c.span[0]) & (xx <= c.span[1])]
            k = (
                np.searchsorted(xx, self.cursor_x, side="right")
                if delta > 0
                else np.searchsorted(xx, self.cursor_x) - 1
            )
            self.probe(xx[k % len(xx)])
        elif self.a.cfg.view == "Records":
            ids = self.model.ids
            self.select(ids[(np.searchsorted(ids, self.j) + delta) % len(ids)])
        else:
            self.select(self.j + delta)

    def select(self, j):
        a = self.a
        atlas = a.cfg.view == "Atlas" and a.current is not None
        self.original.setVisible(not atlas)
        if atlas:
            self.details.setVisible(not self.immersive)
            c = a.current.test.curve
            x = self.cursor_x
            if x is None or not c.span[0] <= x <= c.span[1]:
                x = c.x[int(np.argmin(c.y))]
                x = max(c.span[0], min(c.span[1], x))
            self.probe(x)
            return
        records = a.cfg.view == "Records"
        empty = not len(a.rows) or records and not len(self.model.ids)
        self.details.setVisible(not empty and not self.immersive)
        if empty:
            return
        if records:
            ids = self.model.ids
            if j not in ids:
                j = ids[0]
            self.table.selectRow(int(np.searchsorted(ids, j)))
        self.j = j = int(j) % len(a.rows)
        row = int(a.rows[j])
        self.s.focus = row
        self.row_name.setText(
            f"Row {row + 1:,}    /    {STATES[a.joint[j]]}"
            + (f"    ·    {a.current.test.curve.name}" if a.current else "")
        )
        r = a.current
        text = "Select a test to inspect its value."
        if r:
            unit = r.test.curve.yu
            text = f"X   {value(r.x[j])}     ·     Y   {value(r.y[j])} {unit}     ·     Bound   {value(r.limit[j])}     ·     R   {value(r.ratio[j])}     ·     {REASONS[r.reason[j]]}"
        if (
            r
            and r.reason[j] == 4
            and r.test.gate == "SI_applicable"
            and "SI_note" in self.s.src.raw.columns
        ):
            text = text.replace(
                "Check applicability", str(self.s.src.raw.item(row, "SI_note"))
            )
        self.evidence.setText(text)
        self.evidence.setToolTip(text)
        if not records:
            if self.marker is not None:
                self.marker.remove()
                self.marker = None
            if self.valid[j]:
                self.marker = self.ax.scatter(
                    self.x[j],
                    self.y[j],
                    s=118,
                    facecolors="none",
                    edgecolors="#fff",
                    lw=1.35,
                    zorder=8,
                )
            self.canvas.draw_idle()

    def pick(self, event):
        if self.a.cfg.view == "Atlas" and event.inaxes == self.ax:
            self.probe(event.xdata)
            return
        if event.inaxes != self.ax or not self.valid.any():
            return
        ids = np.flatnonzero(self.valid)
        xy = self.ax.transData.transform(np.c_[self.x[ids], self.y[ids]])
        delta = np.linalg.norm(xy - [event.x, event.y], axis=1)
        if delta.min() > 12:
            return
        choices = ids[delta <= delta.min() + 0.3].tolist()
        self.select(
            choices[(choices.index(self.j) + 1) % len(choices)]
            if self.j in choices
            else choices[0]
        )

    def focus_mode(self):
        self.immersive = not self.immersive
        for w in (self.side, self.metrics):
            w.setVisible(not self.immersive)
        self.select(self.j)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.side.set_panel_width(272 if self.width() < 1040 else 309)
        self.metrics.setVisible(not self.immersive)
        for num, pct, bar, _ in self.cards:
            num.setFont(font(17 if self.height() < 640 else 23, True))
            pct.setVisible(self.width() > 1010)
