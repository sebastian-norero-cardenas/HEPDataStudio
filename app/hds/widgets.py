# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QKeySequence,
    QLinearGradient,
    QPainter,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .dialogs import StudioDialog
from .data import OPS, Cut
from .navigation import ink
from .plot import GRADIENT, limits
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    font,
    label,
    line,
)

ROOT_INDEX = QModelIndex()


class RecordModel(QAbstractTableModel):
    browse = False

    def __init__(self, study, profile=False):
        super().__init__()
        self.study = study
        self.ids = study.ids
        self.profile = profile
        self.headers = (
            [
                "Column",
                "Type",
                "Valid",
                "Missing",
                "NaN / Inf",
                "Minimum",
                "Maximum",
                "Notes",
            ]
            if profile
            else ["Row"] + study.src.raw.columns
        )

    def rowCount(self, parent=ROOT_INDEX):
        return (
            0
            if parent.isValid()
            else len(self.study.src.profile)
            if self.profile
            else len(self.ids)
        )

    def columnCount(self, parent=ROOT_INDEX):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, i, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role in (Qt.DisplayRole, Qt.ToolTipRole):
            if role == Qt.ToolTipRole and not self.profile and i == 0:
                return "Original row number in the source table. Sorting keeps this number."
            return self.headers[i]
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignVCenter | Qt.AlignLeft)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return
        c, r = index.column(), index.row()
        if role == Qt.ForegroundRole:
            if self.browse:
                if self.study.table_view.get("all") and not self.included[self.ids[r]]:
                    muted = QColor(ink("#afb9cc", "#435370"))
                    muted.setAlpha(177)
                    return muted
                if c:
                    for k, color in (
                        (self.study.x, ink(LAV, "#5942a8")),
                        (self.study.y, ink(MINT, "#006e61")),
                        (self.study.color, ink("#ffc581", "#884b08")),
                    ):
                        if k == self.headers[c]:
                            return QColor(color)
            if self.profile and c == 1:
                return QColor(
                    ink(MINT, "#006e61")
                    if self.study.src.profile[r][1] == "Float64"
                    else ink(SUB, "#4f617b")
                )
            if c == 0:
                return QColor(ink(LAV, "#5942a8") if self.profile else ink(MUTE, "#53627c"))
            if not self.profile and self.headers[c] in (self.study.x, self.study.y):
                return QColor(ink("#e6e8fa", "#1b304d"))
        if role not in (Qt.DisplayRole, Qt.ToolTipRole, Qt.UserRole):
            return
        if self.profile:
            result = self.study.src.profile[r][c]
        else:
            row = int(self.ids[r])
            result = str(row + 1) if not c else self.study.src.raw.item(row, c - 1)
            if (
                self.browse
                and c
                and role == Qt.DisplayRole
                and len(result) > 12
                and self.study.src.profile[c - 1][1] in ("Float64", "Derived")
            ):
                x = self.study.src.numeric.item(row, self.headers[c])
                if x is not None:
                    return f"{x:.7g}"
        if role == Qt.ToolTipRole:
            from html import escape

            return "<pre>" + escape(result) + "</pre>"
        return result


class Records(QTableView):
    focused = Signal(int)

    def __init__(self, profile=False):
        super().__init__()
        self.profile = profile
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setFont(font(13))
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(31)
        h = self.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h.setFont(font(12, True))
        h.setFixedHeight(32)
        h.setMinimumSectionSize(54)
        self.setMinimumHeight(55)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setToolTip("Select a row to inspect it. Ctrl+C copies the current cell.")

    def populate(self, s):
        self.model_data = RecordModel(s, self.profile)
        self.setModel(self.model_data)
        self.selectionModel().currentChanged.connect(self.changed)
        self.widths = []
        metrics = self.fontMetrics()
        for i, name in enumerate(self.model_data.headers):
            values = [
                str(self.model_data.data(self.model_data.index(j, i)))
                for j in range(min(self.model_data.rowCount(), 25))
            ]
            self.widths.append(
                min(
                    320,
                    max(
                        67 if self.profile or not i else 105,
                        metrics.horizontalAdvance(name) + 28,
                        max(
                            (metrics.horizontalAdvance(v) + 32 for v in values),
                            default=0,
                        ),
                    ),
                )
            )
        self.fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def fit(self):
        if not hasattr(self, "widths"):
            return
        spare = max(0, self.viewport().width() - sum(self.widths) - 2)
        for i, w in enumerate(self.widths):
            if i > 0:
                w += spare // max(1, len(self.widths) - 1)
            self.setColumnWidth(i, w)

    def changed(self, index, _previous):
        if index.isValid() and not self.profile:
            self.focused.emit(int(self.model_data.study.ids[index.row()]))

    def highlight(self, row):
        if row is None or self.profile:
            return
        ids = self.model_data.study.ids
        j = int(ids.searchsorted(row))
        if j == len(ids) or ids[j] != row:
            return
        if j != self.currentIndex().row():
            self.selectionModel().blockSignals(True)
            self.setCurrentIndex(self.model_data.index(j, 0))
            self.selectionModel().blockSignals(False)
            self.scrollTo(self.currentIndex(), QAbstractItemView.PositionAtCenter)

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy) and self.currentIndex().isValid():
            QGuiApplication.clipboard().setText(self.currentIndex().data())
        else:
            super().keyPressEvent(e)


