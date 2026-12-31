# SPDX-License-Identifier: GPL-3.0-only
"""The canvas displays an explicit subset of the study's selected source rows."""

import matplotlib as mpl
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QSizePolicy

from .data import ROOT
from .style import CARD

for path in (ROOT / "fonts").glob("*.ttf"):
    font_manager.fontManager.addfont(str(path))
mpl.rcParams.update(
    {
        "font.family": "Inter",
        "text.parse_math": True,
        "axes.unicode_minus": True,
        "svg.fonttype": "path",
        "pdf.fonttype": 42,
        "axes.formatter.useoffset": False,
    }
)
GRADIENT = ["#bc7bff", "#8a85ff", "#489fff", "#27ccf5", "#34edcc", "#9bf0ac", "#ffde86", "#ff987e"]
MAP = LinearSegmentedColormap.from_list("prism", GRADIENT, 512)
PAPER_MAP = LinearSegmentedColormap.from_list(
    "paper",
    ["#6825b3", "#5046b8", "#235fc2", "#0086b7", "#008e80", "#6d9d3e", "#cf8120", "#d3422c"],
    512,
)


def limits(a):
    lo, hi = float(a.min()), float(a.max())
    if hi == lo:
        pad = abs(lo) * 0.05 or 0.5
        lo, hi = lo - pad, hi + pad
    return lo, hi


def build(fig, s, paper=False):
    fig.clear()
    bg, fg, tick, grid = (
        ("#ffffff", "#15192c", "#394056", "#dfe3ec")
        if paper
        else (CARD, "#ced6eb", "#9ba8c3", "#262d40")
    )
    fig.set_facecolor(bg)
    ax = fig.add_subplot(111, facecolor=bg)
    if not len(s.drawn):
        ax.set_axis_off()
        msg = (
            "No numeric columns available\nReview the Columns tab."
            if s.y is None
            else "No rows match these filters."
            if not len(s.ids)
            else "No drawable rows\nCheck the axes, color field and log scales."
        )
        ax.text(
            0.5,
            0.5,
            msg,
            ha="center",
            va="center",
            color=tick,
            fontsize=11,
            linespacing=1.6,
            transform=ax.transAxes,
        )
        return ax, None
    x, y = [s.src.values(k)[s.drawn] for k in (s.x, s.y)]
    kwargs = {}
    if s.color is not None:
        c = s.src.values(s.color)[s.drawn]
        lo, hi = limits(c)
        kwargs.update(c=c, cmap=PAPER_MAP if paper else MAP, vmin=lo, vmax=hi)
    else:
        kwargs["color"] = "#6951c8" if paper else "#ac9bff"
    if s.logx:
        ax.set_xscale("log")
    if s.logy:
        ax.set_yscale("log")
    count = len(s.drawn)
    marker_size = (s.size / 3) ** 2 * (
        38 if count < 100 else 14 if count < 1500 else 4.2 if count < 20000 else 2.3
    )
    artist = ax.scatter(
        x,
        y,
        s=marker_size,
        linewidths=0,
        alpha=0.94 if count < 1500 else 0.78,
        gid="hds-points",
        **kwargs,
    )
    if paper and s.color is not None:
        bar = fig.colorbar(artist, ax=ax, pad=0.03, aspect=32)
        bar.set_label(s.label(s.color), color=fg, labelpad=10, parse_math=False)
        bar.ax.tick_params(colors=tick, labelsize=9)
        bar.outline.set_visible(False)
    for spine in ax.spines.values():
        spine.set_color(grid)
        spine.set_linewidth(0.75)
    ax.tick_params(colors=tick, labelsize=9, pad=8, length=0, which="major")
    ax.tick_params(colors=tick, length=2, which="minor")
    if not s.logy:
        ax.yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
    if not s.logx:
        ax.xaxis.set_major_locator(MaxNLocator(nbins=9, steps=[1, 2, 2.5, 5, 10]))
    ax.set_axisbelow(True)
    if s.grid:
        ax.grid(True, color=grid, linewidth=0.7)
    else:
        ax.grid(False)
    for setter, key, pad in ((ax.set_xlabel, s.x, 7), (ax.set_ylabel, s.y, 11)):
        # Parse only our own math labels. A header supplied by the user stays literal.
        preset = {
            "qT_MeV": r"$q_{T}$  [MeV/c]",
            "pt_min_GeV": r"Minimum $p_T$  [GeV]",
            "recoil_GeV": r"Pair $p_T$  [GeV]",
            "lam12": r"$\lambda_{12}$",
            "omega_h2": r"$\Omega h^2$",
            "cos_theta": r"$\cos\theta^*$",
        }
        math_label = bool(s.src.example and key in preset)
        setter(
            preset[key] if math_label else s.label(key),
            fontsize=10,
            color=fg,
            labelpad=pad,
            parse_math=math_label,
        )
    ax.margins(x=0.057, y=0.085)
    if s.view is not None:
        ax.set_xlim(*s.view[0])
        ax.set_ylim(*s.view[1])
    return ax, artist


