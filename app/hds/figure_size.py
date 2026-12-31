# SPDX-License-Identifier: GPL-3.0-only
"""Physical sizing for interactive charts, independent of the live Qt canvas."""

from copy import deepcopy
from dataclasses import dataclass
from math import isfinite

from matplotlib.backends.backend_agg import FigureCanvasAgg
from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .style import MINT, SUB, Combo, btn, font, label

PRESETS = {
    "Default · 8 × 5 in": (8.0, 5.0),
    "Square · 6 × 6 in": (6.0, 6.0),
    "Wide · 10 × 5 in": (10.0, 5.0),
}
CUSTOM = "Custom"
MATCH = "Match window"


@dataclass(frozen=True)
class Output:
    mode: str = next(iter(PRESETS))
    width: float = 8.0
    height: float = 5.0
    dpi: int = 200

    def dimensions(self, fig):
        if self.mode == MATCH:
            w, h = fig.get_size_inches()
            return float(w), float(h), fig.dpi
        return self.width, self.height, self.dpi


def output_figure(fig, fmt):
    """Only redraw interactive canvases. Preserve explicit physical page designs."""
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

    if not isinstance(fig.canvas, FigureCanvasQTAgg):
        return fig, "figure"
    spec = getattr(fig.canvas, "hds_output", Output())
    if spec.mode == MATCH and not getattr(fig, "_hds_stat_layout", False):
        return fig, "figure"
    w, h, dpi = spec.dimensions(fig)
    if (
        not all(isfinite(v) and v > 0 for v in (w, h, dpi))
        or w * h * dpi**2 > 32_000_000
    ):
        raise ValueError("Reduce the export size or DPI to stay below 32 megapixels.")
    # A resize of the live canvas can reset the editor layout, view or navigation history.
    # Matplotlib detaches the original canvas when copying a Figure.
    page = deepcopy(fig)
    FigureCanvasAgg(page)
    page.set_size_inches(w, h, forward=False)
    if getattr(page, "_hds_stat_layout", False) and page.axes:
        _prepare_statistics(page)
    return page, dpi


def _prepare_statistics(page):
    """Create the final tick layout before styling, independent of the live canvas."""
    from matplotlib.ticker import MaxNLocator

    w, h = page.get_size_inches()
    page.set_dpi(144)
    # Fixed tick density for a fixed physical page, independent of Qt geometry.
    main = page.axes[0]
    if isinstance(main.yaxis.get_major_locator(), MaxNLocator):
        main.yaxis.set_major_locator(MaxNLocator(max(2, min(6, int(h * 1.3)))))
    if len(page.axes) > 1 and hasattr(page, "_hds_residual_title"):
        residual = page.axes[1]
        residual.set_ylabel(page._hds_residual_title, fontsize=page._hds_residual_size)
        residual.yaxis.set_major_locator(MaxNLocator(4 if h >= 4 else 2, integer=True, symmetric=True))
    if isinstance(page.axes[0].xaxis.get_major_locator(), MaxNLocator):
        page.axes[0].xaxis.set_major_locator(
            MaxNLocator(max(2, min(10, int(w / 0.85))))
        )


def layout_export(page):
    """Reflow the Statistics grid on its detached physical page, after styling.

    The live axes have pixel-based padding. Their fractional margins become
    invalid after a resize. Keep the vector page, shared axes and zoom intact.
    """
    if not getattr(page, "_hds_stat_layout", False) or not page.axes:
        return
    from matplotlib.transforms import Bbox

    w, h = page.get_size_inches()
    pad = 6.0 / 72
    left, right, bottom, top = 0.12, 0.96, 0.15, 0.95
    for _ in range(6):
        page.subplots_adjust(left=left, right=right, bottom=bottom, top=top)
        page.canvas.draw()
        renderer = page.canvas.get_renderer()
        axes = [ax for ax in page.axes if ax.get_visible()]
        if not axes:
            return
        frame = Bbox.union([ax.get_window_extent(renderer) for ax in axes])
        ink = Bbox.union([ax.get_tightbbox(renderer) for ax in axes])
        dx, dy = page.bbox.width, page.bbox.height
        a, b = (
            pad / w + (frame.x0 - ink.x0) / dx,
            1 - pad / w - (ink.x1 - frame.x1) / dx,
        )
        c, d = (
            pad / h + (frame.y0 - ink.y0) / dy,
            1 - pad / h - (ink.y1 - frame.y1) / dy,
        )
        if b - a < 0.2 or d - c < 0.2:
            break
        if max(abs(a - left), abs(b - right), abs(c - bottom), abs(d - top)) < 0.001:
            return
        left, right, bottom, top = a, b, c, d
    if ink.x0 < 2 or ink.y0 < 2 or ink.x1 > dx - 2 or ink.y1 > dy - 2:
        raise ValueError(
            "The axis labels do not fit. Increase the export size or shorten the labels."
        )


