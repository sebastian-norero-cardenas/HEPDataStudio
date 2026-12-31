# SPDX-License-Identifier: GPL-3.0-only
"""Interactive views over the study's single source-row selection."""

from dataclasses import replace

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QAbstractTableModel, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QProgressBar,
    QRubberBand,
    QScrollArea,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .center import Mark, Title
from .curve_dialogs import Editor
from .data import Cut, number
from .inspector import Inspector
from .scan_plot import CARD, crosshair, matrix_plot, pair_plot, rtext, unproject
from .scans import BINS, METHODS, Analysis, default_scan, label_for, mw
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    font,
    icon,
    label,
    line,
    stack,
    symbol,
)


class Variables(Editor):
    def __init__(self, parent, s):
        super().__init__(parent, "Scan variables")
        self.study = s
        self.body.addWidget(label("Choose 2–6 columns in matrix order.", 13, SUB))
        self.names = []
        self.logs = []
        spec = s.scan
        for i in range(6):
            w, h = stack(False, 0, 8)
            h.addWidget(label(f"{i + 1:02}", 12, MUTE, True))
            choose = Combo()
            choose.addItem("Unused", None)
            for name in s.src.numeric.columns:
                choose.addItem(name, name)
            log = btn("Log", kind="tiny", size=33)
            log.setCheckable(True)
            if i < len(spec.fields):
                choose.setCurrentIndex(choose.findData(spec.fields[i]))
                log.setChecked(spec.logs[i])
            self.names.append(choose)
            self.logs.append(log)
            h.addWidget(choose, 1)
            h.addWidget(log)
            self.body.addWidget(w)
        self.finish("Show matrix")
        for w in self.names:
            w.currentIndexChanged.connect(self.check)
        for w in self.logs:
            w.clicked.connect(self.check)
        self.check()

    def check(self, *_):
        items = []
        for w, l in zip(self.names, self.logs, strict=True):
            l.setEnabled(w.currentIndex() != 0)
            if w.currentIndex():
                items.append((w.currentData(), l.isChecked()))
        names = tuple(k for k, _ in items)
        logs = tuple(v for _, v in items)
        old = self.study.scan
        pair = [old.fields[old.x], old.fields[old.y]]
        x, y = [names.index(k) for k in pair] if set(pair) <= set(names) else [0, 1]
        self.spec = replace(old, fields=names, logs=logs, x=x, y=y)
        try:
            self.spec.check(self.study)
        except ValueError as e:
            self.message(str(e), False)
            return
        self.message(
            "Pairwise valid rows only. Log excludes zero and negative values.", True
        )


class Bounds(Editor):
    def __init__(self, parent, s, initial):
        super().__init__(parent, "Set range")
        self.study = s
        self.name = self.choice("Variable", s.src.numeric.columns, initial)
        self.low = self.entry("Minimum", "")
        self.high = self.entry("Maximum", "")
        for edit in (self.low, self.high):
            edit.setPlaceholderText("No bound")
            edit.textChanged.connect(self.check)
        self.body.addWidget(
            label("Inclusive limits in source units, even on a log axis.", 12, SUB)
        )
        self.finish("Apply range")
        self.name.currentTextChanged.connect(self.load_range)
        self.load_range(self.name.currentText())

    def load_range(self, key):
        limits = [c for c in self.study.cuts if c.name == key and c.op in ("≥", "≤")]
        self.other = [c for c in self.study.cuts if c not in limits]
        for edit, op, pick in ((self.low, "≥", max), (self.high, "≤", min)):
            group = [c for c in limits if c.op == op]
            edit.setText(pick(group, key=lambda c: c.value).text if group else "")
        self.check()

    def check(self, *_):
        cuts = list(self.other)
        try:
            lo, hi = [
                number(w.text()) if w.text().strip() else None
                for w in (self.low, self.high)
            ]
            if lo is not None and hi is not None and lo > hi:
                raise ValueError("Minimum exceeds maximum.")
            for edit, op in ((self.low, "≥"), (self.high, "≤")):
                if edit.text().strip():
                    cuts.append(Cut(self.name.currentText(), op, edit.text().strip()))
        except ValueError as exc:
            self.message(str(exc), False)
            return
        self.cuts = cuts
        count = len(self.study.src.select(cuts))
        self.message(
            f"{count:,} of {self.study.src.size:,} rows will remain. Blank removes a bound.",
            True,
        )


