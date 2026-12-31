# SPDX-License-Identifier: GPL-3.0-only
"""Shared, non-activating visual cue for workspace and specialist walkthroughs."""

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QPen
from PySide6.QtWidgets import QScrollArea, QWidget

from .appearance import pigment
from .navigation import color, painter


class Pointer(QWidget):
    """A temporary, click-through outline. Never click or focus the underlying editor."""

    def __init__(self, host):
        super().__init__(host)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.hide()
        self.target = None
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.clear)

        self.tracking = QTimer(self)
        self.tracking.setInterval(65)
        self.tracking.timeout.connect(self.follow)

    def clear(self):
        self.timeout.stop()
        self.tracking.stop()
        self.hide()
        self.target = None

    def point(self, target, tint):
        parent = target.parentWidget()
        while parent and parent is not self.parentWidget():
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(target, 8, 12)
            parent = parent.parentWidget()
        self.target = target
        self.tint = tint
        if not self.follow():
            return False
        self.show()
        self.raise_()
        self.update()
        self.timeout.start(4200)
        self.tracking.start()
        return True

    def follow(self):
        # These targets belong to permanent controls, not to transient rows.
        target = self.target
        if target is None or not target.isVisible():
            self.clear()
            return False
        area = target.rect().translated(target.mapTo(self.parentWidget(), QPoint()))
        ancestor = target.parentWidget()
        while ancestor and ancestor is not self.parentWidget():
            bounds = ancestor.rect().translated(
                ancestor.mapTo(self.parentWidget(), QPoint())
            )
            area = area.intersected(bounds)
            ancestor = ancestor.parentWidget()
        if area.width() < 6 or area.height() < 6:
            self.clear()
            return False
        self.setGeometry(area.adjusted(-4, -4, 4, 4))
        return True

    def paintEvent(self, _):
        p = painter(self)
        fg = pigment(self.tint)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        p.setPen(QPen(color(fg, 64), 6))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QPen(color(fg, 248), 2))
        p.drawRoundedRect(r, 8, 8)
        p.end()
