# SPDX-License-Identifier: GPL-3.0-only
"""Linked N-1, rejection, matrix and event views for a committed cutflow."""

from dataclasses import replace
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableView,
)

from .dialogs import StudioDialog
from . import cutflow as cf
from . import diagnostics as dg
from . import diagnostics_io as io
from . import diagnostics_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import field, free, small, wrap
from .cutflow_ui import Cutflow, columns
from .instrument import workbench
from .scale_ui import fmt
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, ERRORS, combo, status


def launch(parent, message, r=None, k=0, stage=0):
    try:
        dialog = Diagnostics(parent, dg.run(r, k) if r is not None else None, stage)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


class EventRows(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.ids = []
        self.headers = []

    def refresh(self, d, i, j, kind, query):
        self.beginResetModel()
        self.d = d
        mask = [
            d.only[i],
            d.full | d.only[i],
            d.first_index == i,
            d.fail[i],
            d.full,
            d.nfail >= 2,
            d.fail[i] & d.fail[j] & (d.nfail == 2),
            d.recover(i, j),
            np.ones(d.size, bool),
        ][kind]
        self.ids = np.flatnonzero(mask)
        if query:
            self.ids = [x for x in self.ids if query in d.s.keys[x].casefold()]
        self.headers = [
            "Event ID",
            "First loss",
            "Failed cuts",
            "Yield / " + d.r.unit,
            *d.s.fields,
        ]
        self.endResetModel()

    def rowCount(self, parent=None):
        return len(self.ids)

    def columnCount(self, parent=None):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]
        return None

    def data(self, index, role):
        if role not in (Qt.DisplayRole, Qt.ToolTipRole) or not index.isValid():
            return None
        d = self.d
        j = self.ids[index.row()]
        col = index.column()
        if col == 0:
            return d.s.keys[j]
        if col == 1:
            return "Pass" if d.full[j] else d.tags[d.first_index[j]]
        if col == 2:
            return "  ".join(d.tags[a] for a in np.flatnonzero(d.fail[:, j])) or "—"
        v = d.weights[j] if col == 3 else d.s.fields[self.headers[col]][j]
        return fmt(v) if role == Qt.DisplayRole else str(v)


