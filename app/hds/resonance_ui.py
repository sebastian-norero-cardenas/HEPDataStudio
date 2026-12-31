# SPDX-License-Identifier: GPL-3.0-only
"""Fit, calibrate and export a resonance search."""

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

from . import resonance as rs
from . import resonance_io as io
from . import resonance_plot as plot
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
        w = Resonance(parent, r)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


class Resonance(SearchDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Resonance Search", (1490, 925))
        top.addStretch()
        self.extract = btn(
            " Extract", "curves", "Profile alternative backgrounds", "action"
        )
        top.addWidget(self.extract)
        self.extract.clicked.connect(self.extract_signal)
        self.fromhcs = btn(
            " HCS", "bars", "Use the current unweighted HCS spectrum", "action"
        )
        self.importcsv = btn(
            " Load CSV", "folder", "Import low_GeV,high_GeV,count", "border"
        )
        self.load = btn(" Open ZIP", "folder", "Replay a resonance study", "border")
        self.csv = btn(" CSV", "table", "Save current data table", "action")
        self.figure = btn(" Figure", "download", "PDF, SVG or PNG", "action")
        self.save = btn(" Save ZIP", "save", "Save applied inputs and fit", "primary")
        for w, slot in [
            (self.fromhcs, self.hcs),
            (self.importcsv, self.import_csv),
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
        self.residual = pick(["Deviance pulls", "Residuals"])
        self.truth = QCheckBox("Truth")
        self.truth.setChecked(True)
        self.truth.toggled.connect(self.render)
        h.addWidget(self.truth)
        for w in (self.dataset, self.residual):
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
        s.addWidget(self.workbench.section("Resonance search"))
        self.sample = pick(rs.DEMO)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Model", "Scan", "Inject"], self.panels.setCurrentIndex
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

        l = page()
        self.shape = pick(rs.SIGNALS)
        self.continuum = pick(rs.BACKGROUNDS)
        for combo, title in [
            (self.shape, "SIGNAL PROFILE"),
            (self.continuum, "CONTINUUM"),
        ]:
            l.addWidget(small(title))
            l.addWidget(combo)
            combo.currentIndexChanged.connect(self.draft)
        fields(l, ("resolution", "RESOLUTION σ [GeV]"), ("slope", "SLOPE / POWER"))
        self.tilt = QCheckBox("Profile a linear background tilt")
        self.tilt.toggled.connect(self.draft)
        l.addWidget(self.tilt)
        self.explanation = wrap("", SUB)
        l.addWidget(self.explanation)
        l.addWidget(line())
        self.info = wrap("", MINT)
        l.addWidget(self.info)
        self.caution = wrap("", AMBER)
        l.addWidget(self.caution)
        l.addStretch()
        l = page()
        fields(l, ("start", "MIN MASS [GeV]"), ("stop", "MAX MASS [GeV]"))
        fields(l, ("steps", "INITIAL INTERVALS"), ("depth", "HALVINGS"))
        fields(l, ("widths", "WIDTHS [GeV]    /    COMMA SEPARATED"))
        fields(l, ("trials", "NULL TRIALS"), ("seed", "RANDOM SEED"))
        self.preview = wrap("", MINT)
        l.addWidget(self.preview)
        l.addWidget(
            wrap(
                "Each refinement halves the mass spacing. All widths and grids share one background spectrum per trial. The total count stays fixed.",
                SUB,
            )
        )
        l.addStretch()
        l = page()
        self.create = QCheckBox("Generate a new synthetic spectrum")
        self.create.toggled.connect(self.draft)
        l.addWidget(self.create)
        fields(l, ("mass", "MASS [GeV]"), ("width", "WIDTH [GeV]"))
        fields(l, ("signal", "SIGNAL MEAN"), ("background", "BACKGROUND MEAN"))
        fields(l, ("random", "INJECTION SEED"), ("recover", "REPETITIONS"))
        l.addWidget(
            wrap(
                "New spectra use the current model and bin edges. The original study remains in the list. A zero signal mean generates background only.",
                SUB,
            )
        )
        self.recap = wrap("", MINT)
        l.addWidget(self.recap)
        l.addStretch()
        self.apply = btn(" Fit and scan", "curves", "Fit a new study", "primary")
        self.discard = btn("Discard", kind="border")
        strip(s, self.discard, self.apply)
        self.apply.clicked.connect(self.commit)
        self.discard.clicked.connect(lambda: self.present(self.d))
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)

        self.select(0)

    def register(self, d):
        self.current = self.sample.count()
        self.sample.addItem(
            f"{self.current + 1}   ·   {d.src.source}   /   {d.total:,}"
        )
        self.present(d)

    def select(self, j):
        self.current = j
        if j not in self.pool:
            self.pool[j] = rs.example(j)
        self.present(self.pool[j])

    def present(self, d):
        self.loading = True
        self.pool[self.current] = self.d = d
        self.sample.setCurrentIndex(self.current)
        self.shape.setCurrentIndex(d.c.shape)
        self.continuum.setCurrentIndex(d.c.continuum)
        self.tilt.setChecked(d.c.tilt)
        self.create.setChecked(False)
        g = d.src.truth or rs.Injection(
            d.labels[d.best][0], d.labels[d.best][1], 50, d.total
        )
        for name, w in self.edits.items():
            if name == "widths":
                v = ", ".join(str(a) for a in d.c.widths)
            elif name == "random":
                v = g.seed
            elif name in ("mass", "width", "signal", "background"):
                v = getattr(g, name)
            else:
                v = getattr(d.c, name)
            w.setText(str(v))
        self.summary.setText(
            f"{d.total:,} events   ·   {len(d.n)} bins   ·   {len(d.labels):,} tests"
        )
        self.point.clear()
        self.point.addItems(
            [f"m = {m:g} GeV     /     {d.scale} = {w:g} GeV" for m, w in d.labels]
        )
        self.point.setCurrentIndex(d.best)
        t = d.tail
        self.info.setText(
            f"Global p    {t.hits:,} / {t.n:,} searches"
            + chr(10)
            + f"95% MC interval    [{t.low:.4g}, {t.high:.4g}]"
            + chr(10)
            + f"Max |pull|    {max(abs(d.fit[4])):.3g}"
        )
        self.caution.setText(rs.warning(d))
        self.recap.setText(
            f"Original injection    /    {g.signal} expected events at {g.mass:g} GeV, width {g.width:g} GeV."
            if d.src.truth
            else "Imported histogram. No injected truth."
        )
        self.table.clear()
        self.loading = False
        self.options()
        self.lock(False)
        self.views.button(0).click()
        status(
            self.message,
            d.src.source
            + "    /    "
            + rs.SIGNALS[d.c.shape]
            + " + "
            + rs.BACKGROUNDS[d.c.continuum]
            + ("    ·    Free tilt" if d.c.tilt else "    ·    Fixed shape")
            + "    ·    Shared trials across mass and width",
        )

    def options(self):
        e = self.edits
        form = self.shape.currentIndex()
        kind = self.continuum.currentIndex()
        e["resolution"].setEnabled(form == 2)
        e["slope"].setEnabled(kind != 2)
        for k in ("mass", "width", "signal", "background", "random"):
            e[k].setEnabled(self.create.isChecked())
        e["recover"].setEnabled(self.create.isChecked() or self.d.src.truth is not None)
        self.explanation.setText(
            [
                "Gaussian widths are standard deviations.",
                "Breit–Wigner widths are full widths Γ.",
                "Voigt uses a Gaussian σ and intrinsic full widths Γ.",
            ][form]
            + " "
            + [
                "Slope is the log drop across the spectrum.",
                "Continuum density is proportional to mass raised to minus the power.",
                "Flat continuum per GeV.",
            ][kind]
        )
        try:
            c = self.settings()
            rs.validate(c, self.d.edges)
            bins = c.steps * 2**c.depth
            self.preview.setText(
                f"{bins + 1} masses × {len(c.widths)} widths    /    {(bins + 1) * len(c.widths)} hypotheses"
                + chr(10)
                + f"Final step    {(c.stop - c.start) / bins:.5g} GeV"
            )
        except (ValueError, OverflowError) as exc:
            self.preview.setText(str(exc))

    def settings(self):
        e = {k: w.text().strip() for k, w in self.edits.items()}
        return rs.Config(
            self.shape.currentIndex(),
            self.continuum.currentIndex(),
            float(e["slope"]) if self.continuum.currentIndex() != 2 else 0.0,
            self.tilt.isChecked(),
            float(e["resolution"])
            if self.shape.currentIndex() == 2
            else self.d.c.resolution,
            float(e["start"]),
            float(e["stop"]),
            int(e["steps"]),
            int(e["depth"]),
            tuple(float(a) for a in e["widths"].split(",")),
            int(e["trials"]),
            int(e["seed"]),
            int(e["recover"]) if self.edits["recover"].isEnabled() else 0,
        )

    def extract_signal(self):
        from .continuum_ui import launch

        launch(self, self.message, self.d)

    def lock(self, p):
        self.extract.setEnabled(not p)
        self.pending = p
        for w in (
            self.sample,
            self.csv,
            self.save,
            self.load,
            self.importcsv,
            self.fromhcs,
        ):
            w.setEnabled(not p)
        self.apply.setEnabled(p)
        self.discard.setEnabled(p)
        self.figure.setEnabled(not p and self.views.checkedId() != 6)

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

    def calculate(self, src, c):
        n = c.trials + (c.recover if src.truth else 0)
        d = self.run_task(lambda progress: rs.run(src, c, lambda k: progress(k, n)))
        self.register(d)

    def commit(self):
        try:
            c = self.settings()
            src = self.d.src
            if self.create.isChecked():
                e = {k: w.text() for k, w in self.edits.items()}
                g = rs.Injection(
                    float(e["mass"]),
                    float(e["width"]),
                    int(e["signal"]),
                    int(e["background"]),
                    int(e["random"]),
                )
                src = rs.generate(src.edges, c, g)
            self.calculate(src, c)
            self.tabs.button(0).click()
        except ERRORS as exc:
            status(self.message, exc, True)

    def hcs(self):
        try:
            self.calculate(*rs.from_suite(self.parent()))
        except ERRORS as exc:
            status(self.message, exc, True)

    def import_csv(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Import low_GeV,high_GeV,count", "", "Counts (*.csv)"
        )
        if not name:
            return
        try:
            with Path(name).open("rb") as f:
                src = io.read_csv(f.read(2**20 + 1))
            self.calculate(src, rs.for_data(src))
            self.tabs.button(1).click()
        except ERRORS as exc:
            status(self.message, exc, True)

    def open_zip(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Replay resonance search", "", "Study (*.zip)"
        )
        if not name:
            return
        try:
            self.register(
                self.run_task(lambda progress: io.reopen(Path(name), progress))
            )
        except ERRORS as exc:
            status(self.message, exc, True)

    def change_view(self):
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.point.currentIndex(),
            self.residual.currentIndex(),
            self.truth.isChecked(),
        )

    def render(self):
        if self.loading:
            return
        v = self.view()
        m = v.mode
        d = self.d
        j = v.point
        self.deck.setCurrentIndex(int(m == 6))
        self.track.setVisible(m in (1, 2))
        self.truth.setVisible(m in (0, 1) and bool(d.src.truth and d.src.truth.signal))
        self.residual.setVisible(m == 0)
        self.dataset.setVisible(m == 6)
        self.figure.setEnabled(not self.pending and m != 6)
        t = d.tail
        peak, w = d.labels[d.best]
        z = (
            f"{t.z:.4g}σ"
            if t.z is not None
            else (f"> {t.zlow:.3g}σ" if not t.hits else "—")
        )
        pnote = f"p = {t.p:.4g}" if t.hits else f"p < {t.high:.3g}  (95%)"
        rows = [
            (
                "PEAK MASS",
                f"{peak:g} GeV" if d.z else "—",
                f"{d.scale} = {w:g} GeV" if d.z else "No excess",
            ),
            (
                "SIGNAL YIELD",
                f"{d.yields[d.best]:.5g}",
                f"{d.total - d.yields[d.best]:,.1f} background",
            ),
            (
                "LOCAL Z",
                f"{d.z:.4g}σ",
                f"p asym.  {d.p:.4g}" if d.p else "Extreme local tail",
            ),
            ("GLOBAL Z", z, pnote),
        ]

        if max(abs(d.fit[4])) > 4:
            rows[2] = ("PEAK q₀", f"{d.z**2:.5g}", "Check residuals")
            rows[3] = ("MODEL CHECK", "Review", "Large pulls")

        def show(widget, t):
            widget.setText(t)
            widget.setToolTip(t)

        for group, values in zip(self.cards, rows, strict=True):
            for target, value in zip(group, values, strict=True):
                show(target, value)
        names = [
            "Invariant mass",
            "Local significance",
            "Mass and width",
            "Grid refinement",
            "Background maxima",
            "Injection recovery",
            "Study tables",
        ]
        show(self.title, names[m])
        detail = f"Best fit    /    {rs.SIGNALS[d.c.shape]} + {rs.BACKGROUNDS[d.c.continuum]}    ·    {len(d.labels)} hypotheses    ·    q₀ = {d.z**2:.5g}"
        tip = "Signal and background yields fitted together. The band is conditional on the selected shape."
        warn = rs.warning(d)
        if m in (1, 2):
            x, y = d.labels[j]
            detail = f"Selection    /    {x:g} GeV    ·    {d.scale} = {y:g} GeV    ·    Z = {np.sqrt(d.q[j]):.4g}σ    ·    Signal = {d.yields[j]:.4g}"
            tip = "Click to inspect a hypothesis. The cards always show the peak of the full search."
        if m == 3:
            detail = f"Spacing    /    {d.levels[0][0]:g} → {d.levels[-1][0]:g} GeV    ·    {len(d.levels)} nested grids"
            tip = "Teal uses the peak of each grid. Amber keeps the finest threshold fixed across all grids."
            warn = "The trials are paired. The result covers only the tested mass and width points."
        if m == 4:
            detail = f"{t.hits:,} of {t.n:,} null experiments reach the observed maximum    ·    {d.local.hits:,} at the fixed template"
            tip = (
                f"Global p    /    95% simulation interval [{t.low:.5g}, {t.high:.5g}]"
            )
        if m == 5:
            if d.recovery:
                values = [d.labels[k][0] for k, _, _ in d.recovery if k >= 0]
                detail = f"{len(d.recovery):,} repeated experiments    /    median mass {fmt(np.median(values)) if values else '—'} GeV    ·    median yield {np.median([y for _, y, _ in d.recovery]):.4g}"
                tip = self.recap.text()
                warn = "Peak selection can bias the fitted yield upward. Mass summaries exclude fits with zero signal."
            else:
                detail = "No injection ensemble in this study. Choose Inject and enable generation."
        if m == 6:
            self.fill_table()
            detail = "Table    /    " + self.key().title()
            tip = "Preview up to 1,000 rows. CSV exports the complete selected table."
        for widget, value in [
            (self.detail, detail),
            (self.tip, tip),
            (self.warn, warn),
        ]:
            show(widget, value)
        self.timer.start(45)

    def key(self):
        m = self.views.checkedId()
        return io.TABLES[
            self.dataset.currentIndex() if m == 6 else (0, 1, 1, 2, 3, 4)[m]
        ]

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
        if self.views.checkedId() != 6:
            self.ax = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw()

    def inspect(self, event):
        if event.inaxes is not self.ax or event.xdata is None or event.ydata is None:
            return
        m = self.views.checkedId()
        if m not in (1, 2):
            return
        d = self.d
        i = np.argmin(abs(d.masses - event.xdata))
        j = (
            int(np.clip(round(event.ydata), 0, len(d.widths) - 1))
            if m == 2
            else int(np.argmin(abs(d.zmap[:, i] - event.ydata)))
        )
        self.point.setCurrentIndex(int(j * len(d.masses) + i))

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
            "Resonance-" + self.key() + "." + ext,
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
