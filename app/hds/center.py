# SPDX-License-Identifier: GPL-3.0-only
"""Visual components shared by the central views. These never own an analysis."""

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QLinearGradient
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .appearance import pigment
from .inspector import PAGES
from .navigation import CENTER, box, color, glyph, ink, painter, string
from .style import TEXT, font


def surface(p, rect, tint, strong=False):
    """A subtle tint under the title, receding towards the data."""
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0, QColor(ink("#1d2536", "#ffffff")))
    g.setColorAt(1, QColor(ink("#131925", "#f6f9fe")))
    box(p, rect, g, color(tint, 100 if strong else 48), 11)
    g.setColorAt(0, color(tint, 32 if strong else 16))
    g.setColorAt(0.85, color(tint, 0))
    g.setColorAt(1, color(tint, 0))
    box(p, rect, g, None, 11)


class Panel(QFrame):
    def __init__(self, tint):
        super().__init__()
        self.tint = tint

    def paintEvent(self, event):
        p = painter(self)
        surface(
            p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), pigment(self.tint)
        )
        p.end()


def panel(tint, vertical=True, pad=0, gap=0):
    shell = Panel(tint)
    l = (QVBoxLayout if vertical else QHBoxLayout)(shell)
    l.setContentsMargins(*((pad,) * 4 if isinstance(pad, int) else pad))
    l.setSpacing(gap)
    return shell, l


