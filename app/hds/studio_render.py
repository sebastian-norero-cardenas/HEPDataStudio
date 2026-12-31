# SPDX-License-Identifier: GPL-3.0-only
"""One physical page layout for screen, PDF, SVG and PNG."""

import warnings
from types import SimpleNamespace

import numpy as np
from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import press_render
from .curve_plot import draw_guides, draw_interval
from .curves import LINES
from .figure_spec import FONTS
from .studio_spec import SYMBOLS, density

INK = "#17253e"
SUB = "#394962"


def configure(ax, d):
    p = d.paper
    for side, sp in ax.spines.items():
        sp.set_color("#9daac1" if side in ("bottom", "left") else "#dce3ef")
        sp.set_linewidth(0.62)
    ax.tick_params(
        axis="both",
        which="major",
        labelsize=p.size - 1,
        pad=4,
        length=3,
        width=0.6,
        colors=SUB,
        direction="in",
        top=True,
        right=True,
    )
    ax.tick_params(
        which="minor", colors=SUB, length=1.8, direction="in", top=True, right=True
    )
    ax.grid(d.grid, **({"linewidth": 0.5, "color": "#e4e9f2"} if d.grid else {}))
    ax.set_axisbelow(True)


def point(ax, a, p, d, i):
    kw = {
        "marker": SYMBOLS[p.marker],
        "s": p.size**2,
        "alpha": p.alpha,
        "gid": f"series-{i}",
        "label": p.label,
        "zorder": 3,
        "rasterized": d.raster,
    }
    if a.z is not None:
        kw.update(c=a.z, cmap=d.cmap)
    else:
        kw.update(color=p.color)
    if p.marker == "Ring":
        kw.update(
            facecolors="none", edgecolors=p.color, linewidths=max(0.4, p.weight * 0.7)
        )
        if a.z is not None:
            raise ValueError(
                "Choose a filled marker to show the continuous colour field."
            )
    else:
        kw.update(linewidths=p.weight * 0.8 if p.marker == "Cross" else 0)
    return ax.scatter(a.x, a.y, **kw)


def curve(ax, t, board, p, i, relative):
    x, y = t.path(relative)
    if not relative:
        draw_interval(ax, t, board, p.color, i, True, 1)
    kw = {
        "color": p.color,
        "alpha": p.alpha,
        "linewidth": p.weight,
        "marker": SYMBOLS[p.marker],
        "markersize": p.size * (0.78 if relative else 1),
        "markerfacecolor": "none" if p.marker == "Ring" else p.color,
        "markeredgewidth": 0.75 if p.marker in ("Ring", "Cross") else 0,
        "linestyle": LINES[p.stroke],
        "label": p.label,
    }
    group = f"{'ratio' if relative else 'series'}-{i}"
    line = ax.plot(x, y, **kw, gid=group)[0]
    line.get_path().should_simplify = False
    if p.marker == "None":
        good = np.isfinite(y)
        lone = good & ~np.r_[False, good[:-1]] & ~np.r_[good[1:], False]
        if lone.any():
            ax.plot(
                x[lone],
                y[lone],
                "o",
                color=p.color,
                ms=p.size,
                alpha=p.alpha,
                gid=group + "-isolated",
            )
    return line


def surface(ax, c, d, g, levels):
    mesh = None
    if g is not None and (c.grid is not None or d.filled):
        mesh = ax.pcolormesh(
            g.x,
            g.y,
            np.ma.masked_equal(g.counts, 0),
            cmap=d.cmap,
            vmin=0.5,
            vmax=float(g.counts.max()) + 0.5,
            shading="flat",
            gid="count-grid",
            rasterized=d.raster,
            zorder=0.65,
        )
    if levels:

        def centers(edges, log):
            return (
                np.sqrt(edges[:-1]) * np.sqrt(edges[1:])
                if log
                else edges[:-1] + np.diff(edges) * 0.5
            )

        xx, yy = centers(g.x, c.logx), centers(g.y, c.logy)
        contours = ax.contour(
            xx, yy, g.counts, levels=levels, colors=[d.tone], linewidths=0.93, zorder=4
        )
        contours.set_gid("count-contours")
        labels = ax.clabel(
            contours, fontsize=max(6, d.paper.size - 1.5), inline_spacing=4, fmt="%g"
        )
        for text in labels:
            text.set_bbox(
                {"facecolor": "white", "edgecolor": "none", "alpha": 0.89, "pad": 0.45}
            )
    return mesh


