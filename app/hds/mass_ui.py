# SPDX-License-Identifier: GPL-3.0-only
"""Discrete multi-channel mass searches, including the local fit at every point."""

import numpy as np
from PySide6.QtCore import QTimer

from . import mass_io as io
from . import mass_plot as plot
from . import mass_scan as ms
from .constraint_ui import field, free, small, wrap
from .family_ui import FamilyDialog
from .hypothesis_plot import fmt
from .hypothesis_ui import Inference
from .signal_ui import pick, strip
from .style import MINT, SUB, btn, label, line
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message):
    try:
        w = MassScan(parent)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


class MassScan(FamilyDialog):
    engine, files, chart, archive = ms, io, plot, "mass.json"
    fit_hint = "Open the local fit after releasing the complete grid."

    def __init__(self, parent=None, initial=None):
        super().__init__(parent)
        col, r, side = self.layout_scan(
            "Mass Scan",
            "SEARCH",
            plot.MODES,
            io.KEYS,
            ms.DEMO,
            (
                "bounds",
                "statistics",
                "hist",
                "grid",
                "curves",
                "check",
                "bars",
                "table",
            ),
        )
        self.mass = pick([])
        self.mass.currentIndexChanged.connect(self.render)
        self.fit = btn(" Inspect fit", "profile", kind="border")
        self.fit.clicked.connect(self.details)
        side.addWidget(small("SELECTED MASS   /   GeV"))
        strip(side, self.mass, self.fit)
        side.addWidget(line())
        self.first, self.last = pick([]), pick([])
        self.level = pick(["90%", "95%", "99%"])
        self.stride = pick([str(i) for i in range(1, 42)])
        self.toys = pick(
            ["128", "512", "1024", "4096", "8192", "16384", "32768", "65536"]
        )
        self.toys.setEditable(True)
        self.seed = field("48026")
        self.target = field("2")
        self.settings = [
            self.first,
            self.last,
            self.stride,
            self.level,
            self.toys,
            self.seed,
            self.target,
        ]
        for title, w, v in [
            ("GRID   /   FIRST AND LAST MASS", self.first, self.last),
            ("STRIDE   /   CONFIDENCE LEVEL", self.stride, self.level),
            ("NULL TRIALS   /   SEED", self.toys, self.seed),
            ("BLIND TARGET   /   LOCAL σ", self.target, None),
        ]:
            side.addWidget(small(title))
            if v is not None:
                strip(side, w, v)
            else:
                side.addWidget(w)
        for w in self.settings:
            if w in [self.seed, self.target]:
                w.textChanged.connect(self.changed)
            else:
                w.currentTextChanged.connect(self.changed)
        self.apply = btn(" Apply", "check", kind="primary")
        self.restore = btn(" Reset", "reset", kind="border")
        strip(side, self.restore, self.apply)
        self.apply.clicked.connect(self.calculate)
        self.restore.clicked.connect(self.defaults)
        side.addWidget(line())
        side.addWidget(small("CALIBRATION   /   PYHF"))
        self.reference = wrap("", MINT)
        self.context = wrap("", SUB)
        self.note = wrap("", AMBER)
        for w in [self.reference, self.context, self.note]:
            side.addWidget(w)
        side.addStretch()
        self.unlock = btn(" Unblind…", "eye", kind="border", size=36)
        self.unlock.clicked.connect(self.reveal)
        r.addWidget(self.unlock)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if initial is None:
            self.select(0)
        else:
            self.present(initial, None)

    def present(self, d, origin):
        self.loading = True
        self.d, self.origin = d, origin
        self.sample.setCurrentIndex(-1 if origin is None else origin)
        self.sample.setPlaceholderText("Imported search")
        self.source_label.setText(
            f"{len(d.x)} masses   ·   {len(d.points[0].e.regions)} channels   ·   {d.points[0].e.n} bins"
        )
        self.mass.clear()
        self.mass.addItems([f"{x:.10g}" for x in d.x])
        self.mass.setCurrentIndex(d.winner)
        for w in [self.first, self.last]:
            w.clear()
            w.addItems([f"{x:.10g}" for x, _ in d.family])
        self.badge.setText(f"  {d.c.level}% CL   /   CLs")
        self.unlock.setText(" Released" if d.open else " Unblind…")
        for w in self.settings:
            w.setEnabled(not d.open)
        status(
            self.reference,
            ("Matched" if d.matched else "Review required")
            + f"   ·   {len(d.x)} fits   ·   max |Δ| "
            + fmt(max((v for v in d.errors if v is not None), default=None), 3),
            not d.matched,
        )
        self.context.setText(
            f"{d.method}\n{d.c.toys:,} shared background trials\n"
            + (
                f"Released by {d.decision.analyst}  ·  {d.decision.reason}"
                if d.open
                else "Nominal Asimov. Signal counts removed."
            )
        )
        self.note.setText(
            f"Global hits   {d.peak.hits:,} / {d.peak.n:,}\n95% MC interval   [{d.peak.low:.4g}, {d.peak.high:.4g}]"
        )
        self.defaults()

    def config(self):
        end = self.last.currentIndex()
        return ms.Config(
            int(self.level.currentText()[:-1]),
            int(self.toys.currentText()),
            int(self.seed.text()),
            float(self.target.text()),
            self.first.currentIndex(),
            -1 if end == len(self.d.family) - 1 else end,
            int(self.stride.currentText()),
        )

    def defaults(self):
        self.loading = True
        c = self.d.c
        self.first.setCurrentIndex(c.first)
        self.last.setCurrentIndex(c.last if c.last != -1 else len(self.d.family) - 1)
        for w, text in [
            (self.level, f"{c.level}%"),
            (self.stride, str(c.stride)),
            (self.toys, str(c.toys)),
        ]:
            w.setCurrentText(text)
        self.seed.setText(str(c.seed))
        self.target.setText(str(c.target))
        self.loading = False
        self.changed()
        self.render()

    def details(self):
        if self.dirty or not self.d.open:
            return
        j = self.mass.currentIndex()
        w = Inference(self, initial=self.d.points[j])
        try:
            w.source_label.setText(f"Mass scan  ·  {self.d.x[j]:g} GeV  ·  Local fit")
            w.exec()
        finally:
            w.deleteLater()

    def render(self, *_):
        if self.loading:
            return
        m = self.views.checkedId()
        d = self.d
        i = self.mass.currentIndex()
        p = d.points[i]
        self.deck.setCurrentIndex(int(m == 7))
        self.dataset.setVisible(m == 7)
        self.actions["figure"].setEnabled(m != 7 and not self.dirty)
        self.tag.setText(
            ("RELEASED" if d.open else "BLINDED") + f"   /   {d.c.level}% CL"
        )
        self.put(self.title, plot.TITLES[m])
        gp = d.peak
        peak = f"{d.x[d.winner]:g} GeV"
        score = fmt(gp.z, 4) + " σ" if gp.z is not None else "Unresolved"
        cards = [
            ("MASS", f"{d.x[i]:g} GeV", "Selected point"),
            ("EXPECTED", fmt(p.median, 5), "Median upper μ"),
            ("OBSERVED", fmt(p.upper, 5) if d.open else "Blind", "Upper μ"),
            (
                "GLOBAL Z" if d.open else "GLOBAL TAIL",
                score if d.open else fmt(gp.p, 4),
                ("Peak at " + peak) if d.open else f"Target {d.c.target:g} σ",
            ),
        ]
        if m in (1, 2, 4) and d.open:
            cards[1] = ("LOCAL Z", fmt(p.z, 4) + " σ", "Selected point")
            cards[2] = (
                "GLOBAL p",
                fmt(gp.p, 4) if gp.hits else "0 hits",
                f"{gp.hits:,} / {gp.n:,}",
            )
        for group, row in zip(self.cards, cards, strict=True):
            for w, t in zip(group, row, strict=True):
                self.put(w, t)
        title = f"Expected μ   ±1σ  [{fmt(p.limits[1])}, {fmt(p.limits[3])}]     ±2σ  [{fmt(p.limits[0])}, {fmt(p.limits[4])}]"
        notes = [
            "Select a mass on the curve. The blue line marks μ = 1. Bands are pointwise.",
            "The global statistic is the largest local q₀ on the full applied grid.",
            "Each trial uses the same event counts and auxiliary observations across all masses.",
            "Pearson correlation of q₀ across background trials. Blank cells have zero variance.",
            "The threshold is fixed. Each step includes all tested masses up to that point.",
            "Largest absolute probability difference per mass, including expected quantiles.",
            "Signal at μ = 1 using background-fit parameters. Shared counts have √N errors.",
            "Preview up to 1,000 rows. Export CSV for the full table.",
        ]
        if m in (1, 2, 4):
            title = f"Global p   {fmt(gp.p, 5) if gp.hits else '0 hits'}    ·    95% MC interval   [{fmt(gp.low)}, {fmt(gp.high)}]    ·    Trial factor   {fmt(d.factor)}"
        if m == 3:
            title = f"Selected mass   {d.x[i]:g} GeV    ·    {len(d.x)} × {len(d.x)}    ·    {d.c.toys:,} trials"
        if m == 5:
            title = f"At {d.x[i]:g} GeV    ·    max |Δ| = {fmt(d.errors[i], 5)}"
        warn = (
            "Limits are pointwise. The trials correction applies to discovery only."
            if d.open
            else "Blind design. Global probabilities refer to the chosen target."
        )
        if not d.matched:
            warn = "Check the pyhf comparison before interpreting the scan."
        elif gp.hits in (0, gp.n):
            warn = "Tail at the simulation boundary. Use the finite interval rather than a Z estimate."
        for w, t in [(self.detail, title), (self.hint, notes[m]), (self.warn, warn)]:
            self.put(w, t)
        self.populate(m)

    def inspect(self, event):
        if event.inaxes is not self.ax or event.xdata is None:
            return
        m = self.views.checkedId()
        if m == 3:
            self.mass.setCurrentIndex(
                int(np.clip(round(event.xdata), 0, len(self.d.x) - 1))
            )
            if event.ydata is not None:
                j = int(np.clip(round(event.ydata), 0, len(self.d.x) - 1))
                i = self.mass.currentIndex()
                self.put(
                    self.detail,
                    f"{self.d.x[i]:g} × {self.d.x[j]:g} GeV    ·    ρ = {fmt(self.d.corr[i, j])}",
                )
        elif m in (0, 1, 4, 5):
            self.mass.setCurrentIndex(int(np.argmin(abs(self.d.x - event.xdata))))
