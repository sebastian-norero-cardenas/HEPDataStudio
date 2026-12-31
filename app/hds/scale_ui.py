# SPDX-License-Identifier: GPL-3.0-only
"""Scale variations from the HCS workspace."""

import math
from pathlib import Path

from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import scale_inputs as inputs
from . import scale_io as io
from . import scale_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .data import number
from .instrument import workbench
from .scales import Settings, pair
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, combo, status
from .suite_inputs import read_limited


def fmt(y):
    return f"{y:,.6g}" if math.isfinite(y) else "—"


def keytext(ids):
    if not ids:
        return "—"
    return " + ".join(ids) if len(ids) <= 2 else f"{len(ids)} tied"


def launch(parent, message):
    try:
        d = Systematics(parent)
        try:
            d.exec()
        finally:
            d.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


class TheoryDialog(StudioDialog):
    """Shared event-study controls. Subclasses own the scientific views."""

    def __init__(self, parent, initial=None):
        super().__init__(parent)
        self.loading = True
        self.r = None
        self.editing = False
        self.active = 0
        self.links = []
        self.samples = {}
        col, h = workbench(self, self.caption, (1340, 840))
        h.addStretch()
        self.actions(h)
        self.importer = btn(
            " Import",
            "plus",
            "MadGraph LHE, LHE.gz or absolute weights CSV",
            "border",
        )
        self.reload = btn(" Open ZIP", "results", kind="border")
        self.save = btn(" Save ZIP", "save", kind="primary")
        for b, fn in [
            (self.importer, self.read),
            (self.reload, self.load),
            (self.save, self.export),
        ]:
            h.addWidget(b)
            b.clicked.connect(fn)
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        center, main = stack(True, 0, 9)
        row.addWidget(center, 1)
        bar, h = stack(False, 0, 6)
        bar.setObjectName("viewStrip")
        h.setContentsMargins(4, 3, 4, 3)
        self.views = QButtonGroup(self)
        for j, (title, icon) in enumerate(self.tabs):
            b = self.workbench.tab(title, icon)
            b.setCheckable(True)
            self.views.addButton(b, j)
            h.addWidget(b, 1)
        self.views.button(0).setChecked(True)
        self.views.idClicked.connect(self.render)
        self.figure = btn(" Figure", "download", kind="border")
        self.figure.clicked.connect(self.save_plot)
        h.addWidget(self.figure)
        main.addWidget(bar)
        head, h = stack(False, 0, 8)
        self.cards = []
        for color in (MINT, LAV, AMBER):
            panel, box = metric_panel(color, True, (11, 8, 11, 8), 3)
            items = [
                free(label("", sz, ink, bold))
                for sz, ink, bold in [
                    (11, SUB, True),
                    (19, color, True),
                    (12, SUB, False),
                ]
            ]
            for v in items:
                box.addWidget(v)
            self.cards.append(items)
            h.addWidget(panel, 1)
        main.addWidget(head)
        card, h = stack(True, (10, 8, 10, 8), 4, "card")
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title)
        self.deck = QStackedWidget()
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.inspect)
        self.deck.addWidget(self.canvas.pane())
        self.table = QTableWidget()
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.cellClicked.connect(lambda i, j: self.detail(i))
        self.deck.addWidget(self.table)
        h.addWidget(self.deck, 1)
        main.addWidget(card, 1)
        foot, h = stack(False, (8, 7, 8, 7), 8, "card")
        group, t = stack(True, 0, 3)
        self.top = free(label("", 13, TEXT, True))
        self.sub = free(label("", 12, SUB))
        t.addWidget(self.top)
        t.addWidget(self.sub)
        for step, icon in [(-1, "left"), (1, "right")]:
            if step > 0:
                h.addWidget(group, 1)
            b = btn("", icon, "Inspect another bin or scale", size=30, kind="border")
            b.clicked[bool].connect(lambda _, s=step: self.step_detail(s))
            h.addWidget(b)
        main.addWidget(foot)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedWidth(280)
        sidebar, s = stack(True, (12, 10, 12, 10), 7, "card")
        self.scroll.setWidget(sidebar)
        self.workbench.place(row, self.scroll, sidebar)
        s.addWidget(self.workbench.section("Event sample"))
        self.choose = combo()
        self.choose.addItems(["JJ01   ·   pp → jj   /   MG5", self.control])
        self.choose.activated.connect(self.select)
        s.addWidget(self.choose)
        self.help = wrap()
        s.addWidget(self.help)
        s.addWidget(line())
        self.controls(s)
        self.focus = combo()
        self.focus.currentIndexChanged.connect(self.render)
        s.addWidget(self.focus)
        self.compare = btn(
            " Compare weights",
            "statistics",
            "Open the selected variation against nominal in Weighted events",
            "action",
            32,
        )
        self.compare.clicked.connect(self.review)
        s.addWidget(self.compare)
        self.editors(s)
        self.genrow, b = stack(False, 0, 4)
        b.addWidget(label("N generated", 12, SUB))
        self.gen = field("")
        self.gen.textChanged.connect(self.draft)
        b.addWidget(self.gen, 1)
        s.addWidget(self.genrow)
        self.apply = btn(" Apply settings", "right", kind="primary", size=33)
        self.apply.clicked.connect(self.commit)
        s.addWidget(self.apply)
        self.info = wrap("", AMBER)
        s.addWidget(self.info)
        s.addStretch()
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if initial is None:
            self.select(0)
        else:
            self.choose.addItem(initial.s.name)
            self.bind(2, initial)

    def editors(self, s):
        self.histogram_editor(s)
        self.cut_editor(s)

    def histogram_editor(self, s):
        s.addWidget(line())
        s.addWidget(small("OBSERVABLE   /   BINNING"))
        self.obs = combo()
        self.obs.currentIndexChanged.connect(self.reset_limits)
        s.addWidget(self.obs)
        box, b = stack(False, 0, 5)
        self.edits = []
        for nm in ("From", "To", "Bins"):
            v, u = stack(True, 0, 3)
            x = field("")
            x.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            x.setMinimumWidth(0)
            x.textChanged.connect(self.draft)
            self.edits.append(x)
            u.addWidget(label(nm, 12, SUB))
            u.addWidget(x)
            b.addWidget(v, 1)
        s.addWidget(box)

    def cut_editor(self, s):
        s.addWidget(small(self.cut_title))
        bar, b = stack(False, 0, 6)
        self.cut = combo()
        self.cut.currentIndexChanged.connect(self.draft)
        self.t = field("")
        self.t.setFixedWidth(67)
        self.t.setPlaceholderText("Off")
        self.t.textChanged.connect(self.draft)
        b.addWidget(self.cut, 1)
        b.addWidget(self.t)
        s.addWidget(bar)

    cut_title = "OPTIONAL CUT   /   STRICT >"
    allow_uncut = True

    def ratios_link(self, h):
        link = btn(
            " Ratios",
            "curves",
            "Use the applied study in Efficiencies and ratios",
            "action",
        )

        def show():
            from .ratio_ui import launch

            if not self.editing:
                launch(self, self.message, self.r)

        link.clicked.connect(show)
        self.links.append(link)
        h.addWidget(link)

    def configure(self, cfg):
        return cfg

    def select(self, i):
        try:
            if i not in self.samples:
                src, c = self.inputs.example(i)
                self.samples[i] = src.run(c)
            self.bind(i, self.samples[i])
        except ERRORS as exc:
            self.choose.setCurrentIndex(self.active)
            if self.r is None:
                raise
            status(self.message, exc, True)

    def bind(self, i, r):
        self.s = s = r.s
        self.active = i
        self.loading = True
        self.choose.setCurrentIndex(i)
        self.describe(s, i, r)
        self.policy.setCurrentIndex(int(r.cfg.points == 9))
        self.obs.clear()
        self.cut.clear()
        if self.allow_uncut:
            self.cut.addItem("No cut", "")
        for k in s.fields:
            self.obs.addItem(k, k)
            self.cut.addItem(k, k)
        self.obs.setCurrentIndex(self.obs.findData(r.cfg.observable))
        self.cut.setCurrentIndex(self.cut.findData(r.cfg.cut))
        self.t.setText(str(r.cfg.threshold) if r.cfg.cut else "")
        self.genrow.setVisible(s.mode == "average")
        self.gen.setReadOnly(s.kind == "lhe")
        self.gen.setText(str(r.cfg.generated))
        for x, val in zip(self.edits, (r.cfg.low, r.cfg.high, r.cfg.bins), strict=True):
            x.setText(str(val))
        self.loading = False
        self.scroll.verticalScrollBar().setValue(0)
        self.present(r)

    def reset_limits(self):
        if self.loading:
            return
        for x, val in zip(
            self.edits, self.s.limits(self.obs.currentData()), strict=True
        ):
            x.setText(str(val))
        self.draft()

    def hints(self):
        self.t.setEnabled(bool(self.cut.currentData()))
        if not self.cut.currentData() and self.t.text():
            self.t.clear()
        self.policy_text()

    def draft(self, *_):
        if self.loading:
            return
        self.editing = True
        for b in self.links:
            b.setEnabled(False)
        if hasattr(self, "pdf"):
            self.pdf.setEnabled(False)
        if hasattr(self, "total"):
            self.total.setEnabled(False)
        self.hints()
        self.title.setText("Draft   /   Last applied prediction")
        self.apply.setEnabled(True)
        self.info.setText("Apply to update predictions.")
        for w in (self.deck, self.focus, self.figure, self.compare, self.save):
            w.setEnabled(False)
        status(self.message, "Draft · Figures and exports use applied settings only.")

    def commit(self):
        try:
            a, b, n = [x.text().strip() for x in self.edits]
            cut = self.cut.currentData()
            cfg = Settings(
                self.obs.currentData(),
                number(a),
                number(b),
                int(n),
                9 if self.policy.currentIndex() else 7,
                cut,
                number(self.t.text()) if cut else None,
                int(self.gen.text()),
            )
            self.present(self.s.run(self.configure(cfg)))
        except ERRORS as exc:
            self.draft()
            self.info.setText(str(exc)[:180])
            status(self.message, exc, True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start(70)

    def read(self):
        path = QFileDialog.getOpenFileName(
            self,
            "MadGraph LHE or event weights",
            "",
            "Events (*.lhe *.lhe.gz *.csv *.tsv)",
        )[0]
        if path:
            try:
                s = self.inputs.parse(Path(path).name, read_limited(path))
                r = s.run(s.default())
                self.choose.addItem(s.name)
                self.bind(self.choose.count() - 1, r)
            except ERRORS as exc:
                status(self.message, exc, True)

    def load(self):
        path = QFileDialog.getOpenFileName(
            self, "Replay " + self.caption, "", "Study (*.zip)"
        )[0]
        if path:
            try:
                r = self.io.reopen(path)
                self.choose.addItem(r.s.name)
                self.bind(self.choose.count() - 1, r)
                status(
                    self.message,
                    "Verified · regenerated predictions from the original input.",
                )
            except ERRORS as exc:
                status(self.message, exc, True)

    def export(self):
        if self.editing:
            return
        path = QFileDialog.getSaveFileName(
            self, "Save " + self.caption, "HDS-" + self.prefix + ".zip", "ZIP (*.zip)"
        )[0]
        if path:
            try:
                self.io.save(path, self.r)
                status(
                    self.message,
                    "Saved data, generator IDs, prescription, intervals and coherent totals.",
                )
            except ERRORS as exc:
                status(self.message, exc, True)

    def review(self):
        if self.editing or not self.focus.currentIndex():
            return
        from .weight_ui import Weights

        try:
            s, r = self.io.paired(self.r, self.focus.currentIndex())
            d = Weights(self, None, 3)
            try:
                d.choose.model().item(0).setEnabled(False)
                d.choose.addItem(s.name)
                d.bind(s, r.cfg, d.choose.count() - 1, r)
                d.exec()
            finally:
                d.deleteLater()
        except ERRORS as exc:
            status(self.message, exc, True)


class Systematics(TheoryDialog):
    caption = "Systematics"
    control = "Signed   ·   synthetic"
    prefix = "Scales"
    tabs = (("Envelope", "distribution"), ("Scale grid", "matrix"), ("Bins", "data"))
    inputs = inputs
    io = io

    def actions(self, h):
        self.pdf = btn(
            " PDF replicas", "statistics", "Study the PDF family in this LHE", "action"
        )
        self.pdf.clicked.connect(self.open_pdf)
        h.addWidget(self.pdf)
        self.ratios_link(h)

    def controls(self, s):
        s.addWidget(small("SCALE PRESCRIPTION"))
        self.policy = combo()
        self.policy.addItems(["7 points   ·   standard", "9 points   ·   full grid"])
        self.policy.currentIndexChanged.connect(self.draft)
        s.addWidget(self.policy)
        self.policy_hint = wrap()
        s.addWidget(self.policy_hint)

    def describe(self, s, i, r):
        self.help.setText(
            (
                f"MadGraph LHE · PDF {s.origin['pdf']}\n{len(s.ids) - 1} scale weights of {s.origin['definitions']} per event"
                if s.kind == "lhe"
                else (
                    "Signed weights · synthetic check"
                    if i == 1
                    else "CSV · absolute scale weights"
                )
            )
            + f"\n{len(s.keys):,} rows   ·   {s.mode}   /   {r.unit}"
        )

    def policy_text(self):
        self.policy_hint.setText(
            "μR, μF × 0.5, 1, 2   ·   all pairs"
            if self.policy.currentIndex()
            else "μR, μF × 0.5, 1, 2   ·   omit opposite corners"
        )

    def open_pdf(self):
        if self.editing or self.s.kind != "lhe":
            return
        from .replica_ui import launch

        launch(self, self.message, self.r)

    def present(self, r):
        for b in self.links:
            b.setEnabled(True)
        self.pdf.setEnabled(r.s.kind == "lhe")
        self.r = r
        self.samples[self.active] = r
        self.loading = True
        self.hints()
        self.editing = False
        self.save.setEnabled(True)
        self.deck.setEnabled(True)
        self.apply.setEnabled(False)
        self.focus.clear()
        self.focus.addItem("All scale curves")
        for j, k in enumerate(r.grid[1:], 1):
            self.focus.addItem(f"ID {r.ids[j]}    /    {pair(k)}")
        self.focus.setEnabled(True)
        self.loading = False
        v = r.summary
        f = r.factor
        values = [
            (
                f"NOMINAL   /   {r.display}",
                fmt(v["nominal"] / f),
                f"± {fmt(v['stat'] / f)}   ·   MC stat.",
            ),
            (
                "LOWER   /   " + r.display,
                fmt(v["lower"] / f),
                "ID " + keytext(v["lower_ids"]),
            ),
            (
                "UPPER   /   " + r.display,
                fmt(v["upper"] / f),
                "ID " + keytext(v["upper_ids"]),
            ),
        ]
        for widgets, texts in zip(self.cards, values, strict=True):
            for widget, value in zip(widgets, texts, strict=True):
                widget.setText(value)
                widget.setToolTip(value)
        self.index = int(r.n[1:-1].argmax()) + 1
        self.info.setText(
            f"{r.count:,} selected   ·   {r.n[0] + r.n[-1]:,} outside\nTotals include both flow bins."
        )
        self.render()
        status(
            self.message,
            "Scale envelope and nominal MC error shown separately. Hatched ratios have zero nominal yield.",
        )

    def render(self, *_):
        if self.loading or self.editing or self.r is None:
            return
        r = self.r
        i = self.views.checkedId()
        j = self.focus.currentIndex()
        self.compare.setEnabled(j > 0)
        self.compare.setText(
            " Compare ID " + r.ids[j][:10] if j else " Select a curve to compare"
        )
        self.deck.setCurrentIndex(int(i == 2))
        self.figure.setEnabled(i != 2)
        self.title.setText(
            [
                f"Scale envelope   /   {r.cfg.points} points",
                "Scale response   /   select a cell",
                f"Bin yields   /   {r.unit}",
            ][i]
        )
        if i == 2:
            cols = [
                "Interval",
                "N",
                "Nominal",
                "MC σ",
                "Low",
                "High",
                "Low ID",
                "High ID",
            ] + [f"ID {x}" for x in r.ids[1:]]
            self.table.setColumnCount(len(cols))
            self.table.setHorizontalHeaderLabels(cols)
            self.table.setRowCount(len(r.n))
            for row in range(len(r.n)):
                a = r.row(row)
                vals = [
                    r.interval(row),
                    str(a["count"]),
                    *[fmt(a[k]) for k in ("nominal", "stat", "lower", "upper")],
                    " · ".join(a["lower_ids"]) or "—",
                    " · ".join(a["upper_ids"]) or "—",
                    *[fmt(t) for t in r.y[1:, row]],
                ]
                for col, v in enumerate(vals):
                    self.table.setItem(row, col, QTableWidgetItem(v))
            self.table.resizeColumnsToContents()
        else:
            self.redraw()
        self.detail(self.index)

    def redraw(self):
        if (
            self.loading
            or self.r is None
            or self.editing
            or self.views.checkedId() == 2
        ):
            return
        self.axes = plot.draw(
            self.fig,
            self.r,
            self.focus.currentIndex(),
            self.views.checkedId() == 1,
            light(),
        )
        self.canvas.draw_idle()

    def detail(self, i):
        if self.editing:
            return
        r = self.r
        j = self.focus.currentIndex()
        if self.views.checkedId() == 1:
            self.top.setText(
                f"ID {r.ids[j]}   ·   μR × μF   {pair(r.grid[j])}   ·   {fmt(r.tot[j] / r.factor)} {r.display}"
            )
            self.sub.setText(
                "Select a cell to inspect its integrated yield and highlight its spectrum."
            )
            return
        self.index = i
        if self.views.checkedId() == 2:
            self.table.selectRow(i)
        a = r.row(i)
        self.top.setText(
            f"{r.interval(i)}   ·   {a['count']:,} events   ·   {fmt(a['nominal'] / r.factor)} ± {fmt(a['stat'] / r.factor)} {r.display}"
        )
        self.sub.setText(
            f"Low   {fmt(a['lower'] / r.factor)}  ·  ID {keytext(a['lower_ids'])}      /      High   {fmt(a['upper'] / r.factor)}  ·  ID {keytext(a['upper_ids'])}"
        )
        self.sub.setToolTip(
            "Low   "
            + " · ".join(a["lower_ids"])
            + "   /   High   "
            + " · ".join(a["upper_ids"])
        )

    def step_detail(self, step):
        if self.editing:
            return
        if self.views.checkedId() == 1:
            self.focus.setCurrentIndex(
                (self.focus.currentIndex() + step) % self.focus.count()
            )
        else:
            self.detail((self.index + step) % len(self.r.n))

    def inspect(self, e):
        if self.editing or not e.inaxes or e.xdata is None:
            return
        if self.views.checkedId() == 1:
            col, row = round(e.xdata), round(e.ydata)
            if 0 <= col < 3 and 0 <= row < 3:
                k = (plot.ORDER[row], plot.ORDER[col])
                if k in self.r.grid:
                    self.focus.setCurrentIndex(self.r.grid.index(k))
        else:
            import bisect

            self.detail(bisect.bisect_right(self.r.edges, e.xdata))

    def save_plot(self):
        if self.editing or self.views.checkedId() == 2:
            return
        path = QFileDialog.getSaveFileName(
            self,
            "Save scale figure",
            "Scales.pdf",
            "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)",
        )[0]
        if path:
            try:
                plot.save(
                    path, self.r, self.focus.currentIndex(), self.views.checkedId() == 1
                )
                status(self.message, "Figure saved.")
            except ERRORS as exc:
                status(self.message, exc, True)
