# SPDX-License-Identifier: GPL-3.0-only
"""Global Significance dialog, expected bands and model checks."""

from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from . import lee
from . import lee_io as io
from . import lee_plot as plot
from . import observed as ob
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .scale_ui import fmt
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, r=None):
    try:
        w = Global(parent, r)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


class Global(SearchDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Global Significance", (1450, 895))
        top.addStretch()
        self.load = btn(" Open ZIP", "folder", "Open HDS-33 to HDS-39", "border")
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

        self.dataset = pick([name.title() for name in (*io.TABLES, io.EXTRA)])

        self.statistic = pick(["p values", "Z scores"])
        self.compare = QCheckBox("References")
        self.compare.setChecked(True)
        self.compare.toggled.connect(self.render)
        self.engine = pick(lee.METHODS)
        header.layout().addWidget(self.compare)
        for w in [self.statistic, self.engine, self.dataset]:
            h.addWidget(w)
            w.setMinimumWidth(128)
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
        s.addWidget(self.workbench.section("Global search"))
        self.sample = pick(lee.DEMO)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Run", "Precision", "Model"], self.panels.setCurrentIndex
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
        l.addWidget(small("BACKGROUND-ONLY EXPERIMENTS"))
        self.gaussian = field("")
        self.trials = field("")
        self.seed = field("")
        self.confidence = pick(["68%", "90%", "95%", "99%"])
        self.target = field("")
        strip(l, small("SCORE DRAWS"), small("PROFILE TOYS"))
        strip(l, self.gaussian, self.trials)
        strip(l, small("RANDOM SEED"), small("MC INTERVAL"))
        strip(l, self.seed, self.confidence)
        l.addWidget(small("BLIND THRESHOLD    /    LOCAL σ"))
        l.addWidget(self.target)
        self.quick = btn("Gaussian only", kind="border", size=31)
        self.full = btn("Set 4,096 toys", kind="action", size=31)
        self.quick.clicked.connect(lambda: self.trials.setText("0"))
        self.full.clicked.connect(lambda: self.trials.setText("4096"))
        strip(l, self.quick, self.full)
        self.info = wrap("", MINT)
        l.addWidget(self.info)
        l.addWidget(
            wrap(
                "Use 0 profile toys for a quick forecast. Full trials share counts and background measurements across the entire scan."
            )
        )
        l.addStretch()
        l = page()
        self.report = wrap("", MINT)
        l.addWidget(small("AT THE REFERENCE THRESHOLD"))
        l.addWidget(self.report)
        l.addWidget(line())
        self.compare_info = wrap("", TEXT)
        l.addWidget(self.compare_info)
        l.addWidget(
            wrap(
                "The exact binomial interval measures Monte Carlo precision. Empty tails give bounds, never infinite significance. Ratios based on very few local hits are unstable.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        self.model = wrap("", MINT)
        l.addWidget(small("DISCRETE FAMILY"))
        l.addWidget(self.model)
        l.addWidget(line())
        l.addWidget(
            wrap(
                "Gaussian draws use the signed score covariance under the null. The discovery statistic is the square of the positive score."
            )
        )
        l.addWidget(
            wrap(
                "Profile trials fluctuate the common data and background auxiliary measurements. Signal-only auxiliaries stay at their nominal readings. All active nuisance parameters are profiled.",
                TEXT,
            )
        )
        l.addWidget(
            wrap(
                "Define the grid before inspecting data. This correction covers the listed hypotheses only. Additional cuts and channels need their own calibration.",
                AMBER,
            )
        )
        l.addStretch()
        self.apply = btn(
            " Run scan", "curves", "Apply settings and calibrate the search", "primary"
        )
        self.discard = btn("Discard", kind="border")
        strip(s, self.discard, self.apply)
        self.apply.clicked.connect(self.commit)
        self.discard.clicked.connect(lambda: self.present(self.d))
        for w in [self.gaussian, self.trials, self.seed, self.target]:
            w.textChanged.connect(self.draft)
        self.confidence.currentIndexChanged.connect(self.draft)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)

        if r is None:
            self.select(0)
        else:
            self.register(lee.run(r), "Transferred study")

    def register(self, d, title):
        self.current = self.sample.count()
        self.sample.addItem(title)
        self.present(d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = lee.example(j)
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
        c = d.c
        for key in ["gaussian", "trials", "seed", "target"]:
            getattr(self, key).setText(str(getattr(c, key)))
        self.target.setEnabled(not d.opened)
        self.confidence.setCurrentIndex((68, 90, 95, 99).index(c.confidence))
        self.engine.setCurrentIndex(len(d.ensembles) - 1)
        self.engine.setEnabled(len(d.ensembles) > 1)
        self.summary.setText(
            f"{d.count} tests   ·   {d.r.t.lumi:g} fb⁻¹   ·   {ob.STATES[d.r.r.state]}"
        )
        self.info.setText(
            (
                f"Observed peak    /    {d.names[d.winner]}    ·    q₀ = {d.q:.5g}"
                if d.q
                else "No positive excess. Inclusive tail at zero."
            )
            if d.opened
            else "Design only    /    No observed statistic. Threshold set before opening SR."
        )
        self.model.setText(
            f"{int(d.r.mask.sum())} inference bins    ·    {d.count} hypotheses"
            + chr(10)
            + ", ".join(d.names)
        )
        self.table.clear()
        self.fig.clear()
        self.canvas.draw()
        self.loading = False
        self.lock(False)
        self.views.button(0).click()
        status(
            self.message,
            (d.r.r.source or "Design")
            + "    /    "
            + ob.STATES[d.r.r.state]
            + "    ·    Fixed discrete family    ·    One shared background experiment per row",
        )

    def lock(self, p):
        self.pending = p
        for w in [self.sample, self.csv, self.save, self.load]:
            w.setEnabled(not p)
        self.apply.setEnabled(p)
        self.discard.setEnabled(p)
        self.figure.setEnabled(not p and self.views.checkedId() != 5)

    def draft(self):
        if self.loading:
            return
        self.lock(True)
        status(
            self.message,
            "Draft    /    Showing the previous study. Run or discard changes before export.",
            True,
        )

    def commit(self):
        try:
            c = lee.Config(
                int(self.gaussian.text()),
                int(self.trials.text()),
                int(self.seed.text()),
                (68, 90, 95, 99)[self.confidence.currentIndex()],
                float(self.target.text()),
            )
            lee.check(c)
            d = self.run_task(
                lambda progress: lee.run(
                    self.d.r, c, lambda k: progress(k, c.trials * self.d.count)
                )
            )
            if self.current < len(lee.DEMO):
                self.register(
                    d, f"Run {self.sample.count() + 1}    ·    {d.names[d.winner]}"
                )
            else:
                self.present(d)
            self.tabs.button(1).click()
        except ERRORS as exc:
            status(self.message, exc, True)

    def change_view(self):
        self.loading = True
        d = self.d
        m = self.views.checkedId()
        self.point.clear()
        if m in (0, 4):
            self.point.addItems(
                [
                    f"{d.names[i]}    /    {x:g} GeV" if d.r.c.axis else d.names[i]
                    for i, x in enumerate(d.x)
                ]
            )
            self.point.setCurrentIndex(d.winner)
        if m in (2, 3):
            self.point.addItems([f"Local threshold    /    {z:.5g}σ" for z in d.grid])
            self.point.setCurrentIndex(d.selected)
        self.loading = False
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.point.currentIndex(),
            self.engine.currentIndex(),
            self.statistic.currentIndex(),
            self.compare.isChecked(),
        )

    def render(self):
        if self.loading:
            return
        d = self.d
        v = self.view()
        m = v.mode
        j = v.active
        e = d.ensembles[v.engine]
        g = e.tail
        self.statistic.setVisible(m == 0 and d.opened)
        self.compare.setVisible(m in [2, 3])
        self.dataset.setVisible(m == 5)
        self.engine.setVisible(m not in (4, 5))
        self.track.setVisible(m in (0, 2, 3, 4))
        self.deck.setCurrentIndex(int(m == 5))
        self.figure.setEnabled(not self.pending and m != 5)

        def f(x):
            return "—" if x is None else f"{x:.5g}"

        def pct(x):
            return f"{100 * x:.3g}%"

        def ztext(x):
            return f"{x:.4g}σ" if x is not None else "—"

        tag = (
            d.names[d.winner]
            if d.opened and d.q > 0
            else "Design"
            if not d.opened
            else "No excess"
        )
        title = (
            [
                "Local and global",
                "Background maxima",
                "Survival curves",
                "Trial factor",
                "Score correlations",
                "Numerical output",
            ][m]
            + "    /    "
            + tag
        )
        self.title.setText(title)
        self.title.setToolTip(title)
        rows = [
            ("LOCAL Z" if d.opened else "DESIGN Z", ztext(d.z), f"p asym.   {f(d.p)}"),
            (
                "GLOBAL Z",
                ztext(g.z),
                f"{d.c.confidence}% CI   {f(g.zlow)} – {f(g.zhigh)}",
            ),
            (
                "GLOBAL p",
                f(g.p) if g.hits else "< " + f(g.high),
                f"{g.hits:,} / {g.n:,} trials",
            ),
            (
                "TRIAL FACTOR",
                f"×{e.factor:.4g}" if e.factor is not None else "—",
                f"{e.local.hits:,} local hits",
            ),
        ]
        for group, items in zip(self.cards, rows, strict=True):
            for w, text in zip(group, items, strict=True):
                w.setText(text)
                w.setToolTip(text)
        nl = chr(10)
        self.report.setText(
            nl.join(
                [
                    f"{tag}    ·    q₀  {d.q:.5g}",
                    f"{lee.METHODS[e.method]}    ·    {e.n:,} trials",
                    f"Local p    {f(e.local.p)}    ({e.local.hits:,} hits)",
                    f"Global p    {f(g.p)}    ({g.hits:,} hits)",
                    f"{d.c.confidence}% CI    [{f(g.low)}, {f(g.high)}]",
                    f"Z interval    [{f(g.zlow)}, {f(g.zhigh)}]",
                ]
            )
        )
        self.compare_info.setText(
            nl.join(
                [
                    f"Gaussian global    {f(d.ensembles[0].tail.p)}",
                    f"Profile global    {f(d.best.tail.p) if d.c.trials else '—'}",
                    f"Independent tests    {f(d.independent)}",
                    f"Bonferroni bound*    {f(d.bonf)}",
                    "*Using uniform asymptotic local tails",
                ]
            )
        )
        detail = f"Threshold    /    {d.z:.5g}σ    ·    {g.hits:,} global hits    ·    {e.local.hits:,} local hits"
        tip = f"Global probability    /    {d.c.confidence}% interval    [{f(g.low)}, {f(g.high)}]    ·    {e.n:,} trials"
        warn = (
            "Correction covers the tested grid only. The cards always use its highest observed excess."
            if d.opened
            else "Design calibration only. No observed data or peak has been used."
        )
        if m == 0:
            if d.opened:
                q = d.observed[j]
                _l, t = e.points[j]
                detail = f"{d.names[j]}    /    q₀ {q:.5g}    ·    Local Z {np.sqrt(q):.5g}σ    ·    Local p {f(lee.ndtr(-np.sqrt(q)))}    ·    Global p {f(t.p)}"
                tip = f"At this threshold    /    {t.hits:,} of {e.n:,} scans    ·    {d.c.confidence}% interval [{f(t.low)}, {f(t.high)}]"
                if not q:
                    warn = "At q₀ = 0 the inclusive tail is 1. The asymptotic local convention gives p₀ = 0.5."
            else:
                detail = f"{d.names[j]}    /    {e.frequency[j]:,} positive maxima    ·    {pct(e.frequency[j] / e.n)} of all trials"
        if m == 1:
            detail += f"    ·    {e.nulls:,} scans with zero maximum"
            warn = "Equal steps in √q₀. Each bar gives the probability in its interval."
        if m in (2, 3):
            t, h, factor = e.curve[j]
            detail = f"{d.grid[j]:.5g}σ    /    Local hits {h:,}    ·    Global hits {t.hits:,}    ·    Trial factor {f(factor)}"
            tip = f"Global p {f(t.p)}    ·    {d.c.confidence}% interval [{f(t.low)}, {f(t.high)}]    ·    Z {ztext(t.z)}"
            warn = "The independent curve is a comparison only. The trial-factor curve requires at least 10 local hits."
        if m == 4:
            detail = (
                "Selected    /    "
                + d.names[j]
                + "    ·    "
                + "   ".join(f"{x:+.2f}" for x in d.corr[j])
            )
            tip = "Signed efficient score under the background hypothesis. VR bins are excluded."
            warn = "Correlations of scores before clipping. Both signs are possible after profiling shared sources."
        if m == 5:
            self.fill_table()
            tip = "The trial preview is limited to 1,000 rows. CSV exports all rows of the selected table."
            if self.key() == "profiled" and not d.c.trials:
                warn = "Run profile toys to populate this table."
        if not g.hits:
            warn = "No exceedances. Use the upper confidence bound on p and the lower bound on Z."
        elif 0 < e.local.hits < 10:
            warn = "Fewer than ten local hits. Treat the trial factor as unstable."
        for w, text in [(self.detail, detail), (self.tip, tip), (self.warn, warn)]:
            w.setText(text)
            w.setToolTip(text)
        self.timer.start(35)

    def key(self):
        j = self.views.checkedId()
        return (*io.TABLES, io.EXTRA)[self.dataset.currentIndex() if j == 5 else j]

    def fill_table(self):
        head, rows = io.data(self.d, self.key(), True)
        rows = list(rows)
        t = self.table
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
            i = int(np.argmin(abs(np.asarray(self.d.x) - event.xdata)))
        elif m in (2, 3):
            i = int(np.argmin(abs(np.asarray(self.d.grid) - event.xdata)))
        elif m == 4 and event.ydata is not None:
            i = round(event.ydata)
        else:
            return
        if 0 <= i < self.point.count():
            self.point.setCurrentIndex(i)

    def open_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Open HDS-33 to HDS-39", "", "Study (*.zip)"
        )
        if not f:
            return
        try:
            try:
                d = self.run_task(lambda progress: io.reopen(Path(f), False, progress))
            except ValueError as ex:
                if "contains released SR counts" not in str(ex):
                    raise
                if (
                    QMessageBox.question(
                        self,
                        "Released data",
                        "This archive contains unblinded results. Show all SR counts?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    != QMessageBox.Yes
                ):
                    return
                d = self.run_task(lambda progress: io.reopen(Path(f), True, progress))

            self.register(
                d,
                f"{ob.STATES[d.r.r.state]} {self.sample.count() + 1}   ·   {d.count} tests",
            )
        except ERRORS as ex:
            status(self.message, ex, True)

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
            "Global-" + ob.STATES[self.d.r.r.state] + "-" + self.key() + "." + ext,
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
                        self.key(),
                    )
                )

            elif what == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
