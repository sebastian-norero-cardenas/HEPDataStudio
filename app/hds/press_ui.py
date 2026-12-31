# SPDX-License-Identifier: GPL-3.0-only
"""The Layers inspector and print controls. Every applied change is one Studio undo step."""

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialogButtonBox,
    QFileDialog,
)

from .dialogs import StudioDialog
from . import press as model
from .data import number
from .figure_spec import text_ok
from .project import require
from .studio_ui import combo, field, flexible, hint, row, tint
from .style import MINT, TEXT, btn, label, line, stack, symbol

AMBER = "#f4b677"
ICE = "#83cfff"
RED = "#f1949e"


def heading(layout, title, pic, tone):
    box, h = stack(False, 0, 7)
    h.addWidget(symbol(pic, tone, 17))
    h.addWidget(label(title, 14, TEXT, True, -0.25))
    h.addStretch()
    layout.addWidget(box)
    return h


def input_field(s):
    t = field()
    t.setText(str(s))
    return t


def choices(options, value):
    t = combo(options)
    t.setCurrentText(value)
    return t


class Form(StudioDialog):
    def __init__(self, studio, title):
        from PySide6.QtWidgets import QVBoxLayout

        super().__init__(studio)
        self.setWindowTitle(title)
        self.studio = studio
        self.setMinimumWidth(395)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(18, 17, 18, 16)
        self.v.setSpacing(9)
        self.v.addWidget(label(title, 17, TEXT, True, -0.45))

    def colours(self, ink):
        self.ink = input_field(ink)
        pick = btn("", "", "Choose colour", size=32)
        pick.setFixedWidth(42)

        def choose():
            color = QColorDialog.getColor(QColor(self.ink.text()), self, "Print colour")
            if color.isValid():
                self.ink.setText(color.name())

        pick.clicked.connect(choose)
        self.ink.textChanged.connect(
            lambda x: tint(pick, x if model.ink(x) else "#1d2538")
        )
        tint(pick, ink)
        row(self.v, "Colour", self.ink, pick)

    def finish(self):
        self.error = hint(self.v, "")
        self.error.setStyleSheet("color:#ffad98")
        self.error.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        self.v.addWidget(buttons)

    def submit(self):
        try:
            self.value = self.build()
            self.accept()
        except (ValueError, TypeError, KeyError, OverflowError, IndexError) as e:
            self.error.setText(str(e))
            self.error.show()


class LabelForm(Form):
    def __init__(self, studio, n):
        super().__init__(studio, "Position a label")
        self.text = input_field(n.text)
        self.text.setPlaceholderText("Text or $…$ math")
        self.v.addWidget(self.text)
        self.x, self.y = (input_field(round(q, 5)) for q in (n.x, n.y))
        row(self.v, "X / Y", self.x, self.y)
        hint(self.v, "Axes fractions from 0 to 1, measured from the lower left.")
        self.align = choices(("Left", "Center", "Right"), n.anchor)
        self.font_size = choices([str(i) for i in range(6, 25)], str(n.size))
        self.font_size.setAccessibleName("Font size in points")
        row(self.v, "Format", self.align, self.font_size)
        self.colours(n.color)
        self.frame = QCheckBox("White background")
        self.frame.setChecked(n.boxed)
        self.v.addWidget(self.frame)
        self.finish()

    def build(self):
        a = model.Note(
            self.text.text(),
            number(self.x.text()),
            number(self.y.text()),
            self.ink.text(),
            int(self.font_size.currentText()),
            self.align.currentText(),
            self.frame.isChecked(),
        )
        require(
            model.ink(a.color)
            and a.text.strip()
            and all(0 <= v <= 1 for v in (a.x, a.y)),
            "Specify text, a hex colour and positions from 0 to 1.",
        )
        text_ok(a.text, True)
        return a


