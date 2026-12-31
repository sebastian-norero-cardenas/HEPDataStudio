# SPDX-License-Identifier: GPL-3.0-only
"""The start screen owns navigation choices only. Studies live in the main window."""

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QSizePolicy,
    QWidget,
)

from . import tutorial, reference
from .appearance import pigment
from .recent_studies import RecentStudies
from .center import Mark, Title
from .constraint_ui import free, small, wrap
from .inspector import PAGES, Inspector
from .navigation import accent, box, color, glyph, ink, painter, string
from .style import LAV, MINT, SUB, TEXT, btn, icon, label, line, stack


@dataclass(frozen=True)
class FirstView:
    page: int
    histogram_field: str = ""


DESTINATIONS = {
    1: "Inspect rows, sort values and check the imported fields.",
    2: "Check column types, missing values and numerical ranges.",
    0: "Choose the axes, then look for trends and outliers.",
    3: "Choose a numerical column and set the binning.",
    4: "Add each series with its own X and Y columns.",
    5: "Pick two parameters and a quantity to display.",
    6: "Define a new quantity from the imported columns.",
    7: "Open two data files, then choose matching keys.",
    8: "Define a region and inspect the selected rows.",
    9: "Adjust the axes, labels and legend of your figure.",
    10: "Arrange plots on a page and prepare them for export.",
    11: "Choose a column to summarize its distribution or fit a model.",
    12: "Define a likelihood before starting a parameter scan.",
    13: "Connect a limit curve and check the physical units.",
    14: "Vary the assumptions and compare how decisions change.",
    15: "Select two input variables and plan a follow-up scan.",
    16: "Organize your parameter scan into successive rounds.",
    17: "Compare distributions for two event selections.",
    18: "Set the axes and examine how two quantities are related.",
    19: "Set up rules and review points with missing evidence.",
    20: "Review the current selection and export its results.",
}