class Gradient(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(142, 8)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, self.width(), 0)
        for j, c in enumerate(GRADIENT):
            grad.setColorAt(j / (len(GRADIENT) - 1), QColor(c))
        p.setBrush(grad)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, self.width(), 8), 4, 4)
        p.end()


class Legend(QFrame):
    def __init__(self):
        super().__init__()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(5)
        row = QHBoxLayout()
        self.low = label("", 11, SUB)
        self.high = label("", 11, SUB)
        self.name = label("", 12, TEXT, True)
        row.addWidget(self.low)
        row.addStretch()
        row.addWidget(self.name)
        row.addStretch()
        row.addWidget(self.high)
        col.addLayout(row)
        col.addWidget(Gradient())
        self.setFixedWidth(142)

    def fill(self, s):
        self.setVisible(s.color is not None and len(s.drawn) > 0)
        if s.color is None or not len(s.drawn):
            return
        lo, hi = limits(s.src.values(s.color)[s.drawn])
        self.low.setText(f"{lo:.3g}")
        self.high.setText(f"{hi:.3g}")
        self.name.setText(
            self.name.fontMetrics().elidedText(
                s.label(s.color),
                Qt.ElideRight,
                max(
                    0, 132 - self.low.sizeHint().width() - self.high.sizeHint().width()
                ),
            )
        )
        self.setToolTip(f"{s.color}   {lo:g} to {hi:g}")


def excluded_rows():
    choice = Combo()
    choice.setAccessibleName("Excluded rows in Data Studio")
    choice.addItems(["Hidden", "Faded"])
    choice.setFixedHeight(32)
    choice.setToolTip("Show rejected rows in gray. They stay outside the selection.")
    return choice


def excluded_choice():
    choice = Combo()
    choice.setAccessibleName("Excluded events in histogram")
    choice.addItems(["Hidden", "Gray", "Faded"])
    choice.setFixedHeight(32)
    choice.setStatusTip("Show events rejected by any filter. Statistics use selected events only.")
    return choice


