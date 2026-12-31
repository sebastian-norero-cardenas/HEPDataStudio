# SPDX-License-Identifier: GPL-3.0-only
"""Exclusion & Limits dialog, expected bands and model checks."""

from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QProgressDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import limit_io as io
from . import limit_plot as plot
from . import limit_toys
from . import limits as lm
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
        w = Limits(parent, r)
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


class Limits(StudioDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Exclusion & Limits", (1450, 895))
        top.addStretch()
        self.observed = btn(" Observed", "bars", "Design a blinded analysis", "action")
        top.addWidget(self.observed)
        self.observed.clicked.connect(self.send_observed)
        self.load = btn(" Open ZIP", "folder", "Open HDS-33 to HDS-37", "border")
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

        self.dataset = pick([name.title() for name in io.TABLES])
        self.unit = pick(lm.UNITS)
        self.cal = pick(["Fixed templates", "Joint model"])
        self.other = QCheckBox("Compare")
        self.other.setChecked(True)
        self.other.toggled.connect(self.render)
        h.addWidget(self.other)
        for w in [self.dataset, self.unit, self.cal]:
            h.addWidget(w)
            w.setMinimumWidth(151)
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
        s.addWidget(self.workbench.section("Expected limits"))
        self.sample = pick(lm.DEMO)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Limits", "Errors", "Toys"], self.panels.setCurrentIndex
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
        self.focus = pick([])
        self.method = pick(lm.MODES)
        self.level = pick(["95%", "90%"])
        self.axis = pick(lm.AXES)
        l.addWidget(small("REFERENCE SIGNAL"))
        l.addWidget(self.focus)
        strip(l, small("CONSTRUCTION"), small("CONFIDENCE"))
        strip(l, self.method, self.level)
        l.addWidget(line())
        l.addWidget(small("BRAZIL PLOT    /    SCAN AXIS"))
        l.addWidget(self.axis)
        self.low = field("")
        self.high = field("")
        self.steps = field("")
        strip(l, small("MIN  fb⁻¹"), small("MAX  fb⁻¹"), small("POINTS"))
        strip(l, self.low, self.high, self.steps)
        self.masses = field("")
        self.masses.setPlaceholderText("Ordered like input signals, e.g. 110, 140")
        l.addWidget(small("MASS PER SIGNAL    /    GeV"))
        l.addWidget(self.masses)
        self.help = wrap("", MINT)
        l.addWidget(self.help)
        l.addStretch()
        l = page()
        self.flags = ["signal", "background", "signal_mc", "background_mc"]
        l.addWidget(small("PROFILE UNCERTAINTIES"))
        for key, title in zip(
            self.flags,
            [
                "Signal rates and shape",
                "Background rates and shape",
                "Signal simulation",
                "Background simulation",
            ],
            strict=True,
        ):
            w = QCheckBox(title)
            setattr(self, key, w)
            l.addWidget(w)
            w.toggled.connect(self.draft)
        self.signal_factor = field("")
        self.tilt = field("")
        self.curve = field("")
        l.addWidget(line())
        self.binfo = wrap("", MINT)
        l.addWidget(self.binfo)
        l.addWidget(small("SIGNAL MC FACTOR    /    FIXED YIELD"))
        l.addWidget(self.signal_factor)
        strip(l, small("SIGNAL TILT  %"), small("CURVATURE  %"))
        strip(l, self.tilt, self.curve)
        l.addWidget(
            wrap(
                "Shared nuisances use the same coordinate for signal and background. Shape shifts preserve yield. Review pulls and cancellations before interpreting a limit."
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("PSEUDOEXPERIMENTS"))
        self.toys = field("")
        self.seed = field("")
        strip(l, small("TRIALS PER MODEL"), small("SEED"))
        strip(l, self.toys, self.seed)
        l.addWidget(
            wrap(
                "Apply runs a Poisson check with fixed predictions at their own median limit. Enter 100–50,000 trials per hypothesis or 0 to disable."
            )
        )
        self.full = btn(
            " Run joint check",
            "curves",
            "Profile data, auxiliaries and systematic shifts",
            "action",
        )
        l.addWidget(self.full)
        self.full.clicked.connect(self.check_full)
        l.addWidget(
            wrap(
                "The joint check fluctuates data, active MC counts and Gaussian measurements at the applied limit. Up to 16 bins and 5,000 trials per hypothesis with positive weights. Save ZIP keeps both checks.",
                MINT,
            )
        )
        self.counting = wrap("", AMBER)
        l.addWidget(line())
        l.addWidget(self.counting)
        l.addStretch()
        self.cancel = btn("Discard", kind="border")
        self.apply = btn(" Apply limits", "save", "Compute expected limits", "primary")
        strip(s, self.cancel, self.apply)
        self.apply.clicked.connect(self.commit)
        self.cancel.clicked.connect(lambda: self.present(self.d))
        self.fields = [
            "low",
            "high",
            "steps",
            "signal_factor",
            "tilt",
            "curve",
            "toys",
            "seed",
        ]
        for key in [*self.fields, "masses"]:
            getattr(self, key).textChanged.connect(self.draft)
        for w in [self.level, self.method, self.axis, self.focus]:
            w.currentIndexChanged.connect(self.draft)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if r is None:
            self.select(0)
        else:
            self.register(lm.run(r), "Transferred fit")

    def send_observed(self):
        from .observed_ui import launch

        launch(self, self.message, self.d)

    def register(self, d, title):
        self.current = self.sample.count()
        self.sample.addItem(title)
        self.present(d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = lm.run(lm.example(j))
            self.current = j
            self.present(self.pool[j])
        except ERRORS as exc:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, exc, True)

    def present(self, d):
        self.loading = True
        self.pool[self.current] = self.d = d
        self.sample.setCurrentIndex(self.current)
        t = d.t
        c = d.c
        self.cal.setEnabled(d.joint is not None)
        self.cal.setCurrentIndex(int(d.joint is not None))
        self.focus.clear()
        self.focus.addItems([q.name for q in d.d.r.d.r.signals])
        self.focus.setCurrentIndex(c.focus)
        self.level.setCurrentIndex(int(c.level == 90))
        self.method.setCurrentIndex(c.method)
        self.axis.setCurrentIndex(c.axis)
        for key in self.fields:
            getattr(self, key).setText(str(getattr(c, key)))
        for key in self.flags:
            getattr(self, key).setChecked(getattr(c, key))
        self.masses.setText(", ".join(map(str, c.masses)))
        self.summary.setText(
            f"{len(t.b)} bins    ·    {t.lumi:g} fb⁻¹    ·    S {sum(t.s):.4g}    ·    B {sum(t.b):.4g}"
        )
        self.binfo.setText(
            f"Background MC   ×{d.d.c.factor:g}    ·    {len(t.names)} sources"
        )
        x = d.count[c.method]
        self.counting.setText(
            f"Single bin with known yields   /   k = {x[1]}\nExact μ   {x[5]:.6g}    ·    Asymptotic   {x[6]:.6g}"
        )
        self.loading = False
        self.lock(False)
        self.change_view()
        status(
            self.message,
            "Expected only    /    "
            + d.d.r.d.r.cfg.origin
            + "    ·    Background Asimov data    ·    Reference cards stay fixed while inspecting the scan.",
        )

    def lock(self, pending):
        self.pending = pending
        self.observed.setEnabled(not pending)
        mass = self.axis.currentIndex() == 1
        for w in [self.low, self.high, self.steps]:
            w.setEnabled(not mass)
        self.masses.setEnabled(mass)
        self.help.setText(
            "One hypothesis per signal. Input order follows the reference list. Each point uses the same background and cuts."
            if mass
            else "Bracket the reference luminosity with 3–41 points. Exposure changes while simulated sample sizes stay fixed."
        )
        for w in [self.sample, self.csv, self.save, self.load]:
            w.setEnabled(not pending)
        self.full.setEnabled(not pending and self.d.fast is not None)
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

    def commit(self):
        try:
            masses = (
                tuple(float(x) for x in self.masses.text().replace(",", " ").split())
                if self.axis.currentIndex()
                else ()
            )
            c = lm.Config(
                level=[95, 90][self.level.currentIndex()],
                method=self.method.currentIndex(),
                axis=self.axis.currentIndex(),
                focus=self.focus.currentIndex(),
                masses=masses,
                **{key: getattr(self, key).isChecked() for key in self.flags},
                **{
                    key: (int if key in ("steps", "toys", "seed") else float)(
                        getattr(self, key).text()
                    )
                    for key in self.fields
                },
            )
            d = self.run_task(lambda: lm.run(self.d.d, c))
            if self.current < len(lm.DEMO):
                self.register(
                    d,
                    f"Study {self.sample.count() - len(lm.DEMO) + 1}    ·    {d.t.name}",
                )
            else:
                self.present(d)
        except ERRORS as ex:
            status(self.message, ex, True)

    def run_task(self, task):
        wait = QProgressDialog("Profiling signal hypotheses…", "", 0, 0, self)
        wait.setCancelButton(None)
        wait.setWindowTitle("Expected limits")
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
            worker.progress.emit(n)

        worker = Worker(lambda: limit_toys.full(d, step), self)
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

        self.d.joint = worker.value
        self.cal.setEnabled(True)
        self.cal.setCurrentIndex(1)
        self.views.button(4).click()
        self.render()
        status(
            self.message,
            "Joint check complete    /    Save ZIP includes the trial values and the inputs.",
        )

    def change_view(self):
        self.loading = True
        d = self.d
        m = self.views.checkedId()
        self.point.clear()
        if m == 0:
            self.point.addItems(
                [
                    f"{p.label}    /    {p.x:.6g} " + ("GeV" if d.c.axis else "fb⁻¹")
                    for p in d.scan
                ]
            )
            self.point.setCurrentIndex(d.selected)
        if m == 1:
            self.point.addItems([f"Test μ    /    {u:.6g}" for u in d.mu_grid])
            self.point.setCurrentIndex(d.mu_grid.index(d.mu))
        if m == 2:
            self.point.addItems([x[0] for x in d.impact])
        if m == 3:
            self.point.addItems(
                [
                    f"Bin {i + 1}    /    {a:.5g} – {b:.5g}"
                    for i, (a, b) in enumerate(
                        zip(d.d.edges[:-1], d.d.edges[1:], strict=True)
                    )
                ]
            )
        self.loading = False
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.point.currentIndex(),
            self.unit.currentIndex(),
            self.other.isChecked(),
            bool(self.cal.currentIndex()),
        )

    def render(self):
        if self.loading:
            return
        d = self.d
        v = self.view()
        c = d.c
        t = d.t
        m = v.mode
        j = v.active
        u = v.unit
        self.track.setVisible(m < 4)
        self.other.setVisible(m == 0)
        self.unit.setVisible(m < 3)
        self.dataset.setVisible(m == 5)
        self.cal.setVisible(m == 4)
        self.deck.setCurrentIndex(int(m == 5))
        self.figure.setEnabled(not self.pending and m != 5)
        name = [
            "Expected upper limits",
            "Confidence curves",
            "Uncertainty impact",
            "Conditional fit",
            "Tail calibration",
            "Analysis tables",
        ][m]
        title = f"{name}    /    {t.name}    ·    {lm.MODES[c.method]} {c.level}%"
        self.title.setText(title)
        self.title.setToolTip(title)
        for group, values in zip(
            self.cards,
            [
                (
                    f"EXPECTED μ   /   {c.level}%",
                    f"{d.mu:.5g}",
                    f"{t.name}    ·    {lm.MODES[c.method]} median",
                ),
                (
                    "INPUT LIMIT",
                    f"{d.mu * t.input_fb:.4g} fb",
                    f"Reference   {t.input_fb:.4g} fb",
                ),
                (
                    "SELECTED LIMIT",
                    f"{d.mu * t.selected_fb:.4g} fb",
                    f"Acceptance   {100 * t.selected_fb / t.input_fb:.3g}%",
                ),
                ("CLs   /   μ = 1", f"{d.ref_cls:.4g}", f"CLs+b   {d.ref_sb:.4g}"),
            ],
            strict=True,
        ):
            for w, value in zip(group, values, strict=True):
                w.setText(value)
                w.setToolTip(value)

        def num(x):
            return "—" if x is None else f"{x:.5g}"

        detail = f"At the limit    /    qμ,A = {d.p.z**2:.5g}    ·    Data {sum(d.p.poisson):.4g}    +    Systematics {d.p.penalty:.4g}    +    MC {sum(d.p.aux):.4g}"
        tip = f"Reference    /    {t.name}   ·   {t.lumi:g} fb⁻¹    ·    {len(t.b)} bins    ·    {len(t.names)} nuisance responses"
        warn = "Pointwise expected limits    ·    Asymptotic bands    ·    No observed data"
        if m == 0:
            p = d.scan[j]
            detail = (
                "Selected    /    "
                + lm.UNITS[u]
                + "     −2σ      −1σ      Median      +1σ      +2σ        /        "
                + "     ·     ".join(num(lm.units(x, p.coeff[u])) for x in p.bands)
            )
            tip = (
                f"{p.label}    /    {lm.MODES[1 - c.method]} median    {num(lm.units(p.other, p.coeff[u]))}    ·    "
                + (
                    "Mass hypotheses share a common selection"
                    if c.axis
                    else "Fixed simulation size"
                )
            )
            if any(x is None for x in p.bands):
                warn = (
                    "—    No crossing resolved on the increasing branch up to μ = 10⁴"
                )
            elif not c.method and c.axis and tuple(c.masses) == lm.GRID:
                warn = "Synthetic mass shifts    ·    Shared events    ·    Pointwise expected limits only"
            elif c.method:
                warn = (
                    "The lower CLs+b bands are clipped at the physical boundary μ = 0."
                )
        if m == 1:
            a = d.test[j].z
            detail = f"μ {d.mu_grid[j]:.6g}    /    qμ,A {a * a:.5g}    ·    CLs {lm.expected(a, 0):.5g}    ·    CLs+b {lm.expected(a, 1):.5g}    ·    α {1 - c.level / 100:.3g}"
        if m == 2:
            name, value = d.impact[j]
            tip = f"{name}    /    {lm.UNITS[u]}    {num(lm.units(value, t.coeff[u]))}    ·    Refit each scenario separately"
            warn = "Effects overlap. Changes relative to the applied model are not additive."
        if m == 3:
            tip = f"Bin {j + 1}    /    B {t.b[j]:.5g}    ·    μS {d.mu * t.s[j]:.5g}    ·    Fitted {d.p.fitted[j]:.5g}    ·    MC shift {d.p.shift[j]:+.4g}"
        if m == 4:
            toy = d.joint if v.full else d.fast
            if toy:
                detail = f"μ {toy.mu:.5g}    /    CLs {num(toy.cls)} ± {num(toy.se)}    ·    CLs+b {num(toy.clsb)}    ·    Asimov qμ {toy.q:.5g}"
                tip = f"At or above threshold    /    B {toy.b_hits:,}    ·    S+B {toy.sb_hits:,}    ·    {len(toy.b):,} trials per hypothesis"
            warn = (
                "Joint model at the applied median    ·    Finite precision, single-point check"
                if v.full
                else "Fixed rates and shapes at their own median limit. Run the joint check in Toys to include uncertainties."
            )
        if m == 5:
            tip = (
                "All trials are included in CSV. Table preview shows the first 1,000."
                if self.key() == "toys"
                else "CSV exports the selected table. Empty cells denote unavailable results."
            )
        if d.d.signed or -1 in t.signs:
            warn = "Signed weights    ·    Check cancellations and independent-strata assumption"
        if d.d.r.d.r.cfg.origin == lm.sb.TITLES[1]:
            warn = "WJ01    ·    Generator-level charge control only. Review large shifts before interpretation."
        for w, value in [(self.detail, detail), (self.tip, tip), (self.warn, warn)]:
            w.setText(value)
            w.setToolTip(value)
        if m == 5:
            self.fill_table()
        self.timer.start(35)

    def key(self):
        j = self.views.checkedId()
        return io.TABLES[self.dataset.currentIndex() if j == 5 else j]

    def fill_table(self):
        head, rows = io.data(self.d, self.key())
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
                cell = QTableWidgetItem(
                    fmt(x) if type(x) is float else "—" if x is None else str(x)
                )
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
            x = np.array([p.x for p in self.d.scan])
            i = int(
                np.argmin(
                    abs(x - event.xdata)
                    if self.d.c.axis
                    else abs(np.log(x / max(event.xdata, 1.0e-20)))
                )
            )
        elif m == 1:
            i = int(
                np.argmin(
                    abs(
                        np.array(self.d.mu_grid) * self.d.t.coeff[self.view().unit]
                        - event.xdata
                    )
                )
            )
        elif m == 2 and event.ydata is not None:
            i = round(event.ydata)
        elif m == 3:
            i = round(event.xdata) - 1
        else:
            return
        if 0 <= i < self.point.count():
            self.point.setCurrentIndex(i)

    def open_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Open HDS-33 to HDS-37 study",
            "",
            "Study (*.zip)",
        )
        if not f:
            return
        try:
            self.register(self.run_task(lambda: io.reopen(Path(f))), Path(f).stem)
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
            "Limits-"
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
                    )
                )
            elif what == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
