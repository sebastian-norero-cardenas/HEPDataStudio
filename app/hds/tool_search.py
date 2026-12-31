# SPDX-License-Identifier: GPL-3.0-only
"""Keyboard and pointer navigation using the application's existing buttons."""

import re
import unicodedata
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
)

from .appearance import light, pigment
from .navigation import CENTER, accent, box, color, glyph, ink, string
from .style import font, label, stack
from .style import Combo, btn
from . import discovery

ALIAS = {
    "Suite studies": "hcs hdms collider dark matter dimuon materia oscura",
    "Results": "export publish informes resultados",
    "Data Studio": "csv datos tabla browse",
    "Columns": "columnas tipos",
    "Observables": "expressions formulas expresiones variables",
    "Match": "join merge cruce cruzar",
    "Regions": "cortes seleccion",
    "Scatter": "dispersion puntos",
    "Histogram": "histograma distribucion",
    "Curves": "curvas lineas",
    "Plot Studio": "plot grafico ejes",
    "Composer": "componer figuras paneles",
    "Statistics": "statistics estadistica ajustes",
    "Inference": "verosimilitud inferencia",
    "Constraints": "limites experimentales",
    "Statistical Workspace": "pyhf histfactory",
    "Statistical Inference": "pyhf histfactory cls",
    "Signal Morphing": "morph interpolation interpolacion plantilla senal masas hds 49",
    "Mass Scan & Global Inference": "mass scan masses masas global barrido cls brazil look elsewhere",
    "Exclusion & Limits": "cls exclusion limites",
    "Global Significance": "look elsewhere significacion",
}