class Diagnostics(StudioDialog):
    def __init__(self, parent, study=None, stage=0):
        super().__init__(parent)
        self.loading = True
        self.samples = {}
        self.active = 0
        self.ax = None
        self.order = []
        col, top = workbench(self, "Cut Diagnostics", (1390, 875))
        top.addStretch()
        self.reload = btn(
            " Open ZIP", "folder", "Diagnostic or Cutflow study", "border"
        )
        self.csv = btn(
            " CSV", "table", "Full ranking with uncertainty columns", "action"
        )
        self.tex = btn(" LaTeX", "file", "Ranking table", "action")
        self.figure = btn(" Figure", "download", "PDF, SVG or PNG", "border")
        self.save = btn(
            " Save ZIP",
            "save",
            "Include all tables, both strategies and the input",
            "primary",
        )
        for b, action in [
            (self.reload, self.load),
            (self.csv, lambda: self.export("csv")),
            (self.tex, lambda: self.export("tex")),
            (self.figure, lambda: self.export("figure")),
            (self.save, lambda: self.export("zip")),
        ]:
            top.addWidget(b)
            b.clicked.connect(action)
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        main, left = stack(True, 0, 10)
        row.addWidget(main, 1)
        bar, h = stack(False, 0, 5)
        left.addWidget(bar)
        bar.setObjectName("viewStrip")
        h.setContentsMargins(4, 3, 4, 3)
        self.views = QButtonGroup(self)
        for j, (title, icon) in enumerate(
            [
                ("Ranking", "bars"),
                ("Rejection", "filter"),
                ("Matrix", "data"),
                ("N−1", "curves"),
                ("Events", "profile"),
            ]
        ):
            b = self.workbench.tab(title, icon)
            b.setCheckable(True)
            h.addWidget(b, 1)
            self.views.addButton(b, j)
        self.views.button(0).setChecked(True)
        self.views.idClicked.connect(self.render)
        bar, h = stack(False, 0, 8)
        left.addWidget(bar)
        self.cards = []
        for color in (LAV, MINT, AMBER):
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
        card, center = stack(True, (12, 10, 12, 10), 6, "card")
        left.addWidget(card, 1)
        bar, h = stack(False, 0, 7)
        center.addWidget(bar)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.sorter = combo()
        self.sorter.addItems(dg.METRICS)
        self.matrix = combo()
        self.matrix.addItems(dg.MATRICES)
        self.weighted = QCheckBox("Weighted yield ± MC")
        self.bins = combo()
        self.bins.addItems([str(i) + " bins" for i in range(4, 81)])
        self.filter = combo()
        self.filter.setFixedWidth(201)
        self.sorter.setFixedWidth(216)
        self.matrix.setFixedWidth(219)
        self.bins.setFixedWidth(103)
        self.filter.addItems(
            [
                "Recovered by cut",
                "N−1 selection",
                "First rejected",
                "All failing cut",
                "Full selection",
                "Multiple failures",
                "Exactly this pair",
                "Recovered by pair",
                "All events",
            ]
        )
        self.search = field("")
        self.search.setPlaceholderText("Find ID")
        self.search.setMaximumWidth(121)
        for w in [
            self.sorter,
            self.matrix,
            self.bins,
            self.weighted,
            self.filter,
            self.search,
        ]:
            h.addWidget(w)
        for w in [self.sorter, self.matrix, self.filter]:
            w.currentIndexChanged.connect(self.render)
        self.search.textChanged.connect(self.render)
        self.weighted.toggled.connect(self.render)
        self.bins.activated.connect(self.rebin)
        self.deck = QStackedWidget()
        center.addWidget(self.deck, 1)
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.inspect)
        self.deck.addWidget(self.canvas.pane())
        self.events = QTableView()
        self.model = EventRows(self.events)
        self.events.setModel(self.model)
        columns(self.events, None)
        self.deck.addWidget(self.events)
        bar, h = stack(True, (12, 9, 12, 9), 5, "card")
        left.addWidget(bar)
        self.detail = free(label("", 13, TEXT, True))
        self.change = free(label("", 12, MINT))
        self.errors = free(label("", 12, AMBER))
        for w in (self.detail, self.change, self.errors):
            h.addWidget(w)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedWidth(311)
        card, s = stack(True, (12, 12, 12, 12), 8, "card")
        self.scroll.setWidget(card)
        self.workbench.place(row, self.scroll, card)
        s.addWidget(self.workbench.section("Event sample"))
        self.sample = combo()
        self.sample.addItems(
            [
                "JJ01   ·   pp → jj   /   MG5",
                "Control   ·   signed weights",
                "JJ01   ·   nested pT cuts",
            ]
        )
        self.sample.activated.connect(self.select)
        s.addWidget(self.sample)
        self.source = wrap()
        s.addWidget(self.source)
        self.sides = QButtonGroup(self)
        bar, h = stack(False, 0, 5)
        for j, t in enumerate("AB"):
            b = btn(" Strategy " + t, "filter", kind="tiny")
            b.setCheckable(True)
            self.sides.addButton(b, j)
            h.addWidget(b, 1)
        self.sides.idClicked.connect(self.switch)
        s.addWidget(bar)
        self.policy = combo()
        self.policy.addItems(["7 scale points", "9 scale points"])
        self.policy.activated.connect(self.scale)
        s.addWidget(self.policy)
        s.addWidget(line())
        s.addWidget(small("CUT TO OMIT"))
        self.cut = combo()
        self.cut.activated.connect(self.choose)
        s.addWidget(self.cut)
        self.stats = []
        for t in (
            "Fails anywhere",
            "First rejected",
            "Fails only here",
            "N−1 survivors",
            "Retention",
            "Acceptance change",
        ):
            strip, h = stack(False, 0, 4)
            h.addWidget(label(t, 12, SUB), 1)
            w = free(label("", 12, TEXT, True))
            w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            h.addWidget(w, 1)
            self.stats.append(w)
            s.addWidget(strip)
        self.compare = btn(
            " Compare in Cutflow",
            "columns",
            "A is the active strategy. B omits the chosen cut.",
            "action",
        )
        self.compare.clicked.connect(lambda: self.open_flow(False))
        s.addWidget(self.compare)
        s.addWidget(line())
        s.addWidget(small("SECOND CUT   /   PAIR TEST"))
        self.other = combo()
        self.other.activated.connect(self.pair)
        s.addWidget(self.other)
        self.pair_info = wrap("", AMBER)
        s.addWidget(self.pair_info)
        self.both = btn(
            " Compare both omissions",
            "columns",
            "A is the active strategy. B omits both cuts.",
            "border",
        )
        self.both.clicked.connect(lambda: self.open_flow(True))
        s.addWidget(self.both)
        s.addStretch()
        self.note = wrap()
        s.addWidget(self.note)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.plot_now)
        if study is None:
            self.select(0)
        else:
            self.register(study, stage)

    def register(self, d, stage=0):
        self.active = self.sample.count()
        self.sample.addItem("Study   ·   " + d.s.name)
        self.present(d, stage)

    def select(self, j):
        try:
            d = self.samples[j] if j in self.samples else dg.example(j)
            self.active = j
            self.present(d)
        except ERRORS as exc:
            self.sample.setCurrentIndex(self.active)
            status(self.message, exc, True)

    def present(self, d, stage=0, other=0):
        self.loading = True
        self.d = d
        self.samples[self.active] = d
        self.sample.setCurrentIndex(self.active)
        self.i = d.stages.index(stage) if stage in d.stages else d.order()[0]
        self.j = (
            d.stages.index(other)
            if other in d.stages
            else next((i for i in d.order() if i != self.i), self.i)
        )
        self.sides.button(d.k).setChecked(True)
        for k in range(2):
            self.sides.button(k).setEnabled(any(c.enabled for c in d.r.cfg.chains[k]))
        self.policy.setVisible(bool(d.s.scales))
        self.policy.setCurrentIndex(int(d.r.cfg.points == 9))
        self.bins.setCurrentIndex(d.bins - 4)
        self.source.setText(
            f"{d.size:,} events  ·  {d.n} cuts  ·  {d.s.members} PDF replicas"
        )
        for w in (self.cut, self.other):
            w.clear()
            w.addItems(
                [
                    tag + "    " + cut.label()
                    for tag, cut in zip(d.tags, d.cuts, strict=True)
                ]
            )
        self.other.setEnabled(d.n > 1)
        self.filter.setCurrentIndex(0)
        self.search.clear()
        self.loading = False
        self.render()

    def switch(self, k):
        if k == self.d.k:
            return
        try:
            self.present(dg.run(self.d.r, k, self.d.bins))
        except ERRORS as exc:
            self.sides.button(self.d.k).setChecked(True)
            status(self.message, exc, True)

    def scale(self, j):
        d = self.d
        try:
            r = cf.run(d.s, replace(d.r.cfg, points=9 if j else 7))
            self.present(dg.run(r, d.k, d.bins), d.stages[self.i], d.stages[self.j])
        except ERRORS as exc:
            self.policy.setCurrentIndex(int(d.r.cfg.points == 9))
            status(self.message, exc, True)

    def rebin(self, j):
        d = self.d
        self.present(dg.run(d.r, d.k, j + 4), d.stages[self.i], d.stages[self.j])

    def choose(self, i):
        if i == self.j:
            self.j = self.i
        self.i = i
        self.render()

    def pair(self, j):
        self.j = j
        self.render()

    def inspect(self, e):
        if e.inaxes is not self.ax or e.xdata is None or e.ydata is None:
            return
        i, j = round(e.ydata), round(e.xdata)
        if self.views.checkedId() < 2 and 0 <= i < len(self.order):
            self.choose(self.order[i])
        elif self.views.checkedId() == 2 and 0 <= i < self.d.n and 0 <= j < self.d.n:
            self.i, self.j = i, j
            self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.i,
            self.j,
            self.sorter.currentIndex(),
            self.matrix.currentIndex(),
            self.weighted.isChecked(),
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "timer"):
            self.timer.start(100)

    def plot_now(self):
        if self.loading or self.views.checkedId() == 4:
            return
        try:
            self.ax, self.order = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw_idle()
        except ERRORS as exc:
            self.fig.clear()
            self.canvas.draw_idle()
            status(self.message, exc, True)

    def render(self, *_):
        if self.loading:
            return
        d, i, j = self.d, self.i, self.j
        m = self.views.checkedId()
        r = d.r
        k = r.ends[d.k]
        unit = r.display
        f = r.factor
        tag = d.tags[i]
        self.cut.setCurrentIndex(i)
        self.other.setCurrentIndex(j)
        for box in [self.cut, self.other]:
            box.setToolTip(box.currentText())
        self.both.setEnabled(i != j)
        for u in (6, 7):
            self.filter.model().item(u).setEnabled(i != j)
        if i == j and self.filter.currentIndex() in (6, 7):
            self.filter.setCurrentIndex(0)
            return
        self.figure.setEnabled(m != 4)
        for w, visible in [
            (self.sorter, m == 0),
            (self.matrix, m == 2),
            (self.bins, m == 3),
            (self.weighted, m == 3),
            (self.filter, m == 4),
            (self.search, m == 4),
        ]:
            w.setVisible(visible)
        self.deck.setCurrentIndex(int(m == 4))
        self.title.setText(
            [
                "Impact of each omission",
                "All failures  /  first loss  /  exclusive",
                "Failure matrix",
                "N−1    /    " + d.cuts[i].label(),
                "Events",
            ][m]
        )
        for group, vals in zip(
            self.cards,
            [
                (
                    "FULL SELECTION   /   " + d.side,
                    f"{d.kept:,} events",
                    fmt(r.yield_.central[k] / f) + " " + unit,
                ),
                (
                    "WITHOUT " + tag,
                    f"{d.kept + d.exclusive[i]:,} events",
                    fmt(d.minus.central[i] / f) + " " + unit,
                ),
                (
                    "RECOVERED   /   " + tag,
                    f"+{d.exclusive[i]:,} events",
                    "ΔY   " + fmt(d.gain.central[i] / f) + " " + unit,
                ),
            ],
            strict=True,
        ):
            for w, val in zip(group, vals, strict=True):
                w.setText(val)
                w.setToolTip(val)
        for w, val in zip(
            self.stats,
            [
                f"{d.total[i]:,}",
                f"{d.first[i]:,}",
                f"{d.exclusive[i]:,}",
                f"{d.kept + d.exclusive[i]:,}",
                fmt(100 * d.retention.central[i]) + " %",
                fmt(100 * d.change.central[i]) + " pp",
            ],
            strict=True,
        ):
            w.setText(val)
            w.setToolTip(val)
        if i != j:
            self.pair_info.setText(
                f"{tag} + {d.tags[j]}    ·    φ = {fmt(d.phi[i, j])}\n{d.shared[i, j]:,} fail both    ·    {d.pair[i, j]:,} fail only this pair\nOmit both to recover {d.recover(i, j).sum():,} events."
            )
        else:
            self.pair_info.setText(
                "Choose two distinct active cuts to measure their combined effect."
            )
        self.note.setText(
            f"{d.multiple:,} events fail two or more cuts. "
            + (
                "Signed weights can reverse the yield ranking."
                if r.signed
                else "Only first rejection depends on the cut order."
            )
        )
        self.detail.setText(
            f"{tag}    {d.cuts[i].label()}    ·    {d.exclusive[i]:,} recovered    /    {d.first[i]:,} first rejected"
        )
        self.change.setText(
            f"ΔY   {fmt(d.gain.central[i] / f)} ± {fmt(d.gain.stat[i] / f)} {unit}  MC    ·    Δε   {fmt(100 * d.change.central[i])} ± {fmt(100 * d.change.stat[i])} pp  MC"
        )
        terms = []
        if d.s.members:
            terms.append(f"PDF σ   {fmt(d.gain.sd[i] / f)} {unit}")
        if d.s.scales:
            terms.append(
                f"Scale   [{fmt(d.gain.low[i] / f)}, {fmt(d.gain.high[i] / f)}] {unit}"
            )
        self.errors.setText(
            "ΔY    /    " + "    ·    ".join(terms) if terms else "Nominal weights only"
        )
        for w in (self.detail, self.change, self.errors):
            w.setToolTip(w.text())
        status(
            self.message,
            [
                "Select a bar to inspect the cut. The default order ranks exclusive recoveries.",
                "First counts losses at this step. Only counts events that pass every other active cut.",
                "Select a cell to test the pair. φ uses unweighted failure indicators. A dash indicates no defined value.",
                "The threshold is shown when it lies in range. MC bars apply to N−1 in weighted mode.",
                "The ID filter changes only this view. Saved studies retain every input event.",
            ][m],
        )
        if m == 4:
            self.model.refresh(
                d,
                i,
                j,
                self.filter.currentIndex(),
                self.search.text().strip().casefold(),
            )
            self.title.setText(f"{self.model.rowCount():,} events   /   {tag}")
            self.events.horizontalHeader().setDefaultSectionSize(115)
        else:
            self.plot_now()

    def open_flow(self, both):
        try:
            r = self.d.compare(self.i, self.j if both else None)
            w = Cutflow(self, r)
            try:
                w.exec()
            finally:
                w.deleteLater()
            status(
                self.message,
                "Comparison closed. The original strategies are unchanged.",
            )
        except ERRORS as exc:
            status(self.message, exc, True)

    def load(self):
        path = QFileDialog.getOpenFileName(
            self, "Open diagnostics or a cutflow", "", "Studies (*.zip)"
        )[0]
        if not path:
            return
        try:
            self.register(io.reopen(path))
        except ERRORS as exc:
            status(self.message, exc, True)

    def export(self, kind):
        ext = "pdf" if kind == "figure" else kind
        patterns = (
            "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"
            if kind == "figure"
            else kind.upper() + " (*." + kind + ")"
        )
        path = QFileDialog.getSaveFileName(
            self, "Export diagnostics", "Diagnostics." + ext, patterns
        )[0]
        if not path:
            return
        try:
            if kind == "zip":
                io.save(path, self.d)
            elif kind == "figure":
                plot.save(path, self.d, self.view())
            else:
                Path(path).write_bytes(
                    io.tex(self.d) if kind == "tex" else io.ranking(self.d)
                )
            status(self.message, "Export complete.")
        except ERRORS as exc:
            status(self.message, exc, True)
