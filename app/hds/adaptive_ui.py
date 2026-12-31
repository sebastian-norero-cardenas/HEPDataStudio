# SPDX-License-Identifier: GPL-3.0-only
"""Desktop interaction for planning a batch without running an external engine."""

from dataclasses import replace
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QSlider,
    QWidget,
)

from . import adaptive_io as files
from .adaptive import (
    ALL,
    MESHES,
    NOM,
    STRATEGIES,
    VIEWS,
    Design,
    Recipe,
    initial,
    linked,
)
from .adaptive_plot import COLORS, draw
from .center import Mark, Title, ViewTab
from .center import panel as metric_panel
from .constraint_ui import combo, free, small, wrap
from .data import number
from .inspector import Chapter, Inspector
from .robust_ui import set_items
from .robustness import Evaluation, default
from .style import MINT, SUB, TEXT, btn, font, label, line, stack, symbol


class Adaptive(QWidget):
    message = Signal(str)
    create = Signal(object)
    locate = Signal(int)

    def __init__(self, examples):
        super().__init__()
        self.s = self.a = self.halo = None
        self.busy = self.immersive = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        body, b = stack(True, (17, 14, 17, 12), 10)
        layout.addWidget(body, 1)
        top, t = stack(False, 0, 8)
        t.addWidget(Mark(15))
        t.addWidget(Title("Adaptive scan"))
        self.kind = free(label("", 12, SUB))
        t.addWidget(self.kind, 1)
        self.sources = combo()
        self.sources.setMaximumWidth(246)
        t.addWidget(self.sources, 2)
        self.big = btn("", "expand", "Focus plot   ·   F11")
        self.big.clicked.connect(self.focus_mode)
        t.addWidget(self.big)
        b.addWidget(top)
        self.metrics, m = stack(False, 0, 8)
        self.cards = []
        for title, color in zip(
            ("SAMPLES", "BRACKETS", "TO REFINE", "TO EXPLORE"),
            (MINT, COLORS[1], COLORS[4], COLORS[5]),
        ):
            card, l = metric_panel(color, True, (11, 8, 10, 7), 3)
            l.addWidget(free(label(title, 10, color, True, 0.7)))
            row, r = stack(False, 0, 5)
            val = free(label("", 23, color, True))
            note = label("", 11, SUB)
            r.addWidget(val, 1)
            r.addWidget(note)
            l.addWidget(row)
            m.addWidget(card, 1)
            self.cards.append((val, note))
        b.addWidget(self.metrics)
        pane, g = stack(True, (11, 10, 11, 8), 3, "card")
        b.addWidget(pane, 1)
        row, r = stack(False, 0, 4)
        self.pages = QButtonGroup(self)
        for i, v in enumerate(VIEWS):
            button = ViewTab(v, 15, size=29)
            button.setCheckable(True)
            self.pages.addButton(button, i)
            r.addWidget(button)
        self.pages.idClicked.connect(lambda i: self.switch(VIEWS[i]))
        self.info = free(label("", 11, SUB))
        self.info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        r.addWidget(self.info, 1)
        g.addWidget(row)
        self.fig = Figure(facecolor="#111520")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.pick)
        g.addWidget(self.canvas, 1)
        g.addWidget(self.canvas.bar)
        self.empty = wrap()
        self.empty.setAlignment(Qt.AlignCenter)
        g.addWidget(self.empty, 1)
        self.note = free(label("", 11, SUB))
        g.addWidget(self.note)
        self.details, d = stack(True, (12, 10, 12, 9), 6, "pill")
        b.addWidget(self.details)
        row, r = stack(False, 0, 6)
        for i, name in [(-1, "left"), (1, "right")]:
            step = btn("", name, "Move through the ranked proposals", size=26)
            step.clicked[bool].connect(
                lambda _, k=i: self.select((self.j + k) % len(self.a.queue))
            )
            r.addWidget(step)
        self.rowname = free(label("", 13, TEXT, True))
        r.addWidget(self.rowname, 1)
        self.parents = []
        for k in range(4):
            button = btn(
                "Row", "table", "Open supporting record", kind="tiny", size=26, isize=13
            )
            button.clicked[bool].connect(lambda _, i=k: self.visit(i))
            self.parents.append(button)
            r.addWidget(button)
        d.addWidget(row)
        self.evidence = free(label("", 12, SUB))
        d.addWidget(self.evidence)
        self.side = Inspector(15)
        scroll = self.side.scroller()
        self.side.set_panel_width(307)
        layout.addWidget(self.side)
        panel, l = stack(True, (14, 13, 14, 10), 9)
        scroll.setWidget(panel)
        row, r = stack(False, 0, 4)
        r.addWidget(small("STUDY"))
        r.addStretch()
        ex = btn(" Examples", "library", "Choose a study", size=28)
        from .discovery import bind_examples
        bind_examples(ex, examples)
        self.open = btn("", "folder", "Open project", size=28)
        self.save = btn("", "save", "Save this campaign", size=28)
        for item in (ex, self.open, self.save):
            r.addWidget(item)
        l.addWidget(row)
        self.configure = btn(
            " Edit in Robustness",
            "robust",
            "Review the original decisions and scenario ranges",
            "action",
        )
        l.addWidget(self.configure)
        l.addWidget(line())
        row, r = stack(False, 0, 5)
        r.addWidget(symbol("adaptive", MINT))
        r.addWidget(label("Next batch", 15, TEXT, True))
        r.addStretch()
        restore = btn(" Reset", "reset", "Restore defaults", size=26)
        restore.clicked.connect(self.restore)
        r.addWidget(restore)
        l.addWidget(row)
        self.strategy = combo(STRATEGIES)
        self.strategy.currentIndexChanged.connect(self.compute)
        l.addWidget(self.strategy)
        row, r = stack(False, 0, 5)
        r.addWidget(label("Point budget", 13, TEXT), 1)
        self.budget = QLineEdit("16")
        self.budget.setAccessibleName("New points budget")
        self.budget.setFixedSize(57, 29)
        self.budget.setAlignment(Qt.AlignCenter)
        self.budget.editingFinished.connect(self.commit_budget)
        self.minus = btn("−", kind="tiny", size=29)
        self.plus = btn("+", kind="tiny", size=29)
        self.minus.clicked.connect(
            lambda: self.slider.setValue(self.slider.value() - 1)
        )
        self.plus.clicked.connect(lambda: self.slider.setValue(self.slider.value() + 1))
        for x in (self.minus, self.budget, self.plus):
            r.addWidget(x)
        l.addWidget(row)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("New points budget slider")
        self.slider.setRange(1, 256)
        self.slider.setTracking(False)
        self.slider.valueChanged.connect(self.compute)
        self.slider.sliderMoved.connect(lambda v: self.budget.setText(str(v)))
        l.addWidget(self.slider)
        self.usage = wrap()
        l.addWidget(self.usage)
        l.addWidget(line())
        l.addWidget(Chapter("Decision rule", "decision", "#b6e77c"))
        self.scenario = combo()
        self.scenario.currentIndexChanged.connect(self.compute)
        l.addWidget(self.scenario)
        self.metric_box, r = stack(False, 0, 5)
        self.metric = combo()
        self.metric.currentIndexChanged.connect(self.compute)
        r.addWidget(self.metric, 1)
        r.addWidget(label(">", 14, SUB))
        self.target = QLineEdit("1")
        self.target.setAccessibleName("Lower threshold for the selected metric")
        self.target.setFixedSize(79, 31)
        self.target.editingFinished.connect(self.compute)
        r.addWidget(self.target)
        l.addWidget(self.metric_box)
        self.rule = wrap()
        l.addWidget(self.rule)
        l.addWidget(line())
        l.addWidget(Chapter("Input plane", "axes", "#87caff"))
        self.axes = []
        for k in ("X", "Y"):
            row, r = stack(False, 0, 5)
            box = combo()
            box.currentIndexChanged.connect(self.compute)
            log = btn("Log", kind="tiny", size=30)
            log.setCheckable(True)
            log.clicked.connect(self.compute)
            r.addWidget(label(k, 12, SUB, True))
            r.addWidget(box, 1)
            r.addWidget(log)
            l.addWidget(row)
            self.axes.append((box, log))
        row, r = stack(False, 0, 5)
        self.mesh = combo(MESHES)
        self.mesh.currentIndexChanged.connect(self.compute)
        r.addWidget(self.mesh, 1)
        self.link = QLineEdit("0.35")
        self.link.setFixedSize(70, 31)
        self.link.setToolTip(
            "Longest allowed triangle edge in normalised units (0.01–1.42)"
        )
        self.link.editingFinished.connect(self.compute)
        r.addWidget(self.link)
        l.addWidget(row)
        self.support = wrap()
        l.addWidget(self.support)
        l.addWidget(line())
        self.attach = btn(
            " Import responses",
            "folder",
            "Open the completed return-template.csv as a new study",
            "border",
        )
        self.attach.clicked.connect(self.accept_results)
        l.addWidget(self.attach)
        self.dest = wrap("", MINT)
        l.addWidget(self.dest)
        self.reason = wrap()
        l.addWidget(self.reason)
        l.addStretch()

    def commit_budget(self):
        if self.busy:
            return
        try:
            v = int(self.budget.text())
        except ValueError:
            v = self.slider.value()
        v = max(1, min(256, v))
        self.budget.setText(str(v))
        self.slider.setValue(v)

    def show_study(self, s, names, index):
        self.s = s
        self.busy = True
        try:
            self.sources.blockSignals(True)
            self.sources.clear()
            self.sources.addItems(names)
            self.sources.setCurrentIndex(index)
            self.sources.blockSignals(False)
        finally:
            self.busy = False
        self.load(s.adaptive or initial(s))

    def restore(self):
        self.load(initial(self.s))

    def load(self, p):
        self.busy = True
        try:
            self.strategy.setCurrentText(p.strategy)
            self.mesh.setCurrentText(p.mesh)
            self.link.setText(str(p.max_link))
            self.slider.setValue(p.budget)
            self.budget.setText(str(p.budget))
            self.metric_box.setVisible(not linked(self.s))
            self.scenario.setVisible(linked(self.s))
            self.configure.setVisible(linked(self.s))
            cols = self.s.src.numeric.columns
            for (box, log), key, on in zip(self.axes, (p.x, p.y), (p.logx, p.logy)):
                set_items(box, cols, key)
                log.setChecked(on)
            self.target.setText(str(p.target))
            set_items(self.metric, cols, p.metric)
            if linked(self.s):
                opts = [ALL, NOM]
                try:
                    e = Evaluation(self.s, self.s.robustness or default(self.s))
                    opts.extend(
                        k for k, m in zip(e.codes, e.active) if m and k != e.nominal
                    )
                except ValueError:
                    pass
                set_items(self.scenario, opts, p.scenario)
            self.view = p.view
            self.j = p.rank - 1
        finally:
            self.busy = False
        self.compute()

    def compute(self, *args):
        if self.busy or self.s is None:
            return
        use = linked(self.s)
        self.link.setVisible(self.mesh.currentIndex() == 1)
        self.budget.setText(str(self.slider.value()))
        try:
            p = Recipe(
                self.axes[0][0].currentText(),
                self.axes[1][0].currentText(),
                "" if use else self.metric.currentText(),
                1.0 if use else number(self.target.text()),
                self.axes[0][1].isChecked(),
                self.axes[1][1].isChecked(),
                self.mesh.currentText(),
                number(self.link.text()) if self.mesh.currentIndex() else 0.35,
                self.strategy.currentText(),
                self.slider.value(),
                self.scenario.currentText() if use else NOM,
                self.view,
            )
            a = Design(self.s, p)
        except (ValueError, OverflowError) as err:
            self.a = None
            self.empty.setText(str(err))
            self.empty.show()
            for w in (self.details, self.canvas, self.metrics):
                w.hide()
            for w in (self.save, self.big, self.attach, *self.pages.buttons()):
                w.setEnabled(False)
            for w in (
                self.note,
                self.info,
                self.kind,
                self.support,
                self.dest,
                self.usage,
                self.rule,
                self.reason,
            ):
                w.clear()
            self.message.emit("Check the adaptive scan settings.")
            return
        self.a = a
        self.s.adaptive = a.p = p = replace(
            p, rank=min(max(1, len(a.queue)), self.j + 1)
        )
        self.empty.hide()
        self.canvas.show()
        self.metrics.setVisible(not self.immersive)
        self.details.setVisible(bool(a.queue))
        for w in (self.save, self.big, *self.pages.buttons()):
            w.setEnabled(True)
        self.attach.setEnabled(bool(a.queue))
        self.kind.setText("  /   " + a.title)
        n = len(a.queue)
        k = sum(bool(t.codes) for t in a.queue)
        self.info.setText(f"{n} / {p.budget} slots    ·    {p.mesh}")
        for (val, note), count, txt in zip(
            self.cards,
            [len(a.rows), len(a.edges), k, n - k],
            [
                f"{a.review.sum()} review",
                f"{len(a.codes)} scenarios",
                "frontier",
                "coverage",
            ],
        ):
            val.setText(f"{count:,}")
            note.setText(txt)
        self.usage.setText(
            {
                "Balanced": "Every fourth slot explores a gap. Unused slots return to the other goal.",
                "Boundary": "Only intervals with a change of side. The batch can be smaller than the budget.",
                "Coverage": "Sample cell centres far from existing points.",
            }[p.strategy]
        )
        self.rule.setText(
            (
                "R₉ = 1   ·   Imported Xe response"
                if self.s.xe
                else "Upper limits   ·   Original gates retained"
            )
            if use
            else "High when response exceeds the target."
        )
        self.support.setText(
            (
                f"{len(a.cells)} supported cells    ·    {a.uncertain} in review"
                if p.mesh == "Grid"
                else f"{len(a.cells)} triangles    ·    Max edge {p.max_link:g}"
            )
            if a.edge_count
            else "No links. Check grid levels or try Scattered."
        )
        self.dest.setText(
            f"Export   /   {files.destination(a)}   ·   {n} points"
            if n
            else "No parameter table for an empty batch."
        )
        self.reason.setText(
            "Returned response   ·   "
            + files.return_code(a)
            + (
                "\nMass window from inputs in GeV."
                if files.destination(a) == "HCS"
                else "\nEach proposal needs a new evaluation."
            )
        )
        self.paint_plan()
        self.message.emit(
            "Select a numbered proposal to inspect its source rows.    ·    Ctrl+E exports the batch and return template."
        )

    def switch(self, view):
        if self.a is None:
            return
        self.view = view
        self.s.adaptive = self.a.p = replace(self.a.p, view=view)
        self.paint_plan()

    def paint_plan(self):
        self.pages.button(VIEWS.index(self.view)).setChecked(True)
        self.ax, self.ids, self.positions, note = draw(self.fig, self.a, self.view)
        self.halo = None
        self.note.setText(note)
        self.note.setToolTip(note)
        if self.a.queue:
            self.select(self.a.p.rank - 1)
        else:
            self.canvas.draw_idle()

    def select(self, j):
        a = self.a
        self.j = int(j)
        self.s.adaptive = a.p = replace(a.p, rank=self.j + 1)
        if self.view == "Queue" and j not in self.ids:
            self.paint_plan()
            return
        t = a.queue[j]
        pts = a.sources(t)
        self.rowname.setText(
            f"#{j + 1}    /    {t.kind}     ·     "
            + (f"{len(t.codes)} crossings" if t.codes else "Cell centre")
        )
        self.rowname.setToolTip(" ".join(t.codes) or "No inferred response")
        for n, w in enumerate(self.parents):
            w.setVisible(n < len(pts))
            if n < len(pts):
                w.setText(" " + str(pts[n]))
        note = f"{a.p.x}    {t.point[0]:.10g}      ·      {a.p.y}    {t.point[1]:.10g}      ·      Gap    {t.distance:.4f}"
        self.evidence.setText(note)
        self.evidence.setToolTip(f"{t.point[0]}    /    {t.point[1]}")
        if self.halo is not None:
            self.halo.remove()
        if self.view == "Queue":
            y = self.positions[np.flatnonzero(self.ids == j)[0], 1]
            self.halo = self.ax.axhspan(
                y - 0.034, y + 0.034, facecolor="#92a9fb", alpha=0.18
            )
        else:
            x, y = self.positions[j]
            self.halo = self.ax.scatter(
                x,
                y,
                s=(345 if self.height() > 680 else 175)
                if self.view != "Budget"
                else 155,
                facecolors="none",
                edgecolors="#ffffff",
                lw=1.2,
                zorder=8,
            )
        self.canvas.draw_idle()

    def visit(self, k):
        self.locate.emit(self.a.sources(self.a.queue[self.j])[k] - 1)

    def pick(self, event):
        if self.a is None or event.inaxes is not self.ax or not len(self.ids):
            return
        xy = self.ax.transData.transform(self.positions)
        d = (
            np.hypot(xy[:, 0] - event.x, xy[:, 1] - event.y)
            if self.view != "Queue"
            else np.abs(xy[:, 1] - event.y)
        )
        if d.min() <= 17:
            self.select(int(self.ids[d.argmin()]))

    def accept_results(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Choose the completed return template", "", "CSV files (*.csv)"
        )
        if name:
            try:
                self.create.emit(
                    files.followup(self.s, self.a, Path(name).read_bytes())
                )
            except Exception as err:  # noqa: BLE001 - keep selected campaign on invalid external input
                self.message.emit("Response import failed   ·   " + str(err))

    def focus_mode(self):
        if self.a is not None:
            self.immersive = not self.immersive
            self.side.setVisible(not self.immersive)
            self.metrics.setVisible(not self.immersive)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.side.set_panel_width(274 if self.width() < 1040 else 307)
        for v, n in self.cards:
            v.setFont(font(18 if self.height() < 650 else 23, True))
            n.setVisible(self.width() > 1050)
