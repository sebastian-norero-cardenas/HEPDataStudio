# SPDX-License-Identifier: GPL-3.0-only
"""Qt labels that never display a clipped prefix of a number."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy
from .style import TEXT, font


class ReadoutLabel(QLabel):
    def __init__(self, px, color, bold=False, spacing=0):
        super().__init__()
        self.options = ()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setTextFormat(Qt.PlainText)
        self.setStyleSheet(f"color:{color};background:transparent")
        self.setFont(font(px, bold, spacing))

    def present(self, *options, exact=None):
        self.options = options
        self.setToolTip(exact or options[0])
        self.setAccessibleName(self.toolTip())
        self.refit()

    def clear(self):
        self.options = ()
        self.setToolTip("")
        self.setAccessibleName("")
        super().clear()

    def refit(self):
        if not self.options:
            return
        width = self.contentsRect().width()
        metrics = self.fontMetrics()
        text = next((s for s in self.options if metrics.horizontalAdvance(s) + 2 <= width), "…")
        if text != self.text():
            self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refit()


class ExactCount(QLabel):
    """Keep every digit, using smaller type only when an unusually long count needs it."""
    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setStyleSheet("color:" + TEXT + ";background:transparent")
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(25)
        self.setText("—")

    def setText(self, value):
        super().setText(value)
        self.setToolTip(value)
        self.setAccessibleName(value)
        self.adjust_type()

    def adjust_type(self):
        from PySide6.QtGui import QFontMetrics
        width = self.contentsRect().width()
        for px in range(20, 9, -1):
            face = font(px, True, -0.4)
            if QFontMetrics(face).horizontalAdvance(self.text()) + 3 <= width:
                break
        if self.font() != face:
            self.setFont(face)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_type()


def count_panel(tint, mark, title=""):
    """A dedicated full-width numeric row, independent of the heading length."""
    from .center import panel
    from .style import label, stack
    tile, layout = panel(tint, True, (12, 6, 12, 6), 1)
    head, h = stack(False, 0, 6)
    h.addWidget(mark)
    key = label(title, 12, tint, True)
    h.addWidget(key, 1)
    value = ExactCount()
    layout.addWidget(head)
    layout.addWidget(value)
    return tile, key, value


class StatusLabel(QLabel):
    """Keep the original message for assistive tools, copying and status restoration."""
    def __init__(self, px, color):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setFont(font(px))
        self.setStyleSheet(f"color:{color};background:transparent")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text):
        from html import escape
        super().setText(text)
        self.setToolTip(escape(text))
        self.setAccessibleName(text)

    def paintEvent(self, event):
        width = self.contentsRect().width()
        if self.fontMetrics().horizontalAdvance(self.text()) <= width:
            return super().paintEvent(event)
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, width)
        # If elision falls inside a number, hide the entire token.
        if text.endswith("…") and text[:-1].rstrip()[-1:].isdigit():
            import re
            text = re.sub(r"[+−-]?[\d,.]+…$", "…", text)
        p.drawText(self.contentsRect(), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.end()
