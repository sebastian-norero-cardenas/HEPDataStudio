# SPDX-License-Identifier: GPL-3.0-only
"""Small modal editors. No board mutation until acceptance."""

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QVBoxLayout,
)

from .dialogs import StudioDialog
from .curves import COLORS, LINES, MARKERS, make_series, suggest, unique_name, validate
from .style import MINT, SUB, TEXT, Combo, btn, label, line


class Editor(StudioDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(462)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(22, 20, 22, 20)
        self.body.setSpacing(11)
        self.body.addWidget(label(title, 20, TEXT, True, -0.5))

    def entry(self, title, text):
        row = QHBoxLayout()
        name = label(title, 12, SUB)
        name.setFixedWidth(98)
        row.addWidget(name)
        edit = QLineEdit(text)
        edit.setFixedHeight(35)
        row.addWidget(edit, 1)
        self.body.addLayout(row)
        return edit

    def choice(self, title, items=(), initial=None):
        row = QHBoxLayout()
        name = label(title, 12, SUB)
        name.setFixedWidth(98)
        row.addWidget(name)
        pick = Combo()
        pick.addItems(items)
        if initial is not None:
            pick.setCurrentText(initial)
        row.addWidget(pick, 1)
        self.body.addLayout(row)
        return pick

    def finish(self, text="Apply"):
        self.note = label("", 12, SUB)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(30)
        self.body.addWidget(self.note)
        row = QHBoxLayout()
        cancel = btn("Cancel", kind="border", size=35)
        cancel.clicked.connect(self.reject)
        self.apply = btn(text, kind="primary", size=35)
        self.apply.setDefault(True)
        self.apply.clicked.connect(self.accept)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(self.apply)
        self.body.addLayout(row)

    def message(self, msg, ok):
        self.note.setStyleSheet("color:" + (MINT if ok else "#ffba92"))
        self.note.setText(msg)
        self.apply.setEnabled(ok)


class AddSeries(Editor):
    def __init__(self, parent, board, studies, chosen):
        super().__init__(parent, "Add series")
        self.board = board
        self.studies = studies
        self.body.addWidget(label("Choose sources that share the same X and Y columns.", 12, SUB))
        self.files = QListWidget()
        self.files.setStyleSheet(
            "QListWidget{background:#181e2d;border:1px solid #383f54;border-radius:7px;padding:4px} QListWidget::item{padding:4px}"
        )
        self.files.setSelectionMode(QAbstractItemView.NoSelection)
        self.files.setFixedHeight(min(115, 24 + 29 * len(studies)))
        for i, (s, caption) in enumerate(studies):
            item = QListWidgetItem(f"{caption}    ·    {len(s.ids):,} selected")
            item.setToolTip(str(s.src.path))
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if any(s is v for v in chosen) else Qt.Unchecked)
            self.files.addItem(item)
            if item.checkState() == Qt.Checked:
                self.files.scrollToItem(item)
        self.body.addWidget(self.files)
        self.x = self.choice("X column")
        self.y = self.choice("Y column")
        self.split = self.choice("Split by")
        self.order = self.choice("Draw order", ["Source order", "Ascending X within each run"])
        self.mode = self.choice("Destination", ["Append to current plot", "Start a new plot"])
        self.mode.setCurrentIndex(
            int(
                not board.series
                or (board.demo and any(not any(s is c.study for c in board.series) for s in chosen))
            )
        )
        if not board.series:
            self.mode.setDisabled(True)
        self.finish("Add series")
        self.files.itemChanged.connect(self.sources)
        self.sources()
        for w in (self.x, self.y, self.split, self.order, self.mode):
            w.currentIndexChanged.connect(self.check)

    def sources(self):
        self.available = [
            s for i, (s, _) in enumerate(self.studies) if self.files.item(i).checkState() == Qt.Checked
        ]
        names = []
        groups = []
        if self.available:
            first = self.available[0]
            names = [
                k
                for k in first.src.numeric.columns
                if all(k in s.src.numeric.columns for s in self.available)
            ]
            groups = [
                k for k in first.src.raw.columns if all(k in s.src.raw.columns for s in self.available)
            ]
        for combo in (self.x, self.y, self.split):
            combo.blockSignals(True)
            combo.clear()
        self.x.addItems(names)
        self.y.addItems(names)
        self.split.addItem("One series per file", None)
        for col in groups:
            self.split.addItem(col, col)
        if names:
            x, y, group = suggest(first)
            self.x.setCurrentText(x if x in names else names[0])
            self.y.setCurrentText(y if y in names else names[min(1, len(names) - 1)])
            if group in groups:
                self.split.setCurrentIndex(self.split.findData(group))
        for combo in (self.x, self.y, self.split):
            combo.blockSignals(False)
        self.check()

    def check(self, *_):
        if not self.available:
            self.message("Select at least one source.", False)
            return
        if not self.x.count():
            self.message("No shared numeric columns. Add each file separately.", False)
            return
        self.items = []
        self.clear_first = self.mode.currentIndex() == 1
        existing = [] if self.clear_first else self.board.series
        try:
            for s in self.available:
                group = self.split.currentData()
                items = make_series(
                    s,
                    self.x.currentText(),
                    self.y.currentText(),
                    group,
                    start=len(existing) + len(self.items),
                    prefix=s.src.path.stem if len(self.available) > 1 else "",
                )
                for c in items:
                    c.name = unique_name(c.name, existing + self.items)
                    c.sort = bool(self.order.currentIndex())
                    self.items.append(c)
            validate(existing + self.items)
            if len(existing) + len(self.items) > 64:
                raise ValueError("A comparison supports 64 series. Choose fewer groups.")
        except ValueError as error:
            self.message(str(error), False)
            return
        summary = f"{len(self.items)} series   ·   Values are used as recorded. Check axis units."
        if self.clear_first and self.board.series:
            summary += " Current curves will be replaced."
        self.message(summary, True)


