# SPDX-License-Identifier: GPL-3.0-only
"""The Matplotlib Qt toolbar, presented as controls in the inspector."""

import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.text import Text
from matplotlib.ticker import AutoLocator, ScalarFormatter, MaxNLocator
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout, QMenu, QMessageBox, QSizePolicy, QVBoxLayout, QWidget,
)

from .dialogs import StudioDialog
from .figure_view import output_ready
from .inspector import disclosure
from .style import Combo, MINT, SUB, btn, font, label, stack


def standard_figure(fig, kind="", counts=False):
    """Restyle artists locally. Preserve data, scale, cuts, reference bands and limits."""
    rc = mpl.rcParamsDefault
    fig.set_facecolor(rc["figure.facecolor"])
    for ax in fig.axes:
        ax.set_facecolor(rc["axes.facecolor"])
        for spine in ax.spines.values():
            spine.set_color(rc["axes.edgecolor"])
            spine.set_linewidth(rc["axes.linewidth"])
            if kind in ("hist", "scatter", "curves", "distribution"):
                spine.set_visible(True)
        for axis, prefix in ((ax.xaxis, "x"), (ax.yaxis, "y")):
            if kind in ("hist", "scatter") and axis.get_scale() == "linear":
                axis.set_major_locator(MaxNLocator(integer=True) if prefix == "y" and counts else AutoLocator())
                axis.set_major_formatter(ScalarFormatter())
            for which in ("major", "minor"):
                key = prefix + "tick." + which + "."
                ax.tick_params(
                    axis=prefix, which=which, length=rc[key + "size"], width=rc[key + "width"],
                    pad=rc[key + "pad"], colors=rc[prefix + "tick.color"], labelsize=10,
                    direction=rc[prefix + "tick.direction"], grid_color=rc["grid.color"],
                    grid_linewidth=rc["grid.linewidth"], grid_alpha=rc["grid.alpha"],
                )
            axis.label.set_color(rc["axes.labelcolor"])
            axis.label.set_size(rc["font.size"])
            axis.labelpad = rc["axes.labelpad"]
        legend = ax.get_legend()
        if legend is not None:
            legend.get_frame().set_facecolor("white")
            legend.get_frame().set_edgecolor("0.8")
        if kind == "hist":
            if legend is not None and legend.legend_handles:
                legend.legend_handles[0].set_facecolor("tab:blue")
            for bar in ax.patches:
                if (bar.get_gid() or "").startswith("hds-excluded-") and bar.get_gid() != "hds-excluded-profile":
                    bar.set_edgecolor("white")
                if (bar.get_gid() or "").startswith("hds-bin-"):
                    bar.set_facecolor("tab:blue")
                    bar.set_edgecolor("white")
                    bar.set_alpha(1)
                    bar.set_linewidth(0.6)
    for text in fig.findobj(match=Text):
        text.set_fontfamily("DejaVu Sans")
        if text.get_bbox_patch() is None:
            text.set_color(rc["text.color"])


class Toolbar(NavigationToolbar2QT):
    def save_figure(self, *args):
        from .figure_view import save_as
        target = save_as(self.canvas, self.canvas.figure, extended=True)
        return str(target) if target else None

    def zoom(self, *args):
        super().zoom(*args)
        self.parent().mode_changed()

    def pan(self, *args):
        super().pan(*args)
        self.parent().mode_changed()

    def press_zoom(self, event):
        self.click_origin = None
        if (self.parent().kind in ("hist", "distribution") and event.inaxes is not None
                and event.button in (1, 3) and event.inaxes.can_zoom()):
            self.click_origin = event.inaxes, event.x, event.y, event.button
        super().press_zoom(event)

    def release_zoom(self, event):
        # Keep the Matplotlib rectangle gesture. A stationary click normally cancels it.
        origin = getattr(self, "click_origin", None)
        self.click_origin = None
        super().release_zoom(event)
        if origin is not None:
            ax, x, y, button = origin
            if (event.inaxes is ax and button == event.button and event.key is None
                    and max(abs(event.x - x), abs(event.y - y)) < 5):
                self.zoom_about(event, .5 if button == 1 else 2.)

    def wheel_zoom(self, event):
        if event.inaxes is not None and event.step and self.mode.name != "PAN":
            self.zoom_about(event, 1.25 ** -max(-4., min(4., event.step)))

    def zoom_about(self, event, factor):
        ax = event.inaxes
        if not ax.get_navigate() or not ax.can_zoom():
            return
        # Transform the viewport in display space, preserving log and inverted axes.
        center = np.array([event.x, event.y])
        box = center + (ax.bbox.get_points() - center) * factor
        with np.errstate(all="ignore"):
            limits = ax.transData.inverted().transform(box)
        if not np.isfinite(limits).all() or (limits[0] == limits[1]).any():
            return
        if ((ax.get_xscale() == "log" and np.min(limits[:, 0]) <= 0)
                or (ax.get_yscale() == "log" and np.min(limits[:, 1]) <= 0)):
            return
        ax.set_xlim(*limits[:, 0])
        ax.set_ylim(*limits[:, 1])
        self.push_current()
        self.canvas.draw_idle()

    def edit_parameters(self):
        super().edit_parameters()
        editor = getattr(self, "_fedit_dialog", None)
        if editor is not None and editor.isVisible():
            editor.setMinimumWidth(458)
            editor.setWindowTitle("Figure options   /   Matplotlib")

    def configure_subplots(self):
        # Native margin controls need manual spacing. A fresh render restores HDS layout.
        fig = self.canvas.figure
        if fig.get_layout_engine() is not None:
            fig.set_layout_engine(None)
        dialog = super().configure_subplots()
        dialog.setWindowTitle("Subplots   /   Matplotlib")
        return dialog


