# SPDX-License-Identifier: GPL-3.0-only
"""Statistics workspace. Draft settings are separate from the active result."""

from dataclasses import replace

import numpy as np
from .figure_view import StudioCanvas
from .appearance import pigment
from matplotlib.figure import Figure
from matplotlib.ticker import FixedLocator, MaxNLocator
from .readouts import ReadoutLabel
from PySide6.QtCore import QAbstractTableModel, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QTableView,
    QWidget,
)

from .center import Mark, Title
from .center import panel as metric_panel
from .data import number
from .fit_controls import ComparisonDialog, ParameterDialog, parameter_count
from .inference import LEVELS, POISSON, RESONANCES, VOIGT, WLS
from .inspector import Inspector
from .quantity_ui import Quantities
from .spectrum import default_spec, uniform
from .stat_io import data_header, row_at
from .stat_plot import chart_for, live
from .statistics import (
    EVENTS,
    EXP,
    GAUSS,
    LORENTZ,
    MODELS,
    NONE,
    POINTS,
    POLY,
    FitSpec,
    fit,
    from_histogram,
    labels,
    probability,
)
from .studio_spec import default
from .studio_ui import combo, field, flexible, row
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    btn,
    font,
    icon,
    label,
    line,
    stack,
    symbol,
)

PINK = "#ff95ae"
AMBER = "#ffb576"
CYAN = "#81cafa"
NAMES = {
    "S": "Signal area",
    "Γ": "Full width",
    "H": "Peak height",
    "μ": "Centre",
    "σ": "Gaussian σ",
    "γ": "Half width",
    "B": "Background",
    "A": "Level at pivot",
    "k": "Exponent",
}
FORMULAS = {
    GAUSS: "H exp[−(x − μ)² / (2σ²)]",
    LORENTZ: "H / [1 + ((x − μ) / γ)²] + B",
    EXP: "A exp[k (x − x₀)]",
    POLY: "Σ cⱼ tʲ     ·     t = (x − x₀) / s",
    NONE: "Preview data and uncertainties",
}


for model in RESONANCES:
    core = "S · V(x − μ, σ, Γ/2)" if model.startswith(VOIGT) else "S · BW(x − μ, Γ)"
    FORMULAS[model] = core + (
        " + B exp[k(x−x₀)]"
        if model.endswith("exponential")
        else " + B"
        if model.endswith("constant")
        else ""
    )


def val(x, digits=6):
    if isinstance(x, (float, np.floating)):
        return f"{x:.{digits}g}" if np.isfinite(x) else "—"
    return str(x)


def button(title, tip):
    b = btn(title, hint=tip, kind="tiny", size=29)
    b.setCheckable(True)
    return b


class TableData(QAbstractTableModel):
    def __init__(self, r, kind):
        super().__init__()
        self.r, self.kind = r, kind
        self.short = False
        self.size = len(r.data.x) if kind == "raw" else len(r.names)
        if kind == "ranking":
            self.size = len(r.ranking)
            self.headers = [
                "Model",
                "Free",
                r.statistic + " / ndf",
                "p  (approx.)",
                "AIC",
                "Δ AIC",
                "BIC",
                "Δ BIC",
            ]
        elif kind == "interval":
            self.headers = [
                "Parameter",
                "Estimate",
                "Std. error",
                "Lower",
                "Upper",
                "Initial",
                "Min",
                "Max",
            ]
        elif kind == "raw":
            self.keys = data_header(r)
            self.headers = [
                "Dev. res."
                if k == "deviance_residual"
                else k.replace("_", " ").capitalize()
                for k in self.keys
            ]
        elif kind == "params":
            self.headers = ["Param.", "Estimate", "Std. error"]
        else:
            self.headers = ["", *r.names]

    def rowCount(self, parent=None):
        return self.size

    def columnCount(self, parent=None):
        return len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        i, j = index.row(), index.column()
        r = self.r
        if self.kind == "ranking":
            row = r.ranking[i]
            ok = row["status"] == "ok"
            active = row["model"] == r.spec.model
            if role == Qt.TextAlignmentRole:
                return Qt.AlignCenter if j else Qt.AlignVCenter | Qt.AlignLeft
            if role == Qt.ForegroundRole:
                if not ok:
                    return QColor(pigment(AMBER))
                if not j:
                    return QColor(pigment(MINT if active else TEXT))
                if j == 3 and row["p_approx"] < 0.01:
                    return QColor(pigment(AMBER))
                if (j == 5 and row["delta_AIC"] == 0) or (
                    j == 7 and row["delta_BIC"] == 0
                ):
                    return QColor(pigment(MINT))
                return QColor(pigment(TEXT if j in (2, 4, 6) else SUB))
            if role == Qt.BackgroundRole and active:
                return QColor(47, 190, 172, 27)
            if role == Qt.ToolTipRole:
                if not ok:
                    return row["status"]
                return (
                    "Current model. " if active else "Double-click to show this fit. "
                ) + f"Log likelihood = {row['log_likelihood']:.9g}"
            if role not in (Qt.DisplayRole, Qt.UserRole):
                return None
            if not j:
                return (
                    ("  ●   " if active else "       ") + row["model"]
                    if role == Qt.DisplayRole
                    else row["model"]
                )
            if not ok:
                return "Failed" if j == 2 else "—"
            if j == 1:
                return str(row["free"])
            if j == 2:
                return f"{row['score']:.2f} / {row['dof']}"
            if j == 3:
                return probability(row["p_approx"])
            value = row[("AIC", "delta_AIC", "BIC", "delta_BIC")[j - 4]]
            return f"{value:.2f}" if role == Qt.DisplayRole else str(value)
        if self.kind == "interval":
            t = r.starts[i]
            if role == Qt.TextAlignmentRole:
                return Qt.AlignCenter
            if role == Qt.ForegroundRole:
                outside = (j == 3 and t.low is not None and r.ci[0][i] < t.low) or (
                    j == 4 and t.high is not None and r.ci[1][i] > t.high
                )
                if outside and not t.fixed:
                    return QColor(pigment(AMBER))
                return QColor(pigment(MINT if j == 1 else LAV if j in (3, 4) else TEXT))
            if role not in (Qt.DisplayRole, Qt.ToolTipRole, Qt.UserRole):
                return None
            if t.fixed and 2 <= j <= 4:
                return "Fixed"
            x = (
                t.name,
                r.parameters[i],
                r.errors[i],
                r.ci[0][i],
                r.ci[1][i],
                t.initial,
                t.low,
                t.high,
            )[j]
            if x is None:
                return "—"
            return val(x) if role == Qt.DisplayRole else str(x)
        if role == Qt.TextAlignmentRole:
            return (
                Qt.AlignCenter
                if self.kind != "params" or j
                else Qt.AlignVCenter | Qt.AlignLeft
            )
        if role == Qt.BackgroundRole and j and self.kind == "correlation":
            z = r.correlation[i, j - 1]
            if not np.isfinite(z):
                return None
            col = QColor("#5ad8c6" if z >= 0 else "#af85ff")
            col.setAlpha(int(12 + abs(z) * 76))
            return col
        if role == Qt.ForegroundRole:
            if self.kind == "params":
                return QColor(pigment((TEXT, MINT, SUB)[j]))
            if (
                self.kind == "raw"
                and self.keys[j] in ("pull", "deviance_residual")
                and r.fitted
                and abs(r.pull[i]) > 2
            ):
                return QColor(pigment(AMBER))
            return QColor(pigment(TEXT if j else SUB))
        if role not in (Qt.DisplayRole, Qt.ToolTipRole, Qt.UserRole):
            return None
        if self.kind == "params":
            k = r.names[i]
            x = (
                k + "   " + NAMES.get(k, "Coefficient " + str(i)),
                r.parameters[i],
                r.errors[i] if r.free[i] else "Fixed",
            )[j]
        elif self.kind == "raw":
            x = row_at(r, i)[j]
        else:
            x = r.names[i] if not j else getattr(r, self.kind)[i, j - 1]
        if isinstance(x, float) and not np.isfinite(x):
            return "—"
        if role != Qt.DisplayRole:
            return str(x)
        if self.kind == "correlation" and j:
            return f"{0 if abs(x) < 0.005 else x:.2f}"
        if self.kind == "params" and j == 0 and self.short:
            return k
        if self.kind == "params":
            return val(x, 6)
        return val(x, 4 if self.kind == "covariance" else 7)


