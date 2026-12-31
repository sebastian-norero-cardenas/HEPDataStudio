# SPDX-License-Identifier: GPL-3.0-only
"""Contextual walkthroughs for the main workspace. State belongs to this window."""

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from .appearance import pigment
from .center import panel
from .inspector import PAGES
from .locator import Pointer
from .module_guides import GUIDES, WELCOME
from .navigation import box, color, glyph, ink, painter, string
from .style import LAV, SUB, TEXT, btn, font, icon, label, stack


class Indicator(QWidget):
    """Use the same icon and accent color as the current module."""

    def __init__(self):
        super().__init__()
        self.page = 22
        self.index = 0
        self.setFixedWidth(168)

    def paintEvent(self, _):
        p = painter(self)
        name, key, tint = PAGES[self.page]
        tint = pigment(tint)
        cy = self.height() / 2
        box(p, QRectF(1, cy - 17, 34, 34), color(tint, 23), color(tint, 65), 10)
        glyph(p, key, tint, 18, cy, 19)
        string(
            p, 46, cy - 24, 121, 19, name, 13, ink("#f1f4ff", "#1c2b45"), True, -0.25
        )
        phase = ("SET UP", "ANALYZE", "REVIEW")[self.index]
        string(
            p, 46, cy - 6, 121, 18, f"0{self.index + 1}   {phase}", 10, tint, True, 0.7
        )
        for i in range(3):
            box(
                p,
                QRectF(46 + i * 31, cy + 16, 26, 3),
                color(tint, 235 if i <= self.index else 48),
                None,
                1.5,
            )
        p.end()


