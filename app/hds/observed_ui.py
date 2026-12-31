# SPDX-License-Identifier: GPL-3.0-only
"""Observed Limits & Blinding dialog, expected bands and model checks."""

from dataclasses import replace
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QMessageBox,
    QProgressDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import limits as lm
from . import observed as ob
from . import observed_io as io
from . import observed_plot as plot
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
        w = Observed(parent, r)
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


class Observed(StudioDialog):
    def __init__(self, parent, r=None):
        super().__init__(parent)
        self.loading = True
        self.pending = False
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Observed Limits & Blinding", (1450, 895))
        top.addStretch()
        self.lee = btn(" Global", "curves", "Scan the full family", "action")
        top.addWidget(self.lee)
        self.lee.clicked.connect(self.send_lee)
        self.load = btn(" Open ZIP", "folder", "Open HDS-33 to HDS-38", "border")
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

        self.unit = pick(("μ", "Input σ [fb]", "Fit selection [fb]"))
        for z in (self.unit, self.dataset):
            z.setMinimumWidth(150)
            h.addWidget(z)
            z.currentIndexChanged.connect(self.render)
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
        s.addWidget(self.workbench.section("Observed search"))
        self.sample = pick(ob.DEMO)
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.summary = free(label("", 12, SUB))
        s.addWidget(self.summary)
        self.panels = QStackedWidget()
        self.panels.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.tabs = tabs(
            self, s, ["Regions", "Data", "Release"], self.panels.setCurrentIndex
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
        l.addWidget(small("ANALYSIS DESIGN"))
        self.focus = pick([])
        l.addWidget(self.focus)
        self.method = pick(lm.MODES)
        self.level = pick(["95%", "90%"])
        strip(l, self.method, self.level)
        l.addWidget(line())
        l.addWidget(small("BIN ASSIGNMENTS    /    IN DISPLAY ORDER"))
        self.roles = field("")
        l.addWidget(self.roles)
        self.assignees = []
        for role in ob.ROLES:
            b = btn("Set " + role, kind="action", size=30)
            b.clicked.connect(lambda _=False, v=role: self.assign(v))
            self.assignees.append(b)
        strip(l, *self.assignees)
        l.addWidget(
            wrap(
                "Select a bin in Regions and assign its role. SR tests the signal. CR constrains the model. Both enter the final fit. VR checks predictions independently."
            )
        )
        self.apply = btn(
            " Apply design", "save", "Update expected sensitivity", "primary"
        )
        self.discard = btn("Discard", kind="border")
        strip(l, self.discard, self.apply)
        self.apply.clicked.connect(self.commit)
        self.discard.clicked.connect(lambda: self.present(self.d))
        self.frozen = wrap("", MINT)
        l.addWidget(self.frozen)
        l.addStretch()
        self.roles.textChanged.connect(self.draft)
        for w in [self.focus, self.method, self.level]:
            w.currentIndexChanged.connect(self.draft)
        l = page()
        l.addWidget(small("HISTOGRAM    /    INTEGER COUNTS"))
        self.template = btn(
            " Download CSV template", "download", "Save empty bin edges", "border"
        )
        l.addWidget(self.template)
        self.template.clicked.connect(lambda: self.export("template"))
        l.addWidget(
            wrap(
                "Use low,high,count or bin,count. Bin IDs start at 1. Enter one row per interval with the same selection and folded tails. Leave SR counts empty to keep them outside HDS."
            )
        )
        self.importer = btn(
            " Load CSV and freeze",
            "folder",
            "Load a new histogram with SR hidden",
            "primary",
        )
        self.importer.clicked.connect(self.import_counts)
        l.addWidget(self.importer)
        l.addWidget(line())
        l.addWidget(small("SYNTHETIC EXERCISE"))
        self.demo = btn(
            " Use simulated counts",
            "bars",
            "Freeze design and preview control regions",
            "action",
        )
        self.demo.clicked.connect(self.exercise)
        l.addWidget(self.demo)
        self.input_note = wrap("", AMBER)
        l.addWidget(self.input_note)
        l.addStretch()
        l = page()
        self.stage_title = small("UNBLIND ALL SIGNAL REGIONS")
        l.addWidget(self.stage_title)
        self.notice = wrap("", AMBER)
        l.addWidget(self.notice)
        self.analyst = field("")
        self.analyst.setPlaceholderText("Analyst ID")
        self.analyst.setMaxLength(48)
        self.reason = pick(ob.REASONS)
        self.reason.setCurrentIndex(-1)
        self.reason.setPlaceholderText("Select review reason")
        self.phrase = field("")
        self.phrase.setPlaceholderText("Type UNBLIND")
        self.consent = QCheckBox("I approve releasing every SR count")
        self.release = btn(
            " Unblind and fit", "curves", "Release SR data in this study", "primary"
        )
        self.release.clicked.connect(self.unblind)
        for w in [self.analyst, self.reason, self.phrase, self.consent, self.release]:
            l.addWidget(w)
        self.results = wrap("", TEXT)
        l.addWidget(self.results)
        self.audit = wrap("", MINT)
        l.addWidget(self.audit)
        l.addStretch()
        self.phase = wrap("", LAV)
        s.addWidget(line())
        s.addWidget(self.phase)
        self.advance = btn(" Next", "right", "Move to the next stage", "action")
        self.advance.clicked.connect(self.next_stage)
        s.addWidget(self.advance)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)

        self.private = None
        if r is None:
            self.select(0)
        else:
            self.register(ob.run(r), "Transferred limits")

    def next_stage(self):
        if self.d.r.state == 2:
            self.views.button(1).click()
        else:
            self.tabs.button(self.d.r.state + 1).click()

    def send_lee(self):
        from .lee_ui import launch

        launch(self, self.message, self.d)

    def register(self, d, title, private=None):
        self.current = self.sample.count()
        self.sample.addItem(title)
        self.present(d, private)

    def select(self, j):
        try:
            if j not in self.pool:
                self.pool[j] = (ob.example(j), None)
            self.current = j
            self.present(*self.pool[j])
        except ERRORS as exc:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, exc, True)

    def present(self, d, private=None):
        self.loading = True
        self.pool[self.current] = (d, private)
        self.d = d
        self.private = private
        self.sample.setCurrentIndex(self.current)
        c = d.c
        r = d.r
        t = d.t
        self.roles.setText(" ".join(r.roles))
        self.focus.clear()
        self.focus.addItems([s.name for s in d.base.d.r.d.r.signals])
        self.focus.setCurrentIndex(c.focus)
        self.method.setCurrentIndex(c.method)
        self.level.setCurrentIndex(int(c.level == 90))
        self.summary.setText(
            f"{t.name}   ·   {t.lumi:g} fb⁻¹   ·   {lm.MODES[c.method]} {c.level}%   ·   {len(t.b)} bins"
        )
        self.phase.setText(
            [
                "01    /    Design ready",
                "02    /    Blinded   ·   SR hidden",
                "03    /    Open   ·   SR visible",
            ][r.state]
        )
        self.advance.setText(
            [" Load counts", " Review release", " Show limits"][r.state]
        )
        self.analyst.clear()
        self.phrase.clear()
        self.consent.setChecked(False)
        self.reason.setCurrentIndex(-1)
        self.notice.setText(
            [
                "Load counts under Data first.",
                "Releasing the SR exposes counts, results and exports. This action is recorded. "
                + (
                    "Select the complete CSV after confirming. Visible bins must match."
                    if private is None
                    else "The full histogram is available in memory."
                ),
                "This study has been opened. Its exports include the released data.",
            ][r.state]
        )
        self.input_note.setText(
            [
                "Import freezes the model and all bin assignments. A blinded ZIP omits SR data and original file names.",
                "Design frozen. Only CR and VR counts are visible. A blinded ZIP omits all SR counts.",
                "The full histogram is now part of the study.",
            ][r.state]
        )
        self.frozen.setText(
            "Choose Data when the roles are final."
            if not r.state
            else "Design frozen. Select a fresh example or open an expected study for a new analysis."
        )
        self.audit.setText(
            ("Frozen    " + r.bound if r.bound else "")
            + (
                chr(10)
                + "Released    "
                + r.opened
                + chr(10)
                + r.analyst
                + "    ·    "
                + r.reason
                if r.opened
                else ""
            )
        )
        self.stage_title.setText(
            "RELEASE RECORD" if r.state == 2 else "UNBLIND ALL SIGNAL REGIONS"
        )
        for w in [self.analyst, self.reason, self.phrase, self.consent, self.release]:
            w.setVisible(r.state != 2)
        self.results.setVisible(r.state == 2)
        self.results.clear()
        self.table.clear()
        self.fig.clear()
        self.canvas.draw()
        self.loading = False
        self.lock(False)
        self.tabs.button(2 if r.state == 2 else r.state).click()
        self.views.button(0).click()
        status(
            self.message,
            (r.source or "Expected model")
            + "    /    "
            + ob.STATES[r.state]
            + "    ·    SR + CR for inference    ·    VR excluded    ·    Local tests only",
        )

    def lock(self, pending):
        self.pending = pending
        self.lee.setEnabled(not pending)
        state = self.d.r.state
        for w in [
            self.sample,
            self.csv,
            self.save,
            self.load,
            self.advance,
            self.template,
        ]:
            w.setEnabled(not pending)
        self.figure.setEnabled(not pending and self.views.checkedId() != 5)
        for w in [self.roles, self.focus, self.method, self.level, *self.assignees]:
            w.setEnabled(state == 0)
        for w in [self.demo, self.importer]:
            w.setEnabled(state == 0 and not pending)
        for w in [self.analyst, self.reason, self.phrase, self.consent, self.release]:
            w.setEnabled(state == 1)
        self.apply.setEnabled(pending)
        self.discard.setEnabled(pending)

    def draft(self):
        if self.loading:
            return
        self.lock(True)
        status(
            self.message,
            "Draft    /    Apply or discard changes before importing data or exporting.",
            True,
        )

    def assign(self, role):
        if self.views.checkedId() != 0:
            self.views.button(0).click()
        roles = self.roles.text().upper().replace(",", " ").split()
        if len(roles) != len(self.d.t.b):
            roles = list(self.d.r.roles)
        roles[self.point.currentIndex()] = role
        self.roles.setText(" ".join(roles))

    def commit(self):
        try:
            c = replace(
                self.d.c,
                focus=self.focus.currentIndex(),
                level=[95, 90][self.level.currentIndex()],
                method=self.method.currentIndex(),
            )
            roles = tuple(self.roles.text().upper().replace(",", " ").split())

            def task():
                base = self.d.base if c == self.d.c else lm.run(self.d.base.d, c)
                return ob.run(base, ob.plan(base, roles))

            d = self.run_task(task)
            self.register(d, f"Design {self.sample.count() + 1}   ·   {d.t.name}")
        except ERRORS as ex:
            status(self.message, ex, True)

    def attach(self, v, source):
        d = ob.attach(self.d, v, source)
        self.register(
            d,
            f"Blinded {self.sample.count() + 1}   ·   {d.t.name}",
            v if None not in v else None,
        )

    def exercise(self):
        try:
            self.attach(ob.demo_counts(self.d.base), ob.SOURCES[1])
        except ERRORS as ex:
            status(self.message, ex, True)

    def read_csv(self):
        f, _ = QFileDialog.getOpenFileName(self, "Histogram counts", "", "CSV (*.csv)")
        if not f:
            return None
        with Path(f).open("rb") as stream:
            return io.parse(self.d, stream.read(1024**2 + 1))

    def import_counts(self):
        try:
            values = self.read_csv()
            if values is not None:
                self.attach(values, ob.SOURCES[0])
        except ERRORS as ex:
            status(self.message, ex, True)

    def unblind(self):
        try:
            analyst = self.analyst.text().strip()
            reason = self.reason.currentText()
            phrase = self.phrase.text()
            if not (
                self.consent.isChecked()
                and analyst
                and self.reason.currentIndex() >= 0
                and phrase == "UNBLIND"
            ):
                raise ValueError(
                    "Provide analyst ID, reason, UNBLIND and explicit approval."
                )
            values = self.private if self.private is not None else self.read_csv()
            if values is None:
                return
            d = self.run_task(
                lambda: ob.unblind(self.d, values, analyst, reason, phrase)
            )
            self.sample.setItemText(
                self.current, f"Open {self.current + 1}   ·   {d.t.name}"
            )
            self.present(d)
        except ERRORS as ex:
            status(self.message, ex, True)

    def run_task(self, task):
        wait = QProgressDialog("Profiling signal hypotheses…", "", 0, 0, self)
        wait.setCancelButton(None)
        wait.setWindowTitle("Observed analysis")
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

    def change_view(self):
        self.loading = True
        d = self.d
        m = self.views.checkedId()
        self.point.clear()
        if m == 0:
            self.point.addItems(
                [
                    f"{x[3]}    /    Bin {x[0]}    ·    {x[1]:.5g} – {x[2]:.5g}"
                    for x in d.bins
                ]
            )
            self.point.setCurrentIndex(int(np.argmax(d.t.s)))
        if m == 1:
            self.point.addItems(
                [
                    f"{p.t.name}    /    {x:g} " + ("GeV" if d.c.axis else "fb⁻¹")
                    for x, p in d.scan
                ]
            )
            self.point.setCurrentIndex(d.selected)
        if m in (2, 3):
            self.point.addItems([f"Test μ    /    {x[0]:.6g}" for x in d.tests])
            self.point.setCurrentIndex(
                min(
                    range(len(d.tests)),
                    key=lambda i: abs(d.tests[i][0] - (d.main.upper or d.main.med)),
                )
            )
        self.loading = False
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(), self.point.currentIndex(), self.unit.currentIndex()
        )

    def render(self):
        if self.loading:
            return
        d = self.d
        r = d.r
        v = self.view()
        m = v.mode
        j = v.active
        p = d.scan[j][1] if m == 1 else d.main
        if r.state == 2:
            fitbins = sum(d.mask)
            lines = [
                f"{p.t.name}    /    {fitbins} fitted bins",
                f"Null deviance     {p.null.z**2:.5g}",
                f"Best deviance    {p.best.z**2:.5g}",
                f"q₀    {p.q0:.5g}    ·    p₀    {p.p0:.5g}",
                "",
                f"Expected limit    {p.med:.5g}",
                f"Observed limit    {p.upper:.5g}"
                if p.upper is not None
                else "Observed limit    —",
                "",
                "Scan points share data. Significances are local."
                if d.c.axis
                else "Control and signal bins share the same signal strength.",
            ]
            self.results.setText(chr(10).join(lines) + chr(10))
        self.track.setVisible(m < 4)
        self.unit.setVisible(m in (1, 2, 3))
        self.dataset.setVisible(m == 5)
        self.deck.setCurrentIndex(int(m == 5))
        self.figure.setEnabled(not self.pending and m != 5)

        def num(x):
            return "—" if x is None else f"{x:.5g}"

        title = (
            [
                "Region map",
                "Upper limits",
                "Profile likelihood",
                "Confidence curves",
                "Nuisance shifts",
                "Study tables",
            ][m]
            + "    /    "
            + p.t.name
            + "    ·    "
            + ob.STATES[r.state]
        )
        self.title.setText(title)
        self.title.setToolTip(title)
        values = [
            ("EXPECTED μ", num(p.med), f"{lm.MODES[d.c.method]}   ·   {d.c.level}%")
        ]
        if r.state == 2:
            values.extend(
                [
                    (
                        "OBSERVED μ",
                        num(p.upper),
                        num(lm.units(p.upper, p.t.input_fb)) + " fb input",
                    ),
                    ("BEST FIT   /   μ̂", num(p.mu), "Physical μ ≥ 0"),
                    ("LOCAL Z", num(p.z) + "σ", "p₀    " + num(p.p0)),
                ]
            )
        else:
            for card_title, role in [
                ("SIGNAL", "SR"),
                ("CONTROL", "CR"),
                ("VALIDATION", "VR"),
            ]:
                n = r.roles.count(role)
                values.append(
                    (
                        card_title,
                        str(n) + " bins",
                        (
                            "Hidden"
                            if role == "SR"
                            else str(
                                sum(
                                    x
                                    for x, k in zip(r.values, r.roles, strict=True)
                                    if k == role
                                )
                            )
                            + " events"
                        )
                        if r.state
                        else "Design",
                    )
                )
        for group, items in zip(self.cards, values, strict=True):
            for w, text in zip(group, items, strict=True):
                w.setText(text)
                w.setToolTip(text)
        detail = "    ·    ".join(f"{k}   {r.roles.count(k)}" for k in ob.ROLES)
        tip = f"Fit selection    /    {p.coeff[2]:.5g} fb    ·    {p.t.lumi:g} fb⁻¹    ·    {lm.MODES[d.c.method]} {d.c.level}%"
        warn = [
            "Choose regions before loading any counts. All data bins are empty.",
            "SR blinded    ·    No observed limits or local tests    ·    Exports omit hidden counts.",
            "Released    ·    Local significance only. No correction for a mass scan.",
        ][r.state]
        if m == 0:
            x = d.bins[j]
            detail = (
                f"{x[3]}    /    Bin {j + 1}    ·    B {num(x[4])}    ·    S {num(x[5])}    ·    Count "
                + ("Hidden" if r.state == 1 and x[3] == "SR" else num(x[6]))
            )
            tip = f"Residual (n − B) / √B    {num(x[7])}    ·    Control fit    {num(x[8])}    ·    Best fit    {num(x[10])}"
        if m == 1:
            detail = (
                "−2σ     −1σ     Median     +1σ     +2σ    /    "
                + "    ·    ".join(num(lm.units(x, p.coeff[v.unit])) for x in p.bands)
            )
            if r.state == 2:
                tip = (
                    "Observed    /    "
                    + num(lm.units(p.upper, p.coeff[v.unit]))
                    + "    ·    "
                    + self.unit.currentText()
                    + "    ·    Local p₀   "
                    + num(p.p0)
                )
        if m in (2, 3):
            x = d.tests[j]
            detail = f"μ {num(x[0])}    /    −2 Δ ln L {num(x[4])}    ·    q̃μ {num(x[5])}    ·    Asimov qμ {num(x[1])}"
            tip = f"CLs    /    Expected {num(x[2])}    ·    Observed {num(x[6])}    /    CLs+b    /    Expected {num(x[3])}    ·    Observed {num(x[7])}"
        if m == 4:
            tip = "Control fit uses CR only at μ = 0. Null and best fits include SR and CR after release."
        if r.source == ob.SOURCES[1]:
            warn = "Synthetic exercise    ·    " + warn
        if r.state == 2 and p.upper is None:
            warn = "No upper crossing resolved up to μ = 10⁴."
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
            i = round(event.xdata) - 1
        elif m == 1:
            i = int(np.argmin(abs(np.array([p[0] for p in self.d.scan]) - event.xdata)))
        elif m in (2, 3):
            i = int(
                np.argmin(
                    abs(
                        np.array([p[0] for p in self.d.tests])
                        * self.d.main.coeff[self.unit.currentIndex()]
                        - event.xdata
                    )
                )
            )
        else:
            return
        if 0 <= i < self.point.count():
            self.point.setCurrentIndex(i)

    def open_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Open HDS-33 to HDS-38", "", "Study (*.zip)"
        )
        if not f:
            return
        try:
            try:
                d = self.run_task(lambda: io.reopen(Path(f)))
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
                d = self.run_task(lambda: io.reopen(Path(f), True))
            private = None
            if d.r.state == 1 and d.r.source == ob.SOURCES[1]:
                candidate = ob.demo_counts(d.base)
                if all(
                    x is None or x == y
                    for x, y in zip(d.r.values, candidate, strict=True)
                ):
                    private = candidate
            self.register(
                d,
                f"{ob.STATES[d.r.state]} {self.sample.count() + 1}   ·   {d.t.name}",
                private,
            )
        except ERRORS as ex:
            status(self.message, ex, True)

    def export(self, what):
        if self.pending:
            return
        ext, filters = {
            "template": ("csv", "Table (*.csv)"),
            "csv": ("csv", "Table (*.csv)"),
            "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
            "zip": ("zip", "Study (*.zip)"),
        }[what]
        p, choice = QFileDialog.getSaveFileName(
            self,
            "Export",
            "Observed-"
            + ob.STATES[self.d.r.state]
            + "-"
            + ("template" if what == "template" else self.key())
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
                        self.key(),
                    )
                )
            elif what == "template":
                path.write_bytes(io.template(self.d))
            elif what == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