class FigureTools(QWidget):
    """One navigation history per canvas. Buttons delegate to real Qt actions."""

    def __init__(self, canvas, kind, redraw=None, *, opened=True):
        super().__init__()
        self.canvas, self.kind = canvas, kind
        self.engine = canvas.figure.get_layout_engine()
        self.toolbar = Toolbar(canvas, self, coordinates=False)
        self.toolbar.hide()
        if kind in ("hist", "distribution"):
            canvas.mpl_connect("scroll_event", self.toolbar.wheel_zoom)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        self.header, form = disclosure(layout, "Plot controls", "adjust", "#60e0ca", opened=opened)
        self.style_choice = Combo()
        self.style_choice.setAccessibleName("Plot appearance")
        self.style_choice.addItems(["HEP Data Studio", "Matplotlib · Standard"])
        if redraw is not None:
            self.style_choice.currentIndexChanged.connect(lambda _: redraw())
            form.addWidget(self.style_choice)
        else:
            self.style_choice.setCurrentIndex(1)
            form.addWidget(label("Matplotlib  ·  Independent copy", 12, MINT, True))
        actions = {a.text(): a for a in self.toolbar.actions() if not a.isSeparator()}
        self.buttons = {}
        for names in (("Home", "Back", "Forward"), ("Pan", "Zoom", "Subplots"), ("Customize", "Save")):
            row, line = stack(False, 0, 4)
            for name in names:
                action = actions[name]
                title = {"Customize": "Edit axes…", "Save": "Save as…"}.get(name, name)
                hint = action.toolTip()
                if name == "Save":
                    hint = "Save this exact view. Ctrl+E exports the study separately."
                if name == "Zoom" and kind in ("hist", "distribution"):
                    hint = "Zoom in with a click or drag a rectangle. Right-click to zoom out. Home resets the axes."
                button = btn(title, hint=hint, kind="tiny", size=30)
                button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                button.setFont(font(12))
                button.setCheckable(action.isCheckable())
                button.setEnabled(action.isEnabled())
                action.enabledChanged.connect(button.setEnabled)
                action.toggled.connect(button.setChecked)
                button.clicked.connect(action.trigger)
                self.buttons[name] = button
                line.addWidget(button, 1)
            form.addWidget(row)
        self.note = label("Save as… keeps this view.", 11, SUB)
        self.note.setToolTip(
            "View edits last until the next plot rebuild. Save as… writes the displayed "
            "figure. Scientific exports still use the study settings."
        )
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        form.addWidget(self.note)
        from .figure_size import SizeControls
        self.size_controls = SizeControls(canvas)
        form.addWidget(self.size_controls)
        self.header.toggled.connect(lambda checked: None if checked else self.stop())

    @property
    def standard(self):
        return self.style_choice.currentIndex() == 1

    def mode_changed(self):
        mode = self.toolbar.mode.name
        if mode == "ZOOM":
            hint = ("Click or drag to zoom in. Right-click to zoom out."
                    if self.kind in ("hist", "distribution") else "Drag a rectangle to zoom in.")
            self.note.setText(hint + " Home resets the view.")
        elif mode == "PAN":
            self.note.setText("Drag the chart to pan. Click Pan again to exit.")
        else:
            self.note.setText("Save as… keeps this view.")
            self.canvas.setCursor(Qt.CrossCursor)

    def stop(self):
        if self.toolbar.mode.name == "PAN":
            self.toolbar.pan()
        elif self.toolbar.mode.name == "ZOOM":
            self.toolbar.zoom()

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def rendered(self, *, counts=False):
        self.stop()
        editor = getattr(self.toolbar, "_fedit_dialog", None)
        if editor is not None and editor.isVisible():
            editor.reject()
        fig = self.canvas.figure
        if self.engine is not None and fig.get_layout_engine() is not self.engine:
            fig.set_layout_engine(self.engine)
        if self.standard:
            standard_figure(fig, self.kind, counts)
            if self.kind == "scatter" and hasattr(self.canvas, "artist"):
                artist = self.canvas.artist
                if artist is not None and self.canvas.study.color is not None:
                    artist.set_cmap("viridis")
                elif artist is not None:
                    artist.set_facecolor("tab:blue")
        self.toolbar.update()
        self.toolbar.push_current()
        self.canvas.draw_idle()


