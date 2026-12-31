# SPDX-License-Identifier: GPL-3.0-only
"""Blind design, paired calibration and signal interpolation controls."""

import numpy as np
from PySide6.QtCore import QTimer

from . import morph as ms
from . import morph_io as io
from . import morph_plot as plot
from .constraint_ui import field, free, small, wrap
from .family_ui import FamilyDialog
from .hypothesis_plot import fmt
from .signal_ui import pick, strip
from .style import MINT, SUB, btn, label, line
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message):
    try:
        w = Morph(parent)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


from .mass_ui import MassScan


class Morph(FamilyDialog):
    engine, files, chart, archive = ms, io, plot, "morph.json"
    fit_hint = "Open the complete mass scan after release."

    def __init__(self, parent=None, initial=None):
        super().__init__(parent)
        col, r, side = self.layout_scan(
            "Signal Morphing",
            "SIGNAL",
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
        self.fit = btn(" Mass scan", "profile", kind="border")
        self.fit.clicked.connect(self.details)
        side.addWidget(small("SELECTED MASS   /   GeV"))
        strip(side, self.mass, self.fit)
        side.addWidget(line())
        self.budget = field("17")
        self.tolerance = field("0.4")
        self.include = field("")
        self.include.setPlaceholderText("Optional")
        self.toys = field("4096")
        self.seed = field("48026")
        self.target = field("2")
        self.settings = [
            self.budget,
            self.tolerance,
            self.include,
            self.target,
            self.toys,
            self.seed,
        ]
        for title, a, b in [
            ("MAX POINTS   /   GAP TARGET", self.budget, self.tolerance),
            ("ADD MASS   /   TEST Z", self.include, self.target),
            ("NULL TRIALS   /   SEED", self.toys, self.seed),
        ]:
            side.addWidget(small(title))
            strip(side, a, b)
        self.tolerance.setToolTip(
            "Stop at a neighbour distance below this value (0 to 1)."
        )
        self.include.setToolTip(
            "Reserve one slot for a specific intermediate mass in GeV."
        )
        for w in self.settings:
            w.textChanged.connect(self.changed)
        self.apply = btn(" Apply", "check", kind="primary")
        self.restore = btn(" Reset", "reset", kind="border")
        strip(side, self.restore, self.apply)
        self.apply.clicked.connect(self.calculate)
        self.restore.clicked.connect(self.defaults)
        side.addWidget(line())
        side.addWidget(small("VALIDATION   /   NEXT MC"))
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

    def current_model(self):
        return self.d.model

    def announce(self):
        return f"Reveal the shared signal counts for {len(self.d.x)} hypotheses. Grid settings and trials will lock. The residual envelope is diagnostic only. Save a separate blind ZIP first."

    def present(self, d, origin):
        self.loading = True
        self.d, self.origin = d, origin
        self.sample.setCurrentIndex(-1 if origin is None else origin)
        self.sample.setPlaceholderText("Imported templates")
        self.source_label.setText(
            f"{len(d.m)} anchors   ·   {len(d.x) - len(d.m)} interpolated   ·   {len(d.centers)} bins"
        )
        self.mass.clear()
        self.mass.addItems([f"{x:.10g}" for x in d.x])
        focus = d.c.include if d.c.include is not None else d.queue[0]["candidate"]
        self.mass.setCurrentIndex(int(np.argmin(abs(d.x - focus))))
        self.badge.setText("  Quantile transport")
        self.unlock.setText(" Released" if d.open else " Unblind…")
        for w in self.settings:
            w.setEnabled(not d.open)
        status(
            self.reference,
            ("pyhf matched" if d.matched else "Check pyhf") + f"   ·   {len(d.x)} fits",
            not d.matched,
        )
        self.context.setText(
            f"Max holdout TV   {d.worst['tv']:.2%}\nMax yield error   {d.rate_error:.2%}\nLargest grid gap   {d.remaining:.3f}"
        )
        self.note.setText(
            f"Simulate next   {d.queue[0]['candidate']:g} GeV\n"
            + (
                "Gap target reached"
                if d.remaining <= d.c.tolerance
                else "Gap target unmet"
            )
        )
        self.defaults()

    def config(self):
        return ms.Config(
            int(self.budget.text()),
            float(self.tolerance.text()),
            float(self.include.text()) if self.include.text().strip() else None,
            int(self.toys.text()),
            int(self.seed.text()),
            float(self.target.text()),
            self.d.c.level,
        )

    def defaults(self):
        self.loading = True
        c = self.d.c
        for w, x in zip(
            self.settings,
            [c.budget, c.tolerance, c.include, c.target, c.toys, c.seed],
            strict=True,
        ):
            w.setText(str(x) if x is not None else "")
        self.loading = False
        self.changed()
        self.render()

    def details(self):
        if self.dirty or not self.d.open:
            return
        w = MassScan(self, initial=self.d.scan)
        try:
            w.mass.setCurrentIndex(self.mass.currentIndex())
            w.exec()
        finally:
            w.deleteLater()

    def render(self, *_):
        if self.loading:
            return
        d = self.d
        i = self.mass.currentIndex()
        m = self.views.checkedId()
        p = d.pred[i]
        self.deck.setCurrentIndex(int(m == 7))
        self.dataset.setVisible(m == 7)
        self.actions["figure"].setEnabled(m != 7 and not self.dirty)
        self.tag.setText(
            ("RELEASED" if d.open else "BLINDED") + f"   /   {len(d.x)} MASSES"
        )
        self.put(self.title, plot.TITLES[m])
        cards = [
            ("MASS", f"{p.mass:g} GeV", "Simulated" if d.anchor[i] else "Interpolated"),
            ("YIELD", f"{p.y.sum():.4g}", "Selected events"),
            (
                "EFFICIENCY",
                f"{p.eff:.2%}" if p.eff else "—",
                "Selection at μ = 1" if p.eff else "No production data",
            ),
            ("HOLDOUT TV", f"{d.worst['tv']:.2%}", f"Max at {d.worst['mass']:g} GeV"),
        ]
        title = f"Signal centroid   {p.y @ d.centers / p.y.sum():.5g}    ·    Shape TV vs vertical   {ms.tv(p.y, p.vertical):.2%}"
        if not d.anchor[i]:
            title += f"    ·    Anchors   {p.left:g} and {p.right:g} GeV"
        if m == 3:
            r = d.loo[int(np.argmin(abs(d.m[1:-1] - p.mass)))]
            title = f"Rebuilt from {r['left']:g} and {r['right']:g} GeV    ·    Signed centroid shift   {r['shift']:.4g}"
            cards = [
                ("OMITTED", f"{r['mass']:g} GeV", "Nearest interior anchor"),
                ("TRANSPORT", f"{r['tv']:.2%}", "Shape TV"),
                ("VERTICAL", f"{r['vertical_tv']:.2%}", "Shape TV"),
                ("YIELD", f"{r['yield_rel']:+.2%}", "Relative error"),
            ]
        if m == 5:
            title = f"{len(d.m)} anchors   →   {len(d.x)} grid points    ·    Max distance   {d.remaining:.3f}    ·    Target   {d.c.tolerance:g}"
        if m == 6:
            title = f"At Z = {d.scan.threshold**0.5:.4g} σ    ·    {d.extra} extra crossings    ·    Refined 95% MC interval   [{d.peak.low:.4g}, {d.peak.high:.4g}]"
            cards = [
                ("TRIALS", f"{d.c.toys:,}", "Shared null"),
                ("ANCHOR p", fmt(d.base_tail.p, 4), "Own threshold"),
                ("ANCHOR p", fmt(d.common.p, 4), "Refined threshold"),
                ("REFINED p", fmt(d.peak.p, 4), f"{d.peak.hits:,} exceedances"),
            ]
        for group, row in zip(self.cards, cards, strict=True):
            for w, t in zip(group, row, strict=True):
                self.put(w, t)
        notes = [
            "Choose a mass or request an intermediate point before release.",
            "Production is log-linear and efficiency is linear."
            if d.prod
            else "Without production data, selected yields are interpolated linearly.",
            "Click a mass on the curve. Each efficiency is selected yield divided by production."
            if d.prod
            else "Include production at every anchor to evaluate efficiencies.",
            "Choose an interior anchor. The prediction uses only its two neighbours.",
            "Holdouts, yield and within-bin slope. Diagnostic only, without a coverage guarantee.",
            "The largest gap is split first. New templates always come from original anchors.",
            "Both grids use the same fluctuated data. The vertical line marks the refined threshold.",
            "Preview up to 1,000 rows. Export CSV for all rows.",
        ]
        warn = (
            "Check shape or rate changes before inference."
            if max(d.rate_error, d.worst["tv"]) > 0.1
            else "Interpolation uncertainty is excluded from the likelihood."
        )
        if not d.matched:
            warn = "Check pyhf before interpreting the scan."
        elif m == 6 and d.peak.hits in (0, d.c.toys):
            warn = "Simulation boundary. Use the finite interval."
        for w, t in [(self.detail, title), (self.hint, notes[m]), (self.warn, warn)]:
            self.put(w, t)
        self.populate(m)

    def inspect(self, event):
        if (
            event.inaxes is self.ax
            and event.xdata is not None
            and self.views.checkedId() in (1, 2, 5)
        ):
            self.mass.setCurrentIndex(int(np.argmin(abs(self.d.x - event.xdata))))
