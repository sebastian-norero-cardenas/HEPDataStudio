# SPDX-License-Identifier: GPL-3.0-only
"""Qt displays a scaled copy of the physical print page. Anchors use figure units."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


from .figure_view import PageView


class Sheet(QWidget):
    moved = Signal(float, float)
    placed = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.image = None
        self.presentation = PageView(self)
        self.bounds = None
        self.placing = False
        self.axis_bounds = None
        self.offset = None
        self.ghost = None
        self.setMouseTracking(True)
        self.setAccessibleName("Print preview. Drag legend to reposition it.")

    def install(self, fig, bounds):
        self.presentation.bind(fig)
        self.bounds = bounds
        self.axis_bounds = tuple(fig.axes[0].get_position().bounds)
        self.offset = self.ghost = None
        self.update()

    def page(self):
        if not self.image:
            return QRectF()
        ratio = max(
            0.001,
            min(
                (self.width() - 46) / self.image.width(),
                (self.height() - 38) / self.image.height(),
            ),
        )
        w, h = self.image.width() * ratio, self.image.height() * ratio
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def legend(self):
        if not self.bounds:
            return QRectF()
        x, y, w, h = self.bounds
        p = self.page()
        return QRectF(
            p.x() + x * p.width(),
            p.y() + (1 - y - h) * p.height(),
            w * p.width(),
            h * p.height(),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#161b29"))
        p.setPen(QPen(QColor("#343c53"), 1))
        for i in range(8, self.width(), 15):
            for j in range(8, self.height(), 15):
                p.drawPoint(i, j)
        if self.image:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            rect = self.page()
            p.fillRect(rect.translated(2, 4), QColor("#0a101e"))
            p.drawImage(rect, self.image)
            p.setPen(QPen(QColor("#8793ad"), 1))
            for pt, a, b in [
                (rect.topLeft(), 1, 1),
                (rect.topRight(), -1, 1),
                (rect.bottomLeft(), 1, -1),
                (rect.bottomRight(), -1, -1),
            ]:
                edge = pt - QPointF(a * 6, b * 6)
                p.drawLine(edge, edge + QPointF(a * 11, 0))
                p.drawLine(edge, edge + QPointF(0, b * 11))
            if self.ghost:
                p.setPen(QPen(QColor("#7251ce"), 1.4, Qt.DashLine))
                p.setBrush(QColor(115, 86, 216, 46))
                p.drawRect(self.ghost)
        p.end()

    def mousePressEvent(self, e):
        if self.placing and e.button() == Qt.LeftButton and self.axis_bounds:
            p = self.page()
            u, v, w, h = self.axis_bounds
            x = ((e.position().x() - p.left()) / p.width() - u) / w
            y = ((p.bottom() - e.position().y()) / p.height() - v) / h
            if 0 <= x <= 1 and 0 <= y <= 1:
                self.placed.emit(x, y)
            return
        if (
            e.button() == Qt.LeftButton
            and self.bounds
            and self.legend().contains(e.position())
        ):
            self.offset = e.position() - self.legend().topLeft()
            self.ghost = self.legend()
            self.setCursor(Qt.ClosedHandCursor)
            self.update()

    def mouseMoveEvent(self, e):
        if self.placing:
            return
        if self.offset is None:
            self.setCursor(
                Qt.OpenHandCursor
                if self.bounds and self.legend().contains(e.position())
                else Qt.ArrowCursor
            )
            return
        pt = e.position() - self.offset
        page = self.page().adjusted(2, 2, -2, -2)
        self.ghost.moveLeft(
            max(page.left(), min(pt.x(), page.right() - self.ghost.width()))
        )
        self.ghost.moveTop(
            max(page.top(), min(pt.y(), page.bottom() - self.ghost.height()))
        )
        self.update()

    def mouseReleaseEvent(self, e):
        if self.offset is None:
            return
        self.mouseMoveEvent(e)
        p = self.page()
        x = (self.ghost.left() - p.left()) / p.width()
        y = (p.bottom() - self.ghost.bottom()) / p.height()
        self.ghost = self.offset = None
        self.setCursor(Qt.OpenHandCursor)
        self.update()
        self.moved.emit(x, y)
