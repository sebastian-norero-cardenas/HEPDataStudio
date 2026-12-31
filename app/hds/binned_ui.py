# SPDX-License-Identifier: GPL-3.0-only
"""Edit a grid and its rate-preserving modes against one applied comparison."""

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
from . import binned as bn
from . import binned_io as io
from . import binned_plot as plot
from . import reach as rc
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .scale_ui import fmt
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, r=None):
    try:
        w = Binned(parent, r)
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


class Binned(StudioDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Binned Likelihood", (1450, 895))
        top.addStretch()
        self.mc = btn(
            " MC stats", "bars", "Include finite simulation statistics", "action"
        )
        top.addWidget(self.mc)
        self.mc.clicked.connect(self.show_mc)
        self.load = btn(
            " Open ZIP", "folder", "Open HDS-33, HDS-34 or HDS-35", "border"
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
        self.density = QCheckBox("Per unit")
        self.density.setChecked(True)
        self.band = QCheckBox("Fit ±1σ")
        self.band.setChecked(True)
        self.post = QCheckBox("Post-fit")
        self.post.setChecked(True)
        self.dataset = pick(
            [
                "Spectrum",
                "Poisson terms",
                "Nuisance shifts",
                "Bin search",
                "Bin covariance",
                "Responses",
                "Fine cells",
                "Folded flows",
                "Process shifts",
                "Shape template CSV",
            ]
        )
        for w in (self.density, self.band, self.post, self.dataset):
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
            " Use these bins",
            "curves",
            "Stage this partition for the fit",
            "border",
            32,
        )
        self.back.clicked.connect(self.use_bins)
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
        s.addWidget(self.workbench.section("Shape model"))
        self.sample = pick(bn.TITLES)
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
            self, s, ["Binning", "Shapes", "Inputs"], self.panels.setCurrentIndex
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
        l.addWidget(small("OBSERVABLE"))
        self.field = pick([])
        l.addWidget(self.field)
        self.low = field("")
        self.high = field("")
        self.cells = field("")
        strip(l, small("LOW"), small("HIGH"), small("CELLS"))
        strip(l, self.low, self.high, self.cells)
        self.span = btn(
            " Data range", "curves", "Show the full selection", "border", 31
        )
        l.addWidget(self.span)
        self.span.clicked.connect(self.fit_range)
        l.addWidget(line())
        l.addWidget(small("PARTITION SEARCH"))
        self.limit = field("")
        self.minimum = field("")
        self.retain = field("")
        strip(l, small("MAX BINS"), small("MIN B"), small("KEEP Z %"))
        strip(l, self.limit, self.minimum, self.retain)
        l.addWidget(
            wrap(
                "Suggest the fewest bins retaining the requested fraction of the best Z found. Min B applies to every fitted bin."
            )
        )
        self.group = pick(
            [
                "Suggested partition",
                "Custom boundaries",
                "One counting bin",
                "All fine cells",
            ]
        )
        l.addWidget(self.group)
        self.splits = field("")
        self.splits.setPlaceholderText("Split after cells, e.g. 4, 12, 16")
        l.addWidget(self.splits)
        self.edges = wrap("", MINT)
        l.addWidget(self.edges)
        l.addWidget(
            wrap(
                "Events outside the range are folded into the end cells. Widths refer to the displayed range.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("SHARED SHAPE RESPONSES    /    %"))
        panel, self.ratearea = stack(True, 0, 0)
        l.addWidget(panel)
        self.zero = btn(" Zero shapes", kind="border")
        self.default = btn(" Defaults", kind="action")
        self.zero.clicked.connect(lambda: self.set_shapes(True))
        self.default.clicked.connect(lambda: self.set_shapes(False))
        strip(l, self.zero, self.default)
        l.addWidget(
            wrap(
                "Tilt and curvature are independent Gaussian sources shared across bins and processes. Each response is centered to preserve its process yield."
            )
        )
        l.addWidget(line())
        l.addWidget(small("ADDITIONAL TEMPLATES"))
        self.template = btn(
            " Form CSV", "table", "Save a template for this grid", "border"
        )
        self.upload = btn(
            " Import CSV", "folder", "Load up to six custom sources", "action"
        )
        self.clear = btn(" Remove imported sources", kind="border", size=32)
        self.template.clicked.connect(self.export_template)
        self.upload.clicked.connect(self.import_template)
        self.clear.clicked.connect(self.clear_templates)
        strip(l, self.template, self.upload)
        l.addWidget(self.clear)
        self.template_note = wrap("", MINT)
        l.addWidget(self.template_note)
        l.addWidget(
            wrap(
                "Use one signed percentage per cell and background. A source name links all rows. Import replaces the additional templates. The rate component is removed."
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("COMMON CUTS"))
        self.cuts = wrap()
        l.addWidget(self.cuts)
        l.addWidget(line())
        l.addWidget(small("RATE MODEL   /   NORM, EXP, THEORY"))
        self.params = wrap()
        l.addWidget(self.params)
        l.addWidget(
            wrap(
                "Edit the input rates in Systematic Sensitivity, then use Binned fit. Signal-only errors vanish under the null hypothesis."
            )
        )
        l.addWidget(line())
        l.addWidget(small("MODEL SCOPE"))
        l.addWidget(
            wrap(
                "One shared Gaussian penalty plus independent Poisson terms. The fit constrains the total mean in each bin. Fit bands use the local inverse Hessian."
            )
        )
        l.addWidget(
            wrap(
                "Expected local Z. No MC nuisance parameters or trials correction. Validate chosen boundaries on independent simulation.",
                AMBER,
            )
        )
        l.addStretch()
        self.cancel = btn(" Discard", kind="border")
        self.apply = btn(
            " Apply fit", "save", "Run the fit and partition search", "primary"
        )
        strip(s, self.cancel, self.apply)
        self.apply.clicked.connect(self.commit)
        self.cancel.clicked.connect(self.restore)
        for w in (
            self.low,
            self.high,
            self.cells,
            self.limit,
            self.minimum,
            self.retain,
            self.splits,
        ):
            w.textChanged.connect(self.draft)
        self.field.currentIndexChanged.connect(self.draft)
        self.group.currentIndexChanged.connect(self.draft)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if r is None:
            self.select(0)
        else:
            self.register(bn.run(r), "Transferred model")

    def register(self, d, name):
        self.current = self.sample.count()
        self.sample.addItem(name)
        self.present(d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = bn.run(bn.example(j))
            self.current = j
            self.present(self.pool[j])
        except ERRORS as ex:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, ex, True)

    def present(self, r):
        self.loading = True
        self.d = r
        self.pool[self.current] = r
        self.sample.setCurrentIndex(self.current)
        c = r.c
        d = r.d
        self.focus.clear()
        self.focus.addItems(["Signal   /   " + p.name for p in d.r.signals])
        self.focus.setCurrentIndex(d.m.focus)
        self.summary.setText(
            f"{len(d.r.backgrounds)} backgrounds    ·    {len(d.r.cfg.cuts)} cuts    ·    {fmt(d.base.lumi)} fb⁻¹"
        )
        self.cuts.setText("\n".join(d.r.stages[1:]) or "Inclusive")
        self.params.setText(
            "\n".join(
                [
                    t.name + "    /    " + ",  ".join(f"{x:g}%" for x in d.rates[t])
                    for t in d.processes
                ]
            )
            + f"\nLuminosity  {d.m.lumi:g}%\nShared  /  Exp {d.m.experimental:g}%   ·   Theory {d.m.theory:g}%"
        )
        self.field.clear()
        self.field.addItems(bn.sb.fields(d.r.samples))
        self.field.setCurrentText(c.field)
        for w, v in [
            (self.low, c.low),
            (self.high, c.high),
            (self.cells, c.cells),
            (self.limit, c.max_bins),
            (self.minimum, c.minimum),
            (self.retain, c.retain),
        ]:
            w.setText(str(v))
        self.group.setCurrentIndex(0 if c.manual is None else 2 if not c.manual else 1)
        self.splits.setText(", ".join(map(str, r.splits)))
        self.splits.setEnabled(self.group.currentIndex() == 1)
        self.edges.setText(
            "Applied edges    /    " + "   ·   ".join(f"{x:.5g}" for x in r.boundaries)
        )
        if self.ratearea.count():
            self.ratearea.takeAt(0).widget().deleteLater()
        box, g = gridcols()
        for j, n in enumerate(["Process", "Tilt", "Curvature"]):
            g.addWidget(small(n), 0, j)
            g.setColumnStretch(j, 12 if j == 0 else 9)
        self.shapes = []
        for i, (p, row) in enumerate(zip(d.r.backgrounds, c.shapes, strict=True), 1):
            lab = free(label(p.name, 12, TEXT))
            lab.setToolTip(p.name)
            g.addWidget(lab, i, 0)
            entries = []
            for j, v in enumerate(row, 1):
                e = field(str(v))
                e.setMinimumWidth(0)
                e.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                e.textChanged.connect(self.draft)
                g.addWidget(e, i, j)
                entries.append(e)
            self.shapes.append(entries)
        self.ratearea.addWidget(box)
        self.templates = c.templates
        self.update_templates()
        self.loading = False
        self.lock(False)
        self.change_view()
        status(
            self.message,
            "Applied    /    "
            + d.r.cfg.origin
            + "    ·    Linear Gaussian modes    ·    Conditional fit under μ = 0",
        )

    def choose(self, j):
        try:
            r = self.d
            d = rc.run(r.d.r, replace(r.d.m, focus=j))
            self.present(bn.run(d, r.c))
        except ERRORS as ex:
            self.focus.setCurrentIndex(self.d.d.m.focus)
            status(self.message, ex, True)

    def show_mc(self):
        from .mc_ui import launch

        launch(self, self.message, self.d)

    def lock(self, pending):
        self.mc.setEnabled(not pending)
        self.pending = pending
        for w in (
            self.csv,
            self.load,
            self.sample,
            self.focus,
            self.save,
            self.back,
            self.upload,
            self.template,
        ):
            w.setEnabled(not pending)
        self.figure.setEnabled(not pending and self.views.checkedId() != 5)
        self.cancel.setEnabled(pending)
        self.apply.setEnabled(pending)

    def draft(self):
        if self.loading:
            return
        self.splits.setEnabled(self.group.currentIndex() == 1)
        self.lock(True)
        status(
            self.message,
            "Draft    /    Views retain the last applied fit. Apply or discard before exporting or importing templates.",
            True,
        )

    def restore(self):
        self.present(self.d)

    def commit(self):
        try:
            n = int(self.cells.text())
            j = self.group.currentIndex()
            manual = (
                None
                if j == 0
                else tuple(int(v) for v in self.splits.text().replace(",", " ").split())
                if j == 1
                else ()
                if j == 2
                else tuple(range(1, n))
                if 2 <= n <= bn.MAX_CELLS
                else ()
            )
            c = bn.Config(
                self.field.currentText(),
                float(self.low.text()),
                float(self.high.text()),
                n,
                tuple(tuple(float(v.text()) for v in row) for row in self.shapes),
                int(self.limit.text()),
                float(self.minimum.text()),
                float(self.retain.text()),
                manual,
                self.templates,
            )
            old = self.d.c
            if self.templates and (c.field, c.low, c.high, c.cells) != (
                old.field,
                old.low,
                old.high,
                old.cells,
            ):
                raise ValueError(
                    "Remove imported sources before changing the fine grid."
                )
            r = bn.run(self.d.d, c)
            if self.current < len(bn.TITLES):
                self.register(
                    r,
                    f"Fit {self.sample.count() - len(bn.TITLES) + 1}   ·   "
                    + r.d.signal.name,
                )
            else:
                self.present(r)
        except ERRORS as ex:
            status(self.message, ex, True)

    def fit_range(self):
        lo, hi = bn.sb.extent(self.d.d.r.samples, self.field.currentText())
        self.low.setText(str(lo))
        self.high.setText(str(hi))

    def set_shapes(self, zero):
        for fields, row in zip(self.shapes, bn.default(self.d.d).shapes, strict=True):
            for e, x in zip(fields, row, strict=True):
                e.setText("0" if zero else str(x))
        self.clear_templates()

    def update_templates(self):
        self.template_note.setText(
            "Additional    /    " + (", ".join(k for k, _ in self.templates) or "None")
        )
        self.clear.setEnabled(bool(self.templates))

    def clear_templates(self):
        if self.templates:
            self.templates = ()
            self.update_templates()
            self.draft()

    def import_template(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Read signed shape responses", "", "Template (*.csv)"
        )
        if not f:
            return
        try:
            with Path(f).open("rb") as src:
                self.templates = io.parse_templates(
                    src.read(2**20 + 1), self.d.d, self.d.c
                )
            self.update_templates()
            self.draft()
        except ERRORS as ex:
            status(self.message, ex, True)

    def export_template(self):
        f, _ = QFileDialog.getSaveFileName(
            self, "Export shape grid", "Templates.csv", "Template (*.csv)"
        )
        if not f:
            return
        try:
            Path(f).write_bytes(io.output(self.d, "templates"))
            status(self.message, "Saved    /    " + Path(f).name)
        except ERRORS as ex:
            status(self.message, ex, True)

    def use_bins(self):
        t = self.d.candidates[self.point.currentIndex()]
        self.tabs.button(0).click()
        self.group.setCurrentIndex(1 if t.splits else 2)
        self.splits.setText(", ".join(map(str, t.splits)))
        self.draft()

    def change_view(self):
        self.loading = True
        self.point.clear()
        r = self.d
        m = self.views.checkedId()
        if m in (0, 1):
            self.point.addItems(
                [
                    f"Bin {j + 1}    /    {a:.6g}  –  {b:.6g}"
                    for j, (a, b) in enumerate(
                        zip(r.boundaries[:-1], r.boundaries[1:], strict=True)
                    )
                ]
            )
            self.point.setCurrentIndex(int(r.prof.terms.argmax()))
        if m == 4:
            self.point.addItems(
                [
                    f"{i + 1} bins    /    Z {t.z:.5g}    ·    {t.method}"
                    for i, t in enumerate(r.candidates)
                ]
            )
            self.point.setCurrentIndex(r.recommended)
        self.loading = False
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.density.isChecked(),
            self.band.isChecked(),
            self.post.isChecked(),
            self.point.currentIndex(),
        )

    def render(self):
        if self.loading:
            return
        r = self.d
        p = r.prof
        v = self.view()
        m = v.mode
        self.track.setVisible(m in [0, 1, 4])
        self.back.setVisible(m == 4)
        self.density.setVisible(m == 0)
        self.band.setVisible(m == 0)
        self.post.setVisible(m == 3)
        self.dataset.setVisible(m == 5)
        self.deck.setCurrentIndex(int(m == 5))
        self.figure.setEnabled(not self.pending and m != 5)
        title = [
            "Background-only fit",
            "Bin contributions",
            "Largest nuisance shifts",
            "Post-fit correlations" if v.post else "Pre-fit correlations",
            "Partition search",
            "Model tables",
        ][m]
        self.title.setText(
            f"{title}    /    {r.d.signal.name}    ·    {r.d.base.lumi:g} fb⁻¹"
        )
        self.title.setToolTip(self.title.text())
        gain = p.z - r.d.base.fit.z
        for card, vals in zip(
            self.cards,
            [
                ("COUNTING   /   Z", short(r.d.base.fit.z), "One bin   ·   same cuts"),
                (
                    "BINNED   /   Z",
                    short(p.z),
                    f"ΔZ  {gain:+.3f}    ·    {r.count} bins",
                ),
                ("RATE ERRORS ONLY", short(r.rates.z), "Without shape errors"),
                ("KNOWN B   /   Z", short(r.known), "No nuisance shifts"),
            ],
            strict=True,
        ):
            for w, t in zip(card, vals, strict=True):
                w.setText(t)
                w.setToolTip(t)
        detail = f"q₀    /    Poisson {sum(p.terms):.4g}    +    Constraint {p.penalty:.4g}    =    {p.z**2:.5g}"
        tip = f"Search    /    {len(r.candidates)} bin counts    ·    {sum(t.count for t in r.candidates)} partitions tested    ·    Suggested {r.recommended + 1} bins"
        if m in (0, 1):
            j = v.active
            tip = f"Bin {j + 1}    /    S {r.ss[j]:.4g}    ·    B {r.bb[j]:.4g}    ·    B fit {p.fitted[j]:.4g}    ·    Poisson term {p.terms[j]:.4g}"
        if m == 2:
            tip = f"{len(r.names)} shared and process-specific parameters    ·    Widths from the null Hessian    ·    All pulls in Tables"
        if m == 3:
            tip = "Correlations of expected background yields. Dashes indicate zero variance."
        if m == 4:
            t = r.candidates[v.active]
            detail = f"{v.active + 1} bins    /    Z {t.z:.5g}    ·    {t.method}    ·    {t.count} valid candidates    ·    Best Z found {r.best:.5g}"
            tip = "Edges    /    " + "   ·   ".join(
                f"{x:.5g}" for x in r.edges[[0, *t.splits, r.c.cells]]
            )
        warn = "Expected local Z    ·    MC errors excluded    ·    Validate optimized boundaries independently"
        if r.unstable:
            warn = "Negative fitted component. Only total bin means are constrained. Review the model."
        elif r.d.r.cfg.origin == bn.sb.TITLES[1]:
            warn = "HCS generator charge classification only. Large pulls require checking the response model."
        elif min(r.bb) < 5:
            warn = (
                "Small expected counts. Check asymptotic results with simulated tests."
            )
        elif any(a or b for _, a, b in r.flows):
            warn = "Tails folded into end bins. See Tables for yields. MC errors and trials are excluded."
        for w, t in [(self.detail, detail), (self.tip, tip), (self.warn, warn)]:
            w.setText(t)
            w.setToolTip(t)
        if m == 5:
            self.fill_table()
        self.timer.start(35)

    def key(self):
        j = self.views.checkedId()
        return io.TABLES[self.dataset.currentIndex() if j == 5 else [0, 1, 2, 4, 3][j]]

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
                w.setText(
                    w.fontMetrics().elidedText(w.toolTip(), Qt.ElideRight, w.width())
                )
        if self.views.checkedId() != 5:
            self.ax = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw()

    def inspect(self, event):
        if event.inaxes is not self.ax or event.xdata is None:
            return
        m = self.views.checkedId()
        if m == 0:
            i = sum(event.xdata >= x for x in self.d.boundaries[1:-1])
        elif m in (1, 4):
            i = round(event.xdata) - 1
        else:
            return
        if 0 <= i < self.point.count():
            self.point.setCurrentIndex(i)

    def open_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Open HDS-33, HDS-34 or HDS-35 study",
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
            self, "Export", "Binned-" + self.key() + "." + ext, filters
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
