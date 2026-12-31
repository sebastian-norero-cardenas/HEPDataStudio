# SPDX-License-Identifier: GPL-3.0-only
"""Statistical inference in the desktop shell."""

from itertools import islice
from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
    QTableWidgetItem,
)

from .dialogs import StudioDialog
from . import hypothesis as hyp
from . import hypothesis_io as io
from . import hypothesis_plot as plot
from .appearance import light
from .constraint_ui import field, free, small, wrap
from .hypothesis_plot import fmt
from .hypothesis_toys import exact
from .scan_layout import ScanLayout
from .signal_ui import pick, strip
from .style import MINT, SUB, btn, label, line
from .suite_dialogs import AMBER, ERRORS, init, status


def launch(parent, message, workspace=None):
    try:
        dialog = Inference(parent, workspace)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()
    except ERRORS as err:
        status(message, err, True)


class Approval(StudioDialog):
    def __init__(self, parent, prompt=None):
        super().__init__(parent)
        c, _h = init(self, "Release signal regions", "eye", (490, 445))
        d = parent.d
        n = sum(r["role"] == "SR" for r in d.book["regions"]) if prompt is None else 0
        c.addWidget(
            wrap(
                prompt
                or f"Reveal {n} signal region(s) at {d.c.level}% CL. The analysis settings will lock. Saved results will include the observed counts. Keep a separate blind ZIP if needed.",
                AMBER,
            )
        )
        self.name = field("")
        self.reason = pick(list(hyp.REASONS))
        self.token = field("")
        for title, w in (
            ("ANALYST ID", self.name),
            ("REASON", self.reason),
            ("TYPE UNBLIND TO CONFIRM", self.token),
        ):
            c.addWidget(small(title))
            c.addWidget(w)
        self.send = btn(" Release", "eye", kind="primary")
        cancel = btn("Cancel", kind="border")
        self.send.setEnabled(False)
        for w in [self.name, self.token]:
            w.textChanged.connect(
                lambda: self.send.setEnabled(
                    bool(self.name.text().strip()) and self.token.text() == "UNBLIND"
                )
            )
        strip(c, cancel, self.send)
        cancel.clicked.connect(self.reject)
        self.send.clicked.connect(self.accept)


