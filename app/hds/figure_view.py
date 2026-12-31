# SPDX-License-Identifier: GPL-3.0-only
"""Display and export controls for scientific figures. Analysis data stays on the host."""
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import matplotlib as mpl
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import to_rgba
from matplotlib.text import Text
from PySide6.QtCore import Signal, QIODevice, QSaveFile, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QMessageBox, QSizePolicy, QVBoxLayout, QWidget,
)

from .style import Combo, MINT, SUB, btn, font, label

STYLES = ("HEP Data Studio", "Matplotlib · Standard")
FORMATS = {"png": "PNG image", "pdf": "PDF document", "svg": "SVG vector"}


@contextmanager
def presentation(fig, standard):
    """Apply the Matplotlib frame only for this paint or save.

    Keep data artists, semantic colours, locators, transforms, limits, callbacks,
    selections and the global rcParams intact. Also works with shared axes.
    """
    if not standard:
        yield
        return
    rc = mpl.rcParamsDefault
    undo = []

    def change(obj, key, value):
        old = getattr(obj, "get_" + key)()
        setter = getattr(obj, "set_" + key)
        undo.append((setter, old))
        setter(value)

    def contrast(color):
        r, g, b, a = to_rgba(color)
        light = .2126 * r + .7152 * g + .0722 * b
        ratio = min(1., .52 / max(.01, light))
        return (r * ratio, g * ratio, b * ratio, a)

    try:
        change(fig, "facecolor", rc["figure.facecolor"])
        legends = list(fig.legends)
        for ax in fig.axes:
            if ax.patch.get_facecolor()[-1]:
                change(ax, "facecolor", rc["axes.facecolor"])
            if ax.get_legend() is not None:
                legends.append(ax.get_legend())
            for key, spine in ax.spines.items():
                if key in ("left", "bottom", "right", "top") and ax.axison and not ax.get_label() == "<colorbar>":
                    change(spine, "visible", rc["axes.spines." + key])
                change(spine, "edgecolor", rc["axes.edgecolor"])
                change(spine, "linewidth", rc["axes.linewidth"])
            for axis, prefix in ((ax.xaxis, "x"), (ax.yaxis, "y")):
                for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                    for line in (tick.tick1line, tick.tick2line):
                        change(line, "markeredgecolor", rc[prefix + "tick.color"])
                    change(tick.gridline, "color", rc["grid.color"])
                    change(tick.gridline, "linewidth", rc["grid.linewidth"])
                change(axis.label, "size", rc["font.size"])
            for line in ax.lines:
                change(line, "color", contrast(line.get_color()))
        for leg in legends:
            change(leg.get_frame(), "facecolor", rc["axes.facecolor"])
            change(leg.get_frame(), "edgecolor", "0.8")
            for line in leg.get_lines():
                change(line, "color", contrast(line.get_color()))
        for txt in fig.findobj(match=Text):
            change(txt, "fontfamily", ["DejaVu Sans"])
            if txt.get_bbox_patch() is None:
                change(txt, "color", rc["text.color"])
        yield
    finally:
        for setter, value in reversed(undo):
            setter(value)


def as_image(fig, standard=False):
    """Copy the renderer buffer. The image survives the next draw or figure release."""
    with presentation(fig, standard):
        fig.canvas.draw()
    width, height = fig.canvas.get_width_height()
    return QImage(fig.canvas.buffer_rgba(), width, height, width * 4, QImage.Format_RGBA8888).copy()


def panel_figure(w, h):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=((w + .01) / 100, (h + .01) / 100), dpi=100, facecolor="white")
    FigureCanvasAgg(fig)
    return fig


def output_ready(canvas):
    """Consult the owning editor, including when a command bypasses its button."""
    guard = getattr(canvas, "output_guard", None)
    return guard is None or guard()


