# SPDX-License-Identifier: GPL-3.0-only
"""Qt front end with an explicit draft and an immutable applied comparison."""

import csv
import math
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import cutflow_io, diagnostics_io
from . import signal_io as io
from . import signal_plot as plot
from . import signals as sb
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .scale_ui import fmt
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, combo, status
from .suite_inputs import read_limited


def launch(parent, message):
    try:
        w = Signals(parent)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


def tabs(parent, layout, titles, slot):
    box, h = stack(False, (4, 3, 4, 3), 3, "viewStrip")
    group = QButtonGroup(parent)
    for j, title in enumerate(titles):
        b = parent.workbench.tab(title)
        b.setCheckable(True)
        group.addButton(b, j)
        h.addWidget(b, 1)
    group.button(0).setChecked(True)
    group.idClicked.connect(slot)
    layout.addWidget(box)
    return group


def strip(layout, *items):
    bar, h = stack(False, 0, 6)
    for w in items:
        h.addWidget(w, 1)
    layout.addWidget(bar)
    return bar


def pick(items):
    w = combo()
    w.addItems(items)
    return w


def fmt_pc(x):
    return f"{x * 100:.3g}%" if math.isfinite(x) else "—"


class Signals(StudioDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.active = 0
        self.ax = None
        col, top = workbench(self, "Signal & Background", (1440, 890))
        top.addStretch()
        self.reach = btn(
            " Profile Z",
            "curves",
            "Transfer the applied study to Systematic Sensitivity",
            "action",
        )
        self.reach.clicked.connect(self.show_reach)
        top.addWidget(self.reach)
        self.new = btn(" New", "plus", "Start a draft with your own samples", "border")
        self.load = btn(" Open ZIP", "folder", "Reconstruct a comparison", "border")
        self.csv = btn(" CSV", "table", "Cutflow, spectrum or threshold scan", "action")
        self.figure = btn(" Figure", "download", "Export plot", "action")
        self.save = btn(
            " Save ZIP",
            "save",
            "Save recipe, event data and numerical results",
            "primary",
        )
        for button, act in [
            (self.new, self.fresh),
            (self.load, self.open_zip),
            (self.csv, lambda: self.export("csv")),
            (self.figure, lambda: self.export("figure")),
            (self.save, lambda: self.export("zip")),
        ]:
            top.addWidget(button)
            button.clicked.connect(act)
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        center, left = stack(True, 0, 9)
        row.addWidget(center, 1)
        self.views = tabs(
            self,
            left,
            ["Spectrum", "Cutflow", "Efficiency", "Sensitivity", "Tables"],
            self.render,
        )
        bar, h = stack(False, 0, 7)
        left.addWidget(bar)
        self.cards = []
        for color in (AMBER, LAV, MINT):
            card, l = metric_panel(color, True, (12, 9, 12, 9), 4)
            group = [
                free(label("", size, ink, bold))
                for size, ink, bold in [
                    (11, SUB, True),
                    (20, color, True),
                    (12, TEXT, False),
                ]
            ]
            for w in group:
                l.addWidget(w)
            h.addWidget(card, 1)
            self.cards.append(group)
        card, c = stack(True, (12, 10, 12, 9), 6, "card")
        left.addWidget(card, 1)
        bar, h = stack(False, 0, 10)
        c.addWidget(bar)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.band = QCheckBox("B ± MC")
        self.band.setChecked(True)
        self.mult = pick(
            ["Signal ×1", "Signal ×2", "Signal ×5", "Signal ×10", "Signal ×20"]
        )
        self.mult.setFixedWidth(136)
        self.roc = QCheckBox("Rejection vs efficiency")
        self.counts = QCheckBox("Expected events")
        self.measure = pick(plot.MEASURES)
        self.measure.setFixedWidth(228)
        self.dataset = pick(["Cutflow", "Spectrum bins", "Threshold scan"])
        self.dataset.setFixedWidth(195)
        for w in (
            self.band,
            self.mult,
            self.roc,
            self.counts,
            self.measure,
            self.dataset,
        ):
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
        self.track, h = stack(False, 0, 6)
        c.addWidget(self.track)
        self.point = pick([])
        self.point.currentIndexChanged.connect(self.render)
        self.append = btn(
            " Add threshold",
            "plus",
            "Stage this condition in the common selection",
            "action",
            32,
        )
        self.append.clicked.connect(self.add_point)
        h.addWidget(self.point, 1)
        h.addWidget(self.append)
        info, l = stack(True, (12, 9, 12, 9), 5, "card")
        left.addWidget(info)
        self.detail = free(label("", 13, TEXT, True))
        self.tip = free(label("", 12, MINT))
        self.warn = free(label("", 12, AMBER))
        for w in (self.detail, self.tip, self.warn):
            l.addWidget(w)
        side, s = stack(True, (12, 11, 12, 11), 8, "card")
        side.setFixedWidth(347)
        self.workbench.place(row, side, side)
        s.addWidget(self.workbench.section("Study settings"))
        self.sample = pick(sb.TITLES)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.info = free(label("", 12, SUB))
        s.addWidget(self.info)
        self.focus = pick([])
        self.focus.currentIndexChanged.connect(self.render)
        s.addWidget(self.focus)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Samples", "Cuts", "Axes"], self.panels.setCurrentIndex
        )
        s.addWidget(self.panels, 1)

        def page():
            scroll = QScrollArea()
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            box, l = stack(True, (0, 4, 6, 5), 7)
            scroll.setWidget(box)
            self.panels.addWidget(scroll)
            return l

        l = page()
        self.add = btn(
            " Add files", "plus", "CSV, TSV or supported MadGraph LHE", "action"
        )
        self.remove = btn(
            " Remove", "trash", "Remove selected file from the draft", "border"
        )
        strip(l, self.add, self.remove)
        self.add.clicked.connect(self.add_files)
        self.remove.clicked.connect(self.delete)
        self.list = QTableWidget()
        columns(self.list, ["Sample", "Role", "Rows"])
        self.list.setFixedHeight(182)
        self.list.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.list.setColumnWidth(1, 105)
        self.list.setColumnWidth(2, 58)
        self.list.currentCellChanged.connect(self.row_changed)
        l.addWidget(self.list)
        self.name = field("")
        self.role = pick(["Signal", "Background"])
        strip(l, self.name, self.role)
        self.mode = free(label("", 12, SUB))
        self.norm = field("")
        strip(l, self.mode, self.norm)
        self.units = wrap()
        l.addWidget(self.units)
        l.addWidget(line())
        l.addWidget(small("INTEGRATED LUMINOSITY   /   fb⁻¹"))
        self.lumi = field("")
        l.addWidget(self.lumi)
        self.context = wrap("", AMBER)
        l.addWidget(self.context)
        l.addStretch()
        self.name.textChanged.connect(self.edit_sample)
        self.role.currentIndexChanged.connect(self.edit_sample)
        self.norm.textChanged.connect(self.edit_sample)
        l = page()
        l.addWidget(small("COMMON SELECTION   /   AND"))
        self.cuts = QPlainTextEdit()
        self.cuts.setFixedHeight(134)
        self.cuts.setPlaceholderText("One condition per line")
        self.cuts.setStyleSheet(
            "QPlainTextEdit {border:1px solid #475877; border-radius:7px; padding:6px;}"
        )
        l.addWidget(self.cuts)
        self.cutfield = pick([])
        l.addWidget(self.cutfield)
        self.op = pick([">", ">=", "<", "<=", "==", "!="])
        self.val = field("")
        self.val.setPlaceholderText("Threshold")
        self.insert = btn(" Add", "plus", "Add a line to the draft", "action")
        strip(l, self.op, self.val, self.insert)
        self.insert.clicked.connect(self.add_cut)
        self.take = btn(
            " Import cuts",
            "folder",
            "Use the chosen strategy from a Cutflow or Diagnostics ZIP",
            "border",
        )
        self.which = pick(["Strategy A", "Strategy B"])
        strip(l, self.which, self.take)
        self.take.clicked.connect(self.import_cuts)
        l.addWidget(
            wrap(
                "The same ordered cuts apply to all samples. Empty lines are ignored. Imported cuts replace this draft only."
            )
        )
        l.addWidget(line())
        l.addWidget(small("ADDITIONAL THRESHOLD SCAN"))
        self.scan = pick([])
        self.direction = pick([">", "<"])
        self.direction.setFixedWidth(69)
        strip(l, self.scan, self.direction)
        self.start = field("")
        self.stop = field("")
        self.steps = field("")
        strip(l, small("START"), small("STOP"), small("STEPS"))
        strip(l, self.start, self.stop, self.steps)
        l.addWidget(
            wrap(
                "Each point adds one threshold after the common cuts. Efficiencies refer to the inclusive input."
            )
        )
        l.addStretch()
        l = page()
        l.addWidget(small("SPECTRUM OBSERVABLE"))
        self.obs = pick([])
        l.addWidget(self.obs)
        self.low = field("")
        self.high = field("")
        self.bins = field("")
        strip(l, small("LOW"), small("HIGH"), small("BINS"))
        strip(l, self.low, self.high, self.bins)
        self.fit = btn(
            " Full data range", "curves", "Span the input before cuts", "border"
        )
        self.fit.clicked.connect(self.fit_range)
        l.addWidget(self.fit)
        l.addWidget(
            wrap(
                "The final bin includes the right edge. Underflow and overflow enter total yields and are stored separately. Scaling the signal changes only its overlay."
            )
        )
        l.addWidget(line())
        l.addWidget(small("COUNTING MODEL"))
        l.addWidget(
            wrap(
                "Each signal is compared separately with the sum of backgrounds. Nominal weights only. Event errors use the sum of squared weights with fixed normalisation."
            )
        )
        l.addWidget(
            wrap(
                "Asimov Z assumes known background. No nuisance parameters, trial factors or observed data. Low counts need an exact treatment.",
                AMBER,
            )
        )
        l.addStretch()
        self.cancel = btn(" Discard", kind="border")
        self.apply = btn(
            " Apply study",
            "save",
            "Commit all sample edits, cuts and ranges",
            "primary",
        )
        strip(s, self.cancel, self.apply)
        self.apply.clicked.connect(self.commit)
        self.cancel.clicked.connect(self.restore)
        for w in [
            self.low,
            self.high,
            self.bins,
            self.start,
            self.stop,
            self.steps,
            self.lumi,
        ]:
            w.textChanged.connect(self.draft)
        for w in [self.obs, self.scan, self.direction]:
            w.currentIndexChanged.connect(self.draft)
        self.cuts.textChanged.connect(self.draft)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        for w in [
            self.detail,
            self.tip,
            self.warn,
            self.message,
            *(item for group in self.cards for item in group),
        ]:
            w.setTextFormat(Qt.PlainText)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        self.select(0)

    def show_reach(self):
        from .reach_ui import launch

        if not self.pending:
            launch(self, self.message, self.r, self.focus.currentIndex())

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = sb.example(j)
            self.active = j
            self.present(self.pool[j])
        except ERRORS as ex:
            self.sample.setCurrentIndex(self.active)
            status(self.message, ex, True)

    def present(self, r):
        self.loading = True
        self.pool[self.active] = self.r = r
        self.sample.setCurrentIndex(self.active)
        self.rows = [[s.name, s.signal, s.src, str(s.norm or "")] for s in r.samples]
        self.origin = r.cfg.origin
        self.refill(0)
        c = r.cfg
        self.lumi.setText(str(c.lumi))
        self.cuts.setPlainText(sb.criteria(c.cuts))
        self.obs.setCurrentText(c.observable)
        self.scan.setCurrentText(c.scan)
        self.direction.setCurrentText(c.op)
        for w, v in [
            (self.low, c.low),
            (self.high, c.high),
            (self.bins, c.bins),
            (self.start, c.start),
            (self.stop, c.stop),
            (self.steps, c.steps),
        ]:
            w.setText(str(v))
        prev = self.focus.currentText()
        self.focus.clear()
        self.focus.addItems(["Focus   /   " + p.name for p in r.signals])
        self.focus.setCurrentText(prev)
        self.point.clear()
        self.point.addItems([f"{c.scan}  {c.op}  {x:.8g}" for x in r.grid])
        self.point.setCurrentIndex(len(r.grid) // 2)
        self.mult.setCurrentIndex(2 if self.origin == sb.TITLES[0] else 0)
        self.loading = False
        self.lock(False)
        self.render()
        status(
            self.message,
            "Applied   /   "
            + self.origin
            + "    ·    "
            + str(len(r.parts))
            + " samples    ·    nominal weights only",
        )

    def lock(self, pending):
        self.pending = pending
        for w in (
            self.csv,
            self.sample,
            self.save,
            self.new,
            self.load,
            self.append,
            self.reach,
        ):
            w.setEnabled(not pending)
        self.figure.setEnabled(not pending and self.views.checkedId() != 4)
        self.cancel.setEnabled(pending)
        self.apply.setEnabled(pending)

    def draft(self):
        if self.loading:
            return
        self.lock(True)
        status(
            self.message,
            "Draft   /   Plots show the last applied study. Apply or discard before exporting.",
            True,
        )

    def restore(self):
        self.present(self.r)

    def fresh(self):
        self.tabs.button(0).click()
        self.rows = []
        self.origin = "Custom"
        self.refill(-1)
        self.lumi.setText("1")
        self.cuts.clear()
        self.direction.setCurrentIndex(0)
        self.steps.setText("40")
        self.bins.setText("24")
        self.draft()
        status(
            self.message,
            "New draft   /   Add a signal and one or more independent backgrounds. The previous comparison remains on screen.",
        )

    def sources(self):
        return [sb.Sample(n, t, s) for n, t, s, _ in self.rows]

    def refill(self, i):
        old = self.loading
        self.loading = True
        self.list.setRowCount(len(self.rows))
        for j, (name, t, s, _) in enumerate(self.rows):
            for k, v in enumerate(
                [name, "Signal" if t else "Background", str(len(s.keys))]
            ):
                self.list.setItem(j, k, QTableWidgetItem(v))
        self.list.setCurrentCell(i, 0)
        self.remove.setEnabled(i >= 0)
        src = self.sources()
        common = sb.fields(src)
        for w in (self.obs, self.scan, self.cutfield):
            prev = w.currentText()
            w.clear()
            w.addItems(common)
            if prev in common:
                w.setCurrentText(prev)
            elif common:
                lo, hi = sb.extent(src, common[0])
                if w is self.obs:
                    self.low.setText(str(lo))
                    self.high.setText(str(hi))
                if w is self.scan:
                    self.start.setText(str(lo))
                    self.stop.setText(str(hi))
        self.info.setText(
            f"{len(self.rows)} samples   ·   {len(common)} shared variables"
        )
        self.loading = old
        self.editor(i)

    def row_changed(self, i):
        if not self.loading:
            self.editor(i)

    def editor(self, i):
        old = self.loading
        self.loading = True
        for w in (self.name, self.role, self.norm):
            w.setEnabled(i >= 0)
        if i >= 0:
            name, t, s, n = self.rows[i]
            self.name.setText(name)
            self.role.setCurrentIndex(int(not t))
            self.mode.setText(sb.MODES[s.mode])
            self.norm.setText(n)
            self.norm.setEnabled(
                s.mode == "sum" or (s.mode == "average" and s.kind != "lhe")
            )
            self.units.setText(
                {
                    "sum": "Relative weights. Enter σ in pb for the full input before cuts.",
                    "pb": "Direct pb per event. No external cross section.",
                    "average": "Average weight in pb. Keep the original generated count for subsets.",
                }[s.mode]
            )
        else:
            self.name.clear()
            self.norm.clear()
            self.mode.clear()
            self.units.setText("Add CSV, TSV or LHE files with common observables.")
        self.context.setText(
            {
                sb.TITLES[
                    0
                ]: "Synthetic spectra and rates. Each signal is a separate hypothesis.",
                sb.TITLES[
                    1
                ]: "HCS WJ01 classification only. Keep 10,000 generated events for each partition.",
            }.get(
                self.origin,
                "Check shared units and disjoint backgrounds. Each signal is evaluated separately.",
            )
        )
        self.loading = old

    def edit_sample(self):
        i = self.list.currentRow()
        if self.loading or i < 0:
            return
        self.rows[i] = [
            self.name.text(),
            self.role.currentIndex() == 0,
            self.rows[i][2],
            self.norm.text(),
        ]
        self.list.item(i, 0).setText(self.name.text())
        self.list.item(i, 1).setText(self.role.currentText())
        self.draft()

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add weighted samples",
            "",
            "Weighted events (*.csv *.tsv *.lhe *.lhe.gz);;All files (*)",
        )
        if not paths:
            return
        try:
            rows = self.rows.copy()
            sb.require(len(rows) + len(paths) <= sb.MAX_SAMPLES, "At most 12 samples.")
            for path in paths:
                f = Path(path)
                s = sb.source(f.name, read_limited(f))
                sb.require(
                    all(other[2].raw != s.raw for other in rows),
                    "This input has already been added.",
                )
                rows.append(
                    [
                        f.stem,
                        not rows,
                        s,
                        str(len(s.keys)) if s.mode == "average" else "",
                    ]
                )
            sb.require(
                sb.fields([sb.Sample(n, t, s) for n, t, s, _ in rows]),
                "No shared field. Use New for a different input format.",
            )
            i = len(self.rows)
            self.rows = rows
            self.origin = "Custom"
            self.refill(i)
            self.draft()
        except ERRORS as exc:
            status(self.message, exc, True)

    def delete(self):
        i = self.list.currentRow()
        if i < 0:
            return
        del self.rows[i]
        self.origin = "Custom"
        self.refill(min(i, len(self.rows) - 1))
        self.draft()

    def fit_range(self):
        if self.rows:
            a, b = sb.extent(self.sources(), self.obs.currentText())
            self.low.setText(str(a))
            self.high.setText(str(b))

    def add_cut(self):
        try:
            t = sb.Cut(
                self.cutfield.currentText(),
                self.op.currentText(),
                float(self.val.text()),
            )
            self.cuts.appendPlainText(sb.criteria([t]))
        except ERRORS as ex:
            status(self.message, ex, True)

    def add_point(self):
        c = self.r.cfg
        self.tabs.button(1).click()
        self.cuts.appendPlainText(
            sb.criteria(
                [sb.Cut(c.scan, c.op, float(self.r.grid[self.point.currentIndex()]))]
            )
        )

    def import_cuts(self):
        file, _ = QFileDialog.getOpenFileName(
            self, "Read a Cutflow or Diagnostics recipe", "", "Recipe (*.zip)"
        )
        if not file:
            return
        try:
            p = Path(file)
            with ZipFile(p) as z:
                dg = "diagnostics.json" in z.namelist()
            r = diagnostics_io.reopen(p).r if dg else cutflow_io.reopen(p)
            cuts = [t for t in r.cfg.chains[self.which.currentIndex()] if t.enabled]
            sb.require(
                all(t.field in sb.fields(self.sources()) for t in cuts),
                "This strategy uses observables missing from the samples.",
            )
            self.cuts.setPlainText(sb.criteria(cuts))
        except (ERRORS + (BadZipFile,)) as ex:
            status(self.message, ex, True)

    def commit(self):
        try:
            samples = []
            for n, t, src, v in self.rows:
                sb.require(
                    src.mode != "sum" or v.strip(), n + " needs a cross section in pb."
                )
                norm = (
                    None
                    if src.mode == "pb"
                    else int(v)
                    if src.mode == "average"
                    else float(v)
                )
                samples.append(sb.Sample(n.strip(), t, src, norm))
            cfg = sb.Config(
                float(self.lumi.text()),
                self.obs.currentText(),
                float(self.low.text()),
                float(self.high.text()),
                int(self.bins.text()),
                sb.parse_cuts(self.cuts.toPlainText()),
                self.scan.currentText(),
                self.direction.currentText(),
                float(self.start.text()),
                float(self.stop.text()),
                int(self.steps.text()),
                self.origin,
            )
            self.register(sb.run(samples, cfg), "Study")
        except ERRORS as ex:
            status(self.message, ex, True)

    def register(self, r, label):
        if (
            self.active < len(sb.TITLES)
            or label != "Study"
            or r.cfg.origin != self.r.cfg.origin
        ):
            self.active = self.sample.count()
            self.sample.addItem(f"{label}   ·   {self.active - len(sb.TITLES) + 1}")
        self.present(r)

    def open_zip(self):
        file, _ = QFileDialog.getOpenFileName(
            self, "Open a comparison", "", "Comparison (*.zip)"
        )
        if not file:
            return
        try:
            self.register(io.reopen(Path(file)), Path(file).stem)
        except ERRORS as ex:
            status(self.message, ex, True)

    def view(self):
        return plot.View(
            self.views.checkedId(),
            max(self.focus.currentIndex(), 0),
            (1, 2, 5, 10, 20)[self.mult.currentIndex()],
            self.band.isChecked(),
            self.measure.currentIndex(),
            self.roc.isChecked(),
            self.point.currentIndex(),
            self.counts.isChecked(),
        )

    def key(self):
        v = self.view()
        if v.mode == 4:
            return ("flow", "hist", "scan")[self.dataset.currentIndex()]
        return ("hist", "flow", "scan", "scan")[v.mode]

    def render(self):
        if self.loading:
            return
        r = self.r
        v = self.view()
        m = v.mode
        p = r.signals[v.signal]
        b = r.bkg
        for w, j in (
            (self.mult, 0),
            (self.band, 0),
            (self.counts, 1),
            (self.roc, 2),
            (self.measure, 3),
            (self.dataset, 4),
        ):
            w.setVisible(m == j)
        self.track.setVisible(m in [2, 3])
        self.deck.setCurrentIndex(int(m == 4))
        self.figure.setEnabled(not self.pending and m != 4)
        self.title.setText(
            (*plot.TITLES, "Numerical results")[m] + f"    /    {fmt(r.cfg.lumi)} fb⁻¹"
        )
        ratio, z, za = r.results[p.name, "flow"][-1]
        for card, triple in zip(
            self.cards,
            [
                (
                    "SIGNAL    /    " + p.name,
                    fmt(p.flow.y[-1]),
                    "± " + fmt(p.flow.mc[-1]) + " MC     ·     ε " + fmt_pc(p.eff[-1]),
                ),
                (
                    "TOTAL BACKGROUND",
                    fmt(b.flow.y[-1]),
                    "± " + fmt(b.flow.mc[-1]) + " MC     ·     ε " + fmt_pc(b.eff[-1]),
                ),
                (
                    "ASIMOV Z    /    KNOWN B",
                    fmt(za),
                    "S/B  " + fmt(ratio) + "     ·     S/√B  " + fmt(z),
                ),
            ],
            strict=True,
        ):
            for w, t in zip(card, triple, strict=True):
                w.setText(t)
                w.setToolTip(t)
        self.detail.setText(
            "Selection    /    " + ("    ·    ".join(r.stages[1:]) or "Inclusive")
        )
        if m in [2, 3]:
            i = v.point
            self.tip.setText(
                f"Preview   /   {p.name}    S {fmt(p.scan.y[i])}    B {fmt(b.scan.y[i])}    εS {fmt_pc(p.scan_eff[i])}    1 − εB {fmt_pc(1 - b.scan_eff[i])}    Z {fmt(r.results[p.name, 'scan'][i, 2])}"
            )
        elif m == 0:
            self.tip.setText(
                f"Total B    /    Below range  {fmt(b.hist.y[0])}    ·    Above  {fmt(b.hist.y[-1])}    ·    Overlay ×{v.factor} only    ·    S/B for {p.name}"
            )
        else:
            self.tip.setText(
                f"{p.name}    /    {p.flow.count[-1]:,} records selected    ·    Backgrounds    /    {b.flow.count[-1]:,} records    ·    MC errors from Σw²"
            )
        caution = "Known background only. Check low counts and systematic effects."
        if not math.isfinite(za):
            caution = "Undefined sensitivity. Check signal sign, background and cancellations."
        elif r.signed:
            caution = (
                "Signed weights. Efficiencies can leave [0, 1]. Inspect cancellations."
            )
        elif r.cfg.origin == sb.TITLES[1]:
            caution = "W charge classification only. This is a generator-level integration test."
        self.warn.setText(caution)
        for w in (self.tip, self.detail, self.warn):
            w.setToolTip(w.text())
        self.fit_labels()
        if m == 4:
            self.fill_table()
        else:
            self.timer.start(35)

    def fill_table(self):
        data = csv.reader(
            io.output(self.r, self.key()).decode("utf-8-sig").splitlines()
        )
        head = next(data)
        rows = list(data)
        self.table.clear()
        self.table.setColumnCount(len(head))
        self.table.setRowCount(len(rows))
        self.table.setHorizontalHeaderLabels([k.replace("_", " ") for k in head])
        for i, row in enumerate(rows):
            for j, item in enumerate(row):
                val = (
                    fmt(float(item))
                    if item and j >= 3 and head[j] != "selection"
                    else item
                )
                cell = QTableWidgetItem(val)
                cell.setToolTip(item)
                self.table.setItem(i, j, cell)
        self.table.resizeColumnsToContents()
        self.table.scrollToTop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start(90)

    def fit_labels(self):
        if not self.isVisible():
            return
        for w in [
            self.detail,
            self.tip,
            self.warn,
            *(item for group in self.cards for item in group),
        ]:
            t = w.toolTip()
            if w.width() < 200:
                t = t.replace("     ·     ", "   ").replace("    /    ", " / ")
            w.setText(w.fontMetrics().elidedText(t, Qt.ElideRight, w.width()))

    def redraw(self):
        self.fit_labels()
        if self.loading or self.views.checkedId() == 4:
            return
        self.ax = plot.draw(self.fig, self.r, self.view(), light())
        self.canvas.draw()

    def inspect(self, event):
        v = self.view()
        if v.mode not in (2, 3) or event.inaxes is not self.ax or event.xdata is None:
            return
        r = self.r
        if v.mode == 2 and v.roc:
            dist = (r.signals[v.signal].scan_eff * 100 - event.xdata) ** 2 + (
                (1 - r.bkg.scan_eff) * 100 - event.ydata
            ) ** 2
        else:
            dist = abs(r.grid - event.xdata)
        if np.any(np.isfinite(dist)):
            self.point.setCurrentIndex(int(np.nanargmin(dist)))

    def export(self, what):
        if self.pending:
            return
        ext, options = {
            "csv": ("csv", "Table (*.csv)"),
            "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
            "zip": ("zip", "Study (*.zip)"),
        }[what]
        p, filter_ = QFileDialog.getSaveFileName(
            self, "Export", "Comparison-" + self.key() + "." + ext, options
        )
        if not p:
            return
        try:
            path = Path(p)
            if not path.suffix:
                path = path.with_suffix("." + filter_.split("*.")[-1].strip(")"))
            if what == "csv":
                path.write_bytes(io.output(self.r, self.key()))
            elif what == "zip":
                io.save(path, self.r)
            else:
                plot.save(path, self.r, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
