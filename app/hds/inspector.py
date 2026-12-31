# SPDX-License-Identifier: GPL-3.0-only
"""Shared right-hand inspectors. The editors own their inputs and scientific state."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetrics, QLinearGradient, QPen
from PySide6.QtWidgets import QFrame, QMessageBox, QScrollArea, QSizePolicy, QVBoxLayout

from . import appearance
from .appearance import pigment
from .navigation import (
    CENTER, GROUPS, Element, SectionSurface, box, color, glyph, ink, painter, string,
)
from .style import font, icon, stack

PAGES = {
    i: (name, key, tint)
    for entries in GROUPS.values()
    for i, name, _, key, tint in entries
}

PAGES[22] = ("Quick start", "welcome", "#7fe3d4")

DESCRIPTIONS = (
    "Axes & selection",
    "Source & selection",
    "Types & selection",
    "Binning & selection",
    "Series & ratios",
    "Variables & cuts",
    "Columns & formulas",
    "Sources & join keys",
    "Cuts & projection",
    "Figure settings",
    "Page & panels",
    "Data & fit model",
    "Likelihood settings",
    "Tests & projection",
    "Scenario settings",
    "Plan the next batch",
    "Rounds & responses",
    "Samples & binning",
    "Mapping & labels",
    "Rules & logic",
    "Publication & theme",
    "Study controls",
    "Start with your data",
)


class ThemeButton(Element):
    """A workspace action, independent of the panel's disclosure state."""

    def __init__(self, header):
        super().__init__("", "")
        self.setParent(header)
        self.setFixedSize(34, 34)
        self.clicked.connect(self.switch)
        self.navigate.connect(lambda step: self.focusNextPrevChild(step > 0))
        appearance.on_change(self.refresh)
        self.refresh()

    def refresh(self):
        self.target = "Dark" if appearance.light() else "Light"
        action = f"Switch to {self.target.lower()} theme"
        self.setAccessibleName(action)
        self.setToolTip(action + "   ·   Ctrl+Shift+M")
        self.update()

    def switch(self):
        try:
            appearance.apply(self.target, appearance.current()[1])
        except OSError as error:
            QMessageBox.warning(self, "Workspace theme", str(error))

    def paintEvent(self, event):
        p = painter(self)
        fg = ink("#ffd18b", "#5141af")
        over = self.underMouse() or self.hasFocus()
        box(
            p, QRectF(1, 1, 32, 32), color(fg, 42 if over else 18),
            color(fg, 120 if over else 52), 10,
        )
        glyph(p, ink("sun", "moon"), fg, 17, 17, 18 if self.isDown() else 20)
        self.end(p)