def save_as(parent, fig=None, *, standard=False, widget=None, name="figure", extended=False):
    """One figure, without the surrounding desktop. Qt-only graphics use a PNG."""
    canvas = fig.canvas if fig is not None else parent
    if not output_ready(canvas):
        return
    if widget is None and (fig is None or not (fig.axes or fig.texts)):
        QMessageBox.information(parent, "Save figure", "Display a plot before saving.")
        return
    formats = {"png": FORMATS["png"]} if widget is not None else dict(FORMATS)
    if extended and widget is None:
        formats = {**formats, **fig.canvas.get_supported_filetypes()}
    options = {f"{formats[k]} (*.{k})": k for k in formats}
    path, selected = QFileDialog.getSaveFileName(
        parent, "Save figure", name, ";;".join(options)
    )
    if not path:
        return
    target = Path(path)
    fmt = target.suffix[1:].lower()
    if not fmt:
        fmt = options.get(selected, "png")
        target = target.with_suffix("." + fmt)
        if target.exists() and QMessageBox.question(
            parent, "Save figure", f"Replace {target.name}?"
        ) != QMessageBox.Yes:
            return
    # The file and replacement dialogs run nested event loops.
    if not output_ready(canvas):
        return
    try:
        if fmt not in formats:
            raise ValueError("Choose " + ", ".join("." + x for x in formats))
        file = QSaveFile(str(target))
        if not file.open(QIODevice.WriteOnly):
            raise OSError(file.errorString())
        if widget is not None:
            picture = widget.grab() if hasattr(widget, "grab") else widget
            if not picture.save(file, "PNG"):
                raise OSError("Could not write this PNG.")
        else:
            data = BytesIO()
            from .figure_size import output_figure, layout_export
            page, dpi = output_figure(fig, fmt)
            with presentation(page, standard), mpl.rc_context({"savefig.bbox": None}):
                if page is not fig:
                    layout_export(page)
                page.savefig(data, format=fmt, facecolor=page.get_facecolor(), dpi=dpi)
            if file.write(data.getvalue()) != data.getbuffer().nbytes:
                raise OSError(file.errorString())
        if not file.commit():
            raise OSError(file.errorString())
    except Exception as exc:
        QMessageBox.warning(parent, "Could not save figure", str(exc))
        return
    return target


def save_button(action, compact=False):
    b = btn("" if compact else " Save figure…", "save", "Save figure…   ·   Current view",
            "border", 30, 15, MINT)
    b.setAccessibleName("Save figure")
    b.clicked.connect(lambda: action())
    return b


class FigureBar(QWidget):
    """A single, visible style selector and save action per independent plot."""

    def __init__(self, redraw, save, *, more=None, sizing=None):
        super().__init__()
        self.setFixedHeight(30)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.caption = label("Plot style", 12, SUB)
        row.addWidget(self.caption)
        self.style_choice = Combo()
        self.style_choice.setAccessibleName("Plot appearance")
        self.style_choice.setFixedHeight(30)
        self.style_choice.setMaximumWidth(204)
        self.style_choice.setFont(font(12))
        self.style_choice.addItems(STYLES)
        self.style_choice.currentIndexChanged.connect(lambda _: redraw())
        row.addWidget(self.style_choice, 1)
        row.addStretch()
        self.more = None
        if more is not None:
            self.more = btn("", "adjust", "Open Matplotlib tools in a copy   ·   F8", "tiny", 30, 16)
            self.more.clicked.connect(lambda: more())
            row.addWidget(self.more)
        if sizing is not None:
            self.size_btn = btn("", "expand", "Export size…", "tiny", 30, 15)
            self.size_btn.clicked.connect(lambda: sizing())
            row.addWidget(self.size_btn)
        self.save = save_button(save)
        row.addWidget(self.save)

    @property
    def standard(self):
        return self.style_choice.currentIndex() == 1

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.caption.setVisible(self.width() >= (545 if self.layout().count() > 6 else 455))
        self.save.setText(" Save figure…" if self.width() >= 360 else "")
        self.save.setFixedWidth(120 if self.width() >= 360 else 30)


class StudioCanvas(FigureCanvasQTAgg):
    """An interactive Qt canvas with reversible presentation, including on redraw."""

    def __init__(self, figure=None):
        super().__init__(figure)
        from .figure_tools import open_copy
        from .figure_size import edit_size
        self.bar = FigureBar(self.draw_idle, self.save_view, more=lambda: open_copy(self),
                             sizing=lambda: edit_size(self))

    file_written = Signal(str)

    def save_view(self):
        path = save_as(self, self.figure, standard=self.bar.standard)
        if path is not None:
            self.file_written.emit(path.suffix.lower())
        return path

    def draw(self):
        with presentation(self.figure, self.bar.standard):
            super().draw()

    def pane(self):
        """Place controls in the same stack page as a dialog plot, never on its tables."""
        pane = QWidget()
        pane.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self, 1)
        layout.addWidget(self.bar)
        return pane

    def setVisible(self, visible):
        super().setVisible(visible)
        if hasattr(self, "bar") and self.bar.parentWidget() is not None:
            self.bar.setVisible(visible)


class PageView:
    """Hold only the current render of a print page for vector output and restyling."""

    def __init__(self, sheet):
        self.sheet = sheet
        self.figure = None
        self.bar = FigureBar(self.update, self.save)

    def bind(self, fig):
        self.figure = fig
        self.bar.setEnabled(fig is not None)
        if fig is not None:
            self.update(redraw=self.bar.standard)

    def update(self, redraw=True):
        fig = self.figure
        if fig is None:
            return
        if redraw:
            with presentation(fig, self.bar.standard):
                fig.canvas.draw()
        w, h = fig.canvas.get_width_height()
        self.sheet.image = QImage(fig.canvas.buffer_rgba(), w, h, w * 4, QImage.Format_RGBA8888).copy()
        self.sheet.update()

    def save(self):
        if self.sheet.image is not None:
            return save_as(self.sheet, self.figure, standard=self.bar.standard)
