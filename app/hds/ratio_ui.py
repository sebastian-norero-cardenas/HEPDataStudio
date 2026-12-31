# SPDX-License-Identifier: GPL-3.0-only
"""Linked threshold navigation and spectra for HCS event studies."""

from dataclasses import asdict

import numpy as np
from PySide6.QtWidgets import QCheckBox, QFileDialog, QSizePolicy, QTableWidgetItem

from . import ratio_inputs as inputs
from . import ratio_io as io
from . import ratio_plot as plot
from .appearance import light
from .constraint_ui import field
from .data import number
from .ratios import TITLES, Config
from .scale_ui import TheoryDialog, fmt
from .style import SUB, btn, label, line, stack
from .suite_dialogs import ERRORS, combo, status


def launch(parent, message, prior=None):
    try:
        d = Ratios(parent, io.transfer(prior) if prior else None)
        try:
            d.exec()
        finally:
            d.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


class Ratios(TheoryDialog):
    caption = "Efficiencies & ratios"
    prefix = "Ratios"
    control = "Control   ·   signed events"
    inputs = inputs
    io = io
    allow_uncut = False
    cut_title = "THRESHOLD   /   STRICT >"
    tabs = (
        ("Scan", "curves"),
        ("dσ/dx", "distribution"),
        ("Shape", "statistics"),
        ("Ratio", "matrix"),
    )

    def actions(self, h):
        self.grid = btn(" Table", "data", "View all values for this graph", "action")
        self.grid.setCheckable(True)
        self.grid.clicked.connect(self.render)
        h.addWidget(self.grid)
        self.links.append(self.grid)
        link = btn(
            " Cutflow",
            "filter",
            "Open the applied selection and reference as two strategies",
            "action",
        )

        def open_flow():
            from .cutflow_ui import launch

            if not self.editing:
                launch(self, self.message, self.r)

        link.clicked.connect(open_flow)
        self.links.append(link)
        h.addWidget(link)

    def controls(self, s):
        row, h = stack(False, 0, 5)
        self.mc = QCheckBox("MC")
        self.pdf_layer = QCheckBox("PDF")
        self.scale = QCheckBox("Scale")
        for b in [self.mc, self.pdf_layer, self.scale]:
            b.setChecked(True)
            b.toggled.connect(self.render)
            h.addWidget(b)
        s.addWidget(row)
        row, h = stack(False, 0, 5)
        self.band = combo()
        self.band.addItems(["PDF ±σ", "P16–84"])
        self.band.currentIndexChanged.connect(self.render)
        self.policy = combo()
        self.policy.addItems(["7 scales", "9 scales"])
        self.policy.currentIndexChanged.connect(self.draft)
        h.addWidget(self.band, 1)
        h.addWidget(self.policy, 1)
        s.addWidget(row)
        self.relative = QCheckBox("Compare normalized shapes")
        self.relative.toggled.connect(self.render)
        s.addWidget(self.relative)
        for k in range(4):
            self.views.button(k).setToolTip(TITLES[k])

    def editors(self, s):
        self.compare.setText(" Apply selected threshold")
        self.compare.setToolTip(
            "Inspect a scan point, then use its threshold in all spectra"
        )
        s.addWidget(line())
        self.cut_editor(s)
        self.cut.activated.connect(self.reset_scan)
        bar, b = stack(False, 0, 6)
        b.addWidget(label("Reference >", 12, SUB))
        self.reference = field("")
        self.reference.setPlaceholderText("All events")
        self.reference.setToolTip(
            "Blank uses all events. A number defines the baseline with the same scan variable."
        )
        b.addWidget(self.reference, 1)
        s.addWidget(bar)
        self.reference.textChanged.connect(self.draft)
        bar, b = stack(False, 0, 5)
        self.limits = []
        for nm in ["Scan from", "To", "Steps"]:
            group, v = stack(True, 0, 2)
            x = field("")
            x.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            x.setMinimumWidth(0)
            x.textChanged.connect(self.draft)
            v.addWidget(label(nm, 12, SUB))
            v.addWidget(x)
            self.limits.append(x)
            b.addWidget(group, 1)
        s.addWidget(bar)
        self.histogram_editor(s)

    def reset_scan(self, *_):
        a, b = self.s.scan(self.cut.currentData())
        self.reference.clear()
        self.limits[0].setText(str(a))
        self.limits[1].setText(str(b))
        self.t.setText(str((a + b) / 2))

    def configure(self, cfg):
        a, b, n = [f.text().strip() for f in self.limits]
        ref = self.reference.text().strip()
        return Config(
            **asdict(cfg),
            start=number(a),
            stop=number(b),
            steps=int(n),
            reference=number(ref) if ref else None,
        )

    def policy_text(self):
        self.t.setToolTip(
            "Require x > threshold inside the reference. All plotted cuts are strict."
        )

    def describe(self, s, i, r):
        self.help.setText(
            f"{len(s.keys):,} events   ·   {s.members} replicas   /   {r.unit}"
        )
        self.policy.setVisible(bool(s.scales))
        self.scale.setVisible(bool(s.scales))
        self.pdf_layer.setVisible(bool(s.pdf))
        self.band.setVisible(bool(s.pdf))
        self.reference.setText(
            str(r.cfg.reference) if r.cfg.reference is not None else ""
        )
        for e, v in zip(
            self.limits, (r.cfg.start, r.cfg.stop, r.cfg.steps), strict=True
        ):
            e.setText(str(v))

    def present(self, r):
        self.samples[self.active] = self.r = r
        self.loading = True
        self.hints()
        self.editing = False
        self.apply.setEnabled(False)
        for b in (self.deck, *self.links, self.save, self.focus):
            b.setEnabled(True)
        self.focus.clear()
        self.focus.addItem("Highlight a variation")
        for name, key in r.labels[1:]:
            self.focus.addItem(f"{name}   ·   ID {key}")
        self.focus.setVisible(len(r.labels) > 1)
        self.loading = False
        self.idx = r.index
        self.bin = int(np.argmax(r.n[1:-1]))
        h = r.index

        def pct(a):
            return fmt(a * 100) + "%" if np.isfinite(a) else "Undefined"

        items = [
            (
                "EFFICIENCY" if not r.signed else "WEIGHTED RATIO",
                pct(r.eff.central[h]),
                f"{r.count:,} of {r.base:,} events",
            ),
            (
                "MC   /   SHARED EVENTS",
                f"± {fmt(100 * r.eff.stat[h])} pp"
                if np.isfinite(r.eff.stat[h])
                else "Undefined",
                f"PDF σ   {fmt(100 * r.eff.sd[h])} pp"
                if r.s.members
                else "Fixed normalization",
            ),
            (
                f"SELECTED   /   {r.display}",
                fmt(r.selected[0] / r.factor),
                f"Reference   {fmt(r.total[0] / r.factor)}",
            ),
        ]
        for card, labels in zip(self.cards, items, strict=True):
            for w, t in zip(card, labels, strict=True):
                w.setText(t)
                w.setToolTip(t)
        self.render()

    def view(self):
        k = self.views.checkedId()
        return plot.View(
            4 if k == 3 and self.relative.isChecked() else k,
            self.mc.isChecked(),
            self.pdf_layer.isChecked(),
            self.scale.isChecked(),
            self.band.currentIndex() == 1,
            max(0, self.focus.currentIndex()),
        )

    def render(self, *_):
        if self.loading or self.editing or self.r is None:
            return
        r = self.r
        v = self.view()
        k = v.mode
        s = r.views[k]
        grid = self.grid.isChecked()
        self.grid.setText(" Plot" if grid else " Table")
        self.relative.setVisible(k >= 3)
        self.compare.setVisible(k == 0)
        self.band.setEnabled(v.pdf)
        self.deck.setCurrentIndex(int(grid))
        self.figure.setEnabled(not grid)
        self.title.setText(
            TITLES[k] + "   /   " + r.cfg.cut + f" > {r.cfg.threshold:g}"
        )
        count = int(np.sum(~np.isfinite(s.central)))
        missing = int(((s.bad_pdf > 0) | (s.bad_scale > 0)).sum())
        msg = f"{int(r.n[0] + r.n[-1])} outside spectrum   ·   {count} undefined"
        if missing:
            msg += f"\nIncomplete bands at {missing} points."
        if r.signed:
            msg += "\nSigned yields can exceed 100%."
        self.info.setText(msg)
        if grid:
            header = [
                "Threshold" if not k else "Interval",
                "A",
                "B",
                "Central",
                "MC σ",
                "PDF mean",
                "PDF σ",
                "P16",
                "P50",
                "P84",
                "Scale min",
                "Scale max",
            ]
            if v.member:
                header.append(r.labels[v.member][0])
            self.table.setColumnCount(len(header))
            self.table.setHorizontalHeaderLabels(header)
            self.table.setRowCount(len(s.central))
            for i in range(len(s.central)):
                row = [
                    r.interval(i + 1) if k else fmt(r.thresholds[i]),
                    str(r.n[i + 1] if k else r.accepted[i]),
                    str(r.reference_n[i + 1] if k else r.base),
                ]
                row.extend(fmt(x) if x is not None else "—" for x in s.row(i).values())
                if v.member:
                    row.append(fmt(s.y[v.member, i]))
                for j, x in enumerate(row):
                    self.table.setItem(i, j, QTableWidgetItem(x))
            self.table.resizeColumnsToContents()
        else:
            self.redraw()
        self.detail(self.bin if k else self.idx)
        status(
            self.message,
            "Table   ·   Raw units, unscaled fractions. A = selected events, B = reference."
            if grid
            else [
                "Select a threshold on the curve. Apply it to the spectra. Errors are in percentage points (pp).",
                "Selected and reference per unit of x. The lower panel compares their yields.",
                "Each shape integrates to one over visible bins. The lower panel compares their shapes.",
                "A / B in each interval. The dashed guide is the integrated ratio. Hatched bins have no resolved denominator.",
                "Each spectrum is normalized separately before division. Hatching marks undefined ratios.",
            ][k],
        )

    def redraw(self):
        if self.loading or self.editing or self.r is None or self.grid.isChecked():
            return
        self.axes = plot.draw(self.fig, self.r, self.view(), light())
        self.cursor = [
            a.axvline(0, color="#ea879d", alpha=0.85, lw=1, ls=":", visible=False)
            for a in self.axes
            if a
        ]
        self.mark()

    def mark(self):
        if self.grid.isChecked():
            return
        scan = self.view().mode == 0
        x = self.r.thresholds[self.idx] if scan else self.r.locations[self.bin]
        for artist in self.cursor:
            artist.set_xdata([x, x])
            artist.set_visible(not scan or self.idx != self.r.index)
        self.canvas.draw_idle()

    def detail(self, i):
        if self.editing or i < 0:
            return
        r = self.r
        v = self.view()
        k = v.mode
        if k:
            self.bin = i
        else:
            self.idx = i
        self.compare.setEnabled(not k and self.idx != r.index)
        self.compare.setText(
            f" Use threshold  {r.thresholds[self.idx]:.6g}"
            if self.idx != r.index
            else " Applied threshold"
        )
        y = r.views[k]
        factor = 100 if k == 0 else 1 / r.factor if k == 1 else 1.0
        label = r.interval(i + 1) if k else f"Cut > {r.thresholds[i]:.6g}"
        self.top.setText(
            f"{label}   ·   {fmt(y.central[i] * factor)} {plot.axis_unit(r, k)}   ·   MC ± {fmt(factor * y.stat[i])}"
        )
        parts = []
        if r.s.members:
            parts.append(f"PDF σ {fmt(factor * y.sd[i])}")
        if r.s.scales:
            parts.append(f"Scale [{fmt(y.low[i] * factor)}, {fmt(y.high[i] * factor)}]")
        if v.member:
            parts.append(f"{r.labels[v.member][0]}  {fmt(y.y[v.member, i] * factor)}")
        if not np.isfinite(y.central[i]):
            parts.insert(0, "Zero or unresolved denominator")
        if y.bad_pdf[i] or y.bad_scale[i]:
            parts.append(f"Invalid PDF / scale   {y.bad_pdf[i]} / {y.bad_scale[i]}")
        self.sub.setText("   ·   ".join(parts) or "Nominal weights")
        for w in (self.top, self.sub):
            w.setToolTip(w.text())
        if self.grid.isChecked():
            self.table.selectRow(i)
        else:
            self.mark()

    def step_detail(self, step):
        if not self.editing:
            k = self.view().mode
            self.detail(
                ((self.bin if k else self.idx) + step) % len(self.r.views[k].central)
            )

    def inspect(self, e):
        if self.editing or not e.inaxes or e.inaxes not in self.axes or e.xdata is None:
            return
        x = self.r.locations if self.view().mode else self.r.thresholds
        self.detail(int(np.argmin(abs(x - e.xdata))))

    def review(self):
        if self.editing:
            return
        self.t.setText(str(self.r.thresholds[self.idx]))
        self.commit()

    def save_plot(self):
        if self.editing or self.grid.isChecked():
            return
        path = QFileDialog.getSaveFileName(
            self,
            "Save ratio figure",
            "Ratios.pdf",
            "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)",
        )[0]
        if path:
            try:
                plot.save(path, self.r, self.view())
                status(self.message, "Figure saved.")
            except ERRORS as exc:
                status(self.message, exc, True)