class FigureCopy(StudioDialog):
    """Inspect a private Matplotlib copy without changing an analysis tool."""

    def __init__(self, source):
        from copy import deepcopy

        super().__init__(source.window())
        self.setWindowTitle("Matplotlib   /   HEP Data Studio")
        self.resize(1230, 760)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 14, 14, 14)
        row.setSpacing(16)
        # Matplotlib's Figure copies detach the original canvas and event handlers.
        self.canvas = FigureCanvasQTAgg(deepcopy(source.figure))
        self.canvas.setMinimumSize(240, 180)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        row.addWidget(self.canvas, 1)
        column, body = stack(True, 0, 12)
        column.setFixedWidth(230)
        row.addWidget(column)
        self.tools = FigureTools(self.canvas, getattr(source, "hds_kind", "copy"))
        body.addWidget(self.tools)
        description = label(
            "Changes here affect this copy only. Close to return to the original plot.",
            12, SUB,
        )
        description.setWordWrap(True)
        body.addWidget(description)
        body.addStretch()
        close = btn("Close", kind="border", size=34)
        close.clicked.connect(self.accept)
        body.addWidget(close)
        self.tools.rendered()


def open_copy(canvas):
    if not canvas.figure.axes or not output_ready(canvas):
        return
    try:
        dialog = FigureCopy(canvas)
    except Exception as exc:
        QMessageBox.warning(canvas, "Matplotlib", f"Could not copy this figure. {exc}")
        return
    try:
        dialog.exec()
    finally:
        dialog.canvas.figure.clear()
        dialog.deleteLater()


class FigureShortcut(QObject):
    """Offer the same inspector for specialist Qt canvases, including modal tools."""

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QEvent.KeyPress and event.key() == Qt.Key_F8 and not event.modifiers():
            if event.isAutoRepeat() or not isinstance(obj, QWidget):
                return False
            win = obj.window()
            if isinstance(win, FigureCopy):
                return False
            targets = [c for c in win.findChildren(FigureCanvasQTAgg)
                       if c.isVisible() and c.figure.axes]
            if not targets:
                return False
            target = next((c for c in targets if c.underMouse()), targets[0])
            if output_ready(target):
                QTimer.singleShot(0, target, lambda: open_copy(target))
            return True
        if (t == QEvent.ContextMenu and isinstance(obj, FigureCanvasQTAgg)
                and not isinstance(obj.window(), FigureCopy)
                and obj.figure.axes and not obj.widgetlock.locked()):
            if not output_ready(obj):
                return True
            menu = QMenu(obj)
            save = menu.addAction("Save figure…")
            action = menu.addAction("Open Matplotlib copy…    F8")
            chosen = menu.exec(event.globalPos())
            menu.deleteLater()
            if chosen == save:
                if hasattr(obj, "save_view"):
                    obj.save_view()
                else:
                    from .figure_view import save_as
                    save_as(obj, obj.figure)
            elif chosen == action:
                open_copy(obj)
            return True
        return False


def install(app):
    app.figure_shortcut = FigureShortcut(app)
    app.installEventFilter(app.figure_shortcut)