class ModuleGuide(QWidget):
    """The active page is derived from the stacks, including Results and Suite studies."""

    def __init__(self, host):
        super().__init__()
        self.w = host
        self.pointer = Pointer(host)
        self.positions = {}
        self.page = None
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 0)
        self.card, row = panel(LAV, False, (13, 6, 10, 6), 10)
        outer.addWidget(self.card)
        self.badge = Indicator()
        row.addWidget(self.badge)
        copy, col = stack(True, 0, 1)
        copy.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title = label("", 14, TEXT, True, -0.2)
        self.tip = label("", 13, SUB)
        self.tip.setWordWrap(True)
        for item in (self.title, self.tip):
            item.setTextFormat(Qt.PlainText)
            item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addStretch()
        col.addWidget(self.title)
        col.addWidget(self.tip)
        col.addStretch()
        row.addWidget(copy, 1)
        self.find = btn(
            " Locate",
            "target",
            "Highlight the control without activating it",
            "tiny",
            30,
            15,
        )
        self.prev = btn("", "left", "Previous step   ·   Alt+Left", "tiny", 30, 15)
        self.next = btn(" Next", "right", "Next step   ·   Alt+Right", "action", 30, 15)
        self.next.setFixedWidth(79)
        self.dismiss = btn(
            "", "close", "Close guide and keep this step   ·   F1", "quiet", 28, 14
        )
        for b in (self.find, self.prev, self.next, self.dismiss):
            row.addWidget(b)
        self.find.clicked.connect(self.locate)
        self.prev.clicked.connect(self.back)
        self.next.clicked.connect(self.advance)
        self.dismiss.clicked.connect(self.close_guide)
        self.feedback = QTimer(self)
        self.feedback.setSingleShot(True)
        self.feedback.timeout.connect(self.render)
        for key, button in (("Alt+Left", self.prev), ("Alt+Right", self.next)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(button.click)
        self.setFixedHeight(78)
        self.hide()
        self.toggle = host.guide_btn
        self.toggle.toggled.connect(self.show_guide)
        host.work.currentChanged.connect(self.sync)
        host.main.currentChanged.connect(self.sync)
        host.installEventFilter(self)
        self.sync()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self.pointer.clear()
        return False

    @property
    def index(self):
        return self.positions.get(self.page, 0)

    @property
    def step(self):
        return (WELCOME if self.page == 22 else GUIDES[self.page])[self.index]

    def sync(self, *_):
        w = self.w
        page = (
            22
            if w.in_welcome()
            else 21
            if w.in_suite()
            else 20
            if w.in_results()
            else w.main.currentIndex()
        )
        if page == self.page:
            return
        self.page = page
        name, _, tint = PAGES[page]
        self.toggle.setToolTip("Show or hide the guide for " + name + "   ·   F1")
        self.toggle.setAccessibleName(name + " guide   ·   F1")
        self.toggle.setIcon(icon("help", tint, 15))
        self.card.tint = tint
        self.card.update()
        self.find.setIcon(icon("target", tint, 15))
        self.render()

    def show_guide(self, value):
        self.render()
        self.setVisible(value)
        self.w.next_steps.sync()

    def close_guide(self):
        self.toggle.setChecked(False)

    def back(self):
        if self.index:
            self.positions[self.page] = self.index - 1
            self.render()

    def advance(self):
        if self.index == 2:
            self.positions.pop(self.page, None)
            self.close_guide()
        else:
            self.positions[self.page] = self.index + 1
            self.render()

    def render(self):
        self.feedback.stop()
        self.pointer.clear()
        step = self.step
        self.badge.page, self.badge.index = self.page, self.index
        self.badge.update()
        self.badge.setAccessibleName(
            f"{PAGES[self.page][0]}, step {self.index + 1} of 3"
        )
        self.title.setText(step.title)
        self.tip.setText(step.text)
        self.tip.setToolTip(step.text)
        self.find.setAccessibleName("Locate control for " + step.title)
        self.prev.setEnabled(self.index > 0)
        end = self.index == 2
        self.next.setText(" Done" if end else " Next")
        self.next.setToolTip(
            ("Finish guide" if end else "Next step") + "   ·   Alt+Right"
        )
        self.next.setAccessibleName("Finish guide" if end else "Next step")
        self.next.setIcon(icon("check" if end else "right", self.card.tint, 15))

    def resizeEvent(self, event):
        small = self.width() < 970
        self.badge.setFixedWidth(156 if small else 168)
        self.find.setText("" if small else " Locate")
        self.find.setFixedWidth(30 if small else 84)
        self.tip.setFont(font(12 if small else 13))
        self.card.layout().setSpacing(7 if small else 10)
        super().resizeEvent(event)

    def message(self, text):
        self.tip.setText(text)
        self.feedback.start(3600)

    def locate(self):
        self.render()
        target = self.step.target(self.w)
        # Do not send people to a hidden or disabled destination without a way forward.
        if self.page == 6 and self.index == 2 and not target.isVisible():
            target = self.w.obs.new if self.w.obs.new.isEnabled() else self.w.obs.edit_button
            self.message("Apply an observable first. Then check Issues for undefined values.")
        elif self.page == 12 and self.index == 0 and not target.isEnabled():
            target = self.w.inference.fit_btn
            self.message("Open Statistics, fit a model with free parameters, then return here.")
        elif self.page == 16 and self.index == 1 and not target.isEnabled():
            target = self.w.campaign.rounds
            self.message("Only the latest round with outstanding points can accept responses.")
        elif self.page == 11 and self.index == 2 and self.w.stats.matrix_only:
            target = self.w.stats.back_table
            self.message("Return to Results to access Derived quantities.")
        side = self.w.current_inspector()
        if target is None or not target.isVisible():
            if (
                target is not None
                and side.isAncestorOf(target)
                and self.w.centered is not None
            ):
                self.pointer.point(self.w.center_btn, self.card.tint)
                self.message("Restore the panels with F10, then use Locate again.")
            elif (
                target is not None
                and side.isAncestorOf(target)
                and side.header.isChecked()
            ):
                self.pointer.point(side.header, self.card.tint)
                self.message("Open the right panel with Ctrl+J, then use Locate again.")
            else:
                self.message(
                    "This control is hidden in the current view. Check the active tab or expand its section."
                )
            return
        if not self.pointer.point(target, self.card.tint):
            self.message("Expand this section to see its controls.")