def draw_chart(fig, ax, below, c, d, g, levels, *, compact=False):
    """Paint the same artists on a standalone page or on one set of composition axes."""
    p = d.paper
    configure(ax, d)
    if c.logx:
        ax.set_xscale("log")
    else:
        ax.xaxis.set_major_locator(MaxNLocator(5 if compact or p.width < 120 else 8))
    if c.logy:
        ax.set_yscale("log")
    else:
        ax.yaxis.set_major_locator(
            MaxNLocator(4 if compact else 5 if p.height < 100 else 6)
        )
    title = press_render.annotation(d.title, d.art)
    if not compact and p.width <= 110 and len(title) > 30 and " / " in title:
        a, b = title.split(" / ", 1)
        if a.count("$") % 2 == 0:
            title = a.rstrip() + "\n" + b.lstrip()
    if title:
        ax.set_title(
            title,
            loc="left",
            fontsize=p.size + (0.8 if compact else 2),
            color=INK,
            weight="bold",
            pad=7 if compact else 11,
            parse_math=p.math,
        )
    (below or ax).set_xlabel(
        d.xlabel, fontsize=p.size, color=INK, labelpad=6, parse_math=p.math
    )
    ax.set_ylabel(d.ylabel, fontsize=p.size, color=INK, labelpad=6, parse_math=p.math)
    if c.page in (17, 18):
        if c.page == 17:
            from .distribution_plot import draw

            handles = draw(fig, c.analysis, True, panel=ax, design=d)
        else:
            from .relationship_plot import paint

            handles, _ = paint(fig, ax, c.analysis, d, compact)
        for obj in draw_guides(
            ax, SimpleNamespace(guides=d.guides, logx=c.logx, logy=c.logy), True
        ):
            handles.append((obj, obj.get_label()))
        return press_render.decorate(ax, c, d, handles)
    if c.page == 12:
        return press_render.decorate(ax, c, d, press_render.paint_map(fig, ax, c, d))
    if c.page == 11:
        from .stat_plot import draw_stat

        return press_render.decorate(ax, c, d, draw_stat(ax, below, c, d))
    scale = surface(ax, c, d, g, levels)
    handles = []
    for i, (a, t) in enumerate(zip(c.layers, d.layers, strict=True), 1):
        if not len(a.x):
            continue
        if a.edges is not None:
            # Draw each bin separately. Empty bins on log Y never acquire a pseudocount.
            keep = a.y > 0 if c.logy else np.ones(len(a.x), bool)
            bars = ax.bar(
                a.edges[:-1][keep],
                a.y[keep],
                np.diff(a.edges)[keep],
                align="edge",
                color=t.color,
                edgecolor=t.color,
                linewidth=0.25,
                alpha=t.alpha,
                label=t.label,
                zorder=2,
            )
            for j, bar in zip(np.flatnonzero(keep), bars, strict=True):
                bar.set_gid(f"bin-{j + 1}")
            ax.set_xlim(a.edges[0], a.edges[-1])
            handle = bars
        elif a.trace is not None:
            handle = curve(ax, a.trace, c.source, t, i, False)
            if below is not None:
                curve(below, a.trace, c.source, t, i, True)
        else:
            handle = point(ax, a, t, d, i)
            if a.z is not None:
                scale = handle
            if below is not None and a.ratio is not None:
                valid = np.isfinite(a.ratio)
                below.scatter(
                    a.x[valid],
                    a.ratio[valid],
                    color=t.color,
                    marker=SYMBOLS[t.marker],
                    s=(t.size * 0.78) ** 2,
                    alpha=t.alpha,
                    gid=f"ratio-{i}",
                    linewidths=0.7 if t.marker == "Cross" else 0,
                    rasterized=d.raster,
                )
        if t.label:
            handles.append((handle, t.label))
    if c.links:
        ax.vlines(
            *c.links,
            colors="#536c91",
            linewidths=0.75,
            alpha=0.48,
            gid="paired-links",
            rasterized=d.raster,
            zorder=1.8,
        )
    if c.logy and (c.links or c.page == 4):
        from .figure_spec import intervals

        ax.ignore_existing_data_limits = True
        for a in c.layers:
            if not len(a.x):
                continue
            ax.update_datalim(np.column_stack((a.x, a.y)))
            if a.trace:
                err = intervals(a.trace, c.source)
                if err is not None and err.valid.any():
                    for vector in [err.lo, err.hi]:
                        ax.update_datalim(
                            np.column_stack((a.trace.x[err.valid], vector[err.valid]))
                        )
        ax.autoscale_view()
    if below is not None and not any(
        a.ratio is not None and np.isfinite(a.ratio).any() for a in c.layers
    ):
        below.text(
            0.5,
            0.65,
            "No finite ratios",
            transform=below.transAxes,
            ha="center",
            color=SUB,
        )
    if c.page != 3:
        ax.margins(x=0.05, y=0.095)
    if c.view is not None:
        ax.set_xlim(*c.view[0])
        ax.set_ylim(*c.view[1])
    if scale is not None:
        press_render.scale(
            fig,
            ax,
            scale,
            d,
            d.colorlabel if c.colorlabel else (d.colorlabel or "Rows per cell"),
        )
    for obj in draw_guides(
        ax, SimpleNamespace(guides=d.guides, logx=c.logx, logy=c.logy), True
    ):
        handles.append((obj, obj.get_label()))
    if levels:
        from matplotlib.lines import Line2D

        ranges = ", ".join(f"{val:.6g}" for val in levels)
        handles.append((Line2D([], [], color=d.tone, lw=1.05), f"{ranges} rows / cell"))
    return press_render.decorate(ax, c, d, handles)