def group_cuts(cuts):
    groups = {}
    for i, c in enumerate(cuts):
        key = c.name if c.op in ("≥", "≤") else i
        groups.setdefault(key, []).append(c)
    return groups


def limit_text(cs):
    low = [c for c in cs if c.op == "≥"]
    high = [c for c in cs if c.op == "≤"]
    if low and high:
        return (
            max(low, key=lambda c: c.value).text
            + "  –  "
            + min(high, key=lambda c: c.value).text
        )
    if low:
        return "≥ " + max(low, key=lambda c: c.value).text
    if high:
        return "≤ " + min(high, key=lambda c: c.value).text
    return cs[0].op + " " + cs[0].text


class Rows(QAbstractTableModel):
    analysis = None

    def bind(self, a):
        self.beginResetModel()
        self.analysis = a
        self.endResetModel()

    def rowCount(self, parent=None):
        return len(self.analysis.chosen) if self.analysis else 0

    def columnCount(self, parent=None):
        return 3

    def headerData(self, i, orientation, role=Qt.DisplayRole):
        if self.analysis and orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return ["Row", self.analysis.x.label, self.analysis.y.label][i]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        a = self.analysis
        row = int(a.chosen[index.row()])
        col = index.column()
        if role == Qt.ForegroundRole and col == 0:
            return QColor(MINT)
        if role == Qt.DisplayRole:
            return (
                str(row + 1)
                if col == 0
                else f"{(a.x if col == 1 else a.y).raw[row]:.7g}"
            )
        if role == Qt.ToolTipRole:
            src = a.study.src
            fields = [a.x.name, a.y.name] + [
                k
                for k in ["group", "status", "run_id", "applicability"]
                if k in src.raw.columns
            ]
            return "\n".join(k + "   " + src.raw.item(row, k) for k in fields)
        return None