class LayerForm(Form):
    def __init__(self, studio, old=None, data=None):
        super().__init__(
            studio,
            "Profile style"
            if isinstance(old, model.Comparison)
            else "Scientific layer",
        )
        self.old, self.data = old, data
        self.name = input_field(old.label if old else data[2].rsplit(".", 1)[0])
        row(self.v, "Legend", self.name)
        if data:
            keys = data[0]
            self.kind = combo(
                model.KINDS if studio.chart.page == 3 else model.KINDS[:-1]
            )
            row(self.v, "Layer", self.kind)
            self.x = choices(keys, keys[0])
            self.y = choices(keys, keys[1])
            self.z = choices(keys, keys[min(len(keys) - 1, 2)])
            row(self.v, "X", self.x)
            row(self.v, "Y", self.y)
            self.third = row(self.v, "Third", self.z)
            self.help = hint(self.v, "")
            self.kind.currentIndexChanged.connect(self.toggle)
            if studio.chart.page == 3 and {"low", "high", "height"} <= set(keys):
                self.kind.setCurrentText("Histogram")
                for w, k in zip(
                    (self.x, self.y, self.z), ("low", "high", "height"), strict=True
                ):
                    w.setCurrentText(k)
            self.toggle()
        elif isinstance(old, model.Overlay):
            hint(self.v, old.kind + "   ·   " + old.source)
        else:
            f = old.frame
            hint(
                self.v,
                f.meta["fit"]["model"] + "   ·   " + str(len(f.q)) + " joint fits",
            )
        self.colours(old.color if old else "#c85c36")
        self.stroke = choices(model.STYLES, old.style if old else "Solid")
        row(self.v, "Stroke", self.stroke)
        if not isinstance(old, model.Comparison):
            self.alpha = input_field(old.alpha if old else 0.15)
            row(self.v, "Fill α", self.alpha)
        self.finish()

    def toggle(self, *_):
        name = self.kind.currentText()
        self.third.setVisible(name in ("Histogram", "Band"))
        self.help.setText(
            {
                "Band": "X, lower and upper in increasing X order.",
                "Histogram": "Choose low edge, high edge and height. Match the base binning and units.",
                "Allowed": "Polygon vertices in boundary order.",
                "Excluded": "Polygon vertices in boundary order.",
                "Curve": "Points are connected in CSV order.",
            }.get(name, "Use increasing X. Shading ends at the sampled range.")
        )

    def build(self):
        opts = {
            "label": self.name.text(),
            "color": self.ink.text(),
            "style": self.stroke.currentText(),
        }
        require(model.ink(opts["color"]), "Enter a six-digit hex colour.")
        text_ok(opts["label"], self.studio.design.paper.math)
        if isinstance(self.old, model.Comparison):
            return replace(self.old, **opts)
        opts["alpha"] = number(self.alpha.text())
        if self.data:
            kind = self.kind.currentText()
            cols = [self.x.currentText(), self.y.currentText()]
            if kind in ("Band", "Histogram"):
                cols.append(self.z.currentText())
            a = model.from_csv(self.data, kind, cols, opts.pop("label"), **opts)
        else:
            a = replace(self.old, **opts)
        a.check(self.studio.chart, self.studio.design.paper.math)
        return a