class FilterDialog(StudioDialog):
    def __init__(self, s, parent, index=None):
        super().__init__(parent)
        self.s = s
        self.index = index
        self.origin = None
        self.setWindowTitle("Selection filter")
        self.setMinimumWidth(455)
        l = QVBoxLayout(self)
        l.setContentsMargins(24, 22, 24, 22)
        l.setSpacing(13)
        l.addWidget(
            label("Add a filter" if index is None else "Edit filter", 21, TEXT, True)
        )
        l.addWidget(
            label(
                "All filters apply together. Blank and nonfinite entries are excluded.",
                12,
                SUB,
            )
        )
        l.addSpacing(3)
        l.addWidget(label("Column", 13, TEXT, True))
        self.column = Combo()
        self.column.addItems(s.src.numeric.columns)
        self.column.setCurrentText(s.x if s.x is not None else s.y)
        l.addWidget(self.column)
        row = QHBoxLayout()
        self.op = Combo()
        self.op.setFixedWidth(80)
        self.op.addItems(list(OPS))
        self.val = QLineEdit()
        self.val.setFixedHeight(36)
        self.val.setPlaceholderText("Type a number or use the selected row")
        row.addWidget(self.op)
        row.addWidget(self.val, 1)
        l.addLayout(row)
        from PySide6.QtGui import QIntValidator

        line_row = QHBoxLayout()
        line_row.addWidget(label("Source row", 12, SUB))
        self.row_number = QLineEdit(str(s.focus + 1 if s.focus is not None else 1))
        self.row_number.setValidator(QIntValidator(1, s.src.size, self))
        self.row_number.setFixedSize(94, 32)
        self.row_number.textChanged.connect(self.validate_row)
        line_row.addWidget(self.row_number)
        self.take = btn(" Use value", "target", kind="action", color=LAV)
        self.take.clicked.connect(self.from_row)
        line_row.addWidget(self.take)
        line_row.addStretch()
        l.addLayout(line_row)
        l.addSpacing(2)
        l.addWidget(line())
        self.detail = label("", 12, SUB)
        self.count = label("", 14, MINT, True)
        l.addWidget(self.detail)
        l.addWidget(self.count)
        self.row_display = None
        if s.page == 1:
            display = QHBoxLayout()
            display.addWidget(label("Excluded rows", 13, TEXT, True))
            self.row_display = excluded_rows()
            self.row_display.setCurrentIndex(int(s.table_view.get("all", False)))
            display.addWidget(self.row_display, 1)
            l.addLayout(display)
        self.excluded = None
        if s.histogram_active:
            display = QHBoxLayout()
            display.addWidget(label("Excluded events", 13, TEXT, True))
            self.excluded = excluded_choice()
            self.excluded.setCurrentText(s.excluded_style)
            display.addWidget(self.excluded, 1)
            l.addLayout(display)
            l.addWidget(label("Histogram only. Statistics use selected events.", 12, SUB))
        l.addSpacing(3)
        buttons = QHBoxLayout()
        self.apply = btn("Apply filter", kind="primary", size=36)
        self.apply.setDefault(True)
        cancel = btn("Cancel", kind="border", size=36)
        cancel.clicked.connect(self.reject)
        self.apply.clicked.connect(self.accept)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.apply)
        l.addLayout(buttons)
        if index is not None:
            old = s.cuts[index]
            self.column.setCurrentText(old.name)
            self.op.setCurrentText(old.op)
            self.val.setText(old.text)
            self.origin = old.row
        self.val.textChanged.connect(self.manual)
        self.column.currentIndexChanged.connect(self.change_column)
        self.op.currentIndexChanged.connect(self.update_count)
        self.update_count()
        self.val.setFocus()

    def change_column(self, *_):
        if self.origin is not None:
            self.row_number.setText(str(self.origin))
            self.from_row()
        else:
            self.manual()

    def manual(self, *_):
        self.origin = None
        self.update_count()

    def validate_row(self):
        text = self.row_number.text()
        self.take.setEnabled(text.isdecimal() and 1 <= int(text) <= self.s.src.size)

    def from_row(self):
        if not self.take.isEnabled():
            return
        row = int(self.row_number.text())
        key = self.column.currentText()
        token = self.s.src.raw.item(row - 1, key)
        src = self.s.src
        if src.recipe and key not in src.results:
            if token.strip() in src.recipe["missing"]:
                token = ""
            elif src.recipe["decimal"] == ",":
                token = token.replace(",", ".")
        self.val.setText(token)
        self.origin = row
        self.update_count()

    def update_count(self, *_):
        self.cut = Cut(
            self.column.currentText(),
            self.op.currentText(),
            self.val.text(),
            self.origin,
        )
        try:
            value = self.s.src.threshold(self.cut)
        except ValueError as e:
            self.apply.setEnabled(False)
            self.detail.setText(str(e))
            self.count.setText(f"{len(self.s.ids):,} rows currently selected")
            return
        cuts = self.s.cuts.copy()
        if self.index is not None:
            cuts.pop(self.index)
        n = len(self.s.src.select(cuts + [self.cut]))
        self.detail.setText(
            (
                f"Exact   {value}"
                if self.cut.name in self.s.src.integers
                else f"Binary64   {value:.17g}"
            )
            + (
                f"    ·    Row {self.origin:,}"
                if self.origin
                else "    ·    Typed limit"
            )
        )
        share = f"{n / self.s.src.size:.2%}" if self.s.src.size else "—"
        self.count.setText(f"{len(self.s.ids):,}  →  {n:,} selected   ·   {share} of source")
        self.apply.setEnabled(True)