class InspectorHeader(Element):
    """A visible, keyboard-operable handle even when the controls are folded."""

    def __init__(self):
        super().__init__("", "")
        self.setCheckable(True)
        self.setFixedHeight(62)
        self.page = 0
        self.detail = ""
        self.theme = ThemeButton(self)
        self.navigate.connect(lambda step: self.focusNextPrevChild(step > 0))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isChecked():
            self.theme.move((self.width() - 34) // 2, 8)
        else:
            self.theme.move(self.width() - 74, (self.height() - 34) // 2)

    def describe(self, page, detail=""):
        self.page = page
        name, self.key, self.tint = PAGES[page]
        self.detail = detail or DESCRIPTIONS[page]
        self.setText("Study controls" if page == 21 else name)
        verb = "Show" if self.isChecked() else "Collapse"
        self.setAccessibleName(f"{verb} {name} controls")
        self.setToolTip(self.accessibleName() + "   ·   Ctrl+J")
        self.update()

    def paintEvent(self, event):
        p = painter(self)
        w, h = self.width(), self.height()
        fg = pigment(self.tint)
        dark = ink("#eef2ff", "#182a46")
        sub = ink("#a3b2cc", "#546581")
        compact = self.isChecked()
        grad = QLinearGradient(0, 0, 0 if compact else w, h if compact else 0)
        grad.setColorAt(0, color(fg, 33 if self.underMouse() else 20))
        grad.setColorAt(1, color(fg, 2))
        p.fillRect(self.rect(), grad)
        p.setPen(QPen(color(fg, 32)))
        p.drawLine(0, h - 1, w, h - 1)
        if compact:
            p.translate(0, 42)
            h -= 42
            glyph(p, "left", sub, w / 2, 22, 19)
            box(p, QRectF((w - 32) / 2, 47, 32, 32), color(fg, 21), None, 9)
            glyph(p, self.key, fg, w / 2, 63, 21)
            p.translate(w / 2, 96)
            p.rotate(90)
            string(p, 0, -12, max(1, h - 105), 24, self.text(), 13, fg, True, 0.25)
            p.resetTransform()
        else:
            cy = h / 2
            box(p, QRectF(14, cy - 17, 34, 34), color(fg, 20), color(fg, 22), 10)
            glyph(p, self.key, fg, 31, cy, 22)
            title_width = w - 140
            string(p, 58, cy - 21, title_width, 23, self.text(), 15, dark, True, -0.32)
            string(p, 58, cy + 1, title_width, 19, self.detail, 12, sub)
            over = self.underMouse() and not self.theme.underMouse()
            if over:
                box(p, QRectF(w - 35, cy - 13, 26, 26), color(fg, 24))
            glyph(p, "right", fg if over else sub, w - 22, cy, 17)
        self.end(p)


class Inspector(QFrame):
    """One shared shell around either a scrolling or a fixed editor layout."""

    def __init__(self, page, pad=0, gap=0):
        super().__init__()
        self.setObjectName("inspectorRail")
        self.rail_width = 288
        self.folded = set()
        self.suspended = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.header = InspectorHeader()
        v.addWidget(self.header)
        self.body, self.form = stack(True, pad, gap)
        self.body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        v.addWidget(self.body, 1)
        self.header.toggled.connect(self.set_folded)
        self.context(page)

    def context(self, page):
        if page in PAGES:
            self.header.describe(page)
            self.header.setChecked(page in self.folded)
            self.setAccessibleName(PAGES[page][0] + " controls")

    def scroller(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.form.addWidget(scroll, 1)
        self.area = scroll
        return scroll

    def set_panel_width(self, width):
        self.rail_width = width
        self.setFixedWidth(
            0 if self.suspended else 48 if self.header.isChecked() else width
        )

    def suspend(self, value):
        # Preserve the page's fold choice and its independent F11 state.
        self.suspended = value
        self.header.setVisible(not value)
        self.body.setVisible(not value and not self.header.isChecked())
        self.set_panel_width(self.rail_width)

    def set_folded(self, folded):
        header = self.header
        if folded:
            self.folded.add(header.page)
        else:
            self.folded.discard(header.page)
        header.describe(header.page, header.detail)
        self.body.setVisible(not folded and not self.suspended)
        self.set_panel_width(self.rail_width)
        self.adapt()

    def adapt(self):
        if self.header.isChecked():
            self.header.setMinimumHeight(0)
            self.header.setMaximumHeight(16777215)
            self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        else:
            self.header.setFixedHeight(52 if self.height() < 701 else 62)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adapt()


class Chapter(Element):
    """A labelled section. May toggle a group without editing its inputs."""

    def __init__(self, name, key, tint, *, count="", fold=False):
        super().__init__(name, name)
        self.key, self.tint = key, tint
        self.count = str(count)
        self.status = ""
        self.setCheckable(fold)
        self.setFixedHeight(41 if fold else 27)
        if not fold:
            self.setCursor(Qt.ArrowCursor)
            self.setFocusPolicy(Qt.NoFocus)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
        else:
            self.navigate.connect(lambda step: self.focusNextPrevChild(step > 0))

    def paintEvent(self, event):
        p = painter(self)
        w, h = self.width(), self.height()
        tint = pigment(self.tint)
        fg = ink("#e7ecf8", "#20344e")
        sub = ink("#a2b1cd", "#526681")
        if self.isCheckable():
            opened = self.isChecked()
            over = self.underMouse()
            if over:
                box(
                    p,
                    QRectF(0.5, 1, w - 1, h - 2),
                    color(tint, 13),
                    color(tint, 17),
                    9,
                )
            cy = h / 2
            box(p, QRectF(7, cy - 13, 26, 26), color(tint, 23), None, 7)
            glyph(p, self.key, tint, 20, cy, 17)
            end = w - 30
            if self.count and not (self.status and self.count == "0"):
                span = 10 + 8 * len(self.count)
                end -= span + 5
                box(p, QRectF(end, cy - 10, span, 20), color(tint, 18), None, 6)
                string(p, end, 0, span, h, self.count, 11, tint, True, 0, CENTER)
            if self.status and end >= 165:
                string(p, 90, 0, end - 93, h, self.status, 11, sub, False, 0, CENTER)
                end = 90
            string(
                p,
                42,
                0,
                end - 43,
                h,
                self.text(),
                13,
                tint if opened else fg,
                True,
                -0.2,
            )
            glyph(
                p,
                "down" if opened else "right",
                tint if opened else sub,
                w - 15,
                cy,
                15,
            )
        else:
            glyph(p, self.key, tint, 10, h / 2, 17)
            string(p, 26, 0, w - 27, h, self.text(), 13, fg, True, -0.15)
        self.end(p)


def disclosure(
    layout, name, key, tint, count="", *, opened=False, gap=7, pad=(8, 6, 8, 9), action=None
):
    """Wrap a set of controls, retaining state when toggled."""
    head = Chapter(name, key, tint, count=count, fold=True)
    group = SectionSurface(None, header=True)
    layout.addWidget(group)
    if action is not None:
        strip, pair = stack(False, (0, 0, 6, 0), 3)
        pair.addWidget(head, 1)
        pair.addWidget(action)
        group.body.addWidget(strip)
    else:
        group.body.addWidget(head)
    child, form = stack(True, pad, gap)
    group.body.addWidget(child)

    def expand(on):
        group.tint = tint if on else None
        child.setVisible(on)
        group.update()

    head.setChecked(opened)
    expand(opened)
    head.toggled.connect(expand)
    return head, form


class ToolRow(Element):
    """Launch the original tool. Its icon and tooltip are shared with Ctrl+K."""

    def __init__(self, text, image, hint, *, tint):
        super().__init__(text.strip(), hint)
        self.setAccessibleName(self.text().replace("&&", "&"))
        self.setAccessibleDescription(hint)
        self.setFixedHeight(32)
        self.key, self.tint = image, tint
        self.setIcon(icon(image, tint, 20))
        self.navigate.connect(lambda step: self.focusNextPrevChild(step > 0))

    def paintEvent(self, event):
        p = painter(self)
        w, h = self.width(), self.height()
        fg = pigment(self.tint)
        over = self.underMouse() or self.hasFocus()
        if over:
            box(p, QRectF(0.5, 1, w - 1, h - 2), color(fg, 22), None, 7)
        glyph(p, self.key, fg, 17, h / 2, 17)
        name = self.accessibleName()
        size = 13
        if QFontMetrics(font(size)).horizontalAdvance(name) > w - 54:
            size = 12
        if QFontMetrics(font(size)).horizontalAdvance(name) > w - 36:
            size = 11
        arrow = QFontMetrics(font(size)).horizontalAdvance(name) <= w - 55
        string(
            p,
            34,
            0,
            w - (55 if arrow else 36),
            h,
            name,
            size,
            fg if over else ink("#dae1f3", "#273b57"),
        )
        if arrow:
            glyph(
                p, "arrow", fg if over else ink("#7684a3", "#75839e"), w - 12, h / 2, 13
            )
        self.end(p)
