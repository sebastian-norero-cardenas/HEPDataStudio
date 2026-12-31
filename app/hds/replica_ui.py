# SPDX-License-Identifier: GPL-3.0-only
"""Inspect ensemble predictions separately from scale and event fluctuations."""

import bisect

import numpy as np
from PySide6.QtWidgets import QCheckBox, QFileDialog, QTableWidgetItem

from . import replica_inputs as inputs
from . import replica_io as io
from . import replica_plot as plot
from .appearance import light
from .constraint_ui import small
from .scale_ui import TheoryDialog, fmt
from .style import btn, stack
from .suite_dialogs import ERRORS, combo, status


def launch(parent, message, source=None):
    try:
        initial = (
            inputs.parse(source.s.name, source.s.raw).run(source.cfg)
            if source
            else None
        )
        d = Replicas(parent, initial)
        try:
            d.exec()
        finally:
            d.deleteLater()
    except ERRORS as exc:
        status(message, exc, True)


class Replicas(TheoryDialog):
    caption = "PDF replicas"
    prefix = "Replicas"
    control = "Control   ·   signed weights"
    inputs = inputs
    io = io
    tabs = (
        ("Bands", "distribution"),
        ("Members", "statistics"),
        ("ρ", "heat"),
        ("Cov", "matrix"),
        ("Bins", "data"),
    )

    def actions(self, h):
        self.total = btn(
            " Total",
            "statistics",
            "Inspect the distribution of integrated predictions",
            "action",
        )
        self.total.clicked.connect(self.integrated)
        h.addWidget(self.total)
        self.ratios_link(h)

    def controls(self, s):
        for j, title in enumerate(plot.TITLES):
            self.views.button(j).setToolTip(title)
            self.views.button(j).setAccessibleName(title)
        s.addWidget(small("PDF BAND   /   REPLICAS ONLY"))
        self.band = combo()
        self.band.addItems(["Mean ± sample σ", "Percentiles   ·   16 to 84"])
        self.band.currentIndexChanged.connect(self.render)
        s.addWidget(self.band)
        row, h = stack(False, 0, 4)
        self.stat = QCheckBox("MC ±1σ")
        self.stat.setChecked(True)
        self.scale = QCheckBox("Scale band")
        for check in (self.stat, self.scale):
            check.toggled.connect(self.render)
            h.addWidget(check)
        s.addWidget(row)
        self.policy = combo()
        self.policy.addItems(["7 scale points", "9 scale points"])
        self.policy.currentIndexChanged.connect(self.draft)
        s.addWidget(self.policy)
        self.scope = combo()
        self.scope.currentIndexChanged.connect(self.render)
        s.addWidget(self.scope)
        self.scope.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "views"):
            compact = self.width() < 980
            for j in (2, 3):
                title = self.tabs[j][0] if compact else plot.TITLES[j]
                self.views.button(j).setText(" " + title)

    def describe(self, s, i, r):
        self.help.setText(
            f"{s.group}   ·   {r.members} replicas\n{len(s.keys):,} events   ·   {s.mode}   /   {r.unit}"
        )
        self.policy.setVisible(bool(s.scales))
        self.scale.setEnabled(bool(s.scales))
        self.scale.setChecked(False)

    def policy_text(self):
        self.t.setToolTip(
            "A strict lower cut applies to every member, including member 0."
        )

    def present(self, r):
        for b in self.links:
            b.setEnabled(True)
        self.r = r
        self.samples[self.active] = r
        self.loading = True
        self.hints()
        self.editing = False
        self.save.setEnabled(True)
        self.deck.setEnabled(True)
        self.apply.setEnabled(False)
        self.focus.clear()
        self.focus.addItem("Highlight a replica")
        for j, k in enumerate(self.s.ids[1:], 1):
            self.focus.addItem(f"R{j}   ·   weight ID {k}")
        self.focus.setEnabled(True)
        self.scope.clear()
        self.scope.addItem("Full selection", -1)
        for i in range(len(r.n)):
            self.scope.addItem(f"{i}   ·   {r.interval(i)}", i)
        self.loading = False
        a = r.summary
        f = r.factor
        items = [
            (
                f"MEMBER 0   /   {r.display}",
                fmt(a["central"] / f),
                f"MC   ± {fmt(a['stat'] / f)}",
            ),
            (
                f"PDF MEAN   /   {r.display}",
                fmt(a["mean"] / f),
                f"Replica σ   {fmt(a['sd'] / f)}",
            ),
            (
                f"PDF MEDIAN   /   {r.display}",
                fmt(a["p50"] / f),
                f"P16–84   {fmt(a['p16'] / f)} – {fmt(a['p84'] / f)}",
            ),
        ]
        for widgets, labels in zip(self.cards, items, strict=True):
            for widget, text in zip(widgets, labels, strict=True):
                widget.setText(text)
                widget.setToolTip(text)
        self.info.setText(
            f"{r.count:,} selected   ·   {r.n[0] + r.n[-1]:,} outside\nTotals include both flow bins."
        )
        self.index = int(r.n[1:-1].argmax()) + 1
        self.cell = (self.index, self.index)
        self.render()

    def view(self):
        return plot.View(
            self.views.checkedId(),
            self.band.currentIndex(),
            self.scale.isChecked(),
            self.stat.isChecked(),
            self.focus.currentIndex(),
            self.scope.currentData(),
        )

    def render(self, *_):
        if self.loading or self.editing or self.r is None:
            return
        v = self.view()
        m = v.mode
        r = self.r
        self.total.setEnabled(True)
        self.scope.setVisible(m == 1)
        self.band.setEnabled(m < 2)
        self.scale.setEnabled(m == 0 and r.scales is not None)
        self.stat.setEnabled(m == 0)
        self.compare.setEnabled(v.member > 0)
        self.compare.setText(
            f" Compare R{v.member} vs central"
            if v.member
            else " Select a replica to compare"
        )
        self.deck.setCurrentIndex(int(m == 4))
        self.figure.setEnabled(m != 4)
        title = plot.TITLES[m]
        suffix = [
            r.s.group,
            self.scope.currentText(),
            "Pearson ρ",
            r.display + "²",
            r.unit,
        ][m]
        self.title.setText(title + "   /   " + suffix)
        if m == 4:
            headers = [
                "Interval",
                "N",
                "Central",
                "MC σ",
                "Mean",
                "PDF σ",
                "P16",
                "P50",
                "P84",
            ]
            if r.scales:
                headers += ["Scale min", "Scale max"]
            if v.member:
                headers += [f"R{v.member}"]
            self.table.setColumnCount(len(headers))
            self.table.setHorizontalHeaderLabels(headers)
            self.table.setRowCount(len(r.n))
            for i in range(len(r.n)):
                row = r.row(i)
                values = [r.interval(i), str(row.pop("count")), *map(fmt, row.values())]
                if r.scales:
                    values.extend([fmt(r.scales.lo[i]), fmt(r.scales.hi[i])])
                if v.member:
                    values.append(fmt(r.y[v.member, i]))
                for j, item in enumerate(values):
                    self.table.setItem(i, j, QTableWidgetItem(item))
            self.table.resizeColumnsToContents()
        else:
            self.redraw()
        self.detail(self.index)
        status(
            self.message,
            [
                "Lower panel   ·   100 × (PDF − central) / |central|   ·   Hatched bins have zero central yield.",
                "Select a yield to highlight the nearest replica. The central member is excluded from the distribution.",
                "Grey cells have undefined correlation. Select a pair to inspect its intervals.",
                "The total variance includes every covariance. The CSV also retains both flow bins.",
                "Statistics use equal replica weights. MC σ refers to member 0.",
            ][m],
        )

    def redraw(self):
        if (
            self.loading
            or self.editing
            or self.r is None
            or self.views.checkedId() == 4
        ):
            return
        self.axes = plot.draw(self.fig, self.r, self.view(), light())
        self.canvas.draw_idle()

    def detail(self, i):
        if self.editing:
            return
        self.index = i
        r = self.r
        f = r.factor
        v = self.view()
        if v.mode in (2, 3):
            a, b = self.cell
            rho = r.corr[a, b]
            self.top.setText(
                f"Bin {a}   {r.interval(a)}     ×     Bin {b}   {r.interval(b)}"
            )
            self.sub.setText(
                f"ρ   {fmt(rho) if np.isfinite(rho) else 'undefined'}     ·     Cov   {fmt(r.cov[a, b] / f**2)} {r.display}²"
            )
        else:
            if v.mode == 4:
                self.table.selectRow(i)
            if v.mode == 1:
                i = v.slot
            name = "Total" if i < 0 else r.interval(i)
            self.top.setText(
                f"{name}   ·   Mean   {fmt(r.mean[i] / f)} ± {fmt(r.sd[i] / f)} {r.display}   ·   PDF"
            )
            extra = (
                f"R{v.member}   {fmt(r.y[v.member, i] / f)}"
                if v.member
                else f"Central   {fmt(r.nom[i] / f)}"
            )
            self.sub.setText(
                f"{extra}   ·   P16–84   [{fmt(r.pct[0, i] / f)}, {fmt(r.pct[2, i] / f)}]"
            )
        for t in (self.top, self.sub):
            t.setToolTip(t.text())

    def integrated(self):
        if self.editing:
            return
        self.scope.setCurrentIndex(0)
        self.views.button(1).click()

    def step_detail(self, step):
        if self.editing:
            return
        m = self.views.checkedId()
        if m == 1:
            self.scope.setCurrentIndex(
                (self.scope.currentIndex() + step) % self.scope.count()
            )
        elif m in (2, 3):
            i, j = self.cell
            n = self.r.cfg.bins
            self.cell = i, 1 + (j - 1 + step) % n
            self.detail(self.index)
        else:
            self.detail((self.index + step) % len(self.r.n))

    def inspect(self, e):
        if self.editing or not e.inaxes or e.xdata is None or e.inaxes not in self.axes:
            return
        v = self.view()
        if v.mode == 0:
            i = bisect.bisect_right(self.r.edges, e.xdata)
            self.detail(i)
            self.loading = True
            self.scope.setCurrentIndex(i + 1)
            self.loading = False
        elif v.mode == 1:
            j = int(
                np.argmin(np.abs(self.r.replicas[:, v.slot] / self.r.factor - e.xdata))
            )
            self.focus.setCurrentIndex(1 + j)
        elif v.mode in (2, 3):
            i, j = round(e.ydata), round(e.xdata)
            if min(i, j) >= 1 and max(i, j) <= self.r.cfg.bins:
                self.cell = (i, j)
                self.detail(self.index)

    def save_plot(self):
        if self.editing or self.views.checkedId() == 4:
            return
        path = QFileDialog.getSaveFileName(
            self,
            "Save replica figure",
            "Replicas.pdf",
            "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)",
        )[0]
        if path:
            try:
                plot.save(path, self.r, self.view())
                status(self.message, "Figure saved.")
            except ERRORS as exc:
                status(self.message, exc, True)