class ScaleForm(Form):
    def __init__(self, studio):
        super().__init__(studio, "Colour scale")
        from .studio_spec import MAPS

        s = studio.design.art.scale
        self.map = choices(MAPS, studio.design.cmap)
        self.norm = choices(("Linear", "Log"), s.norm)
        self.side = choices(model.SIDES, s.side)
        self.ticks = choices([str(i) for i in range(3, 10)], str(s.ticks))
        self.low = input_field("" if s.low is None else s.low)
        self.high = input_field("" if s.high is None else s.high)
        self.low.setPlaceholderText("Auto min")
        self.high.setPlaceholderText("Auto max")
        self.title = input_field(studio.design.colorlabel)
        row(self.v, "Map", self.map, self.norm)
        row(self.v, "Limits", self.low, self.high)
        row(self.v, "Bar", self.side, self.ticks)
        row(self.v, "Label", self.title)
        self.reverse = QCheckBox("Reverse palette")
        self.reverse.setChecked(s.reverse)
        self.v.addWidget(self.reverse)
        hint(
            self.v,
            "Leave both limits empty for automatic scaling. The number beside the position sets tick count.",
        )
        self.finish()

    def build(self):
        s = model.Scale(
            self.norm.currentText(),
            *(
                number(w.text()) if w.text().strip() else None
                for w in (self.low, self.high)
            ),
            self.side.currentText(),
            self.reverse.isChecked(),
            int(self.ticks.currentText()),
        )
        d = self.studio.design
        d = replace(
            d,
            art=replace(d.art, scale=s),
            colorlabel=self.title.text(),
            cmap=self.map.currentText(),
        )
        return d.validate(self.studio.chart)


class Limits(Form):
    def __init__(self, studio):
        super().__init__(studio, "Axes in physical units")
        vals = studio.design.art.window or ("",) * 4
        self.fields = [input_field(n) for n in vals]
        for a, t in zip(
            self.fields,
            ("X minimum", "X maximum", "Y minimum", "Y maximum"),
            strict=True,
        ):
            a.setPlaceholderText(t)
        row(self.v, "X", *self.fields[:2])
        row(self.v, "Y", *self.fields[2:])
        clear = btn("Use source limits", kind="border", size=32)
        clear.clicked.connect(self.clear)
        self.v.addWidget(clear)
        self.finish()

    def clear(self):
        for a in self.fields:
            a.clear()

    def build(self):
        vals = tuple(a.text().strip() for a in self.fields)
        t = tuple(number(n) for n in vals) if any(vals) else ()
        s = self.studio
        return replace(s.design.art, window=t).check(s.chart, s.design)


