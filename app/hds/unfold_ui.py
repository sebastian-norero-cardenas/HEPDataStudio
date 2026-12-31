# SPDX-License-Identifier: GPL-3.0-only
"""Detector calibration and unfolding laboratory for Suite studies."""

from itertools import islice
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QInputDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from . import line_pairs
from . import unfold as u
from . import unfold_inputs as inp
from . import unfold_io as io
from . import unfold_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, raw=None):
    try:
        w = Unfold(parent, raw)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


def pct(x):
    return "—" if x is None else f"{100 * x:.2f}%"


class Unfold(SearchDialog):
    def __init__(self, parent, raw=None):
        super().__init__(parent)
        self.loading = True
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Calibration & Unfolding", (1490, 925))
        top.addStretch()
        self.actions = {}
        for k, name, icon, hint in (
            ("pairs", "Events", "folder", "Load split training and validation events"),
            ("counts", "Counts", "bars", "Apply external counts with known background"),
            ("levels", "HCS", "bars", "Load paired HCS levels"),
            ("open", "Open ZIP", "folder", "Verify and replay a study"),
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
        self.compare = QCheckBox("Compare methods")
        self.compare.setChecked(True)
        self.compare.toggled.connect(self.render)
        self.matrix = pick(plot.OPTIONS)
        self.dataset = pick([])
        for w in (self.dataset, self.matrix):
            w.currentIndexChanged.connect(self.render)
            w.setMinimumWidth(170)
            h.addWidget(w)
        h.addWidget(self.compare)
        self.systematics = btn(
            " Nuisance fit",
            "right",
            "Propagate correlated uncertainties for this applied study",
            "action",
        )
        self.systematics.clicked.connect(self.show_systematics)
        h.addWidget(self.systematics)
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
        r.addWidget(self.workbench.section("Detector response"))
        self.sample = pick(inp.NAMES[:4])
        self.sample.activated.connect(self.select)
        r.addWidget(self.sample)
        self.origin = wrap("", MINT)
        r.addWidget(self.origin)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, r, ["Analysis", "Binning", "Replicas"], self.panels.setCurrentIndex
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
        option("method", "UNFOLDING METHOD", u.METHODS)
        fields(("steps", "ITERATIONS"), ("rank", "SVD MODES"))
        option("prior", "BAYES PRIOR", u.PRIORS)
        self.notes = wrap("", SUB)
        l.addWidget(self.notes)
        self.context = wrap("", AMBER)
        l.addWidget(self.context)
        l.addStretch()
        l = page()
        fields(("low", "LOW  /  GeV"), ("high", "HIGH  /  GeV"))
        fields(("bins", "BINS    /    2–48"))
        option("branch", "HCS BRANCH", ["QED ON", "QED OFF"])
        option("link", "HCS TRANSITION", line_pairs.TRANSITIONS)
        l.addWidget(
            wrap(
                "The upper edge is excluded. Imported counts define their own bin edges. A missing mass never enters a bin.",
                SUB,
            )
        )
        l.addStretch()
        l = page()
        fields(("replicas", "TRIALS   /   32–2000"), ("seed", "SEED"))
        l.addWidget(
            wrap(
                "Independent Poisson draws for observed bins, matched cells, misses and out-of-window feed. The joint covariance includes both sources.",
                MINT,
            )
        )
        l.addWidget(
            wrap(
                "External background is held fixed. Scale drift and model bias are outside the statistical band.",
                AMBER,
            )
        )
        self.valid = wrap("", TEXT)
        l.addWidget(self.valid)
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
        if raw is None:
            self.select(0)
        else:
            self.add(io.levels(raw))

    def add(self, d):
        self.current = self.sample.count()
        self.sample.addItem(f"{self.current + 1}  ·  " + d.src.name)
        self.present(d)

    def show_systematics(self):
        from .systematic_ui import launch

        launch(self, self.message, self.d)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = io.demo(j)
            self.current = j
            self.present(self.pool[j])
        except ERRORS as ex:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, ex, True)

    def present(self, d, keep=False):
        self.loading = True
        m = self.views.checkedId() if keep else 1 if d.diagnostic else 0
        self.d = self.pool[self.current] = d
        self.sample.setCurrentIndex(self.current)
        for key, w in self.controls.items():
            w.setCurrentIndex(getattr(d.c, key))
        for key, w in self.edits.items():
            w.setText(str(getattr(d.c, key)))
        self.dataset.clear()
        self.dataset.addItems([k.replace("_", " ").title() for k in io.keys(d)])
        for j in range(8):
            self.views.button(j).setEnabled(not d.diagnostic or j in (1, 2, 7))
        for k, w in {**self.controls, **self.edits}.items():
            w.setEnabled(
                d.src.linked
                if k in ("branch", "link")
                else not d.src.counts and not (d.src.linked and k != "bins")
                if k in ("low", "high", "bins")
                else not d.diagnostic
            )
        a = d.cal
        h = io.summary(d)
        self.origin.setText(
            f"{a.total:,} calibration events   ·   {d.c.bins} bins\n"
            + (
                "External counts   ·   fixed background"
                if d.src.counts
                else f"{d.test.total:,} independent events"
                if d.test
                else "Calibration only"
            )
        )
        self.notes.setText(
            f"Numerical rank   {d.rank} / {d.c.bins}\n{a.miss.sum():,} lost   ·   {a.feed.sum():,} enter from outside\n"
            + (
                "Choose a branch and transition in Binning."
                if d.lp
                else "Inspect the scan before selecting regularization."
            )
        )
        self.context.setText(
            "Scale shifted by +1.20 GeV in the test sample."
            if d.src.kind == 1 and d.test
            else "PYTHIA at 7 TeV. Includes selection and radiation. No detector simulation."
            if d.src.kind == 2
            else "Matched by LHE identifier. Availability means a mass exists at the second stage."
            if d.lp
            else "Confirm the calibration matches the observed spectrum."
            if d.src.counts
            else "Training and test spectra have different shapes."
            if d.src.kind == 0
            else "Use matched events with unique IDs."
        )
        self.valid.setText(
            ""
            if d.diagnostic
            else f"{len(d.draws)} valid replicas   ·   {d.failed} rejected"
        )
        if d.diagnostic:
            cards = [
                ("TRUTH", f"{h['generated']:,}", "In window"),
                ("MATCHED", f"{h['matched']:,}", "Selected at both levels"),
                ("EFFICIENCY", pct(h["efficiency"]), f"{h['lost']} lost"),
                ("RECO", f"{a.reco.sum():,}", f"{h['feed']} enter"),
            ]
        else:
            cards = [
                (
                    "OBSERVED",
                    f"{h['observed']:,}",
                    f"{d.b.sum():,.1f} feed / background",
                ),
                ("UNFOLDED", f"{d.x.sum():,.1f}", f"± {h['total_sigma']:,.1f} stat."),
                ("EFFICIENCY", pct(h["efficiency"]), "Calibration sample"),
                (
                    "CLOSURE   /   L1" if d.test else "REFOLD   /   L1",
                    pct(d.closure if d.test else d.refold),
                    f"Truth   {d.truth.sum():,}" if d.test else "Detector space",
                ),
            ]
        for group, items in zip(self.cards, cards, strict=True):
            for w, s in zip(group, items, strict=True):
                self.put(w, s)
        self.loading = False
        self.lock(False)
        if d.lp:
            self.tabs.button(1).click()
        elif not keep:
            self.tabs.button(0).click()
        self.views.button(m).click()
        status(
            self.message,
            d.src.name
            + "    /    "
            + (
                h["branch"] + "    ·    " + h["transition"]
                if d.lp
                else "Calibration only"
                if d.diagnostic
                else h["method"]
                + f"    ·    {h['regularization']}    /    "
                + h["mode"]
            ),
        )

    def put(self, w, s):
        w.setToolTip(s)
        w.setText(s)

    def lock(self, p):
        self.pending = p
        self.systematics.setEnabled(not p and not self.d.diagnostic)
        for w in [self.sample, *self.actions.values()]:
            w.setEnabled(not p)
        self.actions["counts"].setEnabled(not p and not self.d.src.linked)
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
            fields = {
                k: (float if k in ("low", "high") else int)(w.text())
                for k, w in self.edits.items()
            }
            fields["rank"] = (
                min(fields["rank"], fields["bins"])
                if self.d.diagnostic
                or (fields["rank"] == self.d.c.rank and fields["bins"] != self.d.c.bins)
                else fields["rank"]
            )
            c = u.Config(
                **fields, **{k: w.currentIndex() for k, w in self.controls.items()}
            )
            self.present(self.run_task(lambda step: u.Study(self.d.src, c, step)), True)
        except ERRORS as ex:
            status(self.message, ex, True)

    def view(self):
        return plot.View(
            self.views.checkedId(), self.compare.isChecked(), self.matrix.currentIndex()
        )

    def key(self):
        return (
            "spectrum",
            "migration",
            "calibration",
            "spectrum",
            "scan",
            "spectrum",
            "refold_cov" if self.matrix.currentIndex() == 4 else "covariance",
            io.keys(self.d)[max(0, self.dataset.currentIndex())],
        )[self.views.checkedId()]

    def render(self, *args):
        if self.loading:
            return
        d = self.d
        m = self.views.checkedId()
        self.compare.setVisible(m == 0)
        self.systematics.setVisible(m in (0, 5))
        self.matrix.setVisible(m == 6)
        self.dataset.setVisible(m == 7)
        self.deck.setCurrentIndex(int(m == 7))
        self.actions["figure"].setEnabled(not self.pending and m != 7)
        self.put(
            self.title,
            plot.TITLES[m] if m != 6 else plot.OPTIONS[self.matrix.currentIndex()],
        )
        a = d.cal
        info = [
            (
                "Unfolded − truth" if d.test else "Refolded − observed",
                "Shaded band shows joint statistical uncertainty.",
            ),
            (
                "Select a cell to inspect its events and mass ranges.",
                "Columns include efficiency. Lost events are not renormalized away.",
            ),
            (
                "Efficiency = acceptance × conditional selection.",
                "Purity includes incoming events. Empty denominators are omitted.",
            ),
            (
                "Refolded − observed",
                "Refolding uses the same data. Differences are correlated.",
            ),
            (
                "Dashed line marks the applied setting.",
                "Compare closure and refold errors. A close refold alone cannot validate the truth.",
            ),
            (
                "Standard deviation across statistical replicas.",
                "Joint replicas vary data and calibration together.",
            ),
            (
                "Select a cell to inspect the matrix element.",
                "Statistical covariance excludes detector mismodelling.",
            ),
            (
                "Full table in CSV   ·   up to 1,000 rows shown.",
                "Blank entries indicate unavailable quantities.",
            ),
        ]
        self.put(
            self.detail,
            info[m][0]
            + (f"    ·    Refold L1  {pct(d.refold)}" if m in (0, 3) else ""),
        )
        self.put(self.tip, info[m][1])
        self.put(
            self.warn,
            " ".join(d.flags)
            or (
                "Scale drift in validation sample. The calibration is unchanged."
                if d.src.kind == 1 and d.test
                else f"Calibration    /    {a.truth.sum():,} truth    ·    {a.cells.sum():,} matched    ·    {a.miss.sum():,} lost    ·    {a.feed.sum():,} entering"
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
        m = self.views.checkedId()
        if (
            m not in (1, 6)
            or self.ax is None
            or event.inaxes is not self.ax
            or None in (event.xdata, event.ydata)
        ):
            return
        i, j = round(event.xdata), round(event.ydata)
        d = self.d
        if not (0 <= i < d.c.bins and 0 <= j < d.c.bins):
            return
        e = d.edges
        if m == 1:
            s = (
                f"Truth {e[i]:g}–{e[i + 1]:g} → reco {e[j]:g}–{e[j + 1]:g} GeV    ·    {d.cal.cells[j, i]} / {d.cal.truth[i]}    ·    "
                + (pct(d.R[j, i]) if d.cal.truth[i] else "unavailable")
            )
        else:
            mat = (d.corr, d.V, d.Vdata, d.Vmc, d.Vfold)[self.matrix.currentIndex()]
            s = f"{self.matrix.currentText()}    ·    Row {j + 1}    ·    Column {i + 1}    ·    {mat[j, i]:.7g}"
        self.put(self.detail, s)

    def action(self, key):
        if self.pending:
            return
        try:
            if key in ("open", "pairs", "counts", "levels"):
                p, _ = QFileDialog.getOpenFileName(
                    self,
                    "Open study",
                    "",
                    "Study (*.zip)" if key == "open" else "Table (*.csv)",
                )
                if not p:
                    return
                path = Path(p)
                if key == "open":
                    d = self.run_task(lambda step: io.reopen(path, step))
                else:
                    if path.stat().st_size > inp.LIMIT:
                        raise ValueError("Input exceeds 24 MiB.")
                    raw = path.read_bytes()
                    if key == "levels":
                        d = io.levels(raw)
                    elif key == "counts":
                        d = self.run_task(
                            lambda step: io.measured(self.d.src, self.d.c, raw, step)
                        )
                    else:
                        src = inp.Source(4, raw)
                        spec, ok = QInputDialog.getText(
                            self,
                            "Event binning",
                            "Low edge, high edge [GeV], number of bins",
                            text=f"{self.d.c.low:g}, {self.d.c.high:g}, {self.d.c.bins}",
                        )
                        if not ok:
                            return
                        low, high, n = spec.split(",")
                        c = u.Config(
                            low=float(low),
                            high=float(high),
                            bins=int(n),
                            rank=min(14, int(n)),
                        )
                        d = self.run_task(lambda step: u.Study(src, c, step))
                self.add(d)
                return
            ext, filters = {
                "csv": ("csv", "Table (*.csv)"),
                "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
                "zip": ("zip", "Study (*.zip)"),
            }[key]
            p, choice = QFileDialog.getSaveFileName(
                self, "Export", "Unfold-" + self.key() + "." + ext, filters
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
