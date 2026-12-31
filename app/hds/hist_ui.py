# SPDX-License-Identifier: GPL-3.0-only
"""Interactive distribution view. Inspecting a group never edits the scientific selection."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .bin_inspection import fraction, inspect_bins, runs, widths
from .dialogs import StudioDialog
from .center import Mark, Title, ViewTab
from .data import number
from .readouts import ReadoutLabel
from .histogram import heading, render
from .spectrum import (
    MISSING, MODES, UNDER, default_spec, excluded_counts, measure, parse_edges, uniform,
)
from .style import (
    CARD,
    LAV,
    MINT,
    SUB,
    TEXT,
    Combo,
    btn,
    font,
    label,
    line,
    stack,
    symbol,
)
from .widgets import Records, excluded_choice


class Binning(StudioDialog):
    def __init__(self, parent, s):
        super().__init__(parent)
        self.s = s
        cfg = s.hist
        self.setWindowTitle("Histogram binning")
        self.setMinimumWidth(482)
        body = QVBoxLayout(self)
        body.setContentsMargins(24, 23, 24, 22)
        body.setSpacing(13)
        body.addWidget(label("Histogram binning", 21, TEXT, True))
        self.field = label(cfg.field, 13, LAV, True)
        self.field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        body.addWidget(self.field)
        self.form = Combo()
        self.form.addItems(["Equal widths", "Explicit edges"])
        body.addWidget(self.form)
        self.pages = QStackedWidget()
        uniform_box, h = stack(False, 0, 9)
        self.low, self.high, self.bins = (QLineEdit() for _ in range(3))
        for name, w, v in [
            ("Minimum", self.low, repr(cfg.edges[0])),
            ("Maximum", self.high, repr(cfg.edges[-1])),
            ("Bins", self.bins, str(len(cfg.edges) - 1)),
        ]:
            col = QVBoxLayout()
            col.addWidget(label(name, 12, SUB))
            w.setText(v)
            w.setFixedHeight(35)
            if w == self.bins:
                w.setFixedWidth(70)
            col.addWidget(w)
            col.addStretch()
            h.addLayout(col)
        self.pages.addWidget(uniform_box)
        self.manual = QPlainTextEdit()
        self.manual.setStyleSheet(
            "background:#181e30;border:1px solid #363d51;border-radius:7px;padding:6px"
        )
        self.manual.setPlainText(", ".join(repr(a) for a in cfg.edges))
        self.manual.setPlaceholderText(
            "Enter edges separated by commas, spaces or new lines"
        )
        self.pages.addWidget(self.manual)
        self.pages.setFixedHeight(88)
        self.form.currentIndexChanged.connect(self.pages.setCurrentIndex)
        self.form.setCurrentIndex(int(cfg.custom))
        body.addWidget(self.pages)
        self.width_hint = label("", 14, LAV, True)
        self.width_hint.setMinimumHeight(20)
        body.addWidget(self.width_hint)
        self.rule = Combo()
        self.rule.addItems(
            [
                "Include final edge    ·    [a, b) … [y, z]",
                "Exclude final edge    ·    [a, b) … [y, z)",
            ]
        )
        self.rule.setCurrentIndex(int(not cfg.closed))
        body.addWidget(self.rule)
        self.note = label("", 12, MINT)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(34)
        body.addWidget(self.note)
        row = QHBoxLayout()
        reset = btn("Full source range", kind="border", size=34)
        reset.clicked.connect(self.full)
        row.addWidget(reset)
        row.addStretch()
        cancel = btn("Cancel", size=34)
        cancel.clicked.connect(self.reject)
        self.apply = btn("Apply bins", kind="primary", size=34)
        self.apply.setDefault(True)
        self.apply.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(self.apply)
        body.addLayout(row)
        for edit in (self.low, self.high, self.bins, self.manual):
            edit.textChanged.connect(self.check)
        self.rule.currentIndexChanged.connect(self.check)
        self.form.currentIndexChanged.connect(self.check)
        self.check()

    def full(self):
        cfg = default_spec(self.s, self.s.hist.field)
        self.low.setText(repr(cfg.edges[0]))
        self.high.setText(repr(cfg.edges[-1]))
        self.bins.setText(str(len(cfg.edges) - 1))
        self.rule.setCurrentIndex(0)
        self.form.setCurrentIndex(0)
        self.check()

    def check(self, *_):
        try:
            custom = bool(self.form.currentIndex())
            if custom:
                edges = parse_edges(self.manual.toPlainText())
            else:
                if not self.bins.text().isdecimal() or len(self.bins.text()) > 3:
                    raise ValueError("Choose an integer between 1 and 500.")
                edges = uniform(
                    number(self.low.text()),
                    number(self.high.text()),
                    int(self.bins.text()),
                )
            self.config = replace(
                self.s.hist,
                edges=edges,
                closed=not self.rule.currentIndex(),
                custom=custom,
            )
            d = measure(replace_view(self.s, self.config))
            self.width_hint.setText(widths(self.config, study=self.s))
            self.note.setText(
                f"{len(edges) - 1} bins    ·    {d.n:,} in range    ·    {len(self.s.ids) - d.n:,} outside or missing"
            )
            self.note.setStyleSheet("color:#51e2ca")
            self.apply.setEnabled(True)
        except ValueError as error:
            self.width_hint.clear()
            self.note.setText(str(error))
            self.note.setStyleSheet("color:#ffbc8a")
            self.apply.setEnabled(False)


def replace_view(s, config):
    return SimpleNamespace(src=s.src, ids=s.ids, hist=config)


class Mapping(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        line1, r = stack(False, 0, 8)
        r.addWidget(symbol("hist", LAV, 17))
        r.addWidget(label("Distribution", 14, TEXT, True))
        r.addStretch()
        self.log = btn(
            "Log Y", hint="Show nonzero bins on a log scale", kind="tiny", size=28
        )
        self.log.setCheckable(True)
        r.addWidget(self.log)
        body.addWidget(line1)
        self.field = Combo()
        self.field.setAccessibleName("Histogram observable")
        self.bins = btn(
            " Histogram binning…",
            "adjust",
            "Set the number of bins, range, widths or custom edges",
            "action",
            35,
        )
        body.addWidget(self.field)
        body.addWidget(self.bins)
        self.width_hint = label("", 12, MINT, True)
        self.width_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        body.addWidget(self.width_hint)
        self.rule = label("", 11, SUB)
        self.rule.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        body.addWidget(self.rule)
        self.context, row = stack(False, 0, 6)
        row.addWidget(label("Excluded events", 12, SUB))
        self.excluded = excluded_choice()
        row.addWidget(self.excluded, 1)
        self.excluded.currentTextChanged.connect(self.set_context)
        body.addWidget(self.context)
        self.field.currentIndexChanged.connect(self.new_field)
        self.bins.clicked.connect(self.edit)
        self.log.clicked[bool].connect(
            lambda b: self.configure(replace(self.s.hist, log_y=b))
        )

    def set_context(self, mode):
        self.s.excluded_style = mode
        self.changed.emit()

    def sync_context(self, s):
        with QSignalBlocker(self.excluded):
            self.excluded.setCurrentText(s.excluded_style)
        self.context.setVisible(bool(s.cuts))

    def sync(self, s):
        self.s = s
        self.sync_context(s)
        with QSignalBlocker(self.field):
            self.field.clear()
            self.field.addItems(s.src.numeric.columns)
            self.field.setCurrentText(s.hist.field)
        self.log.setChecked(s.hist.log_y)
        size = len(s.hist.edges) - 1
        text = f"{size} bins   ·   {widths(s.hist, study=s)}"
        self.width_hint.setText(text)
        self.width_hint.setToolTip(text)
        self.bins.setToolTip("Histogram binning    ·    " + text)
        lo, hi = s.hist.edges[0], s.hist.edges[-1]
        self.rule.setText(
            f"Range   [{lo:.7g}, {hi:.7g}" + ("]" if s.hist.closed else ")")
        )
        self.rule.setToolTip(
            f"{lo!r} to {hi!r}   ·   Final edge "
            + ("included" if s.hist.closed else "excluded")
        )

    def configure(self, config):
        self.s.hist = config
        self.sync(self.s)
        self.changed.emit()

    def new_field(self):
        if self.field.currentText():
            spec = default_spec(self.s, self.field.currentText())
            old = self.s.hist
            self.configure(replace(spec, mode=old.mode, grid=old.grid, log_y=old.log_y))

    def edit(self):
        source = self.s
        dialog = Binning(self, source)
        if dialog.exec() == QDialog.Accepted and source is self.s:
            self.configure(dialog.config)
        dialog.deleteLater()


class Histogram(QWidget):
    edit_bins = Signal()
    add_cuts = Signal(list)
    hover = Signal(str)
    expand = Signal()
    open_record = Signal(int)

    def __init__(self):
        super().__init__()
        self.s = self.d = self.highlight = None
        self.ledger_bins = []
        self.picked_bins = set()
        self.inspection = None
        self.highlights = []
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 0)
        self.body.setSpacing(12)
        card, l = stack(True, (15, 12, 15, 10), 7, "card")
        self.body.addWidget(card, 1)
        head, h = stack(False, (6, 0, 0, 0), 8)
        l.addWidget(head)
        h.addWidget(Mark(3))
        titles, t = stack(True, 0, 2)
        self.title = Title("")
        self.sub = ReadoutLabel(12, SUB)
        self.header_stack, self.title_stack = l, t
        self.compact = False
        for item in [self.title, self.sub]:
            item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            t.addWidget(item)
        h.addWidget(titles, 1)
        group, r = stack(False, 3, 3, "tool")
        self.modes = QButtonGroup(self)
        for i, mode in enumerate(MODES):
            b = ViewTab(
                mode,
                3,
                hint=(
                    "Entries per bin",
                    "Entries divided by the in-range count",
                    "Fraction per unit of bin width",
                )[i],
                size=31,
            )
            b.setCheckable(True)
            self.modes.addButton(b, i)
            r.addWidget(b)
        self.modes.idClicked.connect(self.switch)
        h.addWidget(group)
        self.bin_button = btn(" Edit bins", "adjust", "Histogram binning", "action", 32)
        self.bin_button.clicked.connect(self.edit_bins.emit)
        h.addWidget(self.bin_button)
        self.grid = btn("", "grid", "Show or hide the grid", size=32)
        self.grid.setCheckable(True)
        self.grid.clicked[bool].connect(self.toggle_grid)
        self.big = btn("", "expand", "Focus on the histogram   ·   F11", size=32)
        self.big.clicked.connect(self.expand.emit)
        h.addWidget(self.grid)
        h.addWidget(self.big)
        self.canvas = FigureCanvasQTAgg(
            Figure(figsize=(7, 3.5), facecolor=CARD, dpi=100, layout="constrained")
        )
        self.canvas.figure.get_layout_engine().set(w_pad=0.07, h_pad=0.05)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.setMinimumSize(230, 134)
        self.canvas.setCursor(Qt.CrossCursor)
        self.canvas.mpl_connect("button_press_event", self.click)
        self.canvas.mpl_connect("motion_notify_event", self.move)
        self.canvas.mpl_connect("axes_leave_event", lambda e: self.hover.emit(""))
        from .figure_view import save_as, save_button
        self.save_figure = save_button(lambda: save_as(self.canvas, self.canvas.figure), compact=True)
        h.addWidget(self.save_figure)
        l.addWidget(self.canvas, 1)
        l.addWidget(line())
        stats, h = stack(False, (6, 2, 0, 0), 7)
        self.statlabels = {}
        self.stat_boxes = []
        for name, key in [
            ("Mean", "mean"),
            ("Median", "median"),
            ("σ (N)", "std_population"),
        ]:
            box, col = stack(False, 0, 5)
            col.addWidget(label(name, 12, SUB))
            val = ReadoutLabel(13, TEXT, True)
            self.statlabels[key] = val
            col.addWidget(val, 1)
            self.stat_boxes.append(col)
            h.addWidget(box, 1)
        self.flows = {}
        for key in ("underflow", "overflow", "nonfinite"):
            b = btn(key, kind="tiny", size=29)
            b.clicked[bool].connect(
                lambda _, k=key: self.inspect(
                    {
                        "nonfinite": MISSING,
                        "underflow": UNDER,
                        "overflow": len(self.d.counts),
                    }[k]
                )
            )
            h.addWidget(b)
            self.flows[key] = b
        l.addWidget(stats)
        self.tray, tr = stack(True, (9, 0, 9, 7), 0, "card")
        self.body.addWidget(self.tray)
        bar, h = stack(False, (7, 0, 1, 0), 8)
        bar.setFixedHeight(44)
        h.addWidget(symbol("table", SUB, 16))
        self.detail = label("Bin table", 13, TEXT, True)
        self.detail.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        h.addWidget(self.detail)
        self.share = label("", 13, MINT, True)
        h.addWidget(self.share)
        h.addStretch()
        self.keep = btn(
            "Keep in range",
            hint="Add bounds as cuts to exclude missing values and both tails",
            kind="border",
            size=30,
        )
        self.keep.clicked.connect(lambda: self.add_cuts.emit(self.d.range_filters()))
        h.addWidget(self.keep)
        self.use = btn(
            " Use as filter",
            "filter",
            "Apply the inspected interval to the whole study",
            "action",
            30,
            15,
            LAV,
        )
        self.use.clicked.connect(self.apply_selection)
        h.addWidget(self.use)
        self.back = btn(
            " All bins", "hist", "Back to the complete histogram", size=31, isize=15
        )
        self.back.clicked.connect(self.reset_detail)
        h.addWidget(self.back)
        self.tip = label("Click a bin to inspect   ·   Ctrl + click to combine", 12, SUB)
        h.addWidget(self.tip)
        self.empty_bins = btn("Show empty bins", kind="border", size=29)
        self.empty_bins.setCheckable(True)
        self.empty_bins.clicked.connect(self.fill_ledger)
        h.addWidget(self.empty_bins)
        tr.addWidget(bar)
        self.summary = ReadoutLabel(12, TEXT)
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.summary.setMinimumHeight(25)
        self.summary.hide()
        tr.addWidget(self.summary)
        self.pages = QStackedWidget()
        tr.addWidget(self.pages, 1)
        self.ledger = QTableWidget(0, 6)
        self.ledger.setObjectName("studyGrid")
        self.ledger.setAlternatingRowColors(True)
        self.ledger.setHorizontalHeaderLabels(
            ["Bin", "Interval", "Entries", "Fraction", "Density", "Cumulative"]
        )
        self.ledger.setShowGrid(False)
        self.ledger.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ledger.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ledger.setSelectionMode(QAbstractItemView.SingleSelection)
        self.ledger.verticalHeader().hide()
        self.ledger.verticalHeader().setDefaultSectionSize(30)
        self.ledger.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        header = self.ledger.horizontalHeader()
        header.setFixedHeight(32)
        header.setFont(font(12, True))
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        self.ledger.setColumnWidth(0, 65)
        self.ledger.cellClicked.connect(lambda row, col: self.inspect(
            self.ledger_bins[row], bool(QApplication.keyboardModifiers() & Qt.ControlModifier)
        ))
        self.ledger.cellActivated.connect(lambda row, col: self.inspect(self.ledger_bins[row]))
        self.pages.addWidget(self.ledger)
        self.records = Records()
        self.records.setObjectName("studyGrid")
        self.records.setAlternatingRowColors(True)
        self.pages.addWidget(self.records)
        self.records.doubleClicked.connect(
            lambda idx: self.open_record.emit(
                int(self.records.model_data.study.ids[idx.row()])
            )
        )
        self.records.setToolTip(
            "Double-click a row to locate it in Scatter. Ctrl+C copies a cell."
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.bin_button.setVisible(self.width() >= 770)
        compact = self.width() < 755
        if compact != self.compact:
            self.compact = compact
            if compact:
                self.header_stack.insertWidget(1, self.sub)
            else:
                self.title_stack.addWidget(self.sub)
            self.sub.show()
            for box in self.stat_boxes:
                box.setDirection(QHBoxLayout.Direction.TopToBottom if compact else QHBoxLayout.Direction.LeftToRight)
                box.setSpacing(1 if compact else 5)
        if self.d:
            self.flow_labels()
        self.adjust_caption()
        if self.d is not None:
            self.update_subtitle()
        self.tray.setFixedHeight(
            85 + 30 * max(2, min(6, (self.height() - 440) // 63 + 1))
        )
        self.update_empty_note()
        self.tip.setVisible(self.inspection is None and self.width() >= 840
                            and self.d is not None and self.d.n == len(self.s.ids) and self.d.n > 0)
        self.back.setText(" All bins" if self.width() >= 680 else "")
        self.use.setText(" Use as filter" if self.width() >= 680 else "")
        margin = 13 if self.width() < 880 else 20
        self.body.setContentsMargins(margin, margin, margin, 0)
        self.title.setFont(font(16 if self.width() < 800 else 21, True, -0.55))

    def adjust_caption(self):
        if self.inspection is not None:
            full = self.inspection.caption
            short = full.split("·")[0].strip() if full.startswith("Bin ") else "Selected bins"
            available = self.width() - (455 if self.width() >= 680 else 365)
            self.detail.setText(full if self.detail.fontMetrics().horizontalAdvance(full) < available else short)
            self.detail.setToolTip(full)

    def update_subtitle(self):
        d = self.d
        short = f"{d.n:,} in range   ·   {len(d.counts)} bins"
        full = short + "   ·   " + widths(d.spec, study=self.s) + ("   ·   Log Y" if d.spec.log_y else "   ·   Linear Y")
        self.sub.present(full, short, f"{d.n:,} · {len(d.counts)} bins", f"{len(d.counts)} bins")

    def flow_labels(self):
        names = ("Under", "Over", "Missing") if self.width() >= 755 else ("↓", "↑", "NA")
        for (key, b), title in zip(self.flows.items(), names):
            n = self.d.stats[key]
            b.setText(f"{title}  {n:,}")
            b.setAccessibleName(f"{key} rows: {n:,}")

    def switch(self, i):
        self.s.hist = replace(self.s.hist, mode=MODES[i])
        self.show_study(self.s)

    def toggle_grid(self, checked):
        self.s.hist = replace(self.s.hist, grid=checked)
        self.show_study(self.s)

    def show_study(self, s):
        same = (self.s is s and self.d is not None and self.d.spec.field == s.hist.field
                and self.d.spec.edges == s.hist.edges and self.d.spec.closed == s.hist.closed
                and self.source_ids is s.ids and self.source_ref is s.src)
        previous = self.picked_bins.copy() if same else set()
        self.s = s
        self.source_ids, self.source_ref = s.ids, s.src
        d = self.d = measure(s)
        self.title.setText(heading(s))
        self.title.setToolTip(heading(s))
        self.update_subtitle()
        self.grid.setChecked(s.hist.grid)
        self.modes.button(MODES.index(s.hist.mode)).setChecked(True)
        self.highlights.clear()
        self.excluded = (
            excluded_counts(s, d) if s.cuts and s.excluded_style != "Hidden" else None
        )
        self.ax, self.bars = render(self.canvas.figure, s, d, excluded=self.excluded)
        if hasattr(self, "controls"):
            self.controls.rendered(counts=s.hist.mode == "Counts")
        self.canvas.draw_idle()
        for key, val in self.statlabels.items():
            x = d.stats[key]
            desc = {"mean": "Mean", "median": "Median", "std_population": "Population σ (N)"}[key]
            if x is None:
                val.present("—", exact=f"{desc} unavailable")
            else:
                precise = repr(float(x))
                variants = []
                for places in range(6, 1, -1):
                    value = f"{x:.{places}g}"
                    variants.append(value if float(value) == float(x) else "≈" + value)
                val.present(*variants, exact=f"{desc} · {self.s.label(d.spec.field)} · {precise} (in range)")
        self.flow_labels()
        for key, b in self.flows.items():
            n = d.stats[key]
            b.setToolTip(
                f"{n:,} "
                + ("missing or nonfinite" if key == "nonfinite" else key)
                + (" row" if n == 1 else " rows")
            )
            b.setEnabled(bool(n))
            b.setStyleSheet(
                "color:#ffce94;background:#332838;border:1px solid #664551"
                if n
                else "color:#98a4bd"
            )
        if not same:
            self.empty_bins.setChecked(False)
        self.fill_ledger()
        self.reset_detail()
        if previous:
            self._inspect(previous)

    def fill_ledger(self):
        s, d = self.s, self.d
        # Row numbers in Qt can change. Scientific bin indices never do.
        visible = not s.cuts or self.empty_bins.isChecked()
        self.ledger_bins = [j for j, count in enumerate(d.counts) if visible or count]
        self.ledger.setRowCount(len(self.ledger_bins))
        self.ledger.clearSelection()
        self.ledger.setCurrentCell(-1, -1)
        self.empty_bins.setText("Hide empty bins" if visible else "Show empty bins")
        self.empty_bins.setToolTip("Include or hide intervals with no selected entries.")
        self.update_empty_note()
        cum = 0
        for row, j in enumerate(self.ledger_bins):
            count = d.counts[j]
            cum += int(count)
            vals = [
                str(j + 1),
                d.bounds(j),
                f"{count:,}",
                f"{d.fractions[j]:.4%}",
                f"{d.density[j]:.7g}",
                f"{cum / d.n:.4%}" if d.n else "—",
            ]
            if not d.n:
                vals[3:] = ["—"] * 3
            for i, v in enumerate(vals):
                cell = QTableWidgetItem(v)
                cell.setToolTip(v)
                if d.n and i >= 3:
                    exact = (d.fractions[j], d.density[j], cum / d.n)[i - 3]
                    cell.setToolTip(f"{v}   ·   {float(exact)!r}")
                if i == 1:
                    cell.setToolTip(f"{s.hist.edges[j]!r}  →  {s.hist.edges[j + 1]!r}    ·    {widths(s.hist, j, study=s)}")
                self.ledger.setItem(row, i, cell)
        self.ledger.scrollToTop()

    def update_empty_note(self):
        if self.d is None or self.inspection is not None:
            return
        missing = len(self.d.counts) - len(self.ledger_bins)
        self.share.setVisible(bool(self.s.cuts and missing) and (self.width() >= 610 or not self.d.n))
        units = "bin" if missing == 1 else "bins"
        self.share.setText(f"{missing} empty {units} hidden" if self.d.n else "No entries in range")
        self.share.setToolTip(self.share.text())

    def bin_at(self, e):
        if e.inaxes != self.ax or e.xdata is None or not self.d.n:
            return None
        edges = self.s.hist.edges
        i = int(np.searchsorted(edges, e.xdata, side="right") - 1)
        if e.xdata == edges[-1] and self.s.hist.closed:
            i -= 1
        return i if 0 <= i < len(self.d.counts) else None

    def click(self, event):
        if event.button != 1 or self.canvas.widgetlock.locked():
            return
        k = self.bin_at(event)
        if k is not None:
            if self.s.cuts and not self.d.counts[k] and not self.empty_bins.isChecked():
                return
            modifiers = getattr(event, "modifiers", ()) or ()
            gui = getattr(event, "guiEvent", None)
            combine = "ctrl" in modifiers or "control" in modifiers
            if gui is not None:
                combine |= bool(gui.modifiers() & Qt.ControlModifier)
            self.inspect(k, combine)

    def move(self, event):
        k = self.bin_at(event)
        if k is not None:
            n = self.d.counts[k]
            self.hover.emit(
                f"{self.d.bounds(k)}   ·   {widths(self.d.spec, k, study=self.s)}   ·   "
                f"{n:,} entries   ·   {fraction(n, self.d.n)} in range"
                + (f"   ·   {self.excluded[k]:,} excluded" if self.excluded is not None else "")
            )
        else:
            self.hover.emit("")

    def reset_detail(self):
        for artist in self.highlights:
            artist.remove()
        if self.highlights:
            self.canvas.draw_idle()
        self.highlights.clear()
        self.highlight = self.showing = self.inspection = None
        self.picked_bins.clear()
        self.ledger.clearSelection()
        self.pages.setCurrentIndex(0)
        self.detail.setText("Bin table")
        self.adjust_caption()
        self.detail.setToolTip("")
        self.summary.clear()
        self.empty_bins.setVisible(bool(self.s.cuts) and bool((self.d.counts == 0).any()))
        self.update_empty_note()
        self.summary.hide()
        self.back.hide()
        self.use.hide()
        self.keep.setVisible(0 < self.d.n < len(self.s.ids))
        self.tip.setVisible(self.width() >= 840 and self.d.n == len(self.s.ids) and self.d.n > 0)

    def inspect(self, k, combine=False):
        if self.tray.isHidden():
            self.expand.emit()
        keys = {k}
        if combine and 0 <= k < len(self.d.counts):
            keys ^= {i for i in self.picked_bins if 0 <= i < len(self.d.counts)}
        self._inspect(keys)

    def _inspect(self, keys):
        self.reset_detail()
        if not keys:
            return
        d = self.d
        info = self.inspection = inspect_bins(self.s, d, keys)
        self.picked_bins = set(keys)
        self.showing = next(iter(keys)) if len(keys) == 1 else None
        for start, end in runs(keys):
            if 0 <= start <= end < len(d.counts):
                self.highlights.append(self.ax.axvspan(
                    d.spec.edges[start], d.spec.edges[end + 1],
                    color="#ffb738", alpha=0.29, zorder=4, gid="hds-inspection",
                ))
        if self.highlights:
            self.highlight = self.highlights[0]
            self.canvas.draw_idle()
        subset = SimpleNamespace(ids=info.ids, src=self.s.src, x=d.spec.field, y=None)
        self.records.populate(subset)
        self.records.scrollToTop()
        self.pages.setCurrentIndex(1)
        self.empty_bins.hide()
        self.detail.setText(info.caption)
        self.adjust_caption()
        self.detail.setToolTip(info.caption)
        n = len(info.ids)
        self.share.setText(f"{n:,} {'row' if n == 1 else 'rows'}   ·   {info.share}")
        self.share.show()
        self.share.setToolTip(f"{info.caption}   ·   {self.share.text()}")
        note = info.summary
        if len(keys) > 1 and not info.cuts and len(runs(keys)) > 1:
            note += "    ·    Separate ranges · inspect only"
        parts = note.split("    ·    ")
        compact = "  ·  ".join(parts[:3])
        self.summary.present(note, compact, parts[0], exact=note + "\nStatistics use the original observations. σ uses N.")
        self.summary.show()
        self.tip.hide()
        self.keep.setVisible(self.showing in (UNDER, len(d.counts)) and d.n > 0 and self.width() > 700)
        self.back.show()
        self.use.setVisible(bool(info.cuts))

    def apply_selection(self):
        if self.inspection is not None and self.inspection.cuts:
            self.add_cuts.emit(list(self.inspection.cuts))