class Hero(QWidget):
    """Decorative event display. No data or random state are consumed."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.setAccessibleName("Welcome to HEP Data Studio")
        self.setMinimumHeight(105)
        self.setMaximumHeight(245)

    def paintEvent(self, _):
        w, h = self.width(), self.height()
        p = painter(self)
        mint = pigment(MINT)
        fg = ink("#f1f4ff", "#102546")
        pad = 8
        compact = w < 660 or h < 146
        center = QPointF(w * 0.792, h * 0.50)
        radius = min(w * 0.125, h * 0.338)
        p.save()
        p.translate(center)
        for j in range(1, 6):
            p.setPen(QPen(color(mint, 22), 0.85))
            p.drawEllipse(QPointF(), radius * j / 5, radius * j / 5)
        for j in range(32):
            a = math.tau * j / 32
            end = QPointF(radius * math.cos(a), radius * math.sin(a))
            p.setPen(QPen(color(mint, 32), 1))
            p.drawLine(end * 0.96, end * 1.04)
        for j in range(47):
            a = j * 2.399963
            mag = radius * (
                0.45
                + (0.51 + 0.49 * math.cos(a + 0.38) ** 2) * (0.3 + ((j * 53) % 41) / 44)
            )
            bend = 0.09 + 0.59 * (j % 7) / 7
            if j % 2:
                bend = -bend

            def xy(t, mag=mag, a=a, bend=bend):
                return QPointF(
                    t * mag * math.cos(a + t * bend) * 1.37,
                    t * mag * math.sin(a + t * bend),
                )

            c = pigment((MINT, "#76c0ff", LAV, "#e698de", "#6be8dc")[j % 5])
            path = QPainterPath(QPointF())
            for n in range(1, 24):
                path.lineTo(xy(n / 23))
            g = QLinearGradient(QPointF(), xy(1))
            g.setColorAt(0, color(c, 188))
            g.setColorAt(0.63, color(c, 160 if j % 3 else 94))
            g.setColorAt(1, color(c, 15))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(g, 1.25 if j % 5 == 1 else 0.8))
            p.drawPath(path)
            p.setPen(Qt.NoPen)
            for t in (0.52, 0.75, 0.93):
                r = 1.1 if j % 3 else 1.8
                p.setBrush(color(c, 217 if t != 0.93 else 146))
                p.drawEllipse(xy(t), r, r)
        for r, opacity in [(14, 21), (7, 45), (3, 255)]:
            p.setBrush(color(fg, opacity))
            p.drawEllipse(QPointF(), r, r)
        p.restore()
        sz = max(21, min(42 if h > 145 else 31, int(w / 22)))
        start = h / 2 - (sz * 1.42)
        string(
            p,
            pad,
            start - 2,
            w * 0.7,
            19,
            "WELCOME  TO",
            11 if compact else 12,
            mint,
            True,
            2.05,
        )
        string(
            p,
            pad,
            start + 18,
            w * 0.69,
            sz + 14,
            "HEP Data Studio",
            sz,
            fg,
            True,
            -0.045 * sz,
        )
        string(
            p,
            pad,
            start + sz + 36,
            w * 0.69,
            24,
            "Start with your data or explore an example.",
            12 if compact else 15,
            ink("#afbdd4", "#4b5e7a"),
        )
        p.end()


class Entry(QAbstractButton):
    def __init__(self, title, detail, key, tint, kind="row"):
        super().__init__()
        self.kind = kind
        self.key = key
        self.tint = tint
        self.describe(title, detail)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)

    def describe(self, title, detail):
        self.setText(title)
        self.detail = detail
        self.setAccessibleName(title)
        self.setAccessibleDescription(detail)
        self.setToolTip(title + "   ·   " + detail)
        self.update()

    def paintEvent(self, _):
        w, h = self.width(), self.height()
        p = painter(self)
        c = pigment(self.tint)
        fg = ink("#f1f4ff", "#142d4b")
        sub = ink("#aebdd5", "#50627b")
        active = self.isChecked()
        hover = self.underMouse() or self.hasFocus()
        drop = self.kind == "drop"
        tile = self.kind in ("mass", "decay", "scan")
        base = ink("#141a28", "#ffffff")
        gradient = QLinearGradient(0, 0, w, h)
        gradient.setColorAt(0, color(c, 39 if hover or active else 19))
        gradient.setColorAt(1, color(c, 20 if hover or active else 4))
        r = QRectF(1, 1, w - 2, h - 2)
        box(p, r, QColor(base), None, 13 if tile or drop else 9)
        box(
            p,
            r,
            gradient,
            color(
                c, 208 if self.hasFocus() else 117 if hover or active or drop else 49
            ),
            13 if tile or drop else 9,
        )
        if tile:
            compact = w < 222 or h < 132
            x = 12 if compact else 18
            plot_h = max(24, h - (70 if compact else 86))
            self.mini(p, c, x, 10, w - 2 * x, plot_h - 6)
            glyph(p, "right", c, w - x - 6, h - 40 if compact else h - 51, 14)
            string(
                p,
                x,
                h - (52 if compact else 66),
                w - 2 * x - 10,
                23,
                self.text(),
                13 if compact else 16,
                fg,
                True,
                -0.28,
            )
            string(
                p,
                x,
                h - (31 if compact else 39),
                w - 2 * x,
                20,
                self.detail,
                11 if compact else 12,
                sub,
            )
        else:
            huge = drop and w >= 665
            x = 23 if huge else 13
            d = 50 if huge else 36 if drop else 29
            cy = h / 2
            box(
                p,
                QRectF(x, cy - d / 2, d, d),
                color(c, 23),
                color(c, 44),
                10 if drop else 7,
            )
            glyph(p, self.key, c, x + d / 2, cy, 26 if huge else 19 if drop else 16)
            x += d + (16 if huge else 10)
            end = 164 if huge else 38
            string(
                p,
                x,
                cy - (28 if huge else 21),
                w - x - end,
                30 if huge else 22,
                self.text(),
                20 if huge else 15 if drop else 13,
                fg if not active else c,
                True,
                -0.4 if drop else -0.18,
            )
            string(
                p,
                x,
                cy + (5 if huge else 1),
                w - x - end,
                21 if huge else 18,
                self.detail,
                13 if huge else 11,
                sub,
            )
            if huge:
                box(p, QRectF(w - 151, cy - 20, 129, 40), QColor(accent()), None, 9)
                string(
                    p,
                    w - 137,
                    cy - 12,
                    97,
                    24,
                    "Open",
                    14,
                    ink("#17132a", "#ffffff"),
                    True,
                )
                glyph(p, "right", ink("#17132a", "#ffffff"), w - 41, cy, 16)
            else:
                glyph(p, "check" if active else "right", c, w - 19, cy, 15)
        p.end()

    def mini(self, p, c, x, y, w, h):
        # Schematic icons for the three study types.
        p.save()
        p.translate(x, y)
        p.setPen(QPen(color(c, 36), 1))
        for j in range(1, 4):
            p.drawLine(QPointF(0, h * j / 4), QPointF(w, h * j / 4))
        for j in range(1, 7):
            p.drawLine(QPointF(w * j / 7, 1), QPointF(w * j / 7, h - 1))
        p.setPen(Qt.NoPen)
        if self.kind in ("mass", "decay"):
            bins = 40 if self.kind == "mass" else 32
            for j in range(bins):
                t = (j + 0.5) / bins
                if self.kind == "mass":
                    v = 0.025 + 0.90 / (1 + ((t - 0.52) / 0.04) ** 2)
                else:
                    v = 0.99 * math.exp(-4.6 * t)
                height = max(1.0, h * v)
                p.fillRect(QRectF(w * j / bins, h - height, max(1, w / bins - 1), height),
                           color(c, 212))
        else:
            p.setBrush(color(c, 224))
            radius = min(2.75, max(1.25, w / 130))
            for j in range(31):
                frac = j / 30
                energy = math.hypot(600 * frac, 139.57)
                p.drawEllipse(QPointF(frac * w, h * (0.93 - 0.86 * (energy - 139.57) / 476.45)),
                              radius, radius)
        p.restore()


class Welcome(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.destination = 1
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.middle, self.col = stack(True, 24, 13)
        layout.addWidget(self.middle, 1)
        top, t = stack(False, 0, 10)
        t.addWidget(Mark(22))
        t.addWidget(Title("Welcome", 19))
        t.addStretch()
        self.help_button = btn(" Help && recovery", "help", "Manual, exercises and recovery   ·   Shift+F1", "border", 34)
        self.help_button.clicked.connect(lambda: window.support())
        t.addWidget(self.help_button)
        self.resume = btn(
            " Resume study", "left", "Return to the previous workspace", "action", 34
        )
        self.resume.clicked.connect(window.leave_welcome)
        t.addWidget(self.resume)
        self.col.addWidget(top)
        self.hero = Hero()
        self.col.addWidget(self.hero, 4)
        self.drop = Entry(
            "Open data or a project",
            "Drop a table, .hds project or .zip result here",
            "upload",
            LAV,
            "drop",
        )
        self.drop.clicked.connect(window.open_dialog)
        self.col.addWidget(self.drop, 2)
        options, h = stack(False, 0, 10)
        self.settings = btn(
            " Import options",
            "sliders",
            "Review delimiter, encoding and column types   ·   Ctrl+I",
            "border",
            35,
        )
        self.settings.clicked.connect(lambda: window.staged("Import"))
        self.project = btn(
            " Open project",
            "folder",
            "Resume a project or published result   ·   Ctrl+Shift+O",
            "border",
            35,
        )
        self.project.clicked.connect(window.open_comparison)
        h.addWidget(self.settings)
        h.addWidget(self.project)
        self.recent = RecentStudies(window, self)
        h.addWidget(self.recent.button)
        h.addStretch()
        self.hint = free(label("Ctrl+O   ·   Data, projects and results", 12, SUB))
        self.hint.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.hint, 1)
        self.col.addWidget(options)
        self.rule = line()
        self.col.addWidget(self.rule)
        title, h = stack(False, 0, 7)
        h.addWidget(Title("Explore synthetic data", 17))
        h.addStretch()
        self.browse = btn(" All examples", "library", "Browse by goal or physics topic", "quiet", 30, 16, MINT)
        self.browse.clicked.connect(window.browse_examples)
        h.addWidget(self.browse)
        if reference.enabled():
            self.more = btn(
                " Suite studies",
                "suite",
                "Open reference studies and tools",
                "quiet",
                30,
                16,
                MINT,
            )
            self.more.clicked.connect(lambda: window.page(21))
            h.addWidget(self.more)
        self.col.addWidget(title)
        tiles, h = stack(False, 0, 11)
        self.examples = []
        for index, (title, detail, key, _) in enumerate(tutorial.OPTIONS):
            tint = (MINT, "#ffbf78", LAV)[index]
            tile = Entry(title, detail, "", tint, key)
            h.addWidget(tile, 1)
            self.examples.append(tile)
            tile.clicked.connect(lambda checked=False, n=index: window.add_study(tutorial.study(n)))
        self.col.addWidget(tiles, 3)
        self.bottom = Entry(
            "Find an analysis tool",
            "Search tools and generated examples   ·   Ctrl+K",
            "search",
            "#81c7ff",
        )
        self.bottom.clicked.connect(window.find_tool)
        self.col.addWidget(self.bottom)
        self.side = Inspector(22)
        layout.addWidget(self.side)
        scroll = self.side.scroller()
        box_, c = stack(True, (13, 16, 13, 12), 7)
        scroll.setWidget(box_)
        c.addWidget(small("AFTER IMPORT"))
        c.addWidget(wrap("Choose where to start with your data.", SUB))
        self.choices = QButtonGroup(self)
        for i, caption in (
            (1, "Browse rows"),
            (2, "Check fields"),
            (3, "View a distribution"),
            (0, "Look for correlations"),
        ):
            title, key, tint = PAGES[i]
            b = Entry(title, caption, key, tint)
            b.setFixedHeight(55)
            b.setCheckable(True)
            self.choices.addButton(b, i)
            c.addWidget(b)
        self.choices.idClicked.connect(self.plan)
        c.addSpacing(7)
        c.addWidget(line())
        c.addSpacing(7)
        c.addWidget(small("FIRST STEPS"))
        self.step = free(label("", 15, MINT, True))
        c.addWidget(self.step)
        self.explain = wrap("", TEXT)
        c.addWidget(self.explain)
        self.demo = btn(
            " Try an example",
            "right",
            "Use an included study in this view",
            "action",
            36,
        )
        self.demo.clicked.connect(self.try_view)
        c.addWidget(self.demo)
        c.addSpacing(8)
        self.guided = QCheckBox("Suggest next steps")
        self.guided.setChecked(True)
        self.guided.setToolTip(
            "Suggest a next view after opening a dataset. You decide whether to follow it."
        )
        c.addWidget(self.guided)
        c.addStretch()
        footer, f = stack(True, (14, 10, 14, 13), 8)
        f.addWidget(line())
        self.filetip = wrap(
            "Use Import options to check the delimiter and column types before loading a file.",
            SUB,
        )
        f.addWidget(self.filetip)
        self.side.form.addWidget(footer)
        self.plan(1)

    def plan(self, i):
        self.destination = i
        name = PAGES[i][0]
        self.choices.setExclusive(False)
        for b in self.choices.buttons():
            b.setChecked(self.choices.id(b) == i)
        self.choices.setExclusive(True)
        self.step.setText(name)
        self.explain.setText(DESTINATIONS[i])
        self.drop.describe(
            "Open data or a project" if i == 1 else "Open files   ·   " + name,
            "Drop a table, .hds project or .zip result here",
        )
        self.demo.setText(" Try " + name if i in (0, 1, 2, 3, 11) else " Browse toy examples")
        self.demo.setToolTip("Explore synthetic data")
        self.demo.setAccessibleName(self.demo.text().strip())
        self.side.area.ensureWidgetVisible(self.choices.button(i) or self.step, 0, 4)

    def try_view(self):
        i = self.destination
        if i in (0, 1, 2, 3, 11):
            self.w.add_study(tutorial.study(1 if i == 0 else 0, i))
            if self.guided.isChecked():
                self.w.next_steps.start()
        else:
            self.w.browse_examples()

    def resizeEvent(self, event):
        self.side.set_panel_width(255 if self.width() < 980 else 294)
        small = self.height() < 710
        pad = 12 if small else 21 if self.width() < 1100 else 27
        self.col.setContentsMargins(pad, pad, pad, pad)
        self.col.setSpacing(6 if small else 14)
        self.bottom.setFixedHeight(50 if small else 66)
        self.hint.setVisible(self.width() >= 1150)
        compact = self.width() < 840
        self.project.setText(" Projects" if compact else " Open project")
        self.settings.setText(" Import" if compact else " Import options")
        self.recent.button.setText(" Recent" if compact else " Recent studies")
        self.filetip.setVisible(self.height() > 700)
        self.drop.setMinimumHeight(65 if small else 92)
        self.drop.setMaximumHeight(123)
        for b in self.examples:
            b.setMinimumHeight(86 if small else 127)
            b.setMaximumHeight(215)
        super().resizeEvent(event)


class NextSteps(QWidget):
    """Optional hint bar. Route explicitly, never launch a fit or change a cut."""

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.study = None
        self.target = 1
        self.setObjectName("nextSteps")
        h = QHBoxLayout(self)
        h.setContentsMargins(13, 5, 9, 5)
        h.setSpacing(8)
        h.addWidget(label("NEXT", 10, MINT, True, 1))
        self.tip = free(label("", 12, SUB))
        h.addWidget(self.tip, 1)
        self.go = btn(" Columns", "columns", "Next suggested view", "action", 28, 15)
        self.go.clicked.connect(lambda: self.w.page(self.target))
        h.addWidget(self.go)
        self.close_hint = btn(
            "", "close", "Dismiss suggestions for this study", "quiet", 26, 13
        )
        self.close_hint.clicked.connect(self.stop)
        h.addWidget(self.close_hint)
        self.hide()

    def start(self):
        self.study = self.w.s
        self.sync()

    def stop(self):
        self.study = None
        self.hide()

    def sync(self, *_):
        w = self.w
        page = w.main.currentIndex()
        if (
            self.study is None
            or w.s is not self.study
            or page not in (0, 1, 2, 3)
            or w.centered is not None
            or (hasattr(w, "guide_btn") and w.guide_btn.isChecked())
        ):
            self.hide()
            return
        if page == 1:
            self.target, txt = 2, "Check field types and missing values."
        elif page == 2 and self.study.y is not None:
            self.target, txt = 3, "Choose a column and inspect its distribution."
        elif page == 3 and self.study.src.numeric.width >= 2:
            self.target, txt = 0, "Choose two axes to look for correlations."
        else:
            self.target, txt = 20, "Review the selected data and export your work."
        title, key, tint = PAGES[self.target]
        self.tip.setText(txt)
        self.tip.setToolTip(txt)
        self.go.setText(" " + title)
        self.go.setToolTip(txt)
        self.go.setAccessibleName("Next view   ·   " + title)
        self.go.setIcon(icon(key, tint, 15))
        self.show()
