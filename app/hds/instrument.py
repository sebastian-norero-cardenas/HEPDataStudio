# SPDX-License-Identifier: GPL-3.0-only
"""Shared presentation for study tools. Controls and model state remain in each tool."""

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout,
    QLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .appearance import pigment
from .center import ViewTab, panel
from .inspector import Chapter
from .locator import Pointer
from .navigation import box, color, glyph, ink, painter, string
from .style import SUB, TEXT, btn, font, icon, label, stack
from .tool_guides import GUIDES

GROUPS = (
    ("Events & cuts", "#5ee5ca"),
    ("Sensitivity & limits", "#ffb873"),
    ("Resonance models", "#ff94ae"),
    ("Fits & inference", "#b5a2ff"),
    ("Mass scans", "#76c9ff"),
)


class Heading(QWidget):
    def __init__(self, title, guide):
        super().__init__()
        self.title = title
        self.section, self.tint = GROUPS[guide.section]
        self.key = guide.key
        self.setFixedHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(176)
        self.setToolTip(guide.steps[0].text)
        self.setAccessibleName(self.section + " / " + title)

    def paintEvent(self, _):
        p = painter(self)
        tint = pigment(self.tint)
        box(p, QRectF(1, 3, 40, 40), color(tint, 24), color(tint, 57), 11)
        glyph(p, self.key, tint, 21, 23, 22)
        string(
            p, 53, 0, self.width() - 54, 17, self.section.upper(), 10, tint, True, 1.35
        )
        string(
            p,
            52,
            15,
            self.width() - 53,
            30,
            self.title,
            20,
            ink("#f1f4ff", "#1b2c4a"),
            True,
            -0.52,
        )
        p.end()


