# SPDX-License-Identifier: GPL-3.0-only
"""Descriptive statistics on the selected rows, independent of plot state."""

import math
import statistics as stats
from collections import Counter
from datetime import date
from itertools import combinations
from pathlib import Path

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QGridLayout,
    QHeaderView,
    QLineEdit,
    QTableView,
    QVBoxLayout,
)

from .dialogs import StudioDialog
from . import results
from .adaptive_io import csv_bytes
from .constraint_ui import combo, free
from .scans import coefficient
from .style import MINT, SUB, TEXT, btn, font, label, stack

MODES = ("Numeric", "Categories & dates", "Pearson pairs")
NUM = (
    "Column",
    "Selected",
    "Finite",
    "Missing",
    "Infinite",
    "Mean",
    "Std dev",
    "Variance",
    "Min",
    "Q1",
    "Median",
    "Q3",
    "Max",
    "ddof",
)
CAT = (
    "Column",
    "Selected",
    "Valid",
    "Missing",
    "Distinct",
    "First mode",
    "Frequency",
    "Tied modes",
    "ISO start",
    "ISO end",
)
PAIR = ("X", "Y", "Selected", "Pairs", "Pearson r")


def quartile(a, j):
    i, r = divmod((len(a) - 1) * j, 4)
    if not r:
        return a[i]
    x, y = a[i], a[i + 1]
    if x == y:
        return x
    if x < 0 < y:
        return x * (1 - r / 4) + y * (r / 4)
    return x + (y - x) * r / 4


def quartile_decimal(a, j):
    from decimal import Decimal

    i, r = divmod((len(a) - 1) * j, 4)
    if not r:
        return a[i]
    return Decimal((4 - r) * a[i] + r * a[i + 1]) / 4


def numeric(s, ddof=1):
    if ddof not in (0, 1):
        raise ValueError("Use a sample or population denominator.")
    for key in s.src.numeric.columns:
        v = s.src.values(key)[s.ids]
        is_int = key in s.src.integers
        a = (
            sorted(s.src.integers[key].gather(s.ids).drop_nulls().to_list())
            if is_int
            else sorted(v[np.isfinite(v)].tolist())
        )
        mean = stats.mean(a) if a else None
        var = std = None
        if len(a) > ddof:
            try:
                var = (stats.variance if ddof else stats.pvariance)(a)
            except OverflowError:
                var = math.inf
            try:
                std = (stats.stdev if ddof else stats.pstdev)(a)
            except OverflowError:
                std = math.inf
        summary = [quartile(a, j) for j in range(5)] if a else [None] * 5
        if is_int and a and max(abs(a[0]), abs(a[-1])) >= 2**53:
            from decimal import Decimal, localcontext

            with localcontext() as ctx:
                ctx.prec = 45
                mean = Decimal(sum(a)) / len(a)
                summary = [quartile_decimal(a, j) for j in range(5)]
        yield [
            key,
            len(v),
            len(a),
            len(v) - len(a) if is_int else int(np.isnan(v).sum()),
            int(np.isinf(v).sum()),
            mean,
            std,
            var,
            *summary,
            ddof,
        ]


def categories(s):
    for key in s.src.raw.columns:
        if key in s.src.numeric.columns:
            continue
        col = s.src.labels.get(key, s.src.raw[key])
        counts = Counter(v for v in col.gather(s.ids).to_list() if v and v.strip())
        freq = max(counts.values(), default=0)
        modes = [v for v, n in counts.items() if n == freq]
        dates = []
        for v in counts:
            try:
                d = date.fromisoformat(v)
            except ValueError:
                break
            if d.isoformat() != v:
                break
            dates.append(v)
        if len(dates) != len(counts):
            dates = []
        if s.src.recipe:
            kind = s.src.profile[s.src.raw.columns.index(key)][1]
            dates = list(counts) if kind in ("Date", "DateTime") else []
        yield [
            key,
            len(s.ids),
            counts.total(),
            len(s.ids) - counts.total(),
            len(counts),
            modes[0] if modes else None,
            freq,
            len(modes),
            min(dates, default=None),
            max(dates, default=None),
        ]


