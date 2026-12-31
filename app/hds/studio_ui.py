# SPDX-License-Identifier: GPL-3.0-only
"""Plot Studio. A pending edit can never be exported as the previous page."""

import json
import weakref
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from .center import Mark, Title
from .curves import LINES
from .data import number
from .figure_spec import COLORS, FONTS, GUIDES, LEGENDS, PAPERS, Guide, text_ok
from .inspector import Inspector
from .studio_data import prepare
from .studio_page import Sheet
from .studio_render import render
from .studio_spec import MAPS, PALETTES, SYMBOLS, apply_template, default, repaint
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    icon,
    label,
    line,
    stack,
    symbol,
)

GOLD = "#f6b068"


def field(placeholder=""):
    w = QLineEdit()
    w.setPlaceholderText(placeholder)
    w.setFixedHeight(32)
    w.setMinimumWidth(0)
    return w


def combo(items):
    w = Combo()
    w.addItems(list(items))
    w.setFixedHeight(32)
    return w


def flexible(w):
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.setMinimumWidth(0)
    return w


def tint(b, color):
    b.setStyleSheet(
        f"QPushButton{{background:{color};border:2px solid #737c99;border-radius:6px;padding:0}} QPushButton:hover{{border-color:white}}"
    )
    b.setToolTip(f"Choose colour   ·   {color}")


def section(l, txt, pic):
    row, h = stack(False, 0, 7)
    h.addWidget(symbol(pic, GOLD, 17))
    h.addWidget(label(txt, 14, TEXT, True, -0.2))
    h.addStretch()
    l.addWidget(row)
    return h


def row(l, name, *widgets):
    box, h = stack(False, 0, 6)
    if name:
        t = label(name, 12, SUB)
        t.setFixedWidth(57)
        h.addWidget(t)
    for w in widgets:
        h.addWidget(w, 1)
    l.addWidget(box)
    return box


def hint(l, text):
    t = label(text, 11, SUB)
    t.setWordWrap(True)
    l.addWidget(t)
    return t


class GuideForm(StudioDialog):
    def __init__(self, design, old, parent):
        super().__init__(parent)
        self.setWindowTitle("Reference line or band")
        self.setMinimumWidth(395)
        v = QVBoxLayout(self)
        v.setContentsMargins(21, 19, 21, 19)
        v.setSpacing(11)
        self.kind = combo(GUIDES)
        self.begin = field("Coordinate")
        self.end = field("Upper bound")
        self.caption = field("Optional legend entry")
        self.shade = combo(COLORS)
        v.addWidget(label("Reference guide", 19, TEXT, True))
        row(v, "Type", self.kind)
        row(v, "Start", self.begin)
        self.endbox = row(v, "End", self.end)
        row(v, "Label", self.caption)
        row(v, "Colour", self.shade)
        self.note = hint(v, "Guide coordinates use the original physical units.")
        self.math = design.paper.math
        self.accept_button = btn("Apply guide", kind="primary")
        self.accept_button.clicked.connect(self.confirm)
        cancel = btn("Cancel", kind="border")
        cancel.clicked.connect(self.reject)
        row(v, "", cancel, self.accept_button)
        self.kind.currentIndexChanged.connect(self.toggle)
        if old:
            self.kind.setCurrentText(old.kind)
            self.begin.setText(str(old.start))
            if old.end is not None:
                self.end.setText(str(old.end))
            self.caption.setText(old.label)
            self.shade.setCurrentText(old.color)
        self.toggle()

    def toggle(self):
        self.endbox.setVisible(self.kind.currentIndex() >= 2)

    def confirm(self):
        try:
            a = number(self.begin.text())
            b = number(self.end.text()) if self.kind.currentIndex() >= 2 else None
            if b is not None and a >= b:
                raise ValueError("Upper bound must exceed the lower bound.")
            text_ok(self.caption.text(), self.math)
            self.guide = Guide(
                self.kind.currentText(),
                a,
                b,
                self.caption.text(),
                self.shade.currentText(),
            )
            self.accept()
        except ValueError as exc:
            self.note.setText(str(exc))


