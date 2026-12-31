# SPDX-License-Identifier: GPL-3.0-only
"""Qt editor for a single applied rate model and independent scenario drafts."""

import math
from dataclasses import replace
from pathlib import Path

from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from .dialogs import StudioDialog
from . import reach as rc
from . import reach_io as io
from . import reach_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .scale_ui import fmt
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, r=None, focus=0):
    try:
        w = Reach(parent, r, focus)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


def short(v):
    if math.isinf(v):
        return "∞"
    return f"{v:.4g}" if math.isfinite(v) else "—"


def limits(t):
    if math.isfinite(t.profiled):
        return short(t.profiled) + " fb⁻¹"
    return "Unreachable" if t.status == "ceiling" else "—"


def gridcols():
    panel = QWidget()
    g = QGridLayout(panel)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(5)
    return panel, g


class Reach(StudioDialog):
    def __init__(self, parent, r=None, focus=0):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Systematic Sensitivity", (1450, 895))
        top.addStretch()
        self.binned = btn(
            " Binned fit", "bars", "Use this rate model across spectrum bins", "action"
        )
        top.addWidget(self.binned)
        self.binned.clicked.connect(self.show_binned)
        self.load = btn(
            " Open ZIP", "folder", "Open an HDS-33 or HDS-34 study", "border"
        )
        self.csv = btn(" CSV", "table", "Save current data table", "action")
        self.figure = btn(" Figure", "download", "PDF, SVG or PNG", "action")
        self.save = btn(" Save ZIP", "save", "Save applied inputs and fit", "primary")
        for w, slot in [
            (self.load, self.open_zip),
            (self.csv, lambda: self.export("csv")),
            (self.figure, lambda: self.export("figure")),
            (self.save, lambda: self.export("zip")),
        ]:
            top.addWidget(w)
            w.clicked.connect(slot)
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        center, left = stack(True, 0, 9)
        row.addWidget(center, 1)
        self.views = tabs(self, left, plot.MODES, self.change_view)
        bar, h = stack(False, 0, 7)
        left.addWidget(bar)
        self.cards = []
        for color in [AMBER, MINT, LAV, TEXT]:
            card, l = metric_panel(color, True, (12, 10, 12, 10), 4)
            group = [
                free(label("", size, ink, bold))
                for size, ink, bold in [
                    (11, SUB, True),
                    (21, color, True),
                    (12, TEXT, False),
                ]
            ]
            for w in group:
                l.addWidget(w)
            h.addWidget(card, 1)
            self.cards.append(group)
        pane, c = stack(True, (12, 10, 12, 9), 6, "card")
        left.addWidget(pane, 1)
        header, h = stack(False, 0, 7)
        c.addWidget(header)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.diag = QCheckBox("Diagonal")
        self.diag.setChecked(True)
        self.diag.setToolTip(
            "Ignore all cross-process covariance, including luminosity"
        )
        self.full = QCheckBox("Full scale")
        self.full.setToolTip("Show the entire known-background curve")
        self.gain = QCheckBox("Z gain if removed")
        self.cov = QCheckBox("Covariance")
        self.dataset = pick(
            [
                "Luminosity",
                "Thresholds",
                "Sources",
                "Correlations",
                "Null fit",
                "Targets",
                "Cutflow",
                "Fitted pulls",
                "Responses",
            ]
        )
        for w in (self.diag, self.full, self.gain, self.cov, self.dataset):
            h.addWidget(w)
            (w.toggled if isinstance(w, QCheckBox) else w.currentIndexChanged).connect(
                self.render
            )
        self.deck = QStackedWidget()
        c.addWidget(self.deck, 1)
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.inspect)
        self.table = QTableWidget()
        columns(self.table, None)
        self.deck.addWidget(self.canvas.pane())
        self.deck.addWidget(self.table)
        self.track, h = stack(False, 0, 7)
        c.addWidget(self.track)
        self.point = pick([])
        self.point.currentIndexChanged.connect(self.render)
        h.addWidget(self.point, 1)
        self.back = btn(
            " Reference", "curves", "Return to the input luminosity", "border", 32
        )
        self.back.clicked.connect(self.reference)
        h.addWidget(self.back)
        info, b = stack(True, (12, 10, 12, 10), 5, "card")
        left.addWidget(info)
        self.detail = free(label("", 13, TEXT, True))
        self.tip = free(label("", 12, MINT))
        self.warn = free(label("", 12, AMBER))
        for w in (self.detail, self.tip, self.warn):
            b.addWidget(w)
        side, s = stack(True, (12, 11, 12, 11), 8, "card")
        side.setFixedWidth(365)
        self.workbench.place(row, side, side)
        s.addWidget(self.workbench.section("Counting model"))
        self.sample = pick(rc.EXAMPLES)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.focus = pick([])
        self.focus.activated.connect(self.choose)
        s.addWidget(self.focus)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Rates", "Sharing", "Projection"], self.panels.setCurrentIndex
        )
        s.addWidget(self.panels, 1)

        def page():
            scroll = QScrollArea()
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            box, l = stack(True, (0, 5, 6, 5), 8)
            scroll.setWidget(box)
            self.panels.addWidget(scroll)
            return l

        l = page()
        l.addWidget(small("RATE RESPONSES   /   %"))
        self.ratebox, rate = stack(True, 0, 0)
        self.ratearea = rate
        l.addWidget(self.ratebox)
        self.lumerr = field("")
        strip(l, label("Lumi. error [%]", 12, TEXT), self.lumerr)
        l.addWidget(
            wrap(
                "Norm is independent per process. Exp and Theory accept signs. The luminosity error is shared by all samples."
            )
        )
        bar, h = stack(False, 0, 5)
        l.addWidget(bar)
        self.half = btn("Halve", kind="action", size=32)
        self.zero = btn("Zero", kind="border", size=32)
        self.reset = btn("Defaults", kind="border", size=32)
        self.half.clicked.connect(lambda: self.scale(0.5))
        self.zero.clicked.connect(lambda: self.scale(0))
        self.reset.clicked.connect(self.defaults)
        for w in (self.half, self.zero, self.reset):
            h.addWidget(w, 1)
        l.addWidget(
            wrap(
                "Starting rates are illustrative assumptions. Replace them with calibrated values for your analysis.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("COMMON VARIANCE SHARE   /   %"))
        self.exp = field("")
        self.theory = field("")
        strip(l, label("Experimental", 12, TEXT), self.exp)
        strip(l, label("Theory", 12, TEXT), self.theory)
        self.independent = btn("Separate", kind="border")
        self.shared = btn("Shared", kind="action")
        strip(l, self.independent, self.shared)
        self.shared.clicked.connect(lambda: self.shares("100"))
        self.independent.clicked.connect(lambda: self.shares("0"))
        l.addWidget(
            wrap(
                "100% uses one common constraint per source. At 0% each process fluctuates separately. Opposite response signs give negative covariance."
            )
        )
        l.addWidget(line())
        l.addWidget(small("CORRELATIONS"))
        l.addWidget(
            wrap(
                "Only the common share contributes off the diagonal. Independent normalization errors stay on the diagonal. Luminosity always remains shared."
            )
        )
        l.addWidget(
            wrap(
                "Diagonal is a separate comparison that removes every cross-process covariance, including luminosity.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("LUMINOSITY RANGE   /   fb⁻¹"))
        self.low = field("")
        self.high = field("")
        self.steps = field("")
        strip(l, small("LOW"), small("HIGH"), small("STEPS"))
        strip(l, self.low, self.high, self.steps)
        l.addWidget(
            wrap(
                "The range includes the input luminosity. Targets use a separate solver. Changing the grid leaves their values unchanged."
            )
        )
        l.addWidget(line())
        l.addWidget(small("APPLIED SELECTION"))
        self.cuts = wrap()
        l.addWidget(self.cuts)
        l.addWidget(line())
        l.addWidget(small("EXPECTED DISCOVERY"))
        l.addWidget(
            wrap(
                "One Poisson count with linear Gaussian rate constraints. Fractional errors stay fixed as luminosity increases. A nonzero background uncertainty can limit the attainable Z."
            )
        )
        l.addWidget(
            wrap(
                "Under μ = 0 the signal vanishes. Its rate error is reported separately. MC errors, shape variations and trial factors are excluded.",
                AMBER,
            )
        )
        l.addStretch()
        self.apply = btn(" Apply model", "save", "Apply edits", "primary")
        self.cancel = btn(" Discard", kind="border")
        strip(s, self.cancel, self.apply)
        self.cancel.clicked.connect(self.restore)
        self.apply.clicked.connect(self.commit)
        for w in (self.low, self.high, self.steps, self.lumerr, self.exp, self.theory):
            w.textChanged.connect(self.draft)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if r is not None:
            self.register(rc.run(r, rc.default(r, focus)), "Current selection")
        else:
            self.select(0)

    def register(self, d, name):
        j = self.sample.count()
        self.pool[j] = d
        self.sample.addItem(name)
        self.select(j)

    def show_binned(self):
        from .binned_ui import launch

        if not self.pending:
            launch(self, self.message, self.d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = rc.run(rc.example(j))
            self.current = j
            self.present(self.pool[j])
        except ERRORS as ex:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, ex, True)

    def present(self, d):
        self.loading = True
        self.d = d
        self.pool[self.current] = d
        self.sample.setCurrentIndex(self.current)
        self.focus.clear()
        self.focus.addItems(["Signal   /   " + p.name for p in d.r.signals])
        self.focus.setCurrentIndex(d.m.focus)
        self.summary.setText(
            f"{len(d.r.backgrounds)} backgrounds    ·    {len(d.r.cfg.cuts)} cuts    ·    {fmt(d.r.cfg.lumi)} fb⁻¹"
        )
        self.cuts.setText("\n".join(d.r.stages[1:]) or "Inclusive")
        old = self.ratearea.takeAt(0) if self.ratearea.count() else None
        if old:
            old.widget().deleteLater()
        box, g = gridcols()
        for j, name in enumerate(["Process", "Norm", "Exp", "Theory"]):
            g.addWidget(small(name), 0, j)
            g.setColumnStretch(j, 15 if j == 0 else 10)
        self.cells = []
        for i, (p, row) in enumerate(zip(d.r.parts, d.m.rates, strict=True), 1):
            lab = free(
                label(p.name, 12, AMBER if p.sample.signal else TEXT, p is d.signal)
            )
            lab.setToolTip(p.name + "    /    " + fmt(p.flow.y[-1]) + " events")
            g.addWidget(lab, i, 0)
            entries = []
            for j, v in enumerate(row, 1):
                edit = field(str(v))
                edit.setMinimumWidth(0)
                edit.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                edit.setToolTip(p.name + "    /    " + rc.FAMILIES[j - 1] + " [%]")
                edit.textChanged.connect(self.draft)
                g.addWidget(edit, i, j)
                entries.append(edit)
            self.cells.append(entries)
        self.ratearea.addWidget(box)
        for w, v in [
            (self.lumerr, d.m.lumi),
            (self.exp, d.m.experimental),
            (self.theory, d.m.theory),
            (self.low, d.m.low),
            (self.high, d.m.high),
            (self.steps, d.m.steps),
        ]:
            w.setText(str(v))
        self.loading = False
        self.lock(False)
        self.change_view()
        status(
            self.message,
            "Applied   /   "
            + d.r.cfg.origin
            + "    ·    Nominal weights    ·    Gaussian rate model    ·    Local expected discovery",
        )

    def lock(self, pending):
        self.pending = pending
        for w in [self.sample, self.focus, self.csv, self.load, self.save, self.binned]:
            w.setEnabled(not pending)
        self.figure.setEnabled(not pending and self.views.checkedId() != 5)
        self.cancel.setEnabled(pending)
        self.apply.setEnabled(pending)

    def draft(self):
        if not self.loading:
            self.lock(True)
            status(
                self.message,
                "Draft   /   Results show the last applied model. Apply or discard edits before exporting.",
                True,
            )

    def scale(self, f):
        try:
            edits = [self.lumerr, *(e for row in self.cells for e in row)]
            vals = [float(w.text()) * f if f else 0 for w in edits]
            for w, val in zip(edits, vals, strict=True):
                w.setText(str(val))
        except ERRORS as ex:
            status(self.message, ex, True)

    def shares(self, s):
        self.exp.setText(s)
        self.theory.setText(s)

    def defaults(self):
        m = rc.default(self.d.r)
        for row, vals in zip(self.cells, m.rates, strict=True):
            for w, v in zip(row, vals, strict=True):
                w.setText(str(v))
        self.lumerr.setText(str(m.lumi))
        self.shares("100")

    def restore(self):
        self.present(self.d)

    def commit(self):
        try:
            m = rc.Model(
                tuple(tuple(float(x.text()) for x in row) for row in self.cells),
                float(self.lumerr.text()),
                float(self.exp.text()),
                float(self.theory.text()),
                float(self.low.text()),
                float(self.high.text()),
                int(self.steps.text()),
                self.d.m.focus,
            )
            d = rc.run(self.d.r, m)
            if self.current < len(rc.EXAMPLES):
                self.register(
                    d,
                    f"Scenario {self.sample.count() - len(rc.EXAMPLES) + 1}   ·   "
                    + d.signal.name,
                )
            else:
                self.present(d)
        except ERRORS as ex:
            status(self.message, ex, True)

    def choose(self, j):
        try:
            self.present(rc.run(self.d.r, replace(self.d.m, focus=j)))
        except ERRORS as ex:
            self.focus.setCurrentIndex(self.d.m.focus)
            status(self.message, ex, True)

    def change_view(self):
        self.loading = True
        self.point.clear()
        d = self.d
        if self.views.checkedId() == 0:
            self.point.addItems([f"L   /   {fmt(p.lumi)} fb⁻¹" for p in d.curve])
            self.reference()
        elif self.views.checkedId() == 1:
            self.point.addItems(
                [f"{d.r.cfg.scan}  {d.r.cfg.op}  {fmt(x)}" for x in d.r.grid]
            )
            self.point.setCurrentIndex(len(d.scan) // 2)
        self.loading = False
        self.render()

    def reference(self):
        self.point.setCurrentIndex(
            next(i for i, p in enumerate(self.d.curve) if p.lumi == self.d.base.lumi)
        )

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.full.isChecked(),
            self.diag.isChecked(),
            self.cov.isChecked(),
            self.gain.isChecked(),
            self.point.currentIndex(),
        )

    def render(self):
        if self.loading:
            return
        d = self.d
        p = d.base
        v = self.view()
        m = v.mode
        self.track.setVisible(m in (0, 1))
        self.back.setVisible(m == 0)
        self.diag.setVisible(m in (0, 1))
        self.full.setVisible(m == 0)
        self.cov.setVisible(m == 3)
        self.gain.setVisible(m == 2)
        self.dataset.setVisible(m == 5)
        self.deck.setCurrentIndex(int(m == 5))
        self.figure.setEnabled(not self.pending and m != 5)
        title = [
            "Expected discovery",
            "Additional threshold",
            "Background uncertainty",
            "Covariance" if v.covariance else "Rate correlation",
            "Background-only fit",
            "Model tables",
        ][m]
        self.title.setText(title + "    /    " + d.signal.name)
        self.title.setToolTip(self.title.text())
        data = [
            (
                "KNOWN B   /   Z",
                short(p.fit.known),
                "S  " + short(p.s) + "    ·    B  " + short(p.b),
            ),
            (
                "PROFILED   /   Z",
                short(p.fit.z),
                "σB  "
                + short(p.db)
                + "    ·    "
                + (short(100 * p.db / p.b) + "%" if p.b > 0 else "—"),
            ),
            (
                "3σ   /   LUMINOSITY",
                limits(d.targets[3]),
                "Known B   " + short(d.targets[3].known) + " fb⁻¹",
            ),
            (
                "5σ   /   LUMINOSITY",
                limits(d.targets[5]),
                "Ceiling   " + short(p.fit.ceiling) + "σ",
            ),
        ]
        for card, vals in zip(self.cards, data, strict=True):
            for w, t in zip(card, vals, strict=True):
                w.setToolTip(t)
                w.setText(t)
        name = d.signal.name
        tip = f"Reference   /   {fmt(p.lumi)} fb⁻¹    ·    σS {short(p.ds)}    ·    σB {short(p.db)}    ·    Diagonal Z {short(p.diag)}"
        detail = f"{name}    /    {d.r.cfg.origin}    ·    {len(d.r.cfg.cuts)} cuts"
        if m in (0, 1):
            a = (d.curve if m == 0 else d.scan)[v.point]
            detail = f"Preview    /    S  {short(a.s)}    ·    B  {short(a.b)}    ·    σB  {short(a.db)}    ·    Profiled Z  {short(a.fit.z)}    ·    Known B  {short(a.fit.known)}"
            if m == 0:
                tip = (
                    "Fixed fractional errors    ·    Ceiling  "
                    + short(p.fit.ceiling)
                    + "σ    ·    3σ  "
                    + d.targets[3].status
                    + "    ·    5σ  "
                    + d.targets[5].status
                )
            else:
                tip = "Each point adds a threshold after the applied selection. The headline values stay fixed."
        elif m == 2 and p.db > 0:
            a = max(d.impact, key=lambda t: t[1])
            detail = f"Largest source    /    {a[0]}    ·    {short(100 * a[2])}% of variance    ·    Z without it  {short(a[3])}"
        elif m == 3:
            detail = (
                "Covariance in events²    /    Signal and background yields"
                if v.covariance
                else "Rate correlation    /    A dash means zero variance"
            )
        elif m == 4:
            detail = f"Null fit    /    B₀ {short(p.fit.b0)}    ·    Pull {short(p.fit.pull)}    ·    Poisson {short(p.fit.poisson)}    +    Penalty {short(p.fit.pull**2)}    =    q₀ {short(p.fit.z**2)}"
        warn = "Local median Z    ·    Gaussian rates only    ·    No MC error, shape variation or trial correction"
        if p.reason:
            warn = "Undefined sensitivity    /    " + p.reason
        elif d.r.cfg.origin == rc.sb.TITLES[1]:
            warn = "WJ01 generator charge classification only. The rate uncertainties are hypothetical."
        elif p.s == 0:
            warn = "No selected signal. The discovery targets have no finite solution."
        elif p.b < 10:
            warn = "Small expected counts. Validate the asymptotic approximation with exact or simulated tests."
        elif p.fit.pull > 4 or p.db / p.b > 0.3:
            warn = "Large shift or uncertainty. Validate the linear Gaussian approximation before interpreting Z."
        self.detail.setText(detail)
        self.tip.setText(tip)
        self.warn.setText(warn)
        for w in (self.tip, self.detail, self.warn):
            w.setToolTip(w.text())
        if m == 5:
            self.fill_table()
        self.timer.start(35)

    def key(self):
        m = self.views.checkedId()
        return io.TABLES[m if m != 5 else self.dataset.currentIndex()]

    def fill_table(self):
        head, rows = io.data(self.d, self.key())
        t = self.table
        t.clear()
        t.setColumnCount(len(head))
        t.setRowCount(len(rows))
        t.setHorizontalHeaderLabels([x.replace("_", " ") for x in head])
        for i, row in enumerate(rows):
            for j, x in enumerate(row):
                cell = QTableWidgetItem(fmt(x) if type(x) is float else str(x))
                cell.setToolTip(str(x))
                t.setItem(i, j, cell)
        t.resizeColumnsToContents()
        t.scrollToTop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start(85)

    def redraw(self):
        if self.loading:
            return
        for w in [
            self.detail,
            self.tip,
            self.warn,
            self.title,
            *(x for cs in self.cards for x in cs),
        ]:
            if w.isVisible():
                text = w.toolTip()
                if w.width() < 172:
                    text = (
                        text.replace("   /   LUMINOSITY", "   /   L [fb⁻¹]")
                        .replace("Unreachable", "No L")
                        .replace("  ·  ", " ")
                        .replace("Known B   ", "Fixed ")
                        .replace(" fb⁻¹", "")
                        .replace("   /   ", " / ")
                    )
                w.setText(w.fontMetrics().elidedText(text, Qt.ElideRight, w.width()))
        if self.views.checkedId() != 5:
            self.ax = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw()

    def inspect(self, event):
        m = self.views.checkedId()
        if m not in (0, 1) or event.inaxes is not self.ax or event.xdata is None:
            return
        x = event.xdata
        if m == 0 and x > 0:
            i = min(
                range(len(self.d.curve)),
                key=lambda j: abs(math.log(self.d.curve[j].lumi / x)),
            )
        elif m == 1:
            i = min(range(len(self.d.scan)), key=lambda j: abs(self.d.r.grid[j] - x))
        else:
            return
        self.point.setCurrentIndex(i)

    def open_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Open Signal & Background or Systematic Sensitivity",
            "",
            "Study (*.zip)",
        )
        if not f:
            return
        try:
            self.register(io.reopen(Path(f)), Path(f).stem)
        except ERRORS as exc:
            status(self.message, exc, True)

    def export(self, what):
        if self.pending:
            return
        ext, filters = {
            "csv": ("csv", "Table (*.csv)"),
            "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
            "zip": ("zip", "Study (*.zip)"),
        }[what]
        p, choice = QFileDialog.getSaveFileName(
            self, "Export", "Sensitivity-" + self.key() + "." + ext, filters
        )
        if not p:
            return
        try:
            path = Path(p)
            if not path.suffix:
                path = path.with_suffix(
                    "." + (choice.split("*.")[-1].strip(")") or ext)
                )
            if what == "csv":
                path.write_bytes(io.output(self.d, self.key()))
            elif what == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
