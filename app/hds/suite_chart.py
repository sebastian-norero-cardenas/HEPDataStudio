# SPDX-License-Identifier: GPL-3.0-only
"""The suite overview plots the two editor results directly. All bins and runs are addressable."""

import math

import numpy as np

from .figure_view import FigureBar, as_image, panel_figure, save_as

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .appearance import light
from .style import font
from .suite_data import recoil_counts


class Chart(QWidget):
    inspected = Signal(int)

    def __init__(self):
        super().__init__()
        self.r = None
        self.grid_visible = True
        self.guide_visible = True
        self.hover = None
        self.bounds = QRectF()
        self.setMouseTracking(True)
        self.paints = 0
        self.cache = None
        self.bar = FigureBar(lambda: self.update(), self.save_view)
        self.hot = []
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(
            "Select a mass interval or scan point. Use left and right arrows to step through records."
        )
        self.setCursor(Qt.CrossCursor)

    def assign(self, mode, result, index):
        self.mode, self.r, self.index = mode, result, index
        self.counts = None if mode else recoil_counts(result)
        self.hot.clear()
        self.cache = None
        self.hover = None
        self.update()

    def set_grid(self, visible):
        self.grid_visible = visible
        self.update()

    def set_guide(self, visible):
        self.guide_visible = visible
        self.update()

    def nearest(self, pos):
        if not self.hot or not self.bounds.contains(pos):
            return None
        if self.mode:
            return min(
                range(len(self.hot)),
                key=lambda j: (pos - self.hot[j]).manhattanLength(),
            )
        return min(range(len(self.hot)), key=lambda j: abs(pos.x() - self.hot[j].x()))

    def description(self, i):
        r = self.r
        if self.mode:
            state = ("Pass", "Fail", "Review")[r.joint[i]]
            axis = "gZp" if r.cfg.py == "input.gZp" else "Ωh²"
            return f"Row {i + 1}   ·   {state}\nMass   {r.x[i]:.9g} GeV\n{axis}   {r.y[i]:.6g}"
        a, b = self.counts[:, i]
        return f"{66 + i} ≤ mμμ < {67 + i} GeV\n{a + b:,} pairs\nLow recoil   {a:,}     High recoil   {b:,}"

    def mouseMoveEvent(self, event):
        idx = self.nearest(event.position())
        if (
            self.mode
            and idx is not None
            and (event.position() - self.hot[idx]).manhattanLength() > 21
        ):
            idx = None
        if idx != self.hover:
            self.hover = idx
            self.update()
            if idx is None:
                QToolTip.hideText()
            else:
                QToolTip.showText(
                    event.globalPosition().toPoint(), self.description(idx), self
                )

    def leaveEvent(self, event):
        if self.hover is not None:
            self.hover = None
            QToolTip.hideText()
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            i = self.nearest(e.position())
            if i is not None:
                self.inspected.emit(i)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Left, Qt.Key_Right) and self.r is not None:
            self.inspected.emit(
                (self.index + (-1 if e.key() == Qt.Key_Left else 1))
                % (len(self.r.joint) if self.mode else len(self.r.edges) - 1)
            )
        else:
            super().keyPressEvent(e)

    def standard_plot(self):
        w, h = self.width(), self.height()
        key = (w, h, self.index, self.guide_visible, self.grid_visible)
        if key != self.cache:
            r, i = self.r, self.index
            fig = panel_figure(w, h)
            fig.subplots_adjust(left=min(.32, 79 / w), bottom=min(.37, 50 / h), top=.94, right=.96)
            ax = fig.add_subplot()
            if self.mode:
                x, y = np.asarray(r.x), np.asarray(r.y)
                for status, (label, marker) in enumerate((("Pass", "o"), ("Fail", "x"), ("Review", "D"))):
                    keep = np.asarray(r.joint) == status
                    if keep.any():
                        ax.scatter(x[keep], y[keep], marker=marker, label=label, s=24)
                ax.set_yscale("log")
                ax.set_xlabel("Dark matter mass [GeV]")
                ax.set_ylabel("gZp" if r.cfg.py == "input.gZp" else "Ωh²")
                if self.guide_visible:
                    ax.axhline(y[i], color=".45", ls="--", lw=.8)
            else:
                lo, hi = self.counts
                edges = np.asarray(r.edges)
                widths = np.diff(edges)
                x, y = edges[:-1] + widths / 2, lo + hi
                ax.bar(x, lo, width=widths, label="Low recoil")
                ax.bar(x, hi, width=widths, bottom=lo, label="High recoil")
                ax.set_xlim(edges[0], edges[-1])
                ax.set_xlabel("Dimuon mass [GeV]")
                ax.set_ylabel("Events / GeV")
            if self.guide_visible:
                ax.axvline(x[i], color=".45", ls="--", lw=.8)
            ax.scatter([x[i]], [y[i]], s=72, facecolors="none", edgecolors="black", zorder=6)
            if self.grid_visible:
                ax.grid(True, alpha=.35)
            else:
                ax.grid(False)
            ax.legend(fontsize=8)
            self.frame = as_image(fig)
            box = ax.bbox
            self.mpl_bounds = QRectF(box.x0, h - box.y1, box.width, box.height).adjusted(-4, -5, 4, 5)
            self.mpl_hot = [QPointF(a, h - b) for a, b in ax.transData.transform(np.column_stack((x, y)))]
            self.figure = fig
            self.cache = key
        self.hot = list(self.mpl_hot)
        self.bounds = self.mpl_bounds
        return self.frame

    def save_view(self):
        if self.r is None:
            return
        if self.bar.standard:
            self.standard_plot()
            return save_as(self, self.figure, name="suite")
        return save_as(self, widget=self, name="suite")

    def paintEvent(self, e):
        if self.r is None or self.width() < 160 or self.height() < 112:
            return
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            if self.bar.standard:
                p.drawImage(self.rect(), self.standard_plot())
            else:
                self.plot(p)
            self.paints += 1
        finally:
            p.end()

    def plot(self, p):
        w, h = self.width(), self.height()
        small = w < 640 or h < 285
        r = self.r
        i = self.index
        islight = light()
        grid, muted, ink = (
            ("#dce5f3", "#526681", "#182d4a")
            if islight
            else ("#273043", "#99acc9", "#e5eeff")
        )
        colors = (
            ("#007f76", "#6244b9", "#a86006")
            if islight
            else ("#4cdac6", "#ad94ff", "#f8bf72")
        )
        states = (colors[0], "#bd2854" if islight else "#ff779c", colors[2])
        left, top, right, bottom = (
            (87 if self.mode else 72),
            14,
            w - 19,
            h - (45 if small else 55),
        )
        dh = bottom - top
        dw = right - left
        self.hot = []
        self.bounds = QRectF(left, top, dw, dh).adjusted(-4, -5, 4, 5)
        wash = QLinearGradient(0, top, 0, bottom)
        wash.setColorAt(0, QColor(0, 0, 0, 0))
        wash.setColorAt(1, QColor(67, 138, 203, 13))
        p.fillRect(QRectF(left, top, dw, dh), wash)

        def line(x, y, u, v, c=grid, width=1):
            if c == grid and not self.grid_visible:
                return
            p.setPen(QPen(QColor(c), width))
            p.drawLine(QPointF(x, y), QPointF(u, v))

        def txt(x, y, label, c=muted, align=Qt.AlignHCenter, width=80, bold=False):
            p.setFont(font(11 if small else 12, bold))
            p.setPen(QColor(c))
            p.drawText(
                QRectF(x - width / 2, y - 10, width, 20), align | Qt.AlignVCenter, label
            )

        if not self.mode:
            lo, hi = self.counts
            totals = lo + hi
            peak = max(1, int(max(totals)))
            unit = max(1, 10 ** (math.floor(math.log10(peak)) - 1))
            ymax = 4 * unit * math.ceil(peak / (4 * unit))

            def y(v):
                return bottom - v / ymax * dh

            def x(v):
                return left + v / 50 * dw

            for t in range(5):
                v = ymax * t / 4
                line(left, y(v), right, y(v))
                txt(left - 31, y(v), f"{v:,.0f}", width=44, align=Qt.AlignRight)
            for t in range(0, 51, 10 if small else 5):
                line(x(t), top, x(t), bottom)
                txt(x(t), bottom + 15, str(66 + t))
            txt(
                (left + right) / 2,
                bottom + (34 if small else 39),
                "Dimuon mass   [GeV]",
                ink,
                width=225,
                bold=True,
            )
            bw = dw / 50
            if self.guide_visible:
                p.fillRect(QRectF(x(i), top, bw, dh), QColor(134, 188, 251, 27))
            if self.hover is not None:
                p.fillRect(QRectF(x(self.hover), top, bw, dh), QColor(95, 206, 212, 38))
            for j, n in enumerate(totals):
                self.hot.append(QPointF(x(j + 0.5), y(n)))
                for k, a, b in [(0, 0, lo[j]), (1, lo[j], n)]:
                    c = QColor(colors[k])
                    g = QLinearGradient(0, y(b), 0, y(a))
                    c.setAlpha(225 if i != j else 255)
                    g.setColorAt(0, c)
                    c.setAlpha(138 if i != j else 220)
                    g.setColorAt(1, c)
                    p.fillRect(
                        QRectF(x(j) + 0.7, y(b), max(1, bw - 1.4), y(a) - y(b)), g
                    )
                if n:
                    line(
                        x(j) + 0.5,
                        y(n),
                        x(j + 1) - 0.5,
                        y(n),
                        ink if j == i else colors[int(hi[j] > 0)],
                        1.2,
                    )
            q = self.hot[i]
            if self.guide_visible:
                p.setPen(QPen(QColor(ink), 1, Qt.DashLine))
                p.drawLine(QPointF(q.x(), top), QPointF(q.x(), bottom))
            p.setBrush(QColor(ink))
            p.setPen(QPen(QColor(colors[1]), 2))
            p.drawEllipse(q, 4, 4)
            key = "Events / GeV"
        else:
            lo, hi = float(min(r.x)), float(max(r.x))
            yl, yh = math.log(min(r.y)), math.log(max(r.y))
            if lo == hi:
                span = max(1e-7, abs(lo) * 0.04)
                lo -= span
                hi += span
            if yl == yh:
                yl -= 0.1
                yh += 0.1
            width = hi - lo
            height = yh - yl

            def x(v):
                return left + (0.05 + 0.9 * ((v - lo) / width)) * dw

            def y(v):
                return bottom - (0.06 + 0.88 * ((math.log(v) - yl) / height)) * dh

            for j in range(5):
                t = math.exp(yl + height * j / 4)
                line(left, y(t), right, y(t))
                txt(left - 34, y(t), f"{t:.5g}", width=66, align=Qt.AlignRight)
            for j in range(5):
                t = lo + width * j / 4
                line(x(t), top, x(t), bottom)
                txt(x(t), bottom + 15, f"{t:.8g}")
            txt(
                (left + right) / 2,
                bottom + (34 if small else 39),
                "Dark matter mass   [GeV]",
                ink,
                width=225,
                bold=True,
            )
            rad = max(2.6, min(8, dh / 53, dw / 42))
            for j, (a, b, v) in enumerate(zip(r.x, r.y, r.joint, strict=True)):
                q = QPointF(x(a), y(b))
                self.hot.append(q)
                hue = QColor(states[v])
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(hue, 1.9))
                if v == 0:
                    p.setBrush(hue)
                    p.drawEllipse(q, rad * 0.83, rad * 0.83)
                elif v == 1:
                    d = rad * 0.82
                    p.drawLine(q - QPointF(d, d), q + QPointF(d, d))
                    p.drawLine(q - QPointF(d, -d), q + QPointF(d, -d))
                else:
                    p.save()
                    p.translate(q)
                    p.rotate(45)
                    p.drawRect(QRectF(-rad * 0.72, -rad * 0.72, rad * 1.44, rad * 1.44))
                    p.restore()
            q = self.hot[i]
            if self.guide_visible:
                tint = QColor(ink)
                tint.setAlpha(102)
                p.setPen(QPen(tint, 1, Qt.DashLine))
                p.drawLine(QPointF(q.x(), bottom), q)
                p.drawLine(QPointF(left, q.y()), q)
            if self.hover is not None:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(colors[1]), 2))
                p.drawEllipse(self.hot[self.hover], rad + 5, rad + 5)
            p.setPen(QPen(QColor(ink), 1.55))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(self.hot[i], rad + 3, rad + 3)
            key = ("gZp" if r.cfg.py == "input.gZp" else "Ωh²") + "   ·   log scale"
        p.save()
        p.translate(7, (top + bottom) / 2)
        p.rotate(-90)
        txt(0, 0, key, ink, width=165, bold=True)
        p.restore()
