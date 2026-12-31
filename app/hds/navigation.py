# SPDX-License-Identifier: GPL-3.0-only
"""Left workspace navigation. Stable page IDs belong to Window, not to the visual order."""

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmapCache
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
)

from .appearance import ACCENTS, light, pigment
from .style import SUB, TEXT, font, label, pix, stack

GROUPS = {
    "Workspace": (
        (1, "Data Studio", "Browse rows  ·  Ctrl+2", "table", "#86c8ff"),
        (21, "Suite studies", "Collider & dark matter", "suite", "#5ee5ca"),
        (20, "Results", "Review & publish", "results", "#bca1ff"),
    ),
    "Data": (
        (2, "Columns", "Types & ranges", "columns", "#ffbe78"),
        (7, "Match", "Link datasets", "match", "#dd9ef9"),
        (6, "Observables", "Derived columns", "fx", "#74decd"),
        (8, "Regions", "Cuts & selection", "regions", "#f698b9"),
    ),
    "Figures": (
        (0, "Scatter", "Point clouds", "scatter", "#75d7ff"),
        (3, "Histogram", "Binned data", "hist", "#f6a1c3"),
        (4, "Curves", "Series & ratios", "curves", "#afafff"),
        (17, "Distributions", "Compare samples", "distribution", "#55dafa"),
        (18, "Relationships", "Scatter & intervals", "relation", "#f3a4d8"),
        (9, "Plot Studio", "Design & export", "studio", "#f6a677"),
        (10, "Composer", "Multi-panel figures", "composer", "#74edca"),
    ),
    "Analysis": (
        (11, "Statistics", "Fits & uncertainties", "statistics", "#ff94ae"),
        (12, "Inference", "Likelihood & toys", "profile", "#86ceff"),
        (13, "Constraints", "Experimental limits", "bounds", "#ffc276"),
        (5, "Scans", "Parameter space", "matrix", "#86e5c4"),
        (15, "Adaptive scan", "Plan the next run", "adaptive", "#acafff"),
        (16, "Campaigns", "Track adaptive rounds", "campaign", "#eaa3f1"),
        (14, "Robustness", "Scenario stability", "robust", "#f5c171"),
        (19, "Decisions", "Rules & HEPData", "decision", "#b6e77c"),
    ),
}
KEYS = ["Ctrl+" + str((i + 1) % 10) for i in range(10)] + [
    "Ctrl+Shift+" + c for c in "FTICRAGDLEUB"
]
KEYS.append("Ctrl+Home")
LEFT = Qt.AlignVCenter | Qt.AlignLeft
CENTER = Qt.AlignCenter


def ink(dark, pale):
    return pale if light() else dark


def color(hexcode, alpha):
    c = QColor(hexcode)
    c.setAlpha(alpha)
    return c


def accent():
    return ACCENTS[QApplication.instance().property("hdsAccent") or "Iris"][
        int(light())
    ]


def box(p, rect, fill, stroke=None, r=9):
    p.setBrush(fill)
    p.setPen(QPen(stroke, 1) if stroke else Qt.NoPen)
    p.drawRoundedRect(rect, r, r)


def string(p, x, y, w, h, text, size, fg, bold=False, spacing=0, align=LEFT):
    p.setFont(font(size, bold, spacing))
    p.setPen(QColor(fg))
    text = p.fontMetrics().elidedText(text, Qt.ElideRight, max(1, int(w)))
    p.drawText(QRectF(x, y, w, h), align, text)


def glyph(p, key, tint, cx, cy, size=20):
    ratio = round(p.device().devicePixelRatioF(), 3)
    side = round(size * ratio)
    cache_key = f"hds.left.{key}.{tint}.{side}.{ratio}"
    art = QPixmapCache.find(cache_key)
    if art is None:
        art = pix(key, tint, max(size, side)).scaled(
            side, side, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
        )
        art.setDevicePixelRatio(ratio)
        QPixmapCache.insert(cache_key, art)
    p.drawPixmap(round(cx - size / 2), round(cy - size / 2), art)


