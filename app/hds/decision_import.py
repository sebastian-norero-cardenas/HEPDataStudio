# SPDX-License-Identifier: GPL-3.0-only
"""Choose a typed HEPData slice before it can participate in a decision."""

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .dialogs import StudioDialog
from .constraint_ui import combo, field, free, small, wrap
from .constraints import MODES, UNITS
from .data import Study, read_csv
from .decisions import KINDS, Mapping, Reference, assess_rule, count, unit
from .hepdata import Slice, as_csv, extract, parse
from .style import MINT, SUB, TEXT, btn, label, line, stack


class TableDialog(StudioDialog):
    def __init__(self, parent, file, raw, existing=None):
        super().__init__(parent)
        self.setWindowTitle("HEPData   ·   Local table")
        avail = self.screen().availableGeometry()
        self.resize(min(1060, avail.width() - 44), min(745, avail.height() - 60))
        self.s = parent.s
        self.file = file
        self.raw = raw
        self.tab = t = parse(file, raw)
        self.busy = True
        self.result_rule = self.study = None
        c = existing.mapping if existing else None
        sel = existing.selection if existing else Slice()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(10)
        layout.addWidget(label("Import local table", 20, TEXT, True))
        layout.addWidget(
            free(
                label(
                    f"{file}    ·    {t.kind}    ·    {len(t.xs[0].values):,} rows",
                    12,
                    SUB,
                )
            )
        )
        layout.addWidget(line())
        area = QHBoxLayout()
        layout.addLayout(area, 1)
        side = QScrollArea()
        side.setFixedWidth(383)
        side.setWidgetResizable(True)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.addWidget(side)
        form, self.grid = stack(True, (4, 6, 13, 10), 7)
        side.setWidget(form)
        g = self.grid
        self.rows = {}
        self.all = []

        def entry(title, w):
            row, l = stack(False, 0, 5)
            lab = label(title, 12, SUB)
            lab.setFixedWidth(102)
            lab.setToolTip(title)
            l.addWidget(lab)
            l.addWidget(w, 1)
            g.addWidget(row)
            self.rows[w] = row
            self.all.append(w)
            return w

        def columns(vs):
            return [f"{j + 1}  ·  {v.title}" for j, v in enumerate(vs)]

        g.addWidget(small("01    TABLE COORDINATES"))
        self.x = entry("Abscissa", combo(columns(t.xs)))
        self.y = entry("Ordinate", combo(columns(t.ys)))
        self.x.setCurrentIndex(sel.x)
        self.y.setCurrentIndex(sel.y)
        self.fixed = []
        for i, v in enumerate(t.xs):
            b = entry(f"Fix X{i + 1}", combo())
            b.setToolTip(v.title)
            self.fixed.append(b)
        g.addWidget(line())
        g.addWidget(small("02    PHYSICAL BOUNDARY"))
        self.kind = entry("Use as", combo(KINDS, c.kind if c else None))
        self.error = entry("Band from", combo())
        self.other = entry("Upper Y", combo(columns(t.ys)))
        self.mode = entry(
            "Interpolation",
            combo(
                (*MODES, "Bins"),
                c.mode if c else "Bins" if "low" in t.xs[0].values[0] else "Linear",
            ),
        )
        self.edge = QCheckBox("Accept points on the boundary")
        self.edge.setChecked(c.boundary if c else True)
        g.addWidget(self.edge)
        self.window = entry(
            "Window", field(", ".join(str(v) for v in c.window) if c else "")
        )
        self.window.setPlaceholderText("Optional xmin, xmax, ymin, ymax")
        self.rx = entry("Table X unit", combo(UNITS))
        self.ry = entry("Table Y unit", combo(UNITS))
        g.addWidget(line())
        g.addWidget(small("03    STUDY COORDINATES"))
        names = self.s.src.numeric.columns
        plan = self.s.decisions
        self.sx = entry("Study X", combo(names, c.x if c else plan.px))
        self.xu = entry("Study X unit", combo(UNITS, c.xu if c else None))
        self.sy = entry("Study Y", combo(names, c.y if c else plan.py))
        self.yu = entry("Study Y unit", combo(UNITS, c.yu if c else None))
        self.weight = entry(
            "Fraction", combo(("None", *names), c.weight if c and c.weight else None)
        )
        self.gate = entry(
            "Flag = 1", combo(("None", *names), c.gate if c and c.gate else None)
        )
        g.addWidget(line())
        g.addWidget(small("04    PROVENANCE"))
        self.name = entry("Rule name", field(c.name if c else Path(file).stem[:65]))
        self.ref = entry(
            "Citation",
            field(
                c.citation
                if c
                else str(t.meta.get("doi") or t.meta.get("table_doi") or "")
            ),
        )
        self.ref.setPlaceholderText("Reference, DOI or exercise ID")
        self.note = entry("Assumptions", field(c.note if c else ""))
        g.addStretch()
        main, l = stack(True, (10, 6, 4, 0), 9)
        area.addWidget(main, 1)
        self.title = free(label("", 15, TEXT, True))
        self.metadata = wrap()
        self.metadata.setMaximumHeight(70)
        self.meta_btn = btn(
            " Metadata", "library", "View all qualifiers and fixed axes", "border", 29
        )
        self.meta_btn.clicked.connect(self.metadata_dialog)
        row, z = stack(False, 0, 6)
        z.addWidget(self.title, 1)
        z.addWidget(self.meta_btn)
        l.addWidget(row)
        l.addWidget(self.metadata)
        self.grid_view = QTableWidget(0, 7)
        self.grid_view.setHorizontalHeaderLabels(
            ["Row", "X", "Left", "Right", "Y", "Lower", "Upper"]
        )
        self.grid_view.verticalHeader().hide()
        self.grid_view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.grid_view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid_view.horizontalHeader().setDefaultSectionSize(76)
        self.grid_view.setColumnWidth(0, 48)
        self.grid_view.horizontalHeader().setStretchLastSection(True)
        l.addWidget(self.grid_view, 1)
        self.hint = wrap()
        self.summary = wrap("", MINT)
        l.addWidget(self.hint)
        l.addWidget(self.summary)
        self.warning = wrap("", "#ffb58f")
        layout.addWidget(self.warning)
        row, z = stack(False, 0, 7)
        cancel = btn("Cancel", kind="border")
        cancel.clicked.connect(self.reject)
        z.addWidget(cancel)
        z.addStretch()
        self.data = btn(
            " Open slice as data",
            "table",
            "Create a new study with these coordinates",
            "border",
        )
        self.data.clicked.connect(self.as_data)
        z.addWidget(self.data)
        self.commit = btn(
            " Apply rule" if c else " Add rule", "check", "Evaluate and add", "primary"
        )
        self.commit.clicked.connect(self.accept_rule)
        z.addWidget(self.commit)
        layout.addWidget(row)
        for w in self.all:
            if hasattr(w, "currentIndexChanged"):
                w.currentIndexChanged.connect(lambda _, item=w: self.change(item))
            else:
                w.textChanged.connect(self.preview)
        self.edge.toggled.connect(self.preview)
        self.axes(sel)
        self.components(sel)
        if c:
            self.rx.setCurrentText(c.rx)
            self.ry.setCurrentText(c.ry)
        else:
            self.xu.setCurrentText(self.rx.currentText())
            self.yu.setCurrentText(self.ry.currentText())
        self.busy = False
        self.change(None)

    def metadata_dialog(self):
        from PySide6.QtWidgets import QPlainTextEdit

        d = StudioDialog(self)
        d.setWindowTitle("Table metadata")
        d.resize(min(610, self.width() - 25), min(480, self.height() - 25))
        l = QVBoxLayout(d)
        data = QPlainTextEdit()
        data.setReadOnly(True)
        data.setPlainText(
            json.dumps(
                {
                    "metadata": self.tab.meta,
                    "independent": [a.title for a in self.tab.xs],
                    "dependent": [
                        {
                            "variable": a.title,
                            "qualifiers": a.qualifiers,
                            "errors": a.errors,
                        }
                        for a in self.tab.ys
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        l.addWidget(data)
        d.exec()

    def axes(self, sel):
        vals = dict(sel.fixed)
        for i, w in enumerate(self.fixed):
            self.rows[w].setVisible(i != sel.x)
            if i == sel.x:
                continue
            if not w.count():
                for v in self.tab.choices(i):
                    w.addItem(v, v)
            if i in vals:
                w.setCurrentIndex(w.findData(vals[i]))
        self.rx.setCurrentText(unit(self.tab.xs[sel.x].units) or "1")

    def components(self, sel):
        self.error.clear()
        y = self.tab.ys[sel.y]
        for name in y.errors:
            self.error.addItem(name, name)
        if len(self.tab.ys) > 1:
            self.error.addItem("Two Y variables", "")
        if sel.error or sel.second >= 0:
            self.error.setCurrentIndex(self.error.findData(sel.error))
        self.other.setCurrentIndex(sel.second if sel.second >= 0 else int(sel.y == 0))
        self.ry.setCurrentText(unit(y.units) or "1")

    def change(self, sender):
        if self.busy:
            return
        self.busy = True
        if sender is self.x:
            self.axes(Slice(self.x.currentIndex()))
            self.xu.setCurrentText(self.rx.currentText())
        if sender is self.y:
            self.components(Slice(y=self.y.currentIndex()))
            self.yu.setCurrentText(self.ry.currentText())
        polygon = self.kind.currentIndex() >= 4
        band = self.kind.currentIndex() in (2, 3)
        if polygon:
            self.mode.setCurrentText("Linear")
        self.rows[self.window].setVisible(polygon)
        self.rows[self.mode].setVisible(not polygon)
        self.rows[self.error].setVisible(band)
        self.rows[self.other].setVisible(band and self.error.currentData() == "")
        self.hint.setText(
            "First ring is the shell. A missing Y starts an interior hole. A blank window evaluates the entire plane."
            if polygon
            else "Bins use the left edge and exclude the right edge, except at the final bin. Gaps stay unknown."
            if self.mode.currentText() == "Bins"
            else "The table order defines the segments. Missing values break the line. No extrapolation."
        )
        self.busy = False
        self.preview()

    def selection(self):
        i = self.x.currentIndex()
        band = self.kind.currentIndex() in (2, 3)
        if band and not self.error.count():
            raise ValueError("Choose Y with errors or a pair of Y variables.")
        err = self.error.currentData() if band else ""
        return Slice(
            i,
            self.y.currentIndex(),
            tuple((j, w.currentData()) for j, w in enumerate(self.fixed) if j != i),
            err,
            self.other.currentIndex() if band and not err else -1,
        )

    def preview(self, *_):
        if self.busy:
            return
        self.commit.setEnabled(False)
        self.data.setEnabled(False)
        self.pending = None
        self.warning.clear()
        self.summary.clear()
        self.grid_view.setRowCount(0)
        y = self.tab.ys[self.y.currentIndex()]
        self.title.setText(y.title)
        details = "   ·   ".join(
            f"{q.get('name', '')} {q.get('value', '')} {q.get('units', '')}".strip()
            for q in y.qualifiers
        )
        self.metadata.setText(details or "No qualifiers supplied")
        self.metadata.setToolTip(details)
        try:
            sel = self.selection()
            self.points = extract(self.tab, sel)
            self.data.setEnabled(True)
            self.grid_view.setRowCount(min(len(self.points), 200))
            for i, p in enumerate(self.points[:200]):
                for j, v in enumerate(vars(p).values()):
                    item = QTableWidgetItem("—" if v is None else f"{v:.7g}")
                    item.setToolTip(str(v) if v is not None else "Not available")
                    self.grid_view.setItem(i, j, item)
            self.summary.setText(
                f"{len(self.points):,} rows   ·   Preview of the first {min(len(self.points), 200)}"
            )

            def choice(w):
                return w.currentText() if w.currentIndex() > 0 else ""

            vals = (
                tuple(float(k) for k in self.window.text().split(","))
                if self.kind.currentIndex() >= 4 and self.window.text().strip()
                else ()
            )
            m = Mapping(
                self.name.text().strip(),
                self.sx.currentText(),
                self.sy.currentText(),
                self.xu.currentText(),
                self.yu.currentText(),
                self.rx.currentText(),
                self.ry.currentText(),
                self.ref.text().strip(),
                self.kind.currentText(),
                self.mode.currentText(),
                self.edge.isChecked(),
                choice(self.weight),
                choice(self.gate),
                vals,
                self.note.text().strip(),
            )
            rule = Reference(self.file, self.raw, sel, m)
            a, b, c = count(assess_rule(self.s, rule).state)
            self.summary.setText(
                self.summary.text()
                + f"\n{a:,} pass    ·    {b:,} fail    ·    {c:,} unknown"
            )
            self.pending = rule
            self.commit.setEnabled(True)
        except Exception as e:  # noqa: BLE001 - draft invalid, leave dialog open
            self.warning.setText(str(e)[:270])

    def accept_rule(self):
        if self.pending:
            self.result_rule = self.pending
            self.accept()

    def as_data(self):
        try:
            self.study = Study(
                read_csv(Path(Path(self.file).stem + "_slice.csv"), as_csv(self.points))
            )
            self.study.x = "x"
            self.study.y = next(
                (
                    k
                    for k in ("y", "lower", "upper", "x")
                    if k in self.study.src.numeric.columns
                ),
                "x",
            )
            self.study.refresh()
            self.study.page = 1
            self.accept()
        except Exception as e:  # noqa: BLE001 - input errors stay in the preview
            self.warning.setText(str(e))
