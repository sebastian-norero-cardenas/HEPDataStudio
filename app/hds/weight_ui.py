# SPDX-License-Identifier: GPL-3.0-only
"""Paired weighted event analysis, from Suite studies and the comparison panel."""

import csv
import io as stream
from pathlib import Path

from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QHeaderView,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import weight_io as io
from . import weight_plot as chart
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .data import number
from .instrument import workbench
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, combo, status
from .suite_inputs import read_limited
from .weighted import Recipe


def fmt(x):
    return (
        f"{x:,.6g}"
        if abs(x) >= 1e5 or 0 < abs(x) < 0.01
        else f"{x:,.5f}".rstrip("0").rstrip(".")
    )


def launch(parent, pair, message, initial=0):
    try:
        d = Weights(parent, pair, initial)
        try:
            d.exec()
        finally:
            d.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


class Weights(StudioDialog):
    def __init__(self, parent, pair, initial=0):
        super().__init__(parent)
        self.editing = False
        self.active = None
        self.r = None
        self.saved = {}
        self.loading = True
        self.pair = pair
        col, h = workbench(self, "Weighted events", (1310, 810))
        h.addStretch()
        self.importer = btn(" Import CSV", "plus", kind="border")
        self.importer.clicked.connect(self.import_csv)
        self.reload = btn(" Open ZIP", "results", kind="border")
        self.reload.clicked.connect(self.load)
        self.save = btn(" Save ZIP", "save", kind="primary")
        self.save.clicked.connect(self.export)
        for w in [self.importer, self.reload, self.save]:
            h.addWidget(w)
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        center, main = stack(True, 0, 9)
        row.addWidget(center, 1)
        bar, h = stack(False, 0, 6)
        bar.setObjectName("viewStrip")
        h.setContentsMargins(4, 3, 4, 3)
        self.views = QButtonGroup(self)
        for j, (title, icon) in enumerate(
            (("Spectra", "distribution"), ("Bins", "matrix"), ("Covariance", "heat"))
        ):
            b = self.workbench.tab(title, icon)
            b.setCheckable(True)
            self.views.addButton(b, j)
            h.addWidget(b, 1)
        self.views.button(0).setChecked(True)
        self.views.idClicked.connect(self.render)
        self.print_btn = btn(
            " Figure",
            "download",
            "Save active spectrum or covariance plot",
            "border",
            33,
        )
        self.print_btn.clicked.connect(self.figure)
        h.addWidget(self.print_btn)
        main.addWidget(bar)
        head, h = stack(False, 0, 7)
        self.cards = []
        for name, color in (
            ("A   /   YIELD", MINT),
            ("B   /   YIELD", LAV),
            ("B − A   /   PAIRED", TEXT),
        ):
            panel, c = metric_panel(color, True, (11, 8, 11, 8), 3)
            k = free(label(name, 11, SUB, True, 0.5))
            v = free(label("", 19, color, True, -0.3))
            q = free(label("", 12, SUB))
            for w in (k, v, q):
                c.addWidget(w)
            h.addWidget(panel, 1)
            self.cards.append((k, v, q))
        main.addWidget(head)
        card, p = stack(True, (10, 9, 10, 8), 5, "card")
        controls, h = stack(False, 0, 5)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.foot = free(label("", 12, SUB))
        self.foot.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.foot, 1)
        p.addWidget(controls)
        self.deck = QStackedWidget()
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.inspect)
        self.deck.addWidget(self.canvas.pane())
        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.cellClicked.connect(lambda i, j: self.detail(i))
        self.deck.addWidget(self.table)
        p.addWidget(self.deck, 1)
        main.addWidget(card, 1)
        inspector, h = stack(False, (9, 7, 9, 7), 7, "card")
        text, t = stack(True, 0, 3)
        self.topline = free(label("", 13, TEXT, True))
        self.explain = free(label("", 12, SUB))
        t.addWidget(self.topline)
        t.addWidget(self.explain)
        for k, icon in [(-1, "left"), (1, "right")]:
            b = btn("", icon, "Inspect another bin", "border", 29, 14)
            b.clicked[bool].connect(
                lambda _, k=k: self.detail((self.index + k) % len(self.r.var))
            )
            if k == 1:
                h.addWidget(text, 1)
            h.addWidget(b)
        main.addWidget(inspector)
        self.side = QScrollArea()
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side.setWidgetResizable(True)
        self.side.setFixedWidth(285)
        sidebar, s = stack(True, (12, 9, 12, 9), 7, "card")
        self.side.setWidget(sidebar)
        self.workbench.place(row, self.side, sidebar)
        s.addWidget(self.workbench.section("Event sample"))
        self.choose = combo()
        self.choose.addItems(
            [
                "Current dimuons",
                "WJ01   ·   W + jet",
                "TTH01   ·   top pair + Higgs",
                "Signed   ·   synthetic",
                "DY01   ·   inclusive",
            ]
        )
        self.choose.activated.connect(self.select)
        s.addWidget(self.choose)
        self.help = wrap()
        s.addWidget(self.help)
        s.addWidget(line())
        self.fields = {}

        def choose(name, title, choices=None):
            bar, b = stack(False, 0, 6)
            k = label(title, 12, SUB)
            k.setFixedWidth(67)
            b.addWidget(k)
            c = combo()
            c.setFixedHeight(29)
            if choices:
                c.addItems(choices)
            b.addWidget(c, 1)
            s.addWidget(bar)
            c.currentIndexChanged.connect(self.draft)
            self.fields[name] = c

        choose("identifier", "Event ID")
        choose("observable", "X · A")
        choose("alternate", "X · B")
        choose("weight_a", "Weight A")
        choose("weight_b", "Weight B")
        choose("mode", "Scale", ["Direct sum", "Direct pb", "Average pb"])
        self.genline, g = stack(False, 0, 5)
        g.addWidget(label("N generated", 12, SUB))
        self.ng = field("")
        self.ng.setPlaceholderText("All rows")
        self.ng.textChanged.connect(self.draft)
        g.addWidget(self.ng, 1)
        s.addWidget(self.genline)
        s.addWidget(small("STRICT LOWER CUT"))
        choose("cut", "Field")
        self.edits = []
        for names in (("A  >", "B  >"), ("From", "To", "Bins")):
            box, b = stack(False, 0, 5)
            for name in names:
                v, c = stack(True, 0, 2)
                c.addWidget(label(name, 12, SUB))
                t = field("")
                t.setMinimumWidth(0)
                t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                t.setPlaceholderText("Off")
                t.textChanged.connect(self.draft)
                c.addWidget(t)
                b.addWidget(v, 1)
                self.edits.append(t)
            s.addWidget(box)
        self.apply = btn(" Apply settings", "right", kind="primary", size=33)
        self.apply.clicked.connect(self.commit)
        s.addWidget(self.apply)
        self.diagnostics = wrap("", AMBER)
        s.addWidget(self.diagnostics)
        self.counts = wrap()
        s.addWidget(self.counts)
        s.addStretch()
        self.redraw = QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.timeout.connect(self.resize_chart)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.select(initial)

    def select(self, j):
        try:
            if j in self.saved:
                src, cfg = self.saved[j]
            elif j == 0:
                src = io.Source.paired(self.pair)
                cfg = src.default()
            else:
                src, cfg = io.example(list(io.EXAMPLES_CFG)[j - 1])
            self.bind(src, cfg, j)
        except ERRORS as exc:
            if self.active is None:
                raise
            self.choose.setCurrentIndex(self.active)
            status(self.message, exc, True)

    def bind(self, src, cfg, idx, r=None, draft=False):
        self.loading = True
        self.source = src
        self.active = idx
        self.choose.setCurrentIndex(idx)
        self.help.setText(
            "Both muons · |η| < 2.4, 66 < m < 116 GeV."
            if src.parent
            else "One row per event. Use the same units for both observables."
            if idx >= 5
            else "Test of cancellation, sign changes and bin migrations."
            if idx == 3
            else "HCS export · full sample. Divide by N before applying cuts."
            if idx in (1, 2)
            else "HCS · direct pb after dividing the nominal weight by 100."
        )
        for name, c in self.fields.items():
            c.setEnabled(not src.parent)
            if name == "mode":
                c.setCurrentIndex(("sum", "pb", "average").index(cfg.mode))
                continue
            c.clear()
            if name in ("weight_a", "weight_b"):
                c.addItem("Unit weight", "")
            if name == "cut":
                c.addItem("No cut", "")
            if name == "alternate":
                c.addItem("Same as A", "")
            for key in src.columns:
                c.addItem(key, key)
            c.setCurrentIndex(c.findData(getattr(cfg, name)))
        for w, x in zip(
            self.edits, (cfg.a, cfg.b, cfg.low, cfg.high, cfg.bins), strict=True
        ):
            w.setText(str(x) if x is not None else "")
        self.ng.setText(str(cfg.generated) if cfg.generated else "")
        self.loading = False
        self.side.verticalScrollBar().setValue(0)
        self.editing = False
        self.draft()
        if r is not None:
            self.present(r)
        elif not draft:
            self.commit()

    def draft(self, *_):
        if self.loading:
            return
        self.genline.setVisible(self.fields["mode"].currentIndex() == 2)
        self.print_btn.setEnabled(False)
        self.save.setEnabled(False)
        self.apply.setEnabled(True)
        self.editing = True
        self.deck.setEnabled(False)
        self.title.setText("Draft   /   Last applied result")
        self.counts.clear()
        status(self.message, "Draft · Apply settings to calculate and enable export.")
        self.diagnostics.setText(
            "Values shown are from the last calculation."
            if self.r is not None
            else "Choose fields and apply."
        )

    def settings(self):
        vals = {k: w.currentData() for k, w in self.fields.items() if k != "mode"}
        mode = ("sum", "pb", "average")[self.fields["mode"].currentIndex()]
        a, b, lo, hi, n = [t.text().strip() for t in self.edits]
        return Recipe(
            **vals,
            a=number(a) if a else None,
            b=number(b) if b else None,
            low=number(lo),
            high=number(hi),
            bins=int(n),
            mode=mode,
            generated=int(self.ng.text().strip() or 0) if mode == "average" else 0,
        )

    def commit(self):
        try:
            r = self.source.run(self.settings())
            self.present(r)
        except ERRORS as exc:
            self.draft()
            status(self.message, exc, True)
            self.diagnostics.setText(str(exc)[:140])

    def present(self, r):
        self.r = r
        self.saved[self.active] = (self.source, r.cfg)
        self.editing = False
        self.deck.setEnabled(True)
        self.apply.setEnabled(False)
        self.save.setEnabled(True)
        q = r.summary
        for j, (k, v, m) in enumerate(self.cards):
            if j < 2:
                x = q["AB"[j]]
                k.setText(
                    f"{'AB'[j]}   /   {r.cfg.unit}     ·     {x['selected']:,} rows"
                )
                v.setText(fmt(x["sumw"]))
                m.setText(f"± {fmt(x['error'])}    ·    {x['negative']:,} neg.")
            else:
                k.setText("B − A   /   " + r.cfg.unit)
                v.setText(fmt(q["delta"]))
                m.setText("± " + fmt(q["error"]) + "    ·    paired")
            for w in (k, v, m):
                w.setToolTip(w.text())
        self.diagnostics.setText(
            f"σ if independent   {fmt(q['uncorrelated_error'])}\nCov(A, B)   {fmt(q['covariance'])}"
        )
        self.counts.setText(
            f"{q['shared']:,} shared   ·   {q['migrations']:,} migrations\n{q['A']['zero']:,} / {q['B']['zero']:,} zero weights   ·   divisor {r.scale:,}"
        )
        self.index = int(abs(r.delta[1:-1]).argmax()) + 1
        self.render()
        status(
            self.message,
            "Totals include flow bins. Errors use paired Poisson sums with fixed normalization.",
        )

    def import_csv(self):
        name, _ = QFileDialog.getOpenFileName(
            self,
            "Choose an event table",
            "",
            "Table (*.csv *.tsv *.txt);;All files (*)",
        )
        if not name:
            return
        try:
            source = io.Source.csv(Path(name).name, read_limited(name))
            cfg = source.default()
            self.choose.addItem(source.name)
            j = self.choose.count() - 1
            self.saved[j] = (source, cfg)
            self.bind(source, cfg, j, draft=True)
            status(
                self.message,
                "Choose fields, weight scale and bin range. Each ID must occur once.",
            )
        except ERRORS as exc:
            status(self.message, exc, True)

    def render(self, *_):
        r = self.r
        if r is None or self.editing:
            return
        j = self.views.checkedId()
        self.print_btn.setEnabled(not self.editing and j != 1)
        self.deck.setCurrentIndex(int(j == 1))
        self.title.setText(
            (
                "Weighted yields   /   ± 1σ",
                "Weighted bin contents",
                "Covariance   /   B − A",
            )[j]
        )
        outside = [side.n[0] + side.n[-1] for side in (r.left, r.right)]
        self.foot.setText(f"Outside   A {outside[0]:,}   ·   B {outside[1]:,}")
        if j == 1:
            rows = list(csv.reader(stream.StringIO(io.bins(r).decode())))
            headers = rows.pop(0)
            self.table.clear()
            self.table.setColumnCount(len(headers))
            self.table.setRowCount(len(rows))
            self.table.setHorizontalHeaderLabels(headers)
            for i, row in enumerate(rows):
                for k, text in enumerate(row):
                    cell = QTableWidgetItem(fmt(float(text)) if text else "—")
                    cell.setToolTip(text)
                    self.table.setItem(i, k, cell)
            self.table.resizeColumnsToContents()
            self.table.selectRow(self.index)
        else:
            self.axes = chart.draw(self.fig, r, matrix=j == 2, light=light())
            self.canvas.draw_idle()
        self.detail(self.index)

    def inspect(self, e):
        if self.editing or e.inaxes not in self.axes or e.xdata is None:
            return
        if self.views.checkedId() == 2:
            i, j = round(e.ydata), round(e.xdata)
            if 1 <= i <= self.r.cfg.bins and 1 <= j <= self.r.cfg.bins:
                self.detail(i, j)
        else:
            self.detail(int(self.r.edges.searchsorted(e.xdata, side="right")))

    def detail(self, i, j=None):
        if self.r is None:
            return
        r = self.r
        self.index = i
        if self.views.checkedId() == 1:
            self.table.selectRow(i)
        if self.views.checkedId() == 2:
            if j is None:
                j = i
            self.topline.setText(
                f"Bins {i} × {j}     ·     Cov(Δᵢ, Δⱼ)  {fmt(r.cov[i, j])}"
            )
            self.explain.setText(
                f"Aᵢ × Bⱼ   {fmt(r.cross[i, j])}     /     Aⱼ × Bᵢ   {fmt(r.cross[j, i])}     ·     {r.interval(i)} × {r.interval(j)}"
            )
        else:
            self.topline.setText(
                f"{r.interval(i)}     ·     Δ  {fmt(r.delta[i])} ± {fmt(r.error[i])}"
            )
            self.explain.setText(
                f"A   {fmt(r.left.y[i])}     /     B   {fmt(r.right.y[i])}     ·     {r.overlap[i]:,} shared     ·     Cov  {fmt(r.cross[i, i])}"
            )
        for w in (self.topline, self.explain):
            w.setToolTip(w.text())

    def load(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Reopen weighted analysis", "", "Weighted ZIP (*.zip)"
        )
        if not name:
            return
        try:
            src, r = io.reopen(name)
            self.choose.addItem(src.name)
            self.bind(src, r.cfg, self.choose.count() - 1, r)
            status(
                self.message,
                "Verified from source · all events, bins and covariances reproduced.",
            )
        except ERRORS as exc:
            status(self.message, exc, True)

    def export(self):
        if self.editing:
            return
        name, _ = QFileDialog.getSaveFileName(
            self, "Save weighted analysis", "HDS-Weights.zip", "ZIP (*.zip)"
        )
        if not name:
            return
        try:
            io.save(name, self.source, self.r)
            status(
                self.message,
                "Saved original inputs, recipe, event contributions, bins and covariance matrix.",
            )
        except ERRORS as exc:
            status(self.message, exc, True)

    def figure(self):
        if self.editing:
            return
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Save weighted figure",
            "Weights.pdf",
            "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)",
        )
        if not name:
            return
        try:
            chart.save(name, self.r, self.views.checkedId() == 2)
            status(self.message, "Figure saved.")
        except ERRORS as exc:
            status(self.message, exc, True)

    def resize_chart(self):
        if (
            self.isVisible()
            and self.r is not None
            and not self.editing
            and self.views.checkedId() != 1
        ):
            self.axes = chart.draw(
                self.fig, self.r, self.views.checkedId() == 2, light()
            )
            self.canvas.draw_idle()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "side"):
            self.side.setFixedWidth(245 if self.width() < 965 else 285)
        if hasattr(self, "redraw"):
            self.redraw.start(60)