def pairs(s):
    fields = s.src.numeric.columns
    if len(fields) > 128:
        raise ValueError("Use Scans for selected pairs above 128 numeric columns.")

    def centered(k):
        if k not in s.src.integers:
            return s.src.values(k)[s.ids]
        col = s.src.integers[k].gather(s.ids).to_list()
        origin = next((v for v in col if v is not None), 0)
        return np.asarray(
            [x - origin if x is not None else np.nan for x in col], dtype=float
        )

    vectors = {k: centered(k) for k in fields}
    for a, b in combinations(fields, 2):
        x, y = vectors[a], vectors[b]
        keep = np.isfinite(x) & np.isfinite(y)
        yield [a, b, len(x), int(keep.sum()), coefficient(x[keep], y[keep], "Pearson")]


ROOT_INDEX = QModelIndex()


class Values(QAbstractTableModel):
    def __init__(self, headers, data):
        super().__init__()
        self.headers = headers
        self.rows = list(data)

    def rowCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, i, o, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and o == Qt.Horizontal:
            return self.headers[i]

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        v = self.rows[idx.row()][idx.column()]
        if role == Qt.TextAlignmentRole:
            return int(
                Qt.AlignVCenter
                | (Qt.AlignLeft if isinstance(v, str) else Qt.AlignRight)
            )
        if role == Qt.UserRole:
            return str(v) if v is not None else ""
        if role == Qt.DisplayRole:
            return "—" if v is None else f"{v:.8g}" if isinstance(v, float) else str(v)


