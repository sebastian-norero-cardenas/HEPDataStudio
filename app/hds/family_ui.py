# SPDX-License-Identifier: GPL-3.0-only
"""Common lifecycle and table export for discrete search dialogs."""

from itertools import islice
from pathlib import Path

import numpy as np
from PySide6.QtWidgets import QFileDialog, QMessageBox, QTableWidgetItem

from . import workspace as ws
from .appearance import light
from .hypothesis_plot import fmt
from .hypothesis_ui import Approval
from .scan_layout import ScanLayout
from .suite_dialogs import ERRORS, status


class FamilyDialog(ScanLayout):
    """Shared lifecycle for the discrete search and signal interpolation."""

    def current_model(self):
        return self.d.family

    def announce(self):
        return f"Reveal the signal counts shared by all {len(self.d.x)} mass points. The mass range, stride and trial plan will lock. Save a separate blind ZIP first."

    def changed(self, *_):
        if self.loading:
            return
        try:
            self.dirty = self.config() != self.d.c
        except ValueError:
            self.dirty = True
        self.restore.setEnabled(self.dirty)
        self.apply.setEnabled(self.dirty and not self.d.open)
        self.unlock.setEnabled(not self.dirty and not self.d.open)
        self.fit.setEnabled(not self.dirty and self.d.open)
        self.fit.setToolTip(self.fit_hint)
        for k, w in self.actions.items():
            w.setEnabled(
                k == "open"
                or not self.dirty
                and (k != "figure" or self.views.checkedId() != 7)
            )
        status(
            self.message,
            "Pending changes. Apply or reset before export."
            if self.dirty
            else "Locked search. Global calibration uses the selected grid only."
            if self.d.open
            else "Blind design   /   Set the grid before release. Save a blind ZIP to preserve the plan.",
            self.dirty,
        )

    def select(self, i):
        if i < 0:
            return
        try:
            f = self.engine.example(i)
            d = (
                self.run_task(lambda step: self.engine.blind(f, step=step))
                if hasattr(self, "d")
                else self.engine.blind(f)
            )
            self.present(d, i)
        except ERRORS as exc:
            if not hasattr(self, "d"):
                raise
            self.sample.setCurrentIndex(-1 if self.origin is None else self.origin)
            status(self.message, exc, True)

    def calculate(self):
        if self.d.open:
            return
        try:
            c = self.config()
            d = self.run_task(
                lambda step: self.engine.blind(self.current_model(), c, step)
            )
            self.present(d, self.origin)
        except ERRORS as exc:
            status(self.message, exc, True)

    def reveal(self):
        if self.dirty or self.d.open:
            return
        a = Approval(self, self.announce())
        try:
            if not a.exec():
                return
            args = (a.name.text(), a.reason.currentText(), a.token.text())
            if self.origin is None:
                path, _ = QFileDialog.getOpenFileName(
                    self, "Choose the original family", "", "Source (*.csv *.json)"
                )
                if not path:
                    return
                f = self.files.source(Path(path))
            else:
                f = self.engine.example(self.origin)
            d = self.run_task(lambda step: self.engine.release(self.d, f, *args, step))
            self.present(d, self.origin)
        except ERRORS as exc:
            status(self.message, exc, True)
        finally:
            a.deleteLater()

    def key(self):
        j = self.views.checkedId()
        return self.dataset.currentText() if j == 7 else self.files.KEYS[j]

    def populate(self, m):
        d = self.d
        if m == 7:
            header, rows = self.files.data(d, self.key())
            t = self.table
            rows = list(islice(rows, 1000))
            t.clear()
            t.setColumnCount(len(header))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(list(map(str, header)))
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
        self.timer.start(20)

    def redraw(self):
        if self.loading:
            return
        for w in (
            self.title,
            self.hint,
            self.detail,
            self.warn,
            *(w for g in self.cards for w in g),
        ):
            self.put(w, w.toolTip())
        m = self.views.checkedId()
        if m != 7:
            self.ax = self.chart.draw(
                self.fig, self.d, m, self.mass.currentIndex(), light()
            )
            self.canvas.draw()

    def action(self, key):
        try:
            if key == "open":
                path, _ = QFileDialog.getOpenFileName(
                    self,
                    "Open signal templates or a saved study",
                    "",
                    "Search (*.csv *.json *.zip)",
                )
                if not path:
                    return
                item = self.files.source(Path(path))
                consent = False
                if isinstance(item, dict) and self.archive in item:
                    rec = ws.parse(item[self.archive])
                    if not isinstance(rec, dict):
                        raise ValueError("Invalid archive.")
                    if rec.get("decision") is not None:
                        consent = (
                            QMessageBox.question(
                                self,
                                "Released analysis",
                                "Reopen the stored signal counts and recalculate all masses?",
                                QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No,
                            )
                            == QMessageBox.Yes
                        )
                        if not consent:
                            return
                d = self.run_task(lambda step: self.files.reopen(item, step, consent))
                self.present(d, None)
                return
            if self.dirty:
                return
            ext, types = {
                "zip": ("zip", "Scan (*.zip)"),
                "csv": ("csv", "Table (*.csv)"),
                "figure": ("pdf", "PDF (*.pdf);;SVG (*.svg);;PNG (*.png)"),
            }[key]
            state = "released" if self.d.open else "blind"
            path, sel = QFileDialog.getSaveFileName(
                self,
                "Export",
                f"{type(self).__name__}-{state}-{self.key()}.{ext}",
                types,
            )
            if not path:
                return
            p = Path(path)
            if not p.suffix:
                p = p.with_suffix("." + (sel.split("*.")[-1].strip(")") or ext))
            if key == "zip":
                self.files.save(p, self.d)
            elif key == "csv":
                p.write_bytes(self.files.output(self.d, self.key()))
            else:
                self.chart.save(
                    p, self.d, self.views.checkedId(), self.mass.currentIndex()
                )
            status(self.message, "Saved   /   " + p.name)
        except ERRORS as exc:
            status(self.message, exc, True)