class ToolShell(QObject):
    def __init__(self, dialog, title):
        super().__init__(dialog)
        self.spec = spec = GUIDES[title]
        self.tint = GROUPS[spec.section][1]
        self.dialog = dialog
        self.right = None
        self.left = None
        self.focused = False
        self.index = 0
        self.layout = QVBoxLayout(dialog)
        self.layout.setSizeConstraint(QLayout.SetNoConstraint)
        self.layout.setContentsMargins(16, 11, 16, 11)
        self.layout.setSpacing(9)
        self.header = QBoxLayout(QBoxLayout.LeftToRight)
        self.header.setSpacing(9)
        self.layout.addLayout(self.header)
        self.brand, row = stack(False, 0, 7)
        self.heading = Heading(title, spec)
        row.addWidget(self.heading, 1)
        self.header.addWidget(self.brand, 1)
        self.help = btn(
            " Guide",
            "help",
            "Show three steps for this tool   ·   F1",
            "action",
            32,
            16,
            self.tint,
        )
        self.controls = btn(
            "", "rail", "Show or hide controls   ·   Ctrl+J", "tiny", 32, 17, self.tint
        )
        self.focus = btn("", "expand", "Focus on the analysis   ·   F10", "tiny", 32)
        for b in (self.help, self.controls, self.focus):
            b.setCheckable(True)
            row.addWidget(b)
        self.tools, self.actions = stack(False, 0, 6)
        self.header.addWidget(self.tools)
        self.pointer = Pointer(dialog)
        self.feedback = QTimer(self)
        self.feedback.setSingleShot(True)
        self.feedback.timeout.connect(self.restore_tip)
        self.guide, g = panel(self.tint, False, (12, 6, 8, 6), 10)
        self.counter = label("", 12, self.tint, True)
        self.counter.setFixedWidth(91)
        g.addWidget(self.counter)
        copy, col = stack(True, 0, 1)
        copy.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title = label("", 14, TEXT, True, -0.2)
        self.tip = label("", 13, SUB)
        self.tip.setWordWrap(True)
        col.addStretch()
        for item in (self.title, self.tip):
            item.setTextFormat(Qt.PlainText)
            item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            col.addWidget(item)
        col.addStretch()
        g.addWidget(copy, 1)
        self.find = btn(
            " Locate",
            "target",
            "Highlight the control without activating it",
            "tiny",
            30,
            15,
            self.tint,
        )
        self.prev = btn("", "left", "Previous step   ·   Alt+Left", "tiny", 30, 15)
        self.next = btn(" Next", "right", "Next step   ·   Alt+Right", "action", 30, 15)
        self.next.setFixedWidth(79)
        self.dismiss = btn(
            "", "close", "Close guide and keep this step   ·   F1", "quiet", 28, 14
        )
        for b in (self.find, self.prev, self.next, self.dismiss):
            g.addWidget(b)
        self.layout.addWidget(self.guide)
        self.guide.hide()
        self.help.toggled.connect(self.show_guide)
        self.find.clicked.connect(self.locate)
        self.dismiss.clicked.connect(self.help.click)
        for key, button in (("Alt+Left", self.prev), ("Alt+Right", self.next)):
            shortcut = QShortcut(QKeySequence(key), self.guide)
            shortcut.activated.connect(button.click)
        self.prev.clicked.connect(lambda: self.step(self.index - 1))
        self.next.clicked.connect(self.advance)
        self.controls.toggled.connect(self.fold)
        self.focus.toggled.connect(self.enlarge)
        self.step(0)
        self.shortcuts = []
        for key, b in [
            ("F1", self.help),
            ("Ctrl+J", self.controls),
            ("F10", self.focus),
        ]:
            k = QShortcut(QKeySequence(key), dialog)
            k.activated.connect(b.click)
            self.shortcuts.append(k)
        dialog.installEventFilter(self)

    def show_guide(self, visible):
        self.clear_cue()
        self.guide.setVisible(visible)

    def restore_tip(self):
        self.tip.setText(self.spec.steps[self.index].text)

    def clear_cue(self):
        self.pointer.clear()
        self.feedback.stop()
        self.restore_tip()

    def hint(self, control, message):
        if control is not None:
            self.pointer.point(control, self.tint)
        self.tip.setText(message)
        self.feedback.start(3600)

    def locate(self):
        """Point at the next visible control. Never click, edit or change tabs."""
        self.clear_cue()
        target = self.spec.steps[self.index].target(self.dialog)
        if target is not None:
            if target.isVisible():
                if self.pointer.point(target, self.tint):
                    return
            elif self.focused and any(
                panel is not None and panel.isAncestorOf(target)
                for panel in (self.right, self.left)
            ):
                return self.hint(
                    self.focus, "Restore the panels with F10, then use Locate again."
                )
            elif (
                self.controls.isChecked()
                and self.right is not None
                and self.right.isAncestorOf(target)
            ):
                return self.hint(
                    self.controls,
                    "Open the right panel with Ctrl+J, then use Locate again.",
                )
            else:
                panels = getattr(self.dialog, "panels", None)
                if isinstance(panels, QStackedWidget):
                    for i in range(panels.count()):
                        if i != panels.currentIndex() and panels.widget(i).isAncestorOf(
                            target
                        ):
                            tab = self.dialog.tabs.button(i)
                            return self.hint(
                                tab,
                                f"Open {tab.text().strip()}, then use Locate again.",
                            )
        self.hint(
            None, "Check the active tab or expand its section, then use Locate again."
        )

    def step(self, i):
        self.index = i
        self.clear_cue()
        step = self.spec.steps[i]
        self.counter.setText(("01    Set up", "02    Analyze", "03    Review")[i])
        self.title.setText(step.title)
        self.find.setAccessibleName("Locate · " + step.title)
        self.find.setToolTip(
            "Locate · " + step.title + "\nHighlight the control without activating it"
        )
        self.prev.setEnabled(i > 0)
        self.next.setText(" Done" if i == 2 else " Next")
        self.next.setAccessibleName("Finish guide" if i == 2 else "Next step")
        self.next.setIcon(icon("check" if i == 2 else "right", self.tint, 14))

    def advance(self):
        if self.index < 2:
            self.step(self.index + 1)
        else:
            self.help.setChecked(False)
            self.step(0)

    def fold(self, value):
        self.clear_cue()
        if self.focused:
            self.focus.setChecked(False)
        if self.right is not None:
            self.right.setVisible(not value)
        self.controls.setToolTip(
            ("Show" if value else "Hide") + " controls   ·   Ctrl+J"
        )

    def enlarge(self, on):
        self.clear_cue()
        self.focused = on
        self.focus.setIcon(icon("collapse" if on else "expand", self.tint, 17))
        self.focus.setToolTip(
            ("Restore panels" if on else "Focus on the analysis") + "   ·   F10"
        )
        if self.right is not None:
            self.right.setVisible(not on and not self.controls.isChecked())
        if self.left is not None:
            self.left.setVisible(not on)
        self.controls.setEnabled(not on)

    def eventFilter(self, w, e):
        if e.type() in (QEvent.Resize, QEvent.Show):
            need = (
                self.tools.sizeHint().width()
                + QFontMetrics(font(20, True, -0.52)).horizontalAdvance(
                    self.heading.title
                )
                + 258
            )
            stacked = w.width() < need
            self.header.setDirection(
                QBoxLayout.TopToBottom if stacked else QBoxLayout.LeftToRight
            )
            self.header.setStretch(0, 0 if stacked else 1)
            self.header.setSpacing(4 if stacked else 10)
            small = w.height() < 715
            narrow = w.width() < 1000
            self.title.setVisible(not (small or narrow))
            self.tip.setFont(font(12 if small or narrow else 13))
            self.find.setText("" if narrow else " Locate")
            self.find.setFixedWidth(30 if narrow else 84)
            self.guide.layout().setSpacing(7 if narrow else 10)
            self.layout.setContentsMargins(
                *((9, 6, 9, 6) if small else (16, 11, 16, 11))
            )
            self.layout.setSpacing(6 if small else 9)
        elif e.type() == QEvent.KeyPress and e.key() == Qt.Key_Escape:
            if self.focused:
                self.focus.setChecked(False)
                return True
            if self.help.isChecked():
                self.help.setChecked(False)
                return True
        return False

    def place(self, row, side, controls):
        self.right = side
        controls.setObjectName("toolControls")
        row.addWidget(side)

    def section(self, title):
        return Chapter(title, self.spec.key, self.tint)

    def tab(self, text, key=None):
        return ViewTab(text, None, key=key, tint=self.tint, size=33)


def workbench(dialog, title, size):
    dialog.setWindowTitle(title + "   ·   HEP Data Studio")
    available = dialog.screen().availableGeometry()
    dialog.resize(
        min(available.width() - 28, size[0]), min(available.height() - 54, size[1])
    )
    shell = ToolShell(dialog, title)
    dialog.workbench = shell
    return shell.layout, shell.actions