class Inference(ScanLayout):
    def __init__(self, parent, workspace=None, initial=None):
        super().__init__(parent)
        self.incoming = workspace
        col, r, side = self.layout_scan(
            "Statistical Inference",
            "INFERENCE",
            plot.MODES,
            io.KEYS,
            hyp.DEMO,
            (
                "bounds",
                "bars",
                "curves",
                "statistics",
                "columns",
                "hist",
                "check",
                "table",
            ),
        )
        self.level = pick(["90%", "95%", "99%"])
        self.probe = field("1")
        self.toys = pick(["0", "50", "100", "500", "1000", "5000", "50000"])
        self.toys.setEditable(True)
        self.seed = field("47019")
        self.settings = [self.level, self.probe, self.toys, self.seed]
        for title, w in zip(
            [
                "CONFIDENCE LEVEL",
                "TESTED STRENGTH   /   μ",
                "TOYS PER HYPOTHESIS   /   0 = OFF",
                "RANDOM SEED",
            ],
            self.settings,
            strict=True,
        ):
            side.addWidget(small(title))
            side.addWidget(w)
            if w in [self.probe, self.seed]:
                w.textChanged.connect(self.changed)
            else:
                w.currentTextChanged.connect(self.changed)
        self.apply = btn(" Apply", "check", kind="primary")
        self.restore = btn(" Reset", "reset", kind="border")
        strip(side, self.restore, self.apply)
        self.restore.clicked.connect(self.defaults)
        self.apply.clicked.connect(self.calculate)
        side.addWidget(line())
        side.addWidget(small("REFERENCE   /   PYHF"))
        self.reference = wrap("", MINT)
        side.addWidget(self.reference)
        self.context = wrap("", SUB)
        side.addWidget(self.context)
        self.mc = wrap("", AMBER)
        side.addWidget(self.mc)
        side.addStretch()
        self.unlock = btn(" Unblind…", "eye", kind="border", size=36)
        self.unlock.clicked.connect(self.reveal)
        r.addWidget(self.unlock)
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        if initial is not None:
            self.present(initial, None, "Mass scan")
        elif workspace is None:
            self.select(0)
        else:
            self.present(
                hyp.blind(workspace), -1, "Active workspace · previously visible"
            )

    def select(self, i):
        if i < 0:
            return
        try:
            c = hyp.Config(
                probe=(1.4, 1.88, 1.76, 2.48, 2.4, 2.31, 1.44, 2.6)[i],
                toys=50000 if i in (5, 6) else 0,
            )

            def calculate(step):
                return hyp.blind(hyp.example(i), c, step)

            d = (
                self.run_task(calculate)
                if hasattr(self, "d")
                else calculate(lambda i, n: None)
            )
            self.present(d, i, "Synthetic study")
        except ERRORS as exc:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.origin if self.origin is not None else -1)
            status(self.message, exc, True)

    def present(self, d, origin, title):
        self.d = d
        self.origin = origin
        self.sample.setCurrentIndex(origin if origin is not None else -1)
        self.sample.setPlaceholderText("Choose a built-in model")
        self.source_label.setText(
            title + f"   ·   {len(d.e.regions)} channels   ·   {d.e.n} bins"
        )
        self.badge.setText("  " + str(d.c.level) + "% CL   /   CLs")
        self.unlock.setText(" Released" if d.open else " Unblind…")
        for w in self.settings:
            w.setEnabled(not d.open)
        a = d.audit
        self.reference.setText(
            ("Matched" if a["matched"] else "Review required")
            + "   ·   max |Δ| "
            + fmt(a["maximum"], 3)
        )
        status(self.reference, self.reference.text(), not a["matched"])
        self.context.setText(
            (
                "Released by "
                + d.decision.analyst
                + " · "
                + d.decision.reason
                + "\n"
                + d.decision.utc
                + "\nConditional background Asimov."
            )
            if d.open
            else "Signal counts removed. Expected limits use the nominal background. Control counts are checked at release."
        )
        if d.toys:
            t = d.toys[0]
            self.mc.setText(
                f"MC CLs   {fmt(t['cls'])}   ·   95% interval\n[{fmt(t['lower'])}, {fmt(t['upper']) if t['upper'] is not None else 'unbounded'}]"
            )
        else:
            self.mc.setText("No toys selected. This study uses asymptotic CLs.")
        self.defaults()

    def config(self):
        return hyp.Config(
            int(self.level.currentText()[:-1]),
            float(self.probe.text()),
            int(self.toys.currentText()),
            int(self.seed.text()),
        )

    def defaults(self):
        self.loading = True
        c = self.d.c
        self.level.setCurrentText(f"{c.level}%")
        self.probe.setText(str(c.probe))
        self.toys.setCurrentText(str(c.toys))
        self.seed.setText(str(c.seed))
        self.loading = False
        self.changed()
        self.render()

    def changed(self, *_):
        if self.loading:
            return
        try:
            self.dirty = self.config() != self.d.c
        except ValueError:
            self.dirty = True
        self.apply.setEnabled(self.dirty and not self.d.open)
        self.restore.setEnabled(self.dirty)
        self.unlock.setEnabled(not self.d.open and not self.dirty)
        for k, b in self.actions.items():
            b.setEnabled(
                k == "open"
                or not self.dirty
                and (k != "figure" or self.views.checkedId() != 7)
            )
        status(
            self.message,
            "Unapplied settings. Apply or reset to export the current analysis."
            if self.dirty
            else "Observed data included in results."
            if self.d.open
            else "Blind analysis   /   Save the plan before release. Only control counts are retained.",
            self.dirty,
        )

    def calculate(self):
        try:
            c = self.config()
            if (
                c.toys > 1000
                and self.d.e.n > 1
                and QMessageBox.question(
                    self,
                    "Long calculation",
                    f"Run {2 * c.toys:,} simulated datasets with multiple fits each?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            d = self.run_task(lambda step: hyp.blind(self.d.book, c, step))
            self.d = d
            self.present(d, self.origin, self.source_label.text().split("   ·   ")[0])
        except ERRORS as exc:
            status(self.message, exc, True)

    def reveal(self):
        if self.d.open or self.dirty:
            return
        dialog = Approval(self)
        try:
            if not dialog.exec():
                return
            args = (
                dialog.name.text(),
                dialog.reason.currentText(),
                dialog.token.text(),
            )
            if self.origin is None:
                p, _ = QFileDialog.getOpenFileName(
                    self,
                    "Select original unmasked workspace",
                    "",
                    "Model (*.json *.zip *.csv)",
                )
                if not p:
                    return
                book = io.source(Path(p))
                if "inference.json" in book:
                    raise ValueError(
                        "Select the original workspace or event CSV, not an inference ZIP."
                    )
            elif self.origin == -1:
                book = self.incoming
            else:
                book = hyp.example(self.origin)
            d = self.run_task(lambda step: hyp.release(self.d, book, *args, step=step))
            self.present(d, self.origin, self.source_label.text().split("   ·   ")[0])
        except ERRORS as exc:
            status(self.message, exc, True)
        finally:
            dialog.deleteLater()

    def key(self):
        mode = self.views.checkedId()
        return (
            io.KEYS[self.dataset.currentIndex()]
            if mode == 7
            else (
                "scan",
                "limits",
                "scan",
                "discovery",
                "channels",
                "toys",
                "reference",
            )[mode]
        )

    def render(self, *_):
        if self.loading:
            return
        d = self.d
        m = self.views.checkedId()
        self.deck.setCurrentIndex(int(m == 7))
        self.dataset.setVisible(m == 7)
        self.actions["figure"].setEnabled(m != 7 and not self.dirty)
        self.tag.setText(
            ("RELEASED" if d.open else "BLINDED") + f"   /   {d.c.level}% CL"
        )
        self.put(self.title, plot.TITLES[m])
        items = [
            ("EXPECTED", fmt(d.median, 5), "Median upper μ"),
            (
                "OBSERVED",
                fmt(d.upper, 5) if d.open else "Blind",
                "Outside range" if d.open and d.upper is None else "Upper μ",
            ),
            (
                "LOCAL Z",
                fmt(d.z, 4) + " σ" if d.open else "—",
                "p₀ = " + fmt(d.p0, 3) if d.open else "Signal hidden",
            ),
            (
                "CLs   /   μ " + fmt(d.c.probe),
                fmt(d.probe[5 if d.open else 8]),
                "Observed" if d.open else "Expected",
            ),
        ]
        for group, vals in zip(self.cards, items, strict=True):
            for w, t in zip(group, vals, strict=True):
                self.put(w, t)
        exact_test = exact(d)
        title = (
            "Expected μ   ±1σ  ["
            + fmt(d.limits[1])
            + ", "
            + fmt(d.limits[3])
            + "]     ±2σ  ["
            + fmt(d.limits[0])
            + ", "
            + fmt(d.limits[4])
            + "]"
        )
        hints = [
            "Select a point to inspect CLs. The dashed line follows the expected median.",
            "Gold and green show the central 95.45% and 68.27% expected ranges.",
            "Each point fixes μ and profiles all other free coordinates. The test is one-sided.",
            "Local discovery test at μ = 0. No correction for multiple hypotheses.",
            "Bars show the null expectation. Points show visible counts with √N errors.",
            "Inclusive upper tails. The interval accounts for finite simulation counts.",
            "Dashed line at 0.0005. Differences below 10⁻¹² are drawn at that floor.",
            "Preview limited to 1,000 rows. CSV exports the complete selected table.",
        ]
        warn = (
            "Conditional background Asimov after release."
            if d.open
            else "Nominal background Asimov. Signal counts are absent."
        )
        if m == 3 and d.open:
            title = f"Best μ = {fmt(d.mu, 6)}     q₀ = {fmt(d.q0, 6)}     p₀ = {fmt(d.p0, 6)}"
        if m == 5 and d.toys:
            t = d.toys[0]
            title = f"CLs   asymptotic {fmt(d.probe[5 if d.open else 8])}    toys {fmt(t['cls'])}    tails {t['signal_tail']} / {t['background_tail']}"
            if d.open and not t["discovery_tail"]:
                warn = "No simulated discovery tail events. Report the interval in Tables → tails."
        if m == 6:
            title = f"pyhf {d.audit['version']}   /   largest difference = {fmt(d.audit['maximum'], 6)}"
        if exact_test and m in (0, 1, 5):
            warn = f"Exact Poisson   /   upper μ = {fmt(exact_test['limit'], 6)}   ·   CLs = {fmt(exact_test['cls'], 6)} at μ = {d.c.probe:g}"
        if d.open and d.q0 == 0 and m == 3:
            warn = "The asymptotic p₀ is 0.5 at q₀ = 0. Inclusive toy tails count the atom at zero."
        if not d.audit["matched"]:
            warn = "Reference mismatch. Inspect the pyhf table before interpreting these results."
        for w, t in [(self.detail, title), (self.hint, hints[m]), (self.warn, warn)]:
            self.put(w, t)
        if m == 7:
            head, rows = io.data(d, self.key())
            rows = list(islice(rows, 1000))
            t = self.table
            t.clear()
            t.setColumnCount(len(head))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(head)
            for i, row in enumerate(rows):
                for j, v in enumerate(row):
                    item = QTableWidgetItem(
                        "—"
                        if v is None
                        else fmt(v, 7)
                        if isinstance(v, (float, np.floating))
                        else str(v)
                    )
                    item.setToolTip(str(v))
                    t.setItem(i, j, item)
            t.resizeColumnsToContents()
            t.scrollToTop()
        self.timer.start(25)

    def redraw(self):
        if self.loading:
            return
        for w in (
            self.detail,
            self.warn,
            self.hint,
            self.title,
            *(w for group in self.cards for w in group),
        ):
            self.put(w, w.toolTip())
        m = self.views.checkedId()
        if m != 7:
            self.ax = plot.draw(self.fig, self.d, m, light())
            self.canvas.draw()

    def inspect(self, event):
        if (
            event.inaxes is self.ax
            and event.xdata is not None
            and self.views.checkedId() in (0, 2)
        ):
            r = min(self.d.scan, key=lambda r: abs(r[0] - event.xdata))
            self.put(
                self.detail,
                f"μ = {fmt(r[0], 5)}    Expected CLs = {fmt(r[8], 5)}    Observed = {fmt(r[5], 5)}    q = {fmt(r[2])}",
            )

    def action(self, key):
        try:
            if key == "open":
                p, _ = QFileDialog.getOpenFileName(
                    self,
                    "New blind model or inference replay",
                    "",
                    "Workspace (*.json *.zip *.csv)",
                )
                if not p:
                    return
                path = Path(p)
                consent = False
                if path.suffix.lower() == ".zip":
                    item = io.source(path)
                    if "inference.json" in item:
                        rec = hyp.ws.parse(item["inference.json"])
                        if not isinstance(rec, dict):
                            raise ValueError("Invalid study.")
                        if rec.get("decision") is not None:
                            consent = (
                                QMessageBox.question(
                                    self,
                                    "Released data",
                                    "This study contains observed signal counts. Reopen and recalculate?",
                                    QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No,
                                )
                                == QMessageBox.Yes
                            )
                            if not consent:
                                return
                d = self.run_task(lambda step: io.load(path, step, consent))
                self.present(d, None, "Imported model")
                return
            if self.dirty:
                return
            ext, types = {
                "zip": ("zip", "Study (*.zip)"),
                "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
                "csv": ("csv", "Table (*.csv)"),
            }[key]
            state = "released" if self.d.open else "blind"
            p, selected = QFileDialog.getSaveFileName(
                self,
                "Export",
                "Inference-" + state + "-" + self.key() + "." + ext,
                types,
            )
            if not p:
                return
            path = Path(p)
            if not path.suffix:
                path = path.with_suffix(
                    "." + (selected.split("*.")[-1].strip(")") or ext)
                )
            if key == "csv":
                path.write_bytes(io.output(self.d, self.key()))
            elif key == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.views.checkedId())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as exc:
            status(self.message, exc, True)
