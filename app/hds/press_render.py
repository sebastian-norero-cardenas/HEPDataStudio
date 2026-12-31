# SPDX-License-Identifier: GPL-3.0-only
"""Scientific decorations shared by Plot Studio and Figure Composer."""

from types import SimpleNamespace

import numpy as np
from matplotlib.colors import LogNorm, Normalize, to_rgba
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter

from .curve_plot import draw_guides
from .curves import LINES
from .press import LEVELS, annotation
from .profile import LEVEL1, LEVEL2
from .project import require


def palette(d):
    return d.cmap + ("_r" if d.art.scale.reverse else "")


def scale(fig, ax, artist, d, label):
    s = d.art.scale
    a = artist.get_array()
    if s.norm == "Log":
        require(
            a is not None and np.all(np.ma.compressed(a) > 0),
            "Log colour requires positive plotted values. Select Linear or adjust the selection.",
        )
    low, high = artist.get_clim() if s.low is None else (s.low, s.high)
    if s.low is not None or s.norm == "Log":
        artist.set_norm(
            (LogNorm if s.norm == "Log" else Normalize)(vmin=low, vmax=high)
        )
    artist.set_cmap(palette(d))
    if s.side == "Hidden":
        return
    kw = {}
    if s.side == "Bottom":
        kw = {"location": "bottom", "pad": 0.14}
    else:
        kw = {"pad": 0.025}
    if (s.low is not None or s.norm == "Log" or s.ticks != 5) and high > low:
        kw["ticks"] = (np.geomspace if s.norm == "Log" else np.linspace)(
            low, high, s.ticks
        )
        kw["format"] = FuncFormatter(lambda x, _: f"{x:.4g}")
    if s.low is not None and a is not None:
        below, above = np.ma.min(a) < low, np.ma.max(a) > high
        kw["extend"] = (
            "both"
            if below and above
            else "min"
            if below
            else "max"
            if above
            else "neither"
        )
    cb = fig.colorbar(artist, ax=ax, aspect=32, **kw)
    cb.outline.set_visible(False)
    if cb.solids is not None:
        cb.solids.set_rasterized(d.raster)
    cb.set_label(label, color="#17253e", fontsize=d.paper.size, parse_math=d.paper.math)
    cb.ax.tick_params(length=2, labelsize=d.paper.size - 1, colors="#394962")


def paint_map(fig, ax, c, d):
    from .studio_spec import SYMBOLS

    main = d.layers[0]
    art = d.art
    maps = [
        (c.frame, main.label, main.color, main.stroke),
        *((o.frame, o.label, o.color, o.style) for o in art.maps),
    ]
    joint = art.mode == "Joint"
    which = int(art.mode == "Y profile")
    selected = [
        (pct, t)
        for pct, t in zip(LEVELS, LEVEL2 if joint else LEVEL1, strict=True)
        if pct in art.levels
    ]
    entries = []
    handles = []
    for i, (f, label, color, style) in enumerate(maps, 1):
        x, y = f.x, f.y
        lw = main.weight
        line = LINES[style]
        marker = SYMBOLS[main.marker]
        if joint:
            z = np.array(f.q).reshape(len(y), len(x))
            if i == 1 and art.fill == "Likelihood":
                low, high = (
                    (0.0, max(t for _, t in selected) * 1.5)
                    if art.scale.low is None
                    else (art.scale.low, art.scale.high)
                )
                artist = ax.contourf(
                    x,
                    y,
                    z,
                    levels=np.linspace(low, high, 64),
                    cmap=palette(d),
                    extend="both" if low > 0 else "max",
                    zorder=0.6,
                    antialiased=False,
                )
                artist.set_gid("likelihood-map")
                scale(fig, ax, artist, d, d.colorlabel)
            if art.fill == "Confidence":
                thresholds = [t for _, t in selected]
                fill = ax.contourf(
                    x,
                    y,
                    z,
                    levels=[-1.0e-12, *thresholds],
                    colors=[
                        to_rgba(color, a * main.alpha)
                        for a in np.linspace(0.25, 0.045, len(thresholds))
                    ],
                    antialiased=False,
                    zorder=1.55,
                )
                fill.set_gid(f"confidence-fill-{i}")
            for j, (pct, t) in enumerate(selected):
                if z.max() < t:
                    continue
                curves = ax.contour(
                    x,
                    y,
                    z,
                    levels=[t],
                    colors=[color],
                    linestyles=[line],
                    linewidths=lw * (1 - 0.18 * j),
                    alpha=main.alpha * (1 - 0.16 * j),
                    zorder=3.2,
                )
                curves.set_gid(f"confidence-{i}-{pct}")
                if art.fill == "Likelihood":
                    from matplotlib import patheffects

                    curves.set_path_effects(
                        [
                            patheffects.Stroke(
                                linewidth=lw * (1 - 0.18 * j) + 1.05, foreground="white"
                            ),
                            patheffects.Normal(),
                        ]
                    )
            px, py = f.best
        else:
            pos, stat = f.profile_line(which)
            if art.fill == "Confidence":
                ax.fill_between(
                    pos, stat, 0, color=color, alpha=main.alpha * 0.07, zorder=1.5
                )
            ax.plot(
                pos,
                stat,
                ls=line,
                color=color,
                alpha=main.alpha,
                lw=lw,
                zorder=3,
                gid=f"profile-{i}",
            )
            px, py = f.best[which], 0.0
        if main.marker != "None":
            ax.plot(
                px,
                py,
                marker=marker,
                ms=main.size,
                mfc=color if main.marker != "Ring" else "white",
                mec="white" if main.marker != "Ring" else color,
                mew=0.85,
                zorder=5,
                gid=f"optimum-{i}",
            )
        if label:
            h = Line2D(
                [],
                [],
                lw=lw,
                ls=line,
                color=color,
                marker=marker,
                ms=min(7, main.size),
                gid=f"profile-key-{i}",
            )
            handles.append((h, label))
    if joint:
        ax.set_xlim(min(t[0].x[0] for t in maps), max(t[0].x[-1] for t in maps))
        ax.set_ylim(min(t[0].y[0] for t in maps), max(t[0].y[-1] for t in maps))
    else:
        pos = [t[0].y if which else t[0].x for t in maps]
        ax.set_xlim(min(a[0] for a in pos), max(a[-1] for a in pos))
        top = selected[-1][1]
        ax.set_ylim(-0.045 * top, 1.27 * top)
        for pct, t in selected:
            ax.axhline(
                t,
                color="#65718d",
                lw=0.85,
                ls=(0, (3, 3)),
                zorder=1.9,
                gid=f"threshold-{pct}",
            )
            ax.text(
                0.98,
                t,
                f"{pct}%",
                ha="right",
                va="center",
                transform=ax.get_yaxis_transform(),
                color="#384660",
                fontsize=d.paper.size - 1,
                bbox={"fc": "white", "ec": "none", "pad": 1.35},
                clip_on=True,
            )
    entries.extend(
        (a, a.get_label())
        for a in draw_guides(
            ax, SimpleNamespace(guides=d.guides, logx=False, logy=False), True
        )
    )
    return handles + entries


