# SPDX-License-Identifier: GPL-3.0-only
"""Interactive match configuration and virtual, source-addressable audit table."""

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from .dialogs import StudioDialog
from .center import Mark, Title
from .center import panel as metric_panel
from .inspector import Inspector
from .match_plot import GOLD, render
from .matching import (
    CONFLICT,
    MISSING,
    MODES,
    ONLY,
    PAIR,
    RULES,
    Match,
    Recipe,
    automatic,
    original,
)
from .observable_plot import fmt
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    label,
    line,
    stack,
    symbol,
)

WARN = "#ff9aa5"
ROOT_INDEX = QModelIndex()


def flex(w):
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return w


def combo(hint):
    w = Combo()
    w.setFixedHeight(33)
    w.setAccessibleName(hint)
    w.setToolTip(hint)
    return w


def set_items(box, items, value=None, none=None):
    box.blockSignals(True)
    box.clear()
    if none is not None:
        box.addItem(none, None)
    for item in items:
        box.addItem(item if item else "(empty)", item)
    box.setCurrentIndex(max(0, box.findData(value)))
    box.blockSignals(False)


class Audit(QAbstractTableModel):
    headers = ("Row A", "Row B", "Key", "Value A", "Value B", "B / A", "Status")

    def __init__(self, m, rows, parent):
        super().__init__(parent)
        self.m = m
        self.rows = rows

    def rowCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, i, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.headers[i]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return
        r = self.rows[index.row()]
        c = index.column()
        m = self.m
        reason = m.explanation(r)
        if role == Qt.ForegroundRole:
            if c == 6:
                return QColor(
                    WARN
                    if r.status in CONFLICT
                    else MINT
                    if reason in ("Comparable", PAIR)
                    else GOLD
                )
            return QColor([LAV, MINT, SUB, TEXT, TEXT, GOLD][c])
        if role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return
        if c in (0, 1):
            val = r.locations[c]
            return str(val) if val is not None else "—"
        if c == 2:
            if m.key(r) is None:
                return "Empty component"
            val = "  ·  ".join(m.key(r))
            return (
                val
                if len(val) < 21 or role == Qt.ToolTipRole
                else val[:9] + "…" + val[-8:]
            )
        if c == 6:
            return reason
        if c == 5:
            if r not in m.lookup:
                return "—"
            x = m.ratio[m.lookup[r]]
            return str(x) if role == Qt.ToolTipRole and np.isfinite(x) else fmt(x)
        src, key, i = (m.a, m.spec.left, r.a) if c == 3 else (m.b, m.spec.right, r.b)
        if key is None or i is None:
            return "—"
        if role == Qt.ToolTipRole:
            return src.raw.item(i, key) or "Blank"
        val = src.numeric.item(i, key)
        return fmt(val) if val is not None else "—"


class Detail(StudioDialog):
    def __init__(self, m, r, parent):
        super().__init__(parent)
        self.setWindowTitle("Match   /   Original records")
        self.resize(min(1030, parent.width() - 45), min(650, parent.height() - 38))
        body, root = stack(True, 15, 9)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(body)
        w, h = stack(False, 0, 12)
        h.addWidget(label("Original records", 19, TEXT, True))
        h.addWidget(label(m.explanation(r), 13, MINT if r.status == PAIR else GOLD))
        h.addStretch()
        close = btn(" Close", "close", "Close", kind="border")
        close.clicked.connect(self.accept)
        h.addWidget(close)
        root.addWidget(w)
        pair, l = stack(False, 0, 12)
        root.addWidget(pair, 1)
        for tag, src, i, color in (("A", m.a, r.a, LAV), ("B", m.b, r.b, MINT)):
            col, v = stack(True, 8, 8, "card")
            l.addWidget(col, 1)
            title = f"{tag}    {src.path.name}   /   " + (
                f"Row {i + 1:,}" if i is not None else "No record"
            )
            v.addWidget(flex(label(title, 13, color, True)))
            box = QTableWidget(0, 2)
            box.setHorizontalHeaderLabels(["Name", "Original text"])
            box.verticalHeader().hide()
            box.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
            box.setColumnWidth(0, 145)
            box.setEditTriggers(QAbstractItemView.NoEditTriggers)
            box.setAlternatingRowColors(True)
            box.setShowGrid(False)
            keys = {k[int(tag == "B")] for k in m.spec.keys}
            if i is not None:
                fields = list(
                    dict.fromkeys(
                        [k[int(tag == "B")] for k in m.spec.keys] + src.raw.columns
                    )
                )
                box.setRowCount(len(fields))
                for n, key in enumerate(fields):
                    for j, value in enumerate((key, src.raw.item(i, key))):
                        item = QTableWidgetItem(value)
                        if key in keys:
                            item.setForeground(QColor(color))
                        item.setToolTip(value)
                        box.setItem(n, j, item)
            box.cellDoubleClicked.connect(
                lambda row, c, t=box: QGuiApplication.clipboard().setText(
                    t.item(row, c).text()
                )
            )
            v.addWidget(box, 1)
        root.addWidget(label("Double-click a cell to copy its complete text", 12, SUB))


