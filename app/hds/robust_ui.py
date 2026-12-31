# SPDX-License-Identifier: GPL-3.0-only
"""Sensitivity inspector for pointwise limits and imported Xe response studies."""

from dataclasses import replace

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QSizePolicy,
    QWidget,
)

from . import robust_io as files
from .center import Mark, Title, ViewTab
from .center import panel as metric_panel
from .constraint_ui import combo, free, small, wrap
from .inspector import Chapter, Inspector
from .robust_plot import draw
from .robustness import COLORS, VIEWS, Evaluation, default, factors, grid
from .style import LAV, MINT, SUB, TEXT, btn, font, label, line, stack, symbol


def set_items(box, items, choice):
    box.clear()
    box.addItems(list(items))
    box.setCurrentText(choice)


class Robustness(QWidget):
    message = Signal(str)
    create = Signal(object)
    locate = Signal(int)

    def __init__(self, examples):
        super().__init__()
        self.s = self.e = None
        self.busy = self.immersive = False
        self.halo = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        body, b = stack(True, (17, 14, 17, 12), 10)
        layout.addWidget(body, 1)
        top, t = stack(False, 0, 7)
        t.addWidget(Mark(14))
        t.addWidget(Title("Robustness"))
        self.kind = free(label("", 12, SUB))
        t.addWidget(self.kind, 1)
        self.sources = combo()
        self.sources.setMaximumWidth(255)
        t.addWidget(self.sources, 2)
        self.big = btn("", "expand", "Focus plot   ·   F11")
        self.big.clicked.connect(self.focus_mode)
        t.addWidget(self.big)
        b.addWidget(top)
        self.metrics, m = stack(False, 0, 8)
        self.cards = []
        for c in COLORS:
            box, d = metric_panel(c, True, (11, 8, 10, 7), 3)
            lead = free(label("", 10, c, True, 0.6))
            d.addWidget(lead)
            row, r = stack(False, 0, 6)
            number = free(label("", 24, c, True, -0.45))
            pct = label("", 12, SUB)
            r.addWidget(number, 1)
            r.addWidget(pct)
            d.addWidget(row)
            bar, rail = stack(False, 0, 0, "rail")
            bar.setFixedHeight(3)
            bar.setStyleSheet("QFrame#rail{background:#293045}")
            fill, _ = stack()
            fill.setStyleSheet("background:" + c)
            rail.addWidget(fill)
            rail.addStretch()
            d.addWidget(bar)
            self.cards.append((lead, number, pct, rail, fill))
            m.addWidget(box, 1)
        b.addWidget(self.metrics)
        pane, g = stack(True, (11, 10, 11, 8), 3, "card")
        b.addWidget(pane, 1)
        row, r = stack(False, 0, 4)
        self.pages = QButtonGroup(self)
        for i, v in enumerate(VIEWS):
            button = ViewTab(v, 14, size=29)
            button.setCheckable(True)
            self.pages.addButton(button, i)
            r.addWidget(button)
        self.pages.idClicked.connect(lambda i: self.change(view=VIEWS[i]))
        r.addStretch()
        self.info = free(label("", 11, SUB))
        self.info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        r.addWidget(self.info, 2)
        g.addWidget(row)
        self.fig = Figure(facecolor="#111520")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.pick)
        g.addWidget(self.canvas, 1)
        g.addWidget(self.canvas.bar)
        self.empty = wrap("", SUB)
        self.empty.setAlignment(Qt.AlignCenter)
        g.addWidget(self.empty, 1)
        self.note = free(label("", 11, SUB))
        g.addWidget(self.note)
        self.details, d = stack(True, (12, 9, 12, 10), 6, "pill")
        b.addWidget(self.details)
        row, r = stack(False, 0, 5)
        self.prev = btn("", "left", "Previous switching row", size=26)
        self.next = btn("", "right", "Next switching row", size=26)
        self.prev.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        r.addWidget(self.prev)
        r.addWidget(self.next)
        self.rowname = free(label("", 13, TEXT, True))
        r.addWidget(self.rowname, 1)
        self.witness = btn(
            " Show change",
            "swap",
            "Compare nominal with the first minimal change",
            "action",
            27,
        )
        self.witness.clicked.connect(self.show_change)
        self.original = btn(" Source row", "table", "Go to the original row", size=26)
        self.original.clicked.connect(
            lambda: self.locate.emit(int(self.e.rows[self.j]))
        )
        r.addWidget(self.witness)
        r.addWidget(self.original)
        d.addWidget(row)
        self.evidence = free(label("", 12, SUB))
        d.addWidget(self.evidence)
        self.side = Inspector(14)
        scroll = self.side.scroller()
        self.side.set_panel_width(303)
        layout.addWidget(self.side)
        panel, p = stack(True, (14, 13, 14, 11), 9)
        scroll.setWidget(panel)
        row, r = stack(False, 0, 4)
        r.addWidget(small("STUDY"))
        r.addStretch()
        ex = btn(" Examples", "library", "Open a study", size=28)
        from .discovery import bind_examples
        bind_examples(ex, examples)
        self.open = btn("", "folder", "Open project", size=28)
        self.save = btn("", "save", "Save settings and source data", size=28)
        for w in (ex, self.open, self.save):
            r.addWidget(w)
        p.addWidget(row)
        self.imports = btn(
            " Import Xe study",
            "data",
            "Read a Combined study.json from HDMS 77.21",
            "border",
        )
        self.imports.clicked.connect(self.import_xe)
        p.addWidget(self.imports)
        self.configure = btn(
            " Edit constraints",
            "bounds",
            "Change the tests and then return to Robustness",
            "action",
        )
        p.addWidget(self.configure)
        self.controls, q = stack(True, 0, 9)
        p.addWidget(self.controls)
        q.addWidget(line())
        row, r = stack(False, 0, 4)
        r.addWidget(symbol("robust", COLORS[1]))
        r.addWidget(label("Variations", 15, TEXT, True))
        r.addStretch()
        self.reset = btn(
            " Reset", "reset", "Restore exploratory ranges and projection", size=26
        )
        self.reset.clicked.connect(self.restore)
        r.addWidget(self.reset)
        q.addWidget(row)
        self.mode = combo()
        self.mode.currentTextChanged.connect(lambda v: self.change(mode=v))
        q.addWidget(self.mode)
        self.scales, g = stack(True, 0, 6)
        q.addWidget(self.scales)
        self.spins = []
        self.adj = []
        for key, name, tint in zip(
            ("density", "prediction", "limit"),
            ("Local density", "Prediction", "Limit"),
            ("#67ddce", "#b5a5ff", "#8bbfff"),
        ):
            row, r = stack(False, 0, 4)
            r.addWidget(label("●", 10, tint))
            r.addWidget(label(name, 13, TEXT), 1)
            r.addWidget(label("±", 14, SUB))
            spin = QDoubleSpinBox()
            spin.setRange(0, 95)
            spin.setDecimals(1)
            spin.setSuffix(" %")
            spin.setSingleStep(1.0)
            spin.setKeyboardTracking(False)
            spin.setButtonSymbols(QDoubleSpinBox.NoButtons)
            spin.setFixedSize(71, 29)
            spin.setAlignment(Qt.AlignCenter)
            spin.setStyleSheet(
                "QDoubleSpinBox{background:#1a2030;border:1px solid #363c50;border-radius:6px;padding:0 5px;}"
            )
            spin.valueChanged.connect(lambda v, k=key: self.change(**{k: v}))
            minus = btn("−", kind="tiny", size=26)
            plus = btn("+", kind="tiny", size=26)
            for button in (minus, plus):
                button.setFixedWidth(24)
            minus.clicked.connect(spin.stepDown)
            plus.clicked.connect(spin.stepUp)
            r.addWidget(minus)
            r.addWidget(spin)
            r.addWidget(plus)
            self.adj.append((minus, plus))
            self.spins.append(spin)
            g.addWidget(row)
        self.hint = wrap()
        q.addWidget(self.hint)
        q.addWidget(line())
        q.addWidget(Chapter("Compare scenarios", "match", "#dc9fec"))
        self.codes = []
        self.totals = []
        for key, col in zip(("a", "b"), (MINT, LAV)):
            row, r = stack(False, 0, 9)
            r.addWidget(label(key.upper(), 14, col, True))
            c = combo()
            c.currentTextChanged.connect(lambda v, k=key: self.change(**{k: v}))
            self.codes.append(c)
            r.addWidget(c, 1)
            count = label("", 12, col, True)
            self.totals.append(count)
            r.addWidget(count)
            q.addWidget(row)
        self.levels = wrap()
        q.addWidget(self.levels)
        q.addWidget(line())
        q.addWidget(Chapter("Parameter plane", "axes", "#75d7ff"))
        self.axes = []
        for key in ("x", "y"):
            row, r = stack(False, 0, 4)
            box = combo()
            box.currentTextChanged.connect(lambda v, k=key: self.change(**{"p" + k: v}))
            log = btn("Log", kind="tiny", size=30)
            log.setCheckable(True)
            log.clicked[bool].connect(lambda v, k=key: self.change(**{"log" + k: v}))
            r.addWidget(label(key.upper() + " ", 12, SUB, True))
            r.addWidget(box, 1)
            r.addWidget(log)
            self.axes.append((box, log))
            q.addWidget(row)
        self.extract = btn(
            "Open switches", "matrix", "Open changed rows in Scans", "action"
        )
        self.extract.clicked.connect(self.subset)
        q.addWidget(self.extract)
        self.warning = wrap()
        q.addWidget(self.warning)
        p.addStretch()

    def import_xe(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose HDMS 77.21 Combined study.json", "", "Study (study.json)"
        )
        if path:
            try:
                self.create.emit(files.xenon(path))
            except Exception as err:  # noqa: BLE001 - retain current study when external data fail to load
                self.message.emit("Cannot open Xe study   ·   " + str(err))

    def subset(self):
        try:
            self.create.emit(files.subset(self.s, self.e))
        except ValueError as err:
            self.message.emit(str(err))

    def show_study(self, s, names, index):
        self.s = s
        self.sources.blockSignals(True)
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(index)
        self.sources.blockSignals(False)
        try:
            p = s.robustness or default(s)
            if s.focus is not None and s.focus in s.ids:
                p = replace(p, selected=int(s.focus))
            if (
                s.xe is None
                and p.density
                and any(t.enabled and not t.curve.native for t in s.constraints.tests)
            ):
                p = replace(p, density=0.0, a="N" + p.a[1:], b="N" + p.b[1:])
            self.render(Evaluation(s, p))
        except ValueError as err:
            self.e = None
            self.kind.clear()
            self.note.clear()
            self.info.clear()
            for w in (self.controls, self.metrics, self.details, self.canvas):
                w.hide()
            self.empty.setText(str(err))
            self.empty.show()
            for w in self.pages.buttons() + [self.big, self.save]:
                w.setEnabled(False)
            self.configure.setVisible(s.xe is None)
            self.message.emit(str(err))

    def restore(self):
        if self.e:
            self.render(Evaluation(self.s, default(self.s)))

    def change(self, **params):
        if self.busy or not self.e:
            return
        old = self.e
        try:
            p = replace(old.plan, **params)
            if {"density", "prediction", "limit"} & params.keys():
                codes = grid(p)

                def adapt(code):
                    return "".join(
                        c if any(x[i] != "N" for x in codes) else "N"
                        for i, c in enumerate(code)
                    )

                p = replace(p, a=adapt(p.a), b=adapt(p.b))
            self.render(Evaluation(self.s, p))
        except (ValueError, OverflowError) as err:
            self.render(old)
            self.message.emit(str(err))

    def render(self, e):
        self.busy = True
        try:
            p = e.plan
            self.empty.hide()
            self.controls.show()
            self.canvas.show()
            self.details.show()
            self.metrics.setVisible(not self.immersive)
            self.configure.setVisible(not e.xe)
            for w in self.pages.buttons() + [self.big, self.save]:
                w.setEnabled(True)
            self.pages.button(VIEWS.index(p.view)).setChecked(True)
            self.kind.setText("  /   " + e.title)
            self.info.setText(f"{len(e.rows):,} rows   /   {len(e.codes)} scenarios")
            for i, (key, number, pct, rail, fill) in enumerate(self.cards):
                count = int(e.counts[i])
                key.setText(("●   ", "◆   ", "×   ", "□   ")[i] + e.labels[i].upper())
                number.setText(f"{count:,}")
                pct.setText(f"{count / len(e.rows):.1%}")
                rail.setStretch(0, count)
                rail.setStretch(1, len(e.rows) - count)
                fill.setVisible(bool(count))
            set_items(self.mode, e.modes, p.mode)
            self.scales.setVisible(not e.xe)
            self.spins[0].setEnabled(e.native)
            for button in self.adj[0]:
                button.setEnabled(e.native)
            for spin, v in zip(self.spins, (p.density, p.prediction, p.limit)):
                spin.setValue(v)
            if e.xe:
                hint = "R₉ = accepted events / ln(10). Fixed HDMS grid for natural xenon. The original cuts stay separate."
                levels = "Speeds   /   Fermi c   /   ρ   /   ξ"
            else:
                hint = "Exploratory ranges. " + (
                    "Density scales the rate relative to the input reference."
                    if e.native
                    else "Density is available for SI curves only."
                )
                levels = "Density   /   prediction   /   limit"
            self.hint.setText(hint)
            for box, v, n, j in zip(self.codes, (p.a, p.b), self.totals, (e.ia, e.ib)):
                set_items(box, e.codes, v)
                n.setText(f"{e.summary(j):,} " + ("below" if e.xe else "within"))
            self.levels.setText(levels + "\nL low    ·    N nominal    ·    H high")
            self.levels.setToolTip(
                "A and B compare any two members of the complete grid, independently of the Variations filter."
            )
            for (box, log), col, on in zip(self.axes, (p.px, p.py), (p.logx, p.logy)):
                set_items(box, self.s.src.numeric.columns, col)
                log.setChecked(on)
            self.extract.setText(f" Open {e.counts[1]} changes in Scans")
            self.extract.setEnabled(bool(e.counts[1]))
            self.warning.setText(
                "Ideal response only. Counts describe these scenarios, without probability weights."
                if e.xe
                else "Common shifts across "
                + str(len(e.names))
                + " tests. Ranges are assumptions, without confidence coverage."
            )
            self.warning.setToolTip("   ·   ".join(e.names))
            self.ax, self.ids, self.loc, note = draw(self.fig, e, p.view)
            self.halo = None
            self.note.setText(note)
            self.note.setToolTip(note)
            self.e = e
            selected = np.flatnonzero(e.rows == p.selected)
            ids = e.sensitive()
            j = int(selected[0]) if len(selected) else 0
            if p.view == "Bands" and len(self.ids) and j not in self.ids:
                j = int(self.ids[np.argmin(abs(e.central[self.ids] - 1))])
            if p.view == "Drivers" and len(ids) and not e.steps[j]:
                j = int(ids[0])
            self.select(j)
            self.message.emit(
                ("Imported Xe response" if e.xe else "Upper bounds")
                + "   ·   Select a point to inspect it. Arrows jump between changes. A and B use the full grid."
            )
        finally:
            self.busy = False

    def select(self, j):
        self.j = j = int(j)
        e = self.e
        p = replace(e.plan, selected=int(e.rows[j]))
        self.s.robustness = e.plan = p
        self.s.focus = p.selected
        tag = e.labels[e.states[j]]
        original = e.original[j]
        switch = bool(e.steps[j])
        self.rowname.setText(
            f"Row {p.selected + 1}    /    {tag}     ·     Original   {original}"
        )
        self.witness.setEnabled(switch)
        self.next.setEnabled(bool(e.counts[1]))
        self.prev.setEnabled(bool(e.counts[1]))
        if e.review[j]:
            note = (
                "Outside the eligible sample or exactly on threshold."
                if e.xe
                else "Check applicability, inputs and curve coverage in Constraints."
            )
        elif p.view == "Compare":
            note = f"A   {p.a}   {e.ratios[j, e.ia]:.6g}      →      B   {p.b}   {e.ratios[j, e.ib]:.6g}       ·       Ratio to threshold"
        else:
            note = f"{'R₉' if e.xe else 'Max ratio'}   {e.central[j]:.6g}      ·      Range   {e.low[j]:.6g} – {e.high[j]:.6g}"
            if switch:
                note += f"      ·      {e.witness_code(j)}    /    {e.steps[j]} changed"
            elif not e.xe:
                note += "      ·      " + e.names[e.leader[j]]
        for box, k in zip(self.codes, (p.a, p.b)):
            if e.xe:
                v, c, r, z = ("LNH".index(ch) for ch in k)
                xi = min(
                    1.0,
                    self.s.src.values("omega_h2")[p.selected]
                    * (0.9, 1.0, 1.1)[z]
                    / 0.12,
                )
                desc = f"Speeds {files.SPEEDS[v]} km/s   ·   c {(1.2054, 1.23, 1.2546)[c]} fm\nρ {(0.24, 0.30, 0.36)[r]} GeV/cm³   ·   ξ {xi:.6g} for row {p.selected + 1}"
            else:
                rho, pred, b = factors(p, k)
                desc = f"Density ×{rho:g}   ·   Prediction ×{pred:g}   ·   Limit ×{b:g}"
            box.setToolTip(desc)
        self.evidence.setText(note)
        self.evidence.setToolTip(note)
        if self.halo is not None:
            self.halo.remove()
            self.halo = None
        hit = np.flatnonzero(self.ids == j)
        if len(hit):
            x, y = self.loc[hit[0]]
            self.halo = self.ax.scatter(
                [x],
                [y],
                s=164,
                facecolors="none",
                edgecolors="#f7f8ff",
                lw=1.3,
                zorder=9,
            )
        self.canvas.draw_idle()

    def show_change(self):
        e = self.e
        if e.steps[self.j]:
            self.change(view="Compare", a=e.nominal, b=e.witness_code(self.j))

    def step(self, delta):
        ids = self.e.sensitive()
        if not len(ids):
            return
        i = ids.searchsorted(self.j, "right" if delta > 0 else "left")
        j = int(ids[(i if delta > 0 else i - 1) % len(ids)])
        if self.e.plan.view == "Bands" and j not in self.ids:
            self.change(view="Map", selected=int(self.e.rows[j]))
        else:
            self.select(j)

    def pick(self, event):
        if self.e is None or event.inaxes is not self.ax or not len(self.ids):
            return
        xy = self.ax.transData.transform(self.loc)
        d = np.hypot(xy[:, 0] - event.x, xy[:, 1] - event.y)
        if self.e.plan.view == "Bands":
            d = np.abs(xy[:, 1] - event.y)
        if d.min() < 16:
            self.select(self.ids[d.argmin()])

    def focus_mode(self):
        if self.e is None:
            return
        self.immersive = not self.immersive
        for w in (self.side, self.metrics):
            w.setVisible(not self.immersive)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.side.set_panel_width(272 if self.width() < 1040 else 304)
        for _, n, pct, _, _ in self.cards:
            n.setFont(font(18 if self.height() < 650 else 23, True))
            pct.setVisible(self.width() > 1000)
