# SPDX-License-Identifier: GPL-3.0-only
"""Keep application dialogs attached to their owner and within the usable desktop."""

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog


def fit_frame(owner, available, preferred, minimum, border):
    """Return a client size and a frame position in global desktop coordinates."""
    visible = available.intersected(owner)
    if visible.isEmpty():
        visible = available
    # A partly obscured parent must not squash its dialogs to a sliver.
    limit = available.size().boundedTo(owner.size()) - border - QSize(24, 24)
    size = preferred.boundedTo(limit).expandedTo(minimum)
    frame = QRect(0, 0, size.width() + border.width(), size.height() + border.height())
    frame.moveCenter(visible.center())
    frame.moveLeft(max(available.left(), min(frame.left(), available.right() - frame.width() + 1)))
    frame.moveTop(max(available.top(), min(frame.top(), available.bottom() - frame.height() + 1)))
    return size, frame.topLeft()


class StudioDialog(QDialog):
    """Resizable owned windows. Preserve native stacking and modal event loops."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
            | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
        )
        self._owner = None
        self._preferred = None
        self._follow = QTimer(self)
        self._follow.setSingleShot(True)
        self._follow.timeout.connect(self._fit_owner)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.isWindow() or self.parentWidget() is None:
            return
        self._owner = self.parentWidget().window()
        self._owner.installEventFilter(self)
        if self._preferred is None:
            self._preferred = self.size()
        self._fit_owner()
        # The compositor may supply frame margins only after mapping the window.
        self._follow.start(0)

    def hideEvent(self, event):
        self._follow.stop()
        if self._owner is not None:
            self._owner.removeEventFilter(self)
            self._owner = None
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        if obj is self._owner and event.type() in (
            QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.WindowStateChange,
            QEvent.ScreenChangeInternal,
        ):
            self._follow.start(35)
        return super().eventFilter(obj, event)

    def preferred_size(self, maximum):
        return self._preferred

    def _fit_owner(self):
        owner = self._owner
        if (owner is None or not owner.isVisible() or owner.isMinimized()
                or self.isMinimized() or self.isMaximized() or self.isFullScreen()):
            return
        rect = owner.geometry()
        screen = QGuiApplication.screenAt(rect.center()) or owner.screen()
        available = screen.availableGeometry()
        frame = self.frameGeometry().size() - self.size()
        maximum = rect.size().boundedTo(available.size()) - frame - QSize(24, 24)
        size, pos = fit_frame(
            rect, available, self.preferred_size(maximum),
            self.minimumSize().expandedTo(self.minimumSizeHint()), frame,
        )
        self.resize(size)
        self.move(pos)
