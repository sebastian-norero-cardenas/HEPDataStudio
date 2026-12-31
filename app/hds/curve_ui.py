# SPDX-License-Identifier: GPL-3.0-only
"""A single comparison workspace shared by open studies."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from .center import Mark, Title
from .curve_dialogs import AddSeries, Labels, StyleEditor
from .curve_plot import render
from .curves import Board, evaluate
from .designer import Designer
from .figure_tools import FigureTools
from .figure_spec import check_band, intervals
from .inspector import Inspector
from .style import (
    CARD,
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


class Swatch(QWidget):
    def __init__(self, c):
        super().__init__()
        self.series = c
        self.setFixedSize(34, 20)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.series
        color = QColor(c.color if c.visible else "#515a70")
        if c.line != "Points":
            p.setPen(
                QPen(
                    color,
                    2,
                    {
                        "Solid": Qt.SolidLine,
                        "Dotted": Qt.DotLine,
                        "Dashed": Qt.DashLine,
                        "Dash-dot": Qt.DashDotLine,
                    }[c.line],
                )
            )
            p.drawLine(0, 10, 34, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.translate(17, 10)
        if c.marker == "Circle":
            p.drawEllipse(QPointF(0, 0), 4.3, 4.3)
        elif c.marker == "Square":
            p.drawRect(-4, -4, 8, 8)
        elif c.marker == "Plus":
            p.drawRect(-2, -5, 4, 10)
            p.drawRect(-5, -2, 10, 4)
        elif c.marker != "None":
            pts = {
                "Triangle": [(0, -5), (5, 4), (-5, 4)],
                "Down": [(0, 5), (5, -4), (-5, -4)],
                "Diamond": [(0, -5), (5, 0), (0, 5), (-5, 0)],
            }[c.marker]
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.end()


class Curves(QWidget):
    open_record = Signal(object, int)
    info = Signal(str)

    def __init__(self, examples):
        super().__init__()
        self.board = Board()
        self.traces = []
        self.guides = []
        self.immersive = False
        self.study_list = list
        self.layout_root = QHBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(0)
        self.sidebar(examples)
        box, self.body = stack(True, (20, 18, 20, 0), 12)
        self.layout_root.insertWidget(0, box, 1)
        self.chart()
        self.canvas.hds_kind = "curves"
        self.controls = FigureTools(self.canvas, "curves", self.refresh, opened=False)
        self.curve_controls.addWidget(self.controls)
        self.inspector()

    def sidebar(self, examples):
        self.side = Inspector(4, (17, 18, 17, 16), 10)
        rail = self.side.scroller()
        content, l = stack(True, 0, 9)
        self.curve_controls = l
        rail.setWidget(content)
        self.side.set_panel_width(288)
        self.layout_root.addWidget(self.side)
        t, h = stack(False, 0, 2)
        h.addWidget(label("COMPARISON", 11, MUTE, True, 1.2))
        h.addStretch()
        examples_button = btn(
            " Examples", "library", "Open an example", size=28, isize=15
        )
        from .discovery import bind_examples
        bind_examples(examples_button, examples)
        h.addWidget(examples_button)
        l.addWidget(t)
        l.addWidget(line())
        t, h = stack(False, 0, 8)
        h.addWidget(symbol("curves", LAV, 18))
        self.nseries = label("Series", 15, TEXT, True, -0.25)
        h.addWidget(self.nseries)
        h.addStretch()
        self.clear = btn("Clear", hint="Remove all curves from the plot", size=26)
        self.clear.clicked.connect(self.clear_plot)
        h.addWidget(self.clear)
        l.addWidget(t)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(79)
        l.addWidget(self.scroll, 1)
        self.add = btn(
            " Add series",
            "plus",
            "Add from one or more open studies",
            "action",
            36,
            16,
            LAV,
        )
        self.add.clicked.connect(lambda: self.add_series())
        l.addWidget(self.add)
        l.addSpacing(4)
        l.addWidget(line())
        t, h = stack(False, 0, 7)
        h.addWidget(symbol("axes", LAV, 16))
        h.addWidget(label("Axes", 14, TEXT, True))
        h.addStretch()
        self.logx = btn("Log X", kind="tiny", size=30)
        self.logy = btn("Log Y", kind="tiny", size=30)
        for b in [self.logx, self.logy]:
            b.setCheckable(True)
            b.clicked.connect(self.scale)
            h.addWidget(b)
        l.addWidget(t)
        self.labels = btn(
            " Plot labels", "edit", "Edit title and axis labels", "border", 34, 15
        )
        self.labels.clicked.connect(self.edit_labels)
        l.addWidget(self.labels)
        l.addSpacing(3)
        l.addWidget(line())
        t, h = stack(False, 0, 6)
        h.addWidget(symbol("target", MINT, 16))
        h.addWidget(label("Reference", 14, TEXT, True))
        h.addStretch()
        self.ratio = btn(
            "Ratio plot",
            hint="Plot Y divided by the reference at exact X matches",
            kind="tiny",
            size=30,
        )
        self.ratio.setCheckable(True)
        self.ratio.clicked.connect(self.relative)
        h.addWidget(self.ratio)
        l.addWidget(t)
        self.ref = Combo()
        self.ref.setAccessibleName("Reference series")
        self.ref.currentIndexChanged.connect(self.reference)
        l.addWidget(self.ref)
        self.note = label("Exact X matches only", 11, SUB)
        l.addWidget(self.note)

    def chart(self):
        card, l = stack(True, (15, 13, 15, 9), 7, "card")
        self.body.addWidget(card, 1)
        head, h = stack(False, (6, 0, 0, 0), 9)
        l.addWidget(head)
        h.addWidget(Mark(4))
        titles, t = stack(True, 0, 2)
        self.title = Title("")
        self.sub = label("", 12, SUB)
        for w in (self.title, self.sub):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            t.addWidget(w)
        h.addWidget(titles, 1)
        self.badge = label("", 11, MINT, True, 0.2)
        self.design = btn(
            " Figure designer",
            "studio",
            "Design a publication figure   ·   Ctrl+D",
            "action",
            35,
            17,
            LAV,
        )
        self.design.clicked.connect(self.design_figure)
        h.addWidget(self.design)
        self.load_btn = btn(
            "", "folder", "Open a comparison (.hds)   ·   Ctrl+Shift+O", size=32
        )
        self.save_btn = btn(
            "", "save", "Save comparison with full CSV sources   ·   Ctrl+S", size=32
        )
        h.addWidget(self.load_btn)
        h.addWidget(self.save_btn)
        h.addWidget(self.badge)
        h.addSpacing(5)
        box, r = stack(False, 4, 3, "tool")
        self.reset = btn("", "reset", "Fit curves   ·   Home", size=30, isize=16)
        self.reset.clicked.connect(self.home)
        self.grid = btn("", "grid", "Toggle grid", size=30, isize=16)
        self.grid.setCheckable(True)
        self.grid.clicked.connect(self.toggle_grid)
        self.big = btn("", "expand", "Focus on curves   ·   F11", size=30, isize=16)
        self.big.clicked.connect(self.expand)
        for b in (self.reset, self.grid, self.big):
            r.addWidget(b)
        h.addWidget(box)
        self.canvas = FigureCanvasQTAgg(
            Figure(figsize=(7, 4), facecolor=CARD, dpi=100, layout="constrained")
        )
        self.canvas.setMinimumSize(245, 145)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.setCursor(Qt.CrossCursor)
        self.canvas.mpl_connect("button_press_event", self.clicked)
        self.canvas.mpl_connect("scroll_event", self.zoom)
        from .figure_view import save_as, save_button
        self.save_figure = save_button(lambda: save_as(self.canvas, self.canvas.figure), compact=True)
        r.addWidget(self.save_figure)
        l.addWidget(self.canvas, 1)

    def inspector(self):
        self.tray, l = stack(True, (9, 0, 9, 7), 0, "card")
        self.body.addWidget(self.tray)
        head, h = stack(False, (8, 0, 3, 0), 8)
        head.setFixedHeight(44)
        h.addWidget(symbol("target", LAV, 17))
        h.addWidget(label("Compare at X", 13, TEXT, True))
        self.left = btn("", "left", "Previous sampled coordinate", size=26, isize=14)
        self.right = btn("", "right", "Next sampled coordinate", size=26, isize=14)
        self.left.clicked.connect(lambda: self.step(-1))
        self.right.clicked.connect(lambda: self.step(1))
        self.coord = label("", 13, MINT, True)
        self.coord.setTextInteractionFlags(Qt.TextSelectableByMouse)
        h.addWidget(self.left)
        h.addWidget(self.coord)
        h.addWidget(self.right)
        h.addStretch()
        self.tip = label("Double-click a value to open its source row", 12, SUB)
        h.addWidget(self.tip)
        self.fold = btn("", "down", "Toggle comparison table", size=26, isize=15)
        self.fold.clicked.connect(self.fold_table)
        h.addWidget(self.fold)
        l.addWidget(head)
        self.table = QTableWidget(0, 5)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(31)
        header = self.table.horizontalHeader()
        header.setFont(font(12, True))
        header.setFixedHeight(32)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setMinimumSectionSize(65)
        header.sectionResized.connect(self.fit_numbers)
        header.setSectionResizeMode(QHeaderView.Interactive)
        self.table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.table.cellDoubleClicked.connect(self.locate)
        l.addWidget(self.table, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not hasattr(self, "table"):
            return
        compact = self.width() < 1180
        self.side.set_panel_width(266 if compact else 288)
        self.side.form.setSpacing(6 if self.height() < 675 else 10)
        self.tip.setVisible(not compact)
        self.badge.setVisible(not compact)
        self.design.setText(" Design" if compact else " Figure designer")
        m = 13 if compact else 19
        self.body.setContentsMargins(m, 14 if self.height() < 700 else 18, m, 0)
        self.title.setFont(font(17 if compact else 21, True, -0.5))
        self.resize_tray()

    def resize_tray(self):
        n = max(2, min(5, (self.height() - 385) // 63))
        self.tray.setFixedHeight(46 if self.table.isHidden() else 86 + n * 31)
        w = max(655, self.width() - (0 if self.immersive else self.side.width()) - 80)
        for i, fraction in enumerate([0.215, 0.11, 0.28, 0.21, 0.185]):
            self.table.setColumnWidth(i, int(w * fraction))

    def fold_table(self):
        self.table.setVisible(self.table.isHidden())
        self.fold.setIcon(icon("up" if self.table.isHidden() else "down"))
        self.resize_tray()

    def expand(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.tray.setVisible(not self.immersive)
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))
        self.resize_tray()

    def rows(self):
        inner, l = stack(True, (0, 0, 2, 0), 7)
        for i, c in enumerate(self.board.series):
            w, r = stack(False, (8, 4, 4, 4), 5, "pill")
            w.setFixedHeight(48)
            r.addWidget(Swatch(c))
            name = btn(
                c.name.replace("&", "&&"),
                size=35,
                hint=f"Edit {c.name}\n{c.study.src.path.name}\nX   {c.x}\nY   {c.y}",
            )
            name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            name.setFont(font(13, True))
            name.setText(
                name.fontMetrics().elidedText(
                    name.text(), Qt.ElideRight, self.side.width() - 172
                )
            )
            name.setStyleSheet("text-align:left;color:" + (TEXT if c.visible else MUTE))
            name.clicked[bool].connect(lambda _, v=c: self.edit(v))
            r.addWidget(name, 1)
            eye = btn(
                "",
                "eye" if c.visible else "hidden",
                "Hide series" if c.visible else "Show series",
                size=25,
                isize=16,
            )
            eye.clicked[bool].connect(lambda _, v=c: self.visibility(v))
            r.addWidget(eye)
            remove = btn("", "close", "Remove series", size=23, isize=14)
            remove.clicked[bool].connect(lambda _, v=c: self.remove(v))
            r.addWidget(remove)
            l.addWidget(w)
        if not self.board.series:
            hint = label("Open CSV or add a series from an open study.", 12, SUB)
            hint.setWordWrap(True)
            l.addWidget(hint)
        l.addStretch()
        pos = self.scroll.verticalScrollBar().value()
        old = self.scroll.takeWidget()
        if old:
            old.hide()
            old.deleteLater()
        self.scroll.setWidget(inner)
        self.scroll.verticalScrollBar().setValue(pos)

    def clear_plot(self):
        if not self.board.series:
            return
        if (
            QMessageBox.question(
                self,
                "Clear comparison",
                "Remove all series from this plot? The source studies will stay open.",
            )
            == QMessageBox.Yes
        ):
            self.board = Board()
            self.refresh()

    def add_series(self, chosen=None):
        studies = self.study_list()
        if not studies:
            return
        chosen = chosen or [studies[-1][0]]
        d = AddSeries(self, self.board, studies, chosen)
        if d.exec() == QDialog.Accepted:
            if d.clear_first:
                self.board = Board()
            self.board.append(d.items)
            self.board.demo = False
            self.refresh()
        d.deleteLater()

    def edit(self, c):
        d = StyleEditor(self, self.board, c)
        if d.exec() == QDialog.Accepted:
            revised = d.result_series()
            self.board.demo = False
            self.board.series[self.board.series.index(c)] = revised
            if self.board.ref is c:
                self.board.ref = revised
            self.refresh()
        d.deleteLater()

    def design_figure(self):
        if not self.traces:
            return
        editor = Designer(self, self.board)
        if editor.exec() == QDialog.Accepted:
            self.board = editor.board
            self.refresh()
        editor.deleteLater()

    def edit_labels(self):
        d = Labels(self, self.board)
        if d.exec() == QDialog.Accepted:
            self.board.demo = False
            self.board.title = d.title.text().strip()
            self.board.xlabel = d.x.text().strip()
            self.board.ylabel = d.y.text().strip()
            self.refresh()
        d.deleteLater()

    def remove(self, c):
        self.board.series.remove(c)
        self.board.view = None
        self.refresh()

    def visibility(self, c):
        c.visible = not c.visible
        self.board.view = None
        self.refresh()

    def scale(self):
        self.board.logx = self.logx.isChecked()
        self.board.logy = self.logy.isChecked()
        self.home()

    def relative(self):
        self.board.ratios = self.ratio.isChecked()
        self.refresh()

    def toggle_grid(self):
        self.board.grid = self.grid.isChecked()
        self.refresh()

    def reference(self, index):
        if index >= 0:
            self.board.ref = self.board.visible()[index]
            self.refresh()

    def home(self):
        self.board.view = None
        self.refresh()

    binding = None

    def inputs(self):
        return id(self.board), tuple(
            (id(c), id(c.study.src), tuple(c.study.cuts)) for c in self.board.series
        )

    def refresh(self):
        b = self.board
        self.traces = evaluate(b)
        self.binding = self.inputs()
        self.design.setEnabled(any(len(t.order) for t in self.traces))
        self.save_btn.setEnabled(bool(b.series))
        self.title.setText(b.title)
        self.title.setToolTip(b.title)
        self.nseries.setText(f"Series   {len(self.traces)} / {len(b.series)}")
        self.clear.setEnabled(bool(b.series))
        self.logx.setChecked(b.logx)
        self.logy.setChecked(b.logy)
        self.grid.setChecked(b.grid)
        self.ratio.setChecked(b.ratios)
        self.ratio.setEnabled(len(self.traces) > 1)
        self.ref.blockSignals(True)
        self.ref.clear()
        self.ref.addItems([t.layer.name for t in self.traces])
        self.ref.setCurrentIndex(b.visible().index(b.ref) if b.ref else -1)
        self.ref.blockSignals(False)
        self.ref.setEnabled(bool(self.traces))
        self.rows()
        valid = sum(len(t.order) for t in self.traces)
        skipped = sum(len(t.rows) for t in self.traces) - valid
        sources = len({id(t.layer.study) for t in self.traces})
        detail = (
            f"{sources} source"
            + ("s" if sources != 1 else "")
            + f"   ·   {valid:,} points"
        )
        if skipped:
            detail += f"   ·   {skipped:,} omitted"
        if b.demo:
            source = (
                f"MG-A12   ·   {sum(int(t.y[t.order].sum()) for t in self.traces):,} events   ·   ±√N"
                if b.series and b.series[0].study.src.path.name == "Dimuon_counts.csv"
                else "micrOMEGAs"
            )
            detail = source + "   ·   " + detail
        self.y_intervals = {}
        skipped_intervals = 0
        for t in self.traces:
            err = intervals(t, b)
            if err is not None:
                self.y_intervals[t.layer] = err
                skipped_intervals += len(t.order) - int(err.valid.sum())
                try:
                    check_band(t, err)
                except ValueError:
                    detail += "   ·   Unordered X — showing bars"
        if skipped_intervals:
            detail += f"   ·   {skipped_intervals} intervals omitted"
        self.sub.setText(detail)
        self.sub.setToolTip(detail)
        self.badge.setText(
            ("LOG" if b.logx else "LIN") + "  /  " + ("LOG" if b.logy else "LIN")
        )
        self.xs = (
            np.unique(np.concatenate([t.x[t.order] for t in self.traces]))
            if valid
            else np.array([])
        )
        if b.cursor is None or b.cursor not in self.xs:
            b.cursor = float(self.xs[len(self.xs) // 2]) if valid else None
        self.top, self.lower = render(self.canvas.figure, b, self.traces)
        self.controls.rendered()
        self.guides = []
        self.inspect()
        self.info.emit(
            "Click near a sample to compare   ·   Scroll to zoom   ·   Edit a series by clicking its name"
        )

    def inspect(self):
        for g in self.guides:
            g.remove()
        self.guides = []
        b = self.board
        name = b.ylabel or "Y"
        if "$" in name and b.paper.math:
            names = {t.layer.y for t in self.traces}
            name = next(iter(names)) if len(names) == 1 else "Y"
        self.table.setHorizontalHeaderLabels(
            ["Series", "Row", name, "Y / reference", "Match"]
        )
        self.table.setRowCount(0)
        self.lookup = []
        x = b.cursor
        self.left.setEnabled(bool(x is not None and x > self.xs[0]))
        self.right.setEnabled(bool(x is not None and x < self.xs[-1]))
        self.coord.setText(repr(x) if x is not None else "—")
        if x is not None:
            for ax in self.canvas.figure.axes:
                self.guides.append(
                    ax.axvline(
                        x, ls=(0, (3, 4)), lw=0.9, color="#a4b3cf", alpha=0.72, zorder=1
                    )
                )
            for t in self.traces:
                c = t.layer
                matches = t.at(x)
                valid = matches[t.valid[matches]]
                if len(valid):
                    self.guides.append(
                        self.top.plot(
                            t.x[valid],
                            t.y[valid],
                            "o",
                            ms=10.8,
                            mec=c.color,
                            mfc="none",
                            mew=1.1,
                            scalex=False,
                            scaley=False,
                            zorder=6,
                        )[0]
                    )
                for j in matches[:100] if len(matches) else [None]:
                    r = len(self.lookup)
                    self.table.insertRow(r)
                    row = int(t.rows[j]) if j is not None else None
                    self.lookup.append((c.study, row))
                    vals = [
                        c.name,
                        str(row + 1) if row is not None else "—",
                        "—",
                        "—",
                        "No sample",
                    ]
                    if row is not None:
                        vals[2] = c.study.src.raw.item(row, c.y) or "Blank"
                        key = t.reason[j] or t.status[j]
                        vals[4] = {
                            "ok": "Reference" if c is b.ref else "Exact",
                            "no_match": "No match",
                            "zero_reference": "Zero ref.",
                            "duplicate_x": "Duplicate X",
                            "duplicate_reference": "Duplicate ref.",
                            "invalid_reference": "Invalid ref.",
                            "nonfinite": "Not finite",
                            "not_plotted_by_source": "MW omitted",
                        }.get(key, key.replace("_", " "))
                        if np.isfinite(t.ratios[j]):
                            vals[3] = f"{t.ratios[j]:.10g}"
                    for col, v in enumerate(vals):
                        cell = QTableWidgetItem(v)
                        value = (
                            repr(float(t.ratios[j]))
                            if col == 3 and j is not None and np.isfinite(t.ratios[j])
                            else v
                        )
                        tip = f"{c.study.src.path.name}   ·   {value}"
                        if col == 2 and j is not None and c in self.y_intervals:
                            e = self.y_intervals[c]
                            tip += (
                                f"\nY interval   [{float(e.lo[j])}, {float(e.hi[j])}]"
                                if e.status[j] == "ok"
                                else "\n" + e.status[j].replace("_", " ")
                            )
                        cell.setToolTip(tip)
                        if col == 0:
                            cell.setForeground(QColor(c.color))
                        if col == 4:
                            cell.setForeground(
                                QColor(
                                    MINT
                                    if v == "Exact"
                                    else LAV
                                    if v == "Reference"
                                    else "#ffbc85"
                                )
                            )
                        self.table.setItem(r, col, cell)
                if len(matches) > 100:
                    r = len(self.lookup)
                    self.table.insertRow(r)
                    self.lookup.append((c.study, None))
                    self.table.setItem(r, 0, QTableWidgetItem(c.name))
                    self.table.setItem(
                        r,
                        2,
                        QTableWidgetItem(f"+ {len(matches) - 100:,} rows in source"),
                    )
                    self.table.setItem(r, 4, QTableWidgetItem("Duplicate X"))
        self.fit_numbers()
        self.canvas.draw_idle()

    def fit_numbers(self):
        # An elided exponent changes the apparent magnitude. Keep the full cell in the tooltip.
        metrics = self.table.fontMetrics()
        for i in range(self.table.rowCount()):
            _, row = self.lookup[i]
            if row is None:
                continue
            for col in (2, 3):
                cell = self.table.item(i, col)
                text = cell.data(Qt.UserRole)
                if text is None:
                    text = cell.text()
                    cell.setData(Qt.UserRole, text)
                if metrics.horizontalAdvance(text) > self.table.columnWidth(col) - 20:
                    try:
                        text = f"{float(text):.8g}"
                    except ValueError:
                        pass
                cell.setText(text)

    def step(self, direction):
        if len(self.xs):
            k = int(self.xs.searchsorted(self.board.cursor))
            self.board.cursor = float(
                self.xs[min(len(self.xs) - 1, max(0, k + direction))]
            )
            self.inspect()

    def clicked(self, event):
        if self.canvas.widgetlock.locked():
            return
        if event.dblclick:
            self.home()
            return
        if not event.inaxes or event.button != 1 or not len(self.xs):
            return
        transform = self.top.get_xaxis_transform()
        xs = transform.transform(np.column_stack([self.xs, np.zeros(len(self.xs))]))[
            :, 0
        ]
        self.board.cursor = float(self.xs[np.argmin(abs(xs - event.x))])
        self.inspect()

    def zoom(self, event):
        if self.canvas.widgetlock.locked():
            return
        if not event.inaxes or not len(self.xs):
            return
        ax = self.top
        center = np.array(
            [
                event.x,
                event.y
                if event.inaxes is self.top
                else ax.bbox.y0 + ax.bbox.height / 2,
            ]
        )
        box = (ax.bbox.get_points() - center) * (
            0.8 if event.step > 0 else 1.25
        ) + center
        with np.errstate(over="ignore", under="ignore"):
            bounds = ax.transData.inverted().transform(box).T
        if not np.isfinite(bounds).all():
            return
        for pair, log in zip(bounds, (self.board.logx, self.board.logy)):
            if pair[0] >= pair[1] or (log and pair[0] <= 0):
                return
        ax.set_xlim(*bounds[0])
        ax.set_ylim(*bounds[1])
        self.board.view = (ax.get_xlim(), ax.get_ylim())
        self.canvas.draw_idle()

    def locate(self, r, col):
        source, row = self.lookup[r]
        if row is not None:
            self.open_record.emit(source, row)
