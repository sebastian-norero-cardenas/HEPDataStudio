# SPDX-License-Identifier: GPL-3.0-only
"""Map source columns onto a live plot and inspect original rows in either viewport."""

from dataclasses import replace

import numpy as np
from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from matplotlib.widgets import RectangleSelector
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QWidget,
)

from .center import Mark, Title, ViewTab
from .constraint_ui import combo, field, free, small, wrap
from .inspector import Chapter, Inspector
from .relationship_plot import paint
from .relationships import (
    KINDS,
    MAPS,
    MEANINGS,
    POSITIONS,
    STEPS,
    VIEWS,
    Recipe,
    calculate,
    default,
)
from .style import LAV, MINT, SUB, TEXT, btn, font, icon, label, line, stack, symbol


class MainSelector(RectangleSelector):
    """Do not initiate a second crop from inside a child magnifier."""

    def ignore(self, event):
        if event.name == "button_press_event" and any(
            a.bbox.contains(event.x, event.y) for a in self.ax.child_axes
        ):
            return True
        return super().ignore(event)


class RelationshipPanel(QWidget):
    message = Signal(str)
    switch = Signal(int)
    locate = Signal(int)
    columns = ("x", "y", "group", "color", "left", "right", "xlo", "xhi", "ylo", "yhi")

    def __init__(self, menu):
        super().__init__()
        self.s = self.r = None
        self.immersive = self.busy = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body, l = stack(True, (18, 15, 18, 12), 10)
        outer.addWidget(body, 1)
        top, t = stack(False, 0, 8)
        t.addWidget(Mark(18))
        t.addWidget(Title("Relationship Studio"))
        self.tag = free(label("", 12, SUB))
        t.addWidget(self.tag, 1)
        self.sources = combo()
        self.sources.setMaximumWidth(256)
        self.sources.currentIndexChanged.connect(self.choose)
        t.addWidget(self.sources, 2)
        self.big = btn("", "expand", "Focus figure   ·   F11")
        self.big.clicked.connect(self.focus_mode)
        t.addWidget(self.big)
        l.addWidget(top)
        tabs, t = stack(False, 0, 5)
        self.views = QButtonGroup(self)
        for i, v in enumerate(VIEWS):
            b = ViewTab(v, 18, size=32)
            b.setCheckable(True)
            b.setFont(font(13, True))
            self.views.addButton(b, i)
            t.addWidget(b, 1)
        self.views.idClicked.connect(self.render)
        l.addWidget(tabs)
        chart, p = stack(True, (12, 11, 12, 8), 6, "card")
        top, t = stack(False, (6, 0, 2, 0), 7)
        self.title = free(label("", 16, TEXT, True, -0.3))
        self.method = free(label("", 12, MINT))
        self.method.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        t.addWidget(self.title, 3)
        t.addWidget(self.method, 2)
        p.addWidget(top)
        self.fig = Figure(facecolor="#111520", layout="constrained")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_release_event", self.inspect)
        p.addWidget(self.canvas, 1)
        p.addWidget(self.canvas.bar)
        self.problem = wrap("", "#ffbc83")
        self.problem.setAlignment(Qt.AlignCenter)
        p.addWidget(self.problem, 1)
        self.caption = free(label("", 12, SUB))
        p.addWidget(self.caption)
        l.addWidget(chart, 1)
        self.cards, self.tiles = stack(False, 0, 8)
        l.addWidget(self.cards)
        self.probes, p = stack(False, 0, 8)
        p.addWidget(symbol("pointer", LAV, 17))
        self.info = free(label("", 12, SUB))
        self.jump = btn(" View row", "table", "Locate in original table", "border", 30)
        self.jump.clicked.connect(
            lambda: self.locate.emit(self.row) if self.row is not None else None
        )
        self.design = btn(
            " Plot Studio", "studio", "Design for publication", "primary", 31
        )
        p.addWidget(self.info, 1)
        p.addWidget(self.jump)
        p.addWidget(self.design)
        l.addWidget(self.probes)
        self.side = Inspector(18)
        scroll = self.side.scroller()
        self.side.set_panel_width(302)
        outer.addWidget(self.side)
        panel, g = stack(True, (15, 13, 15, 14), 8)
        scroll.setWidget(panel)
        row, t = stack(False, 0, 4)
        t.addWidget(small("STUDY"))
        t.addStretch()
        ex = btn(" Examples", "library", "Example studies", size=28)
        from .discovery import bind_examples
        bind_examples(ex, menu)
        self.open = btn("", "folder", "Open project   ·   Ctrl+Shift+O", size=28)
        self.save = btn("", "save", "Save project   ·   Ctrl+S", size=28)
        for b in (ex, self.open, self.save):
            t.addWidget(b)
        g.addWidget(row)
        row, t = stack(False, 0, 6)
        self.table = btn(" Table", "table", "View data and edit cuts", "border", 30)
        self.cut = btn(
            " Add cut", "plus", "Filter the current study   ·   Ctrl+L", "border", 30
        )
        t.addWidget(self.table, 1)
        t.addWidget(self.cut, 1)
        g.addWidget(row)
        self.summary = free(label("", 12, SUB))
        g.addWidget(self.summary)
        g.addWidget(line())
        self.controls = {}
        self.rows = {}
        self.labels = {}
        self.cursor = self.selector = self.row = None
        self.ax = self.zoom = None
        for name, col in zip(
            ("Selected", "Drawable", "Displayed", "In zoom"),
            (LAV, "#74befc", MINT, "#ffbb7e"),
            strict=True,
        ):
            tile, b = stack(True, (13, 8, 13, 8), 1, "card")
            b.addWidget(free(label(name, 12, SUB)))
            b.addWidget(free(label("—", 18, col, True)))
            self.tiles.addWidget(tile, 1)

        def entry(k, title, w):
            row, t = stack(False, 0, 6)
            z = label(title, 12, SUB)
            z.setFixedWidth(80)
            t.addWidget(z)
            t.addWidget(w, 1)
            g.addWidget(row)
            self.labels[k] = z
            z.setBuddy(w)
            w.setAccessibleName(title)
            self.controls[k] = w
            self.rows[k] = row
            return w

        def pair(a, b, title, p, q, boolean=False):
            row, t = stack(False, 0, 6)
            if title:
                name = label(title, 12, SUB)
                name.setFixedWidth(80)
                t.addWidget(name)
            for k, txt in ((a, p), (b, q)):
                w = QCheckBox(txt) if boolean else field("")
                if not boolean:
                    w.setAccessibleName(f"{title or k} {txt}".strip())
                    w.setMinimumWidth(20)
                    w.setPlaceholderText(txt)
                    w.setToolTip(title + " · " + txt)
                t.addWidget(w, 1)
                self.rows[k] = row
                self.controls[k] = w
            g.addWidget(row)

        def check(k, title):
            w = QCheckBox(title)
            self.controls[k] = self.rows[k] = w
            g.addWidget(w)

        g.addWidget(Chapter("Mapping", "axes", "#75d7ff"))
        entry("step", "Steps", combo(STEPS))
        entry("left", "Left edge", combo())
        entry("right", "Right edge", combo())
        entry("x", "X axis", combo())
        check("centre", "Include a central curve")
        entry("y", "Y axis", combo())
        entry("group", "Group by", combo())
        pair("logx", "logy", "", "Log X", "Log Y", True)
        pair("absx", "absy", "", "Absolute X", "Absolute Y", True)
        entry("color", "Colour by", combo())
        entry("cmap", "Palette", combo(MAPS))
        g.addWidget(line())
        self.section = Chapter("Display", "adjust", "#f3a4d8")
        g.addWidget(self.section)
        check("context", "Show rows excluded by cuts")
        check("sample", "Sample each group")
        pair("limit", "seed", "Limit / seed", "Rows", "Seed")
        check("inset", "Linked zoom")
        pair("x1", "x2", "X bounds", "Minimum", "Maximum")
        pair("y1", "y2", "Y bounds", "Minimum", "Maximum")
        entry("position", "Location", combo(POSITIONS))
        for a in ("x", "y"):
            entry(a + "kind", a.upper() + " errors", combo(KINDS))
            entry(a + "lo", "Lower", combo())
            entry(a + "hi", "Upper", combo())
        entry("meaning", "Type", combo(MEANINGS))
        entry("level", "Level (%)", field(""))
        check("connect", "Connect centres in file order")
        self.hint = wrap()
        g.addWidget(self.hint)
        g.addWidget(line())
        g.addWidget(Chapter("Captions", "page", "#ffbf79"))
        for k, txt in (
            ("title", "Title"),
            ("xlabel", "X label"),
            ("ylabel", "Y label"),
        ):
            entry(k, txt, field("")).setPlaceholderText("Automatic")
        reset = btn(
            " Restore mapping", "reset", "Reset relationship settings", "border", 31
        )
        reset.clicked.connect(lambda: self.load(default(self.s)))
        g.addWidget(reset)
        g.addStretch()
        for k, w in self.controls.items():
            if isinstance(w, QLineEdit):
                w.textChanged.connect(self.queue)
                w.editingFinished.connect(self.flush)
            elif isinstance(w, QCheckBox):
                w.toggled.connect(self.change)
            else:
                w.currentIndexChanged.connect(lambda _, key=k: self.change(key))

    def choose(self, i):
        if not self.busy and i >= 0:
            self.switch.emit(i)

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.cards.setVisible(not self.immersive)
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))

    def show_study(self, s, names, current):
        self.busy = True
        self.s = s
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(current)
        cuts = "   ·   ".join(f"{v.name} {v.op} {v.text}" for v in s.cuts)
        self.summary.setText(f"{s.src.size:,} rows    ·    " + (cuts or "All rows"))
        self.summary.setToolTip(cuts)
        self.load(s.pending_edits.get(18) or s.relationship or default(s))
        self.side.area.verticalScrollBar().setValue(0)

    def load(self, c):
        self.timer.stop()
        self.busy = True
        self.views.button(VIEWS.index(c.view)).setChecked(True)
        for k, w in self.controls.items():
            v = getattr(c, k)
            if isinstance(w, QCheckBox):
                w.setChecked(v)
            elif isinstance(w, QLineEdit):
                w.setText(v)
                w.setCursorPosition(0)
            elif k in self.columns:
                w.clear()
                w.addItem(
                    {"group": "One population", "color": "By population"}.get(
                        k, "Choose a column"
                    ),
                    "",
                )
                for name in (
                    self.s.src.raw.columns
                    if k == "group"
                    else self.s.src.numeric.columns
                ):
                    w.addItem(name, name)
                if v and w.findData(v) < 0:
                    w.addItem("Missing · " + v, v)
                w.setCurrentIndex(w.findData(v))
            else:
                w.setCurrentText(v)
        self.busy = False
        self.render()

    def config(self):
        values = {}
        for k, w in self.controls.items():
            if isinstance(w, QCheckBox):
                values[k] = w.isChecked()
            elif isinstance(w, QLineEdit):
                values[k] = w.text()
            elif k in self.columns:
                values[k] = w.currentData()
            else:
                values[k] = w.currentText()
        return Recipe(**values, view=VIEWS[self.views.checkedId()])

    def change(self, key):
        if self.busy:
            return
        c = self.config()
        self.busy = True
        if (
            c.view == "Scatter"
            and c.inset
            and not any((c.x1, c.x2, c.y1, c.y2))
            and self.r is not None
        ):
            for k, x, y in (
                ("x1", 0.25, 0.25),
                ("x2", 0.75, 0.75),
                ("y1", 0.25, 0.25),
                ("y2", 0.75, 0.75),
            ):
                t = self.ax.transData.inverted().transform(
                    self.ax.transAxes.transform((x, y))
                )
                self.controls[k].setText(f"{t[0 if k[0] == 'x' else 1]:.8g}")
        if key == "meaning" and c.meaning not in ("Confidence", "Credible"):
            self.controls["level"].clear()
        if key in ("x", "y", "left", "right", "ylo", "yhi"):
            self.controls[
                "xlabel" if key in ("x", "left", "right") else "ylabel"
            ].clear()
            self.controls["title"].clear()
        if c.view == "Band" and not c.centre and key is False:
            self.controls["ykind"].setCurrentText("Bounds")
        self.busy = False
        self.render()

    def options(self, c):
        show = {"title", "xlabel", "ylabel", "group", "logx", "x", "y"}
        self.section.setVisible(c.view != "Steps")
        self.section.setText("Display" if c.view == "Scatter" else "Intervals")
        if c.view == "Scatter":
            show.update(("color", "absx", "sample", "context", "inset"))
            if c.sample:
                show.add("limit")
            if c.inset:
                show.update(("x1", "y1", "position"))
            if c.color:
                show.add("cmap")
            self.hint.setText(
                "Drag a rectangle on the main plot to define a zoom. Both views use the same rows and colour scale."
            )
        elif c.view == "Steps":
            show.add("step")
            if c.step == "Edges":
                show.remove("x")
                show.update(("left", "right"))
            self.hint.setText(
                "Post holds each value to the right. Pre holds to the left. Mid changes at the arithmetic midpoint. Edges draws the supplied bins."
            )
        else:
            band = c.view == "Band"
            show.add("meaning")
            if c.meaning in ("Confidence", "Credible"):
                show.add("level")
            if band:
                show.add("centre")
                if not c.centre:
                    show.remove("y")
            else:
                show.add("connect")
            for axis in ("y",) if band else ("x", "y"):
                mode = getattr(c, axis + "kind")
                show.add(axis + "kind")
                if mode != "Off":
                    show.add(axis + "lo")
                    self.labels[axis + "lo"].setText(
                        {
                            "Symmetric": "± error",
                            "Signed": "Δ lower",
                            "Magnitudes": "Down",
                        }.get(mode, "Lower")
                    )
                    if mode != "Symmetric":
                        self.labels[axis + "hi"].setText(
                            {"Signed": "Δ upper", "Magnitudes": "Up"}.get(mode, "Upper")
                        )
                        show.add(axis + "hi")
            self.hint.setText(
                "Bounds are endpoints. Magnitudes are non-negative. Signed uses Δ− ≤ 0 and Δ+ ≥ 0. The interval type and level are supplied by you."
            )
        for k, w in self.rows.items():
            if k not in ("seed", "y2", "x2", "absy", "logy"):
                w.setVisible(k in show)

    def queue(self):
        if not self.busy:
            self.timer.start(240)

    def flush(self):
        if self.timer.isActive():
            self.render()

    def ready(self):
        self.flush()
        if self.r is None:
            self.message.emit("Review the relationship settings before continuing.")
        return self.r is not None

    def render(self):
        if self.busy or self.s is None:
            return
        self.timer.stop()
        self.r = self.row = self.cursor = None
        self.jump.hide()
        if self.selector is not None:
            self.selector.disconnect_events()
            self.selector = None
        self.fig.clear()
        c = self.config()
        self.options(c)
        self.info.clear()
        self.caption.clear()
        self.title.setText(c.title or c.view)
        self.title.setToolTip(self.title.text())
        self.tag.clear()
        self.method.clear()
        try:
            r = calculate(self.s, c)
            self.ax = self.fig.add_subplot()
            _, self.zoom = paint(self.fig, self.ax, r)
            if c.view == "Scatter":
                self.selector = MainSelector(
                    self.ax,
                    self.crop,
                    useblit=True,
                    button=[1],
                    minspanx=5,
                    minspany=5,
                    spancoords="pixels",
                    props={
                        "facecolor": "#79e8d7",
                        "edgecolor": "#b9fff2",
                        "alpha": 0.25,
                        "fill": True,
                    },
                )
            self.problem.clear()
            self.canvas.show()
            self.canvas.draw()
        except Exception as exc:  # noqa: BLE001 - invalidate save and export on any drawing failure
            self.s.pending_edits[18] = c
            self.problem.setText(str(exc))
            self.problem.show()
            self.canvas.hide()
            self.cards.hide()
            self.design.setEnabled(False)
            return
        self.problem.hide()
        self.cards.setVisible(not self.immersive)
        self.design.setEnabled(True)
        self.r = r
        self.s.pending_edits.pop(18, None)
        self.s.relationship = c
        n = len(r.groups)
        self.tag.setText(f"{n} group" + ("s" if n > 1 else ""))
        self.method.setText(
            ("Up to " + c.limit + " per group" if c.sample else "Full sample")
            if c.view == "Scatter"
            else c.step
            if c.view == "Steps"
            else r.meaning
        )
        runs = sum(len(a.paths) for a in r.groups)
        last = (
            ("In zoom", r.inside(r.sampled).sum())
            if r.roi
            else ("Context", len(r.context))
            if c.view == "Scatter"
            else ("Intervals", sum(m.sum() for _, _, m in r.errors.values()))
            if c.view == "Errors"
            else ("Runs", runs)
        )
        for i, (name, val) in enumerate(
            (
                ("Selected", r.selected.sum()),
                ("Drawable", r.valid.sum()),
                ("Displayed", r.count),
                last,
            )
        ):
            tile = self.tiles.itemAt(i).widget().layout()
            tile.itemAt(0).widget().setText(name)
            tile.itemAt(1).widget().setText(f"{val:,}")
        note = f"{int((r.selected & ~r.valid).sum()):,} selected rows omitted"
        if c.view == "Scatter":
            note = (
                f"{len(r.context):,} excluded rows in grey   ·   " + note
                if c.context
                else note
            )
            if c.sample:
                note += f"   ·   Seed {c.seed}"
        elif c.view == "Errors":
            note += "   ·   " + "   ·   ".join(
                f"{k.upper()} missing {r.count - int(m.sum())}"
                for k, (_, _, m) in r.errors.items()
            )
        elif c.view == "Band" and not c.centre:
            note += "   ·   Bounds only"
        self.caption.setText(note)
        self.caption.setToolTip(note)
        self.info.setText(
            "Click a point to inspect   ·   Drag to magnify"
            if c.view == "Scatter"
            else "Click near a value to inspect its source row"
        )

    def crop(self, start, end):
        c = self.config()
        x1, x2 = sorted((start.xdata, end.xdata))
        y1, y2 = sorted((start.ydata, end.ydata))
        if x1 < x2 and y1 < y2:
            self.load(
                replace(c, inset=True, x1=str(x1), x2=str(x2), y1=str(y1), y2=str(y2))
            )

    def inspect(self, event):
        r = self.r
        if (
            not r
            or event.button != 1
            or event.inaxes is None
            or event.inaxes not in (self.ax, self.zoom)
        ):
            return
        # inset_axes belongs to the main axes. Matplotlib can report the
        # parent as inaxes, so resolve the top viewport in display space.
        ax = (
            self.zoom
            if self.zoom is not None and self.zoom.bbox.contains(event.x, event.y)
            else self.ax
        )
        ids = r.sampled
        if ax is self.zoom:
            ids = ids[r.inside(ids)]
        if not len(ids):
            return
        x = r.x[ids]
        if r.y is None:
            lo, hi, _ = r.errors["y"]
            y = np.clip(event.ydata, lo[ids], hi[ids])
        else:
            y = r.y[ids]
        if r.boxes:
            left, right = r.boxes
            x = np.clip(event.xdata, left[ids], right[ids])
        points = ax.transData.transform(np.column_stack((x, y)))
        dist = np.hypot(points[:, 0] - event.x, points[:, 1] - event.y)
        j = int(np.argmin(dist))
        if dist[j] > 13:
            return
        self.row = i = int(ids[j])
        if self.cursor:
            self.cursor.remove()
        self.cursor = ax.plot(
            x[j],
            y[j],
            marker="o",
            ls="none",
            mec="#ffdf75",
            ms=11,
            mew=1.6,
            mfc="none",
            zorder=9,
        )[0]
        val = f"Row {i + 1:,}   ·   X {r.x[i]:.6g}"
        if r.y is not None:
            val += f"   ·   Y {r.y[i]:.6g}"
        if r.z is not None:
            val += f"   ·   Z {r.z[i]:.6g}"
        for k, (lo, hi, ok) in r.errors.items():
            if ok[i]:
                val += f"   ·   {k.upper()} [{lo[i]:.6g}, {hi[i]:.6g}]"
        self.info.setText(val)
        self.info.setToolTip(val)
        self.jump.show()
        self.canvas.draw_idle()