class HeatMap(QStyledItemDelegate):
    def paint(self, painter, option, index):
        tone = index.data(Qt.BackgroundRole)
        if tone:
            painter.fillRect(option.rect.adjusted(1, 1, -1, -1), tone)
        super().paint(painter, option, index)


class Readout(QTableView):
    def __init__(self, output_guard):
        super().__init__()
        self.output_guard = output_guard
        self.setItemDelegate(HeatMap(self))
        self.setShowGrid(False)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.ContiguousSelection)
        self.verticalHeader().hide()
        self.verticalHeader().setMinimumSectionSize(17)
        self.horizontalHeader().setMinimumSectionSize(28)
        self.horizontalHeader().setFixedHeight(25)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setStyleSheet(
            "QTableView{font-size:12px} QHeaderView::section{padding:0 3px;font-size:11px} QTableView::item{padding:1px 3px;border:0}"
        )
        self.setMinimumHeight(25)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def load(self, r, kind):
        self.horizontalHeader().setMinimumSectionSize(
            28
            if kind not in ("correlation", "covariance")
            else 52
            if kind == "correlation"
            else 78
        )
        self.values = TableData(r, kind)
        self.setModel(self.values)
        head = self.horizontalHeader()
        if kind in ("ranking", "interval"):
            head.setSectionResizeMode(QHeaderView.Stretch)
        elif kind == "raw":
            head.setSectionResizeMode(QHeaderView.Interactive)
            for i, k in enumerate(self.values.keys):
                self.setColumnWidth(
                    i,
                    65
                    if k in ("bin", "entries")
                    else 122
                    if k in ("status", "source_row")
                    else 103,
                )
        else:
            head.setSectionResizeMode(QHeaderView.Stretch)
            if kind != "params":
                head.setSectionResizeMode(0, QHeaderView.Fixed)
                self.setColumnWidth(0, 52)
        self.tune()

    def tune(self):
        if not self.model():
            return
        n = max(1, self.model().rowCount())
        if self.values.kind in ("interval", "ranking"):
            head = self.horizontalHeader()
            ranking = self.values.kind == "ranking"
            head.setSectionResizeMode(
                QHeaderView.Stretch if self.width() > 810 else QHeaderView.Interactive
            )
            if self.width() <= 810:
                for j in range(1, 8):
                    self.setColumnWidth(j, 103)
            head.setSectionResizeMode(0, QHeaderView.Fixed)
            self.setColumnWidth(0, 218 if ranking else 101)
            if ranking:
                head.setSectionResizeMode(1, QHeaderView.Fixed)
                self.setColumnWidth(1, 53)
        if self.values.kind == "params":
            compact = self.width() < 337
            self.values.short = compact
            self.values.headers[0] = "Param." if compact else "Parameter"
            head = self.horizontalHeader()
            head.setSectionResizeMode(0, QHeaderView.Fixed)
            self.setColumnWidth(0, 62 if compact else min(132, self.width() // 3))
            self.viewport().update()
        self.verticalHeader().setDefaultSectionSize(
            max(20, min(29, (self.height() - 27) // n))
            if self.values.kind != "raw"
            else 23
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.tune()

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            if not self.output_guard():
                return
            cells = {}
            for idx in self.selectedIndexes():
                cells.setdefault(idx.row(), {})[idx.column()] = self.model().data(
                    idx, Qt.UserRole
                )
            QGuiApplication.clipboard().setText(
                "\n".join(
                    "\t".join(cells[i][j] for j in sorted(cells[i]))
                    for i in sorted(cells)
                )
            )
            return
        super().keyPressEvent(event)


class Spectrum(StudioCanvas):
    hovered = Signal(str)

    def __init__(self):
        super().__init__(Figure(facecolor="#111520", dpi=100))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumSize(10, 30)
        self.r = None
        self.legend_position = "Automatic"
        self.legend_button = btn("Legend", None, "Place or hide the legend on the plot and in saved figures", "border", 30)
        self.legend_menu = QMenu(self.legend_button)
        self.legend_button.setMenu(self.legend_menu)
        self.legend_button.setFixedWidth(86)
        for key in ("Automatic", "Upper right", "Upper left", "Lower right", "Lower left", "Hidden"):
            action = self.legend_menu.addAction(key)
            action.setCheckable(True)
            action.setChecked(key == self.legend_position)
            action.triggered.connect(lambda checked=False, pos=key: self.choose_legend(pos))
        self.bar.layout().insertWidget(2, self.legend_button)
        self.mpl_connect("motion_notify_event", self.hover)
        self.mpl_connect("figure_leave_event", lambda e: self.hovered.emit(""))

    def choose_legend(self, pos):
        self.legend_position = pos
        for action in self.legend_menu.actions():
            action.setChecked(action.text() == pos)
        self.legend_button.setToolTip("Legend   /   " + pos + "   ·   Also applies to saved figures")
        self.update_key()
        self.draw_idle()

    def update_key(self):
        if self.r is None:
            return
        ax = self.ax
        old = ax.get_legend()
        if old is not None:
            old.remove()
        entries = ax._hds_keys
        if self.legend_position == "Hidden" or not entries:
            return
        where = "best" if self.legend_position == "Automatic" else self.legend_position.lower()
        legend = ax.legend([pair[0] for pair in entries], [pair[1] for pair in entries],
                           loc=where, fontsize=8, frameon=True, framealpha=0.94,
                           facecolor="#151c2b", edgecolor="#384558", labelcolor="#e8eef9",
                           handlelength=2.0, borderaxespad=0.7, borderpad=0.66,
                           handletextpad=0.7, labelspacing=0.45)
        for text in legend.get_texts():
            text.set_parse_math(False)
        legend.set_gid("statistics-key")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_area()

    def fit_area(self):
        w, h = max(250, self.width()), max(105, self.height())
        self.figure._hds_stat_layout = True
        self.figure.subplots_adjust(
            left=76 / w, right=1 - 22 / w, bottom=47 / h, top=1 - 10 / h
        )
        if self.r is not None:
            self.ax.xaxis.set_major_locator(MaxNLocator(max(2, min(10, int(w / 85)))))
            if self.ax.get_yscale() == "linear":
                room = self.ax.bbox.height / self.devicePixelRatioF()
                self.ax.yaxis.set_major_locator(MaxNLocator(max(2, min(6, int(room / 24)))))
            if self.low is not None:
                room = self.low.bbox.height / self.devicePixelRatioF()
                limit = max(abs(x) for x in self.low.get_ylim())
                step = max(2, int(limit * 0.8))
                ticks = [-step, 0, step] if room * step / limit >= 34 else [0]
                self.low.yaxis.set_major_locator(FixedLocator(ticks))
                self.low.set_ylabel(self.figure._hds_residual_title if room >= 50 else "Res.")
                self.low.yaxis.label.set_fontsize(9 if room >= 50 else 8)
        self.draw_idle()

    def plot(self, c):
        self.r = c.statistics
        self.ax, self.low = live(self.figure, c, default(c))
        self.update_key()
        if self.low is not None:
            self.figure._hds_residual_title = self.low.get_ylabel()
            self.figure._hds_residual_size = self.low.yaxis.label.get_fontsize()
        self.fit_area()

    def clear(self, message):
        self.r = None
        self.figure.clear()
        self.figure.text(
            0.5,
            0.52,
            message,
            ha="center",
            va="center",
            color=SUB,
            fontsize=10,
            wrap=True,
            parse_math=False,
        )
        self.draw_idle()

    def hover(self, e):
        if self.r is None or e.xdata is None:
            self.hovered.emit("")
            return
        r = self.r
        a = r.data
        if a.dist is not None:
            i = min(
                len(a.x) - 1,
                max(0, np.searchsorted(r.spec.edges, e.xdata, side="right") - 1),
            )
            name = f"Bin {i + 1}   ·   {a.dist.bounds(i)}"
        else:
            i = int(np.argmin(abs(a.x - e.xdata)))
            name = f"Row {a.ids[i] + 1:,}    ·    x = {val(a.x[i])}"
        pieces = [name, "Y  " + val(a.y[i])]
        if r.fitted and a.eligible[i]:
            pieces += [
                "Model  " + val(r.pred[i]),
                ("Dev. res.  " if r.spec.poisson else "Pull  ") + val(r.pull[i], 4),
            ]
        elif a.states[i] != "data":
            pieces.append(a.states[i].replace("_", " "))
        self.hovered.emit("     ".join(pieces))


class Statistics(QWidget):
    message = Signal(str)
    design = Signal()
    reload_source = Signal(int)

    def __init__(self, menu):
        super().__init__()
        self.s = self.c = None
        self.quiet = True
        self.immersive = False
        self.dirty = False
        self.data_mode = False
        self.mode = "correlation"
        self.rules = ()
        self.candidates = ()
        self.last_model = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        main, self.body = stack(True, (18, 16, 18, 0), 11)
        root.addWidget(main, 1)
        self.workspace()
        self.controls(root, menu)
        self.quiet = False

    def workspace(self):
        t, h = stack(False, 0, 8)
        h.addWidget(Mark(11))
        h.addWidget(Title("Statistics"))
        self.subtitle = flexible(label("", 13, SUB))
        self.subtitle.setTextFormat(Qt.PlainText)
        h.addWidget(self.subtitle, 1)
        self.studio = btn(
            " Plot Studio",
            "studio",
            "Open the current result for print   ·   Ctrl+0",
            "action",
            31,
            16,
            LAV,
        )
        self.studio.clicked.connect(self.design.emit)
        self.big = btn("", "expand", "Focus the plot   ·   F11", size=29)
        self.big.clicked.connect(self.focus_mode)
        h.addWidget(self.studio)
        h.addWidget(self.big)
        self.body.addWidget(t)
        self.metrics, bar = stack(False, 0, 7)
        self.numbers = []
        for i, (tint, pic) in enumerate(
            ((MINT, "data"), (CYAN, "hist"), (LAV, "fx"), (AMBER, "target"))
        ):
            box, g = metric_panel(tint, True, (10, 4, 7, 4), 3)
            title, z = stack(False, 0, 6)
            z.addWidget(symbol(pic, tint, 15))
            key = ReadoutLabel(10, SUB, True, 0.9)
            z.addWidget(key, 1)
            g.addWidget(title)
            value = ReadoutLabel(20, TEXT, True, -0.45)
            g.addWidget(value)
            self.numbers.append((key, value))
            bar.addWidget(box, 1)
        self.body.addWidget(self.metrics)
        self.card, v = stack(True, (3, 11, 3, 6), 3, "card")
        head, g = stack(False, (13, 0, 11, 0), 7)
        self.observed = label("Data", 12, TEXT, True)
        self.observed.setTextFormat(Qt.PlainText)
        g.addWidget(self.observed)
        self.limit_label = flexible(label("", 11, SUB))
        g.addWidget(self.limit_label, 1)
        self.flag = label("", 11, AMBER, True)
        g.addWidget(self.flag)
        v.addWidget(head)
        self.canvas = Spectrum()
        self.canvas.output_guard = self.ready
        v.addWidget(self.canvas, 1)
        v.addWidget(self.canvas.bar)
        self.caption = flexible(label("", 11, SUB))
        self.caption.setFixedHeight(18)
        self.caption.setContentsMargins(13, 0, 10, 0)
        self.caption.setTextFormat(Qt.PlainText)
        self.canvas.hovered.connect(self.show_hover)
        self.helptext = ""
        v.addWidget(self.caption)
        self.body.addWidget(self.card, 1)
        self.bottom, pair = stack(False, 0, 10)
        self.left, l = stack(True, (11, 8, 11, 9), 7, "card")
        self.right, r = stack(True, (11, 8, 11, 9), 7, "card")
        pair.addWidget(self.left, 51)
        pair.addWidget(self.right, 49)
        top, b = stack(False, 0, 6)
        self.models = button(
            " Models ",
            "Compare models on identical inputs. Double-click a successful row to switch.",
        )
        self.models.clicked.connect(lambda: self.table("ranking"))
        b.addWidget(self.models)
        self.intervals = button(
            " Intervals ", "Local parameter intervals, starting values and bounds"
        )
        self.intervals.clicked.connect(lambda: self.table("interval"))
        self.params = button(" Parameters ", "Show estimates and standard errors")
        self.raw = button(" Bins ", "Inspect data, errors, predictions and pulls")
        self.params.clicked.connect(lambda: self.table(False))
        self.raw.clicked.connect(lambda: self.table(True))
        b.addWidget(self.params)
        b.addWidget(self.intervals)
        b.addWidget(self.raw)
        self.derived = button(" Derived quantities ", "Calculate functions of fit parameters with their full covariance")
        self.derived.clicked.connect(lambda: self.table("derived"))
        b.addWidget(self.derived)
        self.matrix_only = False
        self.view_matrix = btn("Matrix", hint="Show correlation or covariance", kind="tiny", size=29)
        self.view_matrix.clicked.connect(lambda: self.switch_pane(True))
        b.addWidget(self.view_matrix)
        self.results_label = flexible(label("", 11, SUB))
        self.results_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        b.addWidget(self.results_label, 1)
        l.addWidget(top)
        self.result_table = Readout(self.ready)
        self.result_table.doubleClicked.connect(self.activate_model)
        l.addWidget(self.result_table, 1)
        self.quantities = Quantities()
        self.quantities.hide()
        l.addWidget(self.quantities, 1)
        top, b = stack(False, 0, 6)
        self.cor = button(" Correlation ", "Parameter correlation matrix")
        self.back_table = btn("Results", "left", "Return to fit parameters", "tiny", 29, 14)
        self.back_table.clicked.connect(lambda: self.switch_pane(False))
        b.addWidget(self.back_table)
        self.cov = button(" Covariance ", "Local covariance with absolute errors")
        self.cor.clicked.connect(lambda: self.matrix("correlation"))
        self.cov.clicked.connect(lambda: self.matrix("covariance"))
        b.addWidget(self.cor)
        b.addWidget(self.cov)
        b.addStretch()
        self.legend = label("−1    0    +1", 11, SUB)
        self.legend.setTextFormat(Qt.RichText)
        b.addWidget(self.legend)
        r.addWidget(top)
        self.matrix_table = Readout(self.ready)
        r.addWidget(self.matrix_table, 1)
        self.body.addWidget(self.bottom)

    def controls(self, root, menu):
        self.side = Inspector(11, (14, 14, 14, 11), 10)
        l = self.side.form
        self.side.set_panel_width(319)
        root.addWidget(self.side)
        box, h = stack(False, 0, 4)
        h.addWidget(label("ANALYSIS", 11, MUTE, True, 1.35))
        h.addStretch()
        self.examples = btn(
            " Examples",
            "library",
            "Open a study or statistical example",
            size=28,
            isize=15,
        )
        from .discovery import bind_examples
        bind_examples(self.examples, menu)
        self.open = btn("", "folder", "Open project   ·   Ctrl+Shift+O", size=28)
        self.save = btn(
            "", "save", "Save study including the applied fit   ·   Ctrl+S", size=28
        )
        for b in [self.examples, self.open, self.save]:
            h.addWidget(b)
        l.addWidget(box)
        self.sources = combo(())
        self.sources.setFont(font(12, spacing=-0.15))
        self.sources.currentIndexChanged.connect(self.request)
        l.addWidget(self.sources)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner, v = stack(True, (0, 2, 3, 4), 9)
        area.setWidget(inner)
        l.addWidget(area, 1)

        def section(title, pic):
            bar, z = stack(False, 0, 7)
            z.addWidget(symbol(pic, PINK, 17))
            z.addWidget(label(title, 14, TEXT, True, -0.25))
            z.addStretch()
            v.addWidget(bar)
            return z

        head = section("Input data", "data")
        self.use_hist = btn(
            " Use histogram",
            "hist",
            "Start again in Data only with the current Histogram variable and bins. "
            "This resets the fit settings.",
            size=27,
            isize=14,
        )
        self.use_hist.clicked.connect(self.adopt)
        head.addWidget(self.use_hist)
        self.kind = combo((EVENTS, POINTS))
        self.x = combo(())
        self.y = combo(())
        self.weight = combo(())
        self.minus = combo(())
        self.plus = combo(())
        row(v, "Type", self.kind)
        row(v, "X", self.x)
        self.bins_box, h = stack(True, 0, 9)
        row(h, "Weight", self.weight)
        self.bins = field("Bins")
        self.bins.setAccessibleName("Histogram bin count")
        self.bins.setToolTip(
            "Uniform bins. Up to 500. Choose Use histogram for custom edges."
        )
        self.closed = button("Include max", "Include events exactly at the final edge")
        row(h, "Bins", self.bins, self.closed)
        self.lo, self.hi = field("Min"), field("Max")
        self.lo.setAccessibleName("Lower histogram bound")
        self.hi.setAccessibleName("Upper histogram bound")
        row(h, "Range", self.lo, self.hi)
        self.custom_note = label("", 11, SUB)
        h.addWidget(self.custom_note)
        self.errors = combo(("Poisson 68.27%", "Square root of N"))
        row(h, "Y bars", self.errors)
        self.errors.setAccessibleName("Error bars on input counts")
        v.addWidget(self.bins_box)
        self.fields, z = stack(True, 0, 9)
        row(z, "Y", self.y)
        row(z, "Error −", self.minus)
        row(z, "Error +", self.plus)
        t = label(
            "Use absolute Y errors. Select the same column twice for symmetric errors.",
            11,
            SUB,
        )
        t.setWordWrap(True)
        z.addWidget(t)
        v.addWidget(self.fields)
        v.addWidget(line())
        fit_head = section("Fit model", "statistics")
        self.model = combo(MODELS)
        self.model.setAccessibleName("Fit model")
        v.addWidget(self.model)
        self.model_hint = label(
            "Choose a model above to set the method, confidence level, range and parameters.",
            12, SUB,
        )
        self.model_hint.setWordWrap(True)
        v.addWidget(self.model_hint)
        self.stat_method = combo((WLS, POISSON))
        self.stat_method.setAccessibleName("Fit method")
        self.objective_line = row(v, "Fit", self.stat_method)
        self.degree = combo([str(i) for i in range(5)])
        self.order_line = row(v, "Degree", self.degree)
        self.equation = label("", 13, LAV, True)
        self.equation.setContentsMargins(7, 5, 4, 5)
        self.equation.setStyleSheet(
            "background:#1f2035;border-radius:5px;color:#c9b9ff"
        )
        self.equation.setAlignment(Qt.AlignCenter)
        v.addWidget(self.equation)
        self.tune = btn(
            " Edit parameters…",
            "edit",
            "Open the editor to set starting values, bounds or fixed parameters",
            "border",
            32,
            14,
            SUB,
        )
        self.tune.clicked.connect(self.edit_params)
        self.compare = btn(
            " Compare…",
            "bars",
            "Select models to compare using AIC and BIC",
            "quiet",
            27,
            14,
        )
        self.compare.clicked.connect(self.edit_compare)
        fit_head.addWidget(self.compare)
        self.actions, actions = stack(False, 0, 6)
        actions.addWidget(self.tune, 1)
        self.free_count = label("", 12, SUB, True)
        actions.addWidget(self.free_count)
        v.addWidget(self.actions)
        self.conf = combo(("68.27%", "90%", "95%", "99%"))
        self.conf.setAccessibleName("Parameter confidence level")
        self.band = button(
            " Mean band ", "Pointwise confidence band for the fitted mean"
        )
        self.ci_line = row(v, "CI", self.conf, self.band)
        self.fitlo, self.fithi = field("Min"), field("Max")
        for box, name in [(self.fitlo, "Lower fit limit"), (self.fithi, "Upper fit limit")]:
            box.setAccessibleName(name)
            box.setToolTip(name + ". Leave both limits blank to fit the full range.")
        self.limits = row(v, "Fit range", self.fitlo, self.fithi)
        self.pulls = button(
            " Show pulls", "Show normalised residuals on a separate axis"
        )
        self.pulls.setIcon(icon("bars", LAV, 15))
        self.all_x = btn(" Full range", "expand", "Clear fit limits", "tiny", 29, 14)
        self.all_x.clicked.connect(self.auto)
        self.switches = row(v, "", self.pulls, self.all_x)
        self.method = label("", 12, SUB)
        self.method.setWordWrap(True)
        v.addWidget(self.method)
        self.warning = label("", 12, AMBER)
        self.warning.setTextFormat(Qt.PlainText)
        self.warning.setWordWrap(True)
        v.addWidget(self.warning)
        v.addStretch()
        l.addWidget(line())
        self.feedback = label("", 12, SUB)
        self.feedback.setTextFormat(Qt.PlainText)
        self.feedback.setWordWrap(True)
        l.addWidget(self.feedback)
        self.undo = btn(
            " Reset", "reset", "Restore last applied settings", "border", 35, 16
        )
        self.undo.clicked.connect(self.reset)
        self.apply = btn(
            " Run fit",
            "statistics",
            "Recompute statistics from the current selection",
            "primary",
            35,
            17,
        )
        self.apply.clicked.connect(self.run)
        row(l, "", self.undo, self.apply)
        self.kind.currentIndexChanged.connect(self.input_changed)
        self.x.currentIndexChanged.connect(self.x_changed)
        for w in (
            self.weight,
            self.y,
            self.minus,
            self.plus,
            self.model,
            self.degree,
            self.errors,
            self.stat_method,
            self.conf,
        ):
            w.currentIndexChanged.connect(self.changed)
        for w in (self.closed, self.pulls, self.band):
            w.clicked.connect(self.changed)
        for w in (self.bins, self.lo, self.hi, self.fitlo, self.fithi):
            w.textChanged.connect(self.changed)
            w.returnPressed.connect(self.run)

    def edit_params(self):
        model = self.model.currentText()
        dlg = ParameterDialog(
            self,
            labels(model, int(self.degree.currentText())),
            self.rules,
            self.c.statistics if self.c else None,
            model,
        )
        if dlg.exec() and dlg.rules != self.rules:
            self.rules = dlg.rules
            self.changed()
        dlg.deleteLater()

    def edit_compare(self):
        d = ComparisonDialog(
            self,
            self.model.currentText(),
            int(self.degree.currentText()),
            self.stat_method.currentText(),
            self.candidates,
        )
        if d.exec() and d.choices != self.candidates:
            self.candidates = d.choices
            self.changed()
        d.deleteLater()

    def activate_model(self, index):
        if not self.c or self.dirty or self.result_table.values.kind != "ranking":
            return
        row = self.c.statistics.ranking[index.row()]
        if row["status"] != "ok":
            self.message.emit(row["status"])
            return
        if row["model"] == self.model.currentText():
            return
        if self.rules:
            self.message.emit(
                "Custom settings are active. Select a different model on the right to clear them."
            )
            return
        self.model.setCurrentText(row["model"])
        self.run()

    def request(self, i):
        if not self.quiet and i >= 0:
            self.reload_source.emit(i)

    def show_study(self, s, names, index):
        self.s = s
        self.quiet = True
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(index)
        self.use_hist.setEnabled(s.hist is not None)
        cols = s.src.numeric.columns
        for w in (self.x, self.y, self.minus, self.plus, self.weight):
            w.clear()
            if w == self.weight:
                w.addItem("Unit weights", None)
            for name in cols:
                w.addItem(name, name)
        if s.fit is None or s.fit.x not in cols:
            s.fit = from_histogram(s)
        self.sync(s.fit)
        self.c = None
        self.data_mode = False
        draft = s.pending_edits.get(11)
        self.run()
        if draft:
            from .result_context import restore_fields

            restore_fields(self, draft)
            self.changed()

    def sync(self, spec):
        self.quiet = True
        self.kind.setCurrentText(spec.kind)
        self.x.setCurrentText(spec.x)
        for w, k in [
            (self.y, spec.y or self.s.y),
            (self.minus, spec.minus),
            (self.plus, spec.plus),
        ]:
            w.setCurrentIndex(w.findData(k) if k else -1)
        i = self.weight.findData(spec.weight) if spec.weight else 0
        self.weight.setCurrentIndex(i)
        self.closed.setChecked(spec.closed)
        self.model.setCurrentText(spec.model)
        self.rules = spec.limits
        self.candidates = spec.compare
        self.last_model = spec.model
        self.stat_method.setCurrentText(spec.objective)
        self.conf.setCurrentIndex(LEVELS.index(spec.confidence))
        self.band.setChecked(spec.band)
        self.degree.setCurrentText(str(spec.degree))
        self.pulls.setChecked(spec.pulls)
        self.set_limits(spec.window)
        self.edges(spec.edges or default_spec(self.s, spec.x).edges)
        self.errors.clear()
        self.errors.addItems(("Poisson 68.27%", "Square root of N"))
        self.errors.setCurrentIndex(0 if spec.intervals or spec.weight else 1)
        self.quiet = False
        self.update_controls()

    def edges(self, edges):
        self.original_edges = edges
        self.bins.setText(str(len(edges) - 1))
        self.lo.setText(repr(float(edges[0])))
        self.hi.setText(repr(float(edges[-1])))

    def set_limits(self, limits):
        self.fitlo.setText(repr(limits[0]) if limits else "")
        self.fithi.setText(repr(limits[1]) if limits else "")

    def auto(self):
        self.set_limits(None)

    def reset(self):
        if self.s is not None:
            self.sync(self.s.fit)
            self.run()

    def adopt(self):
        if self.s.hist is None:
            return
        self.sync(from_histogram(self.s))
        self.run()

    def input_changed(self):
        if self.quiet:
            return
        self.set_limits(None)
        self.changed()

    def x_changed(self):
        if self.quiet or self.x.currentIndex() < 0:
            return
        try:
            self.quiet = True
            self.edges(default_spec(self.s, self.x.currentText()).edges)
            self.set_limits(None)
        finally:
            self.quiet = False
        self.changed()

    def update_controls(self):
        axis = self.s.label(self.x.currentText()) if self.s else self.x.currentText()
        for lo, hi, kind in ((self.lo, self.hi, "histogram"), (self.fitlo, self.fithi, "fit")):
            lo.setAccessibleName(f"Lower {kind} bound for {axis}")
            hi.setAccessibleName(f"Upper {kind} bound for {axis}")
        events = self.kind.currentText() == EVENTS
        self.bins_box.setVisible(events)
        self.fields.setVisible(not events)
        weighted = events and self.weight.currentIndex() > 0
        prev = self.errors.blockSignals(True)
        if weighted and self.errors.count() != 1:
            self.prior = self.errors.currentIndex()
            self.errors.clear()
            self.errors.addItem("√ Σ w²")
        if not weighted and self.errors.count() == 1:
            self.errors.clear()
            self.errors.addItems(("Poisson 68.27%", "Square root of N"))
            self.errors.setCurrentIndex(getattr(self, "prior", 0))
        self.errors.setEnabled(not weighted)
        self.errors.blockSignals(prev)
        custom = len(self.original_edges) > 2 and not np.allclose(
            np.diff(self.original_edges),
            np.diff(self.original_edges)[0],
            rtol=1e-11,
            atol=0,
        )
        self.custom_note.setText(
            "Custom edges   ·   edit limits or bins for uniform spacing"
        )
        self.custom_note.setWordWrap(True)
        self.custom_note.setVisible(custom)
        model = self.model.currentText()
        enabled = model != NONE
        available = (
            events
            and not weighted
            and (model != POLY or int(self.degree.currentText()) == 0)
        )
        self.stat_method.model().item(1).setEnabled(available)
        if not available or not enabled:
            self.stat_method.blockSignals(True)
            self.stat_method.setCurrentText(WLS)
            self.stat_method.blockSignals(False)
        if self.last_model != model:
            if model in self.candidates and self.last_model not in (None, NONE):
                self.candidates = tuple(
                    self.last_model if m == model else m for m in self.candidates
                )
            self.rules = ()
            self.last_model = model
        if not enabled:
            self.candidates = ()
        self.rules = tuple(
            t
            for t in self.rules
            if t.name in labels(model, int(self.degree.currentText()))
        )
        if (
            self.stat_method.currentText() == POISSON
            and int(self.degree.currentText()) > 0
        ):
            self.candidates = tuple(t for t in self.candidates if t != POLY)
        self.model_hint.setVisible(not enabled)
        self.compare.setVisible(enabled)
        self.compare.setText(
            f" Compare ({len(self.candidates) + 1})…" if self.candidates else " Compare…"
        )
        count = len(labels(model, int(self.degree.currentText())))
        fixed = sum(t.fixed for t in self.rules)
        self.free_count.setText(parameter_count(count, fixed))
        self.free_count.setToolTip(
            "Custom starting values or bounds" if any(
                t.low is not None or t.high is not None or (t.initial is not None and not t.fixed)
                for t in self.rules
            ) else "Only parameters marked Fixed are held constant."
        )
        full = not (self.fitlo.text().strip() or self.fithi.text().strip())
        self.all_x.setIcon(icon("check" if full else "expand", MINT if full else SUB, 14))
        self.all_x.setToolTip(
            "Already using the full range. Enter both fit limits to restrict it."
            if full else "Clear both fit limits and use the full range"
        )
        self.all_x.setAccessibleName("Full range active" if full else "Use full range")
        self.order_line.setVisible(model == POLY or POLY in self.candidates)
        plot = "Residuals" if self.stat_method.currentText() == POISSON else "Pulls"
        self.pulls.setText(f" {plot} · {'On' if self.pulls.isChecked() else 'Off'}")
        self.pulls.setAccessibleName(plot)
        self.equation.setText(FORMULAS[model])
        for w in (
            self.limits,
            self.switches,
            self.method,
            self.actions,
            self.ci_line,
            self.objective_line,
            self.equation,
        ):
            w.setVisible(enabled)
        self.apply.setText(" Run fit" if enabled else " Update")
        self.apply.setAccessibleName(self.apply.text().strip())
        detail = (
            "Poisson deviance   ·   Empty bins included.\nSigned deviance residuals."
            if self.stat_method.currentText() == POISSON
            else "Least squares   ·   σ = √Σw²\nIntegrated over complete bins."
            if events
            else "Least squares   ·   Y errors toward the prediction. Independent measurements."
        )
        if not available:
            detail += (
                "\nPoisson requires event counts." if not events
                else "\nPoisson requires unit weights." if weighted
                else "\nPoisson requires a constant polynomial."
            )
        self.method.setText(detail)

    def changed(self, *_):
        if self.quiet:
            return
        self.update_controls()
        self.pending(
            "Settings changed. Click Run fit to update results."
            if self.model.currentText() != NONE
            else "Settings changed. Click Update to refresh the data."
        )

    def show_hover(self, text):
        # Do not let a mouse movement erase the applied/draft distinction.
        if not self.dirty:
            self.caption.setText(text or self.helptext)

    def draft_caption(self):
        def count(n):
            return f"{n} bin" if n == 1 else f"{n} bins"

        last = "No result"
        previous = None
        if self.c is not None:
            r = self.c.statistics
            previous = count(len(r.data.x)) if r.spec.kind == EVENTS else "measurements"
            last = ("Last fit" if r.fitted else "Last view") + " · " + previous
        draft = "measurements"
        if self.kind.currentText() == EVENTS:
            try:
                bins = int(self.bins.text())
            except ValueError:
                bins = 0
            draft = count(bins) if 1 <= bins <= 500 else "invalid bins"
        if previous == draft:
            draft = "settings changed"
        return f"{last}   /   Draft · {draft}   /   {self.apply.text().strip()} or Reset to export"

    def set_output_enabled(self, enabled):
        self.canvas.bar.save.setEnabled(enabled)
        self.canvas.bar.more.setEnabled(enabled)
        self.studio.setEnabled(enabled)
        self.save.setEnabled(enabled)
        self.undo.setEnabled(not enabled)

    def pending(self, text):
        from .result_context import draft_fields

        self.s.pending_edits[11] = draft_fields(
            self,
            "kind x y weight minus plus bins lo hi closed errors stat_method model degree conf band fitlo fithi pulls rules candidates original_edges last_model",
        )
        self.dirty = True
        self.canvas.setToolTip("")
        self.caption.show()
        self.quantities.freeze()
        self.derived.setEnabled(False)
        self.set_output_enabled(False)
        self.caption.setStyleSheet(
            f"color:{AMBER};background:#2c2426;border-radius:4px;font-weight:600"
        )
        self.caption.setText(self.draft_caption())
        self.caption.setToolTip(self.caption.text())
        self.flag.setText("●   Draft pending")
        self.flag.setStyleSheet("color:" + AMBER)
        self.warning.clear()
        self.feedback.setText(text)
        self.feedback.setStyleSheet("color:" + AMBER)
        self.message.emit(
            "Statistics   ·   Previous results are not exported while editing"
        )

    def ready(self):
        if self.dirty or self.c is None:
            self.message.emit(
                "Apply the Statistics settings or reset before using this result."
            )
            return False
        return True

    def collect(self):
        model = self.model.currentText()
        lo, hi = self.fitlo.text().strip(), self.fithi.text().strip()
        window = None if model == NONE or not (lo or hi) else (number(lo), number(hi))
        spec = FitSpec(
            self.x.currentText(),
            model=model,
            degree=int(self.degree.currentText()),
            window=window,
            pulls=self.pulls.isChecked(),
            objective=self.stat_method.currentText(),
            limits=self.rules,
            compare=self.candidates,
            confidence=LEVELS[self.conf.currentIndex()],
            band=self.band.isChecked() and model != NONE,
        )
        if self.kind.currentText() == POINTS:
            if any(w.currentIndex() < 0 for w in (self.y, self.minus, self.plus)):
                raise ValueError("Choose Y and the two absolute error columns.")
            return replace(
                spec,
                y=self.y.currentData(),
                minus=self.minus.currentData(),
                plus=self.plus.currentData(),
            )
        try:
            bins = int(self.bins.text())
        except ValueError as exc:
            raise ValueError("Enter an integer from 1 to 500 for bins.") from exc
        a, b = number(self.lo.text()), number(self.hi.text())
        old = self.original_edges
        edges = (
            old
            if (a, b, bins) == (old[0], old[-1], len(old) - 1)
            else uniform(a, b, bins)
        )
        if self.weight.currentIndex() < 0:
            raise ValueError("Choose the weights for this study.")
        return replace(
            spec,
            edges=edges,
            weight=self.weight.currentData(),
            closed=self.closed.isChecked(),
            intervals=self.weight.currentIndex() == 0
            and self.errors.currentIndex() == 0,
        )

    def run(self):
        if self.quiet or self.s is None:
            return
        try:
            spec = self.collect()
            r = fit(self.s, spec)
            chart = chart_for(self.s, r).check()
            self.canvas.plot(chart)
        except Exception as exc:  # noqa: BLE001 - even a failed optimizer cannot publish the previous result
            self.pending(str(exc)[:180])
            if self.c is None:
                self.canvas.clear("Adjust the settings to display this study.")
                self.subtitle.setText(self.s.src.path.name)
                self.bottom.hide()
                self.metrics.hide()
                self.observed.setText("No result")
                self.limit_label.clear()
                self.helptext = ""
            return
        self.s.pending_edits.pop(11, None)
        self.s.fit = spec
        if self.s.profile is not None:
            try:
                self.s.profile.check(spec)
            except ValueError:
                # A plan on parameters absent from the new fit cannot be applied.
                self.s.profile = None
        self.c = chart
        self.dirty = False
        self.set_output_enabled(True)
        self.warning.setText("   ·   ".join(r.alerts))
        self.warning.setVisible(bool(r.alerts))
        self.feedback.setStyleSheet("color:" + SUB)
        self.metrics.setVisible(not self.immersive)
        self.bottom.setVisible(not self.immersive)
        self.data_mode = not r.fitted
        a = r.data
        hist = a.dist is not None
        self.subtitle.setText("   /    " + chart.title)
        self.observed.setText(spec.model if r.fitted else chart.layers[0].label)
        tags = []
        if r.fitted:
            tags.append("Poisson likelihood" if spec.poisson else "Least squares")
            tags.append(f"{spec.window[0]:g} – {spec.window[1]:g}" if spec.window else "Full range")
        if r.band_error is not None:
            tags.append(f"{spec.confidence * 100:.4g}% mean CI")
        self.limit_label.setText("    " + "    ·    ".join(tags))
        self.flag.setStyleSheet("color:" + (AMBER if r.alerts else MINT))
        self.flag.setText(
            "●   "
            + (
                "Poor agreement"
                if r.fitted and r.p < 0.01
                else "Review inputs"
                if r.alerts
                else "Converged"
                if r.fitted
                else "Data only"
            )
        )
        stats = [
            ("Selected rows", f"{len(self.s.ids):,}"),
            ("Bins used" if hist else "Points used", f"{r.used:,} / {len(a.x):,}"),
            (
                "Deviance / ndf" if spec.poisson else "χ²  /  ndf",
                f"{r.score:.2f} / {r.dof}" if r.fitted else "—",
            ),
            ("p-value  ·  approx.", probability(r.p)),
        ]
        if not r.fitted:
            stats[1:] = [
                (
                    "In range" if hist else "Valid rows",
                    f"{a.dist.n:,}" if hist else f"{len(a.x):,}",
                ),
                (
                    "Bins" if hist else "Excluded",
                    str(len(a.x) if hist else len(self.s.ids) - len(a.x)),
                ),
                (
                    "Sum of weights" if hist else "Errors",
                    val(float(a.y.sum())) if hist else "Absolute",
                ),
            ]
        brief = {"Selected rows": "Rows", "Deviance / ndf": "D / ndf",
                 "p-value  ·  approx.": "Approx. p", "Sum of weights": "Σ weights"}
        for i, ((k, v), (title, value)) in enumerate(zip(self.numbers, stats, strict=True)):
            k.present(title.upper(), brief.get(title, title).upper(), exact=title)
            exact = value
            compact = value.replace(" / ", "/")
            if i == 2 and r.fitted:
                exact = f"{float(r.score)!r} / {r.dof}"
                compact = f"≈{r.score:.3g}/{r.dof}"
            elif i == 3 and r.fitted:
                exact = repr(float(r.p))
                compact = f"≈{r.p:.2g}"
            elif i == 3 and hist:
                exact = repr(float(a.y.sum()))
                compact = f"≈{a.y.sum():.3g}"
            v.present(value, compact, exact=f"{title} · {exact}")
        self.numbers[-1][1].setStyleSheet(
            "color:" + (AMBER if r.fitted and r.p < 0.01 else TEXT)
        )
        self.raw.setText(" Bins " if hist else " Rows ")
        self.params.setEnabled(r.fitted)
        self.derived.setVisible(r.fitted)
        self.derived.setEnabled(r.fitted)
        if r.fitted:
            self.quantities.bind(self.s, r)
        self.models.setVisible(bool(r.ranking))
        self.intervals.setVisible(r.fitted)
        active = self.s.fit_tab
        if r.fitted and active in ("derived", "interval"):
            self.table(active)
        else:
            self.table("ranking" if r.ranking else self.data_mode)
        self.matrix(self.mode)
        if hist:
            desc = (
                "Poisson bars 68.27%"
                if spec.weight is None and spec.intervals
                else "Bars ±√Σw²"
            )
            self.helptext = f"{a.dist.n:,} in range    ·    {desc}"
            if r.fitted:
                self.helptext += (
                    f"    ·    {a.dist.counts[a.eligible].sum():,} events in fit"
                )
        else:
            self.helptext = f"{len(a.x):,} valid rows    ·    Absolute Y errors"
        if chart.has_pulls:
            self.helptext += (
                "    ·    Orange marks  |residual| > 2"
                if spec.poisson
                else "    ·    Orange marks  |pull| > 2"
            )
        self.caption.setStyleSheet("color:" + SUB)
        self.caption.setToolTip(self.helptext)
        self.caption.setText(self.helptext)
        self.canvas.setToolTip(self.helptext if self.height() < 555 else "")
        self.caption.setVisible(self.height() >= 555)
        if r.fitted:
            info = f"{r.statistic} / ndf = {r.score / r.dof:.4g}    ·    {r.nfree} free"
            if r.components is not None and r.data.dist is not None:
                info += f"\nIn fit    S = {sum(r.components[0]):,.1f}    B = {sum(r.components[1]):,.1f}"
            if spec.model in (POLY, EXP):
                info += f"\nx₀ = {r.pivot:.5g}" + (
                    f"    s = {r.scale:.5g}" if spec.model == POLY else ""
                )
            self.feedback.setText(info)
        else:
            self.feedback.setText("Choose a model to fit these data.")
        self.message.emit(
            "Statistics    ·    Hover for values    ·    Ctrl+S saves data and analysis    ·    Ctrl+E exports"
        )
        self.original_edges = spec.edges or self.original_edges
        self.update_controls()

    def table(self, raw):
        if self.c is None:
            return
        r = self.c.statistics
        kind = (
            raw if isinstance(raw, str) else "raw" if raw or not r.fitted else "params"
        )
        self.data_mode = kind == "raw"
        self.raw.setChecked(kind == "raw")
        self.params.setChecked(kind == "params")
        self.models.setChecked(kind == "ranking")
        self.intervals.setChecked(kind == "interval")
        self.matrix_only = False
        self.s.fit_tab = kind
        self.derived.setChecked(kind == "derived")
        self.result_table.setVisible(kind != "derived")
        self.quantities.setVisible(kind == "derived")
        if kind != "derived":
            self.result_table.load(r, kind)
        self.tab_width()
        self.results_label.setText(
            {
                "derived": f"Full covariance    ·    {r.spec.confidence * 100:.4g}% CI",
                "raw": "Ctrl+C to copy",
                "params": "Local errors",
                "interval": f"{r.spec.confidence * 100:.4g}% local confidence intervals",
                "ranking": "●   Active fit     ·     Ranked by AIC    ↓",
            }[kind]
        )

    def switch_pane(self, matrix):
        self.matrix_only = matrix
        self.tab_width()
        (self.cor if matrix else self.view_matrix).setFocus(Qt.OtherFocusReason)

    def tab_width(self):
        if not hasattr(self, "derived"):
            return
        # On a narrow window keep the full editor accessible without shrinking the plot.
        space = self.width() - (0 if self.immersive else self.side.width()) - 42
        single = space < 860 or self.height() < 625
        if not single:
            self.matrix_only = False
        params = self.params.isChecked()
        self.left.setVisible(not self.matrix_only)
        self.right.setVisible(params and (not single or self.matrix_only))
        self.view_matrix.setVisible(params and single)
        self.back_table.setVisible(single)
        if params and not single:
            space *= 0.51
        if not self.view_matrix.isHidden():
            space -= 85
        self.bottom.setFixedHeight(182 if self.derived.isChecked() and self.height() < 640
                                   else min(256, max(132, int(self.height() * 0.274))))
        if self.c:
            self.metrics.setVisible(not self.immersive and not (self.derived.isChecked() and self.height() < 550))
        compact = space < (515 if not self.models.isHidden() else 445)
        for widget, full, short in ((self.params, "Parameters", "Params"), (self.models, "Models", "Models"),
                                     (self.intervals, "Intervals", "CI"), (self.derived, "Derived quantities", "Derived")):
            widget.setText(short if compact else " " + full + " ")
            widget.setFont(font(11 if compact else 13))
        self.results_label.setVisible(space > (540 if self.params.isChecked() else 663))

    def matrix(self, kind):
        self.mode = kind
        if self.c is None or not self.c.statistics.fitted:
            return
        self.cov.setChecked(kind == "covariance")
        self.cor.setChecked(kind == "correlation")
        self.legend.setVisible(kind == "correlation" and self.width() > 1100)
        self.legend.setText(
            '<span style="color:#c5a3ff">−1</span>  ·  <span style="color:#55e1c6">+1</span>'
        )
        self.matrix_table.load(self.c.statistics, kind)

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.bottom.setVisible(not self.immersive and self.c is not None)
        self.metrics.setVisible(not self.immersive and self.c is not None)
        self.big.setIcon(icon("collapse" if self.immersive else "expand"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "side"):
            return
        small = self.width() < 1060
        short = self.height() < 700
        self.side.set_panel_width(282 if small else 317)
        self.side.form.setContentsMargins(
            10 if small else 14, 8 if short else 14, 10 if small else 14, 9
        )
        self.body.setContentsMargins(
            10 if small else 18, 9 if short else 15, 10 if small else 18, 0
        )
        self.body.setSpacing(7 if short else 11)
        self.metrics.setFixedHeight(57 if short else 73)
        tight = self.height() < 555
        self.canvas.setToolTip(self.helptext if tight else "")
        self.card.layout().setContentsMargins(3, 4 if tight else 11, 3, 3 if tight else 6)
        self.caption.setVisible(not tight or self.dirty)
        if tight:
            self.body.setSpacing(4)
        self.tab_width()
        self.legend.setVisible(self.mode == "correlation" and self.width() > 1100)
        for key, value in self.numbers:
            key.setFont(font(10, True, 0.45 if small else 0.85))
            value.setFont(font(16 if small or short else 20, True, -0.45))
            key.refit()
            value.refit()
