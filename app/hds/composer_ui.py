# SPDX-License-Identifier: GPL-3.0-only
"""Interactive page composition, with independent panel edits in Plot Studio."""

from dataclasses import replace

from PySide6.QtCore import QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFileDialog,
    QHBoxLayout,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from .center import Mark, Title
from .composer_io import import_plot
from .composer_render import draw
from .composition import GRIDS, LEGENDS, MODES, SIZES, Composition, Page
from .inspector import Inspector
from .studio_page import Sheet
from .studio_ui import Studio, combo, field, flexible, row
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    btn,
    font,
    icon,
    label,
    line,
    stack,
    symbol,
)

ACCENTS = ("#62e6cf", "#b99cff", "#ffb075", "#7ab9ff", "#f59bbc", "#e2d581")


class LayoutTile(QAbstractButton):
    def __init__(self, grid):
        super().__init__()
        self.grid = grid
        self.setCheckable(True)
        self.setFixedHeight(59)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Layout " + grid)
        self.setToolTip(grid + "   ·   rows × columns")

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        hot = self.isChecked()
        p.setPen(QColor("#3a837d" if hot else "#3a4155"))
        p.setBrush(
            QColor("#193336" if hot else "#22283a" if self.underMouse() else "#191e2b")
        )
        p.drawRoundedRect(QRectF(1, 1, w - 2, 57), 7, 7)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(MINT if hot else "#8694b1"))
        r, c = GRIDS[self.grid]
        for j in range(r):
            for i in range(c):
                p.drawRoundedRect(
                    QRectF(
                        w / 2 - 14 + i * 30 / c, 10 + j * 21 / r, 30 / c - 2, 21 / r - 2
                    ),
                    1.3,
                    1.3,
                )
        p.setPen(QColor(MINT if hot else SUB))
        p.setFont(font(12, True))
        p.drawText(QRect(0, 32, w, 21), Qt.AlignCenter, self.grid)
        p.end()


class PageSheet(Sheet):
    selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.regions = []
        self.setAccessibleName("Composition preview. Select a panel on the page.")

    def at(self, pos):
        box = self.page()
        for i, (x, y, w, h) in enumerate(self.regions):
            rect = QRectF(
                box.x() + box.width() * x,
                box.y() + box.height() * (1 - y - h),
                box.width() * w,
                box.height() * h,
            )
            if rect.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, event):
        self.setCursor(
            Qt.PointingHandCursor if self.at(event.position()) >= 0 else Qt.ArrowCursor
        )

    def mousePressEvent(self, event):
        i = self.at(event.position())
        if i >= 0 and event.button() == Qt.LeftButton:
            self.selected.emit(i)


class Chip(QAbstractButton):
    """Thumbnail cropped from the current live page, never from a different plot."""

    def __init__(self, i):
        super().__init__()
        self.index = i
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(57)
        self.thumb = None

    def load(self, panel, image, region):
        x, y, w, h = region
        self.thumb = image.copy(
            round(x * image.width()),
            round((1 - y - h) * image.height()),
            round(w * image.width()),
            round(h * image.height()),
        )
        c = panel.chart
        self.name = c.kind
        self.count = f"{c.points:,} " + ("bins" if c.page == 3 else "points")
        if c.grid is not None:
            self.count = f"{c.grid.counts.sum():,} rows"
        self.setAccessibleName(chr(65 + self.index) + "   " + self.name)
        self.setToolTip(panel.design.title + "\n" + self.name + "   ·   " + self.count)
        self.update()

    def paintEvent(self, e):
        if self.thumb is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        accent = QColor(ACCENTS[self.index])
        bg = QColor(accent)
        bg.setAlpha(27 if self.isChecked() else 15 if self.underMouse() else 7)
        p.setBrush(bg)
        p.setPen(QPen(accent if self.isChecked() else QColor("#353d50"), 1))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 7, 7)
        p.setPen(accent)
        p.setFont(font(14, True))
        p.drawText(QRect(4, 0, 24, h), Qt.AlignCenter, chr(65 + self.index))
        left = 29
        if w >= 158 or w < 101:
            tw = min(53, w - left - 8)
            p.drawImage(QRectF(left, (h - 32) / 2, tw, 32), self.thumb)
            left += tw + 9
        if w >= 101:
            p.setPen(QColor(TEXT))
            p.setFont(font(12, True))
            p.drawText(
                left,
                h // 2 - 2,
                p.fontMetrics().elidedText(self.name, Qt.ElideRight, w - left - 3),
            )
            p.setPen(QColor(SUB))
            p.setFont(font(11))
            p.drawText(
                left,
                h // 2 + 14,
                p.fontMetrics().elidedText(self.count, Qt.ElideRight, w - left - 4),
            )
        p.end()


