# SPDX-License-Identifier: GPL-3.0-only
"""Study dimuon production, radiation and mass response."""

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

from . import line_io as io
from . import line_pairs as lp
from . import line_plot as plot
from . import lineshape as ls
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .scale_ui import fmt
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, r=None):
    try:
        w = LineShape(parent, r)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


class LineShape(SearchDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Line Shape & Response", (1490, 925))
        top.addStretch()
        self.fromhcs = btn(
            " HCS", "bars", "Use the current unweighted HCS spectrum", "action"
        )
        self.importcsv = btn(
            " Counts", "folder", "Import low_GeV,high_GeV,count", "border"
        )
        self.levels = btn(" Levels", "bars", "Import matched HCS level CSV", "border")
        self.load = btn(
            " Open ZIP",
            "folder",
            "Replay a response study or import an open background study",
            "border",
        )
        self.csv = btn(" CSV", "table", "Save current data table", "action")
        self.figure = btn(" Figure", "download", "PDF, SVG or PNG", "action")
        self.save = btn(" Save ZIP", "save", "Save applied inputs and fit", "primary")
        for w, slot in [
            (self.fromhcs, self.hcs),
            (self.importcsv, self.import_csv),
            (self.levels, self.import_levels),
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

        self.dataset = pick([])
        self.parameter = pick(ls.PARS)
        self.compare = QCheckBox("Compare")
        self.compare.setChecked(True)
        self.compare.toggled.connect(self.render)
        h.addWidget(self.compare)
        self.unfold = btn(
            " Calibrate",
            "right",
            "Transfer linked levels to Calibration & Unfolding",
            "action",
        )
        self.unfold.clicked.connect(self.open_unfold)
        h.addWidget(self.unfold)
        for w in (self.dataset, self.parameter):
            w.setMinimumWidth(155)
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
        self.branch = pick([])
        self.link = pick(lp.TRANSITIONS)
        for w in (self.branch, self.link):
            w.currentIndexChanged.connect(self.render)
            h.addWidget(w, 1)
        info, b = stack(True, (12, 10, 12, 10), 5, "card")
        left.addWidget(info)
        self.detail = free(label("", 13, TEXT, True))
        self.tip = free(label("", 12, MINT))
        self.warn = free(label("", 12, AMBER))
        for w in (self.detail, self.tip, self.warn):
            b.addWidget(w)
        side, s = stack(True, (12, 11, 12, 11), 8, "card")
        side.setFixedWidth(352)
        self.workbench.place(row, side, side)
        s.addWidget(self.workbench.section("Dimuon response"))
        self.sample = pick(ls.DEMO)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Physics", "Detector", "Closure"], self.panels.setCurrentIndex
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

        self.edits = {}

        def fields(l, *spec):
            labels = []
            edits = []
            for name, title in spec:
                w = field("")
                w.setMinimumWidth(0)
                w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                self.edits[name] = w
                labels.append(small(title))
                edits.append(w)
                w.textChanged.connect(self.draft)
            strip(l, *labels)
            strip(l, *edits)

        self.controls = {}

        def choice(l, key, options, caption):
            l.addWidget(small(caption))
            w = pick(options)
            self.controls[key] = w
            l.addWidget(w)
            w.currentIndexChanged.connect(self.draft)

        l = page()
        choice(l, "production", ls.PRODUCTION, "AMPLITUDES")
        choice(l, "scheme", ls.WIDTHS, "PROPAGATOR")
        fields(l, ("up", "UP-TYPE MIX"), ("weak", "SIN² θW"))
        choice(l, "radiation", ls.RADIATION, "FINAL-STATE RADIATION")
        fields(l, ("fraction", "FRACTION   /   FIXED OR INITIAL"))
        self.phys = wrap("", MINT)
        self.advice = wrap("", AMBER)
        l.addWidget(self.phys)
        l.addWidget(self.advice)
        l.addStretch()
        l = page()
        choice(l, "response", ls.RESPONSES, "DETECTOR KERNEL")
        fields(l, ("sigma", "σ AT 91.1876 GeV"), ("exponent", "MASS POWER"))
        fields(l, ("scale", "RELATIVE MASS SHIFT"))
        fields(l, ("a_left", "LEFT α"), ("n_left", "LEFT n"))
        fields(l, ("a_right", "RIGHT α"), ("n_right", "RIGHT n"))
        l.addWidget(
            wrap(
                "Resolution is fixed during fitting. The kernel maps true pair mass to final mass after radiation.",
                MINT,
            )
        )
        l.addWidget(
            wrap(
                "The reference HCS pairs are bare. Detector smearing on that sample is a sensitivity test.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        fields(l, ("toys", "REPLICAS   /   0–512"), ("seed", "SEED"))
        l.addWidget(
            wrap(
                "Generate conditional replicas on a finer integration grid. Fit the applied model to each replica.",
                MINT,
            )
        )
        self.injected = wrap("", TEXT)
        l.addWidget(self.injected)
        l.addWidget(
            wrap(
                "Closure uses known parameters and fixed response. HCS levels uses a separate collection linked by LHE ID.",
                SUB,
            )
        )
        l.addStretch()
        self.apply = btn(" Run fit", "curves", "Fit a new study", "primary")
        self.discard = btn("Discard", kind="border")
        strip(s, self.discard, self.apply)
        self.apply.clicked.connect(self.commit)
        self.discard.clicked.connect(lambda: self.present(self.d))
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)

        if r is None:
            self.select(0)
        else:
            self.register(io.run(r.src, ls.Config()))

    def register(self, d):
        self.current = self.sample.count()
        self.sample.addItem(f"{self.current + 1}   ·   {d.src.source}")
        self.present(d)

    def open_unfold(self):
        from .unfold_ui import launch

        launch(self, self.message, self.d.pairs.raw)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = (
                    self.run_task(lambda p: io.run(*ls.demo(j), step=p))
                    if hasattr(self, "d")
                    else io.run(*ls.demo(j))
                )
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
        for key, w in self.controls.items():
            w.setCurrentIndex(getattr(d.c, key))
        for key, w in self.edits.items():
            w.setText(str(getattr(d.c, key)))
        for w, items in [
            (self.dataset, [key.title() for key in io.TABLES]),
            (self.point, [p[0] for p in d.models]),
            (self.branch, d.pairs.labels),
        ]:
            w.clear()
            w.addItems(items)
        self.point.setCurrentIndex(5)
        self.parameter.setCurrentIndex(0)
        self.link.setCurrentIndex(0)
        self.summary.setText(
            f"{d.total:,} events   ·   {len(d.n)} bins   ·   {ls.RESPONSES[d.c.response]}"
        )
        self.phys.setText(
            f"Equivalent pole   /   {d.pole[0]:.5f} GeV"
            + chr(10)
            + f"Γ at pole   /   {d.pole[1]:.5f} GeV"
        )
        self.advice.setText(d.warning)
        self.injected.setText(
            f"Injection   /   M = {d.test[0]} GeV, Γ = {d.test[1]} GeV, slope = {d.test[2]}, radiation fraction = {d.test[3]:.4g}."
        )
        self.options()
        self.loading = False
        self.lock(False)
        self.views.button(0).click()
        status(
            self.message,
            d.src.source
            + "    /    "
            + ls.WIDTHS[d.c.scheme]
            + "    ·    "
            + ls.PRODUCTION[d.c.production]
            + "    ·    "
            + ls.RESPONSES[d.c.response],
        )

    def options(self):
        j = self.controls["response"].currentIndex()
        for k in ["sigma", "scale", "exponent"]:
            self.edits[k].setEnabled(bool(j))
        for k in ["a_left", "n_left", "a_right", "n_right"]:
            self.edits[k].setEnabled(j == 2)
        self.edits["fraction"].setEnabled(
            self.controls["radiation"].currentIndex() != 0
        )

    def settings(self):
        fields = {
            k: int(w.text()) if k in ("toys", "seed") else float(w.text())
            for k, w in self.edits.items()
        }
        return ls.Config(
            **fields, **{k: w.currentIndex() for k, w in self.controls.items()}
        )

    def lock(self, p):
        self.pending = p
        for w in (
            self.sample,
            self.levels,
            self.csv,
            self.save,
            self.load,
            self.importcsv,
            self.fromhcs,
            self.unfold,
        ):
            w.setEnabled(not p)
        self.apply.setEnabled(p)
        self.discard.setEnabled(p)
        self.figure.setEnabled(not p and self.views.checkedId() != 7)

    def draft(self):
        if self.loading:
            return
        self.options()
        self.lock(True)
        status(
            self.message,
            "Draft    ·    The figures show the last fit. Apply or discard changes before export.",
            True,
        )

    def calculate(self, s, c, pairs=None):
        self.register(self.run_task(lambda p: io.run(s, c, pairs, p)))

    def commit(self):
        try:
            self.calculate(self.d.src, self.settings(), self.d.pairs.raw)
        except ERRORS as exc:
            status(self.message, exc, True)

    def import_levels(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Load a separate matched level comparison", "", "CSV (*.csv)"
        )
        if not name:
            return
        try:
            with open(name, "rb") as f:
                raw = f.read(8 * 2**20 + 1)
            self.calculate(self.d.src, self.d.c, raw)
            self.views.button(5).click()
        except ERRORS as exc:
            status(self.message, exc, True)

    def confirm(self):
        return (
            QMessageBox.question(
                self,
                "Open counts",
                "Load an unmasked histogram and fit the complete mass spectrum?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        )

    def import_csv(self):
        name, _ = QFileDialog.getOpenFileName(self, "Import counts", "", "CSV (*.csv)")
        if not name or not self.confirm():
            return
        try:
            with open(name, "rb") as f:
                src = io.old.read_csv(f.read(2**20 + 1))
            self.calculate(src, ls.Config())
        except ERRORS as exc:
            status(self.message, exc, True)

    def hcs(self):
        try:
            parent = self.parent()
            if hasattr(parent, "d"):
                parent = parent.parent()
            if self.confirm():
                src, _ = ls.co.rs.from_suite(parent)
                self.calculate(io.old.transfer(src), ls.Config())
        except ERRORS as exc:
            status(self.message, exc, True)

    def open_zip(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Replay a study", "", "Study (*.zip)"
        )
        if not name or not self.confirm():
            return
        try:
            self.register(self.run_task(lambda p: io.reopen(Path(name), p, True)))
        except ERRORS as exc:
            status(self.message, exc, True)

    def change_view(self):
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.point.currentIndex(),
            self.branch.currentIndex(),
            self.link.currentIndex(),
            self.parameter.currentIndex(),
            self.compare.isChecked(),
        )

    def render(self, *args):
        if self.loading:
            return
        v = self.view()
        d = self.d
        m = v.mode
        if m < 0:
            return
        self.deck.setCurrentIndex(int(m == 7))
        self.track.setVisible(m in (0, 4, 5))
        self.point.setVisible(m in (0, 4))
        self.branch.setVisible(m == 5)
        self.link.setVisible(m == 5)
        self.compare.setVisible(m == 0)
        self.unfold.setVisible(m == 5)
        self.dataset.setVisible(m == 7)
        self.parameter.setVisible(m == 6)
        self.figure.setEnabled(not self.pending and m != 7)
        f = d.fits[v.model] if m in (0, 4) else d.fit
        label, c = d.models[v.model if m in (0, 4) else -1]

        def put(w, t):
            w.setToolTip(t)
            w.setText(t)

        put(
            self.title,
            [
                "Mass spectrum",
                "Amplitude components",
                "Forward folding",
                "Mass migration",
                "Refitted hypotheses",
                "Linked events",
                "Closure test",
                "Study tables",
            ][m],
        )
        rows = [
            ("MASS", f"{f.p[0]:.5f}", f"± {f.errors[0]:.4f} GeV"),
            ("WIDTH", f"{f.p[1]:.4f}", f"± {f.errors[1]:.4f} GeV"),
            ("FSR FRACTION", f"{f.p[3]:.3f}", ls.RADIATION[c.radiation]),
            ("FIT p", f"{f.prob:.4g}", "asymptotic"),
        ]
        detail = f"{label}   /   D = {f.d:.5g}   ·   ndf {f.dof}   ·   Max |pull| {max(abs(f.pull)):.3g}   ·   Slope {f.p[2]:.4g}"
        tip = f"{ls.WIDTHS[c.scheme]}   ·   {ls.PRODUCTION[c.production]}   ·   {ls.RESPONSES[c.response]}"
        warn = (
            "Check the fit boundary."
            if f.boundary
            else "Poor fit. Inspect the residuals."
            if f.review
            else "Local Fisher errors. Effective luminosity and radiation are model assumptions."
        )
        if m == 1:
            a, b, e = d.pieces.sum(1)
            detail = f"Z   {a:,.2f}    ·    Photon   {b:,.2f}    ·    Interference   {e:+,.2f} events"
            warn = "The interference term is signed. The coherent prediction is normalized as a whole."
        if m == 2:
            detail = "   →   ".join(
                f"{name}   {t:,.1f}"
                for name, t in zip(
                    ["Born", "Radiation", "Final"], d.flow.sum(1), strict=True
                )
            )
            warn = (
                "All three stages share one normalization set by the measured window."
            )
        if m == 3:
            detail = f"Outside → inside   /   {d.feed.sum():.3f} expected events"
            warn = "Columns condition on true bins. Events leaving the window are not renormalized away."
        if m == 4:
            warn = "Only the applied model uses the chosen detector kernel. The first five are bare reference fits."
        if m == 5:
            e = d.pairs
            _, _, n, both, a, b, common, lost, gained, median, mean = e.summary(
                v.branch, v.link
            )
            rows = [
                ("LHE EVENTS", str(n), "linked control"),
                ("COMMON MASSES", str(both), "before mass cut"),
                ("PASS A → B", f"{a} → {b}", f"{common} pass both"),
                ("LOST / GAINED", f"{lost} / {gained}", e.labels[v.branch]),
            ]
            detail = e.name + "   /   " + lp.TRANSITIONS[v.link]
            tip = (
                f"Mean Δm   {mean:.5g} GeV   ·   Median Δm   {median:.5g} GeV"
                if both
                else "No pairs with measured masses in both stages."
            )
            warn = "Separate paired sample. Missing pairs are excluded from shifts and included in the selection counts."
        if m == 6:
            k = v.parameter
            arr = np.array([q.p[k] for q in d.toys])
            val = lambda t: f"{t:.6g}"
            rows = [
                ("INJECTED", val(d.test[k]), ls.PARS[k]),
                ("MEAN", val(arr.mean()) if len(arr) else "—", "recovered"),
                (
                    "BIAS",
                    val(arr.mean() - d.test[k]) if len(arr) else "—",
                    "mean − injected",
                ),
                ("REPLICAS", str(len(arr)), f"Seed {c.seed}"),
            ]
            detail = (
                f"RMS spread   {arr.std(ddof=1):.5g}    ·    MC error of mean   {arr.std(ddof=1) / len(arr) ** 0.5:.5g}"
                if len(arr) > 1
                else "Use at least two replicas for the standard deviation."
            )
            warn = (
                "Radiation fraction fixed in this model."
                if k == 3 and c.radiation != 2
                else "Simulation only. This exercises self-consistency with a finer generation grid."
            )
        if m == 7:
            self.fill_table()
            detail = (
                self.key().title()
                + "    /    Preview up to 1,000 rows. CSV exports all rows."
            )
            warn = "Events and Paired refer to the separate HCS level comparison."
        for group, row in zip(self.cards, rows, strict=True):
            for w, t in zip(group, row, strict=True):
                put(w, t)
        for w, t in [(self.detail, detail), (self.tip, tip), (self.warn, warn)]:
            put(w, t)
        self.timer.start(35)

    def key(self):
        m = self.views.checkedId()
        return (
            io.TABLES[self.dataset.currentIndex()]
            if m == 7
            else (
                "spectrum" if self.point.currentIndex() == 5 else "curves",
                "components",
                "stages",
                "response",
                "models",
                "paired",
                "closure",
            )[m]
        )

    def fill_table(self):
        head, rows = io.data(self.d, self.key())
        from itertools import islice

        rows = list(islice(rows, 1000))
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
        if self.views.checkedId() != 7:
            self.ax = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw()

    def inspect(self, event):
        if (
            event.inaxes is self.ax
            and self.views.checkedId() == 4
            and event.ydata is not None
        ):
            i = round(event.ydata)
            if 0 <= i < 6:
                self.point.setCurrentIndex(i)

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
            "Response-" + self.key() + "." + ext,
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
