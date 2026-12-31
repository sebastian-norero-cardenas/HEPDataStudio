# SPDX-License-Identifier: GPL-3.0-only
"""Interactive likelihood workspace. Heavy numerical work stays off the Qt thread."""

from copy import copy

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from . import profile as engine
from .center import Mark, Title, ViewTab
from .center import panel as metric_panel
from .data import number
from .inspector import Inspector
from .profile_plot import DARK, draw
from .studio_ui import combo, field, flexible, hint, row
from .style import LAV, MINT, MUTE, SUB, TEXT, btn, icon, label, line, stack, symbol

GOLD = "#ffbd77"
ICE = "#86ceff"
PINK = "#ff96aa"


def signature(s):
    return (id(s), s.src.digest, s.src.formulas, tuple(s.cuts), s.fit)


class Job(QThread):
    progress = Signal(float, str)

    def __init__(self, s, cfg):
        super().__init__()
        self.cfg = cfg
        self.key = signature(s)
        self.study = copy(s)
        self.study.src = copy(s.src)
        self.study.cuts = list(s.cuts)
        self.result = self.error = None

    def run(self):
        try:
            self.result = engine.analyse(
                self.study, self.cfg, self.progress.emit, self.isInterruptionRequested
            )
        except engine.Cancelled:
            self.error = "Calculation cancelled."
        except Exception as exc:  # noqa: BLE001 - report worker failures in Qt
            self.error = str(exc)[:240]


