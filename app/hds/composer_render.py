# SPDX-License-Identifier: GPL-3.0-only
"""Direct Matplotlib composition. One coordinate system per plot and one physical page."""

import re
import warnings
from dataclasses import dataclass, replace

import numpy as np
from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

from .composition import comparisons
from .figure_spec import FONTS
from .project import require
from .studio_render import INK, SUB, configure, curve, draw_chart, point
from .studio_spec import density


@dataclass
class Plot:
    axes: object
    lower: object
    data: list
    grid: object
    levels: tuple
    bounds: tuple = ()


def caption(ax, title, letter, p, math):
    """Wrap at word boundaries outside math. The full title is retained in the project."""
    t = ax.set_title(
        "",
        loc="left",
        fontsize=p.font + 0.8,
        color=INK,
        weight="bold",
        pad=7,
        parse_math=math,
    )
    renderer = ax.figure.canvas.get_renderer()
    width = ax.figure.bbox.width / p.shape[1] - p.font * 12
    lines = []
    current = letter
    words = re.findall(r"(?:\$[^$]*\$|[^\s$]+)+", title) if math else title.split()
    for word in words:
        trial = (
            current
            + ("  " if current == letter and current else " " if current else "")
            + word
        )
        t.set_text(trial)
        if current and t.get_window_extent(renderer).width > width:
            lines.append(current)
            current = word
        else:
            current = trial
    t.set_text("\n".join(lines + [current]))
    return t


def lower_plot(ax, panel, d, rows):
    ratio = panel.mode == "Ratio"
    match = panel.chart.page == 7
    title = (
        ("B / A" if ratio else "B − A")
        if match
        else ("Y / ref." if ratio else "Y − ref.")
    )
    configure(ax, d)
    ax.axhline(1 if ratio else 0, ls=(0, (3, 2)), lw=0.9, color="#627392", zorder=1)
    ax.yaxis.set_major_locator(MaxNLocator(3, min_n_ticks=2))
    ax.set_ylabel(title, fontsize=d.paper.size - 0.5, color=INK)
    for pair in rows:
        a = panel.chart.layers[pair.index]
        paint = d.layers[pair.index]
        if a.trace is not None:
            vec = np.full_like(a.trace.y, np.nan, dtype=float)
            vec[a.trace.order] = pair.value
            trace = replace(a.trace, ratios=vec)
            curve(ax, trace, panel.chart.source, paint, pair.index + 1, True)
        else:
            use = np.isfinite(pair.value)
            point(
                ax,
                replace(a, x=pair.x[use], y=pair.value[use]),
                replace(paint, size=paint.size * 0.8),
                d,
                pair.index + 1,
            )
    if not any(np.isfinite(r.value).any() for r in rows):
        ax.text(
            0.5, 0.73, "No valid pairs", transform=ax.transAxes, ha="center", color=SUB
        )
    ax.margins(y=0.17)


def share(plots, coord):
    """Equal numeric ranges including the original zoom, without mutating source limits."""
    limits = [getattr(x.axes, "get_" + coord + "lim")() for x in plots]
    limits = min(a for a, b in limits), max(b for a, b in limits)
    for x in plots:
        getattr(x.axes, "set_" + coord + "lim")(*limits)


def key(handle, text, panel):
    if hasattr(handle, "get_gid"):
        gid = handle.get_gid() or ""
        if gid.startswith("artwork-"):
            return (text, panel.design.art.layers[int(gid.split("-")[1]) - 1])
        if gid.startswith("profile-key-"):
            return (
                text,
                handle.get_color(),
                handle.get_linestyle(),
                handle.get_marker(),
            )
        if gid.startswith("series-"):
            paint = panel.design.layers[int(gid.split("-")[1]) - 1]
            return (
                text,
                paint,
                panel.chart.page,
                panel.design.cmap if panel.chart.colorlabel else None,
            )
        if gid.startswith("guide-"):
            return (text, panel.design.guides[int(gid.split("-")[1]) - 1])
    if panel.chart.page in (17, 18):
        return (text, panel.chart.page, panel.design.layers)
    if panel.chart.page == 11:
        if gid == "fit-background":
            return (text, "background")
        return (
            (text, "data", panel.design.layers[0])
            if gid == "observations"
            else (text, "model", panel.design.layers[-1])
        )
    if panel.chart.page == 3:
        return (text, panel.design.layers[0], "bar")
    return (text, panel.design.tone)


