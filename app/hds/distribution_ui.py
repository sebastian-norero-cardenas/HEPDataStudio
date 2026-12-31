# SPDX-License-Identifier: GPL-3.0-only
"""Distribution Studio, with one live study and optional comparison snapshots."""

from bisect import bisect_right
from math import isclose

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QWidget,
)

from .figure_tools import FigureTools
from .figure_view import save_as, save_button
from .center import Mark, Title, ViewTab
from .constraint_ui import combo, field, free, small, wrap
from .data import number
from .readouts import ReadoutLabel
from .distribution_plot import BG, SCREEN, draw, short
from .distributions import (
    BANDS,
    BARS,
    NORMS,
    RULES,
    VIEWS,
    Settings,
    calculate,
    default,
    inspect_at,
    snapshot,
)
from .inspector import Chapter, Inspector
from .style import LAV, MINT, SUB, TEXT, btn, font, icon, label, line, stack, symbol


class DistributionPanel(QWidget):
    message = Signal(str)
    switch = Signal(int)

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
        t.addWidget(Mark(17))
        t.addWidget(Title("Distribution Studio"))
        self.tag = ReadoutLabel(12, SUB)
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
            b = ViewTab(v, 17, size=32)
            b.setCheckable(True)
            b.setFont(font(13, True))
            self.views.addButton(b, i)
            t.addWidget(b, 2 if i == 0 else 1)
        self.views.idClicked.connect(self.changed_view)
        l.addWidget(tabs)
        chart, p = stack(True, (12, 11, 12, 8), 6, "card")
        top, t = stack(False, (6, 0, 2, 0), 7)
        self.title = free(label("", 16, TEXT, True, -0.3))
        self.method = free(label("", 12, MINT))
        self.method.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        t.addWidget(self.title, 3)
        t.addWidget(self.method, 2)
        p.addWidget(top)
        self.fig = Figure(facecolor=BG, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.tools = FigureTools(self.canvas, "distribution", self.render, opened=False)
        self.save_figure = save_button(self.save_view)
        t.addWidget(self.save_figure)
        self.tools.style_choice.setFixedWidth(198)
        self.tools.style_choice.setFixedHeight(30)
        t.insertWidget(2, self.tools.style_choice)
        p.addWidget(self.canvas, 1)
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
        self.query = field("")
        self.query.setAccessibleName("Probe x")
        self.query.setPlaceholderText("Probe x")
        self.query.setFixedWidth(109)
        self.query.setToolTip("Enter a threshold or click the figure")
        self.query.editingFinished.connect(self.probe)
        p.addWidget(self.query)
        self.readout = free(label("", 12, SUB))
        p.addWidget(self.readout, 1)
        self.clear = btn("", "reset", "Clear inspection", size=27)
        self.clear.clicked.connect(self.reset_probe)
        p.addWidget(self.clear)
        l.addWidget(self.probes)
        self.side = Inspector(17)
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

        def entry(k, txt, widget):
            row, t = stack(False, 0, 6)
            z = label(txt, 12, SUB)
            z.setBuddy(widget)
            widget.setAccessibleName(txt)
            z.setFixedWidth(76)
            t.addWidget(z)
            t.addWidget(widget, 1)
            g.addWidget(row)
            self.controls[k] = widget
            self.rows[k] = row
            return widget

        def text(k, txt, hint):
            w = entry(k, txt, field(""))
            w.setPlaceholderText(hint)
            w.setToolTip(hint)

        def pair(k1, k2, txt, hints):
            row, t = stack(False, 0, 5)
            name = label(txt, 12, SUB)
            name.setFixedWidth(76)
            t.addWidget(name)
            for k, hint in zip((k1, k2), hints):
                b = field("")
                b.setMinimumWidth(20)
                b.setPlaceholderText(hint)
                b.setAccessibleName(f"{txt} {hint}")
                self.controls[k] = b
                self.rows[k] = row
                t.addWidget(b, 1)
            g.addWidget(row)

        def toggle(k, txt, tip):
            b = btn(txt, kind="tiny", hint=tip, size=29)
            b.setCheckable(True)
            self.controls[k] = b
            self.rows[k] = b
            return b

        self.obs = entry("x", "Variable", combo())
        entry("category", "Category", combo())
        entry("metric", "Measure", combo(BARS))
        entry("weight", "Weight", combo())
        g.addWidget(Chapter("Populations", "distribution", "#5adcf9"))
        grouping = entry("split", "Split by", combo())
        grouping.setAccessibleName("Group by column")
        grouping.setStatusTip("Select the column whose categories define the overlaid samples.")
        text("threshold", "Boundary", "Blank for categories")
        self.splitinfo = wrap()
        g.addWidget(self.splitinfo)
        g.addWidget(line())
        self.heading = small("")
        g.addWidget(self.heading)
        entry("norm", "Scale", combo(NORMS))
        entry("rule", "Binning", combo(RULES))
        text("bins", "Bins", "1 – 2048")
        text("edges", "Edges", "0, 1, 2, 4, 8")
        pair("low", "high", "Bounds", ("Min", "Max"))
        entry("band", "Bandwidth", combo(BANDS))
        text("bandwidth", "Width", "In physical units")
        pair("left", "right", "Domain", ("Min", "Max"))
        self.toggle_rows = []
        for params in (
            (
                ("geo", "Geometric", "Geometric spacing, independent of X scale"),
                ("closed", "Last edge in", "Include the upper edge"),
            ),
            (
                ("errors", "Errors", "One standard error"),
                ("stack", "Stack", "Only additive group yields"),
            ),
            (
                ("logx", "Log X", "Show X on a log axis"),
                ("logy", "Log Y", "Show positive heights on a log axis"),
            ),
        ):
            row, t = stack(False, 0, 5)
            for spec in params:
                t.addWidget(toggle(*spec), 1)
            self.toggle_rows.append((row, [s[0] for s in params]))
            g.addWidget(row)
        self.note = wrap("", SUB)
        g.addWidget(self.note)
        g.addWidget(line())
        g.addWidget(self.tools)
        g.addWidget(Chapter("Figure", "studio", "#f6a677"))
        text("title", "Title", "Automatic")
        text("xlabel", "Axis label", "Use column name")
        g.addWidget(line())
        g.addWidget(Chapter("Compare studies", "match", "#dc9fec"))
        self.compare = combo()
        self.compare.setAccessibleName("Compare studies with matching fields")
        g.addWidget(self.compare)
        row, t = stack(False, 0, 5)
        self.pin = btn(
            " Add copy",
            "plus",
            "Freeze a copy of the selected study with its filters",
            "border",
            30,
        )
        self.unpin = btn(
            " Remove", "trash", "Remove last comparison copy", "border", 30
        )
        self.pin.clicked.connect(self.pin_study)
        self.unpin.clicked.connect(self.unpin_study)
        t.addWidget(self.pin, 1)
        t.addWidget(self.unpin, 1)
        g.addWidget(row)
        self.pinned = wrap()
        g.addWidget(self.pinned)
        self.reset = btn(
            " Reset view",
            "reset",
            "Keep selections, remove comparison copies and reset display",
            "border",
        )
        self.reset.clicked.connect(self.reset_view)
        g.addWidget(self.reset)
        g.addStretch()
        for key, w in self.controls.items():
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda _, k=key: self.change(k))
            elif isinstance(w, QLineEdit):
                w.textEdited.connect(self.pending)
                w.editingFinished.connect(self.flush)
            else:
                w.clicked[bool].connect(lambda _, k=key: self.change(k))
        self.cursor = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "save_figure"):
            wide = self.width() - (self.side.width() if not self.side.isHidden() else 0) >= 660
            self.save_figure.setText(" Save figure…" if wide else "")
            self.save_figure.setFixedWidth(130 if wide else 30)
            self.tools.style_choice.setFixedWidth(198 if wide else 183)

    def save_view(self):
        if self.ready():
            return save_as(self.canvas, self.fig, name="distribution")

    def choose(self, i):
        if not self.busy and i >= 0:
            self.switch.emit(i)

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.cards.setVisible(not self.immersive)
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))

    def show_study(self, s, studies, names, current):
        self.timer.stop()
        self.busy = True
        if self.s is not s:
            self.reset_probe()
        self.s = s
        self.studies = studies
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(current)
        self.other_studies = [(i, name) for i, name in enumerate(names) if i != current]
        self.cut.setEnabled(bool(s.src.numeric.width))
        filters = ("No filters applied" if not s.cuts else
                   "1 active filter" if len(s.cuts) == 1 else f"{len(s.cuts)} active filters")
        self.summary.setText(f"{len(s.ids):,} / {s.src.size:,} rows    ·    {filters}")
        self.summary.setToolTip("\n".join(f"{v.name} {v.op} {v.text}" for v in s.cuts))
        if s.distribution is None:
            s.distribution = default(s)
        self.load(s.pending_edits.get(17, s.distribution))
        self.side.area.verticalScrollBar().setValue(0)

    def load(self, c):
        self.busy = True
        self.views.button(VIEWS.index(c.view)).setChecked(True)
        for k, empty in [
            ("x", None),
            ("split", "Single sample"),
            ("category", "Per population"),
            ("weight", "Unit weights"),
        ]:
            w = self.controls[k]
            w.clear()
            if empty:
                w.addItem(empty, "")
            for key in (
                self.s.src.numeric.columns
                if k in ("x", "weight")
                else self.s.src.raw.columns
            ):
                w.addItem(key, key)
            val = getattr(c, k)
            if val and w.findData(val) < 0:
                w.addItem("Missing · " + val, val)
            w.setCurrentIndex(max(0, w.findData(val)))
        for k, w in self.controls.items():
            if k in ("x", "split", "category", "weight"):
                continue
            if isinstance(w, QComboBox):
                w.setCurrentText(getattr(c, k))
            elif isinstance(w, QLineEdit):
                w.setText(getattr(c, k))
                w.setCursorPosition(0)
            else:
                w.setChecked(getattr(c, k))
        self.busy = False
        self.query.clear()
        self.render()

    def config(self):
        def get(k, w):
            if k in ("x", "split", "category", "weight"):
                return w.currentData() or ""
            if isinstance(w, QComboBox):
                return w.currentText()
            if isinstance(w, QLineEdit):
                return w.text()
            return w.isChecked()

        return Settings(
            view=VIEWS[self.views.checkedId()],
            **{k: get(k, w) for k, w in self.controls.items()},
        )

    def pending(self):
        if self.busy:
            return
        self.timer.start(420)
        self.save.setEnabled(False)
        self.s.pending_edits[17] = self.config()

    def flush(self):
        if self.timer.isActive():
            self.render()

    def ready(self):
        self.flush()
        if self.r is None:
            self.message.emit("Check the distribution settings before continuing.")
        return self.r is not None

    def reset_view(self):
        self.s.comparisons = ()
        self.load(default(self.s))

    def comparison_choices(self, c):
        # Compare schemas, not values. The population checks run on the actual
        # frozen selection only when the user requests a copy.
        numeric, fields = set(), set()
        if c.view != "Bars" or c.metric == "Mean":
            numeric.add(c.x)
        if c.weight and (c.view != "Bars" or c.metric != "Count"):
            numeric.add(c.weight)
        if c.split:
            (numeric if c.threshold.strip() else fields).add(c.split)
        if c.view == "Bars" and c.category:
            fields.add(c.category)
        prior = self.compare.currentData()
        self.compare.clear()
        for i, title in self.other_studies:
            src = self.studies[i].src
            if numeric.issubset(src.numeric.columns) and fields.issubset(src.raw.columns):
                self.compare.addItem(title, i)
        enabled = bool(self.compare.count())
        if enabled:
            # After a placeholder Qt can keep the index at -1 even with one match.
            self.compare.setCurrentIndex(max(0, self.compare.findData(prior)))
        self.compare.setEnabled(enabled)
        self.compare.setPlaceholderText("No matching study" if self.other_studies else "One study open")
        self.pin.setEnabled(enabled and len(self.s.comparisons) < 5)
        if enabled:
            return ("Remove a copy to add another." if len(self.s.comparisons) >= 5
                    else "Add a copy with the current filters frozen.")
        if not self.other_studies:
            return "Use Split by for this file. Open a second study to add a copy."
        required = ", ".join(sorted(filter(None, numeric | fields)))
        return f"Open a study with matching fields ({required}) or change Split by."

    def pin_study(self):
        if self.compare.currentIndex() < 0 or len(self.s.comparisons) >= 5:
            return
        from copy import copy
        from .distributions import populations

        proposed = copy(self.s)
        proposed.comparisons += (snapshot(self.studies[self.compare.currentData()]),)
        try:
            populations(proposed, self.config())
        except ValueError as error:
            self.pinned.setText(str(error))
            return
        self.s.comparisons = proposed.comparisons
        self.render()

    def unpin_study(self):
        self.s.comparisons = self.s.comparisons[:-1]
        self.render()

    def change(self, key):
        if self.busy:
            return
        if key == "norm" and self.controls["norm"].currentText() != "Yield":
            self.controls["stack"].setChecked(False)
        if key == "split":
            self.controls["threshold"].clear()
            self.controls["title"].clear()
        if key == "category":
            self.controls["title"].clear()
        if key == "x":
            for k in ("xlabel", "low", "high", "left", "right", "title", "edges"):
                self.controls[k].clear()
        self.render()

    def changed_view(self, i):
        self.render()

    def show_options(self, c):
        axis = self.s.label(c.x) if c.x else "x"
        for key, desc in (("low", "Lower histogram bound"), ("high", "Upper histogram bound"),
                          ("left", "Lower density bound"), ("right", "Upper density bound"),
                          ("bandwidth", "Kernel width"), ("edges", "Bin edges")):
            self.controls[key].setAccessibleName(f"{desc} for {axis}")
        self.query.setAccessibleName(f"Probe position for {axis}")
        if c.split:
            self.controls["threshold"].setAccessibleName(f"Split threshold for {self.s.label(c.split)}")
        h = c.view == "Histogram"
        b = c.view == "Bars"
        smooth = c.view in ("KDE", "Violin")
        yes = {"title", "split"}
        if c.split and c.split in self.s.src.numeric.columns:
            yes.add("threshold")
        if not b or c.metric == "Mean":
            yes.update(["x", "xlabel"])
        if (not b or c.metric != "Count") and (
            c.view not in ("Box", "Violin") or c.weight
        ):
            yes.add("weight")
        if b:
            yes.update(["category", "metric"])
            if c.metric != "Mean":
                yes.add("errors")
        if h:
            yes.update(["norm", "rule", "closed", "stack", "logy", "errors"])
            if c.rule == "Manual":
                yes.add("edges")
            else:
                yes.update(["low", "high", "geo"])
            if c.rule == "Fixed":
                yes.add("bins")
        if h or c.view in ("KDE", "CDF", "Tail"):
            yes.add("logx")
        if smooth:
            yes.add("band")
            if c.band == "Fixed":
                yes.add("bandwidth")
            if c.view == "KDE":
                yes.update(["left", "right"])
        for k, w in self.rows.items():
            w.setVisible(k in yes)
        for row, keys in self.toggle_rows:
            row.setVisible(bool(yes.intersection(keys)))
        self.splitinfo.setVisible(bool(c.split))
        self.splitinfo.setText(
            "Below vs. at or above the boundary."
            if c.threshold.strip()
            else "One population per category, up to six."
        )
        self.heading.setText(
            {
                "Histogram": "HISTOGRAM",
                "KDE": "GAUSSIAN KERNEL",
                "Bars": "CATEGORIES",
                "Violin": "VIOLIN DENSITY",
                "Box": "QUARTILES",
            }.get(c.view, "EMPIRICAL PROBABILITY")
        )
        self.note.setText(
            {
                "Histogram": "Errors include the covariance with the in-range total."
                if c.norm != "Yield"
                else "Independent events. Errors use the square root of the sum of squared weights.",
                "KDE": "Scott and Silverman use effective sample size. Domain limits crop the curve only. Circles mark grid maxima.",
                "CDF": "Right-continuous steps include values equal to the threshold.",
                "Tail": "Strict exceedance excludes values equal to the threshold.",
                "Box": "Unit weights. Whiskers end at observed values within 1.5 IQR. Circles mark outliers.",
                "Violin": "Unit weights. Each density has the same maximum width. Bars mark quartiles and observed extremes.",
                "Bars": "Means exclude missing values. An undefined mean is marked n/a."
                if c.metric == "Mean"
                else "Missing categories remain separate from literal text labels.",
            }[c.view]
        )
        self.unpin.setEnabled(bool(self.s.comparisons))
        hint = self.comparison_choices(c)
        self.compare.setAccessibleDescription(hint)
        self.pinned.setText(
            "\n".join(
                f"{j} · {t.src.path.name}  ({len(t.ids):,})"
                for j, t in enumerate(self.s.comparisons, 2)
            )
            + ("\n" if self.s.comparisons else "") + hint
        )
        self.query.setVisible(c.view not in ("Box", "Violin", "Bars"))
        self.probes.setVisible(c.view not in ("Box", "Violin"))
        self.title.setText(
            short(
                c.title.strip()
                or (c.category if b and c.category else c.x or c.metric),
                56,
            )
        )
        self.title.setToolTip(c.title or c.x)

    def render(self):
        if self.busy or not self.s:
            return
        self.timer.stop()
        c = self.config()
        self.show_options(c)
        old = self.r.cfg if self.r is not None else None
        probe = ""
        if (old is not None and old.x == c.x and self.cursor is not None
                and c.view in ("Histogram", "KDE", "CDF", "Tail") and old.view != "Bars"):
            probe = self.query.text().strip()
        self.r = None
        self.cursor = None
        self.query.clear()
        while self.tiles.count():
            w = self.tiles.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        try:
            r = calculate(self.s, c)
            self.ax = draw(self.fig, r, standard=self.tools.standard)
            if c.title.strip():
                self.ax.set_title(short(c.title, 68), color="#e2e9fa", parse_math=False)
            self.tools.rendered()
            self.canvas.draw()
        except (
            ValueError,
            ArithmeticError,
            TypeError,
            IndexError,
            RuntimeError,
        ) as exc:
            self.s.pending_edits[17] = c
            self.problem.setText("Check settings\n\n" + str(exc))
            self.problem.show()
            self.canvas.hide()
            self.save_figure.setEnabled(False)
            self.tools.setEnabled(False)
            self.save.setEnabled(False)
            self.tag.clear()
            self.method.clear()
            self.caption.clear()
            self.readout.clear()
            self.message.emit(
                "Distribution needs attention. Adjust settings or use Reset view."
            )
            return
        self.s.distribution = c
        self.s.pending_edits.pop(17, None)
        self.r = r
        self.save.setEnabled(True)
        self.problem.hide()
        self.canvas.show()
        self.save_figure.setEnabled(True)
        self.tools.setEnabled(True)
        count = f"{r.selected:,} " + ("entries" if self.s.comparisons else "selected")
        tag = count + ("   ·   No filters applied" if not self.s.cuts and not self.s.comparisons else "")
        self.tag.present(tag, count, f"{r.selected:,}",
                         exact=f"{tag} · {1 + len(self.s.comparisons)} studies · {r.omitted:,} omitted")
        self.method.setText(
            {
                "Histogram": f"{c.norm}   /   {c.rule}",
                "KDE": "Gaussian   /   " + c.band,
                "CDF": "Empirical   /   ≤ x",
                "Tail": "Empirical   /   > x",
                "Box": "Linear   /   1.5 IQR",
                "Violin": "Peak width   /   " + c.band,
                "Bars": c.metric,
            }[c.view]
        )
        text = {
            "Histogram": "Independent in-range totals"
            if c.norm != "Yield"
            else "Independent events",
            "KDE": "Area shown is the Gaussian probability inside the displayed domain",
            "CDF": "P(X ≤ x)    ·    All ties enter at their observed value",
            "Tail": "P(X > x)    ·    Ties at the threshold are excluded",
            "Box": "Median and interquartile range    ·    All outliers retained",
            "Violin": "Equal peak widths    ·    Circle marks the sample median",
            "Bars": "Click a category to inspect its value and valid count",
        }[c.view]
        if c.view == "Histogram":
            if c.norm == "Density":
                text = "Area = 1 per sample"
            elif c.norm == "Fraction":
                text = "Fractions sum to 1 per sample"
            width = r.edges[1] - r.edges[0]
            uniform = all(isclose(b - a, width, rel_tol=1e-10)
                          for a, b in zip(r.edges, r.edges[1:]))
            bin_label = f"Width {width:.6g}" if uniform else "Variable widths"
            text += f"    ·    {len(r.edges) - 1} bins    ·    {bin_label}    ·    " + (
                "Last edge included" if c.closed else "Last edge excluded"
            )
        if r.omitted:
            text = f"{r.omitted:,} omitted    ·    " + text
        self.caption.setText("  " + text)
        self.caption.setToolTip(text)
        for i, a in enumerate(r.samples):
            tint = SCREEN[i]
            if self.tools.standard:
                from matplotlib import rcParamsDefault
                tint = rcParamsDefault["axes.prop_cycle"].by_key()["color"][i]
            info = a.info
            card, q = stack(True, (12, 8, 12, 9), 4, "dist")
            card.setStyleSheet(
                f"QFrame#dist{{background:#151a28;border:1px solid #2b3244;border-left:3px solid {tint};border-radius:7px}}"
            )
            name = free(label(a.name, 12, tint, True))
            name.setToolTip(a.name)
            q.addWidget(name)
            if c.view == "Histogram":
                extra = f"{info['used']:,} in range   ·   ↓ {info['under']:,}   ↑ {info['over']:,}"
                if c.weight:
                    extra = f"Σw {info['inside_sumw']:.5g}   ·   ↓ {info['under']:,}   ↑ {info['over']:,}"
            elif c.view in ("Box", "Violin"):
                extra = f"Median {info['median']:.5g}   ·   IQR {info['q3'] - info['q1']:.5g}"
            elif c.view == "KDE":
                extra = f"h  {info['bandwidth']:.4g}     ·     Area  {info['domain_mass']:.3%}"
            elif c.view == "Bars":
                extra = f"{info['valid']:,} valid   ·   {info['categories']} categories"
            else:
                extra = f"{info['knots']:,} distinct   ·   Σw {info['sumw']:.6g}"
            row, t = stack(False, 0, 9)
            t.addWidget(label(f"{info['n']:,}", 19, TEXT, True))
            if len(r.samples) <= 2:
                t.addWidget(free(label(extra, 12, SUB)), 1)
            else:
                t.addStretch()
            q.addWidget(row)
            card.setToolTip(
                a.name
                + "\n"
                + extra
                + "\n"
                + "\n".join(f"{k}   {v}" for k, v in info.items())
            )
            self.tiles.addWidget(card, 1)
        self.reset_probe()
        if probe:
            self.query.setText(probe)
            self.probe()
        self.message.emit(
            "Distributions   ·   Ctrl+L for a cut    ·    Ctrl+S to save    ·    Ctrl+E to export values and figures"
        )

    def reset_probe(self):
        self.query.clear()
        if self.cursor is not None:
            self.cursor.remove()
            self.cursor = None
            self.canvas.draw_idle()
        self.readout.setText(
            "Click a category for details"
            if self.r and self.r.cfg.view == "Bars"
            else "Click the plot or enter a value to inspect all populations"
        )
        self.readout.setToolTip("")

    def pick(self, e):
        if (
            self.tools.toolbar.mode or not self.r or e.button != 1
            or e.inaxes != self.ax
            or e.xdata is None
            or self.r.cfg.view in ("Box", "Violin")
        ):
            return
        self.query.setText(repr(float(e.xdata)))
        self.probe()

    def probe(self):
        if not self.r:
            return
        text = self.query.text()
        self.reset_probe()
        if not text:
            return
        self.query.setText(text)
        try:
            x = number(text)
            if self.r.cfg.view == "Bars":
                x = round(x)
            lines = [f"{a.name}    {inspect_at(self.r, a, x)}" for a in self.r.samples]
            if self.r.cfg.view == "Histogram":
                edges = self.r.edges
                last = len(edges) - 2
                idx = bisect_right(edges, x) - 1
                if self.r.cfg.closed and x == edges[-1]:
                    idx = last
                if 0 <= idx <= last:
                    end = "]" if self.r.cfg.closed and idx == last else ")"
                    lines.insert(0, f"[{edges[idx]:.7g}, {edges[idx + 1]:.7g}{end}")
        except (ValueError, OverflowError) as e:
            self.readout.setText(str(e))
            return
        self.readout.setText("       /       ".join(lines))
        self.readout.setToolTip("\n".join(lines))
        if self.ax.get_xlim()[0] <= x <= self.ax.get_xlim()[1]:
            self.cursor = self.ax.axvline(
                x, color="#404450" if self.tools.standard else "#c4d6ff",
                lw=0.95, ls="--", gid="hds-probe",
            )
            self.canvas.draw_idle()
