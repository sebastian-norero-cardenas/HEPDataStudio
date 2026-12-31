# SPDX-License-Identifier: GPL-3.0-only
"""Desktop layout shared by the two HistFactory analysis dialogs."""

from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
)

from .center import panel as metric_panel
from .constraint_ui import free, small, wrap
from .cutflow_ui import columns
from .instrument import workbench
from .search_task import SearchDialog
from .signal_ui import pick
from .style import LAV, MINT, SUB, TEXT, btn, label, line, stack
from .suite_dialogs import AMBER, BLUE, PINK


class ScanLayout(SearchDialog):
    def layout_scan(self, title, section, modes, keys, models, icons):
        self.origin = None
        self.ax = None
        self.loading = True
        self.actions = {}
        col, h = workbench(self, title, (1510, 923))
        h.addStretch()
        for k, name, icon in [
            ("open", "Open", "folder"),
            ("csv", "CSV", "table"),
            ("figure", "Figure", "download"),
            ("zip", "Save ZIP", "save"),
        ]:
            b = btn(" " + name, icon, kind="primary" if k == "zip" else "border")
            self.actions[k] = b
            h.addWidget(b)
            b.clicked[bool].connect(lambda _, key=k: self.action(key))
        body, row = stack(False, 0, 10)
        col.addWidget(body, 1)
        nav, l = stack(True, (8, 14, 8, 10), 6, "card")
        nav.setFixedWidth(151)
        self.workbench.left = nav
        nav.setObjectName("toolControls")
        row.addWidget(nav)
        l.addWidget(small("   " + section))
        self.views = QButtonGroup(self)
        for j, (view_title, icon, color) in enumerate(
            zip(
                modes,
                icons,
                [MINT, LAV, BLUE, PINK, AMBER, "#8ed9ed", "#a8de8a", "#d2afff"],
                strict=True,
            )
        ):
            if j in (4, 6):
                l.addWidget(line())
            b = self.workbench.tab(view_title, icon)
            b.tint = color
            b.setFixedHeight(38)
            self.views.addButton(b, j)
            l.addWidget(b)
        self.views.button(0).setChecked(True)
        self.views.idClicked.connect(self.render)
        l.addStretch()
        self.badge = wrap("", MINT)
        l.addWidget(self.badge)
        center, mid = stack(True, 0, 9)
        row.addWidget(center, 1)
        bar, h = stack(False, 0, 7)
        mid.addWidget(bar)
        self.cards = []
        for color in (MINT, LAV, BLUE, AMBER):
            box, c = metric_panel(color, True, (11, 10, 10, 10), 5)
            items = [
                free(label("", size, ink, bold))
                for size, ink, bold in (
                    (11, SUB, True),
                    (21, color, True),
                    (11, SUB, False),
                )
            ]
            for item in items:
                c.addWidget(item)
            h.addWidget(box, 1)
            self.cards.append(items)
        pane, c = stack(True, 11, 6, "card")
        mid.addWidget(pane, 1)
        header, h = stack(False, 0, 5)
        self.title = free(label("", 14, TEXT, True))
        h.addWidget(self.title, 1)
        self.dataset = pick(list(keys))
        h.addWidget(self.dataset)
        self.dataset.currentIndexChanged.connect(self.render)
        self.tag = label("", 12, MINT, True)
        h.addWidget(self.tag)
        c.addWidget(header)
        self.deck = QStackedWidget()
        c.addWidget(self.deck, 1)
        self.fig = Figure()
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.inspect)
        self.table = QTableWidget()
        columns(self.table, None)
        self.deck.addWidget(self.canvas.pane())
        self.deck.addWidget(self.table)
        notes, c = stack(True, (11, 10, 11, 10), 5, "card")
        mid.addWidget(notes)
        self.detail = free(label("", 13, TEXT, True))
        self.hint = free(label("", 12, MINT))
        self.warn = free(label("", 12, AMBER))
        for item in [self.detail, self.hint, self.warn]:
            c.addWidget(item)
        right, r = stack(True, 12, 8, "card")
        right.setFixedWidth(282)
        self.workbench.place(row, right, right)
        self.sample = pick(list(models))
        self.sample.activated.connect(self.select)
        r.addWidget(self.workbench.section("New blind analysis"))
        r.addWidget(self.sample)
        self.source_label = wrap("", BLUE)
        r.addWidget(self.source_label)
        r.addWidget(line())
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        r.addWidget(sc, 1)
        box, side = stack(True, (1, 2, 6, 5), 8)
        sc.setWidget(box)
        return col, r, side

    def put(self, w, t):
        w.setToolTip(t)
        w.setText(w.fontMetrics().elidedText(t, Qt.ElideRight, max(w.width(), 1)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start(80)
