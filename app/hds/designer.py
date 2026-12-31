# SPDX-License-Identifier: GPL-3.0-only
"""A reversible print editor with an exact-page raster preview of the shared renderer."""

from dataclasses import replace

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from .curve_plot import paper_figure, save_curves
from .curves import evaluate
from .data import number
from .figure_spec import (
    COLORS,
    FONTS,
    GUIDES,
    KINDS,
    LEGENDS,
    MODES,
    PAPERS,
    Guide,
    Paper,
    Uncertainty,
    intervals,
    validate_design,
)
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


from .figure_view import PageView


class Sheet(QWidget):
    def __init__(self):
        super().__init__()
        self.image = None
        self.presentation = PageView(self)
        self.setMinimumSize(250, 190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(QPen(QColor("#292f42"), 1))
        for i in range(7, self.width(), 16):
            for j in range(7, self.height(), 16):
                p.drawPoint(i, j)
        if self.image is None:
            p.setPen(QColor(SUB))
            p.drawText(self.rect(), Qt.AlignCenter, "Adjust the settings to preview this page.")
            p.end()
            return
        r = self.image.rect().size()
        r.scale(self.width() - 66, self.height() - 52, Qt.KeepAspectRatio)
        w, h = r.width(), r.height()
        left, top = (self.width() - w) / 2, (self.height() - h) / 2 + 5
        rect = QRectF(left, top, w, h)
        for i in range(9, 0, -1):
            p.fillRect(rect.adjusted(-i * 1.4, -i, i * 1.4, i * 2), QColor(0, 0, 0, 10))
        p.drawImage(rect, self.image)
        p.setFont(font(11, True, 0.3))
        for vertical, size, total in ((False, self.mm[0], w), (True, self.mm[1], h)):
            p.save()
            if vertical:
                p.translate(left, top + h)
                p.rotate(-90)
            else:
                p.translate(left, top)
            p.setPen(QPen(QColor("#424a63"), 1))
            a = int(total / 2)
            for x, y in [(0, a - 39), (a + 39, int(total))]:
                p.drawLine(x, -15, y, -15)
            for x in (0, int(total)):
                p.drawLine(x, -19, x, -11)
            p.setPen(QColor(SUB))
            p.drawText(QRectF(a - 39, -24, 78, 18), Qt.AlignCenter, f"{size} mm")
            p.restore()
        p.end()


def copy_board(b):
    series = [replace(c) for c in b.series]
    return replace(
        b, series=series, guides=list(b.guides), ref=series[b.series.index(b.ref)] if b.ref else None
    )


class Designer(StudioDialog):
    def __init__(self, parent, board):
        super().__init__(parent)
        self.setWindowTitle("HEP Data Studio   /   Figure designer")
        self.setMinimumSize(900, 560)
        screen = parent.screen().availableGeometry()
        self.resize(min(1390, screen.width() - 45), min(854, screen.height() - 80))
        self.board = copy_board(board)
        self.busy = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        top, h = stack(False, (22, 0, 22, 0), 11, "bar")
        top.setFixedHeight(67)
        h.addWidget(symbol("brand", LAV, 32))
        h.addWidget(label("HEP Data Studio", 16, TEXT, True, -0.45))
        h.addWidget(label("  /  ", 17, MUTE))
        h.addWidget(label("Figure designer", 16, LAV, True, -0.3))
        h.addStretch()
        cancel = btn("Cancel", kind="quiet", size=36)
        cancel.clicked.connect(self.reject)
        self.export = btn(" Export…", "download", "Export the preview and data", "border", 37)
        self.apply = btn(" Apply design", "check", "Return to Curves with these changes", "primary", 37)
        self.export.clicked.connect(self.export_now)
        self.apply.clicked.connect(self.commit)
        for w in (cancel, self.export, self.apply):
            h.addWidget(w)
        root.addWidget(top)
        content, c = stack(False)
        root.addWidget(content, 1)
        left, self.left = stack(True, (22, 18, 22, 16), 10)
        c.addWidget(left, 1)
        row, r = stack(False, 0, 8)
        r.addWidget(symbol("page", MINT, 17))
        r.addWidget(label("PRINT PREVIEW", 11, SUB, True, 1.1))
        r.addStretch()
        self.format = label("", 12, SUB)
        r.addWidget(self.format)
        self.grid = btn(" Grid", "grid", "Toggle grid", "tiny", 30, 15)
        self.grid.setCheckable(True)
        self.grid.setChecked(board.grid)
        self.grid.clicked.connect(self.changed)
        r.addWidget(self.grid)
        self.left.addWidget(row)
        self.sheet = Sheet()
        self.left.addWidget(self.sheet, 1)
        self.left.addWidget(self.sheet.presentation.bar)
        self.stats, self.chips = stack(False, 0, 8)
        self.left.addWidget(self.stats)
        self.note = label("", 12, SUB)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(22)
        self.left.addWidget(self.note)
        side, sidebar = stack(True, (15, 18, 15, 0), 13, "side")
        side.setFixedWidth(357)
        c.addWidget(side)
        row, tabs = stack(False, 0, 2)
        sidebar.addWidget(row)
        self.tabs = []
        self.pages = QStackedWidget()
        for i, (title, pic) in enumerate([("Page", "page"), ("Series", "bars"), ("Guides", "guide")]):
            button = btn(" " + title, pic, title, "nav", 35, 16)
            button.setCheckable(True)
            button.clicked[bool].connect(lambda _, k=i: self.tab(k))
            tabs.addWidget(button, 1)
            self.tabs.append(button)
        sidebar.addWidget(line())
        sidebar.addWidget(self.pages, 1)
        self.fields = {}
        for add in (self.page_tab, self.series_tab, self.guides_tab):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            panel, self.form = stack(True, (4, 1, 9, 20), 9)
            scroll.setWidget(panel)
            self.pages.addWidget(scroll)
            add()
            self.form.addStretch()
        self.tab(0)
        self.busy = False
        self.preview()

    def tab(self, n):
        self.pages.setCurrentIndex(n)
        for i, t in enumerate(self.tabs):
            t.setChecked(i == n)

    def section(self, title, first=False):
        if not first:
            self.form.addSpacing(5)
            self.form.addWidget(line())
        self.form.addSpacing(3)
        self.form.addWidget(label(title, 11, MUTE, True, 1.15))

    def edit(self, value="", hint=""):
        w = QLineEdit(str(value))
        w.setPlaceholderText(hint)
        w.setFixedHeight(34)
        w.textChanged.connect(self.changed)
        return w

    def combo(self, items, initial=None):
        w = Combo()
        w.setFixedHeight(34)
        w.addItems(list(items))
        if initial is not None:
            w.setCurrentText(initial)
        w.currentIndexChanged.connect(self.changed)
        return w

    def field(self, title, *inputs):
        w, h = stack(False, 0, 6)
        desc = label(title, 12, SUB)
        desc.setFixedWidth(70)
        h.addWidget(desc)
        for edit in inputs:
            h.addWidget(edit, 0 if edit.maximumWidth() < 100 else 1)
        self.form.addWidget(w)
        self.fields[inputs[0]] = (w, desc)
        return w

    def hint(self, txt):
        v = label(txt, 12, SUB)
        v.setWordWrap(True)
        self.form.addWidget(v)
        return v

    def page_tab(self):
        b = self.board
        p = b.paper
        self.section("PAGE SIZE", True)
        self.preset = self.combo(["Custom", *PAPERS])
        self.w_mm = self.edit(p.width)
        self.h_mm = self.edit(p.height)
        self.field("Format", self.preset)
        cross = label("×", 14, MUTE)
        cross.setFixedWidth(12)
        self.field("W × H  mm", self.w_mm, cross, self.h_mm)
        self.preset.currentIndexChanged.disconnect(self.changed)
        self.preset.currentTextChanged.connect(self.set_preset)
        self.res = self.combo(["150 dpi", "240 dpi", "300 dpi", "600 dpi"], f"{p.dpi} dpi")
        self.field("PNG", self.res)
        self.section("TYPOGRAPHY")
        self.family = self.combo(FONTS, p.font)
        self.pt = self.combo([f"{k} pt" for k in range(6, 19)], f"{p.size} pt")
        self.pt.setFixedWidth(86)
        self.field("Font", self.family, self.pt)
        self.legend = self.combo(LEGENDS, p.legend)
        self.field("Legend", self.legend)
        self.section("LABELS")
        self.title = self.edit(b.title)
        self.x = self.edit(b.xlabel)
        self.y = self.edit(b.ylabel)
        for key, entry in [("Title", self.title), ("X axis", self.x), ("Y axis", self.y)]:
            self.field(key, entry)
        self.math = btn(" Math labels  ·  $…$", "edit", "Use Matplotlib MathText", "tiny", 33, 15)
        self.math.setCheckable(True)
        self.math.setChecked(p.math)
        self.math.clicked.connect(self.changed)
        self.form.addWidget(self.math)
        self.hint(r"Use TeX notation inside $…$, for example $m_{\mu\mu}$ [GeV].")
        self.match_preset()

    def set_preset(self, name):
        if self.busy or name not in PAPERS:
            return
        w, h, pt = PAPERS[name]
        self.busy = True
        self.w_mm.setText(str(w))
        self.h_mm.setText(str(h))
        self.pt.setCurrentText(f"{pt} pt")
        self.busy = False
        self.changed()

    def match_preset(self):
        key = (self.w_mm.text(), self.h_mm.text(), self.pt.currentText().split()[0])
        self.preset.blockSignals(True)
        self.preset.setCurrentText(
            next((n for n, v in PAPERS.items() if tuple(map(str, v)) == key), "Custom")
        )
        self.preset.blockSignals(False)

    def series_tab(self):
        self.section("SERIES", True)
        self.layer = self.combo(
            [c.name + ("" if c.visible else "   ·   hidden") for c in self.board.series]
        )
        self.form.addWidget(self.layer)
        self.caption = self.edit("", "Use series name")
        self.field("Legend", self.caption)
        self.section("Y UNCERTAINTY")
        self.mode = self.combo(MODES)
        self.kind = self.combo(KINDS)
        self.lo = self.combo([])
        self.hi = self.combo([])
        for a, b in [("Display", self.mode), ("Input", self.kind), ("ΔY", self.lo), ("Upper", self.hi)]:
            self.field(a, b)
        self.remark = self.hint("")
        self.section("INTERVAL COVERAGE")
        self.coverage = self.hint("")
        self.hint("Intervals belong to the main panel. Ratio errors require a correlation model.")
        self.layer.currentIndexChanged.disconnect(self.changed)
        self.layer.currentIndexChanged.connect(self.pick_layer)
        self.pick_layer(0)

    def pick_layer(self, i):
        if i < 0:
            return
        old = self.busy
        self.busy = True
        c = self.board.series[i]
        e = c.errors
        self.caption.setText(c.legend)
        self.mode.setCurrentText(e.mode)
        self.kind.setCurrentText(e.kind)
        for w, name in [(self.lo, e.low), (self.hi, e.high)]:
            w.clear()
            w.addItem("Choose column…", "")
            for k in c.study.src.numeric.columns:
                w.addItem(k, k)
            w.setCurrentIndex(max(0, w.findData(name)))
        self.busy = old
        self.interval_form()
        self.changed()

    def interval_form(self):
        active = self.mode.currentIndex() > 0
        k = self.kind.currentIndex()
        self.fields[self.kind][0].setVisible(active)
        self.fields[self.lo][0].setVisible(active)
        self.fields[self.hi][0].setVisible(active and k > 0)
        self.fields[self.lo][1].setText(["ΔY", "ΔY −", "Lower"][k])
        self.fields[self.hi][1].setText("ΔY +" if k == 1 else "Upper")
        self.remark.setText(
            [
                "Use a nonnegative error in Y units. Bounds are Y − ΔY and Y + ΔY.",
                "Choose nonnegative error magnitudes. Bounds are Y − ΔY− and Y + ΔY+.",
                "Use absolute endpoints with lower ≤ Y ≤ upper.",
            ][k]
            if active
            else "Select bars, a shaded band or both to use interval columns from this source."
        )

    def guides_tab(self):
        self.section("REFERENCE LINES & REGIONS", True)
        self.which = self.combo([])
        self.form.addWidget(self.which)
        self.which.currentIndexChanged.disconnect(self.changed)
        self.which.currentIndexChanged.connect(self.pick_guide)
        row, l = stack(False, 0, 5)
        self.new = btn(" Add guide", "plus", kind="action", size=34)
        self.delete = btn(" Remove", "close", kind="border", size=34)
        self.new.clicked.connect(self.add_guide)
        self.delete.clicked.connect(self.remove_guide)
        l.addWidget(self.new, 1)
        l.addWidget(self.delete)
        self.form.addWidget(row)
        self.section("COORDINATES")
        self.gtype = self.combo(GUIDES)
        self.gstart = self.edit()
        self.gend = self.edit()
        self.gname = self.edit("", "Optional legend entry")
        self.ink = self.combo(COLORS)
        for i, (name, col) in enumerate(COLORS.items()):
            self.ink.setItemIcon(i, icon("point", col, 16))
        self.inputs = (self.gtype, self.gstart, self.gend, self.gname, self.ink)
        for name, edit in zip(["Type", "From", "To", "Legend", "Color"], self.inputs, strict=True):
            self.field(name, edit)
        self.hint(
            "Guides use main-panel data coordinates. They leave the plotted sample and the axis range unchanged."
        )
        self.g_entries = [
            [g.kind, str(g.start), "" if g.end is None else str(g.end), g.label, g.color]
            for g in self.board.guides
        ]
        self.relist(0)

    def relist(self, i):
        self.which.blockSignals(True)
        self.which.clear()
        for j, v in enumerate(self.g_entries):
            self.which.addItem(f"{j + 1:02}    {v[3] or v[0]}")
        self.which.setCurrentIndex(min(len(self.g_entries) - 1, max(0, i)))
        self.which.blockSignals(False)
        self.new.setEnabled(len(self.g_entries) < 12)
        self.pick_guide(self.which.currentIndex())

    def add_guide(self):
        x = self.board.cursor
        self.g_entries.append(["X line", str(x if x is not None else 1), "", "", "Iris"])
        self.relist(len(self.g_entries) - 1)

    def remove_guide(self):
        i = self.which.currentIndex()
        if i >= 0:
            self.g_entries.pop(i)
            self.relist(i)

    def pick_guide(self, i):
        old = self.busy
        self.busy = True
        self.delete.setEnabled(i >= 0)
        self.which.setEnabled(i >= 0)
        for w in self.inputs:
            w.setEnabled(i >= 0)
        for w, v in zip(
            self.inputs, self.g_entries[i] if i >= 0 else ["X line", "", "", "", "Iris"], strict=True
        ):
            if isinstance(w, QLineEdit):
                w.setText(v)
            else:
                w.setCurrentText(v)
        self.busy = old
        self.guide_form()
        self.changed()

    def guide_form(self):
        region = "region" in self.gtype.currentText()
        self.fields[self.gend][0].setVisible(region)
        self.fields[self.gstart][1].setText("From" if region else "Position")

    def changed(self, *_):
        if self.busy:
            return
        self.match_preset()
        self.interval_form()
        self.guide_form()
        c = self.board.series[self.layer.currentIndex()]
        c.legend = self.caption.text().strip()
        c.errors = Uncertainty(
            self.mode.currentText(),
            self.kind.currentText(),
            self.lo.currentData() or "",
            self.hi.currentData() or "",
        )
        i = self.which.currentIndex()
        if i >= 0:
            g = self.g_entries[i] = [
                w.text() if isinstance(w, QLineEdit) else w.currentText() for w in self.inputs
            ]
            self.which.setItemText(i, f"{i + 1:02}    {g[3] or g[0]}")
        self.note.setText("Updating preview…")
        self.apply.setEnabled(False)
        self.export.setEnabled(False)
        self.timer.start(200)

    def collect(self):
        b = self.board
        try:
            b.paper = Paper(
                int(self.w_mm.text()),
                int(self.h_mm.text()),
                self.family.currentText(),
                int(self.pt.currentText().split()[0]),
                self.legend.currentText(),
                int(self.res.currentText().split()[0]),
                self.math.isChecked(),
            )
        except ValueError as error:
            raise ValueError("Enter whole millimetres for width and height.") from error
        b.title, b.xlabel, b.ylabel = [w.text() for w in (self.title, self.x, self.y)]
        b.grid = self.grid.isChecked()
        b.guides = [
            Guide(k, number(x), number(y) if "region" in k else None, name, color)
            for k, x, y, name, color in self.g_entries
        ]
        validate_design(b)
        b.demo = False
        return b

    def preview(self):
        self.timer.stop()
        try:
            b = self.collect()
            traces = evaluate(b)
            fig, _, _ = paper_figure(b, traces)
            self.sheet.presentation.bind(fig)
            self.sheet.mm = (b.paper.width, b.paper.height)
            self.format.setText(f"PDF    ·    SVG    ·    PNG   {b.paper.dpi} dpi    ")
            bad = self.draw_stats(traces)
            inactive = sum(not g.usable(b) for g in b.guides)
            extra = f"   ·   {inactive} guides outside log domain" if inactive else ""
            self.note.setText(
                (f"{bad} invalid Y intervals omitted" if bad else "Ready to export")
                + f"    ·    {len(traces)} visible series    ·    {len(b.guides) - inactive} active guides"
                + extra
            )
            self.note.setStyleSheet("color:" + ("#ffb07b" if bad or inactive else MINT))
            good = True
        except Exception as error:  # noqa: BLE001 - the draft remains editable
            self.sheet.image = None
            self.sheet.presentation.bind(None)
            self.note.setText(str(error)[:220])
            self.note.setStyleSheet("color:#ffae83")
            self.coverage.setText("Check interval settings and page layout.")
            self.stats.hide()
            good = False
        self.apply.setEnabled(good)
        self.export.setEnabled(good)
        self.sheet.update()
        return good

    def draw_stats(self, traces):
        while self.chips.count():
            old = self.chips.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.stats.show()
        bad = 0
        self.coverage.setText("This series is hidden. Show it in Curves to include it in the preview.")
        for j, t in enumerate(traces):
            c = t.layer
            err = intervals(t, self.board)
            n = len(t.order)
            count = int(err.valid.sum()) if err is not None else 0
            if err is not None:
                bad += n - count
            i = self.board.series.index(c)
            if i == self.layer.currentIndex():
                self.coverage.setText(
                    f"{count} of {n} plotted points have valid intervals."
                    if err
                    else f"{n} plotted points. Intervals are off."
                )
            if j >= 3:
                continue
            text = (
                f"{c.name}   ·   {c.errors.mode}   {count}/{n}" if err else f"{c.name}   ·   {n} points"
            )
            chip = btn(" " + text, "point", "Edit " + c.name, "tiny", 37, 16, c.color)
            chip.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            chip.clicked[bool].connect(lambda _, k=i: self.select_series(k))
            self.chips.addWidget(chip, 1)
        if len(traces) > 3:
            more = btn(f"+{len(traces) - 3}", kind="tiny", size=37)
            more.clicked.connect(lambda: self.tab(1))
            self.chips.addWidget(more)
        return bad

    def select_series(self, i):
        self.tab(1)
        self.layer.setCurrentIndex(i)

    def commit(self):
        if self.apply.isEnabled():
            self.accept()

    def export_now(self):
        dest = QFileDialog.getExistingDirectory(self, "Choose a parent folder for this export")
        if not dest:
            return
        try:
            path = save_curves(self.board, dest)
        except Exception as e:  # noqa: BLE001 - show failure while preserving the draft
            QMessageBox.warning(self, "Export failed", str(e))
            return
        QMessageBox.information(
            self,
            "Figure exported",
            f"Figure, comparison data and settings saved in\n{path}\n\nApply design to keep these settings in Curves.",
        )