class StyleEditor(Editor):
    def __init__(self, parent, board, c):
        super().__init__(parent, "Edit series")
        self.c = c
        self.others = [v for v in board.series if v is not c]
        detail = label(f"{c.study.src.path.name}   ·   {c.x}  /  {c.y}", 12, SUB)
        detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.body.addWidget(detail)
        self.name = self.entry("Legend", c.name)
        self.style = self.choice("Line", list(LINES), c.line)
        self.marker = self.choice("Marker", list(MARKERS), c.marker)
        self.order = self.choice("Draw order", ["Source order", "Ascending X within each run"])
        self.order.setCurrentIndex(int(c.sort))
        self.body.addWidget(line())
        row = QHBoxLayout()
        self.palette = []
        for color in COLORS:
            b = btn("", hint=color, size=26)
            b.clicked[bool].connect(lambda _, v=color: self.choose(v))
            self.palette.append(b)
            row.addWidget(b)
        self.custom = btn("Custom", kind="border", size=32)
        self.custom.clicked.connect(self.custom_color)
        row.addWidget(self.custom)
        self.body.addLayout(row)
        self.finish()
        self.choose(c.color)
        self.name.textChanged.connect(self.check)
        self.style.currentIndexChanged.connect(self.check)
        self.marker.currentIndexChanged.connect(self.check)
        self.check()

    def choose(self, color):
        self.color = color
        for k, b in enumerate(self.palette):
            rim = "2px solid white" if color.lower() == COLORS[k].lower() else "1px solid #42485b"
            b.setStyleSheet(f"background:{COLORS[k]};border:{rim};border-radius:13px")
        self.custom.setStyleSheet(f"color:{color}")
        self.custom.setToolTip(color)

    def custom_color(self):
        new = QColorDialog.getColor(QColor(self.color), self, "Series color")
        if new.isValid():
            self.choose(new.name())

    def check(self, *_):
        name = self.name.text().strip()
        if not name or any(s.name == name for s in self.others):
            self.message("Choose a unique, nonempty name.", False)
        elif self.marker.currentText() == "None" and self.style.currentText() == "Points":
            self.message("Choose a marker for a points-only series.", False)
        else:
            self.message("Filtered rows and invalid samples break the line.", True)

    def result_series(self):
        return replace(
            self.c,
            name=self.name.text().strip(),
            color=self.color,
            line=self.style.currentText(),
            marker=self.marker.currentText(),
            sort=bool(self.order.currentIndex()),
        )


class Labels(Editor):
    def __init__(self, parent, b):
        super().__init__(parent, "Plot labels")
        self.title = self.entry("Title", b.title)
        self.x = self.entry("X label", b.xlabel)
        self.y = self.entry("Y label", b.ylabel)
        self.finish()
        self.math = b.paper.math
        for field in (self.title, self.x, self.y):
            field.textChanged.connect(self.validate_labels)
        self.validate_labels()

    def validate_labels(self, *args):
        from .figure_spec import text_ok

        try:
            for field in (self.title, self.x, self.y):
                text_ok(field.text(), self.math)
        except ValueError as error:
            self.message(str(error), False)
            return
        self.message("Labels apply to the entire comparison. They do not convert units.", True)