def legend_entries(entries, panel):
    result = []
    for handle, txt in entries:
        k = key(handle, txt, panel)
        # A separate key keeps fine scatter points readable without changing the data.
        if (
            hasattr(handle, "get_gid")
            and (handle.get_gid() or "").startswith("series-")
            and panel.chart.page != 4
        ):
            from .studio_spec import SYMBOLS

            t = k[1]
            if panel.chart.colorlabel:
                continue  # the colour bar carries this encoding
            handle = Line2D(
                [],
                [],
                ls="none",
                marker=SYMBOLS[t.marker],
                markersize=4.8,
                markeredgewidth=0.9,
                markerfacecolor="none" if t.marker == "Ring" else t.color,
                color=t.color,
            )
        result.append((k, handle, txt, panel.design.paper.math))
    return result


def make_legend(obj, items, size, **kw):
    le = obj.legend(
        [h for k, h, t, m in items],
        [t for k, h, t, m in items],
        fontsize=max(6, size - 0.5),
        labelcolor=INK,
        handlelength=1.6,
        handletextpad=0.52,
        columnspacing=1.65,
        labelspacing=0.4,
        edgecolor="#dce2ee",
        framealpha=0.95,
        **kw,
    )
    for t, entry in zip(le.get_texts(), items, strict=True):
        t.set_parse_math(entry[-1])
    return le


def shared_legend(fig, entries, size):
    unique = {}
    for idx, group in enumerate(entries):
        for item in group:
            k, _, _text, math = item
            unique.setdefault((k, math), [item, []])[1].append(chr(97 + idx))
    if not unique:
        return None
    items = []
    for (k, h, t, m), letters in unique.values():
        if sum(e[0][2] == t for e in unique.values()) > 1:
            t = f"({','.join(letters)})  {t}"
        items.append((k, h, t, m))
    for n in range(min(8, len(items)), 0, -1):
        le = make_legend(
            fig,
            items,
            size,
            loc="outside lower center",
            ncols=n,
            frameon=False,
            borderaxespad=0.8,
        )
        if le.get_window_extent(fig.canvas.get_renderer()).width < fig.bbox.width - 24:
            le.set_gid("shared-legend")
            return le
        le.remove()
    raise ValueError("Shorten the legend labels or choose Per panel.")


def draw(doc):
    doc.check()
    with (
        rc_context(
            {
                "text.usetex": False,
                "font.family": "DejaVu Sans",
                "font.size": doc.page.font,
                "mathtext.fontset": "dejavusans",
                "text.parse_math": True,
                "path.simplify": False,
            }
        ),
        warnings.catch_warnings(),
    ):
        warnings.filterwarnings("error", message="constrained_layout not applied.*")
        try:
            return page_figure(doc)
        except UserWarning as e:
            raise ValueError(
                "Enlarge the page, shorten labels or reduce the type."
            ) from e