class Composer(QWidget):
    message = Signal(str)

    def __init__(self, menu):
        super().__init__()
        self.doc = None
        self.index = 0
        self.undo_stack = []
        self.draft = False
        self.immersive = False
        self.quiet = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.flush)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        main, self.body = stack(True, (18, 16, 18, 0), 11)
        root.addWidget(main, 1)
        self.workspace()
        self.controls(root, menu)
        self.quiet = False

    def workspace(self):
        t, h = stack(False, 0, 7)
        h.addWidget(Mark(10))
        h.addWidget(Title("Figure Composer"))
        h.addStretch()
        self.undo_btn = btn(
            " Undo", "left", "Undo last change   ·   Ctrl+Z", size=29, isize=15
        )
        self.undo_btn.clicked.connect(self.undo)
        self.big = btn("", "expand", "Focus the composition   ·   F11", size=29)
        self.big.clicked.connect(self.focus_mode)
        self.add = btn(
            " Add plot",
            "plus",
            "Append a saved Plot Studio .hds figure",
            "action",
            31,
            16,
            LAV,
        )
        self.add.clicked.connect(self.choose_file)
        for b in (self.add, self.undo_btn, self.big):
            h.addWidget(b)
        self.body.addWidget(t)
        card, v = stack(True, (1, 8, 1, 7), 7, "card")
        top, h = stack(False, (13, 0, 13, 0), 7)
        h.addWidget(symbol("page", LAV, 17))
        h.addWidget(label("Print preview", 14, TEXT, True, -0.2))
        self.dim = flexible(label("", 12, SUB))
        h.addWidget(self.dim, 1)
        self.status = label("", 11, MINT, True)
        h.addWidget(self.status)
        v.addWidget(top)
        self.sheet = PageSheet()
        self.sheet.selected.connect(self.select)
        v.addWidget(self.sheet, 1)
        v.addWidget(self.sheet.presentation.bar)
        self.info = label("", 11, SUB)
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.PlainText)
        self.info.setContentsMargins(13, 0, 10, 0)
        v.addWidget(self.info)
        self.body.addWidget(card, 1)
        self.tray, v = stack(True, (12, 9, 12, 11), 8, "card")
        t, h = stack(False, 0, 6)
        h.addWidget(label("Panels", 14, TEXT, True))
        self.summary = flexible(label("", 12, SUB))
        h.addWidget(self.summary, 1)
        self.prev = btn("", "left", "Move panel earlier", size=26, isize=16)
        self.next = btn("", "right", "Move panel later", size=26, isize=16)
        self.copy = btn("", "copy", "Duplicate panel", size=26, isize=15)
        self.remove = btn("", "trash", "Remove selected panel", size=26, isize=16)
        for b in (self.prev, self.next, self.copy, self.remove):
            h.addWidget(b)
        self.prev.clicked.connect(lambda: self.move_panel(-1))
        self.next.clicked.connect(lambda: self.move_panel(1))
        self.copy.clicked.connect(self.duplicate)
        self.remove.clicked.connect(self.drop)
        v.addWidget(t)
        t, h = stack(False, 0, 6)
        self.chips = []
        for i in range(6):
            b = Chip(i)
            b.clicked[bool].connect(lambda _, k=i: self.select(k))
            self.chips.append(b)
            h.addWidget(b, 1)
        v.addWidget(t)
        self.body.addWidget(self.tray)

    def controls(self, root, menu):
        self.side = Inspector(10, (14, 14, 14, 12), 10)
        l = self.side.form
        self.side.set_panel_width(310)
        root.addWidget(self.side)
        header, h = stack(False, 0, 4)
        h.addWidget(label("COMPOSITION", 11, MUTE, True, 1.3))
        h.addStretch()
        self.examples = btn(
            " Examples", "library", "Choose a study or composition", size=28, isize=15
        )
        from .discovery import bind_examples
        bind_examples(self.examples, menu)
        self.open = btn("", "folder", "Open project   ·   Ctrl+Shift+O", size=28)
        self.save = btn(
            "", "save", "Save composition with all sources   ·   Ctrl+S", size=28
        )
        for b in (self.examples, self.open, self.save):
            h.addWidget(b)
        l.addWidget(header)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner, v = stack(True, (0, 2, 3, 6), 9)
        area.setWidget(inner)
        l.addWidget(area, 1)

        def section(title, key):
            r, h = stack(False, 0, 7)
            h.addWidget(symbol(key, MINT, 17))
            txt = label(title, 14, TEXT, True, -0.25)
            h.addWidget(txt)
            h.addStretch()
            v.addWidget(r)
            return txt, h

        section("Page layout", "composer")
        self.grids = {}
        for g in GRIDS:
            b = LayoutTile(g)
            self.grids[g] = b
            b.clicked[bool].connect(lambda _, val=g: self.switch_grid(val))
        row(v, "", *self.grids.values())
        self.title = field("Figure title   ·   MathText")
        self.title.setAccessibleName("Page title")
        v.addWidget(self.title)
        self.paper = combo(SIZES)
        row(v, "Format", self.paper)
        self.size = combo([str(i) + " pt" for i in range(6, 13)])
        self.dpi = combo([str(i) + " dpi" for i in (150, 240, 300, 600)])
        row(v, "Output", self.size, self.dpi)
        v.addWidget(line())
        section("Across panels", "axes")
        self.legend = combo(LEGENDS)
        row(v, "Legend", self.legend)
        self.share_x = btn(
            "Share X",
            hint="Match the horizontal range across all compatible panels",
            kind="tiny",
        )
        self.share_y = btn(
            "Share Y",
            hint="Match the vertical range across all compatible panels",
            kind="tiny",
        )
        self.letters = btn(
            "(a)  (b)", hint="Automatic panel letters in reading order", kind="tiny"
        )
        for b in (self.share_x, self.share_y, self.letters):
            b.setCheckable(True)
            b.clicked.connect(self.flush)
        row(v, "", self.share_x, self.share_y, self.letters)
        v.addWidget(line())
        self.active, h = section("Panel A", "target")
        self.source = label("", 12, SUB)
        h.addWidget(self.source)
        self.name = field("Panel title")
        self.name.setAccessibleName("Selected panel title")
        v.addWidget(self.name)
        self.mode = combo(MODES)
        row(v, "Lower", self.mode)
        self.detail = label("", 12, SUB)
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.PlainText)
        v.addWidget(self.detail)
        self.edit = btn(
            " Edit in Plot Studio",
            "edit",
            "Adjust a copy and apply it to this panel",
            "action",
            34,
            16,
            LAV,
        )
        self.edit.clicked.connect(self.edit_panel)
        v.addWidget(self.edit)
        v.addSpacing(3)
        v.addWidget(line())
        self.layer_title, q = section("Plotted data", "data")
        self.total = label("", 12, SUB)
        q.addWidget(self.total)
        self.layers = []
        for _ in range(6):
            box, r = stack(False, 0, 8)
            dot = label("●", 14, MINT)
            desc = flexible(label("", 12, TEXT))
            desc.setTextFormat(Qt.PlainText)
            val = label("", 12, SUB, True)
            r.addWidget(dot)
            r.addWidget(desc, 1)
            r.addWidget(val)
            self.layers.append((box, dot, desc, val))
            v.addWidget(box)
        self.more = label("", 11, MUTE)
        v.addWidget(self.more)
        v.addStretch()
        l.addWidget(line())
        self.start = btn(
            " New page",
            "page",
            "Start a page with just this panel. Undo restores the previous page.",
            "border",
            33,
            16,
        )
        self.start.clicked.connect(self.solo)
        self.replace = btn(
            " Replace",
            "swap",
            "Replace selected panel from a saved plot",
            "border",
            33,
            16,
        )
        self.replace.clicked.connect(lambda: self.choose_file(True))
        row(l, "", self.start, self.replace)
        for w in (self.paper, self.size, self.dpi, self.legend, self.mode):
            w.currentIndexChanged.connect(self.flush)
        for w in (self.title, self.name):
            w.textChanged.connect(self.queue)
            w.returnPressed.connect(self.flush)

    @property
    def current(self):
        return self.doc.panels[self.index]

    def say(self, text):
        self.info.setStyleSheet("color:#ffbc9c")
        self.info.setText(str(text)[:180])
        self.message.emit(str(text)[:140])

    def load(self, doc, index=0, remember=True):
        # Commit only when the entire candidate page renders successfully.
        fig, plots = draw(doc)
        self.sheet.install(fig, None)
        self.sheet.regions = [plot.bounds for plot in plots]
        self.timer.stop()
        if remember and self.doc is not None and self.doc != doc:
            self.undo_stack.append((self.doc, self.index))
            self.undo_stack = self.undo_stack[-12:]
        self.doc, self.index = doc, index
        self.draft = False
        self.sync()
        return True

    def try_load(self, doc, index=0, remember=True):
        try:
            return self.load(doc, index, remember)
        except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
            if self.doc and not self.draft:
                self.sync()
            self.say(exc)
            return False

    def sync(self):
        self.quiet = True
        p = self.doc.page
        total = len(self.doc.panels)
        t = self.current
        c = t.chart
        self.save.setEnabled(True)
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.add.setEnabled(total < 6)
        self.copy.setEnabled(total < 6)
        self.remove.setEnabled(total > 1)
        self.prev.setEnabled(self.index > 0)
        self.next.setEnabled(self.index < total - 1)
        for k, b in self.grids.items():
            b.setChecked(k == p.grid)
        self.dim.setText(
            f"    {p.mm[0]} × {p.mm[1]} mm    ·    {p.font} pt    ·    {p.dpi} dpi"
        )
        self.status.setStyleSheet("color:" + MINT)
        self.status.setText(
            "●   Hybrid"
            if any(x.design.raster for x in self.doc.panels)
            else "●   Vector"
        )
        self.summary.setText(f"  {total} of {p.capacity}    ·    " + p.grid)
        for i, b in enumerate(self.chips):
            b.setVisible(i < total)
            b.setChecked(i == self.index)
            if i < total:
                b.load(self.doc.panels[i], self.sheet.image, self.sheet.regions[i])
        for w, text in ((self.title, p.title), (self.name, t.design.title)):
            if w.text() != text:
                w.setText(text)
                w.setCursorPosition(0)
        self.paper.setCurrentText(p.size)
        self.size.setCurrentText(f"{p.font} pt")
        self.dpi.setCurrentText(f"{p.dpi} dpi")
        self.legend.setCurrentText(p.legend)
        self.mode.setCurrentText(t.mode)
        self.mode.setEnabled(t.comparable)
        self.letters.setChecked(p.labels)
        self.share_x.setChecked(p.share_x)
        self.share_y.setChecked(p.share_y)
        letter = chr(65 + self.index)
        self.active.setText("Panel " + letter)
        self.active.setStyleSheet("color:" + ACCENTS[self.index])
        self.source.setText(c.kind)
        values = [
            (a.label, paint.color, len(a.x))
            for a, paint in zip(c.layers, t.design.layers, strict=True)
        ]
        total = c.points
        if c.page == 3:
            from .spectrum import measure

            series = measure(c.source)
            values = [
                ("In range", t.design.layers[0].color, series.n),
                ("Outside or missing", MUTE, len(c.source.ids) - series.n),
            ]
            total = len(c.source.ids)
        if c.grid is not None:
            total = int(c.grid.counts.sum())
            values.insert(0, ("Grid entries", MINT, total))
        self.total.setText(
            f"{total:,} " + ("rows" if c.page == 3 or c.grid is not None else "points")
        )
        for j, (box, dot, desc, val) in enumerate(self.layers):
            box.setVisible(j < len(values))
            if j < len(values):
                name, color, count = values[j]
                dot.setStyleSheet("color:" + color)
                desc.setText(desc.fontMetrics().elidedText(name, Qt.ElideRight, 150))
                desc.setToolTip(name)
                val.setText(f"{count:,}")
        self.more.setVisible(len(values) > len(self.layers))
        self.more.setText(f"+ {len(values) - len(self.layers)} more series")
        if c.page == 11:
            self.detail.setText(
                "Fit pulls are set in Statistics."
                if c.statistics.fitted
                else "Data only. Choose a model in Statistics."
            )
        elif t.comparable:
            ref = "A" if c.page == 7 else c.source.ref.name
            self.detail.setText(
                "Reference   ·   "
                + ref[:42]
                + "\n"
                + {
                    "Off": "Add a ratio or difference below the plot.",
                    "Ratio": "Y / reference   ·   zero divisors omitted",
                    "Residual": "Y − reference   ·   original Y units",
                }[t.mode]
            )
        else:
            self.detail.setText(
                "Lower plots are available for Curves with two or more series, and for Match."
            )
        if c.page == 4:
            src = c.source.visible()[0].study.src.path.name
        elif c.page == 7:
            src = c.source.a.path.name + " + " + c.source.b.path.name
        else:
            src = c.source.src.path.name
        self.info.setStyleSheet("color:" + SUB)
        self.info.setText(
            f"{letter}    /    {src[:54]}    ·    Select a panel on the page or below"
        )
        self.message.emit(
            "Figure Composer    ·    Ctrl+S saves all panels and data    ·    Ctrl+E exports"
        )
        self.quiet = False

    def queue(self):
        if not self.quiet:
            self.timer.start(475)

    def flush(self, *_):
        if self.quiet or self.doc is None:
            return False
        self.timer.stop()
        p = replace(
            self.doc.page,
            title=self.title.text(),
            size=self.paper.currentText(),
            legend=self.legend.currentText(),
            labels=self.letters.isChecked(),
            share_x=self.share_x.isChecked(),
            share_y=self.share_y.isChecked(),
            font=int(self.size.currentText().split()[0]),
            dpi=int(self.dpi.currentText().split()[0]),
        )
        part = self.current
        try:
            parts = list(self.doc.panels)
            if (
                self.name.text() != part.design.title
                or self.mode.currentText() != part.mode
            ):
                parts[self.index] = replace(
                    part,
                    design=replace(part.design, title=self.name.text()),
                    mode=self.mode.currentText(),
                )
            doc = Composition(tuple(parts), p)
            if doc != self.doc:
                self.load(doc, self.index)
            else:
                self.draft = False
                self.sync()
            return True
        except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
            self.draft = True
            self.status.setText("●   Check draft")
            self.status.setStyleSheet("color:#ff9e90")
            self.save.setEnabled(False)
            self.undo_btn.setEnabled(True)
            self.say("Last valid preview    ·    " + str(exc))
            return False

    def ready(self):
        if self.timer.isActive():
            return self.flush()
        return self.doc is not None and not self.draft

    def select(self, i):
        if self.ready() and 0 <= i < len(self.doc.panels):
            self.index = i
            self.sync()
        else:
            for j, b in enumerate(self.chips):
                b.setChecked(j == self.index)

    def switch_grid(self, g):
        if self.ready():
            self.try_load(
                replace(self.doc, page=replace(self.doc.page, grid=g)), self.index
            )
        else:
            for k, b in self.grids.items():
                b.setChecked(k == self.doc.page.grid)

    def undo(self):
        if self.timer.isActive() or self.draft:
            self.timer.stop()
            self.draft = False
            self.sync()
        elif self.undo_stack and self.try_load(*self.undo_stack[-1], remember=False):
            self.undo_stack.pop()
            self.undo_btn.setEnabled(bool(self.undo_stack))

    def move_panel(self, direction):
        if not self.ready():
            return
        items = list(self.doc.panels)
        i, j = self.index, self.index + direction
        if 0 <= j < len(items):
            items[i], items[j] = items[j], items[i]
            self.try_load(replace(self.doc, panels=tuple(items)), j)

    def duplicate(self):
        if self.ready():
            self.insert(self.current)

    def drop(self):
        if self.ready() and len(self.doc.panels) > 1:
            items = list(self.doc.panels)
            items.pop(self.index)
            self.try_load(
                replace(self.doc, panels=tuple(items)), min(self.index, len(items) - 1)
            )

    def solo(self):
        if self.ready():
            self.try_load(Composition((self.current,), Page("1 × 1", legend="Shared")))

    def insert(self, t, action="add"):
        if self.doc is not None and not self.ready():
            self.say("Resolve the uncommitted changes in Composer or use Undo.")
            return False
        if action == "new" or self.doc is None:
            return self.try_load(Composition((t,), Page("1 × 1", legend="Shared")))
        try:
            i = self.index if action == "replace" else None
            doc = self.doc.put(t, i)
            return self.try_load(doc, len(doc.panels) - 1 if i is None else i)
        except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
            self.say(exc)
            return False

    def choose_file(self, swap=False):
        if not self.ready():
            return
        name, _ = QFileDialog.getOpenFileName(
            self, "Choose a single Plot Studio figure", "", "Plot Studio (*.hds)"
        )
        if name:
            try:
                self.insert(import_plot(name), "replace" if swap else "add")
            except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
                self.say(exc)

    def edit_panel(self):
        if not self.ready():
            return
        dlg = StudioDialog(self)
        dlg.setWindowTitle("Panel " + chr(65 + self.index) + "    /    Plot Studio")
        dlg.resize(
            max(840, self.window().width() - 100), max(510, self.window().height() - 85)
        )
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(0, 0, 0, 6)
        editor = Studio(QMenu(dlg))
        layout.addWidget(editor, 1)
        for w in (editor.return_btn, editor.examples, editor.open, editor.save):
            w.hide()
        foot, r = stack(False, (12, 0, 12, 0), 8)
        msg = flexible(
            label("Page layout and lower plots are controlled in Composer.", 12, SUB)
        )
        r.addWidget(msg, 1)
        cancel = btn("Cancel", kind="border")
        cancel.clicked.connect(dlg.reject)
        apply = btn("Apply to panel", "check", kind="primary")
        r.addWidget(cancel)
        r.addWidget(apply)
        layout.addWidget(foot)

        def commit():
            if editor.ready():
                t = replace(self.current, chart=editor.chart, design=editor.design)
                try:
                    self.load(self.doc.put(t, self.index), self.index)
                except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
                    msg.setText(str(exc))
                    msg.setStyleSheet("color:#ffb395")
                    return
                dlg.accept()

        apply.clicked.connect(commit)
        try:
            editor.load(self.current.chart, self.current.design)
            dlg.exec()
        except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
            self.say(exc)
        finally:
            dlg.deleteLater()

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.tray.setVisible(not self.immersive)
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "side"):
            return
        small = self.width() < 1100
        self.side.set_panel_width(280 if small else 310)
        self.side.form.setContentsMargins(
            10 if small else 14, 9 if small else 14, 10 if small else 14, 10
        )
        self.body.setContentsMargins(
            10 if small else 18, 10 if small else 16, 10 if small else 18, 0
        )
        self.body.setSpacing(7 if self.height() < 700 else 11)
        for b in self.chips:
            b.setFixedHeight(43 if self.height() < 700 else 57)