class Editor:
    def __init__(self, studio, v):
        self.s = studio
        self.quiet = True
        self.profile, block = stack(True, 0, 7)
        v.addWidget(self.profile)
        heading(block, "Profile likelihood", "profile", ICE)
        self.mode = combo(model.MODES)
        self.mode.setToolTip(
            "New axes reset labels, limits and coordinate layers. Undo restores the previous view."
        )
        self.fill = combo(model.FILLS)
        row(block, "View", self.mode)
        row(block, "Style", self.fill)
        self.levels = []
        for t in model.LEVELS:
            b = btn(f"{t}%", kind="tiny", size=30)
            b.setCheckable(True)
            b.clicked.connect(self.level)
            self.levels.append(b)
        row(block, "CL", *self.levels)
        self.mode.currentTextChanged.connect(self.change_view)
        self.fill.currentTextChanged.connect(self.shading)
        self.compare = btn(
            " Overlay profile",
            "profile",
            "Select inference.json in another export folder",
            "action",
            32,
            16,
            ICE,
        )
        self.compare.clicked.connect(self.add_profile)
        block.addWidget(self.compare)
        block.addWidget(line())
        heading(v, "Overlays", "curves", MINT)
        self.listbox, self.items = stack(True, 0, 5)
        v.addWidget(self.listbox)
        self.importer = btn(
            " Add CSV", "folder", "Curve, histogram, band or region", "border", 32, 15
        )
        self.importer.clicked.connect(self.add_csv)
        self.place = btn(
            " Label",
            "target",
            "Click inside the plot to position a label",
            "border",
            32,
            15,
        )
        self.place.setCheckable(True)
        self.place.clicked[bool].connect(self.placing)
        self.s.sheet.placed.connect(self.placed)
        row(v, "", self.importer, self.place)
        hint(
            v,
            "Choose a layer to edit it. Select Label, then click the plot to place text or math.",
        )
        v.addWidget(line())
        heading(v, "Publication", "page", AMBER)
        self.format = combo(model.PRESETS)
        self.apply = btn("Apply", kind="action", size=32)
        self.apply.clicked.connect(self.themed)
        row(v, "", self.format, self.apply)
        self.axes = btn(" Axes", "axes", "Physical axis limits", "border", 32, 15)
        self.axes.clicked.connect(self.limits)
        self.scale = btn(
            " Scale", "adjust", "Colour bar and normalization", "border", 32, 15
        )
        self.scale.clicked.connect(self.colour)
        row(v, "", self.axes, self.scale)
        self.meta = hint(v, "")
        self.quiet = False

    def sync(self):
        s = self.s
        a = s.design.art
        self.quiet = True
        self.place.setChecked(False)
        self.placing(False)
        profile = s.chart.page == 12
        self.profile.setVisible(profile)
        self.mode.setCurrentText(a.mode)
        self.fill.setCurrentText(a.fill)
        self.fill.setEnabled(a.mode == "Joint")
        self.scale.setEnabled(
            bool(s.chart.colorlabel)
            or s.chart.grid is not None
            or s.design.filled
            or (profile and a.mode == "Joint" and a.fill == "Likelihood")
        )
        self.compare.setEnabled(len(a.maps) < 3)
        for t, b in zip(model.LEVELS, self.levels, strict=True):
            b.setChecked(t in a.levels)
        while self.items.count():
            w = self.items.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        if profile:
            self.item(
                "base",
                0,
                s.design.layers[0].label or "Base fit",
                s.design.layers[0].color,
            )
        for k in ("maps", "layers", "notes"):
            for i, t in enumerate(getattr(a, k)):
                title = (
                    model.annotation(t.text, a)
                    if k == "notes"
                    else t.label or "Untitled"
                )
                self.item(k, i, title, t.color)
        self.listbox.setVisible(bool(self.items.count()))
        self.meta.setText(
            (
                f"{len(a.maps) + 1} fits   ·   {len(s.chart.frame.q):,} base points"
                if profile
                else f"{len(a.layers)} overlays"
            )
            + "   ·   "
            + str(len(a.notes))
            + " labels"
        )
        self.quiet = False

    def item(self, k, i, title, color):
        box, h = stack(False, 0, 4)
        pic = {"base": "profile", "maps": "profile", "layers": "curves", "notes": "fx"}[
            k
        ]
        w = btn(" ", pic, title, "tiny", 30, 16, color)
        w.setAccessibleName(title)
        w.setMinimumWidth(0)
        w.setStyleSheet("text-align:left;padding-left:5px")
        t = title if len(title) <= 23 else title[:22] + "…"
        w.setText(" " + t)
        w.setToolTip(title)
        flexible(w)
        w.clicked.connect(lambda: self.edit(k, i))
        h.addWidget(w, 1)
        delete = btn(
            "",
            "left" if k == "base" else None,
            "Base style" if k == "base" else "Remove this layer",
            size=28,
            isize=14,
        )
        if k == "base":
            delete.clicked.connect(lambda: self.edit(k, i))
        else:
            delete.setText("×")
            delete.clicked.connect(lambda: self.set_item(k, i, None))
        h.addWidget(delete)
        self.items.addWidget(box)

    def warn(self, e):
        self.s.message.emit(str(e))
        self.s.info.setText(str(e)[:160])
        self.s.info.setStyleSheet("color:" + AMBER)

    def set_item(self, k, i, value):
        if not self.s.ready():
            return
        d = self.s.design
        seq = list(getattr(d.art, k))
        if i is None:
            seq.append(value)
        elif value is None:
            removed = seq.pop(i)
            if k == "maps":
                d = replace(
                    d,
                    art=replace(
                        d.art,
                        notes=tuple(
                            t for t in d.art.notes if t.owner != removed.frame.seal
                        ),
                    ),
                )
        else:
            if k == "notes":
                value = replace(value, owner=seq[i].owner)
            seq[i] = value
        d = replace(d, art=replace(d.art, **{k: tuple(seq)}))
        if k == "notes" and value and "$" in value.text:
            d = replace(d, paper=replace(d.paper, math=True))
        self.s.change(d)

    def edit(self, k, i):
        if not self.s.ready():
            return
        if k == "base":
            self.s.tab(0)
            self.s.choose.setCurrentIndex(0)
            return
        old = getattr(self.s.design.art, k)[i]
        dlg = (LabelForm if k == "notes" else LayerForm)(self.s, old)
        if dlg.exec():
            self.set_item(k, i, dlg.value)

    def placing(self, on):
        self.s.sheet.placing = on
        self.s.sheet.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.place.setText(" Cancel" if on else " Label")
        if on:
            self.s.info.setText(
                "Click inside the main axes to add a label. Click Cancel to stop."
            )

    def placed(self, x, y):
        self.place.setChecked(False)
        self.placing(False)
        if not self.s.ready():
            return
        dlg = LabelForm(
            self.s, model.Note("", x, y, anchor="Right" if x > 0.66 else "Left")
        )
        if dlg.exec():
            self.set_item("notes", None, dlg.value)
        else:
            self.s.info.setText("Label cancelled.")

    def level(self):
        if self.quiet or not self.s.ready():
            return
        lv = tuple(
            k for k, t in zip(model.LEVELS, self.levels, strict=True) if t.isChecked()
        )
        self.apply_art(levels=lv)

    def apply_art(self, **kw):
        d = self.s.design
        self.s.change(replace(d, art=replace(d.art, **kw)))

    def shading(self, value):
        if self.quiet or not self.s.ready():
            return
        self.apply_art(fill=value)

    def change_view(self, value):
        if self.quiet or not self.s.ready():
            return
        reset = bool(
            self.s.design.art.layers
            or self.s.design.guides
            or self.s.design.art.notes
            or self.s.design.art.window
        )
        self.s.change(model.project_view(self.s.chart, self.s.design, value))
        if reset:
            self.s.info.setText(
                "New axes. Previous labels, limits and overlays can be restored with Undo."
            )

    def add_profile(self):
        if not self.s.ready():
            return
        path, _ = QFileDialog.getOpenFileName(
            self.s,
            "Choose inference.json from an Inference export",
            "",
            "Profile export (inference.json)",
        )
        if not path:
            return
        try:
            f = model.read_frame(path)
            j = len(self.s.design.art.maps)
            p = f.meta["plan"]
            name = (
                f"{p['auxiliary']} = {p['centre']:g} ± {p['error']:g}"
                if p["auxiliary"]
                else f"Profile {j + 2}"
            )
            dlg = LayerForm(
                self.s,
                model.Comparison(
                    f, name, ("#713fc5", "#d6652e", "#2d5abc")[j], model.STYLES[1 + j]
                ),
            )
            if dlg.exec():
                self.set_item("maps", None, dlg.value)
        except Exception as e:  # noqa: BLE001 - a failed import cannot replace the active figure
            self.warn(e)

    def add_csv(self):
        if not self.s.ready():
            return
        path, _ = QFileDialog.getOpenFileName(
            self.s,
            "Overlay coordinates in the original axis units",
            "",
            "Coordinates (*.csv *.tsv *.txt)",
        )
        if not path:
            return
        try:
            dlg = LayerForm(self.s, data=model.csv_input(path))
            if dlg.exec():
                self.set_item("layers", None, dlg.value)
        except Exception as e:  # noqa: BLE001 - display malformed table diagnostics
            self.warn(e)

    def limits(self):
        if not self.s.ready():
            return
        dlg = Limits(self.s)
        if dlg.exec():
            self.s.change(replace(self.s.design, art=dlg.value))

    def colour(self):
        if not self.s.ready():
            return
        dlg = ScaleForm(self.s)
        if dlg.exec():
            self.s.change(dlg.value)

    def themed(self):
        if self.s.ready():
            self.s.change(model.preset(self.s.design, self.format.currentText()))