class Summary(StudioDialog):
    def __init__(self, s, parent, embedded=False):
        super().__init__(parent)
        self.s = s
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self.embedded = embedded
        self.setWindowTitle("Selection summary   /   HEP Data Studio")
        self.resize(1460, 680)
        self._compact = None
        self._two_rows = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)
        self.title = free(label("Selection summary", 19, TEXT, True))
        self.title.setVisible(not embedded)
        self.controls = QGridLayout()
        self.controls.setHorizontalSpacing(10)
        self.controls.setVerticalSpacing(7)
        self.mode = combo(MODES)
        self.den = combo(["Sample  ·  N − 1", "Population  ·  N"])
        self.mode.setFixedWidth(163 if embedded else 190)
        self.den.setFixedWidth(164)
        self.save = btn(" Export CSV", "download", "Full precision", "primary", 33)
        self.save.clicked.connect(self.write)
        self.reload = btn(
            "" if embedded else " Refresh", "reset",
            "Refresh from the current selection", size=31,
        )
        self.reload.clicked.connect(self.refresh)
        self._arrange_controls()
        outer.addLayout(self.controls)
        self.note = free(label("", 13, MINT))
        outer.addWidget(self.note)
        self.table = QTableView()
        self.table.setObjectName("studyGrid")
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setFont(font(12, True))
        self.table.horizontalHeader().setFixedHeight(34)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.verticalHeader().hide()
        self.table.setFont(font(13))
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        outer.addWidget(self.table, 1)
        self.full = QLineEdit()
        self.full.setReadOnly(True)
        self.full.setMinimumHeight(33)
        detail, line = stack(False, 0, 10)
        self.cell = free(label("Value", 12, SUB, True))
        self.cell.setMinimumWidth(88)
        self.cell.setMaximumWidth(245)
        line.addWidget(self.cell, 1)
        line.addWidget(self.full, 2)
        outer.addWidget(detail)
        self.tip = free(label("", 12, SUB))
        outer.addWidget(self.tip)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.den.currentIndexChanged.connect(self.refresh)
        if not s.src.numeric.width:
            self.mode.setCurrentIndex(1)
        else:
            self.refresh()

    def refresh(self):
        self.origin = results.identity(self.s)
        mode = self.mode.currentIndex()
        self.den.setVisible(mode == 0)
        cols = (NUM, CAT, PAIR)[mode]
        try:
            self.values = Values(
                cols,
                (
                    numeric(self.s, 1 - self.den.currentIndex()),
                    categories(self.s),
                    pairs(self.s),
                )[mode],
            )
            status = (
                "Finite values per column   ·   Linear quartiles   ·   Blank and NaN are missing",
                "Categories and booleans   ·   ISO dates and timestamps   ·   Zoned values in UTC",
                "Finite pairs on original scales   ·   A constant or fewer than two pairs gives an undefined coefficient",
            )[mode]
        except ValueError as e:
            self.values = Values(cols, [])
            status = str(e)
        self._compact = None
        self._vertical = None
        if mode != 2 and 0 < len(self.values.rows) <= 6:
            # Preserve the original model and CSV. Only the presentation pivots.
            self._vertical = Values(
                ["Statistic", *(row[0] for row in self.values.rows)],
                ([name, *(row[i] for row in self.values.rows)]
                 for i, name in enumerate(cols[1:], 1)),
            )
        self.full.clear()
        self.cell.setText("Value")
        self._display(False)
        self._wide_width = self.table.horizontalHeader().length() + 46
        self._adapt()
        self.save.setEnabled(bool(self.values.rows))
        self.note.setText(
            f"{len(self.s.ids):,} / {self.s.src.size:,} selected    ·    {len(self.values.rows):,} results    ·    {self.s.src.path.name}"
        )
        self.tip.setText(status)

    def _arrange_controls(self):
        small = self.width() < (610 if self.embedded else 815)
        if small == self._two_rows:
            return
        self._two_rows = small
        grid = self.controls
        while grid.count():
            grid.takeAt(0)
        for col in range(6):
            grid.setColumnStretch(col, 0)
        if small:
            grid.addWidget(self.title, 0, 0)
            grid.addWidget(self.save, 0, 1)
            grid.addWidget(self.reload, 0, 2)
            grid.setColumnStretch(0, 1)
            grid.addWidget(self.mode, 1, 0)
            grid.addWidget(self.den, 1, 1, 1, 2, Qt.AlignRight)
        else:
            grid.addWidget(self.title, 0, 0)
            grid.setColumnStretch(0, 1)
            for col, widget in enumerate((self.mode, self.den, self.save, self.reload), 1):
                grid.addWidget(widget, 0, col)

    def _display(self, compact):
        if self._compact == compact:
            return
        old = self.table.currentIndex()
        r, c = old.row(), old.column()
        reset = self._compact is None
        self._compact = compact
        model = self._vertical if compact else self.values
        previous = self.table.selectionModel()
        self.table.setModel(model)
        if previous is not None:
            previous.deleteLater()
        self.table.selectionModel().currentChanged.connect(self.inspect)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        self.table.resizeColumnsToContents()
        for j in range(model.columnCount()):
            self.table.setColumnWidth(j, min(310, max(self.table.columnWidth(j) + 5, 62)))
        if compact and self.table.width() > 130 * model.columnCount():
            header.setSectionResizeMode(QHeaderView.Stretch)
        if model.rowCount():
            if reset or r < 0:
                idx = model.index(0, 0)
            else:
                idx = model.index(max(0, c - 1), r + 1)
            self.table.setCurrentIndex(idx)

    def _adapt(self):
        self._arrange_controls()
        if hasattr(self, "_wide_width"):
            compact = self._vertical is not None and self.width() < self._wide_width
            self._display(compact)
            if compact:
                header = self.table.horizontalHeader()
                stretch = self.width() - 46 >= 130 * header.count()
                header.setSectionResizeMode(QHeaderView.Stretch if stretch else QHeaderView.Interactive)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "controls"):
            self._adapt()

    def preferred_size(self, maximum):
        width = min(1490, max(960, self._wide_width + 12))
        compact = self._vertical is not None and min(width, maximum.width()) < self._wide_width
        model = self._vertical if compact else self.values
        extra = 50 if maximum.width() < 815 else 0
        return QSize(width, min(740, max(320, 232 + extra + 32 * model.rowCount())))

    def inspect(self, idx, _prev):
        if idx.isValid():
            self.full.setText(idx.data(Qt.UserRole))
            model = idx.model()
            name = model.headers[idx.column()]
            field = str(model.rows[idx.row()][0])
            if self._compact:
                name, field = field, name
            caption = f"{field}  ·  {name}" if idx.column() else name
            self.cell.setText(caption)
            self.cell.setToolTip(caption)

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy) and self.table.hasFocus():
            QApplication.clipboard().setText(self.full.text())
            return
        super().keyPressEvent(e)

    def spec(self):
        return {"mode": self.mode.currentIndex(), "ddof": 1 - self.den.currentIndex()}

    def current(self):
        if self.origin != results.identity(self.s):
            raise ValueError(
                "The study or selection changed. Refresh before exporting."
            )
        if not self.values.rows:
            raise ValueError("No values in this summary.")
        return csv_bytes(self.values.headers, self.values.rows)

    def write(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export summary", "summary.csv", "CSV (*.csv)"
        )
        if not path:
            self.tip.setText("Cancelled. Selection and previous exports retained.")
            return
        try:
            if Path(path).suffix.lower() != ".csv":
                raise ValueError("Choose a new .csv file.")
            data = self.current()
            results.new_file(path, lambda p: p.write_bytes(data))
            self.tip.setText("Saved   ·   " + path)
        except (ValueError, OSError) as e:
            self.tip.setText(str(e))
            self.tip.setToolTip(str(e))