class Studio(QWidget):
    back = Signal(int)
    message = Signal(str)

    def __init__(self, menu):
        super().__init__()
        self.chart = self.design = None
        self.recent = OrderedDict()
        self.index = 0
        self.quiet = True
        self.history = []
        self.problem = False
        self.immersive = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.flush)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        main, self.body = stack(True, (18, 16, 18, 0), 11)
        root.addWidget(main, 1)
        self.heading()
        self.side = Inspector(9, (14, 14, 14, 10), 10)
        l = self.side.form
        root.addWidget(self.side)
        self.side.set_panel_width(310)
        head, h = stack(False, 0, 4)
        h.addWidget(label("FIGURE", 11, MUTE, True, 1.4))
        h.addStretch()
        self.examples = btn(
            " Examples",
            "library",
            "Choose a study or a ready print example",
            size=28,
            isize=15,
        )
        from .discovery import bind_examples
        bind_examples(self.examples, menu)
        h.addWidget(self.examples)
        self.open = btn("", "folder", "Open project   ·   Ctrl+Shift+O", size=28)
        self.save = btn("", "save", "Save editable plot   ·   Ctrl+S", size=28)
        h.addWidget(self.open)
        h.addWidget(self.save)
        l.addWidget(head)
        self.tabs = []
        for i, t in enumerate(("Style", "Text", "Guides", "Layers")):
            b = btn(t, kind="tiny", size=31)
            b.setCheckable(True)
            b.clicked[bool].connect(lambda _, k=i: self.tab(k))
            self.tabs.append(b)
        row(l, "", *self.tabs)
        self.sections = QStackedWidget()
        l.addWidget(self.sections, 1)
        for build in (self.style_tab, self.text_tab, self.guides_tab, self.scientific):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            inner, v = stack(True, (0, 3, 3, 5), 9)
            area.setWidget(inner)
            build(v)
            v.addStretch()
            self.sections.addWidget(area)
        l.addWidget(line())
        self.import_btn = btn(
            " Import style",
            "folder",
            "Read style.json from an exported plot",
            "border",
            32,
        )
        self.import_btn.clicked.connect(self.import_style)
        self.save_style = btn(
            " Save style",
            "save",
            "Save reusable typography, colours and markers",
            "border",
            32,
        )
        self.save_style.clicked.connect(self.export_style)
        row(l, "", self.import_btn, self.save_style)
        self.tab(0)

    def scientific(self, v):
        from .press_ui import Editor

        self.editor = Editor(self, v)

    def heading(self):
        t, h = stack(False, 0, 7)
        h.addWidget(Mark(9))
        h.addWidget(Title("Plot Studio"))
        self.return_btn = btn(
            " Source", "left", "Back to original view", size=29, isize=16
        )
        self.return_btn.clicked.connect(lambda: self.back.emit(self.chart.page))
        h.addWidget(self.return_btn)
        h.addStretch()
        self.undo_btn = btn(
            " Undo", "left", "Undo design change   ·   Ctrl+Z", size=29, isize=15
        )
        self.undo_btn.clicked.connect(self.undo)
        self.reset_btn = btn(
            " Reset", "reset", "Restore the source appearance", size=29, isize=15
        )
        self.reset_btn.clicked.connect(self.reset)
        self.big = btn("", "expand", "Focus the page   ·   F11", size=29)
        self.big.clicked.connect(self.focus_mode)
        for b in (self.undo_btn, self.reset_btn, self.big):
            h.addWidget(b)
        self.body.addWidget(t)
        card, v = stack(True, (1, 8, 1, 7), 7, "card")
        top, h = stack(False, (13, 0, 13, 0), 7)
        h.addWidget(symbol("page", LAV, 17))
        h.addWidget(label("Print preview", 14, TEXT, True, -0.2))
        self.dim = flexible(label("", 12, SUB))
        h.addWidget(self.dim, 1)
        self.badge = label("●   Vector", 11, MINT, True)
        h.addWidget(self.badge)
        v.addWidget(top)
        self.sheet = Sheet()
        self.sheet.moved.connect(self.dragged)
        v.addWidget(self.sheet, 1)
        v.addWidget(self.sheet.presentation.bar)
        self.info = label("", 11, SUB)
        self.info.setWordWrap(True)
        self.info.setContentsMargins(13, 0, 10, 0)
        v.addWidget(self.info)
        self.body.addWidget(card, 1)
        self.tray, v = stack(True, (13, 9, 13, 11), 8, "card")
        t, h = stack(False, 0, 9)
        h.addWidget(label("Layers", 14, TEXT, True))
        self.count = flexible(label("", 12, SUB))
        h.addWidget(self.count, 1)
        self.choose = combo(())
        self.choose.setFixedSize(205, 28)
        self.choose.currentIndexChanged.connect(self.layer)
        h.addWidget(self.choose)
        v.addWidget(t)
        self.swatches, self.chips = stack(False, 0, 7)
        v.addWidget(self.swatches)
        self.body.addWidget(self.tray)

    def style_tab(self, v):
        section(v, "Page format", "page")
        self.preset = combo([*PAPERS, "Custom"])
        self.preset.currentTextChanged.connect(self.format)
        v.addWidget(self.preset)
        self.w_mm = field("Width")
        self.w_mm.setAccessibleName("Figure width in millimetres")
        self.h_mm = field("Height")
        self.h_mm.setAccessibleName("Figure height in millimetres")
        self.resolution = combo(["150", "240", "300", "600"])
        row(v, "mm", self.w_mm, self.h_mm)
        self.raster = btn(
            " Raster points",
            hint="Embed dense markers as an image in PDF and SVG",
            kind="tiny",
        )
        self.raster.setCheckable(True)
        row(v, "DPI", self.resolution, self.raster)
        v.addWidget(line())
        section(v, "Colour", "hue")
        self.palette = combo(PALETTES)
        self.palette.activated.connect(self.change_palette)
        row(v, "Palette", self.palette)
        self.strip, self.blocks = stack(False, 0, 5)
        for i in range(8):
            b = btn("", hint="Apply this colour to the active layer", size=22)
            b.clicked[bool].connect(lambda _, i=i: self.choose_swatch(i))
            self.blocks.addWidget(b)
        v.addWidget(self.strip)
        self.cmap = combo(MAPS)
        self.mapline = row(v, "Map", self.cmap)
        self.split = combo(())
        self.split.currentIndexChanged.connect(self.group)
        self.splitline = row(v, "Split by", self.split)
        v.addWidget(line())
        self.layer_widget, l = stack(gap=8)
        v.addWidget(self.layer_widget)
        h = section(l, "Active layer", "scatter")
        self.which = label("", 11, MINT, True)
        h.addWidget(self.which)
        self.layer_name = field("Legend entry")
        self.layer_name.setAccessibleName("Layer legend entry")
        self.paint = btn("", hint="Set marker colour", size=32)
        self.paint.clicked.connect(self.pick_colour)
        row(l, "", self.layer_name, self.paint)
        self.marker = combo(SYMBOLS)
        self.diameter = field("pt")
        self.diameter.setAccessibleName("Marker diameter in points")
        self.diameter.setFixedWidth(58)
        self.diameter.setToolTip("Marker diameter, pt")
        self.markerline = row(l, "Marker", self.marker, self.diameter)
        self.stroke = combo(LINES)
        self.weight = field("pt")
        self.weight.setFixedWidth(58)
        self.weight.setToolTip("Line width, pt")
        self.strokeline = row(l, "Line", self.stroke, self.weight)
        self.alpha = QSlider(Qt.Horizontal)
        self.alpha.setAccessibleName("Layer opacity in percent")
        self.alpha.setRange(1, 100)
        self.percent = label("", 12, TEXT, True)
        self.percent.setFixedWidth(38)
        self.alpha.valueChanged.connect(lambda n: self.percent.setText(f"{n}%"))
        row(l, "Opacity", self.alpha, self.percent)
        v.addWidget(line())
        self.grid = btn(" Grid", "grid", "Show grid lines", "tiny")
        self.grid.setCheckable(True)
        self.legend = combo((*LEGENDS, "Dragged"))
        self.legend.currentTextChanged.connect(self.key_change)
        row(v, "Legend", self.legend)
        v.addWidget(self.grid)
        hint(v, "Drag the legend on the page to place it by hand.")
        self.watch(
            self.w_mm,
            self.h_mm,
            self.resolution,
            self.raster,
            self.cmap,
            self.layer_name,
            self.marker,
            self.diameter,
            self.stroke,
            self.weight,
            self.alpha,
            self.grid,
        )

    def text_tab(self, v):
        section(v, "Typography", "edit")
        self.family = combo(FONTS)
        self.size = combo([str(i) for i in range(6, 19)])
        self.size.setFixedWidth(70)
        row(v, "Font · pt", self.family, self.size)
        self.math = btn(
            " Mathematical labels",
            "fx",
            "Use Matplotlib mathtext inside dollar signs",
            "tiny",
        )
        self.math.setCheckable(True)
        v.addWidget(self.math)
        hint(v, r"Use $…$ for math. For example, $m_{\mu\mu}$ [GeV].")
        v.addWidget(line())
        section(v, "Labels", "axes")
        for key, name in [
            ("title", "Title"),
            ("xlabel", "Horizontal axis"),
            ("ylabel", "Vertical axis"),
            ("colorlabel", "Colour scale"),
        ]:
            box, l = stack(gap=5)
            l.addWidget(label(name, 12, SUB))
            inp = field()
            setattr(self, key, inp)
            l.addWidget(inp)
            v.addWidget(box)
            if key == "colorlabel":
                self.colourbox = box
            self.watch(inp)
        self.watch(self.family, self.size, self.math)
        hint(
            v,
            "Edit the legend text for each layer in Style. Axis units are labels. Values keep their original units.",
        )

    def guides_tab(self, v):
        h = section(v, "Lines & bands", "guide")
        self.add = btn(" Add", "plus", "Add a reference guide", "action", 29, 15, LAV)
        self.add.clicked.connect(lambda: self.guide())
        h.addWidget(self.add)
        w, self.guidelist = stack(gap=5)
        v.addWidget(w)
        hint(
            v,
            "Guides use physical coordinates and leave the axis limits and selection unchanged.",
        )
        v.addWidget(line())
        self.surface, l = stack(gap=9)
        v.addWidget(self.surface)
        section(l, "2D contours", "matrix")
        self.contours = btn(
            " Contours", "curves", "Show lines of equal counts per cell", "tiny"
        )
        self.filled = btn(" Count map", "heat", "Show counts behind the points", "tiny")
        for b in (self.contours, self.filled):
            b.setCheckable(True)
        row(l, "", self.contours, self.filled)
        self.bins = field()
        self.levels = field("Auto   ·   e.g. 5, 10, 20")
        self.tone = btn("", hint="Contour line colour", size=32)
        self.tone.clicked.connect(self.pick_tone)
        row(l, "Bins", self.bins, self.tone)
        row(l, "Levels", self.levels)
        self.description = hint(l, "")
        self.density_info = hint(l, "")
        self.watch(self.contours, self.filled, self.bins, self.levels)
        self.other = hint(
            v,
            "Use Scatter, Regions or the active XY projection in Scans for 2D count contours.",
        )

    def watch(self, *widgets):
        for w in widgets:
            signal = (
                w.textChanged
                if isinstance(w, QLineEdit)
                else w.currentIndexChanged
                if isinstance(w, Combo)
                else w.valueChanged
                if isinstance(w, QSlider)
                else w.toggled
            )
            signal.connect(self.queue)

    def tab(self, i):
        self.sections.setCurrentIndex(i)
        if i != 3 and hasattr(self, "editor"):
            self.editor.place.setChecked(False)
            self.editor.placing(False)
        for j, b in enumerate(self.tabs):
            b.setChecked(i == j)

    def return_to(self, page, obj):
        key = (page, id(obj))
        saved = self.recent.get(key)
        if saved and saved[0]() is obj:
            _, fingerprint, split, design = saved
            if split and not obj.color and split in obj.src.raw.columns:
                chart = prepare(page, obj, split)
            else:
                chart = prepare(page, obj)
            if fingerprint == chart.fingerprint:
                return chart, design
        return prepare(page, obj), None

    def load(self, c, d=None):
        self.timer.stop()
        self.history = []
        self.index = 0
        self.problem = False
        self.tab(3 if c.page == 12 or (d and d.art.layers) else 0)
        self.draw(c, d or default(c), True, False)

    def draw(self, c, d, reload=True, remember=True):
        fig, bounds, g, lev = render(c, d)
        if (
            remember
            and self.design is not None
            and (c is not self.chart or d != self.design)
        ):
            self.history.append((self.chart, self.design))
            self.history = self.history[-20:]
        self.sheet.install(fig, bounds)
        self.chart = c
        self.design = d
        key = (c.page, id(c.source))
        self.recent[key] = (weakref.ref(c.source), c.fingerprint, c.split, d)
        self.recent.move_to_end(key)
        if len(self.recent) > 24:
            self.recent.popitem(last=False)
        self.problem = False
        self.quiet = True
        self.index = min(self.index, max(0, len(d.layers) - 1))
        p = d.paper
        self.dim.setText(
            f"    {p.width} × {p.height} mm    ·    {p.size} pt    ·    {p.dpi} dpi"
        )
        self.badge.setText(
            "●   Hybrid" if d.raster and c.page not in (3, 4, 11, 12) else "●   Vector"
        )
        self.badge.setStyleSheet(f"color:{MINT}")
        self.undo_btn.setEnabled(bool(self.history))
        self.return_btn.setText(" " + c.kind)
        self.info.setStyleSheet(f"color:{SUB}")
        info = (
            f"{c.source.src.path.name}"
            if hasattr(c.source, "src")
            else "Matched data"
            if c.page == 7
            else "Curve comparison"
        )
        if len(info) > 40:
            info = info[:36] + "…"
        suffix = "Drag legend to reposition" if bounds else "Physical page preview"
        self.info.setText(f"{info}    ·    {suffix}    ·    PDF / SVG / PNG")
        if g is not None:
            self.density_info.setText(
                f"{g.scope}   ·   {int(g.counts.sum()):,} rows\nPeak {int(g.counts.max()):,} per cell"
                + ("\nLevels    " + ", ".join(f"{v:g}" for v in lev) if lev else "")
            )
        else:
            self.density_info.clear()
        self.count.setText(
            f"{len(c.frame.q):,} joint fits"
            if c.page == 12
            else f"{c.points:,} bins"
            if c.page == 3
            else "Data and model"
            if c.page == 11 and c.statistics.fitted
            else "Observations"
            if c.page == 11
            else f"{c.points:,} rows"
            if c.page in (17, 18)
            else f"{c.points:,} markers"
            if c.points
            else "Count grid"
        )
        if reload:
            self.sync()
        else:
            self.preset.setCurrentText(
                next(
                    (
                        name
                        for name, v in PAPERS.items()
                        if v == (p.width, p.height, p.size)
                    ),
                    "Custom",
                )
            )
            self.filled.setEnabled(c.grid is None and not c.colorlabel and d.contours)
            self.filled.setChecked(d.filled or c.grid is not None)
            self.cmap.setEnabled(
                bool(c.colorlabel) or c.grid is not None or d.filled or c.page == 12
            )
        self.quiet = False
        self.editor.scale.setEnabled(
            bool(c.colorlabel)
            or c.grid is not None
            or d.filled
            or (c.page == 12 and d.art.mode == "Joint" and d.art.fill == "Likelihood")
        )
        self.save.setEnabled(True)
        self.save_style.setEnabled(True)
        self.message.emit(
            "Plot Studio    ·    Preview at page proportions    ·    Ctrl+S saves data and design    ·    Ctrl+E exports"
        )

    def sync(self):
        c, d = self.chart, self.design
        p = d.paper
        self.preset.setCurrentText(
            next(
                (
                    name
                    for name, v in PAPERS.items()
                    if v == (p.width, p.height, p.size)
                ),
                "Custom",
            )
        )
        self.w_mm.setText(str(p.width))
        self.h_mm.setText(str(p.height))
        self.resolution.setCurrentText(str(p.dpi))
        self.size.setCurrentText(str(p.size))
        self.family.setCurrentText(p.font)
        self.math.setChecked(p.math)
        self.grid.setChecked(d.grid)
        self.raster.setChecked(d.raster)
        self.raster.setEnabled(
            c.page not in (3, 4, 11, 12, 17)
            and (c.page != 18 or c.analysis.cfg.view == "Scatter")
        )
        self.palette.setCurrentText(d.palette)
        colors = PALETTES[d.palette]
        for i in range(self.blocks.count()):
            b = self.blocks.itemAt(i).widget()
            b.setVisible(i < len(colors))
            if i < len(colors):
                tint(b, colors[i])
        self.cmap.setCurrentText(d.cmap)
        self.mapline.setVisible(
            bool(c.colorlabel) or c.grid is not None or c.page in (0, 5, 8, 12)
        )
        self.legend.setCurrentText("Dragged" if d.anchor is not None else p.legend)
        self.cmap.setEnabled(
            bool(c.colorlabel) or c.grid is not None or d.filled or c.page == 12
        )
        self.cmap.setToolTip("Continuous colours for a data field or count map")
        self.strip.setEnabled(not c.colorlabel and bool(c.layers))
        self.palette.setEnabled(not c.colorlabel and bool(c.layers))
        self.split.clear()
        self.split.addItem("One series", None)
        if c.page == 0 and not c.colorlabel:
            for key in c.source.src.raw.columns:
                self.split.addItem(key, key)
            if c.split is not None:
                self.split.setCurrentIndex(self.split.findData(c.split))
        self.splitline.setVisible(c.page == 0 and not c.colorlabel)
        for k in ("title", "xlabel", "ylabel", "colorlabel"):
            getattr(self, k).setText(getattr(d, k))
        self.colourbox.setVisible(
            bool(c.colorlabel) or c.page == 12 or d.filled or c.grid is not None
        )
        self.tray.setVisible(not self.immersive and bool(c.layers))
        self.layer_widget.setVisible(bool(c.layers))
        self.markerline.setVisible(
            c.page not in (3, 17) and (c.page != 18 or c.analysis.cfg.view != "Steps")
        )
        self.strokeline.setVisible(c.page == 4)
        self.paint.setEnabled(not c.colorlabel)
        self.surface.setVisible(c.page in (0, 5, 8))
        self.other.setVisible(c.page not in (0, 5, 8))
        self.bins.setText(str(d.bins))
        self.bins.setEnabled(c.grid is None)
        self.contours.setChecked(d.contours)
        self.filled.setChecked(d.filled or c.grid is not None)
        self.filled.setEnabled(c.grid is None and not c.colorlabel and d.contours)
        self.levels.setText(d.levels)
        self.description.setText(
            ("Grid fixed by Scans. " if c.grid is not None else "4–128 bins per axis. ")
            + "Levels are counts per cell, with one vote per plotted source row. A contour has no confidence interpretation."
        )
        tint(self.tone, d.tone)
        self.choose.clear()
        self.choose.addItems([a.label for a in c.layers])
        self.choose.setCurrentIndex(self.index)
        self.sync_layer()
        self.guides_list()
        self.editor.sync()

    def sync_layer(self):
        d, c = self.design, self.chart
        while self.chips.count():
            old = self.chips.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        if not c.layers:
            return
        i = self.index
        p = d.layers[i]
        self.strokeline.setVisible(
            c.page in (4, 12)
            or (c.page == 11 and i == 1)
            or (
                c.page == 18
                and (
                    c.analysis.cfg.view in ("Steps", "Band")
                    or (c.analysis.cfg.view == "Errors" and c.analysis.cfg.connect)
                )
            )
        )
        self.which.setText(f"{i + 1} / {len(c.layers)}")
        self.layer_name.setText(p.label)
        tint(self.paint, p.color)
        self.marker.setCurrentText(p.marker)
        self.stroke.setCurrentText(p.stroke)
        self.weight.setText(f"{p.weight:g}")
        self.diameter.setText(f"{p.size:g}")
        self.alpha.setValue(round(p.alpha * 100))
        self.percent.setText(f"{round(p.alpha * 100)}%")
        start = i // 3 * 3
        self.choose.setVisible(c.page != 12)
        if c.page == 12:
            for idx, item in enumerate([p, *d.art.maps]):
                b = btn(" ", hint=item.label, kind="tiny", size=36)
                b.setCheckable(True)
                b.setChecked(idx == 0)
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                box = QHBoxLayout(b)
                box.setContentsMargins(11, 0, 11, 0)
                box.addWidget(label("●", 15, item.color))
                box.addWidget(
                    flexible(label(item.label or "Profile", 12, TEXT, True)), 1
                )
                f = c.frame if idx == 0 else item.frame
                box.addWidget(label(f"{len(f.x)} × {len(f.y)}", 12, SUB))
                for q in b.findChildren(QWidget):
                    q.setAttribute(Qt.WA_TransparentForMouseEvents)
                b.clicked[bool].connect(
                    lambda _, k=idx: (
                        self.editor.edit("base", 0)
                        if k == 0
                        else self.editor.edit("maps", k - 1)
                    )
                )
                self.chips.addWidget(b, 1)
            return
        for j, a in enumerate(c.layers[start : start + 3], start):
            t = d.layers[j]
            block = btn(" ", hint=a.label, kind="tiny", size=36)
            block.setCheckable(True)
            block.setChecked(j == i)
            block.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            block.setAccessibleName(a.label)
            h = QHBoxLayout(block)
            h.setContentsMargins(10, 0, 10, 0)
            h.setSpacing(8)
            h.addWidget(label("●", 16, t.color))
            h.addWidget(flexible(label(t.label or a.label, 12, TEXT, True)), 1)
            h.addWidget(label(f"{len(a.x):,}", 12, SUB))
            for w in block.findChildren(QWidget):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
            block.clicked[bool].connect(lambda _, j=j: self.layer(j))
            self.chips.addWidget(block, 1)

    def guides_list(self):
        while self.guidelist.count():
            old = self.guidelist.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for i, g in enumerate(self.design.guides):
            value = f"{g.start:g}" + (f" – {g.end:g}" if g.end is not None else "")
            box, h = stack(False, 0, 4)
            edit = btn(
                f" {g.kind}    {value}",
                "edit",
                g.label or "Edit guide",
                "tiny",
                31,
                14,
                COLORS[g.color],
            )
            edit.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            edit.clicked[bool].connect(lambda _, i=i: self.guide(i))
            delete = btn("", "trash", "Remove this guide", size=29, isize=15)
            delete.clicked[bool].connect(lambda _, i=i: self.remove_guide(i))
            h.addWidget(edit, 1)
            h.addWidget(delete)
            self.guidelist.addWidget(box)
        self.add.setEnabled(len(self.design.guides) < 12)

    def queue(self, *_):
        if not self.quiet:
            self.timer.start(220)
            self.badge.setText("Updating…")

    def collect(self):
        d = self.design
        p = replace(
            d.paper,
            width=int(self.w_mm.text()),
            height=int(self.h_mm.text()),
            size=int(self.size.currentText()),
            dpi=int(self.resolution.currentText()),
            font=self.family.currentText(),
            math=self.math.isChecked(),
        )
        layers = list(d.layers)
        if layers:
            t = layers[self.index]
            layers[self.index] = replace(
                t,
                label=self.layer_name.text(),
                size=number(self.diameter.text()),
                alpha=self.alpha.value() / 100,
                marker=self.marker.currentText(),
                stroke=self.stroke.currentText(),
                weight=number(self.weight.text()),
            )
        return replace(
            d,
            paper=p,
            layers=tuple(layers),
            grid=self.grid.isChecked(),
            raster=self.raster.isChecked(),
            cmap=self.cmap.currentText(),
            contours=self.contours.isChecked(),
            bins=int(self.bins.text()),
            filled=self.filled.isChecked()
            and self.chart.grid is None
            and self.contours.isChecked(),
            levels=self.levels.text(),
            **{
                k: getattr(self, k).text()
                for k in ("title", "xlabel", "ylabel", "colorlabel")
            },
        )

    def error(self, e):
        self.problem = True
        self.badge.setText("●   Check draft")
        self.badge.setStyleSheet("color:#ff9296")
        self.info.setStyleSheet("color:#ffb5a6")
        self.info.setText("Previous preview   ·   " + str(e)[:155])
        self.save.setEnabled(False)
        self.save_style.setEnabled(False)
        self.undo_btn.setEnabled(True)
        self.message.emit(
            "Draft pending    ·    Correct the value or Undo before exporting"
        )

    def flush(self):
        if self.quiet or self.chart is None:
            return False
        self.timer.stop()
        try:
            fresh = self.collect()
            self.draw(self.chart, fresh, False)
            return True
        except Exception as e:  # noqa: BLE001 - failed rendering must leave the last valid page intact
            self.error(e)
            return False

    def ready(self):
        if self.timer.isActive():
            return self.flush()
        return not self.problem and self.chart is not None

    def change(self, d, c=None):
        try:
            self.draw(c or self.chart, d)
        except Exception as e:  # noqa: BLE001 - failed rendering must leave the last valid page intact
            self.quiet = True
            self.sync()
            self.quiet = False
            self.message.emit(str(e))
            self.info.setText(str(e)[:140])

    def undo(self):
        pending = self.timer.isActive()
        self.timer.stop()
        if self.chart is None:
            return
        if self.problem or pending or not self.history:
            self.draw(self.chart, self.design, True, False)
        else:
            c, d = self.history.pop()
            self.draw(c, d, True, False)

    def reset(self):
        self.timer.stop()
        self.change(default(self.chart))

    def format(self, name):
        if self.quiet or name not in PAPERS:
            return
        w, h, pt = PAPERS[name]
        self.w_mm.setText(str(w))
        self.h_mm.setText(str(h))
        self.size.setCurrentText(str(pt))
        self.queue()

    def key_change(self, name):
        if self.quiet or not self.ready():
            return
        d = self.design
        anchor = (0.18, 0.6) if name == "Dragged" else None
        self.change(
            replace(
                d,
                anchor=anchor,
                paper=replace(d.paper, legend=name if anchor is None else "Upper left"),
            )
        )

    def dragged(self, x, y):
        if self.ready():
            self.change(
                replace(
                    self.design,
                    anchor=(x, y),
                    paper=replace(self.design.paper, legend="Upper left"),
                )
            )

    def layer(self, i):
        if self.quiet or i < 0:
            return
        ok = self.ready()
        self.quiet = True
        if ok:
            self.index = i
        self.choose.setCurrentIndex(self.index)
        if ok:
            self.sync_layer()
        self.quiet = False

    def change_palette(self, i):
        if self.ready():
            self.change(repaint(self.design, self.palette.itemText(i)))

    def choose_swatch(self, i):
        if self.ready() and self.design.layers:
            self.color(PALETTES[self.design.palette][i])

    def color(self, value):
        a = list(self.design.layers)
        a[self.index] = replace(a[self.index], color=value)
        self.change(replace(self.design, layers=tuple(a)))

    def pick_colour(self):
        if not self.ready() or not self.design.layers:
            return
        col = QColorDialog.getColor(
            QColor(self.design.layers[self.index].color), self, "Layer colour"
        )
        if col.isValid():
            self.color(col.name())

    def pick_tone(self):
        if not self.ready():
            return
        col = QColorDialog.getColor(QColor(self.design.tone), self, "Contour colour")
        if col.isValid():
            self.change(replace(self.design, tone=col.name()))

    def group(self, i):
        if self.quiet:
            return
        if not self.ready():
            self.split.blockSignals(True)
            self.split.setCurrentIndex(
                0 if self.chart.split is None else self.split.findData(self.chart.split)
            )
            self.split.blockSignals(False)
            return
        try:
            c = prepare(0, self.chart.source, self.split.itemData(i))
            self.index = 0
            self.change(
                replace(
                    self.design,
                    layers=repaint(default(c), self.design.palette).layers,
                    anchor=None,
                ),
                c,
            )
        except ValueError as e:
            self.split.blockSignals(True)
            self.split.setCurrentIndex(
                0 if self.chart.split is None else self.split.findData(self.chart.split)
            )
            self.split.blockSignals(False)
            self.info.setText(str(e))

    def guide(self, i=None):
        if not self.ready():
            return
        a = list(self.design.guides)
        dlg = GuideForm(self.design, None if i is None else a[i], self)
        if dlg.exec() == QDialog.Accepted:
            if i is None:
                a.append(dlg.guide)
            else:
                a[i] = dlg.guide
            self.change(replace(self.design, guides=tuple(a)))
        dlg.deleteLater()

    def remove_guide(self, i):
        if not self.ready():
            return
        a = list(self.design.guides)
        a.pop(i)
        self.change(replace(self.design, guides=tuple(a)))

    def import_style(self):
        if not self.ready():
            return
        p, _ = QFileDialog.getOpenFileName(
            self, "Load print template", str(Path.home()), "Style (*.json)"
        )
        if not p:
            return
        try:
            if Path(p).stat().st_size > 128 * 1024:
                raise ValueError("Choose a small HDS style file.")
            self.change(
                apply_template(
                    self.chart, self.design, json.loads(Path(p).read_bytes())
                )
            )
        except (
            OSError,
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            RecursionError,
        ) as e:
            self.info.setText("Template unavailable   ·   " + str(e)[:140])

    def export_style(self):
        from .studio_io import encoded
        from .studio_spec import template

        if not self.ready():
            return
        dlg = QFileDialog(
            self, "Save visual template", str(Path.home()), "Style (*.json)"
        )
        dlg.setAcceptMode(QFileDialog.AcceptSave)
        dlg.setDefaultSuffix("json")
        dlg.selectFile("style.json")
        if dlg.exec() == QDialog.Accepted:
            p = Path(dlg.selectedFiles()[0])
            try:
                if p.suffix.lower() != ".json":
                    raise ValueError("Use the .json extension.")
                p.write_bytes(encoded(template(self.design)))
                self.message.emit("Saved visual template   ·   " + p.name)
            except (ValueError, OSError) as e:
                self.info.setText(str(e))
        dlg.deleteLater()

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.tray.setVisible(not self.immersive and bool(self.chart.layers))
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "side"):
            return
        small = self.width() < 1100
        self.side.set_panel_width(278 if small else 310)
        self.side.form.setContentsMargins(
            10 if small else 14, 9 if small else 14, 10 if small else 14, 9
        )
        self.body.setContentsMargins(
            10 if small else 18, 10 if small else 16, 10 if small else 18, 0
        )
        self.body.setSpacing(7 if self.height() < 700 else 11)
