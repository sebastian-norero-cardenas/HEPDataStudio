# SPDX-License-Identifier: GPL-3.0-only
"""Simultaneous fit laboratory for Suite studies."""

from dataclasses import asdict
from itertools import islice
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from . import joint as sy
from . import joint_io as io
from . import joint_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message):
    try:
        w = JointLab(parent)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


def pct(x):
    return "—" if x is None else f"{100 * x:.2f}%"


class JointLab(SearchDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.loading = True
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Simultaneous Fits", (1490, 925))
        top.addStretch()
        self.actions = {}
        for k, name, icon, hint in (
            (
                "control",
                "Regions CSV",
                "folder",
                "Load disjoint SR, CR and VR counts and templates",
            ),
            ("open", "Open ZIP", "folder", "Recalculate an HDS-45 region study"),
            ("csv", "CSV", "table", "Export this table"),
            ("figure", "Figure", "download", "Export a PDF, SVG or PNG"),
            ("zip", "Save ZIP", "save", "Save templates, data, fits and injections"),
        ):
            w = btn(" " + name, icon, hint, "primary" if k == "zip" else "border")
            top.addWidget(w)
            self.actions[k] = w
            w.clicked.connect(lambda checked=False, key=k: self.action(key))
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        center, left = stack(True, 0, 9)
        row.addWidget(center, 1)
        self.views = tabs(self, left, plot.MODES, self.render)
        bar, h = stack(False, 0, 7)
        left.addWidget(bar)
        self.cards = []
        for color in (LAV, MINT, AMBER, TEXT):
            box, l = metric_panel(color, True, (12, 10, 12, 10), 4)
            group = [
                free(label("", size, ink, bold))
                for size, ink, bold in (
                    (11, SUB, True),
                    (21, color, True),
                    (12, TEXT, False),
                )
            ]
            for w in group:
                l.addWidget(w)
            h.addWidget(box, 1)
            self.cards.append(group)
        pane, c = stack(True, (12, 10, 12, 9), 6, "card")
        left.addWidget(pane, 1)
        head, h = stack(False, 0, 6)
        c.addWidget(head)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.compare = QCheckBox("Show pre-fit")
        self.compare.setChecked(True)
        self.compare.toggled.connect(self.render)

        self.cr = QCheckBox("CR only")
        self.cr.setToolTip(
            "Show the background predicted by the control alone under μ = 0"
        )
        self.cr.toggled.connect(self.render)
        self.dataset = pick(list(io.KEYS))
        self.dataset.currentIndexChanged.connect(self.render)
        h.addWidget(self.dataset)
        h.addWidget(self.cr)
        h.addWidget(self.compare)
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
        box, l = stack(True, (12, 11, 12, 11), 6, "card")
        left.addWidget(box)
        self.detail = free(label("", 13, TEXT, True))
        self.tip = free(label("", 12, MINT))
        self.warn = free(label("", 12, AMBER))
        for w in (self.detail, self.tip, self.warn):
            l.addWidget(w)
        right, r = stack(True, (12, 11, 12, 11), 8, "card")
        right.setFixedWidth(338)
        self.workbench.place(row, right, right)
        r.addWidget(self.workbench.section("Region fit"))
        self.sample = pick(list(sy.DEMOS))
        self.sample.activated.connect(self.select)
        r.addWidget(self.sample)
        self.origin = wrap("", MINT)
        r.addWidget(self.origin)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, r, ["Transfer", "Sources", "Recovery"], self.panels.setCurrentIndex
        )
        r.addWidget(self.panels, 1)
        self.controls = {}
        self.edits = {}

        def page():
            scroll = QScrollArea()
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            box, l = stack(True, (0, 5, 6, 5), 8)
            scroll.setWidget(box)
            self.panels.addWidget(scroll)
            return l

        def fields(*spec):
            titles = []
            edits = []
            for key, name in spec:
                w = field("")
                w.setMinimumWidth(0)
                w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                self.edits[key] = w
                w.textChanged.connect(self.draft)
                edits.append(w)
                titles.append(small(name))
            strip(l, *titles)
            strip(l, *edits)

        l = page()
        fields(("sr", "SR / CR   ×"), ("vr", "VR / CR   ×"))
        l.addWidget(
            wrap(
                "Multipliers act on the nominal per-bin background ratios. Counts stay fixed.",
                SUB,
            )
        )
        self.transfer = wrap("", MINT)
        l.addWidget(self.transfer)
        l.addWidget(small("TRANSFER CHECK"))
        self.relax = wrap("", TEXT)
        l.addWidget(self.relax)
        self.advice = wrap("", AMBER)
        l.addWidget(self.advice)
        l.addStretch()
        l = page()
        fields(("sr_error", "SR   /   Δ"), ("vr_error", "VR   /   Δ"))
        fields(("tilt", "COMMON TILT"), ("eff", "SIGNAL EFF."))
        fields(("rho", "SR × VR   /   ρ"))
        l.addWidget(
            wrap(
                "Steps are fractional. A common tilt acts on all backgrounds. Signal efficiency is shared across regions. The VR transfer follows the SR constraint through ρ.",
                MINT,
            )
        )
        self.reset = btn("Independent transfers", kind="border")
        self.reset.clicked.connect(lambda: self.edits["rho"].setText("0"))
        l.addWidget(self.reset)
        l.addStretch()
        l = page()
        fields(("inject", "INJECTED μ"), ("trials", "TRIALS   /   0–500"))
        fields(("seed", "SEED"))
        self.stats = wrap("", MINT)
        l.addWidget(self.stats)
        l.addWidget(
            wrap(
                "Generate independent Poisson counts at nominal background and nuisance values. These trials never change the observed data or the fit.",
                SUB,
            )
        )
        l.addStretch()
        self.apply = btn(" Apply", "check", "Recompute the study", "primary")
        self.discard = btn("Discard", kind="border")
        strip(r, self.discard, self.apply)
        self.apply.clicked.connect(self.commit)
        self.discard.clicked.connect(lambda: self.present(self.d))
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)

        self.select(0)

    def add(self, d):
        self.current = self.sample.count()
        self.sample.addItem(f"{self.current + 1}  ·  Imported regions")
        self.present(d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = (
                    self.run_task(lambda step: sy.Study(sy.sample(j), step=step))
                    if hasattr(self, "d")
                    else sy.Study(sy.sample(j))
                )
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
        for k, value in asdict(d.c).items():
            self.edits[k].setText(str(value))
        self.origin.setText(
            ("Synthetic" if d.src.demo is not None else "Imported")
            + "   ·   "
            + str(d.src.n)
            + " bins per region"
        )
        tf = d.b.sum(1) / d.b[1].sum()
        self.transfer.setText(
            f"Fitted background ratios   /   SR {tf[0]:.4f}    ·    VR {tf[2]:.4f}"
        )
        self.relax.setText(
            f"Releasing the SR constraint gives μ = {d.relax[0]:.3f}, a transfer multiplier of {d.relax[1]:.3f} and a deviance drop of {d.relax[2]:.2f}."
            if d.relax
            else "The released fit is unavailable or the transfer is fixed."
        )
        self.advice.setText(
            "Validation counts are excluded from the fit. Check independent event selection and signal leakage into the control."
        )
        a = d.trials
        self.stats.setText(
            f"Mean μ = {a[:, 1].mean():.4f}    ·    Bias {a[:, 1].mean() - d.c.inject:+.4f}    ·    {int(a[:, 5].sum())} / {len(a)} at Δ ≤ 1"
            if len(a)
            else "Simulations disabled."
        )
        self.loading = False
        self.lock(False)
        status(
            self.message,
            "Fit   /   Signal + Control     ·     Held out   /   Validation     ·     "
            + ("Nominal expectation (Asimov)" if d.src.demo == 1 else "Poisson data"),
        )
        self.render()

    def put(self, w, s):
        w.setToolTip(s)
        w.setText(s)

    def lock(self, p):
        self.pending = p
        for w in [self.sample, *self.actions.values()]:
            w.setEnabled(not p)

        self.actions["figure"].setEnabled(not p and self.views.checkedId() != 7)
        self.discard.setEnabled(p)
        self.apply.setEnabled(p)

    def draft(self):
        if self.loading:
            return
        self.lock(True)
        status(
            self.message,
            "Draft   ·   Plots still show the applied study. Apply or discard before export.",
            True,
        )

    def commit(self):
        try:
            c = sy.Config(
                **{
                    k: (int if k in ("seed", "trials") else float)(w.text())
                    for k, w in self.edits.items()
                }
            )
            c.check()
            self.present(self.run_task(lambda step: sy.Study(self.d.src, c, step)))
        except ERRORS as ex:
            status(self.message, ex, True)

    def key(self):
        m = self.views.checkedId()
        return (
            io.KEYS[self.dataset.currentIndex()]
            if m == 7
            else (
                "bins",
                "bins",
                "bins",
                "transfers",
                "profile",
                "correlations",
                "injections",
            )[m]
        )

    def view(self):
        return self.views.checkedId(), self.compare.isChecked(), self.cr.isChecked()

    def render(self, *args):
        if self.loading:
            return
        d = self.d
        m = self.views.checkedId()
        self.compare.setVisible(m < 3)
        self.cr.setVisible(m < 3)
        self.dataset.setVisible(m == 7)
        self.deck.setCurrentIndex(int(m == 7))
        self.actions["figure"].setEnabled(not self.pending and m != 7)
        self.put(self.title, plot.TITLES[m])
        y = d.src.y
        cards = [
            ("SIGNAL   /   μ", f"{d.z[0]:.3f}", f"[{d.low:.3f}, {d.high:.3f}]   Δ = 1"),
            ("BACKGROUND   /   β", f"{d.par[1]:.4f}", f"± {d.sd[1]:.4f}   local"),
            ("FIT DEVIANCE", f"{d.cost:.2f}", f"{2 * d.src.n} bins + penalty"),
            ("VALIDATION   /   p", f"{d.vprob:.3g}", f"χ²  {d.vscore:.2f}   approx."),
        ]
        for group, values in zip(self.cards, cards):
            for w, t in zip(group, values):
                self.put(w, t)
        if m < 3:
            a = f"Observed   {y[m].sum():,.1f}    ·    Model   {d.post[m].sum():,.1f} ± {d.yield_sd[m]:,.1f}    ·    Signal   {d.s[m].sum():,.1f}"
            b = (
                "Validation pulls include counting and model variance. Global χ² uses the full covariance."
                if m == 2
                else "Select a bin for details. Bands show model uncertainty. Data bars use √N."
            )
            if self.cr.isChecked():
                b = "CR only assumes μ = 0. The joint model includes signal in the control."
        else:
            a, b = [
                (
                    "Background ratios relative to the control",
                    "Dashed lines show the initial factors. Bands propagate the fitted transfer uncertainties.",
                ),
                (
                    f"Best fit   {d.z[0]:.4f}   −{d.z[0] - d.low:.4f}   +{d.high - d.z[0]:.4f}",
                    "Profiled interval at Δ = 1, restricted to μ ≥ 0. The plot zooms in on the minimum.",
                ),
                (
                    "Local correlations   /   expected information",
                    "Select a cell to inspect ρ. Correlations are approximate near the physical boundary.",
                ),
                (
                    self.stats.text(),
                    "Conditional Poisson trials with fixed auxiliary constraints. Δ ≤ 1 tests the injected value.",
                ),
                (
                    "CSV exports the complete table.",
                    "Preview limited to 1,000 rows. The inputs table provides the CSV layout for observed counts.",
                ),
            ][m - 3]
        self.put(self.detail, a)
        self.put(self.tip, b)
        self.put(
            self.warn,
            " ".join(d.flags)
            or "Use disjoint samples. Template statistics are treated as fixed.",
        )
        if m == 7:
            head, rows = io.data(d, self.key())
            rows = list(islice(rows, 1000))
            t = self.table
            t.clear()
            t.setColumnCount(len(head))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(head)
            for i, row in enumerate(rows):
                for j, x in enumerate(row):
                    item = QTableWidgetItem(
                        "—"
                        if x is None
                        else f"{x:.6g}"
                        if isinstance(x, (float, np.floating))
                        else str(x)
                    )
                    item.setToolTip(str(x))
                    t.setItem(i, j, item)
            t.resizeColumnsToContents()
            t.scrollToTop()
        self.timer.start(15)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start(90)

    def redraw(self):
        if self.loading:
            return
        for w in (
            self.title,
            self.detail,
            self.tip,
            self.warn,
            *(w for group in self.cards for w in group),
        ):
            w.setText(w.fontMetrics().elidedText(w.toolTip(), Qt.ElideRight, w.width()))
        if self.views.checkedId() != 7:
            self.ax = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw()

    def inspect(self, event):
        if (
            self.ax is None
            or event.inaxes is not self.ax
            or None in (event.xdata, event.ydata)
        ):
            return
        m = self.views.checkedId()
        d = self.d
        if m == 5:
            i, j = round(event.ydata), round(event.xdata)
            if 0 <= i < 6 and 0 <= j < 6:
                self.put(
                    self.detail,
                    f"{sy.LABELS[i]} × {sy.LABELS[j]}   ·   ρ = {d.corr[i, j]:.6f}",
                )
        elif m < 3:
            i = np.searchsorted(d.src.edges, event.xdata, side="right") - 1
            if 0 <= i < d.src.n:
                e = d.src.edges
                self.put(
                    self.detail,
                    f"{e[i]:g}–{e[i + 1]:g} GeV    ·    Data {d.src.y[m, i]:.2f}    ·    Background {d.b[m, i]:.2f}    ·    Signal {d.s[m, i]:.2f}    ·    Fit {d.post[m, i]:.2f} ± {d.sigma[m, i]:.2f}",
                )

    def action(self, key):
        if self.pending:
            return
        try:
            if key in ("open", "control"):
                p, _ = QFileDialog.getOpenFileName(
                    self,
                    "Open a study or regions",
                    "",
                    "Study (*.zip)" if key == "open" else "Region counts (*.csv)",
                )
                if not p:
                    return
                path = Path(p)
                if key == "open":
                    d = self.run_task(lambda step: io.reopen(path, step))
                else:
                    if path.stat().st_size >= 2**18:
                        raise ValueError("Region CSV exceeds 256 KiB.")
                    raw = path.read_bytes()
                    d = self.run_task(
                        lambda step: sy.Study(sy.read(raw), sy.Config(), step)
                    )
                self.add(d)
                return
            ext, filters = {
                "csv": ("csv", "Table (*.csv)"),
                "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
                "zip": ("zip", "Study (*.zip)"),
            }[key]
            p, choice = QFileDialog.getSaveFileName(
                self, "Export", "JointLab-" + self.key() + "." + ext, filters
            )
            if not p:
                return
            path = Path(p)
            if not path.suffix:
                path = path.with_suffix(
                    "." + (choice.split("*.")[-1].strip(")") or ext)
                )
            if key == "csv":
                path.write_bytes(io.output(self.d, self.key()))
            elif key == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
