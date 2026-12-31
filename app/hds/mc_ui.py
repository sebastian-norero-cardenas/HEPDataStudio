# SPDX-License-Identifier: GPL-3.0-only
"""Monte Carlo Statistics dialog, including independent toy validation."""

from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QProgressDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import binned as bn
from . import mc_io as io
from . import mc_joint
from . import mc_plot as plot
from . import mc_stats as mc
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
        w = Stats(parent, r)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


class Worker(QThread):
    progress = Signal(int)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn
        self.error = None

    def run(self):
        try:
            self.value = self.fn()
        except Exception as e:  # noqa: BLE001 - report worker failures across Qt event loop
            self.error = str(e) or "Computation failed."


class Stats(StudioDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Monte Carlo Statistics", (1450, 895))
        top.addStretch()
        self.limits = btn(
            " Limits", "curves", "Transfer applied bins to expected limits", "action"
        )
        top.addWidget(self.limits)
        self.limits.clicked.connect(self.send_limits)
        self.load = btn(" Open ZIP", "folder", "Open HDS-33 to HDS-36", "border")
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
        self.dataset = pick(
            [
                "MC budget",
                "Precision",
                "Fit comparison",
                "Bin search",
                "Calibration",
                "Strata",
                "Responses",
                "Pulls",
                "Trial values",
                "Signal",
            ]
        )
        self.cal = pick(["Fast check", "Full check"])
        self.cal.setMinimumWidth(130)
        self.dataset.setMinimumWidth(134)
        for w in (self.dataset, self.cal):
            h.addWidget(w)
            w.currentIndexChanged.connect(self.render)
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
        s.addWidget(self.workbench.section("Simulation"))
        self.sample = pick(bn.TITLES)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Precision", "Binning", "Toys"], self.panels.setCurrentIndex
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
        l.addWidget(small("BACKGROUND MC    /    FIXED LUMINOSITY"))
        self.factor = field("")
        self.target = field("")
        strip(l, small("MC FACTOR"), small("TARGET Z  %"))
        strip(l, self.factor, self.target)
        for n in [1, 10, 100]:
            b = btn(f"×{n}", kind="border", size=30)
            b.clicked.connect(lambda checked=False, n=n: self.factor.setText(str(n)))
            if n == 1:
                buttons = []
            buttons.append(b)
        strip(l, *buttons)
        l.addWidget(
            wrap(
                "Increase background MC precision at fixed yields. The factor scales effective counts, leaving signal, rates and shape responses unchanged."
            )
        )
        l.addWidget(line())
        self.exposure = wrap("", MINT)
        self.quality = wrap("", AMBER)
        l.addWidget(self.exposure)
        l.addWidget(self.quality)
        l.addWidget(line())
        l.addWidget(small("LIKELIHOOD"))
        l.addWidget(
            wrap(
                "Separate Poisson constraints for populated background strata. The two lite fits use one constraint per bin. All three share the input rate and shape model."
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("MC-AWARE SEARCH"))
        self.limit = field("")
        self.minimum = field("")
        self.retain = field("")
        strip(l, small("MAX BINS"), small("MIN EFFECTIVE"), small("KEEP Z  %"))
        strip(l, self.limit, self.minimum, self.retain)
        self.group = pick(["Original edges", "Custom boundaries", "One counting bin"])
        l.addWidget(self.group)
        self.splits = field("")
        self.splits.setPlaceholderText("Split after fine cells, e.g. 4, 8, 14")
        l.addWidget(self.splits)
        self.recommend = btn("Use suggested partition", kind="action")
        l.addWidget(self.recommend)
        self.recommend.clicked.connect(lambda: self.stage(self.d.rec))
        self.selection = wrap("", MINT)
        l.addWidget(self.selection)
        l.addWidget(
            wrap(
                "Min effective is a search criterion. You can inspect the original or manual bins below the floor. Pink bars mark those bins in Precision. The original minimum B still applies."
            )
        )
        l.addWidget(
            wrap(
                "Candidates maximize the profiled Z by process. Larger grids use a heuristic. Validate on independent events before interpreting gains.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("PSEUDOEXPERIMENTS"))
        self.seed = field("")
        self.toys = field("")
        strip(l, small("TRIALS PER HYPOTHESIS"), small("RANDOM SEED"))
        strip(l, self.toys, self.seed)
        l.addWidget(
            wrap(
                "Apply fit runs the fast Poisson lite check with one auxiliary per bin and no Gaussian shifts. Both data and auxiliary counts fluctuate. Use 100–50,000 trials, or 0 to disable."
            )
        )
        l.addWidget(line())
        self.full = btn(
            "Run full check",
            "curves",
            "Fluctuate process MC, data and systematic measurements",
            "action",
        )
        self.full.clicked.connect(self.check_full)
        l.addWidget(self.full)
        l.addWidget(
            wrap(
                "Full check includes all correlated systematics and positive-weight process strata. Use up to 16 bins and 5,000 trials per hypothesis. A failed fit stops the run."
            )
        )
        self.full_info = wrap(
            "Full trials are session-only. Export their CSV before changing studies.",
            AMBER,
        )
        l.addWidget(self.full_info)
        l.addStretch()
        self.cancel = btn(" Discard", kind="border")
        self.apply = btn(
            " Apply fit", "save", "Update the profile, search and fast toys", "primary"
        )
        strip(s, self.cancel, self.apply)
        self.apply.clicked.connect(self.commit)
        self.cancel.clicked.connect(lambda: self.present(self.d, True))
        for w in [
            self.factor,
            self.target,
            self.minimum,
            self.limit,
            self.retain,
            self.seed,
            self.toys,
            self.splits,
        ]:
            w.textChanged.connect(self.draft)
        self.group.currentIndexChanged.connect(self.draft)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        self.joint = None
        if r is None:
            self.select(0)
        else:
            self.register(mc.run(r), "Transferred fit")

    def send_limits(self):
        from .limit_ui import launch

        launch(self, self.message, self.d)

    def register(self, d, title):
        self.current = self.sample.count()
        self.sample.addItem(title)
        self.present(d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = mc.run(bn.run(bn.example(j)))
            self.current = j
            self.present(self.pool[j])
        except ERRORS as exc:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, exc, True)

    def present(self, d, keep=False):
        self.loading = True
        if not keep:
            self.joint = None
            self.cal.setCurrentIndex(0)
        self.cal.setEnabled(self.joint is not None)
        self.pool[self.current] = self.d = d
        self.sample.setCurrentIndex(self.current)
        c = d.c
        for name in ["factor", "target", "limit", "minimum", "retain", "seed", "toys"]:
            getattr(self, name).setText(str(getattr(c, name)))
        self.summary.setText(
            f"{d.r.d.signal.name}    ·    {d.r.d.base.lumi:g} fb⁻¹    ·    {d.count} bins    ·    {d.r.c.field}"
        )
        self.group.setCurrentIndex(0 if c.manual is None else 1 if c.manual else 2)
        self.splits.setText(", ".join(map(str, d.splits)))
        self.selection.setText(
            f"Suggested   /   {d.recommended + 1} bins   ·   Z {d.candidates[d.recommended].z:.4f}\nApplied edges   /   "
            + "  ·  ".join(f"{t:.5g}" for t in d.edges)
        )
        need = f"×{d.needed:.3g}" if d.needed else "Unavailable"
        self.exposure.setText(
            f"Target    /    {c.target:g}% of fixed-template Z\nRequired MC    /    {need} relative to input\nMinimum effective B    /    {min(d.neff) * c.factor:.3g}"
        )
        kind = (
            "Signed strata"
            if d.signed
            else "Variable weights"
            if d.weighted
            else "Constant weights per stratum"
        )
        self.quality.setText(
            f"{kind}    ·    {int(sum(d.below))} below floor\n"
            + (
                "Effective Poisson approximation"
                if d.weighted
                else "Poisson counts per populated stratum"
            )
        )
        self.loading = False
        self.lock(False)
        self.change_view()
        status(
            self.message,
            "Applied    /    "
            + d.r.d.r.cfg.origin
            + "    ·    "
            + str(len(d.labels))
            + " background strata    ·    conditional discovery fit",
        )

    def lock(self, pending):
        self.pending = pending
        self.splits.setEnabled(self.group.currentIndex() == 1)
        for w in [
            self.limits,
            self.sample,
            self.csv,
            self.save,
            self.load,
            self.back,
            self.full,
            self.recommend,
        ]:
            w.setEnabled(not pending)
        self.figure.setEnabled(not pending and self.views.checkedId() != 5)
        self.apply.setEnabled(pending)
        self.cancel.setEnabled(pending)

    def draft(self):
        if self.loading:
            return
        self.lock(True)
        status(
            self.message,
            "Draft    /    Showing the previous fit. Apply or discard before export.",
            True,
        )

    def stage(self, cuts):
        self.tabs.button(1).click()
        self.group.setCurrentIndex(1 if cuts else 2)
        self.splits.setText(", ".join(map(str, cuts)))
        self.draft()

    def use_bins(self):
        if self.views.checkedId() == 3:
            self.stage(self.d.candidates[self.point.currentIndex()].splits)
        else:
            self.tabs.button(0).click()
            self.factor.setText(str(float(self.d.grid[self.point.currentIndex()])))
            self.draft()

    def commit(self):
        try:
            j = self.group.currentIndex()
            manual = (
                None
                if j == 0
                else ()
                if j == 2
                else tuple(int(v) for v in self.splits.text().replace(",", " ").split())
            )
            c = mc.Config(
                float(self.factor.text()),
                float(self.minimum.text()),
                int(self.limit.text()),
                float(self.retain.text()),
                float(self.target.text()),
                manual,
                int(self.seed.text()),
                int(self.toys.text()),
            )
            task = lambda: mc.run(self.d.r, c)
            d = self.background(task) if c.toys > 5000 else task()
            if self.current < len(bn.TITLES):
                self.register(
                    d,
                    f"Fit {self.sample.count() - len(bn.TITLES) + 1}   ·   {d.r.d.signal.name}",
                )
            else:
                self.present(d)
        except ERRORS as ex:
            status(self.message, ex, True)

    def background(self, task):
        wait = QProgressDialog("Recomputing finite templates…", "", 0, 0, self)
        wait.setCancelButton(None)
        wait.setWindowTitle("Monte Carlo Statistics")
        job = Worker(task, self)
        job.finished.connect(wait.accept)
        job.start()
        wait.exec()
        job.wait()
        wait.deleteLater()
        job.deleteLater()
        if job.error:
            raise ValueError(job.error)
        return job.value

    def check_full(self):
        d = self.d
        progress = QProgressDialog(
            "Profiling background and signal toys…", "Stop", 0, 2 * d.c.toys + 1, self
        )
        progress.setWindowTitle("Full-model check")
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)

        def step(n):
            if worker.isInterruptionRequested():
                raise ValueError("Full check stopped.")
            if not n % 10:
                worker.progress.emit(n)

        worker = Worker(lambda: mc_joint.run(d, step), self)
        worker.progress.connect(progress.setValue)
        worker.finished.connect(progress.accept)
        progress.canceled.connect(worker.requestInterruption)
        worker.start()
        progress.exec()
        if worker.isRunning():
            worker.requestInterruption()
        worker.wait()
        progress.deleteLater()
        worker.deleteLater()
        if worker.error:
            status(self.message, worker.error, True)
            return
        self.joint = worker.value
        self.cal.setEnabled(True)
        self.cal.setCurrentIndex(1)
        self.views.button(4).click()
        status(
            self.message,
            "Full model    /    Use CSV to keep the full trials. Save ZIP includes the fast check and the inputs.",
        )

    def active_cal(self):
        return self.joint if self.cal.currentIndex() == 1 else None

    def change_view(self):
        self.loading = True
        d = self.d
        m = self.views.checkedId()
        self.point.clear()
        if m == 0:
            self.point.addItems(
                [
                    f"×{x:.4g}    /    Z {p[0].z:.5g}"
                    for x, p in zip(d.grid, d.scan, strict=True)
                ]
            )
            self.point.setCurrentIndex(int(np.argmin(abs(d.grid - d.c.factor))))
        if m == 1:
            self.point.addItems(
                [
                    f"Bin {i + 1}    /    {d.edges[i]:.5g} – {d.edges[i + 1]:.5g}"
                    for i in range(d.count)
                ]
            )
            self.point.setCurrentIndex(int(np.argmin(d.neff)))
        if m == 2:
            self.point.addItems(["Fixed templates", *mc.METHODS])
            self.point.setCurrentIndex(1)
        if m == 3:
            self.point.addItems(
                [
                    f"{len(t.splits) + 1} bins    /    Z {t.z:.5f}    ·    {t.method}"
                    for t in d.candidates
                ]
            )
            self.point.setCurrentIndex(d.recommended)
        if m == 4 and d.toys:
            self.point.addItems([f"√q₀ > {v[0]:.5g}" for v in d.toys.tails])
            self.point.setCurrentIndex(3)
        self.loading = False
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(), self.point.currentIndex(), self.active_cal()
        )

    def render(self):
        if self.loading:
            return
        d = self.d
        v = self.view()
        m = v.mode
        j = v.active
        self.track.setVisible(m != 5 and self.point.count() > 0)
        self.back.setVisible(m in [0, 3])
        self.back.setText(" Use this factor" if m == 0 else " Use these bins")
        self.dataset.setVisible(m == 5)
        self.cal.setVisible(
            m == 4 or (m == 5 and self.dataset.currentIndex() in [4, 8])
        )
        self.deck.setCurrentIndex(int(m == 5))
        self.figure.setEnabled(not self.pending and m != 5)
        titles = [
            "Sensitivity vs. simulated statistics",
            "Effective background statistics",
            "Likelihood decomposition",
            "Constrained partition search",
            "Tail calibration",
            "Model tables",
        ]
        t = titles[m] + "    /    " + d.r.d.signal.name
        self.title.setToolTip(t)
        self.title.setText(t)
        gain = 100 * d.p.z / d.base.z if d.base.z else 0.0
        for card, values in zip(
            self.cards,
            [
                (
                    "FIXED MC   /   Z",
                    f"{d.base.z:.3f}",
                    f"{d.count} bins    ·    same edges",
                ),
                (
                    "BB PROCESS   /   Z",
                    f"{d.p.z:.3f}",
                    f"{gain:.1f}% retained" if d.base.z else "No signal",
                ),
                ("POISSON LITE", f"{d.fits[1].z:.3f}", "One control per bin"),
                (
                    "GAUSSIAN LITE",
                    f"{d.fits[2].z:.3f}",
                    f"MC factor    ×{d.c.factor:g}",
                ),
            ],
            strict=True,
        ):
            for w, t in zip(card, values, strict=True):
                w.setText(t)
                w.setToolTip(t)
        detail = f"Profile    /    Data {sum(d.p.poisson):.4g}    +    Systematics {d.p.penalty:.4g}    +    MC {sum(d.p.aux):.4g}    =    {d.p.z**2:.5g}"
        tip = f"Search    /    {sum(t.count for t in d.candidates)} partitions    ·    {d.recommended + 1} suggested bins"
        warn = "Local expected Z    ·    Fixed weight normalization    ·    Validate optimized edges on independent events"
        if d.signed:
            warn = "Positive and negative weights separated. Check cancellation and the independence assumption."
        if d.negative:
            warn = "Negative adjusted background component. Review linear systematic responses."
        if d.r.d.r.cfg.origin == bn.sb.TITLES[1]:
            warn = "HCS charge control only. Large systematic shifts require review."
        if m == 0:
            x = d.scan[j]
            tip = f"Selected    ×{d.grid[j]:.4g}    /    Process {x[0].z:.5g}    ·    Poisson {x[1].z:.5g}    ·    Gaussian {x[2].z:.5g}"
        if m == 1:
            detail = f"Bin {j + 1}    /    S {d.s[j]:.4g}    ·    B {d.b[j]:.4g}    ·    MC error {np.sqrt(d.var[j] / d.c.factor):.4g}    ·    {100 / np.sqrt(d.neff[j] * d.c.factor):.2f}%"
            tip = f"Input    /    {sum(d.raw[j])} events    ·    Effective B {d.neff[j]:.4g}    ·    Effective signal {d.s_eff[j]:.4g}    ·    Fitted MC shift {d.p.shift[j]:+.4g}"
        if m == 2:
            t = io.data(d, "methods")[1][j]
            detail = f"{t[0]}    /    Z {t[1]:.5g}    ·    Data {t[2]:.4g}    +    Systematics {t[3]:.4g}    +    MC {t[4]:.4g}"
            tip = "All components are evaluated at the same conditional minimum within each method."
        if m == 3:
            t = d.candidates[j]
            detail = f"Selected    /    {j + 1} bins    ·    {t.count} tested    ·    Z {t.z:.5g}    ·    Best search Z {d.best:.5g}"
            tip = "Edges    /    " + "   ·   ".join(
                f"{x:.5g}" for x in d.r.edges[[0, *t.splits, d.r.c.cells]]
            )
            warn = "The search enforces both floors. Original or manual bins may be below the effective-count floor."
        if m == 4 or (m == 5 and self.dataset.currentIndex() in [4, 8]):
            toys = v.cal or d.toys
            warn = (
                "Full check    ·    Session only. Export trials separately as CSV."
                if v.cal
                else "Fast check    ·    Aggregate Poisson constraints only. Gaussian systematics disabled."
            )
            if toys:
                row = toys.tails[j if j >= 0 else 3]
                detail = f"Asimov {toys.expected:.4f}σ    /    Median H₁ {np.median(toys.alt):.4f}σ    ·    {len(toys.alt):,} trials per hypothesis"
                tip = f"H₀    /    {row[1]} exceedances    ·    95% Wilson [{row[3]:.3g}, {row[4]:.3g}]    ·    Asymptotic {row[5]:.4g}"
        for w, t in [(self.detail, detail), (self.tip, tip), (self.warn, warn)]:
            w.setText(t)
            w.setToolTip(t)
        if m == 5:
            self.fill_table()
        self.timer.start(35)

    def key(self):
        j = self.views.checkedId()
        return io.TABLES[self.dataset.currentIndex() if j == 5 else j]

    def fill_table(self):
        head, rows = io.data(self.d, self.key(), self.active_cal())
        t = self.table
        if self.key() == "toys" and len(rows) > 1000:
            rows = rows[:1000]
            self.title.setToolTip("First 1,000 trials    /    CSV exports all")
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
            i = int(
                np.argmin(abs(np.log(self.d.grid) - np.log(max(event.xdata, 0.00001))))
            )
        elif m in (1, 3):
            i = round(event.xdata) - 1
        elif m == 2:
            i = round(event.xdata)
        elif m == 4 and self.d.toys:
            i = int(
                np.argmin(
                    abs(np.array([t[0] for t in self.d.toys.tails]) - event.xdata)
                )
            )
        else:
            return
        if 0 <= i < self.point.count():
            self.point.setCurrentIndex(i)

    def open_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Open HDS-33 to HDS-36 study",
            "",
            "Study (*.zip)",
        )
        if not f:
            return
        try:
            self.register(self.background(lambda: io.reopen(Path(f))), Path(f).stem)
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
            self,
            "Export",
            (
                "MC-Full-"
                if self.active_cal() and self.cal.isVisible() and what != "zip"
                else "MC-"
            )
            + ("toys" if self.views.checkedId() == 4 and what == "csv" else self.key())
            + "."
            + ext,
            filters,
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
                path.write_bytes(
                    io.output(
                        self.d,
                        "toys" if self.views.checkedId() == 4 else self.key(),
                        self.active_cal(),
                    )
                )
            elif what == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