class Grid(QTableWidget):
    def __init__(self):
        super().__init__()
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.horizontalHeader().setMinimumSectionSize(90)
        self.horizontalHeader().setFixedHeight(27)
        self.verticalHeader().setMinimumSectionSize(19)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.ContiguousSelection)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setStyleSheet(
            "QTableWidget{font-size:12px} QHeaderView::section{padding:0 2px;font-size:11px} QTableWidget::item{padding:1px 3px;border-bottom:1px solid #202738}"
        )

    def show_data(self, headers, data):
        self.clear()
        self.setColumnCount(len(headers))
        self.setRowCount(len(data))
        self.setHorizontalHeaderLabels(headers)
        for i, rec in enumerate(data):
            for j, v in enumerate(rec):
                cell = QTableWidgetItem(str(v))
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setToolTip(str(v))
                cell.setForeground(
                    QColor(
                        GOLD
                        if "*" in str(v) or "†" in str(v)
                        else (MINT, LAV, GOLD)[i % 3]
                        if not j
                        else TEXT
                    )
                )
                self.setItem(i, j, cell)
        self.tune()

    def tune(self):
        self.verticalHeader().setDefaultSectionSize(
            min(33, max(20, (self.height() - 29) // max(1, self.rowCount())))
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.tune()

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy):
            cells = {}
            for x in self.selectedItems():
                cells.setdefault(x.row(), {})[x.column()] = x.text()
            QGuiApplication.clipboard().setText(
                "\n".join(
                    "\t".join(row[j] for j in sorted(row))
                    for _, row in sorted(cells.items())
                )
            )
            return
        super().keyPressEvent(e)


class Canvas(StudioCanvas):
    hover = Signal(str)

    def __init__(self):
        super().__init__(Figure(facecolor=DARK, dpi=100))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumSize(100, 100)
        self.active = None
        self.mpl_connect("motion_notify_event", self.inspect)
        self.mpl_connect("figure_leave_event", lambda _: self.hover.emit(""))

    def inspect(self, event):
        if not self.active or event.inaxes is not self.ax or event.xdata is None:
            self.hover.emit("")
            return
        x, y = self.active.scans
        a = int(np.argmin(abs(x.values - event.xdata)))
        b = int(np.argmin(abs(y.values - event.ydata)))
        p = self.active.cfg
        self.hover.emit(
            f"Nearest fit     ·     {p.x} = {x.values[a]:.6g}      {p.y} = {y.values[b]:.6g}      q = {self.active.grid[b, a]:.5g}   "
            + (
                "   ·   Bound: " + ", ".join(self.active.grid_bounds[b, a])
                if self.active.grid_bounds[b, a]
                else ""
            )
        )

    def note(self, title, detail):
        self.result = None
        self.active = None
        self.figure.clear()
        for y, n, t, c in [(0.55, 13, title, TEXT), (0.44, 9, detail, SUB)]:
            self.figure.text(
                0.5,
                y,
                t,
                ha="center",
                va="center",
                color=c,
                fontsize=n,
                wrap=True,
                parse_math=False,
            )
        self.draw_idle()

    def display(self, r, mode):
        self.result = r
        self.mode = mode
        self.ax = draw(self.figure, r, mode)
        self.active = r if mode == "profiles" else None
        self.draw_idle()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "result", None):
            self.display(self.result, self.mode)


class Inference(QWidget):
    message = Signal(str)
    stats = Signal()
    changed_source = Signal(int)

    def __init__(self, menu):
        super().__init__()
        self.s = self.key = self.r = self.job = None
        self.dirty = self.quiet = True
        self.immersive = False
        self.mode = "profiles"
        self.caption_text = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        main, self.body = stack(True, (16, 14, 16, 0), 11)
        root.addWidget(main, 1)
        box, h = stack(False, 0, 8)
        h.addWidget(Mark(12))
        h.addWidget(Title("Inference"))
        self.subtitle = flexible(label("", 13, SUB))
        self.subtitle.setTextFormat(Qt.PlainText)
        h.addWidget(self.subtitle, 1)
        self.fit_btn = btn(
            " Statistics",
            "statistics",
            "Return to the input fit  ·  Ctrl+Shift+T",
            "action",
            31,
            16,
            LAV,
        )
        self.fit_btn.clicked.connect(self.stats.emit)
        self.big = btn("", "expand", "Focus on figure  ·  F11", size=30)
        self.big.clicked.connect(self.focus_mode)
        self.publish = btn(
            " Plot Studio",
            "studio",
            "Design likelihood contours and profiles    ·    Ctrl+0",
            "action",
            31,
            16,
            GOLD,
        )
        h.addWidget(self.publish)
        h.addWidget(self.fit_btn)
        h.addWidget(self.big)
        self.body.addWidget(box)
        self.metrics, h = stack(False, 0, 7)
        self.numbers = []
        for k, tint in enumerate([ICE, MINT, LAV, GOLD]):
            panel, v = metric_panel(tint, True, (10, 4, 6, 4), 3)
            title, l = stack(False, 0, 5)
            l.addWidget(symbol(["data", "target", "adjust", "axes"][k], tint, 15))
            caption = flexible(label("", 10, SUB, True, 0.85))
            l.addWidget(caption, 1)
            v.addWidget(title)
            value = flexible(label("—", 20, tint, True, -0.5))
            v.addWidget(value)
            self.numbers.append((caption, value))
            h.addWidget(panel, 1)
        self.body.addWidget(self.metrics)
        card, v = stack(True, (4, 9, 4, 5), 0, "card")
        box, h = stack(False, (8, 0, 8, 0), 6)
        self.tabs = {}
        for key, title in (
            ("profiles", "Profiles"),
            ("hypotheses", "Hypotheses"),
            ("toys", "Toys"),
        ):
            t = ViewTab(
                title,
                12,
                hint={
                    "profiles": "Profile scans and confidence contours",
                    "hypotheses": "Refit with zero signal",
                    "toys": "Bias and coverage of pseudoexperiments",
                }[key],
                size=29,
            )
            t.setCheckable(True)
            t.clicked[bool].connect(lambda _, k=key: self.show_result(k))
            self.tabs[key] = t
            h.addWidget(t)
        self.figure_note = flexible(label("", 11, SUB))
        self.figure_note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.figure_note, 1)
        v.addWidget(box)
        self.canvas = Canvas()
        v.addWidget(self.canvas, 1)
        v.addWidget(self.canvas.bar)
        self.caption = flexible(label("", 11, SUB))
        self.caption.setContentsMargins(13, 0, 10, 0)
        self.caption.setFixedHeight(21)
        self.canvas.hover.connect(
            lambda t: self.caption.setText(t or self.caption_text)
        )
        v.addWidget(self.caption)
        self.body.addWidget(card, 1)
        self.bottom, v = stack(True, (12, 10, 12, 8), 6, "card")
        box, h = stack(False, 0, 5)
        self.table_label = label("", 13, TEXT, True)
        h.addWidget(self.table_label)
        self.table_note = flexible(label("", 11, SUB))
        self.table_note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.table_note, 1)
        v.addWidget(box)
        self.grid = Grid()
        v.addWidget(self.grid, 1)
        self.body.addWidget(self.bottom)
        self.controls(root, menu)
        self.quiet = False

    def controls(self, root, menu):
        self.side = Inspector(12, (14, 13, 14, 10), 10)
        l = self.side.form
        self.side.set_panel_width(317)
        root.addWidget(self.side)
        box, h = stack(False, 0, 4)
        h.addWidget(label("INFERENCE", 11, MUTE, True, 1.25))
        h.addStretch()
        self.examples = btn(
            " Examples", "library", "Open an example", size=28, isize=15
        )
        from .discovery import bind_examples
        bind_examples(self.examples, menu)
        self.open = btn("", "folder", "Open a project   ·   Ctrl+Shift+O", size=28)
        self.save = btn(
            "", "save", "Save recipe with original events   ·   Ctrl+S", size=28
        )
        for b in [self.examples, self.open, self.save]:
            h.addWidget(b)
        l.addWidget(box)
        self.sources = combo(())
        self.sources.currentIndexChanged.connect(
            lambda i: self.changed_source.emit(i) if not self.quiet and i >= 0 else None
        )
        l.addWidget(self.sources)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.fields, v = stack(True, (1, 1, 4, 4), 9)
        scroll.setWidget(self.fields)
        l.addWidget(scroll, 1)

        def section(title, pic, tint):
            block, h = stack(False, 0, 6)
            h.addWidget(symbol(pic, tint, 17))
            h.addWidget(label(title, 14, TEXT, True, -0.2))
            h.addStretch()
            v.addWidget(block)

        section("Profile likelihood", "profile", ICE)
        self.model = label("", 13, LAV, True)
        self.model.setWordWrap(True)
        v.addWidget(self.model)
        self.x, self.y = combo(()), combo(())
        row(v, "X", self.x)
        row(v, "Y", self.y)
        self.mesh = combo([f"{n} × {n}" for n in (15, 21, 31, 41, 61)])
        self.span = combo([f"± {n} SE" for n in (2, 3, 4, 5, 6)])
        row(v, "Grid", self.mesh, self.span)
        hint(
            v,
            "Span uses local standard errors. All other free parameters are refitted.",
        )
        v.addWidget(line())
        section("Systematics", "adjust", LAV)
        self.aux = combo(())
        row(v, "Aux.", self.aux)
        self.centre, self.error = field("Estimate"), field("Error")
        self.constraint = row(v, "Value", self.centre, self.error)
        hint(v, "Optional independent Gaussian measurement of a free parameter.")
        v.addWidget(line())
        section("Pseudoexperiments", "matrix", MINT)
        self.toys, self.seed = field("0–10000"), field("Seed")
        row(v, "Trials", self.toys)
        row(v, "Seed", self.seed)
        hint(
            v, "Generate Poisson counts from the fitted model. Use 0 to skip the study."
        )
        v.addStretch()
        l.addWidget(line())
        self.feedback = label("", 12, SUB)
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.PlainText)
        l.addWidget(self.feedback)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.setStyleSheet(
            "QProgressBar{background:#293042;border:0;border-radius:2px} QProgressBar::chunk{background:#5fdcca;border-radius:2px}"
        )
        l.addWidget(self.progress)
        self.reset = btn(" Reset", "reset", "Restore the last result", "border", 36, 16)
        self.run = btn(
            " Run scan",
            "profile",
            "Calculate profiles and simulations",
            "primary",
            36,
            17,
        )
        self.reset.clicked.connect(self.undo)
        self.run.clicked.connect(self.submit)
        row(l, "", self.reset, self.run)
        for w in (self.x, self.y, self.mesh, self.span, self.aux):
            w.currentIndexChanged.connect(self.edited)
        for w in (self.centre, self.error, self.toys, self.seed):
            w.textChanged.connect(self.edited)

    def sync(self, cfg):
        self.quiet = True
        self.x.setCurrentText(cfg.x)
        self.y.setCurrentText(cfg.y)
        self.mesh.setCurrentText(f"{cfg.grid} × {cfg.grid}")
        self.span.setCurrentText(f"± {cfg.span:g} SE")
        self.aux.setCurrentText(cfg.auxiliary or "None")
        self.centre.setText(str(cfg.centre) if cfg.centre is not None else "")
        self.error.setText(str(cfg.error) if cfg.error is not None else "")
        self.constraint.setEnabled(cfg.auxiliary is not None)
        self.toys.setText(str(cfg.toys))
        self.seed.setText(str(cfg.seed))
        self.quiet = False

    def collect(self):
        aux = self.aux.currentText() if self.aux.currentIndex() > 0 else None
        if (
            not self.toys.text().strip().isdecimal()
            or not self.seed.text().strip().isdecimal()
        ):
            raise ValueError("Enter integer values for trials and seed.")
        return engine.Plan(
            self.x.currentText(),
            self.y.currentText(),
            int(self.mesh.currentText().split()[0]),
            float(self.span.currentText().split()[1]),
            int(self.toys.text()),
            int(self.seed.text()),
            aux,
            number(self.centre.text()) if aux else None,
            number(self.error.text()) if aux else None,
        ).check(self.s.fit)

    def tell(self, t, tint=SUB):
        self.feedback.setText(t)
        self.feedback.setStyleSheet(f"color:{tint}")
        self.feedback.setToolTip(t)

    def controls_state(self):
        busy = self.job is not None
        available = self.x.count() > 0
        self.run.setText(" Cancel" if busy else " Run scan")
        self.fields.setEnabled(available and not busy)
        self.run.setEnabled(available)
        self.reset.setEnabled(available and self.dirty and not busy)
        self.publish.setEnabled(not busy and not self.dirty and self.r is not None)
        self.save.setEnabled(not busy and not self.dirty and self.r is not None)
        for k, b in self.tabs.items():
            b.setEnabled(
                self.r is not None
                and (
                    k == "profiles"
                    or (k == "hypotheses" and self.r.null is not None)
                    or (k == "toys" and engine.summarize(self.r)["valid"] > 0)
                )
            )

    def show_study(self, s, names, index):
        self.stop()
        self.s = s
        self.quiet = True
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(index)
        self.subtitle.setText("  /  " + names[index])
        self.model.setText(s.fit.model if s.fit else "No applied fit")
        self.dirty = True
        error = None
        try:
            choices = engine.free_names(s.fit)
        except ValueError as exc:
            choices = ()
            error = str(exc)
        for w in (self.x, self.y, self.aux):
            w.clear()
            if w is self.aux:
                w.addItem("None")
            w.addItems(choices)
        self.quiet = False
        if self.key != signature(s) or not choices:
            self.r = self.key = None
            self.mode = "profiles"
            self.grid.show_data([], [])
            self.table_label.setText("Profile intervals")
            self.figure_note.clear()
            self.table_note.clear()
            self.caption_text = ""
            self.caption.clear()
            for head, value in self.numbers:
                head.setText(" ")
                value.setText("—")
            for b in self.tabs.values():
                b.setChecked(False)
        if not choices:
            self.canvas.note("Start in Statistics", error)
            self.tell(error, GOLD)
            self.progress.setValue(0)
            self.controls_state()
            return
        try:
            plan = (
                s.profile.check(s.fit)
                if s.profile is not None
                else engine.default(s.fit)
            )
        except ValueError:
            plan = engine.default(s.fit)
        self.sync(plan)
        if 12 in s.pending_edits:
            from .result_context import restore_fields

            restore_fields(self, s.pending_edits[12])
            self.edited()
            return
        if self.r is not None and self.r.cfg == plan:
            self.restore()
        else:
            self.submit()

    def edited(self, *_):
        if self.quiet:
            return
        self.constraint.setEnabled(self.aux.currentIndex() > 0)
        try:
            self.dirty = self.r is None or self.collect() != self.r.cfg
        except ValueError:
            self.dirty = True
        self.controls_state()
        if self.dirty:
            from .result_context import draft_fields

            self.s.pending_edits[12] = draft_fields(
                self, "x y mesh span aux centre error toys seed"
            )
            self.tell("Settings changed. Run the scan to apply them.", GOLD)
            self.figure_note.setText("Last completed scan" if self.r else "Pending")
        else:
            self.restore()

    def same_inputs(self):
        return signature(self.s) == (self.job.key if self.job else self.key)

    def ready(self):
        if (
            self.job is None
            and not self.dirty
            and self.r is not None
            and self.key == signature(self.s)
        ):
            return True
        self.message.emit("Complete a scan with the current settings first.")
        return False

    def submit(self):
        if self.job is not None:
            self.job.requestInterruption()
            self.run.setEnabled(False)
            self.tell("Cancelling…", GOLD)
            return
        try:
            cfg = self.collect()
        except ValueError as exc:
            self.tell(str(exc), GOLD)
            return
        self.job = Job(self.s, cfg)
        self.dirty = True
        self.progress.setValue(0)
        self.controls_state()
        self.tell("Preparing likelihood…")
        if self.r is None:
            self.canvas.note(
                "Computing profiles",
                "The full result appears when all fits are complete.",
            )
        self.figure_note.setText("Last completed scan" if self.r else "Calculating…")
        self.job.progress.connect(self.on_progress)
        self.job.finished.connect(self.finish)
        self.job.start()

    def on_progress(self, fraction, t):
        if self.job is not None and self.sender() is self.job:
            self.tell(t, MINT)
            self.progress.setValue(round(100 * fraction))

    def stop(self):
        if self.job is not None:
            job, self.job = self.job, None
            job.requestInterruption()
            job.wait()
            job.deleteLater()

    def finish(self):
        job = self.sender()
        if self.job is None or job is not self.job:
            return
        self.job = None
        job.wait()
        job.deleteLater()
        if job.key != signature(self.s):
            self.tell("Input changed. Run the scan again.", GOLD)
            self.controls_state()
            return
        if job.error is not None or job.result is None:
            self.progress.setValue(0)
            self.tell(job.error or "No result.", GOLD)
            if self.r is None:
                self.canvas.note(
                    "No result", "Review the settings and run the scan again."
                )
                self.figure_note.clear()
            self.controls_state()
            return
        self.r, self.key, self.s.profile = job.result, job.key, job.cfg
        self.restore()
        self.message.emit(
            f"Inference   ·   {job.cfg.grid**2:,} joint fits   ·   {len(self.r.trials):,} pseudoexperiments"
        )

    def undo(self):
        self.s.pending_edits.pop(12, None)
        if self.r is None or self.key != signature(self.s):
            self.sync(engine.default(self.s.fit))
            self.submit()
        else:
            self.sync(self.r.cfg)
            self.restore()

    def restore(self):
        self.s.pending_edits.pop(12, None)
        self.dirty = False
        self.progress.setValue(100)
        self.controls_state()
        if not self.tabs[self.mode].isEnabled():
            self.mode = "profiles"
        self.show_result(self.mode)
        pb = self.r.problem
        dof = len(pb.n) - pb.base.nfree + int(pb.aux is not None)
        from scipy.special import chdtrc

        p = chdtrc(dof, self.r.best.score) if dof > 0 else None
        stats = engine.summarize(self.r)
        if stats["failed"]:
            self.tell(
                f"{stats['failed']} failed trials excluded. Inspect trials.csv.", GOLD
            )
        elif p is not None and p < 0.01:
            self.tell(
                f"Weak fit  ·  D = {self.r.best.score:.2f} for {dof} dof.\nCheck the model in Statistics.",
                GOLD,
            )
        else:
            self.tell(
                "Scan complete. Levels use the asymptotic χ² approximation.", MINT
            )

    def show_result(self, mode):
        r = self.r
        if r is None or not self.tabs[mode].isEnabled():
            return
        self.mode = mode
        for k, b in self.tabs.items():
            b.setChecked(k == mode)
        pb = r.problem
        x, y = r.cfg.x, r.cfg.y
        i, j = pb.indices
        aux = (
            f"{r.cfg.auxiliary} = {r.cfg.centre:g} ± {r.cfg.error:g}"
            if r.cfg.auxiliary
            else "No auxiliary"
        )
        note = f"{r.cfg.grid} × {r.cfg.grid}    ·    {aux}"
        if mode == "profiles":

            def best_label(key):
                unit = (
                    "  [GeV]"
                    if pb.base.spec.x.endswith("_GeV") and key in ("μ", "Γ", "γ", "σ")
                    else ""
                )
                return f"BEST FIT   {key}{unit}"

            info = [
                ("FITTED EVENTS", f"{int(pb.n.sum()):,}"),
                (best_label(x), f"{r.best.p[i]:.6g}"),
                (best_label(y), f"{r.best.p[j]:.6g}"),
                ("LOCAL  ρ", f"{r.rho:+.4f}"),
            ]
            title = "Profile intervals"
            headers = [
                "Nominal",
                x + " lower",
                x + " upper",
                y + " lower",
                y + " upper",
            ]
            rows = []
            tags = set()
            for a, cl in enumerate(engine.LEVELS):
                record = [f"{cl:.0%}"]
                for scan in r.scans:
                    for value, status in scan.intervals[a]:
                        symbol = {"crossing": "", "bound": " *", "scan limit": " †"}[
                            status
                        ]
                        if symbol:
                            tags.add(
                                symbol
                                + (
                                    "  Model bound"
                                    if symbol == " *"
                                    else "  Scan limit"
                                )
                            )
                        record.append(f"{value:.6g}" + symbol)
                rows.append(record)
            detail = "     ".join(sorted(tags)) or "1D   ·   Nearest crossings"
            caption = "Solid contours use the joint likelihood. The dashed ellipse is the local 68% estimate."
        elif mode == "hypotheses":
            info = [
                ("BINS", str(len(pb.n))),
                ("D   S + B", f"{r.best.score:,.3f}"),
                ("D   B ONLY", f"{r.null.score:,.3f}"),
                ("ΔD", f"{r.q0:,.3f}"),
            ]
            title = "Hypothesis comparison"
            headers = ["Model", "Predicted", "B", "k", "Deviance"]
            rows = []
            for name, fit in (("S + B", r.best), ("B only", r.null)):
                rows.append(
                    [
                        name,
                        f"{pb.predict(fit.p).sum():,.2f}",
                        *(
                            f"{fit.p[pb.names.index(t)]:.6g}" if t in pb.names else "—"
                            for t in ("B", "k")
                        ),
                        f"{fit.score:,.4f}",
                    ]
                )
            detail = "Same bins and bounds"
            caption = "ΔD compares the two optimized models. Signal shape parameters are undefined at zero signal."
            note = "Background refitted    ·    " + aux
        else:
            stats = engine.summarize(r)
            info = [
                ("VALID TRIALS", f"{stats['valid']:,}"),
                ("FAILED", str(stats["failed"])),
                ("BIAS   " + x, f"{stats['x']['bias']:+.5g}"),
                ("BIAS   " + y, f"{stats['y']['bias']:+.5g}"),
            ]
            title = "Empirical coverage"
            headers = ["Nominal", x, "95% Wilson", x + " × " + y, "95% Wilson"]
            rows = []
            for a, b in zip(stats["q_x"], stats["q_xy"], strict=True):
                rows.append(
                    [
                        f"{a['target']:.0%}",
                        *[
                            v
                            for c in (a, b)
                            for v in (
                                f"{c['coverage']:.1%}",
                                f"{100 * c['low']:.1f} – {100 * c['high']:.1f}%",
                            )
                        ],
                    ]
                )
            detail = f"{stats['boundary']} fits at bounds"
            caption = "Coverage at the fitted generating point. The intervals show Monte Carlo uncertainty."
            note = f"Seed {r.cfg.seed}    ·    {aux}"
        for (t, v), (head, val) in zip(self.numbers, info, strict=True):
            t.setText(head)
            v.setText(val)
            v.setToolTip(val)
        self.table_label.setText(title)
        self.table_note.setText(detail)
        self.figure_note.setText(note if not self.dirty else "Last completed scan")
        self.caption_text = caption
        self.caption.setText(caption)
        self.caption.setToolTip(caption)
        self.grid.show_data(headers, rows)
        self.canvas.display(r, mode)

    def focus_mode(self):
        self.immersive = not self.immersive
        for w in [self.side, self.metrics, self.bottom]:
            w.setVisible(not self.immersive)
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        short = self.height() < 700
        self.body.setSpacing(6 if short else 11)
        m = 8 if short else 16
        self.body.setContentsMargins(m, m, m, 0)
        self.side.set_panel_width(276 if self.width() < 1010 else 317)
        self.bottom.setFixedHeight(132 if short else 167)
        self.metrics.setFixedHeight(65 if short else 76)