class MatchView(QWidget):
    create = Signal(object)
    message = Signal(str)
    open_csv = Signal(int)

    def __init__(self, menu):
        super().__init__()
        self.sources = []
        self.active = (None, None)
        self.m = None
        self.axes = None
        self.marker = []
        self.mode = 0
        self.quiet = True
        self.sizing = QTimer(self)
        self.sizing.setSingleShot(True)
        self.sizing.timeout.connect(self.draw)
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        self.side = Inspector(7)
        col = self.side.form
        self.side.set_panel_width(298)
        layout.addWidget(self.side)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner, self.form = stack(True, (16, 14, 16, 12), 9)
        scroll.setWidget(inner)
        col.addWidget(scroll)
        self.source_panel(menu)
        main, self.body = stack(True, (19, 14, 19, 0), 11)
        layout.insertWidget(0, main, 1)
        self.top()
        self.chart()
        self.inspector()
        self.quiet = False

    def section(self, title, pic):
        w, h = stack(False, 0, 8)
        h.addWidget(symbol(pic, LAV, 16))
        h.addWidget(label(title, 14, TEXT, True, -0.2))
        h.addStretch()
        self.form.addWidget(w)
        return h

    def source_panel(self, menu):
        l = self.form
        w, h = stack(False, 0, 5)
        h.addWidget(label("SOURCES", 11, MUTE, True, 1.25))
        h.addStretch()
        samples = btn(" Examples", "library", "Examples", size=27, isize=14)
        from .discovery import bind_examples
        bind_examples(samples, menu)
        h.addWidget(samples)
        self.open = btn(
            "", "folder", "Open project   ·   Ctrl+Shift+O", size=27, isize=15
        )
        self.save = btn(
            "", "save", "Save both complete CSVs   ·   Ctrl+S", size=27, isize=15
        )
        h.addWidget(self.open)
        h.addWidget(self.save)
        l.addWidget(w)
        self.boxes = []
        self.counts = []
        self.pick = []
        for i, (title, col) in enumerate((("A", LAV), ("B", MINT))):
            w, h = stack(False, 0, 7)
            h.addWidget(label(title, 14, col, True))
            field = combo("Choose source " + title)
            field.currentIndexChanged.connect(self.change_sources)
            self.boxes.append(field)
            h.addWidget(field, 1)
            add = btn("", "folder", "Open CSV as " + title, size=28, isize=16)
            add.clicked[bool].connect(lambda _, k=i: self.open_csv.emit(k))
            h.addWidget(add)
            self.pick.append(add)
            l.addWidget(w)
        self.scope = flex(label("Full CSVs   ·   No study filters", 11, SUB))
        self.scope.setFixedHeight(20)
        self.scope.setToolTip(
            "Only original CSV cells are used. Existing study filters and formulas are excluded."
        )
        l.addWidget(self.scope)
        l.addWidget(line())
        h = self.section("Exact keys", "match")
        self.minus = btn("", "close", "Remove last key", size=26, isize=15)
        self.plus = btn(
            "", "plus", "Add a key component", kind="tiny", size=26, isize=15
        )
        self.minus.clicked.connect(lambda: self.key_count(-1))
        self.plus.clicked.connect(lambda: self.key_count(1))
        h.addWidget(self.minus)
        h.addWidget(self.plus)
        self.keys = []
        for i in range(3):
            w, h = stack(False, 0, 5)
            a = combo("Key A")
            b = combo("Key B")
            h.addWidget(a, 1)
            h.addWidget(label("=", 14, SUB, True))
            h.addWidget(b, 1)
            l.addWidget(w)
            a.currentIndexChanged.connect(self.rebuild)
            b.currentIndexChanged.connect(self.rebuild)
            self.keys.append((w, a, b))
        self.rule = combo("Expected cardinality")
        set_items(self.rule, RULES)
        w, h = stack(False, 0, 6)
        h.addWidget(label("Cardinality", 12, SUB))
        h.addStretch()
        self.rule.setFixedWidth(120)
        self.rule.currentIndexChanged.connect(self.rebuild)
        h.addWidget(self.rule)
        l.addWidget(w)
        self.hint = flex(label("", 11, SUB))
        self.hint.setFixedHeight(19)
        l.addWidget(self.hint)
        l.addWidget(line())
        self.section("Subset of B", "filter")
        self.where = combo("Optional column for an exact text condition on B")
        self.value = combo("Value for B")
        self.where.currentIndexChanged.connect(self.subset)
        self.value.currentIndexChanged.connect(self.rebuild)
        l.addWidget(self.where)
        l.addWidget(self.value)
        l.addWidget(line())
        self.section("Output", "table")
        self.output = combo("Records to keep")
        set_items(self.output, MODES)
        self.output.currentIndexChanged.connect(self.rebuild)
        l.addWidget(self.output)
        self.outnote = label("", 12, SUB)
        self.outnote.setWordWrap(True)
        l.addWidget(self.outnote)
        l.addStretch()
        self.originals = label(
            "Matches use the complete CSVs. Study filters and formulas stay in their own views.",
            11,
            MUTE,
        )
        self.originals.setWordWrap(True)
        l.addWidget(self.originals)

    def top(self):
        w, h = stack(False, 0, 12)
        h.addWidget(Mark(7))
        h.addWidget(Title("Dataset matching"))
        self.badge = flex(label("", 12, SUB))
        h.addWidget(self.badge, 1)
        self.build = btn(
            " Build study",
            "arrow",
            "Create a detached table with both sources",
            "primary",
            35,
            16,
        )
        self.build.clicked.connect(self.materialize)
        h.addWidget(self.build)
        self.body.addWidget(w)
        bar, r = stack(False, 0, 6)
        self.stats = []
        for i, (text, c) in enumerate(
            (
                ("PAIRS", MINT),
                ("A ONLY", LAV),
                ("B ONLY", LAV),
                ("COMPARABLE", GOLD),
                ("OUTPUT ROWS", TEXT),
            )
        ):
            cell, v = metric_panel(c, True, (9, 7, 6, 7), 3)
            v.addWidget(flex(label(text, 10, MUTE, True, 0.65)))
            val = flex(label("", 20, c, True, -0.4))
            val.setFixedHeight(25)
            v.addWidget(val)
            self.stats.append(val)
            r.addWidget(cell, 1)
        self.body.addWidget(bar)
        self.alert = flex(label("", 12, WARN, True))
        self.alert.setFixedHeight(21)
        self.body.addWidget(self.alert)

    def chart(self):
        card, v = stack(True, (14, 10, 14, 9), 2, "card")
        w, h = stack(False, 0, 8)
        self.left = combo("A measurement")
        self.right = combo("B measurement")
        self.x = combo("Horizontal coordinate from A")
        self.log = btn("Log Y", None, "Positive values only on upper panel", "tiny", 31)
        self.log.setCheckable(True)
        self.log.toggled.connect(self.rebuild)
        for tag, clr, box in (
            ("○  A", LAV, self.left),
            ("●  B", MINT, self.right),
            ("X", SUB, self.x),
        ):
            h.addWidget(label(tag, 12, clr, True))
            box.currentIndexChanged.connect(self.rebuild)
            h.addWidget(box, 1)
        h.addWidget(self.log)
        v.addWidget(w)
        self.fig = Figure(figsize=(8, 2.8), dpi=100, facecolor="#111520")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.setMinimumHeight(98)
        self.canvas.mpl_connect("button_press_event", self.point)
        v.addWidget(self.canvas, 1)
        v.addWidget(self.canvas.bar)
        w, h = stack(False, 0, 12)
        self.legend = flex(label("", 11, SUB))
        self.nratio = label("", 11, GOLD)
        h.addWidget(self.legend, 1)
        h.addWidget(self.nratio)
        v.addWidget(w)
        self.body.addWidget(card, 5)

    def inspector(self):
        card, v = stack(True, (12, 8, 12, 6), 5, "card")
        w, h = stack(False, 0, 5)
        self.audit_title = label("Record audit", 14, TEXT, True)
        h.addWidget(self.audit_title)
        self.search = QLineEdit()
        self.search.setAccessibleName("Find a matching key")
        self.search.setFixedHeight(28)
        self.search.setMinimumWidth(60)
        self.search.setMaximumWidth(215)
        self.search.setPlaceholderText("Find key…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_rows)
        h.addWidget(self.search, 1)
        h.addStretch()
        self.filters = []
        for i, t in enumerate(("All", "Pairs", "A only", "B only", "Issues")):
            b = btn(t, None, t, "quiet", 28)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=i: self.set_mode(k))
            h.addWidget(b)
            self.filters.append(b)
        v.addWidget(w)
        self.table = QTableView()
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.table.setMinimumHeight(62)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        hh.setMinimumSectionSize(64)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setFixedHeight(26)
        self.table.clicked.connect(self.select_row)
        self.table.doubleClicked.connect(self.detail)
        v.addWidget(self.table, 1)
        self.body.addWidget(card, 3)

    def resizeEvent(self, event):
        compact = self.height() < 650
        narrow = self.width() < 1150
        self.side.set_panel_width(255 if narrow else 298)
        self.form.setSpacing(6 if compact else 9)
        self.form.setContentsMargins(
            12 if narrow else 16, 9 if compact else 14, 12 if narrow else 16, 10
        )
        self.body.setContentsMargins(
            11 if narrow else 19, 8 if compact else 14, 11 if narrow else 19, 0
        )
        self.body.setSpacing(6 if compact else 11)
        self.originals.setVisible(not compact)
        self.audit_title.setVisible(not narrow)
        self.sizing.start(110)
        super().resizeEvent(event)

    def show_sources(self, sources, selected=None, recipe=None):
        before = self.active
        self.sources = sources
        if selected is None:
            old = [
                next((k for k, (s, _) in enumerate(sources) if s is t), -1)
                for t in before
            ]
            selected = tuple(old) if min(old) >= 0 else (0, min(1, len(sources) - 1))
        for box, i in zip(self.boxes, selected, strict=True):
            box.blockSignals(True)
            box.clear()
            box.addItems([name for s, name in sources])
            box.setCurrentIndex(i)
            box.blockSignals(False)
        if recipe is None and all(
            sources[i][0] is t for i, t in zip(selected, before, strict=True)
        ):
            self.draw()
            return
        self.configure(recipe)

    def change_sources(self):
        if not self.quiet:
            self.configure()

    def configure(self, recipe=None):
        self.quiet = True
        self.active = tuple(self.sources[b.currentIndex()][0] for b in self.boxes)
        a, b = self.raw = tuple(original(s.src) for s in self.active)
        self.scope.setText(f"Full CSVs    ·    A  {a.size:,}     B  {b.size:,}")
        for box, src in zip(self.boxes, (a, b), strict=True):
            box.setToolTip(str(src.path) + "\nSHA-256  " + src.digest)
        recipe = recipe or automatic(a, b)
        self.nkeys = len(recipe.keys)
        for i, (w, ka, kb) in enumerate(self.keys):
            x, y = recipe.keys[i] if i < self.nkeys else (None, None)
            set_items(ka, a.raw.columns, x, "Key A")
            set_items(kb, b.raw.columns, y, "Key B")
        set_items(self.where, b.raw.columns, recipe.where, "All rows")
        self.set_values(recipe.value)
        set_items(self.x, a.numeric.columns, recipe.x, "A row")
        set_items(self.left, a.numeric.columns, recipe.left, "None")
        set_items(self.right, b.numeric.columns, recipe.right, "None")
        self.rule.setCurrentText(recipe.rule)
        self.output.setCurrentText(recipe.output)
        self.log.setChecked(recipe.log)
        self.mode = 0
        self.search.clear()
        self.quiet = False
        self.key_count(0)

    def key_count(self, delta):
        if delta == 1:
            i = self.nkeys
            for k in (1, 2):
                box = self.keys[i][k]
                taken = {pair[k].currentData() for pair in self.keys[:i]}
                box.blockSignals(True)
                box.setCurrentIndex(
                    next(
                        (j for j in range(box.count()) if box.itemData(j) not in taken),
                        0,
                    )
                )
                box.blockSignals(False)
        self.nkeys += delta
        self.plus.setEnabled(self.nkeys < min(3, *(s.raw.width for s in self.raw)))
        self.minus.setEnabled(self.nkeys > 1)
        for i, (w, *_) in enumerate(self.keys):
            w.setVisible(i < self.nkeys)
        self.rebuild()

    def set_values(self, selected):
        key = self.where.currentData()
        self.value.setVisible(key is not None)
        items = (
            []
            if key is None
            else self.raw[1].raw[key].unique(maintain_order=True).to_list()
        )
        set_items(self.value, items, selected)

    def subset(self):
        if self.quiet:
            return
        self.set_values(None)
        self.rebuild()

    def spec(self):
        keys = tuple(
            (ka.currentData(), kb.currentData())
            for w, ka, kb in self.keys[: self.nkeys]
        )
        return Recipe(
            keys,
            self.rule.currentText(),
            self.output.currentText(),
            self.where.currentData(),
            self.value.currentData(),
            self.x.currentData(),
            self.left.currentData(),
            self.right.currentData(),
            self.log.isChecked(),
        )

    def rebuild(self):
        if self.quiet:
            return
        self.alert.hide()
        self.m = None
        self.legend.clear()
        self.nratio.clear()
        self.badge.clear()
        self.outnote.clear()
        self.build.setEnabled(False)
        self.save.setEnabled(False)
        for label_ in self.stats:
            label_.setText("—")
        cfg = self.spec()
        self.hint.setText(
            {
                "1 : 1": "One row per key in A and B",
                "1 : N": "A unique   ·   B may repeat",
                "N : 1": "A may repeat   ·   B unique",
            }[cfg.rule]
        )
        self.hint.setToolTip(
            "Keys use exact text. Whitespace-only or blank components never match."
        )
        try:
            if self.active[0] is self.active[1]:
                raise ValueError(
                    "Open a second CSV for B, or select a different study."
                )
            self.m = m = Match(*self.raw, cfg)
        except ValueError as exc:
            self.warn(str(exc))
        else:
            n = len(m.output)
            available = len(m.scope)
            self.badge.setText(
                f"A  {m.a.size:,}    /    B  {available:,} of {m.b.size:,}"
            )
            for w, k in zip(
                self.stats,
                [
                    len(m.pairs),
                    m.counts[ONLY[0]],
                    m.counts[ONLY[1]],
                    int(m.finite.sum()) if m.compare else None,
                    n,
                ],
                strict=True,
            ):
                if k is not None:
                    w.setText(f"{k:,}")
            self.outnote.setText(
                {
                    "Pairs only": "Keep only matched pairs.",
                    "Keep A": "Keep every A row, including rows without B.",
                    "Full union": "Include unmatched rows from both sources.",
                }[cfg.output]
            )
            self.legend.setText(
                f"{m.show.sum():,} plotted    ·    {len(m.pairs) - m.finite.sum():,} unavailable    ·    {m.finite.sum() - m.show.sum():,} off axis"
                if m.compare
                else "Text matching   ·   Select numeric fields to plot"
            )
            self.nratio.setText(
                f"B / A    {np.isfinite(m.ratio).sum():,} finite" if m.compare else ""
            )
            missing = sum(m.counts[k] for k in MISSING)
            self.build.setEnabled(bool(n))
            self.save.setEnabled(True)
            if m.conflicts:
                self.warn(
                    f"{len(m.conflicts):,} conflicting keys. Output blocked. Change the rule or the B subset."
                )
            elif missing:
                self.warn(
                    f"{missing:,} incomplete keys are unmatched. See Issues for details.",
                    GOLD,
                )
            elif not m.pairs:
                self.warn(
                    "No common keys. Check the fields and their original text.", GOLD
                )
        self.set_mode(self.mode)
        self.draw()

    def warn(self, text, color=WARN):
        self.alert.setStyleSheet(f"color:{color}")
        self.alert.setText(text)
        self.alert.setToolTip(text)
        self.alert.show()

    def set_mode(self, i):
        self.mode = i
        for k, box in enumerate(self.filters):
            box.setChecked(i == k)
        self.filter_rows()

    def filter_rows(self):
        if self.quiet:
            return
        old = self.table.model()
        m = self.m
        if m is None:
            self.table.setModel(None)
            self.audit_title.setText("Record audit")
        else:
            term = self.search.text().casefold()

            def accept(r):
                if term and not any(term in k.casefold() for k in (m.key(r) or ())):
                    return False
                if self.mode == 0:
                    return True
                if self.mode == 4:
                    return r.status in MISSING + CONFLICT or (
                        r.status == PAIR
                        and m.explanation(r) not in ("Comparable", PAIR)
                    )
                return r.status == (PAIR, *ONLY)[self.mode - 1]

            rows = [r for r in m.records if accept(r)]
            self.table.setModel(Audit(m, rows, self.table))
            h = self.table.horizontalHeader()
            h.setSectionResizeMode(QHeaderView.Stretch)
            for k, width in ((0, 72), (1, 72), (6, 123)):
                h.setSectionResizeMode(k, QHeaderView.Fixed)
                h.resizeSection(k, width)
            self.audit_title.setText(f"Record audit   {len(rows):,}")
        if old:
            old.deleteLater()
        self.clear_marks()

    def draw(self):
        self.axes = None
        self.marker = []
        if self.m is None:
            self.fig.clear()
            self.fig.text(
                0.5,
                0.5,
                "Choose sources and matching keys",
                ha="center",
                va="center",
                color=SUB,
            )
        else:
            self.axes = render(self.fig, self.m)
            if self.m.show.any() and self.axes is None:
                self.legend.setText(
                    "Preview unavailable   ·   Check axis ranges or conflicts"
                )
        self.canvas.draw_idle()

    def clear_marks(self):
        if not self.marker:
            return
        for mark in self.marker:
            mark.remove()
        self.marker = []
        self.canvas.draw_idle()

    def select_row(self, index):
        self.clear_marks()
        if not index.isValid():
            return
        row = self.table.model().rows[index.row()]
        self.message.emit(
            f"{self.m.explanation(row)}    ·    A  {row.locations[0] or '—'}    /    B  {row.locations[1] or '—'}    ·    Double-click for both original records"
        )
        if not self.axes or row not in self.m.lookup:
            return
        j = self.m.lookup[row]
        main, rat, sel, _ri, ya, yb = self.axes
        if j not in sel:
            return
        pos = int(np.searchsorted(sel, j))
        for ax, y in [(main, ya[pos]), (main, yb[pos]), (rat, self.m.ratio[j])]:
            if np.isfinite(y):
                self.marker.append(
                    ax.scatter(
                        [self.m.x[j]],
                        [y],
                        s=120,
                        facecolors="none",
                        edgecolors="white",
                        lw=1,
                        zorder=8,
                    )
                )
        self.canvas.draw_idle()

    def point(self, event):
        if not self.axes or event.button != 1:
            return
        main, rat, sel, ri, ya, yb = self.axes
        if event.inaxes == main:
            ids = np.r_[sel, sel]
            ys = np.r_[ya, yb]
        elif event.inaxes == rat and len(ri):
            ids, ys = ri, self.m.ratio[ri]
        else:
            return
        loc = event.inaxes.transData.transform(np.column_stack([self.m.x[ids], ys]))
        d = np.sum((loc - [event.x, event.y]) ** 2, axis=1)
        j = d.argmin()
        if d[j] > (12 * self.canvas.devicePixelRatioF()) ** 2:
            return
        self.search.clear()
        self.set_mode(1)
        ix = self.table.model().index(int(ids[j]), 0)
        self.table.selectRow(ix.row())
        self.table.scrollTo(ix)
        self.select_row(ix)

    def detail(self, index):
        row = self.table.model().rows[index.row()]
        d = Detail(self.m, row, self)
        d.exec()
        d.deleteLater()

    def materialize(self):
        if not self.m or not self.m.output:
            return
        try:
            study = self.m.study()
        except (ValueError, ArithmeticError) as exc:
            self.warn(str(exc))
            return
        self.create.emit(study)
