# SPDX-License-Identifier: GPL-3.0-only
"""Statistical workspace for Suite studies."""

from itertools import islice
from pathlib import Path

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from . import workspace as sy
from . import workspace_io as io
from . import workspace_plot as plot
from .appearance import light
from .center import panel as metric_panel
from .constraint_ui import free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .search_task import SearchDialog
from .signal_ui import pick, strip, tabs
from .style import LAV, MINT, SUB, TEXT, btn, label, stack
from .suite_dialogs import AMBER, ERRORS, status


def launch(parent, message):
    try:
        w = Builder(parent)
        try:
            w.exec()
        finally:
            w.deleteLater()
    except ERRORS as ex:
        status(message, ex, True)


def pct(x):
    return "—" if x is None else f"{100 * x:.2f}%"


class Builder(SearchDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.loading = True
        self.pool = {}
        self.ax = None
        col, top = workbench(self, "Statistical Workspace", (1490, 925))
        top.addStretch()
        self.actions = {}
        for k, name, icon, hint in (
            ("open", "Open", "folder", "Import pyhf JSON, event CSV or HDS ZIP"),
            (
                "json",
                "JSON",
                "download",
                "Export fitted channels only. No validation observations or event IDs.",
            ),
            ("csv", "CSV", "table", "Export current numerical table"),
            ("figure", "Figure", "download", "Save PDF, SVG or PNG"),
            (
                "zip",
                "Save ZIP",
                "save",
                "Save the full project, including the original event CSV when available",
            ),
        ):
            w = btn(" " + name, icon, hint, "primary" if k == "zip" else "border")
            top.addWidget(w)
            self.actions[k] = w
            w.clicked.connect(lambda checked=False, key=k: self.action(key))
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        center, left = stack(True, 0, 9)
        row.addWidget(center, 1)
        self.views = tabs(self, left, plot.MODES, self.render)
        bar, h = stack(False, 0, 7)
        left.addWidget(bar)
        self.cards = []
        for color in (LAV, MINT, AMBER, TEXT):
            box, l = metric_panel(color, True, (12, 10, 12, 10), 4)
            group = [
                free(label("", size, ink, bold))
                for size, ink, bold in (
                    (11, SUB, True),
                    (21, color, True),
                    (12, TEXT, False),
                )
            ]
            for w in group:
                l.addWidget(w)
            h.addWidget(box, 1)
            self.cards.append(group)
        pane, c = stack(True, (12, 10, 12, 9), 6, "card")
        left.addWidget(pane, 1)
        head, h = stack(False, 0, 6)
        c.addWidget(head)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.compare = QCheckBox("Show pre-fit")
        self.compare.setChecked(True)
        self.compare.toggled.connect(self.render)

        self.dataset = pick(list(io.KEYS))
        self.dataset.currentIndexChanged.connect(self.render)
        h.addWidget(self.dataset)
        h.addWidget(self.compare)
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
        box, l = stack(True, (12, 11, 12, 11), 6, "card")
        left.addWidget(box)
        self.detail = free(label("", 13, TEXT, True))
        self.tip = free(label("", 12, MINT))
        self.warn = free(label("", 12, AMBER))
        for w in (self.detail, self.tip, self.warn):
            l.addWidget(w)
        right, r = stack(True, (12, 11, 12, 11), 8, "card")
        right.setFixedWidth(338)
        self.workbench.place(row, right, right)

        r.addWidget(self.workbench.section("Model"))
        self.sample = pick(list(sy.DEMOS))
        self.sample.activated.connect(self.select)
        r.addWidget(self.sample)
        self.new = btn(" New", "page", "Start from a minimal editable model", "border")
        self.edit = btn(
            " Edit model",
            "composer",
            "Edit regions, processes and modifiers",
            "primary",
        )
        strip(r, self.new, self.edit)
        self.edit.clicked.connect(lambda: self.editor(False))
        self.new.clicked.connect(lambda: self.editor(True))
        self.infer = btn(
            " Statistical Inference",
            "bounds",
            "Test this model with the signal counts projected out",
            "border",
        )
        self.infer.clicked.connect(self.open_inference)
        r.addWidget(self.infer)
        self.region = pick([])
        r.addWidget(small("REGION"))
        r.addWidget(self.region)
        self.region.currentIndexChanged.connect(self.render)
        sc = QScrollArea()
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box, l = stack(True, (0, 5, 5, 6), 9)
        sc.setWidget(box)
        r.addWidget(sc, 1)
        self.parts = wrap("", TEXT)
        self.audit = wrap("", MINT)
        self.checks = wrap("", AMBER)
        for key, w in [
            ("PROCESS   /   FITTED EVENTS", self.parts),
            ("REFERENCE   /   PYHF", self.audit),
            ("EVENT OVERLAP", self.checks),
        ]:
            l.addWidget(small(key))
            l.addWidget(w)
        l.addWidget(
            wrap(
                "JSON includes fitted channels only. Save ZIP to keep validation, roles and any original event IDs.",
                SUB,
            )
        )
        l.addStretch()
        self.message = free(label("", 12, MINT))
        col.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.redraw)
        self.select(0)

    def open_inference(self):
        from .hypothesis_ui import launch

        launch(self, self.message, self.d.book)

    def editor(self, new):
        from .workspace_editor import Editor

        dialog = Editor(self, None if new else self.d)
        try:
            if dialog.exec() and dialog.result_study:
                self.add(dialog.result_study, "Custom model")
        finally:
            dialog.deleteLater()

    def add(self, d, title):
        index = self.sample.count()
        self.sample.addItem(str(index + 1) + "  ·  " + title[:32])
        self.pool[index] = d
        self.present(index)

    def select(self, i):
        from .workspace_fit import Study

        try:
            if i not in self.pool:

                def build(step):
                    return Study(*sy.example(i), step=step)

                self.pool[i] = (
                    self.run_task(build)
                    if hasattr(self, "d")
                    else build(lambda i, n: None)
                )
            self.present(i)
        except ERRORS as ex:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(self.current)
            status(self.message, ex, True)

    def present(self, i):
        self.loading = True
        self.current = i
        self.d = d = self.pool[i]
        self.sample.setCurrentIndex(i)
        self.region.clear()
        for r in d.book["regions"]:
            self.region.addItem(
                r["name"]
                + "   ·   "
                + r["role"]
                + ("   /   held out" if r["role"] == "VR" else "   /   fit")
            )
        a = d.audit
        self.audit.setText(
            f"pyhf {a['version']}   ·   "
            + ("Matched" if a["status"] == "matched" else "Review required")
            + (
                f"\nBest fit   {a['mu']:.7g}    ·    |Δμ|   {a['mu_error']:.2g}"
                if a["mu"] is not None
                else ""
            )
            + f"\nMax Δ profile error   {a['delta_error']:.2g}"
        )
        self.checks.setText(
            f"{d.events:,} unique rows   ·   No duplicates by source and event ID."
            if d.events
            else "Unknown   ·   Histograms have no event IDs. Verify that the samples are disjoint."
        )
        self.loading = False
        status(
            self.message,
            f"Model   /   {d.book['measurement']}    ·    {d.e.n} fitted bins    ·    {len(d.e.y) - d.e.n} held-out bins    ·    {len(d.e.active)} floating coordinates incl. validation",
        )
        self.render()

    def put(self, w, text):
        w.setToolTip(text)
        w.setText(text)

    def view(self):
        return (
            self.views.checkedId(),
            self.region.currentIndex(),
            self.compare.isChecked(),
        )

    def key(self):
        m = self.views.checkedId()
        return (
            io.KEYS[self.dataset.currentIndex()]
            if m == 7
            else (
                "spectra",
                "regions",
                "sources",
                "parameters",
                "profile",
                "correlations",
                "pyhf",
            )[m]
        )

    def render(self, *a):
        if self.loading:
            return
        d = self.d
        m, j, _ = self.view()
        reg = d.book["regions"][j]
        name = reg["name"]
        s = d.e.spans[name]
        self.dataset.setVisible(m == 7)
        self.compare.setVisible(m == 0)
        self.deck.setCurrentIndex(int(m == 7))
        self.actions["figure"].setEnabled(m != 7)
        self.put(
            self.title, plot.TITLES[m] + ("    /    " + name if m in (0, 2, 3) else "")
        )
        self.parts.setText(
            "\n".join(
                f"{p['name']}    ·    {sum(d.after[name, p['name']]):,.2f}"
                for p in reg["samples"]
            )
        )
        a = d.audit
        groups = d.book["regions"]
        mc = sum(t in ("shapesys", "staterror") for t in d.e.types)
        cards = [
            (
                "STRENGTH   /   " + d.book["poi"],
                f"{d.mu:.4f}",
                f"[{d.low:.3f}, {d.high:.3f}]",
            ),
            (
                "CHANNELS",
                str(len(d.spec["channels"])),
                f"{sum(r['role'] == 'VR' for r in groups)} held out",
            ),
            ("COORDINATES", str(len(d.best)), f"{mc} MC incl. VR"),
            (
                "PYHF   /   |Δμ|",
                f"{a['mu_error']:.2g}" if a["mu_error"] is not None else "—",
                a["status"].capitalize(),
            ),
        ]
        for w, vals in zip(self.cards, cards):
            for tag, t in zip(w, vals):
                self.put(tag, t)
        other = 0
        for r in groups:
            if r["role"] == "VR":
                other += 1
        info = [
            (
                f"{reg['role']}    /    Data {d.e.y[s].sum():,.2f}    ·    Fit {d.post[s].sum():,.2f} ± {d.prediction[s, s].sum() ** 0.5:.2f}",
                "The band is model uncertainty. Data bars show √N. Click a bin for details.",
            ),
            (
                f"{len(groups)} regions    ·    {other} validation regions excluded from the fit",
                "Integrated fitted templates and observed counts. See Tables for the full breakdown.",
            ),
            (
                "Teal   free scale     ·     Violet   normsys     ·     Gold   histosys     ·     Blue   staterror     ·     Pink   shapesys",
                "Matching names share a parameter. First 12 processes and modifiers shown. See Sources for all links.",
            ),
            (
                "Input MC error relative to nominal yield",
                "First eight affected processes. Bins with zero nominal yield are undefined. Gaussian or Poisson constraints enter the fit.",
            ),
            (
                f"Interval at Δ = 1    ·    [{d.low:.5g}, {d.high:.5g}]",
                "Open circles are pyhf refits at the HDS endpoints. The profile respects the configured rate limits.",
            ),
            (
                "Local correlations from expected information",
                "Up to 12 global coordinates shown. See Tables for the complete matrix, including MC statistics.",
            ),
            (
                f"HDS    {d.mu:.8f}    ·    pyhf    "
                + (f"{a['mu']:.8f}" if a["mu"] is not None else "unavailable"),
                f"Maximum relative prediction difference {a['mean_error']:.3g}   ·   Profile difference {a['delta_error']:.3g}",
            ),
            (
                "CSV exports the complete table.",
                "Preview limited to the first 1,000 rows. The pyhf table compares the two profile endpoints.",
            ),
        ]
        self.put(self.detail, info[m][0])
        self.put(self.tip, info[m][1])
        warn = (
            "External refit not matched. Review the model."
            if a["status"] != "matched"
            else "Bound reached. Interpret local errors with care."
            if d.bound or d.left or d.right
            else "Validation is a prediction only."
            if reg["role"] == "VR"
            else "Bare JSON preserves the likelihood. ZIP also preserves the full study."
        )
        self.put(self.warn, warn)
        if m == 7:
            head, rows = io.data(d, self.key())
            rows = list(islice(rows, 1000))
            t = self.table
            t.clear()
            t.setColumnCount(len(head))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(head)
            for i, row in enumerate(rows):
                for j, x in enumerate(row):
                    item = QTableWidgetItem(
                        "—"
                        if x is None
                        else f"{x:.6g}"
                        if isinstance(x, (float, np.floating))
                        else str(x)
                    )
                    item.setToolTip(str(x))
                    t.setItem(i, j, item)
            t.resizeColumnsToContents()
            t.scrollToTop()
        self.timer.start(15)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start(90)

    def redraw(self):
        if self.loading:
            return
        for w in (
            self.title,
            self.detail,
            self.tip,
            self.warn,
            *(w for group in self.cards for w in group),
        ):
            w.setText(w.fontMetrics().elidedText(w.toolTip(), Qt.ElideRight, w.width()))
        if self.views.checkedId() != 7:
            self.ax = plot.draw(self.fig, self.d, self.view(), light())
            self.canvas.draw()

    def inspect(self, event):
        if self.ax is None or event.inaxes is not self.ax or event.xdata is None:
            return
        if self.views.checkedId() == 0:
            d = self.d
            r = d.book["regions"][self.region.currentIndex()]
            s = d.e.spans[r["name"]]
            i = round(event.xdata) - 1
            if 0 <= i < s.stop - s.start:
                k = s.start + i
                self.put(
                    self.detail,
                    f"Bin {i + 1}   ·   Data {d.e.y[k]:.3g}   ·   Pre-fit {d.pre[k]:.3f}   ·   Post-fit {d.post[k]:.3f} ± {d.band[k]:.3f}",
                )

    def action(self, key):
        try:
            if key == "open":
                p, _ = QFileDialog.getOpenFileName(
                    self,
                    "Open model or event ledger",
                    "",
                    "Workspace (*.json *.csv *.zip)",
                )
                if not p:
                    return
                path = Path(p)
                d = self.run_task(lambda step: io.load(path, step))
                self.add(d, path.stem)
                if path.suffix.lower() == ".json":
                    status(
                        self.message,
                        "Imported all JSON channels for fitting. Review the inferred roles before editing.",
                        True,
                    )
                return
            ext, filters = {
                "json": ("json", "pyhf workspace (*.json)"),
                "csv": ("csv", "Table (*.csv)"),
                "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
                "zip": ("zip", "Study (*.zip)"),
            }[key]
            p, choice = QFileDialog.getSaveFileName(
                self, "Export", "Workspace-" + self.key() + "." + ext, filters
            )
            if not p:
                return
            path = Path(p)
            if not path.suffix:
                path = path.with_suffix(
                    "." + (choice.split("*.")[-1].strip(")") or ext)
                )
            if key == "json":
                path.write_bytes(io.encode(self.d.spec))
            elif key == "csv":
                path.write_bytes(io.output(self.d, self.key()))
            elif key == "zip":
                io.save(path, self.d)
            else:
                plot.save(path, self.d, self.view())
            status(self.message, "Saved   /   " + path.name)
        except ERRORS as ex:
            status(self.message, ex, True)
