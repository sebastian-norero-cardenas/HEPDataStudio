# SPDX-License-Identifier: GPL-3.0-only
"""Fit, calibrate and export a resonance search."""

from dataclasses import replace
from pathlib import Path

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

from . import continuum as rs
from . import continuum_io as io
from . import continuum_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .continuum_fit import MODELS
from .cutflow_ui import columns
from .instrument import workbench
from .scale_ui import fmt
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message, r=None):
    try:
        w = Continuum(parent, r)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


class Continuum(SearchDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Background & Signal", (1490, 925))
        top.addStretch()
        self.response = btn(
            " Response",
            "curves",
            "Transfer applied open counts to Line Shape & Response",
            "action",
        )
        top.addWidget(self.response)
        self.response.clicked.connect(self.analyze_response)
        self.fromhcs = btn(
            " HCS", "bars", "Use the current unweighted HCS spectrum", "action"
        )
        self.importcsv = btn(
            " Load CSV", "folder", "Import low_GeV,high_GeV,count", "border"
        )
        self.load = btn(
            " Open ZIP", "folder", "Open a background or resonance study", "border"
        )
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

        self.dataset = pick([])
        self.parameter = pick(rs.KEYS)
        self.compare = QCheckBox("Compare")
        self.compare.setChecked(True)
        self.compare.toggled.connect(self.render)
        h.addWidget(self.compare)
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
        s.addWidget(self.workbench.section("Background modelling"))
        self.sample = pick(rs.DEMO)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Models", "Window", "Test"], self.panels.setCurrentIndex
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
        self.shape = pick(rs.rs.SIGNALS)
        self.penalty = pick(rs.PENALTIES)
        strip(l, small("SIGNAL"), small("PENALTY"))
        strip(l, self.shape, self.penalty)
        fields(l, ("resolution", "RESOLUTION σ"), ("order", "POLYNOMIAL ORDER"))
        l.addWidget(small("CANDIDATE BACKGROUNDS"))
        self.boxes = []
        for name in MODELS:
            item = QCheckBox(name)
            item.toggled.connect(self.draft)
            self.boxes.append(item)
            l.addWidget(item)
        l.addWidget(line())
        self.headline = wrap("", MINT)
        self.advice = wrap("", AMBER)
        l.addWidget(self.headline)
        l.addWidget(self.advice)
        l.addStretch()
        l = page()
        l.addWidget(small("SIGNAL WINDOW    /    BIN EDGES [GeV]"))
        fields(l, ("left", "LOW"), ("right", "HIGH"))
        self.hidewin = btn("Mask window in a new study", kind="action")
        self.release = btn("Release with full CSV", kind="action")
        self.hidewin.clicked.connect(self.mask)
        self.release.clicked.connect(self.open_counts)
        l.addWidget(self.hidewin)
        l.addWidget(self.release)
        l.addWidget(
            wrap(
                "A masked file contains sidebands only. A matching CSV and explicit confirmation are required to expose counts.",
                SUB,
            )
        )
        l.addWidget(line())
        fields(l, ("start", "MIN MASS [GeV]"), ("stop", "MAX MASS [GeV]"))
        fields(l, ("narrow", "MIN WIDTH [GeV]"), ("broad", "MAX WIDTH [GeV]"))
        fields(l, ("points", "PROFILE GRID SIZE    /    ODD, 7–31"))
        l.addWidget(
            wrap(
                "Gaussian uses σ. Breit–Wigner and Voigt use full Γ. Grid edges can truncate profile intervals.",
                AMBER,
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("GENERATOR FROM SIDEBAND FIT"))
        self.generator = pick(MODELS)
        l.addWidget(self.generator)
        fields(l, ("mass", "TEST MASS [GeV]"), ("width", "TEST WIDTH [GeV]"))
        fields(l, ("inject", "INJECTED MEAN"), ("toys", "REPLICAS"))
        fields(l, ("seed", "RANDOM SEED"))
        l.addWidget(
            wrap(
                "Spurious uses every fitted background in turn, with no signal. Injections use the selected generator and a common set of Poisson replicas.",
                MINT,
            )
        )
        l.addWidget(
            wrap(
                "Signal yields in these two diagnostics can be negative. The test mass and width stay fixed.",
                SUB,
            )
        )
        l.addStretch()
        for w in [self.generator, self.penalty, self.shape]:
            w.currentIndexChanged.connect(self.draft)
        self.apply = btn(" Run analysis", "curves", "Fit a new study", "primary")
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
            src = io.transfer(r.src)
            self.register(
                rs.run(
                    src,
                    replace(io.preset(src), shape=r.c.shape, resolution=r.c.resolution),
                )
            )

    def register(self, d):
        self.current = self.sample.count()
        self.sample.addItem(f"{self.current + 1}   ·   {d.src.source}")
        self.present(d)

    def select(self, j):
        try:
            if j not in self.pool:
                if hasattr(self, "d"):
                    a, c = rs.demo(j)
                    self.pool[j] = self.run_task(lambda p: rs.run(a, c, p))
                else:
                    self.pool[j] = rs.example(j)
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
        self.shape.setCurrentIndex(d.c.shape)
        self.generator.setCurrentIndex(d.c.generator)
        self.penalty.setCurrentIndex(d.c.penalty)
        for j, w in enumerate(self.boxes):
            w.setChecked(j in d.c.models)
        for name, w in self.edits.items():
            w.setText(str(getattr(d.c, name)))
        self.keys = io.keys(d)
        self.dataset.clear()
        self.dataset.addItems([key.title() for key in self.keys])
        self.point.clear()
        self.point.addItems(d.names)
        self.point.setCurrentIndex(d.choice if d.blind else d.best)
        self.parameter.setCurrentIndex(0)
        self.hidewin.setVisible(not d.blind)
        self.release.setVisible(d.blind)
        for name in ("left", "right"):
            self.edits[name].setEnabled(not d.blind)
        self.edits["resolution"].setEnabled(d.c.shape == 2)
        self.summary.setText(
            f"{len(d.n)} bins    ·    {len(d.names)} models    ·    "
            + ("Masked" if d.blind else "Open")
        )
        self.headline.setText(
            f"Sidebands   /   {d.names[d.choice]}"
            + chr(10)
            + f"Window prediction    {d.est[d.choice]:.5g} ± {d.sidefits[d.choice].error:.3g} events"
        )
        if d.blind:
            self.advice.setText(
                "The signal window is hidden. Only background diagnostics are available."
            )
        else:
            self.advice.setText(d.warning)
        for i in (2, 3, 4):
            self.views.button(i).setEnabled(not d.blind)
        self.table.clear()
        self.loading = False
        self.lock(False)
        self.views.button(0 if d.blind else 2).click()
        status(
            self.message,
            d.src.source
            + "    /    "
            + rs.rs.SIGNALS[d.c.shape]
            + "    ·    "
            + rs.PENALTIES[d.c.penalty]
            + f"    ·    Window {d.c.left:g}–{d.c.right:g} GeV",
        )

    def options(self):
        self.edits["resolution"].setEnabled(self.shape.currentIndex() == 2)

    def settings(self):
        v = {
            k: (
                int(w.text())
                if k in ("points", "order", "toys", "inject", "seed")
                else float(w.text())
            )
            for k, w in self.edits.items()
        }
        return rs.Config(
            **v,
            shape=self.shape.currentIndex(),
            penalty=self.penalty.currentIndex(),
            generator=self.generator.currentIndex(),
            models=tuple(i for i, w in enumerate(self.boxes) if w.isChecked()),
        )

    def analyze_response(self):
        from .line_ui import launch

        if not self.pending and not self.d.blind:
            launch(self, self.message, self.d)

    def lock(self, p):
        self.response.setEnabled(not p and not self.d.blind)
        self.pending = p
        for w in (
            self.sample,
            self.hidewin,
            self.release,
            self.csv,
            self.save,
            self.load,
            self.importcsv,
            self.fromhcs,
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

    def calculate(self, s, c):
        self.register(self.run_task(lambda p: rs.run(s, c, p)))

    def commit(self):
        try:
            self.calculate(self.d.src, self.settings())
        except ERRORS as exc:
            status(self.message, exc, True)

    def mask(self):
        try:
            self.calculate(rs.hide(self.d.src, self.d.c), self.d.c)
        except ERRORS as exc:
            status(self.message, exc, True)

    def confirm(self):
        return (
            QMessageBox.question(
                self,
                "Open signal region",
                "Show all signal-window counts and fit the complete spectrum?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        )

    def read(self):
        name, _ = QFileDialog.getOpenFileName(self, "Import counts", "", "CSV (*.csv)")
        if name:
            with Path(name).open("rb") as f:
                return io.read_csv(f.read(2**20 + 1))
        return None

    def open_counts(self):
        try:
            a = self.read()
            if a:
                s = rs.release(self.d.src, self.d.c, a)
                if self.confirm():
                    self.calculate(s, self.d.c)
        except ERRORS as exc:
            status(self.message, exc, True)

    def import_csv(self):
        try:
            a = self.read()
            if a and (a.blind or self.confirm()):
                self.calculate(a, io.preset(a))
        except ERRORS as exc:
            status(self.message, exc, True)

    def hcs(self):
        try:
            parent = self.parent()
            if hasattr(parent, "d"):
                parent = parent.parent()
            src, _ = rs.rs.from_suite(parent)
            if self.confirm():
                self.calculate(io.transfer(src), rs.dimuon())
        except ERRORS as exc:
            status(self.message, exc, True)

    def open_zip(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Replay a study", "", "Study (*.zip)"
        )
        if not name:
            return
        try:
            try:
                d = self.run_task(lambda p: io.reopen(Path(name), p))
            except ValueError as exc:
                if str(exc) != "Contains open counts.":
                    raise
                if not self.confirm():
                    return
                d = self.run_task(lambda p: io.reopen(Path(name), p, True))
            self.register(d)
        except ERRORS as exc:
            status(self.message, exc, True)

    def change_view(self):
        m = self.views.checkedId()
        self.loading = True
        if m in (0, 1):
            self.point.setCurrentIndex(self.d.choice)
        elif m in (2, 3, 4):
            self.point.setCurrentIndex(self.d.best)
        self.loading = False
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.point.currentIndex(),
            self.parameter.currentIndex(),
            self.compare.isChecked(),
        )

    def render(self):
        if self.loading:
            return
        v = self.view()
        m, j, d = v.mode, v.model, self.d
        self.deck.setCurrentIndex(int(m == 7))
        self.track.setVisible(m in (0, 1, 2, 3, 6))
        self.parameter.setVisible(m == 3)
        self.compare.setVisible(m in (0, 3))
        self.dataset.setVisible(m == 7)
        self.figure.setEnabled(not self.pending and m != 7)
        self.csv.setEnabled(not self.pending)
        k = d.choice
        a = d.sidefits[k]

        def show(w, t):
            w.setText(t)
            w.setToolTip(t)

        def num(x):
            return f"{x:.4g}" if x is not None else "—"

        if d.blind or m in (0, 1, 5, 6):
            rows = [
                ("SIDEBANDS", f"{int(d.n[d.side].sum()):,}", "visible events"),
                ("PREDICTED B", num(d.est[k]), "± " + num(a.error) + " statistical"),
                (
                    "MODEL RANGE",
                    f"{min(d.est):.3g} – {max(d.est):.3g}",
                    "window events",
                ),
                ("SIDE FIT p", num(a.stats[-1]), "asymptotic"),
            ]
        else:
            f = d.peak
            rows = [
                ("MASS", f"{f.mass:.5g} GeV", d.names[d.best]),
                ("WIDTH", f"{f.width:.4g} GeV", "σ" if not d.c.shape else "Γ"),
                ("SIGNAL", num(f.count), "fitted events"),
                (
                    "FIT p",
                    num(f.stats[-1]),
                    "Review model" if d.review else "asymptotic",
                ),
            ]
        for group, row in zip(self.cards, rows, strict=True):
            for w, t in zip(group, row, strict=True):
                show(w, t)
        show(
            self.title,
            [
                "Sideband prediction",
                "Window predictions",
                "Signal extraction",
                "Profile likelihood",
                "Mass and width",
                "Spurious signal",
                "Injection bias",
                "Study tables",
            ][m],
        )
        a = d.sidefits[j]
        detail = f"{d.names[j]}   /   Window B = {d.est[j]:.5g} ± {a.error:.3g}    ·    AIC {a.stats[0]:.4g}    ·    BIC {a.stats[1]:.4g}    ·    p {num(a.stats[3])}"
        tip = "Each background uses only sideband observations. The range shows variation across models."
        warn = "Potential signal in the sidebands can bias the extrapolation."
        if m in (2, 3, 4):
            a = d.fits[j]
            detail = f"{d.names[j]}    /    D = {a.d:.5g}    ·    ndf {a.stats[2]}    ·    p {num(a.stats[3])}    ·    Max |pull| {max(abs(a.pull)):.3g}"
            tip = f"Best penalized model    /    {d.names[d.best]}    ·    {d.leak:.3g}% of its fitted signal lies in the sidebands."
            warn = d.warning
        if m == 3:

            def bounds(parts):
                return " ∪ ".join(
                    f"{a:.5g}{'*' if left else ''} – {b:.5g}{'*' if right else ''}"
                    for a, b, left, right in parts
                )

            u, l = d.intervals[v.parameter]
            detail = f"{rs.KEYS[v.parameter]}    /    68%   {bounds(u)}    ·    95%   {bounds(l)}"
            tip = "The envelope profiles all selected backgrounds. An asterisk marks a grid limit."
        if m == 4:
            detail = (
                "Joint profile    /    Nominal 68% and 95% contours for two coordinates"
            )
        if m == 5:
            detail = f"Fixed signal    /    m = {d.c.mass:g} GeV    ·    Width = {d.c.width:g} GeV    ·    No signal injected"
            tip = "Each row uses the indicated sideband fit as the exact background. Negative yields are allowed."
            warn = "A small diagonal checks self-consistency. Off-diagonal cells test shape mismatch."
        if m == 6:
            vals = d.replica[j, :, 0] - d.c.inject
            detail = f"{d.names[d.generator]} → {d.names[j]}    ·    {d.c.toys} replicas    ·    Injected mean {d.c.inject}    ·    Bias {num(vals.mean()) if len(vals) else '—'}"
            tip = "Each model is fitted to the same Poisson replicas at fixed mass and width."
            warn = "Quantiles describe repeated fits. They do not give confidence intervals for one observation."
        if m == 7:
            self.fill_table()
            detail = "Table    /    " + self.key().title()
            tip = "Preview up to 1,000 rows. Export CSV to obtain all rows."
            warn = (
                "Masked studies contain no signal-window observations."
                if d.blind
                else d.warning
            )
        if m in (0, 1, 2) and a.background_boundary:
            warn = "Background coefficient at a bound. Inspect the parameter table and test alternative shapes."
            if m == 2 and a.stats[3] < 0.01:
                warn = "Poor fit. " + warn
        for w, t in [(self.detail, detail), (self.tip, tip), (self.warn, warn)]:
            show(w, t)
        self.timer.start(35)

    def key(self):
        m = self.views.checkedId()
        return (
            self.keys[self.dataset.currentIndex()]
            if m == 7
            else (
                "prediction",
                "sidebands",
                "spectra",
                "profiles",
                "contours",
                "spur",
                "replicas",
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
            and self.views.checkedId() in (1, 6)
            and event.ydata is not None
        ):
            i = round(event.ydata)
            if 0 <= i < len(self.d.names):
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
            "Background-" + self.key() + "." + ext,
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