class Canvas(FigureCanvasQTAgg):
    picked = Signal(int)
    moved = Signal(str)

    def __init__(self):
        super().__init__(Figure(dpi=100, figsize=(7, 3.5), facecolor=CARD, layout="constrained"))
        self.figure.get_layout_engine().set(w_pad=0.06, h_pad=0.04)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumSize(230, 150)
        self.setFocusPolicy(Qt.NoFocus)
        self.ax = self.study = self.artist = self.ring = self.start = self.screen = None
        self.mode = "pick"
        for name, fn in [
            ("button_press_event", self.press),
            ("button_release_event", self.release),
            ("motion_notify_event", self.motion),
            ("scroll_event", self.zoom),
            ("draw_event", self.cache),
            ("axes_leave_event", self.leave),
        ]:
            self.mpl_connect(name, fn)

    def render_study(self, study):
        self.start = self.screen = self.ring = None
        self.study = study
        self.ax, self.artist = build(self.figure, study)
        if hasattr(self, "controls"):
            self.controls.rendered()
        self.mark(study.focus)
        self.moved.emit("")
        self.draw_idle()

    def mark(self, row):
        if self.ring is not None:
            self.ring.remove()
            self.ring = None
        if row is not None and self.artist is not None:
            ids = self.study.drawn
            j = ids.searchsorted(row)
            if j < len(ids) and ids[j] == row:
                x, y = self.artist.get_offsets()[j]
                (self.ring,) = self.ax.plot(
                    [x],
                    [y],
                    "o",
                    ms=12,
                    mew=1.6,
                    mec="#171f32" if getattr(self, "controls", None) and self.controls.standard else "#ffffff",
                    mfc="none",
                    zorder=10,
                    scalex=False,
                    scaley=False,
                )
        self.draw_idle()

    def cache(self, _event):
        if self.artist is not None:
            self.screen = self.ax.transData.transform(np.asarray(self.artist.get_offsets()))

    def leave(self, _):
        self.moved.emit("")

    def press(self, e):
        if self.widgetlock.locked():
            return
        if e.inaxes != self.ax or self.artist is None:
            return
        if e.dblclick:
            self.home()
        elif e.button == 1 and self.mode == "pick":
            if self.screen is None:
                return
            dist = np.hypot(self.screen[:, 0] - e.x, self.screen[:, 1] - e.y)
            nearby = np.flatnonzero(dist <= 10 * self.device_pixel_ratio)
            if not len(nearby):
                return
            indices = nearby[np.argsort(dist[nearby], kind="stable")]
            group = self.study.drawn[
                indices[dist[indices] <= dist[indices[0]] + 1.5 * self.device_pixel_ratio]
            ]
            i = 0
            if self.study.focus in group:
                i = (int(np.flatnonzero(group == self.study.focus)[0]) + 1) % len(group)
            self.picked.emit(int(group[i]))
        elif e.button in (1, 2):
            self.start = (e.x, e.y, self.ax.transData.frozen().inverted())
            self.setCursor(Qt.ClosedHandCursor)

    def motion(self, e):
        if self.artist is None:
            return
        if self.start:
            x, y, inv = self.start
            a, b = self.ax.bbox.get_points() - [e.x - x, e.y - y]
            self.apply(inv.transform([a, b]).T)
        elif e.inaxes == self.ax and e.xdata is not None and e.ydata is not None:
            self.moved.emit(f"X   {e.xdata:.6g}       Y   {e.ydata:.6g}")

    def release(self, _):
        if self.widgetlock.locked():
            return
        if self.start is not None and self.toolbar:
            self.toolbar.push_current()
        self.start = None
        self.set_mode(self.mode)

    def set_mode(self, mode):
        self.mode = mode
        self.setCursor(Qt.CrossCursor if mode == "pick" else Qt.OpenHandCursor)

    def apply(self, bounds):
        if not np.isfinite(bounds).all():
            return
        for pair, log in zip(bounds, (self.study.logx, self.study.logy)):
            if pair[0] >= pair[1] or (log and pair[0] <= 0):
                return
        self.ax.set_xlim(*bounds[0])
        self.ax.set_ylim(*bounds[1])
        self.study.view = (self.ax.get_xlim(), self.ax.get_ylim())
        self.draw_idle()

    def zoom(self, e):
        if self.widgetlock.locked():
            return
        if e.inaxes != self.ax or self.artist is None or self.start:
            return
        center = np.array([e.x, e.y])
        box = (self.ax.bbox.get_points() - center) * (0.78 if e.step > 0 else 1 / 0.78) + center
        with np.errstate(over="ignore", under="ignore"):
            self.apply(self.ax.transData.inverted().transform(box).T)
            if self.toolbar:
                self.toolbar.push_current()

    def home(self):
        if self.study is None:
            return
        self.study.view = None
        self.render_study(self.study)