def page_figure(doc):
    p = doc.page
    w, h = p.mm
    fig = Figure(figsize=(w / 25.4, h / 25.4), dpi=144, layout="constrained")
    canvas = FigureCanvasAgg(fig)
    fig.get_layout_engine().set(w_pad=0.109, h_pad=0.092, wspace=0.035, hspace=0.045)
    if p.title:
        fig.suptitle(p.title, fontsize=p.font + 3, weight="bold", color=INK)
    rows, cols = p.shape
    gs = fig.add_gridspec(rows, cols)
    plots = []
    entries = []
    for i, panel in enumerate(doc.panels):
        c, d = panel.chart, panel.design
        letter = chr(97 + i)
        begin = len(fig.axes)
        data = comparisons(panel)
        has_lower = bool(data) or c.has_pulls
        sub = (
            gs[i].subgridspec(2, 1, height_ratios=[3.05, 1], hspace=0.04)
            if has_lower
            else None
        )
        ax = fig.add_subplot(sub[0] if has_lower else gs[i])
        low = fig.add_subplot(sub[1], sharex=ax) if has_lower else None
        g, levels = density(c, d)
        paint = replace(d, paper=replace(d.paper, size=p.font), title="", anchor=None)
        font = FONTS[d.paper.font]
        with rc_context(
            {
                "font.family": font,
                "mathtext.fontset": {
                    "Serif": "dejavuserif",
                    "Sans": "dejavusans",
                    "STIX": "stix",
                }[d.paper.font],
            }
        ):
            artists = draw_chart(
                fig, ax, low if c.has_pulls else None, c, paint, g, levels, compact=True
            )
            from .press import annotation

            caption(
                ax,
                annotation(d.title, d.art),
                f"({letter})" if p.labels else "",
                p,
                d.paper.math,
            )
            if low is not None:
                ax.tick_params(labelbottom=False)
                low.set_xlabel(
                    d.xlabel,
                    fontsize=p.font,
                    color=INK,
                    labelpad=4,
                    parse_math=d.paper.math,
                )
                ax.set_xlabel("")
                if data:
                    lower_plot(low, panel, paint, data)
            group = legend_entries(artists, panel)
            entries.append(group)
            if p.legend == "Per panel" and group and d.paper.legend != "Hidden":
                loc = d.paper.legend.lower()
                if loc == "outside right" or d.anchor is not None:
                    loc = "best"
                make_legend(ax, group, p.font, loc=loc, frameon=True, borderpad=0.5)
        for a in fig.axes[begin:]:
            prefix = "panel-" + letter + ("-lower-" if a is low else "-")
            for artist in a.findobj():
                if artist.get_gid():
                    gid = artist.get_gid()
                    if a is low and panel.mode == "Residual":
                        gid = gid.replace("ratio-", "residual-", 1)
                    artist.set_gid(prefix + gid)
        plots.append(Plot(ax, low, data, g, levels))
    for coord, setting in (("x", p.share_x), ("y", p.share_y)):
        if setting:
            share(plots, coord)
    if p.share_y and all(panel.chart.has_pulls for panel in doc.panels):
        limit = max(plot.lower.get_ylim()[1] for plot in plots)
        for plot in plots:
            plot.lower.set_ylim(-limit, limit)
    le = shared_legend(fig, entries, p.font) if p.legend == "Shared" else None
    canvas.draw()
    fig.set_layout_engine("none")
    r = canvas.get_renderer()
    bounds = []
    for plot in plots:
        a = plot.axes
        from .press_render import fit_notes

        fit_notes(a, r)
        require(
            a.bbox.width > 95
            and a.bbox.height > 68
            and (plot.lower is None or plot.lower.bbox.height > 33),
            "Panel too small. Enlarge the page or reduce type.",
        )
        for ax in (a, plot.lower):
            if ax is None:
                continue
            box = ax.get_tightbbox(r)
            bounds.append(box)
            if ax.get_legend():
                rect = ax.get_legend().get_window_extent(r)
                require(
                    rect.width <= ax.bbox.width and rect.height <= ax.bbox.height,
                    "Legend too large. Try a shared legend or shorten the labels.",
                )
        from matplotlib.transforms import Bbox

        box = Bbox.union([x.bbox for x in (a, plot.lower) if x is not None])
        plot.bounds = tuple(box.transformed(fig.transFigure.inverted()).bounds)
    if le:
        bounds.append(le.get_window_extent(r))
    if p.title:
        bounds.append(fig._suptitle.get_window_extent(r))
    for b in bounds:
        require(
            min(b.xmin, b.ymin, fig.bbox.width - b.xmax, fig.bbox.height - b.ymax)
            >= -1,
            "Content exceeds page. Shorten the labels or choose a larger page.",
        )
    return fig, plots