class Inches(QDoubleSpinBox):
    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name + " in inches")
        self.setLocale(QLocale.c())
        self.setDecimals(2)
        self.setRange(2, 24)
        self.setSingleStep(0.25)
        self.setKeyboardTracking(False)
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setAlignment(Qt.AlignCenter)
        self.setFont(font(12))
        self.setFixedHeight(29)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setToolTip(name + " in inches (2 to 24). Use the arrow keys to adjust.")

    def wheelEvent(self, e):
        e.ignore()


class SizeControls(QWidget):
    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        spec = getattr(canvas, "hds_output", Output())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.preset = Combo()
        self.preset.setAccessibleName("Export size")
        self.preset.setFixedHeight(29)
        self.preset.setFont(font(12))
        self.preset.addItems([*PRESETS, CUSTOM, MATCH])
        self.preset.setCurrentText(spec.mode)
        layout.addWidget(label("Export size", 12, SUB, True))
        layout.addWidget(self.preset)
        self.width_in = Inches("Width")
        self.height_in = Inches("Height")
        self.width_in.setValue(spec.width)
        self.height_in.setValue(spec.height)
        self.dpi = Combo()
        self.dpi.setAccessibleName("Raster DPI")
        self.dpi.setFixedHeight(29)
        self.dpi.setMinimumWidth(0)
        self.dpi.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.dpi.setFont(font(12))
        self.dpi.addItems(["100", "150", "200", "300", "600"])
        self.dpi.setCurrentText(str(spec.dpi))
        self.values = QWidget()
        row = QHBoxLayout(self.values)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        for name, control in (
            ("Width (in)", self.width_in),
            ("Height (in)", self.height_in),
            ("DPI", self.dpi),
        ):
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(label(name, 11, SUB))
            col.addWidget(control)
            row.addLayout(col, 1)
        layout.addWidget(self.values)
        self.summary = label("", 11, MINT)
        self.summary.setWordWrap(True)
        self.summary.setMinimumWidth(0)
        layout.addWidget(self.summary)
        self.busy = False
        self.preset.currentTextChanged.connect(self.choose)
        for control in (self.width_in, self.height_in):
            control.valueChanged.connect(self.custom)
        self.dpi.currentTextChanged.connect(self.update_size)
        canvas.mpl_connect("resize_event", self.on_resize)
        self.update_size()

    def on_resize(self, event):
        if self.isVisible() and self.preset.currentText() == MATCH:
            self.update_size()

    def showEvent(self, event):
        super().showEvent(event)
        self.update_size()

    def choose(self, mode):
        self.busy = True
        if mode in PRESETS:
            w, h = PRESETS[mode]
            self.width_in.setValue(w)
            self.height_in.setValue(h)
        self.values.setVisible(mode != MATCH)
        self.busy = False
        self.update_size()

    def custom(self):
        if not self.busy:
            self.preset.setCurrentText(CUSTOM)
            self.update_size()

    def update_size(self):
        if self.busy:
            return
        spec = Output(
            self.preset.currentText(),
            self.width_in.value(),
            self.height_in.value(),
            int(self.dpi.currentText()),
        )
        self.canvas.hds_output = spec
        self.values.setVisible(spec.mode != MATCH)
        w, h, dpi = spec.dimensions(self.canvas.figure)
        text = f"PNG  {int(w * dpi)} × {int(h * dpi)} px"
        if spec.mode == MATCH:
            text += f"   ·   {w:.2f} × {h:.2f} in"
        elif w * h * dpi**2 > 32_000_000:
            text = "Over 32 MP. Reduce dimensions or DPI."
        else:
            text += "   ·   Fixed size"
        self.summary.setText(text)
        self.summary.setToolTip(
            "PDF and SVG use the physical dimensions. DPI sets the resolution of raster content."
        )


def edit_size(canvas):
    """The same controls for plots without a right-hand inspector."""
    dialog = QDialog(canvas)
    dialog.setWindowTitle("Figure settings")
    dialog.setFixedWidth(296)
    layout = QVBoxLayout(dialog)
    initial = getattr(canvas, "hds_output", Output())
    controls = SizeControls(canvas)
    layout.addWidget(controls)
    row = QHBoxLayout()
    row.addStretch()
    cancel = btn("Cancel", kind="tiny", size=31)
    cancel.clicked.connect(dialog.reject)
    apply = btn("Apply", kind="primary", size=31)
    apply.clicked.connect(dialog.accept)
    row.addWidget(cancel)
    row.addWidget(apply)
    layout.addLayout(row)
    if dialog.exec() != QDialog.Accepted:
        canvas.hds_output = initial
    dialog.deleteLater()