def render(c, d):
    d.validate(c)
    g, levels = density(c, d)
    p = d.paper
    family = FONTS[p.font]
    with (
        rc_context(
            {
                "text.usetex": False,
                "font.family": family,
                "font.size": p.size,
                "mathtext.fontset": {
                    "Serif": "dejavuserif",
                    "Sans": "dejavusans",
                    "STIX": "stix",
                }[p.font],
                "text.parse_math": True,
                "path.simplify": False,
            }
        ),
        warnings.catch_warnings(),
    ):
        warnings.filterwarnings("error", message="constrained_layout not applied.*")
        fig = Figure(
            figsize=(p.width / 25.4, p.height / 25.4), dpi=144, layout="constrained"
        )
        canvas = FigureCanvasAgg(fig)
        fig.get_layout_engine().set(w_pad=0.124, h_pad=0.108, hspace=0.032)
        if c.has_pulls:
            ax, below = fig.subplots(2, 1, sharex=True, height_ratios=[3.1, 1])
        elif c.ratio_label:
            ax, below = fig.subplots(2, 1, sharex=True, height_ratios=[3.1, 1])
            if c.page == 4 and c.logy:
                below.set_yscale("log")
            configure(below, d)
            below.axhline(1, ls=":", color=SUB, lw=0.9, zorder=1)
            below.set_ylabel(
                c.ratio_label, fontsize=p.size, color=INK, parse_math=False
            )
            if below.get_yscale() == "linear":
                below.yaxis.set_major_locator(MaxNLocator(3))
        else:
            ax = fig.subplots()
            below = None
        handles = draw_chart(fig, ax, below, c, d, g, levels)
        legend = None
        if p.legend != "Hidden" and handles:
            placement = {"loc": p.legend.lower()}
            if d.anchor is not None:
                placement = {
                    "loc": "lower left",
                    "bbox_to_anchor": d.anchor,
                    "bbox_transform": fig.transFigure,
                    "borderaxespad": 0,
                }
            elif p.legend == "Outside right":
                placement = {"loc": "upper left", "bbox_to_anchor": (1.01, 1.01)}
            legend = ax.legend(
                [h for h, _ in handles],
                [txt for _, txt in handles],
                **placement,
                frameon=True,
                framealpha=0.93,
                facecolor="white",
                edgecolor="#dce2ee",
                borderpad=0.62,
                labelcolor=INK,
                fontsize=max(6, p.size - 0.5),
                handlelength=1.7,
                labelspacing=0.52,
                markerscale=1.65 if c.points > 2000 else 1.1,
            )
            legend.set_gid("studio-legend")
            if d.anchor is not None:
                legend.set_in_layout(False)
            for text in legend.get_texts():
                text.set_parse_math(p.math)
        try:
            canvas.draw()
        except UserWarning as err:
            raise ValueError(
                "Layout too tight. Increase the paper size or reduce the type."
            ) from err
        fig.set_layout_engine("none")
        renderer = canvas.get_renderer()
        press_render.fit_notes(ax, renderer)
        width, height = fig.bbox.width, fig.bbox.height
        for artist in [ax] + ([below] if below is not None else []):
            rect = artist.get_tightbbox(renderer)
            if (
                min(rect.xmin, rect.ymin, width - rect.xmax, height - rect.ymax) < -1
                or artist.bbox.width < 95
                or artist.bbox.height < 36
            ):
                raise ValueError(
                    "Content exceeds the page. Shorten labels or increase dimensions."
                )
        bbox = None
        if legend:
            r = legend.get_window_extent(renderer)
            if r.width > width - 2 or r.height > height - 2:
                raise ValueError("Legend too large. Reduce type or hide the legend.")
            if d.anchor is not None:
                loc = tuple(
                    min(max(v, 5 / maxi), 1 - (size + 5) / maxi)
                    for v, size, maxi in zip(
                        d.anchor, [r.width, r.height], [width, height], strict=True
                    )
                )
                legend.set_bbox_to_anchor(loc, transform=fig.transFigure)
                canvas.draw()
                r = legend.get_window_extent(renderer)
            bbox = tuple(r.transformed(fig.transFigure.inverted()).bounds)
        return fig, bbox, g, levels