def tokens(text):
    s = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(
        re.findall("[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c)))
    )


@dataclass
class Tool:
    button: object
    name: str
    detail: str
    section: str
    key: str
    aliases: str = ""
    goal: str = ""
    topic: str = ""
    reason: str = ""

    def score(self, query):
        if not query:
            return 0
        name = tokens(self.name)
        if query.startswith("ctrl ") or re.fullmatch(r"f[0-9]+", query):
            return 0 if tokens(self.key) == query else None
        exercise = re.fullmatch(r"(?:exercise|ejercicio|ex) *0*(\d+)", query)
        if exercise:
            return 0 if name.startswith(f"exercise {int(exercise[1]):02} ") else None
        info = " ".join(
            [
                name,
                tokens(self.detail),
                tokens(self.section),
                tokens(self.key),
                tokens(self.aliases),
                ALIAS.get(self.name, ""),
            ]
        )
        if not all(s in info for s in query.split()):
            return None
        if name == query or (self.key and tokens(self.key) == query):
            return 0
        if name.startswith(query):
            return 1
        if all(s in name for s in query.split()):
            return 2
        return 3 if query in ALIAS.get(self.name, "") else 4


def catalog(nav, tools):
    pages = [
        Tool(b, b.text(), b.detail, nav.order[nav.tabs.id(b)], b.shortcut)
        for b in nav.tabs.buttons()
    ]
    extras = [
        Tool(b, b.text().strip().replace("&&", "&"), b.toolTip(), "Suite studies", "")
        for b in tools
    ]
    return pages + extras


class ResultStyle(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(120, 54)

    def paint(self, p, opt, index):
        tool = index.data(Qt.UserRole)
        r = opt.rect
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.translate(r.topLeft())
        w, h = r.width(), r.height()
        sel = opt.state & QStyle.State_Selected
        over = opt.state & QStyle.State_MouseOver
        enabled = tool.button.isEnabled() and not tool.reason
        fg = ink("#e9ecfb", "#182942")
        sub = ink("#a2aec9", "#536483")
        fill = accent()
        if not enabled and not tool.reason:
            p.setOpacity(0.53)
        if sel or over:
            box(
                p,
                QRectF(1, 2, w - 3, h - 4),
                color(fill, 36 if sel else 16),
                color(fill, 67) if sel else None,
            )
        if hasattr(tool.button, "tint"):
            c = pigment(tool.button.tint)
            box(p, QRectF(11, 11, 32, 32), color(c, 25), None, 8)
            glyph(p, tool.button.key, c, 27, 27)
        else:
            box(p, QRectF(11, 11, 32, 32), QColor("#252940"), None, 8)
            tool.button.icon().paint(p, 17, 17, 20, 20)
        string(p, 55, 5, w - 195, 23, tool.name, 14, fg, True, -0.1)
        string(p, 55, 27, w - 195, 18, tool.reason or tool.detail, 12, sub)
        hint = tool.key or tool.section
        string(
            p,
            w - 132,
            0,
            115,
            54,
            hint if enabled else "Unavailable",
            12,
            fill if sel else sub,
            False,
            0,
            Qt.AlignRight | Qt.AlignVCenter,
        )
        p.restore()


class Finder(QDialog):
    def __init__(self, parent, nav, tools, *, examples=False):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Find a tool")
        self.setAccessibleName("Find a tool")
        self.tools = catalog(nav, tools)
        self.commands = list(discovery.commands(parent, self, Tool))
        self.examples = list(discovery.examples(parent, Tool))
        self.examples.sort(key=lambda t: (not t.name.startswith("Exercise "), t.name.casefold()))
        self.target = None
        self.resize(parent.size())
        self.move(parent.mapToGlobal(QPoint(0, 0)))
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.panel, body = stack(True, (15, 14, 15, 11), 8)
        self.panel.setFixedWidth(min(652, parent.width() - 40))
        self.query = QLineEdit()
        self.query.setFont(font(16))
        self.query.setTextMargins(4, 0, 0, 0)
        self.query.setPlaceholderText("Search tools, pages or shortcuts")
        self.query.setAccessibleName("Search tools, pages or shortcuts")
        self.query.setFixedHeight(44)
        self.query.setClearButtonEnabled(True)
        self.query.installEventFilter(self)
        head, row = stack(False, 0, 8)
        row.addWidget(self.query, 1)
        self.mode = btn(" Examples", "library", "Browse examples", "tiny", 40)
        self.mode.setCheckable(True)
        self.mode.setChecked(examples)
        row.addWidget(self.mode)
        body.addWidget(head)
        self.filters, row = stack(False, 0, 8)
        self.goal, self.topic = Combo(), Combo()
        for combo, attr, title in ((self.goal, "goal", "All goals"), (self.topic, "topic", "All physics topics")):
            combo.setAccessibleName("Filter examples by " + attr)
            combo.setFixedHeight(34)
            combo.addItems([title] + sorted({getattr(ex, attr) for ex in self.examples}))
            combo.currentIndexChanged.connect(self.refresh)
            row.addWidget(combo, 1)
        body.addWidget(self.filters)
        self.mode.toggled.connect(self.change_mode)
        self.summary = label("", 11, "#a3aec4", True, 0.85)
        self.summary.setFixedHeight(20)
        body.addWidget(self.summary)
        self.results = QListWidget()
        self.results.setAccessibleName("Matching tools")
        self.results.setItemDelegate(ResultStyle(self.results))
        self.results.setMouseTracking(True)
        self.results.setUniformItemSizes(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.visible_rows = 6 if parent.height() < 710 else 7
        self.results.setStyleSheet("QListWidget{background:transparent;border:none}")
        self.results.itemClicked.connect(self.choose)
        self.results.itemActivated.connect(self.choose)
        self.results.installEventFilter(self)
        body.addWidget(self.results)
        self.empty = label(
            "No matches. Try a shorter name or another keyword.", 14, "#a3aec4"
        )
        self.empty.setAlignment(CENTER)
        self.empty.setFixedHeight(110)
        body.addWidget(self.empty)
        self.help = label(
            "  ↑  ↓    Navigate          Enter    Open          Esc    Close",
            12,
            "#a3aec4",
        )
        self.help.setFixedHeight(25)
        body.addWidget(self.help)
        col.addSpacing(min(130, max(24, (parent.height() - 530) // 3)))
        col.addWidget(self.panel, 0, Qt.AlignHCenter)
        col.addStretch()
        self.query.textChanged.connect(self.refresh)
        self.change_mode(examples)

    def change_mode(self, examples):
        self.filters.setVisible(examples)
        self.mode.setText(" All tools" if examples else " Examples")
        self.mode.setToolTip("Back to tools and actions" if examples else "Browse examples")
        self.mode.setAccessibleName(self.mode.toolTip())
        prompt = "Search examples or exercise number" if examples else "Find a tool, action, exercise or shortcut"
        self.setWindowTitle("Examples" if examples else "Find a tool")
        self.setAccessibleName(self.windowTitle())
        self.query.setPlaceholderText(prompt)
        self.query.setAccessibleName(prompt)
        self.results.setAccessibleName("Matching examples" if examples else "Matching tools and actions")
        self.query.clear()
        self.refresh()
        self.query.setFocus()

    def refresh(self, *_):
        self.results.clear()
        self.help.setText("  ↑  ↓    Navigate          Enter    Open          Esc    Close")
        terms = tokens(self.query.text())
        rows = []
        browsing = self.mode.isChecked()
        source = self.examples if browsing else (self.tools + self.commands + self.examples if terms else self.tools)
        for t in source:
            if browsing and ((self.goal.currentIndex() and t.goal != self.goal.currentText())
                             or (self.topic.currentIndex() and t.topic != self.topic.currentText())):
                continue
            score = t.score(terms)
            if score is not None:
                rows.append((score, t))
        best = -1
        for i, (_, t) in enumerate(sorted(rows, key=lambda pair: pair[0])):
            item = QListWidgetItem(t.name)
            item.setData(Qt.UserRole, t)
            item.setData(Qt.AccessibleDescriptionRole, t.reason or t.detail)
            item.setToolTip(t.name + "   ·   " + (t.reason or t.detail))
            if not t.button.isEnabled():
                item.setFlags(Qt.NoItemFlags)
            elif best == -1:
                best = i
            self.results.addItem(item)
        self.results.setFixedHeight(54 * min(len(rows), self.visible_rows))
        self.results.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.results.setCurrentRow(best)
        self.results.scrollToTop()
        # Pin the search field to the same position for every result count.
        self.panel.layout().invalidate()
        self.panel.setFixedHeight(self.panel.layout().sizeHint().height())
        self.summary.setText(
            "  " + ("EXAMPLES" if browsing else "MATCHES" if terms else "ALL TOOLS") + "    /    " + str(len(rows))
        )

    def choose(self, item):
        if item is not None and self.target is None:
            t = item.data(Qt.UserRole)
            if t.reason:
                self.help.setText("  " + t.reason)
                return
            b = t.button
            if b.isEnabled():
                self.target = b
                self.accept()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress:
            k = event.key()
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.choose(self.results.currentItem())
                return True
            if k == Qt.Key_Escape:
                self.reject()
                return True
            if k in (Qt.Key_Up, Qt.Key_Down):
                step = 1 if k == Qt.Key_Down else -1
                idx = self.results.currentRow()
                for _ in range(self.results.count()):
                    idx = (idx + step) % self.results.count()
                    if self.results.item(idx).flags() & Qt.ItemIsEnabled:
                        self.results.setCurrentRow(idx)
                        break
                return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.reject()
        else:
            super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), color("#050814", 122 if light() else 168))
        rect = QRectF(self.panel.geometry())
        for i in range(12, 0, -1):
            box(p, rect.adjusted(-i, -i, i, i + 4), color("#070912", 4), None, 15 + i)
        box(
            p,
            rect,
            QColor(ink("#161b2a", "#ffffff")),
            QColor(ink("#37445d", "#d4dbea")),
            16,
        )
        p.end()