def painter(w):
    p = QPainter(w)
    p.setRenderHints(
        QPainter.Antialiasing
        | QPainter.SmoothPixmapTransform
        | QPainter.TextAntialiasing
    )
    if not w.isEnabled():
        p.setOpacity(0.43)
    return p


class Element(QAbstractButton):
    navigate = Signal(int)

    def __init__(self, text, tip):
        super().__init__()
        self.setText(text)
        self.setAccessibleName(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Down):
            self.navigate.emit(1 if event.key() == Qt.Key_Down else -1)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def sizeHint(self):
        return QSize(36, 40)

    def end(self, p):
        if self.hasFocus() and self.testAttribute(Qt.WA_KeyboardFocusChange):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(accent()), 1.6))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 8, 8)
        p.end()


class Action(Element):
    def __init__(self, text, key, shortcut, kind):
        super().__init__(text, text + "   ·   " + shortcut)
        self.key, self.shortcut, self.kind = key, shortcut, kind

    def paintEvent(self, _):
        p = painter(self)
        w, h = self.width(), self.height()
        small = w < 80
        over = self.underMouse() or self.isDown()
        main = self.kind == "primary"
        pin = self.kind == "pin"
        tint = accent()
        fg = ink("#dce5fa", "#263b57")
        frame = QRectF(0.5, 0.5, w - 1, h - 1)
        if main:
            bg = QLinearGradient(0, 0, w, h)
            c = QColor(tint)
            bg.setColorAt(0, c.lighter(109 if over else 104))
            bg.setColorAt(1, c.darker(100 if over else 106))
            box(p, frame, bg, color(tint, 156))
            fg = ink("#18192d", "#ffffff")
        elif not pin or over:
            box(
                p,
                frame,
                QColor(
                    ink(
                        "#242c40" if over else "#191f2e",
                        "#e8eef9" if over else "#f3f6fc",
                    )
                ),
                color(tint, 135) if over else QColor(ink("#30384c", "#d7dfed")),
            )
        if self.kind == "find" or pin:
            fg = ink("#a9b6d1", "#4e607b")
        if pin:
            p.setPen(QPen(QColor(fg), 1.45))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(w / 2 - 8, h / 2 - 7, 16, 14), 3, 3)
            p.drawLine(int(w / 2 - 2), int(h / 2 - 6), int(w / 2 - 2), int(h / 2 + 6))
            glyph(p, "right" if self.isChecked() else "left", fg, w / 2 + 3, h / 2, 9)
        elif self.kind == "find":
            p.setPen(QPen(QColor(fg), 1.65, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            cx = w / 2 - 1 if small else 18
            cy = h / 2 - 1
            p.drawEllipse(QRectF(cx - 5.75, cy - 5.75, 11.5, 11.5))
            p.drawLine(int(cx + 4), int(cy + 4), int(cx + 8), int(cy + 8))
        else:
            glyph(p, self.key, fg, w / 2 if small else 20, h / 2, 19)
        if not small:
            string(p, 38, 0, w - 98, h, self.text(), 13, fg, main, -0.1)
            key = self.shortcut.replace("+", " ")
            if self.kind == "find":
                box(
                    p,
                    QRectF(w - 55, h / 2 - 10, 45, 20),
                    color(fg, 14),
                    color(fg, 40),
                    5,
                )
            string(
                p,
                w - 56,
                0,
                47,
                h,
                key,
                11,
                color(fg, 226 if not main else 197),
                False,
                0,
                CENTER,
            )
        self.end(p)


class PageButton(Element):
    def __init__(self, i, name, detail, key, tint):
        super().__init__(name, f"{name}   ·   {detail}   ·   {KEYS[i]}")
        self.key, self.tint, self.detail, self.shortcut = key, tint, detail, KEYS[i]
        self.setAccessibleDescription(detail + "   " + KEYS[i])
        self.setCheckable(True)

    def paintEvent(self, _):
        p = painter(self)
        w, h = self.width(), self.height()
        compact = w < 90
        active = self.isChecked()
        over = self.underMouse() and self.isEnabled()
        c = pigment(self.tint)
        base = ink("#e0e6f5", "#243652")
        sub = ink("#98a7bf", "#536582")
        tile = 32 if h >= 48 else 28
        cx = w / 2 if compact else 27
        cy = h / 2
        frame = QRectF(0.75, 1.5, w - 1.5, h - 3)
        if active:
            g = QLinearGradient(0, 0, w, h * 0.4)
            g.setColorAt(0, color(c, 44 if not light() else 28))
            g.setColorAt(1, color(c, 19 if not light() else 11))
            box(p, frame, g, color(c, 72 if over else 50), 10)
        elif over:
            box(p, frame, color(base, 25 if self.isDown() else 14), None, 9)
        if not compact:
            box(
                p,
                QRectF(cx - tile / 2, cy - tile / 2, tile, tile),
                color(c, 40 if active else 22),
                None,
                9,
            )
        glyph(p, self.key, c, cx, cy, 21 if compact else 20)
        if not compact:
            two = h >= 47
            x = 54 if w >= 207 else 50
            string(
                p,
                x,
                0,
                w - x - 19 if active else w - x - 8,
                h - 17 if two else h,
                self.text(),
                14,
                c if active else base,
                active,
                -0.15,
            )
            if two:
                string(
                    p,
                    x,
                    19,
                    w - x - 8,
                    h - 19,
                    self.detail,
                    12 if w >= 208 else 11,
                    sub,
                )
            if active:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c))
                p.drawEllipse(QRectF(w - 19, cy - 3, 6, 6))
        self.end(p)


