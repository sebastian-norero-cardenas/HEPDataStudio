# SPDX-License-Identifier: GPL-3.0-only
"""Study table. Its local search never changes the analysis selection."""

from html import escape

import numpy as np
from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QSizePolicy, QToolTip, QWidget

from .appearance import pigment
from .figure_view import STYLES, as_image, panel_figure, save_as
from .center import Mark, Title, surface
from .navigation import ink
from .style import LAV, MINT, MUTE, SUB, Combo, btn, font, label, line, stack
from .table_data import ordered, rect, view
from .widgets import Records

AMBER = "#ffc581"
PROFILE_HINT = (
    "Each mini histogram splits the field range into 32 intervals.\n"
    "Taller bars mean more rows in that interval.\n"
    "Gray shows the full dataset. Color shows rows passing the filters.\n"
    "Click a profile to find the column in the table."
)


def stretch(w):
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.setMinimumWidth(0)
    return w


class Distribution(QWidget):
    picked = Signal(str)

    def __init__(self, tint):
        super().__init__()
        self.tint = tint
        self.standard = False
        self.cached_width = None
        self.key = None
        self.setFixedHeight(113)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleDescription(PROFILE_HINT)

    def show_counts(self, s, key):
        self.key = key
        self.cached_width = None
        original = s.src.values(key)
        log = (key == s.x and s.logx) or (key == s.y and s.logy)
        self.caption = key + ("   ·   log" if log else "")
        with np.errstate(all="ignore"):
            a = np.log10(original) if log else original
        mask = np.isfinite(a)
        x = a[mask]
        self.count = int(mask[s.ids].sum())
        self.n = len(x)
        self.total = np.zeros(32)
        self.kept = np.zeros(32)
        self.lo = self.hi = "—"
        if self.n:
            lo, hi = float(x.min()), float(x.max())
            self.lo, self.hi = (
                f"{original[mask].min():.4g}",
                f"{original[mask].max():.4g}",
            )
            if hi > lo:
                scale = max(abs(lo), abs(hi))
                with np.errstate(all="ignore"):
                    t = (a / scale - lo / scale) / (hi / scale - lo / scale)
                t = np.clip(np.nan_to_num(t), 0, 1)
                bins = np.minimum((t * 32).astype(int), 31)
            else:
                bins = np.full(len(a), 16)
            self.total = np.bincount(bins[mask], minlength=32)
            self.kept = np.bincount(bins[s.ids][mask[s.ids]], minlength=32)
        self.setAccessibleName(f"Field profile for {self.caption}")
        self.setToolTip(
            f"{self.caption}   ·   {self.count:,} selected / {self.n:,} plottable values\n"
            + PROFILE_HINT
        )
        self.update()

    def event(self, event):
        if event.type() == QEvent.ToolTip and self.key is not None:
            pos = event.pos()
            width = self.width() - 26
            if 13 <= pos.x() < 13 + width and 34 <= pos.y() < 82:
                step = width / len(self.total)
                i = min(int((pos.x() - 13) / step), len(self.total) - 1)
                area = QRectF(13 + i * step, 34, step, 48).toAlignedRect()
                text = (
                    f"Interval {i + 1} of {len(self.total)}\n"
                    f"Full source    {int(self.total[i]):,}\n"
                    f"Selected       {int(self.kept[i]):,}\n"
                    "Click to find this column in the table."
                )
                QToolTip.showText(event.globalPos(), text, self, area)
                return True
        return super().event(event)

    def mousePressEvent(self, event):
        if self.key:
            self.picked.emit(self.key)

    def standard_plot(self):
        w, h = max(33, self.width()), self.height()
        if self.cached_width != w:
            fig = panel_figure(w, h)
            # Preserve the native 32 hit boxes and the range labels, even in log space.
            ax = fig.add_axes((13 / w, (h - 82) / h, 1 - 26 / w, 48 / h))
            x = np.arange(32) + .5
            ax.bar(x, self.total, color="0.78", width=.95)
            ax.bar(x, self.kept, color="tab:blue", width=.95)
            ax.set(xlim=(0, 32), ylim=(0, max(1, max(self.total))), xticks=[], yticks=[])
            ax.set_title(self.caption, fontsize=9, loc="left", parse_math=False)
            ax.set_title(f"{self.count:,}", fontsize=8, loc="right")
            for pos, text, align in ((0, self.lo, "left"), (1, self.hi, "right")):
                ax.text(pos, -.17, text, ha=align, va="top", transform=ax.transAxes, fontsize=8)
            self.frame = as_image(fig)
            self.figure = fig
            self.cached_width = w
        return self.frame

    def save_view(self):
        if self.standard:
            self.standard_plot()
            return save_as(self, self.figure, name="field-profile")
        return save_as(self, widget=self, name="field-profile")

    def paintEvent(self, event):
        if self.key is None:
            return
        if self.standard:
            frame = self.standard_plot()
            p = QPainter(self)
            p.drawImage(self.rect(), frame)
            p.end()
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        tint = pigment(self.tint)
        muted = ink(SUB, "#485c77")
        surface(p, QRectF(0.5, 0.5, w - 1, 112), tint, self.underMouse())
        p.setPen(QColor(tint))
        p.setFont(font(13, True))
        p.drawText(
            13,
            22,
            p.fontMetrics().elidedText(self.caption, Qt.ElideRight, max(20, w - 88)),
        )
        p.setFont(font(11))
        p.setPen(QColor(muted))
        p.drawText(
            QRectF(1, 5, w - 14, 25), Qt.AlignRight | Qt.AlignVCenter, f"{self.count:,}"
        )
        step = (w - 26) / 32
        top = max(1, int(self.total.max()))
        for seq, color in ((self.total, ink("#44546e", "#cedaea")), (self.kept, tint)):
            for i, n in enumerate(seq):
                if n:
                    h = max(1, 48 * n / top)
                    p.fillRect(
                        QRectF(13 + i * step, 82 - h, max(1, step - 1.5), h),
                        QColor(color),
                    )
        p.setPen(QColor(muted))
        p.drawText(13, 101, self.lo)
        p.drawText(QRectF(1, 84, w - 14, 25), Qt.AlignRight | Qt.AlignVCenter, self.hi)
        p.end()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class Grid(Records):
    inspect = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setObjectName("studyGrid")
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setSelectionMode(QAbstractItemView.ContiguousSelection)
        self.setAlternatingRowColors(True)
        self.setToolTip(
            "Click a header to sort. Drag a rectangle and press Ctrl+C to copy TSV."
        )
        self.horizontalHeader().setSectionsClickable(True)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setSortIndicatorShown(True)
        self.horizontalHeader().sectionClicked.connect(self.sort_at)
        self.item = None

    def populate(self, s):
        self.item = s
        super().populate(s)
        self.model_data.included = np.zeros(s.src.size, dtype=bool)
        self.model_data.included[s.ids] = True
        self.model_data.browse = True
        self.widths = [
            v + 15
            if not i or s.src.profile[i - 1][1] not in ("Float64", "Derived")
            else min(
                v + 15,
                max(
                    130,
                    self.fontMetrics().horizontalAdvance(self.model_data.headers[i])
                    + 42,
                ),
            )
            for i, v in enumerate(self.widths)
        ]
        self.fit()

    def changed(self, index, prev):
        if index.isValid():
            r = int(self.model_data.ids[index.row()])
            self.inspect.emit(r, index.column())
            if r in self.item.ids:
                self.focused.emit(r)

    def highlight(self, row):
        if row is None or self.item is None:
            return
        ix = self.currentIndex()
        ids = self.model_data.ids
        if ix.isValid() and int(ids[ix.row()]) == row:
            return
        j = np.flatnonzero(ids == row)
        if not len(j):
            return
        self.selectionModel().blockSignals(True)
        self.setCurrentIndex(self.model_data.index(int(j[0]), max(0, ix.column())))
        self.selectionModel().blockSignals(False)
        self.inspect.emit(row, self.currentIndex().column())
        self.scrollTo(self.currentIndex(), QAbstractItemView.PositionAtCenter)

    def sort_at(self, column):
        t = self.item.table_view
        key = self.model_data.headers[column] if column else None
        t["desc"] = not t["desc"] if key == t["sort"] else False
        t["sort"] = key
        self.apply()

    def apply(self):
        s = self.item
        m = self.model_data
        ids = ordered(s)
        m.beginResetModel()
        m.ids = ids
        m.endResetModel()
        t = s.table_view
        j = s.src.raw.columns.index(t["sort"]) + 1 if t["sort"] is not None else 0
        self.horizontalHeader().setSortIndicator(
            j, Qt.DescendingOrder if t["desc"] else Qt.AscendingOrder
        )
        self.refreshed()
        self.highlight(s.focus)

    def copy(self):
        sel = self.selectionModel().selection()
        if not sel:
            return
        r = sel[0]
        text = rect(self.model_data, r.top(), r.left(), r.bottom(), r.right())
        QGuiApplication.clipboard().setText(text)
        self.notify(f"Copied {r.height():,} × {r.width():,} cells as TSV")

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy):
            self.copy()
        else:
            super().keyPressEvent(e)