class ScanView(QWidget):
    cuts_changed = Signal(object)
    inspect_row = Signal(int)
    locate = Signal(int)
    edit_cut = Signal(int)
    error = Signal(str)
    hover = Signal(str)

    def __init__(self, menu):
        super().__init__()
        self.ax = self.xy = None
        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.redraw)
        self.study = None
        self.a = None
        self.immersive = False
        self.drag = None
        self.rings = []
        root = QHBoxLayout(self)
        root.setSpacing(0)
        root.setContentsMargins(0, 0, 0, 0)
        self.side = Inspector(5, (15, 15, 15, 15), 12)
        l = self.side.form
        self.side.set_panel_width(272)
        root.addWidget(self.side)
        w, h = stack(False, 0, 3)
        h.addWidget(label("STUDY", 11, MUTE, True, 1.4))
        h.addStretch()
        sample = btn(" Examples", "library", "Open example", size=27, isize=15)
        from .discovery import bind_examples
        bind_examples(sample, menu)
        h.addWidget(sample)
        self.open = btn("", "folder", "Open .hds   ·   Ctrl+Shift+O", size=26, isize=15)
        self.save = btn(
            "", "save", "Save scan with full CSV   ·   Ctrl+S", size=26, isize=15
        )
        for v in (self.open, self.save):
            h.addWidget(v)
        l.addWidget(w)
        w, h = stack(False, 0, 3)
        self.sources = Combo()
        self.close_btn = btn("", "close", "Close the active study", size=26, isize=15)
        h.addWidget(self.sources, 1)
        h.addWidget(self.close_btn)
        l.addWidget(w)
        card, col = stack(True, (13, 10, 13, 12), 6, "pill")
        w, h = stack(False, 0, 4)
        h.addWidget(label("Selected", 13, TEXT, True))
        h.addStretch()
        self.pct = label("", 13, MINT, True)
        h.addWidget(self.pct)
        col.addWidget(w)
        w, h = stack(False, 0, 6)
        self.count = label("", 23, TEXT, True, -0.6)
        self.total = label("", 12, SUB)
        h.addWidget(self.count)
        h.addWidget(self.total)
        h.addStretch()
        col.addWidget(w)
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setRange(0, 10000)
        self.meter.setFixedHeight(5)
        self.meter.setStyleSheet(
            "QProgressBar::chunk{background:#4bd8c2;border-radius:2px}"
        )
        col.addWidget(self.meter)
        l.addWidget(card)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body, form = stack(True, (0, 1, 4, 1), 9)
        scroll.setWidget(body)
        l.addWidget(scroll, 1)
        w, h = stack(False, 0, 6)
        h.addWidget(symbol("columns", LAV, 16))
        h.addWidget(label("Variables", 14, TEXT, True))
        h.addStretch()
        self.edit = btn(
            " Edit", "adjust", "Choose variables and scales", "quiet", 29, 15
        )
        self.edit.clicked.connect(self.configure)
        h.addWidget(self.edit)
        form.addWidget(w)
        var, self.varlist = stack(True, 0, 5)
        form.addWidget(var)
        form.addSpacing(4)
        form.addWidget(line())
        w, h = stack(False, 0, 6)
        h.addWidget(symbol("filter", LAV, 16))
        h.addWidget(label("Constraints", 14, TEXT, True))
        h.addStretch()
        self.undo = btn(
            "", "reset", "Undo last scan selection   ·   Ctrl+Z", size=26, isize=15
        )
        self.undo.clicked.connect(self.undo_cuts)
        self.clear = btn("Clear", hint="Remove all cuts", size=26)
        self.clear.clicked.connect(lambda: self.change_cuts([]))
        h.addWidget(self.undo)
        h.addWidget(self.clear)
        form.addWidget(w)
        box, self.filters = stack(True, 0, 6)
        form.addWidget(box)
        self.add = btn(
            " Set range",
            "plus",
            "Set inclusive bounds in original units",
            "action",
            34,
            15,
            LAV,
        )
        self.add.clicked.connect(lambda: self.range_dialog(self.a.x.name))
        form.addWidget(self.add)
        form.addStretch()
        l.addWidget(line())
        self.controls = stack(False, 0, 7)
        self.method = Combo()
        self.method.addItems(METHODS)
        self.method.setAccessibleName("Correlation method")
        self.method.currentTextChanged.connect(lambda key: self.setting(method=key))
        self.bins = Combo()
        self.bins.setAccessibleName("Number of bins per axis")
        self.bins.addItems([f"{n} bins" for n in BINS])
        self.bins.currentIndexChanged.connect(lambda i: self.setting(bins=BINS[i]))
        self.controls[1].addWidget(self.method, 11)
        self.controls[1].addWidget(self.bins, 9)
        l.addWidget(self.controls[0])
        center, self.body = stack(True, (17, 17, 17, 14), 14)
        root.insertWidget(0, center, 1)
        self.heading()
        panels, self.panels = stack(False, 0, 13)
        self.body.addWidget(panels, 1)
        self.matrix_card = self.build_matrix()
        self.pair_card = self.build_pair()
        self.panels.addWidget(self.matrix_card, 57)
        self.panels.addWidget(self.pair_card, 43)
        for canvas in (self.matrix, self.plane):
            canvas.mpl_connect("button_press_event", self.press)
            canvas.mpl_connect("motion_notify_event", self.move)
            canvas.mpl_connect("button_release_event", self.release)
            canvas.mpl_connect("figure_leave_event", lambda _: self.hover.emit(""))
            canvas.setCursor(Qt.CrossCursor)

    def heading(self):
        w, h = stack(False, (2, 0, 0, 0), 9)
        h.addWidget(Mark(5))
        box, l = stack(True, 0, 2)
        self.title = Title("")
        self.sub = label("", 12, SUB)
        for t in (self.title, self.sub):
            t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            l.addWidget(t)
        h.addWidget(box, 1)
        self.key = label("●  Source", 12, "#a9a1ff")
        self.fgkey = label("●  Selected", 12, MINT)
        h.addWidget(self.key)
        h.addWidget(self.fgkey)
        self.toggle = btn(
            "", "columns", "Show matrix only", kind="tiny", size=31, isize=16
        )
        self.toggle.clicked.connect(
            lambda: self.layout_mode("both" if self.mode == "matrix" else "matrix")
        )
        self.expand = btn(
            "", "expand", "Toggle focus   ·   F11", kind="tiny", size=31, isize=16
        )
        self.expand.clicked.connect(self.focus_mode)
        h.addWidget(self.toggle)
        h.addWidget(self.expand)
        self.body.addWidget(w)
        self.mode = "both"

    @staticmethod
    def canvas():
        w = StudioCanvas(Figure(figsize=(5, 5), dpi=100, facecolor=CARD))
        w.setMinimumSize(160, 130)
        w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        return w

    def build_matrix(self):
        card, l = stack(True, (10, 11, 10, 11), 6, "card")
        w, h = stack(False, (6, 0, 3, 0), 6)
        self.corner = btn(
            " Corner",
            "matrix",
            "Histograms and all pairwise projections",
            "nav",
            32,
            15,
        )
        self.corr = btn(" Correlation", "grid", "Correlation matrix", "nav", 32, 15)
        for b, k in [(self.corner, "Corner"), (self.corr, "Correlation")]:
            b.setCheckable(True)
            b.clicked[bool].connect(lambda _, v=k: self.setting(matrix=v))
            h.addWidget(b)
        h.addStretch()
        self.meth = label("", 12, SUB)
        h.addWidget(self.meth)
        l.addWidget(w)
        self.matrix = self.canvas()
        l.addWidget(self.matrix, 1)
        l.addWidget(self.matrix.bar)
        self.explain = label(
            "Click a pair to inspect   ·   Drag to narrow the selection", 12, SUB
        )
        self.explain.setAlignment(Qt.AlignCenter)
        self.explain.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        l.addWidget(self.explain)
        return card

    def build_pair(self):
        card, l = stack(True, (11, 11, 11, 11), 6, "card")
        w, h = stack(False, (3, 0, 3, 0), 5)
        self.density = btn(" Density", "heat", "2D source counts", "nav", 32, 16)
        self.points = btn(" Points", "scatter", "Point cloud", "nav", 32, 16)
        for b, k in [(self.density, "Density"), (self.points, "Points")]:
            b.setCheckable(True)
            b.clicked[bool].connect(lambda _, v=k: self.setting(projection=v))
            h.addWidget(b)
        h.addStretch()
        self.swap = btn("", "swap", "Swap axes", size=27, isize=15)
        self.swap.clicked.connect(
            lambda: self.setting(x=self.a.spec.y, y=self.a.spec.x)
        )
        self.big = btn("", "expand", "Expand the pair plot", size=27, isize=15)
        self.big.clicked.connect(
            lambda: self.layout_mode("both" if self.mode == "pair" else "pair")
        )
        h.addWidget(self.swap)
        h.addWidget(self.big)
        l.addWidget(w)
        self.plane = self.canvas()
        l.addWidget(self.plane, 1)
        l.addWidget(self.plane.bar)
        self.details = label("", 12, MINT, True)
        self.details.setAlignment(Qt.AlignCenter)
        self.details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        l.addWidget(self.details)
        l.addWidget(line())
        w, h = stack(False, (4, 0, 0, 0), 6)
        h.addWidget(symbol("target", LAV, 16))
        self.rows_label = label("Matched rows", 13, TEXT, True)
        h.addWidget(self.rows_label)
        h.addStretch()
        self.table_btn = btn(
            " All rows", "table", "Open selection in Table", "quiet", 27, 15
        )
        self.table_btn.clicked.connect(lambda: self.locate.emit(-1))
        h.addWidget(self.table_btn)
        l.addWidget(w)
        self.table = QTableView()
        self.model = Rows(self.table)
        self.table.setModel(self.model)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 55)
        self.table.horizontalHeader().setDefaultAlignment(
            Qt.AlignLeft | Qt.AlignVCenter
        )
        self.table.clicked.connect(
            lambda idx: self.focus(int(self.a.chosen[idx.row()]))
        )
        self.table.doubleClicked.connect(
            lambda idx: self.locate.emit(int(self.a.chosen[idx.row()]))
        )
        l.addWidget(self.table)
        return card

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < 1200
        self.side.set_panel_width(242 if compact else 272)
        self.body.setContentsMargins(
            10 if compact else 17, 11 if compact else 17, 10 if compact else 17, 10
        )
        self.panels.setSpacing(8 if compact else 13)
        self.table.setFixedHeight(33 + 28 * min(7, max(2, (self.height() - 366) // 56)))
        self.meth.setVisible(not compact)
        self.key.setVisible(not compact)
        self.fgkey.setVisible(not compact)
        self.explain.setText(
            "Click a pair   ·   Drag to filter"
            if compact
            else "Click a pair to inspect   ·   Drag to narrow the selection"
        )
        self.title.setFont(font(17 if compact else 21, True, -0.45))
        self.resize_timer.start(140)

    def layout_mode(self, mode):
        self.mode = mode
        self.matrix_card.setVisible(mode != "pair")
        self.pair_card.setVisible(mode != "matrix")
        self.big.setIcon(icon("collapse" if mode == "pair" else "expand"))
        self.toggle.setIcon(icon("matrix" if mode == "matrix" else "columns"))
        self.toggle.setToolTip(
            "Show matrix and pair" if mode == "matrix" else "Show matrix only"
        )
        self.resize_timer.start(100)

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.expand.setIcon(icon("collapse" if self.immersive else "expand"))
        self.resize_timer.start(120)

    def show_study(self, s, choices, index):
        self.cancel_drag()
        self.study = s
        if s.scan is None:
            s.scan = default_scan(s)
        self.sources.blockSignals(True)
        self.sources.clear()
        self.sources.addItems(choices)
        self.sources.setCurrentIndex(index)
        self.sources.blockSignals(False)
        self.close_btn.setEnabled(len(choices) > 1)
        self.sources.setToolTip(str(s.src.path))
        self.refresh()

    def configure(self):
        d = Variables(self, self.study)
        if d.exec() == QDialog.Accepted:
            self.setting(**vars(d.spec))
        d.deleteLater()

    def range_dialog(self, key):
        d = Bounds(self, self.study, key)
        if d.exec() == QDialog.Accepted:
            self.change_cuts(d.cuts)
        d.deleteLater()

    def setting(self, **changes):
        if not self.study:
            return
        spec = replace(self.study.scan, **changes)
        if spec == self.study.scan:
            self.toggles()
            return
        previous = self.study.scan
        self.study.scan = spec
        try:
            a = Analysis(self.study)
        except ValueError as exc:
            self.study.scan = previous
            self.error.emit(str(exc))
            self.refresh()
            return
        self.refresh(a)

    def flip(self, i):
        logs = list(self.a.spec.logs)
        logs[i] = not logs[i]
        self.setting(logs=tuple(logs))

    def change_cuts(self, cuts):
        if cuts == self.study.cuts:
            return
        self.study.scan_undo.append((list(self.study.cuts), list(cuts)))
        self.study.scan_undo = self.study.scan_undo[-30:]
        self.cuts_changed.emit(cuts)

    def undo_cuts(self):
        s = self.study
        if s and s.scan_undo and s.scan_undo[-1][1] == s.cuts:
            cuts, _ = s.scan_undo.pop()
            self.cuts_changed.emit(cuts)

    def toggles(self):
        spec = self.study.scan
        for w, v in [
            (self.corr, spec.matrix == "Correlation"),
            (self.corner, spec.matrix == "Corner"),
            (self.density, spec.projection == "Density"),
            (self.points, spec.projection == "Points"),
        ]:
            w.setChecked(v)

    def refresh(self, analysis=None):
        self.cancel_drag()
        self.hover.emit("")
        s = self.study
        try:
            a = analysis if analysis is not None else Analysis(s)
        except ValueError as exc:
            self.a = None
            self.model.bind(None)
            for canvas in (self.matrix, self.plane):
                canvas.figure.clear()
                canvas.figure.text(
                    0.5, 0.5, str(exc), ha="center", color=SUB, parse_math=False
                )
                canvas.draw_idle()
            self.title.setText(s.src.path.name)
            self.sub.setText("Select different variables or scales.")
            self.varlist.parentWidget().hide()
            self.filters.parentWidget().hide()
            self.details.clear()
            self.count.setText("—")
            self.total.clear()
            self.pct.clear()
            self.meter.setValue(0)
            self.add.setEnabled(False)
            self.swap.setEnabled(False)
            self.error.emit(str(exc))
            return
        self.varlist.parentWidget().show()
        self.filters.parentWidget().show()
        self.add.setEnabled(True)
        self.swap.setEnabled(True)
        self.a = a
        if s.scan_undo and s.scan_undo[-1][1] != s.cuts:
            s.scan_undo.clear()
        spec = s.scan
        self.undo.setEnabled(bool(s.scan_undo))
        self.clear.setEnabled(bool(s.cuts))
        self.toggles()
        self.model.bind(a)
        self.count.setText(f"{len(s.ids):,}")
        self.total.setText(f"/ {s.src.size:,} rows")
        self.pct.setText(f"{len(s.ids) / s.src.size:.2%}")
        self.meter.setValue(round(10000 * len(s.ids) / s.src.size))
        self.meth.setText(spec.method)
        for combo, value in [
            (self.method, spec.method),
            (self.bins, f"{spec.bins} bins"),
        ]:
            combo.blockSignals(True)
            combo.setCurrentText(value)
            combo.blockSignals(False)
        title = s.src.path.stem
        detail = f"{len(a.dims)} dimensions   ·   {s.src.size:,} source rows"
        if mw(s):
            raw = s.src.raw
            if title in ("MW_joint", "MW_refined"):
                title = "SingletDM   /   " + (
                    "Joint scan" if title == "MW_joint" else "Refined scan"
                )
            fail = int((raw["status"] != "completed").sum())
            detail += f"   ·   {raw['group'].n_unique()} groups   ·   {fail} incomplete"
        elif s.src.example:
            title = s.src.example[0]
        self.title.setText(title)
        self.sub.setText(detail)
        self.sub.setToolTip(detail)
        self.rows_label.setText(f"Pair rows   {len(a.chosen):,}")
        symbol_r = "r" if spec.method == "Pearson" else "ρ"
        self.details.setText(
            f"{symbol_r}  {rtext(a.pair.r, 3)}    ·    {a.pair.selected:,} of {a.pair.n:,} pairs"
        )
        self.details.setToolTip(
            f"{spec.method} on valid pairs\nSelected   {a.pair.r}\nSource   {a.pair.all_r}\n{len(s.ids) - len(a.chosen)} selected rows unavailable"
        )
        self.build_lists()
        self.redraw()

    def build_lists(self):
        for layout in (self.varlist, self.filters):
            while layout.count():
                old = layout.takeAt(0).widget()
                old.hide()
                old.deleteLater()
        for i, d in enumerate(self.a.dims):
            w, h = stack(False, (6, 1, 3, 1), 2, "pill")
            key = label(
                f"{i + 1:02}",
                11,
                LAV if i in (self.a.spec.x, self.a.spec.y) else MUTE,
                True,
            )
            h.addWidget(key)
            hint = f"{d.name}\n{int(d.valid.sum()):,} available   ·   {d.missing:,} missing   ·   {d.nonpositive:,} off log\nClick to set bounds"
            open_bounds = btn(d.label.replace("&", "&&"), hint=hint, size=31)
            open_bounds.setStyleSheet("text-align:left;color:" + TEXT)
            open_bounds.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            open_bounds.clicked[bool].connect(lambda _, k=d.name: self.range_dialog(k))
            h.addWidget(open_bounds, 1)
            log = btn("Log", kind="tiny", size=25, hint="Toggle log scale")
            log.setCheckable(True)
            log.setChecked(d.log)
            log.setFont(font(11, True))
            log.clicked[bool].connect(lambda _, k=i: self.flip(k))
            h.addWidget(log)
            self.varlist.addWidget(w)
        groups = group_cuts(self.study.cuts)
        if not groups:
            tip = label("Drag in a plot or enter a range.", 12, SUB)
            tip.setWordWrap(True)
            self.filters.addWidget(tip)
        for key, cs in groups.items():
            w, h = stack(False, (5, 3, 2, 3), 1, "pill")
            target = btn("", hint="Edit bound", size=38)
            target.setMinimumWidth(0)
            target.setMaximumWidth(16777215)
            target.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            content = QVBoxLayout(target)
            content.setContentsMargins(4, 1, 2, 2)
            content.setSpacing(1)
            top = label(label_for(self.study, cs[0].name), 11, SUB, True)
            title = limit_text(cs)
            bottom = label(title, 12, MINT, True)
            for el in (top, bottom):
                el.setAttribute(Qt.WA_TransparentForMouseEvents)
                el.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                content.addWidget(el)
            target.setToolTip(f"{cs[0].name}\n{title}")
            target.clicked[bool].connect(
                lambda _, k=key: (
                    self.range_dialog(k)
                    if isinstance(k, str)
                    else self.edit_cut.emit(k)
                )
            )
            remove = btn("", "close", "Remove constraint", size=24, isize=15)
            remove.clicked[bool].connect(
                lambda _, group=cs: self.change_cuts(
                    [v for v in self.study.cuts if all(v is not k for k in group)]
                )
            )
            h.addWidget(target, 1)
            h.addWidget(remove)
            self.filters.addWidget(w)

    def redraw(self):
        if self.a is None or not self.isVisible():
            return
        self.resize_timer.stop()
        self.ax = matrix_plot(self.matrix.figure, self.a)
        self.xy = pair_plot(self.plane.figure, self.a)
        self.rings = []
        self.mark(self.study.focus)

    def focus(self, row):
        self.inspect_row.emit(row)
        self.mark(row)

    def mark(self, row):
        for art in self.rings:
            art.remove()
        self.rings = crosshair(self.ax, self.xy, self.a, row)
        if row is not None:
            pos = int(self.a.chosen.searchsorted(row))
            if pos < len(self.a.chosen) and self.a.chosen[pos] == row:
                self.table.selectRow(pos)
                self.table.scrollTo(self.model.index(pos, 0))
        self.matrix.draw_idle()
        self.plane.draw_idle()

    def cancel_drag(self):
        if self.drag:
            self.drag[-1].hide()
            self.drag[-1].deleteLater()
            self.drag = None

    def press(self, event):
        if event.button != 1 or not event.inaxes or not self.a:
            return
        self.cancel_drag()
        if event.inaxes is self.ax:
            j = int(event.xdata)
            i = len(self.a.dims) - 1 - int(event.ydata)
            if not (0 <= i < len(self.a.dims) and 0 <= j < len(self.a.dims)):
                return
        else:
            i, j = self.a.spec.y, self.a.spec.x
        band = QRubberBand(QRubberBand.Rectangle, event.canvas)
        self.drag = (event.canvas, event.inaxes, i, j, event.x, event.y, band)

    def describe(self, event):
        a = self.a
        if not a or not event.inaxes or event.xdata is None or event.ydata is None:
            return ""
        x, y = event.xdata, event.ydata
        if event.inaxes is self.ax:
            n = len(a.dims)
            j, i = int(x), n - 1 - int(y)
            if not (0 <= i < n and 0 <= j < n):
                return ""
            if i == j:
                d = a.dims[i]
                k = int((x - j - 0.066) / 0.868 * len(d.counts))
                if not 0 <= k < len(d.counts):
                    return ""
                right = "]" if k == len(d.counts) - 1 else ")"
                return f"[{d.edges[k]:.6g}, {d.edges[k + 1]:.6g}{right}   ·   {d.subset[k]:,} selected / {d.counts[k]:,} source"
            p = a.pairs[i, j]
            return f"{a.spec.method}    Selected  {rtext(p.r, 5)}  (n = {p.selected:,})    ·    Source  {rtext(p.all_r, 5)}  (n = {p.n:,})"
        if event.inaxes is self.xy:
            ix, iy = (
                int(np.searchsorted(d.axis[1:-1], pos, side="right"))
                for d, pos in [(a.x, x), (a.y, y)]
            )
            if not (
                a.x.axis[0] <= x <= a.x.axis[-1] and a.y.axis[0] <= y <= a.y.axis[-1]
            ):
                return ""
            return f"X  {a.x.physical(x):.6g}    Y  {a.y.physical(y):.6g}    ·    Cell   {a.highlight[iy, ix]:,} selected / {a.density[iy, ix]:,} source"
        return ""

    def move(self, event):
        if not self.drag:
            self.hover.emit(self.describe(event))
            return
        canvas, ax, i, j, x, y, band = self.drag
        if canvas != event.canvas:
            return
        scale = canvas.device_pixel_ratio
        x1, y1 = event.x, event.y
        if ax is self.ax and i == j:
            n = len(self.a.dims)
            y, y1 = ax.transData.transform([[0, n - 1 - i], [0, n - i]])[:, 1]
        if abs(x1 - x) + abs(y1 - y) > 5:
            band.setGeometry(
                QRect(
                    int(min(x, x1) / scale),
                    canvas.height() - int(max(y, y1) / scale),
                    int(abs(x - x1) / scale),
                    int(abs(y - y1) / scale),
                )
            )
            band.show()

    def release(self, event):
        if not self.drag:
            return
        canvas, ax, i, j, x, y, _ = self.drag
        self.cancel_drag()
        if canvas != event.canvas or event.button != 1:
            return
        a = self.a
        matrix = ax is self.ax
        if max(abs(event.x - x), abs(event.y - y)) < 5 * canvas.device_pixel_ratio:
            if matrix:
                if i == j:
                    self.range_dialog(a.dims[i].name)
                else:
                    if self.mode == "matrix":
                        self.layout_mode("both")
                    self.setting(x=min(i, j), y=max(i, j))
            elif len(a.chosen):
                pts = ax.transData.transform(
                    np.column_stack((a.x.display[a.chosen], a.y.display[a.chosen]))
                )
                distance = np.hypot(pts[:, 0] - x, pts[:, 1] - y)
                nearest = int(np.argmin(distance))
                if distance[nearest] <= 13 * canvas.device_pixel_ratio:
                    self.focus(int(a.chosen[nearest]))
            return
        if matrix and (i < j or (i != j and a.spec.matrix == "Correlation")):
            return
        d0, d1 = a.dims[j], a.dims[i]
        coords = ax.transData.inverted().transform([[x, y], [event.x, event.y]])
        if matrix:
            coords[:, 0] -= j
            coords[:, 1] -= len(a.dims) - 1 - i
        cuts = list(self.study.cuts)
        for k, d in enumerate([d0] if i == j else [d0, d1]):
            if (
                abs((event.y - y) if k else (event.x - x))
                < 4 * canvas.device_pixel_ratio
            ):
                continue
            ends = sorted(coords[:, k])
            if matrix:
                lo, hi = (unproject(d, q) for q in ends)
            else:
                lo, hi = (
                    float(d.edges[0])
                    if q <= d.axis[0]
                    else float(d.edges[-1])
                    if q >= d.axis[-1]
                    else d.physical(q)
                    for q in ends
                )
            lo = max(float(lo), float(d.edges[0]))
            hi = min(float(hi), float(d.edges[-1]))
            before = [c for c in cuts if c.name == d.name and c.op in ("≥", "≤")]
            lo = max([lo] + [c.value for c in before if c.op == "≥"])
            hi = min([hi] + [c.value for c in before if c.op == "≤"])
            if lo > hi:
                self.error.emit(
                    "This range misses the active interval. Edit its limits or remove it first."
                )
                return
            if lo == hi and not np.any(d.raw == lo):
                continue
            cuts = [c for c in cuts if c not in before]
            cuts.extend([Cut(d.name, "≥", repr(lo)), Cut(d.name, "≤", repr(hi))])
        self.change_cuts(cuts)