class SectionSurface(QFrame):
    """One tinted surface for an expanded group and the controls it owns."""

    def __init__(self, tint, *, header=False):
        super().__init__()
        self.tint, self.header = tint, header
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)

    def paintEvent(self, event):
        if not self.tint:
            return
        p = painter(self)
        w, h = self.width(), self.height()
        if not self.header:
            h -= 3  # Keep a gap above the next navigation divider.
        tint = pigment(self.tint)
        g = QLinearGradient(0, 0, w * .22, h)
        g.setColorAt(0, color(tint, 30 if self.header else 16))
        g.setColorAt(1, color(tint, 13 if self.header else 7))
        box(p, QRectF(.5, .5, w - 1, h - 1), g, color(tint, 55 if self.header else 30), 11)
        if self.header:
            p.setPen(QPen(color(tint, 45)))
            p.drawLine(9, 40, w - 9, 40)
        p.end()


class Section(Element):
    def __init__(self, name, count):
        super().__init__(name, f"{name}   ·   {count} tools")
        self.count = count
        self.current = None
        self.setCheckable(name != "Workspace")
        self.setAccessibleName(name + " tools")

    def paintEvent(self, _):
        p = painter(self)
        w, h = self.width(), self.height()
        if w < 90:
            p.setPen(QColor(ink("#364056", "#d3ddec")))
            p.drawLine(10, h // 2, w - 10, h // 2)
        else:
            over = self.isEnabled() and self.underMouse()
            fg = ink("#95a4c2", "#526681")
            if self.current and not self.isChecked():
                fg = pigment(self.current.tint)
            if over:
                box(p, QRectF(0.5, 2, w - 1, h - 4), color(fg, 18))
            string(p, 10, 0, w - 50, h, self.text().upper(), 11, fg, True, 1.4)
            if self.text() != "Workspace":
                if self.current and not self.isChecked():
                    string(
                        p,
                        88,
                        0,
                        w - 119,
                        h,
                        self.current.text(),
                        11,
                        fg,
                        False,
                        0,
                        Qt.AlignRight | Qt.AlignVCenter,
                    )
                else:
                    string(
                        p, w - 54, 0, 26, h, str(self.count), 12, fg, False, 0, CENTER
                    )
                glyph(p, "down" if self.isChecked() else "right", fg, w - 15, h / 2, 16)
        self.end(p)


class Navigation(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("navigator")
        self.compact = False
        self.expanded = "Data"
        self.order = {}
        self.col = QVBoxLayout(self)
        self.col.setSpacing(0)
        self.brand, header = stack(False, (5, 0, 0, 0), 8)
        self.mark = label("")
        self.mark.setFixedSize(34, 36)
        header.addWidget(self.mark)
        self.title = label("HEP Data Studio", 16, TEXT, True, -0.65)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        header.addWidget(self.title, 1)
        self.pin = Action("Collapse navigation", "split", "Ctrl+B", "pin")
        self.pin.setFixedSize(30, 32)
        self.pin.setCheckable(True)
        header.addWidget(self.pin)
        self.col.addWidget(self.brand)
        self.search = Action("Find a tool", "search", "Ctrl+K", "find")
        self.col.addWidget(self.search)
        self.col.addSpacing(11)
        self.tabs = QButtonGroup(self)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroller.setFrameShape(QFrame.NoFrame)
        self.scroller.setFocusPolicy(Qt.NoFocus)
        self.scroller.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.scroller.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical{width:4px}"
        )
        self.col.addWidget(self.scroller, 1)
        self.listing, l = stack()
        self.scroller.setWidget(self.listing)
        self.sections = {}
        self.pages = {}
        self.sequence = [self.pin, self.search]
        self.dividers = {}
        for group, items in GROUPS.items():
            head = Section(group, len(items))
            self.sections[group] = head
            if group == "Workspace":
                head.setFocusPolicy(Qt.NoFocus)
                head.setCursor(Qt.ArrowCursor)
                head.setAttribute(Qt.WA_TransparentForMouseEvents)
            else:
                self.sequence.append(head)
                head.clicked[bool].connect(lambda _, g=group: self.toggle(g))
                div, _ = stack()
                div.setStyleSheet("background:#282e3d")
                div.setFixedHeight(1)
                self.dividers[group] = div
                l.addWidget(div)
            # Keep the data home within reach when a long section scrolls.
            if group == "Workspace":
                self.col.insertWidget(self.col.indexOf(self.scroller), head)
            else:
                l.addWidget(head)
            area = SectionSurface(None)
            rows = area.body
            self.pages[group] = area
            l.addWidget(area)
            if group == "Workspace":
                self.start = PageButton(
                    22, "Welcome", "Start or resume", "welcome", "#7fe3d4"
                )
            for entry in items:
                i = entry[0]
                self.order[i] = group
                item = PageButton(*entry)
                self.tabs.addButton(item, i)
                if i == 1:
                    self.col.insertWidget(self.col.indexOf(self.scroller), item)
                else:
                    rows.addWidget(item)
                self.sequence.append(item)
                if i == 1:
                    rows.addWidget(self.start)
                    self.sequence.append(self.start)
            rows.addSpacing(9 if group == "Workspace" else 6)
        l.addStretch()
        self.bottom, foot = stack(True, (0, 13, 0, 0), 8)
        self.files = Action("Open", "folder", "Ctrl+O", "normal")
        self.export = Action("Export", "download", "Ctrl+E", "primary")
        foot.addWidget(self.files)
        foot.addWidget(self.export)
        self.col.addWidget(self.bottom)
        self.sequence.extend((self.files, self.export))
        for widget in self.sequence:
            widget.navigate.connect(self.move_focus)
        self.reveal = QTimer(self)
        self.reveal.setSingleShot(True)
        self.reveal.timeout.connect(self.ensure_current)
        self.tabs.button(0).setChecked(True)
        self.tabs.idToggled.connect(self.changed)
        self.adapt(1480, 900)

    def paintEvent(self, _):
        p = QPainter(self)
        g = QLinearGradient(0, 0, self.width() * 0.4, self.height())
        g.setColorAt(0, QColor(ink("#171c2c", "#f9fbff")))
        g.setColorAt(0.53, QColor(ink("#121723", "#ffffff")))
        g.setColorAt(1, QColor(ink("#141926", "#f9fbff")))
        p.fillRect(self.rect(), g)
        p.setPen(QColor(ink("#2a3143", "#dce3ee")))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.mark.isVisible():
            glyph(
                p,
                "brand",
                SUB,
                self.width() / 2
                if self.compact
                else self.col.contentsMargins().left()
                + self.brand.layout().contentsMargins().left()
                + 16,
                self.brand.height() / 2,
                34,
            )
        p.end()

    def move_focus(self, step):
        """Move the focus ring without entering a page or executing a tool."""
        visible = [b for b in self.sequence if b.isEnabled() and b.isVisible()]
        origin = self.sender()
        if origin not in visible:
            return
        item = visible[(visible.index(origin) + step) % len(visible)]
        item.setFocus(Qt.TabFocusReason)
        if self.listing.isAncestorOf(item):
            self.scroller.ensureWidgetVisible(item, 0, 4)

    def schedule(self):
        self.reveal.start(0)

    def ensure_current(self):
        target = self.start if self.start.isChecked() else self.tabs.checkedButton()
        if target and target.isVisible() and self.listing.isAncestorOf(target):
            self.scroller.ensureWidgetVisible(target, 0, 6)

    def changed(self, i, on):
        if not on:
            return
        group = self.order[i]
        if group != "Workspace":
            self.expanded = group
        self.sync()
        self.schedule()

    def toggle(self, group):
        self.reveal.stop()
        self.expanded = None if group == self.expanded else group
        self.sync()
        self.listing.layout().activate()
        self.scroller.ensureWidgetVisible(self.sections[group], 0, 4)
        if self.expanded == group:
            start = self.sections[group].y()
            self.scroller.verticalScrollBar().setValue(
                min(start, self.scroller.verticalScrollBar().maximum())
            )

    def sync(self):
        current = self.tabs.checkedId()
        for group, head in self.sections.items():
            open_ = group in ("Workspace", self.expanded)
            head.current = (
                self.tabs.button(current) if self.order.get(current) == group else None
            )
            head.setChecked(open_)
            head.setAccessibleDescription(
                ("Expanded" if open_ else "Collapsed") + f" · {head.count} tools"
            )
            head.setVisible(not self.compact or group != "Workspace")
            head.setEnabled(not self.compact)
            head.setFixedHeight(9 if self.compact else self.section_height)
            head.update()
            area = self.pages[group]
            area.tint = (
                "#8ba9ed" if group != "Workspace" and open_ and not self.compact else None
            )
            inset = 3 if area.tint else 0
            area.body.setContentsMargins(inset, inset, inset, 0)
            area.setVisible(self.compact or open_)
            area.update()
            if group != "Workspace":
                self.dividers[group].setVisible(not self.compact)
        count = 1 + len(GROUPS['Workspace']) + len(GROUPS.get(self.expanded, ()))
        available = self.available - 4 * self.section_height - 21
        height = max(40, min(60, available // count))
        if 45 <= height < 47 and self.available >= 600:
            height = 47
        if self.compact:
            height = 39
        for b in [self.start, *self.tabs.buttons()]:
            b.setFixedHeight(height)

    def adapt(self, w, h):
        self.compact = small = w < 1150 or self.pin.isChecked()
        wide = w >= 1390
        self.setFixedWidth(60 if small else 248 if wide else 222 if w >= 1240 else 208)
        self.title.setVisible(not small)
        self.title.setFont(font(16 if wide else 14 if w >= 1240 else 13, True, -0.55))
        self.mark.setVisible(not small or w < 1150)
        self.brand.layout().setContentsMargins(5 if w >= 1240 else 0, 0, 0, 0)
        self.pin.setVisible(w >= 1150)
        self.pin.setEnabled(w >= 1150)
        self.pin.setAccessibleName(
            "Expand navigation" if small else "Collapse navigation"
        )
        self.pin.setToolTip(self.pin.accessibleName() + "   ·   Ctrl+B")
        self.brand.setFixedHeight(
            (52 if small else 59) if h < 770 else (60 if small else 72)
        )
        self.col.setContentsMargins(
            8 if small else 12, 0, 8 if small else 12, 10 if h < 720 else 14
        )
        self.search.setFixedHeight(38)
        self.files.setFixedHeight(38)
        self.export.setFixedHeight(40)
        self.section_height = 36 if h >= 850 else 34
        self.available = (
            h
            - 30
            - self.brand.height()
            - 38
            - 11
            - 99
            - self.col.contentsMargins().bottom()
        )
        self.sync()
        self.schedule()