class Desk(QWidget):
    def __init__(self, host):
        super().__init__()
        from PySide6.QtWidgets import QVBoxLayout

        self.host = host
        self.s = None
        self.busy = False
        l = QVBoxLayout(self)
        l.setContentsMargins(18, 16, 18, 8)
        l.setSpacing(12)
        row, r = stack(False, 0, 6)
        self.head_tools = r
        r.addWidget(Mark(1))
        head, t = stack(True, 0, 2)
        t.addWidget(Title("Data Studio"))
        from .readouts import ReadoutLabel
        self.note = stretch(ReadoutLabel(12, SUB))
        t.addWidget(self.note)
        r.addWidget(head, 1)
        self.imp = btn(
            " Import…",
            "folder",
            "Preview data and set column types   ·   Ctrl+I",
            "action",
            34,
            color=MINT,
        )
        self.imp.clicked.connect(lambda: host.staged("Import"))
        r.addWidget(self.imp)
        self.summary = btn(
            " Summary", "statistics", "Statistics on the selected rows", "border", 34
        )
        self.summary.clicked.connect(lambda: host.summary_button.click())
        r.addWidget(self.summary)
        for art, hint, fn in (
            ("folder", "Open project   ·   Ctrl+Shift+O", host.open_comparison),
            ("save", "Save study including analyses   ·   Ctrl+S", host.save_comparison),
            ("copy", "Save table snapshot…   ·   Ctrl+Alt+S   ·   Data, filters and observables only", host.table_snapshot),
        ):
            b = btn("", art, hint, "border", 34)
            b.clicked.connect(fn)
            r.addWidget(b)
        l.addWidget(row)
        self.summary_panel, v = stack(True, 0, 8)
        row, r = stack(False, 0, 10)
        self.profile_help = label("FIELD PROFILES   ⓘ", 10, MUTE, True, 1.3)
        self.profile_help.setToolTip(PROFILE_HINT)
        self.profile_help.setAccessibleDescription(PROFILE_HINT)
        self.profile_help.setCursor(Qt.WhatsThisCursor)
        r.addWidget(self.profile_help)
        self.profile_menu = btn(" Figures…", "hist", "Plot style and Save figure…", "tiny", 24, 13)
        self.profile_menu.clicked.connect(self.profile_options)
        r.addWidget(self.profile_menu)
        r.addStretch()
        r.addWidget(label("Gray   /   Full source", 11, SUB))
        r.addWidget(label("Color   /   Selected", 11, MINT))
        self.toggle_profiles = btn(
            "", "hist", "Show or hide field profiles", "border", 34, 17, "#86c8ff"
        )
        self.toggle_profiles.setCheckable(True)
        self.profiles_override = None
        self.toggle_profiles.clicked.connect(self.profile_visibility)
        self.head_tools.insertWidget(0, self.toggle_profiles)
        v.addWidget(row)
        row, r = stack(False, 0, 10)
        self.bars = []
        for tint in (LAV, MINT, AMBER):
            g = Distribution(tint)
            g.picked.connect(self.locate)
            r.addWidget(g, 1)
            self.bars.append(g)
        v.addWidget(row)
        l.addWidget(self.summary_panel)
        panel, pl = stack(True, (10, 10, 10, 8), 9, "card")
        l.addWidget(panel, 1)
        row, r = stack(False, 0, 7)
        self.scope = Combo()
        self.scope.addItems(["Selected", "All rows"])
        self.scope.setToolTip("Selected hides rejected rows. All rows shows them in gray.")
        self.scope.setFixedWidth(112)
        self.field = Combo()
        self.search = QLineEdit()
        self.search.setFixedHeight(36)
        self.search.setPlaceholderText("Find values…")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search raw table values")
        self.op = Combo()
        self.op.addItems(["Contains", "Exact"])
        self.op.setFixedWidth(112)
        self.op.setToolTip(
            "Contains ignores case. Exact compares the full, original cell including case."
        )
        self.clear = btn(
            "",
            "reset",
            "Clear search and restore selected rows in source order",
            "border",
            34,
        )
        self.copy = btn(
            "", "page", "Copy selected rectangle as TSV   ·   Ctrl+C", "border", 34
        )
        self.copy.clicked.connect(lambda: self.grid.copy())
        self.clear.clicked.connect(self.reset)
        for w, f in (
            (self.scope, 0),
            (self.field, 4),
            (self.op, 0),
            (self.search, 6),
            (self.clear, 0),
            (self.copy, 0),
        ):
            r.addWidget(w, f)
        pl.addWidget(row)
        self.grid = Grid()
        self.grid.refreshed = self.refreshed
        self.grid.notify = lambda x: host.state.setText(x)
        self.grid.focused.connect(host.focus_row)
        self.grid.inspect.connect(self.inspect)
        pl.addWidget(self.grid, 1)
        pl.addWidget(line())
        row, r = stack(False, (4, 0, 4, 0), 10)
        self.count = label("", 12, MINT, True)
        self.detail = stretch(ReadoutLabel(12, SUB))
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        r.addWidget(self.count)
        r.addWidget(self.detail, 1)
        pl.addWidget(row)
        self.warning = stretch(label("", 11, AMBER))
        pl.addWidget(self.warning)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(145)
        self.timer.timeout.connect(self.changed)
        self.search.textChanged.connect(self.queue)
        self.search.returnPressed.connect(self.changed)
        for w in (self.scope, self.field, self.op):
            w.currentIndexChanged.connect(self.changed)

    def queue(self):
        if not self.busy:
            self.timer.start()

    def changed(self):
        if self.busy or self.s is None:
            return
        self.timer.stop()
        t = self.s.table_view
        t.update(
            all=bool(self.scope.currentIndex()),
            query=self.search.text(),
            exact=bool(self.op.currentIndex()),
            field=self.field.currentData(),
        )
        self.grid.apply()

    def reset(self):
        if self.s:
            self.timer.stop()
            self.s.table_view = {}
            self.show_study(self.s)

    def show_study(self, s):
        if self.timer.isActive() and self.s is not None:
            self.s.table_view.update(
                all=bool(self.scope.currentIndex()),
                query=self.search.text(),
                exact=bool(self.op.currentIndex()),
                field=self.field.currentData(),
            )
        self.timer.stop()
        self.s = s
        self.busy = True
        src = s.src
        t = s.table_view = view(s, s.table_view)
        self.scope.setCurrentIndex(int(t["all"]))
        self.field.clear()
        self.field.addItem("All fields", None)
        for key in src.raw.columns:
            self.field.addItem(key, key)
        self.field.setCurrentIndex(max(0, self.field.findData(t["field"])))
        self.op.setCurrentIndex(int(t["exact"]))
        self.search.setText(t["query"])
        self.grid.populate(s)
        self.grid.apply()
        self.busy = False
        self.profiles()
        sep = {
            ",": "CSV",
            ";": "Semicolon",
            "\t": "TSV",
            "|": "Pipe",
            " ": "Whitespace",
        }.get(src.sep, "Table")
        summary = f"{sep}    ·    {src.size:,} rows    ·    {src.raw.width:,} fields    ·    Revision {src.revision}"
        self.note.present(summary, f"{src.size:,} rows  ·  {src.raw.width:,} fields",
                          f"{src.size:,} × {src.raw.width:,}", f"{src.size:,} rows")
        self.note.setToolTip(
            f"<b>{escape(src.path.name)}</b><br>{escape(summary)}<br>{escape(str(src.path.parent))}"
            f"<br><br>SHA-256<br><tt>{src.digest[:32]}<br>{src.digest[32:]}</tt>"
        )
        warnings = [row[0] for row in src.profile if "exact only" in row[-1]]
        self.warning.setVisible(bool(warnings))
        self.warning.setText(
            "Exact integers omitted on real axes if not representable   ·   "
            + ", ".join(warnings)
        )
        self.warning.setToolTip(self.warning.text())

    def profiles(self):
        s = self.s
        fields = list(
            dict.fromkeys(
                [
                    k
                    for k in (s.x, s.y, s.color, *s.src.numeric.columns)
                    if k is not None
                ]
            )
        )
        self.has_profiles = bool(fields)
        self.toggle_profiles.setEnabled(bool(fields))
        self.profile_visibility()
        for i, g in enumerate(self.bars):
            g.setVisible(i < len(fields))
            if i < len(fields):
                g.show_counts(s, fields[i])

    def profile_options(self):
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        for i, name in enumerate(STYLES):
            act = menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(self.bars[0].standard == bool(i))
            act.triggered[bool].connect(lambda _, value=bool(i): self.profile_style(value))
        menu.addSeparator()
        for bar in self.bars:
            if bar.isVisible() and bar.key is not None:
                menu.addAction("Save figure…   " + bar.key.replace("&", "&&"), bar.save_view)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.profile_menu.mapToGlobal(self.profile_menu.rect().bottomLeft()))

    def profile_style(self, standard):
        for bar in self.bars:
            bar.standard = standard
            bar.update()

    def profile_visibility(self, show=None):
        if show is not None:
            self.profiles_override = show
        enabled = (
            self.host.height() >= 705
            if self.profiles_override is None
            else self.profiles_override
        )
        self.toggle_profiles.setChecked(enabled)
        self.summary_panel.setVisible(
            bool(getattr(self, "has_profiles", False))
            and self.toggle_profiles.isChecked()
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "toggle_profiles"):
            self.profile_visibility()

    def locate(self, key):
        if self.grid.model_data.rowCount():
            col = self.s.src.raw.columns.index(key) + 1
            j = max(self.grid.currentIndex().row(), 0)
            self.grid.setCurrentIndex(self.grid.model_data.index(j, col))
            self.grid.scrollTo(
                self.grid.currentIndex(), QAbstractItemView.PositionAtCenter
            )

    def refreshed(self):
        t = self.s.table_view
        self.count.setText(f"{len(self.grid.model_data.ids):,} visible")
        selected = f"{len(self.s.ids):,} selected"
        order = selected + "   ·   Sort by " + (t['sort'] or 'source row')
        self.detail.present(order + "   ·   Display rounded   ·   Copy uses original cells",
                            order + "   ·   Display rounded", order, selected)

    def inspect(self, row, col):
        name = self.grid.model_data.headers[col]
        val = self.s.src.raw.item(row, col - 1) if col else str(row + 1)
        tag = "Selected" if row in self.s.ids else "Excluded by cuts"
        if col and name in self.s.src.results:
            from .expressions import REASONS

            tag += "   ·   " + REASONS[self.s.src.results[name].status[row]]
        item = f"Row {row + 1:,}   ·   {tag}"
        exact = f"{item}   ·   {name}    {val or 'Blank'}"
        self.detail.present(exact, f"{item}   ·   {name}    …", item)
        self.detail.setToolTip(escape(exact))
        if row not in self.s.ids:
            self.host.unfocus_excluded()