class Mark(QAbstractButton):
    """Module identifier with an accessible shortcut to the unobstructed workspace."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        name, self.key, self.tint = PAGES[page]
        self.setAccessibleName(name + " · Toggle center view")
        self.setToolTip(name + "   /   Toggle center view   ·   F10")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.toggle_center)

    def toggle_center(self):
        if hasattr(self.window(), "toggle_center"):
            self.window().toggle_center()

    def paintEvent(self, _):
        p = painter(self)
        fg = pigment(self.tint)
        over = self.underMouse() or self.hasFocus()
        box(
            p,
            QRectF(1, 1, 34, 34),
            color(fg, 38 if over else 21),
            color(fg, 174 if self.hasFocus() else 49),
            10,
        )
        key = "collapse" if getattr(self.window(), "centered", None) else "expand"
        glyph(p, key if self.underMouse() else self.key, fg, 18, 18, 20)
        p.end()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)


class Title(QLabel):
    """Keep text available for accessibility and fit long filenames in tight views."""

    def __init__(self, text="", size=20):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setFont(font(size, True, -0.56))
        self.setText(text)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self):
        return QSize(min(90, self.sizeHint().width()), self.sizeHint().height())

    def paintEvent(self, _):
        p = painter(self)
        f = self.font()
        while (
            f.pixelSize() > 16
            and QFontMetrics(f).horizontalAdvance(self.text()) > self.width() + 1
        ):
            f.setPixelSize(f.pixelSize() - 1)
        p.setFont(f)
        p.setPen(QColor(ink(TEXT, "#142841")))
        text = p.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width())
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.end()


class ViewTab(QAbstractButton):
    """Button group member with a separate active underline and keyboard focus ring."""

    def __init__(self, text, page, *, size=32, hint="", key=None, tint=None):
        super().__init__()
        self.tint = tint or PAGES[page][2]
        self.key = key
        self.setText(text.strip())
        self.setFont(font(13, True))
        self.setToolTip(hint or self.text())
        self.setAccessibleName(self.text())
        self.setCheckable(True)
        self.setFixedHeight(size)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(
            self.fontMetrics().horizontalAdvance(self.text())
            + (52 if self.key else 23),
            self.height(),
        )

    def minimumSizeHint(self):
        return QSize(
            QFontMetrics(font(11, True)).horizontalAdvance(self.text()) + 10,
            self.height(),
        )

    def paintEvent(self, event):
        p = painter(self)
        w, h = self.width(), self.height()
        fg = pigment(self.tint)
        active = self.isChecked()
        fill = color(fg, 28 if active else 16 if self.underMouse() else 0)
        edge = color(fg, 170 if self.hasFocus() else 54 if active else 0)
        box(p, QRectF(0.7, 0.7, w - 1.4, h - 1.4), fill, edge, 8)
        if active:
            box(p, QRectF(w * 0.24, h - 3, w * 0.52, 2.5), QColor(fg), None, 1.2)
        txt = self.text().replace("&&", "&")
        size = 13
        icon = bool(self.key and w > self.fontMetrics().horizontalAdvance(txt) + 35)
        while size > 10 and QFontMetrics(font(size, True)).horizontalAdvance(
            txt
        ) > w - 7 - (26 if icon else 0):
            size -= 1
        if icon:
            left = (w - QFontMetrics(font(size, True)).horizontalAdvance(txt) - 26) / 2
            glyph(p, self.key, fg, left + 9, h / 2, 18)
        dx = 26 if icon else 0
        string(
            p,
            dx,
            0,
            w - dx,
            h - 1,
            txt,
            size,
            fg if active else ink("#c1cce2", "#435573"),
            True,
            -0.14,
            CENTER,
        )
        p.end()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Enter, Qt.Key_Return):
            self.click()
        else:
            super().keyPressEvent(event)


class Metric(QWidget):
    """A count, its exact scope and a proportional rule. Zero denominators stay undefined."""

    def __init__(self):
        super().__init__()
        self.data = None
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(82)

    def assign(self, title, n, denominator, basis, key, tint):
        pct = f"{n / denominator:.1%}" if denominator else "—"
        self.data = (title, int(n), int(denominator), basis, key, tint, pct)
        tip = f"{title}   ·   {int(n):,} / {int(denominator):,} {basis}   ·   {pct}"
        self.setAccessibleName(tip)
        self.setToolTip(tip)
        self.update()

    def paintEvent(self, _):
        if self.data is None:
            return
        title, n, total, basis, key, tint, pct = self.data
        w, h = self.width(), self.height()
        p = painter(self)
        fg = pigment(tint)
        sub = ink("#adbcd4", "#50617a")
        surface(p, QRectF(0.6, 0.6, w - 1.2, h - 1.2), fg, self.underMouse())
        small = h < 70 or w < 205
        x = 10 if small else 14
        cy = 15 if small else 20
        glyph(p, key, fg, x + 8, cy, 15 if small else 17)
        string(
            p,
            x + 21,
            cy - 10,
            w - 2 * x - 21,
            20,
            title,
            12 if small else 13,
            sub,
            True,
            -0.1,
        )
        show = f"{n:,}"
        pt = 20 if small else 25
        while (
            pt > 13
            and QFontMetrics(font(pt, True)).horizontalAdvance(show) > w - 2 * x - 57
        ):
            pt -= 1
        room = QFontMetrics(font(pt, True)).horizontalAdvance(show) + 4
        compact_label = room + 58 > w - 2 * x
        y = cy + 10
        height = h - y - 9
        string(
            p, x, y, w - 2 * x, height, show, pt, ink("#f4f7ff", "#172d4c"), True, -0.5
        )
        if not compact_label:
            right = Qt.AlignRight | Qt.AlignVCenter
            if small and room + 66 <= w - 2 * x:
                string(p, x, y - 2, w - 2 * x, 14, pct, 12, fg, True, 0, right)
                string(
                    p, x, y + 12, w - 2 * x, 13, "of " + basis, 10, sub, False, 0, right
                )
            elif not small and room + 94 <= w - 2 * x:
                string(p, x, y - 1, w - 2 * x, 19, pct, 13, fg, True, 0, right)
                string(
                    p, x, y + 17, w - 2 * x, 17, "of " + basis, 11, sub, False, 0, right
                )
            else:
                string(p, x, y, w - 2 * x, height, pct, 12, fg, True, 0, right)
        line = QRectF(x, h - 8, w - 2 * x, 3)
        box(p, line, color(fg, 38), None, 1.5)
        if total and n:
            line.setWidth(line.width() * n / total)
            box(p, line, QColor(fg), None, 1.5)
        p.end()


class Legend(QWidget):
    """Keep the series keys in step with both the plot and the active palette."""

    def __init__(self):
        super().__init__()
        self.entries = ()
        self.setFixedHeight(18)

    def assign(self, entries):
        self.entries = entries
        self.setAccessibleName("   /   ".join(label for _, label, _ in entries))
        self.update()

    def paintEvent(self, _):
        p = painter(self)
        x = 1
        for shape, label, tint in self.entries:
            w = QFontMetrics(font(12, False)).horizontalAdvance(label) + 6
            string(p, x, 0, 14, 18, shape, 13, pigment(tint), True, 0, CENTER)
            string(p, x + 18, 0, w, 18, label, 12, ink("#adbcd4", "#49617c"))
            x += w + 31
        p.end()