def decorate(ax, c, d, handles):
    art = d.art
    if art.window:
        ax.set_xlim(art.window[:2])
        ax.set_ylim(art.window[2:])
    xlim, ylim = ax.get_xlim(), ax.get_ylim()
    if c.page == 3 and not art.window:
        for layer in art.layers:
            if layer.kind == "Histogram":
                ylim = (
                    min(ylim[0], min(layer.y) / 1.1) if c.logy else ylim[0],
                    max(ylim[1], max(layer.y) * 1.05),
                )
    for i, o in enumerate(art.layers, 1):
        x, y = o.x, o.y
        color = o.color
        style = LINES[o.style]
        name = f"artwork-{i}"
        h = Line2D([], [], color=color, lw=1.45, ls=style)
        if o.kind in ("Allowed", "Excluded"):
            ax.fill(
                x,
                y,
                facecolor=to_rgba(color, o.alpha),
                edgecolor=color,
                ls=style,
                lw=1.2,
                gid=name,
                zorder=2.5,
            )
        elif o.kind == "Histogram":
            ax.stairs(
                y, x, color=color, ls=style, lw=1.65, baseline=None, gid=name, zorder=4
            )
        else:
            if o.kind in ("Band", "Excluded above", "Excluded below"):
                edge = (
                    o.upper
                    if o.kind == "Band"
                    else ylim[1]
                    if o.kind == "Excluded above"
                    else ylim[0]
                )
                ax.fill_between(
                    x,
                    y,
                    edge,
                    color=color,
                    alpha=o.alpha,
                    zorder=2.2,
                    gid=name + "-fill",
                )
                if o.kind == "Band":
                    ax.plot(
                        x,
                        edge,
                        color=color,
                        ls=style,
                        lw=1.05,
                        zorder=3.7,
                        gid=name + "-upper",
                    )
            ax.plot(
                x,
                y,
                color=color,
                ls=style,
                lw=1.4 if o.kind != "Band" else 1.05,
                gid=name,
                zorder=3.8,
            )
        if o.kind not in ("Curve", "Histogram"):
            h = Patch(facecolor=to_rgba(color, o.alpha), edgecolor=color, ls=style)
        h.set_gid(name + "-key")
        if o.label:
            handles.append((h, o.label))
    for i, t in enumerate(art.notes, 1):
        a = ax.text(
            t.x,
            t.y,
            annotation(t.text, art),
            color=t.color,
            fontsize=t.size,
            ha=t.anchor.lower(),
            va="center",
            transform=ax.transAxes,
            parse_math=d.paper.math,
            zorder=7,
            bbox={
                "boxstyle": "round,pad=.32",
                "fc": "white",
                "ec": "#d3dce8",
                "lw": 0.6,
                "alpha": 0.92,
            }
            if t.boxed
            else None,
            gid=f"annotation-{i}",
        )
        a.set_in_layout(False)
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    return handles


def fit_notes(ax, renderer):
    for obj in ax.texts:
        if "annotation-" not in (obj.get_gid() or ""):
            continue
        frame = obj.get_bbox_patch()
        b = (frame if frame is not None else obj).get_window_extent(renderer)
        require(
            ax.bbox.x0 - 1 <= b.x0
            and ax.bbox.y0 - 1 <= b.y0
            and ax.bbox.x1 + 1 >= b.x1
            and ax.bbox.y1 + 1 >= b.y1,
            "Annotation extends outside the axes. Move it inward, change alignment or use smaller type.",
        )
