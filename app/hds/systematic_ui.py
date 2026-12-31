# SPDX-License-Identifier: GPL-3.0-only
"""Systematic uncertainty laboratory for Suite studies."""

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

from . import nuisance as nu
from . import systematic as sy
from . import systematic_io as io
from . import systematic_plot as plot
from . import unfold as u
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, base=None):
    try:
        w = NuisanceLab(parent, base)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


def pct(x):
    return "—" if x is None else f"{100 * x:.2f}%"


class NuisanceLab(SearchDialog):
    def __init__(self, parent, base=None):
        super().__init__(parent)
        self.loading = True
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Systematic Uncertainties", (1490, 925))
        top.addStretch()
        self.actions = {}
        for k, name, icon, hint in (
            (
                "control",
                "Control CSV",
                "folder",
                "Fit an independent auxiliary measurement",
            ),
            ("open", "Open ZIP", "folder", "Verify HDS-43 or HDS-44 studies"),
            ("csv", "CSV", "table", "Export this table"),
            ("figure", "Figure", "download", "Export a PDF, SVG or PNG"),
            ("zip", "Save ZIP", "save", "Save inputs, matrices and replicas"),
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
        self.source = pick(nu.LABELS)
        self.observable = pick(plot.METRICS)
        self.matrix = pick(plot.MATRICES)
        self.dataset = pick([])
        for w in (self.dataset, self.matrix, self.source, self.observable):
            w.currentIndexChanged.connect(self.render)
            w.setMinimumWidth(170)
            h.addWidget(w)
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
        r.addWidget(self.workbench.section("Systematics"))
        self.sample = pick(sy.DEMOS)
        self.sample.activated.connect(self.select)
        r.addWidget(self.sample)
        self.origin = wrap("", MINT)
        r.addWidget(self.origin)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, r, ["Sources", "Prior", "Analysis"], self.panels.setCurrentIndex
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

        def option(key, name, values):
            l.addWidget(small(name))
            w = pick(values)
            l.addWidget(w)
            self.controls[key] = w
            w.currentIndexChanged.connect(self.draft)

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
        fields(("scale", "SCALE  /  GeV"), ("width", "RESOLUTION  /  Δ"))
        fields(("rate", "RATE  /  Δ"), ("tilt", "SHAPE  /  Δ"))
        option("joint", "SCALE × RESOLUTION", ["Separate templates", "Joint templates"])
        self.notes = wrap("", MINT)
        self.advice = wrap("", AMBER)
        l.addWidget(self.notes)
        l.addWidget(self.advice)
        l.addStretch()
        l = page()
        l.addWidget(
            wrap("Prior correlations between standardized nuisance coordinates.", MINT)
        )
        fields(("r01", "SCALE × RES."), ("r02", "SCALE × RATE"))
        fields(("r03", "SCALE × SHAPE"), ("r12", "RES. × RATE"))
        fields(("r13", "RES. × SHAPE"), ("r23", "RATE × SHAPE"))
        self.reset = btn("Zero correlations", kind="border")
        self.reset.clicked.connect(self.independent)
        l.addWidget(self.reset)
        l.addWidget(
            wrap(
                "The prior must be positive definite. The control updates the covariance independently of the signal.",
                SUB,
            )
        )
        l.addStretch()
        l = page()
        option("method", "UNFOLDING METHOD", u.METHODS)
        fields(("steps", "ITERATIONS"), ("rank", "SVD MODES"))
        fields(("trials", "TRIALS  /  32–2000"), ("seed", "SEED"))
        self.valid = wrap("", MINT)
        l.addWidget(self.valid)
        l.addWidget(
            wrap(
                "The joint band includes counting noise, finite response statistics and the local nuisance covariance. External backgrounds are fixed.",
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

        if base is None:
            self.select(0)
        else:
            self.add(
                self.run_task(
                    lambda step: sy.Study(base, nu.Config(), sy.control_for(base), step)
                )
            )

    def add(self, d):
        self.current = self.sample.count()
        self.sample.addItem(f"{self.current + 1}  ·  " + d.base.src.name)
        self.present(d)

    def independent(self):
        for i, j in nu.PAIRS:
            self.edits[f"r{i}{j}"].setText("0.0")

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = (
                    self.run_task(lambda step: sy.demo(j, step=step))
                    if hasattr(self, "d")
                    else sy.demo(j)
                )
            self.current = j
            self.present(self.pool[j])
        except ERRORS as ex:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, ex, True)

    def present(self, d, keep=False):
        self.loading = True
        v = self.views.checkedId() if keep else 0
        self.d = self.pool[self.current] = d
        a, b = d.ctrl, d.base
        self.sample.setCurrentIndex(self.current)
        for k, w in self.edits.items():
            w.setText(str(getattr(b.c if k in ("steps", "rank") else d.c, k)))
        self.controls["method"].setCurrentIndex(b.c.method)
        self.controls["joint"].setCurrentIndex(
            d.c.joint if a.corners is not None else 0
        )
        self.controls["joint"].setEnabled(a.corners is not None)
        self.options()
        for j in (1, 2):
            self.views.button(j).setEnabled(a.active)
        self.dataset.clear()
        self.dataset.addItems([k.replace("_", " ").title() for k in io.keys(d)])
        h = io.summary(d)
        self.origin.setText(
            f"{h['calibration']}   ·   {int(a.y.sum()):,} control events"
            if a.active
            else "Prior only   ·   no auxiliary fit"
        )
        self.notes.setText(
            "Δ is fractional at +1σ. Rate and resolution are log-normal factors. Scale is additive."
            if a.active
            else "Load an independent Control CSV to constrain the prior."
        )
        self.advice.setText(
            "External anchors are fixed. Match each step to the control convention."
            if isinstance(a.aux, bytes)
            else "PYTHIA only. These are hypothetical distortions."
            if b.src.kind == 2
            else "Synthetic auxiliary data. The held-out truth is excluded from the fit."
            if a.active
            else "No scale correction without a control."
        )
        self.valid.setText(f"{len(d.draws)} valid trials   ·   {d.rejected} rejected")
        cards = [
            (
                "SCALE SHIFT",
                f"{h['shift_GeV']:+.4f}",
                f"± {h['sigma_shift_GeV']:.4f} GeV",
            ),
            (
                "CLOSURE  /  L1" if b.test else "REFOLD  /  L1",
                pct(d.closure if b.test else d.refold_error),
                "Pre-fit   " + pct(b.closure if b.test else b.refold),
            ),
            ("UNFOLDED", f"{d.x.sum():,.1f}", f"± {d.integrated[2]:,.1f} joint"),
            (
                "CONTROL   /   D",
                f"{a.after:.2f}" if a.active else "—",
                f"Pre-fit   {a.before:.2f}" if a.active else "No auxiliary data",
            ),
        ]
        for group, items in zip(self.cards, cards, strict=True):
            for w, s in zip(group, items, strict=True):
                self.put(w, s)
        self.loading = False
        self.lock(False)
        if not keep:
            self.tabs.button(0).click()
        self.views.button(v if self.views.button(v).isEnabled() else 0).click()
        status(
            self.message,
            f"{b.src.name}    /    {h['method']}  ·  {h['regularization']}    /    {len(d.draws)} trials    ·    "
            + (
                "Joint anchors"
                if h["corners"]
                else "Separate anchors"
                if a.active
                else "Prior only"
            ),
        )

    def options(self):
        svd = self.controls["method"].currentIndex() == 1
        self.edits["rank"].setEnabled(svd)
        self.edits["steps"].setEnabled(not svd)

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
        self.options()
        self.lock(True)
        status(
            self.message,
            "Draft   ·   Plots still show the applied study. Apply or discard before export.",
            True,
        )

    def commit(self):
        try:
            fields = {
                k: (int if k in ("trials", "seed") else float)(w.text())
                for k, w in self.edits.items()
                if k not in ("steps", "rank")
            }
            c = nu.Config(**fields, joint=self.controls["joint"].currentIndex())
            method = self.controls["method"].currentIndex()
            value = int(self.edits[("steps", "rank")[method]].text())
            self.present(
                self.run_task(
                    lambda step: sy.revise(
                        self.d.base, c, self.d.ctrl.aux, method, value, step
                    )
                ),
                True,
            )
        except ERRORS as ex:
            status(self.message, ex, True)

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.source.currentIndex(),
            self.observable.currentIndex(),
            self.matrix.currentIndex(),
            self.compare.isChecked() and self.d.ctrl.active,
        )

    def key(self):
        m = self.views.checkedId()
        if m == 7:
            return io.keys(self.d)[self.dataset.currentIndex()]
        return (
            "spectrum",
            "control",
            "templates",
            "nuisances",
            "impacts",
            "spectrum",
            "parameters" if self.matrix.currentIndex() < 3 else "covariance",
        )[m]

    def render(self, *args):
        if self.loading:
            return
        d = self.d
        m = self.views.checkedId()
        a, b = d.ctrl, d.base
        self.compare.setVisible(m == 0 and a.active)
        self.source.setVisible(m == 2)
        self.observable.setVisible(m == 4)
        self.matrix.setVisible(m == 6)
        self.dataset.setVisible(m == 7)
        self.deck.setCurrentIndex(int(m == 7))
        self.actions["figure"].setEnabled(not self.pending and m != 7)
        self.put(self.title, plot.TITLES[m])
        i = self.source.currentIndex()
        k = self.observable.currentIndex()
        lead = nu.LABELS[np.argmax(abs(d.impacts[:, :, k]).max(1))]
        info = [
            (
                "Post-fit − truth"
                if b.test and a.active
                else "Estimate − truth"
                if b.test
                else "Refolded − observed",
                "The band is the joint statistical and systematic uncertainty.",
            ),
            (
                f"Poisson deviance    {a.before:.2f} → {a.after:.2f}    ·    {len(a.y)} bins",
                "Residual = (count − post-fit) / √post-fit. The prior penalty is excluded here.",
            ),
            (
                f"{nu.LABELS[i]}   ·   One standardized step at fixed remaining coordinates.",
                "Down and up templates are relative to the nominal control.",
            ),
            (
                "Estimates in prior standard deviations",
                "Error bars use local curvature. Inspect control residuals before interpreting constraints.",
            ),
            (
                f"Largest impact   ·   {lead}",
                "Each source is fixed at ±1 fitted σ about its estimate. All remaining sources are refitted."
                if a.active
                else "Correlated prior shifts, conditional on fixing one coordinate at ±1σ.",
            ),
            (
                f"Total yield    ·    Stat. {d.integrated[0]:.1f}    ·    Syst. {d.integrated[1]:.1f}    ·    Joint {d.integrated[2]:.1f}",
                "Integrated uncertainties include off-diagonal terms. The joint curve uses simultaneous draws.",
            ),
            (
                "Select a cell to inspect the matrix.",
                "The first three matrices describe nuisance coordinates. The others refer to unfolded bins.",
            ),
            (
                "Full table in CSV   ·   up to 1,000 rows shown.",
                "Blank values indicate unavailable quantities.",
            ),
        ]
        self.put(
            self.detail,
            info[m][0]
            + (f"    ·    Refold L1  {pct(d.refold_error)}" if m == 0 else ""),
        )
        self.put(self.tip, info[m][1])
        self.put(
            self.warn,
            " ".join(d.flags)
            or (
                "Confirm control transfer and normalization for imported data."
                if isinstance(a.aux, bytes)
                else "Control and signal have independent statistical fluctuations."
            ),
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
            self.views.checkedId() != 6
            or self.ax is None
            or event.inaxes is not self.ax
            or None in (event.xdata, event.ydata)
        ):
            return
        j, i = round(event.xdata), round(event.ydata)
        k = self.matrix.currentIndex()
        mat = plot.matrix(self.d, k)
        if 0 <= i < len(mat) and 0 <= j < len(mat):
            labels = nu.LABELS if k < 3 else [f"Bin {t + 1}" for t in range(len(mat))]
            self.put(
                self.detail,
                f"{self.matrix.currentText()}   ·   {labels[i]} × {labels[j]}   ·   {mat[i, j]:.7g}",
            )

    def action(self, key):
        if self.pending:
            return
        try:
            if key in ("open", "control"):
                p, _ = QFileDialog.getOpenFileName(
                    self,
                    "Open a study or control",
                    "",
                    "Study (*.zip)" if key == "open" else "Control templates (*.csv)",
                )
                if not p:
                    return
                path = Path(p)
                if key == "open":
                    d = self.run_task(lambda step: io.reopen(path, step))
                else:
                    if path.stat().st_size >= 2**20:
                        raise ValueError("Control exceeds 1 MiB.")
                    raw = path.read_bytes()
                    d = self.run_task(
                        lambda step: sy.Study(self.d.base, self.d.c, raw, step)
                    )
                self.add(d)
                return
            ext, filters = {
                "csv": ("csv", "Table (*.csv)"),
                "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
                "zip": ("zip", "Study (*.zip)"),
            }[key]
            p, choice = QFileDialog.getSaveFileName(
                self, "Export", "NuisanceLab-" + self.key() + "." + ext, filters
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
