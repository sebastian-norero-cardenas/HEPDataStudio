# SPDX-License-Identifier: GPL-3.0-only
"""The same renderer handles screen and print. The cursor belongs to the screen only."""

import csv
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from .curves import LINES, MARKERS, evaluate, units
from .expressions import provenance
from .figure_spec import (
    COLORS,
    FONTS,
    check_band,
    interval_runs,
    intervals,
    validate_design,
)
from .style import CARD


def ink(color, paper):
    c = np.asarray(to_rgb(color))
    if paper:
        light = c @ [0.2126, 0.7152, 0.0722]
        if light > 0.55:
            c = c * (0.48 / light)
    return c


def draw_interval(ax, t, b, color, k, paper, base):
    err = intervals(t, b)
    if err is None:
        return
    mode = t.layer.errors.mode
    band = "band" in mode.lower()
    if band:
        try:
            check_band(t, err)
        except ValueError:
            # The order might have changed outside the Designer. Keep the intervals visible.
            mode = "Bars"
            band = False
    for j, part in enumerate(interval_runs(t, err), 1):
        if band and len(part) > 1:
            ax.fill_between(
                t.x[part],
                err.lo[part],
                err.hi[part],
                alpha=0.28 if paper else 0.24,
                facecolor=color,
                edgecolor=color,
                linewidth=0.45,
                zorder=1.4,
                gid=f"band-{k}-{j}",
            )
        if "Bars" in mode or len(part) == 1:
            y = t.y[part]
            bars = ax.errorbar(
                t.x[part],
                y,
                yerr=np.vstack([y - err.lo[part], err.hi[part] - y]),
                fmt="none",
                ecolor=color,
                elinewidth=0.88 * base,
                capsize=1.9 * base,
                capthick=0.88 * base,
                zorder=1.8,
            )
            bars.lines[2][0].set_gid(f"errors-{k}-{j}")


def draw_guides(ax, b, paper):
    # Restore the data limits so decorations never change the data window.
    xlim, ylim = ax.get_xlim(), ax.get_ylim()
    handles = []
    for i, g in enumerate(b.guides, 1):
        if not g.usable(b):
            continue
        color = ink(COLORS[g.color], paper)
        kw = {"color": color, "label": g.label, "gid": f"guide-{i}"}
        if "region" in g.kind:
            f = ax.axvspan if g.kind[0] == "X" else ax.axhspan
            obj = f(
                g.start, g.end, alpha=0.12 if paper else 0.16, lw=0, zorder=0.5, **kw
            )
        else:
            f = ax.axvline if g.kind[0] == "X" else ax.axhline
            obj = f(g.start, ls=(0, (4, 3)), lw=1, zorder=1.2, **kw)
        if g.label:
            handles.append(obj)
    if b.guides:
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
    return handles


def render(fig, b, traces, paper=False):
    fig.clear()
    cfg = b.paper
    size = cfg.size if paper else 10
    base = size / 10 if paper else 1.0
    family = FONTS[cfg.font] if paper else FONTS["Sans"]
    axis_font = {"fontsize": size, "fontfamily": family, "parse_math": cfg.math}
    bg, fg, tick, grid = (
        ("#ffffff", "#15192c", "#384056", "#dce1ec")
        if paper
        else (CARD, "#ced6eb", "#9ba8c3", "#252c40")
    )
    fig.set_facecolor(bg)
    show_ratios = b.ratios and bool(traces)
    if show_ratios:
        top, bottom = fig.subplots(2, 1, sharex=True, height_ratios=[3, 1.22])
    else:
        top = fig.subplots()
        bottom = None
    count = sum(len(t.order) for t in traces)
    for ax in fig.axes:
        ax.set_facecolor(bg)
        ax.set_axisbelow(True)
        for side, spine in ax.spines.items():
            spine.set_color(grid)
            spine.set_visible(side in ("left", "bottom"))
        if b.grid:
            ax.grid(True, color=grid, linewidth=0.68)
        ax.tick_params(colors=tick, pad=4 if paper else 7, length=0, labelsize=size - 1)
        ax.tick_params(colors=tick, length=2, which="minor")
    if not count:
        for ax in fig.axes:
            ax.set_axis_off()
        top.text(
            0.5,
            0.5,
            "No drawable samples\nCheck visible series, cuts and log scales."
            if traces
            else "Choose Add series to compare scans"
            if not b.series
            else "Make a series visible to start.",
            ha="center",
            va="center",
            linespacing=1.8,
            transform=top.transAxes,
            color=tick,
        )
        return top, bottom
    if b.logx:
        top.set_xscale("log")
    else:
        top.xaxis.set_major_locator(
            MaxNLocator(
                nbins=(5 if paper and cfg.width <= 115 else 9), steps=[1, 2, 2.5, 5, 10]
            )
        )
    if b.logy:
        top.set_yscale("log")
    else:
        top.yaxis.set_major_locator(MaxNLocator(nbins=6))
    if bottom is not None:
        if b.logy:
            bottom.set_yscale("log")
        else:
            bottom.yaxis.set_major_locator(MaxNLocator(nbins=3))
        if any(np.isfinite(t.ratios).any() for t in traces):
            bottom.axhline(1, color=tick, linestyle=":", lw=1.1, zorder=1)
        else:
            bottom.set_yticks([])
            bottom.text(
                0.5,
                0.5,
                "No valid ratios",
                transform=bottom.transAxes,
                ha="center",
                va="center",
                color=tick,
            )
        bottom.set_ylabel("Y / ref.", color=fg, labelpad=6, **axis_font)
    handles = []
    for k, t in enumerate(traces, 1):
        c = t.layer
        for ax, relative in [(top, False), (bottom, True)]:
            if ax is None:
                continue
            x, y = t.path(relative)
            if not np.isfinite(y).any():
                continue
            mark = MARKERS[c.marker]
            col = ink(c.color, paper)
            size = (
                5.9
                if len(t.order) < 90
                else 4
                if len(t.order) < 600
                else 2
                if len(t.order) < 5000
                else 1
            )
            if relative:
                size *= 0.78
            if paper:
                size_marker = (
                    4.3 if len(t.order) < 60 else 3.3 if len(t.order) < 250 else 2.2
                ) * base
                size = min(size, size_marker)
            if not relative:
                draw_interval(ax, t, b, col, k, paper, base)
            group = f"{'ratio' if relative else 'curve'}-{k}"
            (line,) = ax.plot(
                x,
                y,
                linestyle=LINES[c.line],
                linewidth=(1.05 if relative else 1.45) * base
                if paper
                else (1.45 if relative else 1.95),
                color=col,
                label=c.legend or c.name,
                marker=mark,
                markersize=size,
                markeredgecolor=bg if size > 3 else col,
                markeredgewidth=0.75 if size > 3 else 0,
                markerfacecolor=col,
                solid_capstyle="round",
                gid=group,
            )
            if not relative:
                handles.append((line, bool(c.legend and cfg.math)))
            line.get_path().should_simplify = False
            if mark == "None":
                good = np.isfinite(y)
                isolated = good & ~np.r_[False, good[:-1]] & ~np.r_[good[1:], False]
                if isolated.any():
                    ax.plot(
                        x[isolated],
                        y[isolated],
                        "o",
                        color=col,
                        ms=4,
                        gid=group + "-isolated",
                    )
    top.set_ylabel(b.ylabel, color=fg, labelpad=6, **axis_font)
    (bottom if bottom is not None else top).set_xlabel(
        b.xlabel, color=fg, labelpad=6, **axis_font
    )
    # Collections on logarithmic axes may contribute transformed bounds.
    # Rebuild the main limits from the actual data and interval endpoints once.
    if any(t.layer.errors.mode != "None" for t in traces):
        top.ignore_existing_data_limits = True
        for t in traces:
            if not len(t.order):
                continue
            top.update_datalim(np.column_stack((t.x[t.order], t.y[t.order])))
            err = intervals(t, b)
            if err is not None and err.valid.any():
                at = err.valid
                for edge in (err.lo, err.hi):
                    top.update_datalim(np.column_stack((t.x[at], edge[at])))
    for ax in fig.axes:
        ax.margins(x=0.048, y=0.10)
    if b.view is not None:
        top.set_xlim(*b.view[0])
        top.set_ylim(*b.view[1])
    decorators = draw_guides(top, b, paper)
    if paper:
        top.set_title(
            b.title,
            color=fg,
            pad=10,
            loc="left",
            fontsize=cfg.size + 2,
            weight="bold",
            fontfamily=family,
            parse_math=cfg.math,
        )
        handles.extend((v, cfg.math) for v in decorators)
        outside = cfg.legend == "Outside right"
        if cfg.legend != "Hidden" and handles:
            position = (
                {"loc": "upper left", "bbox_to_anchor": (1.015, 1), "borderaxespad": 0}
                if outside
                else {"loc": cfg.legend.lower(), "borderaxespad": 0.55}
            )
            legend = top.legend(
                handles=[h for h, _ in handles],
                labels=[h.get_label() for h, _ in handles],
                **position,
                prop={"size": cfg.size - 1, "family": family},
                frameon=not outside,
                facecolor=bg,
                edgecolor="none",
                framealpha=0.9,
                labelspacing=0.6,
                handlelength=2.3,
            )
            for text, (_, math) in zip(legend.get_texts(), handles, strict=True):
                text.set_parse_math(math)
        if bottom is not None:
            bottom.set_title(
                "Reference   ·   " + (b.ref.legend or b.ref.name),
                loc="right",
                fontsize=cfg.size - 1,
                fontfamily=family,
                color=tick,
                pad=4,
                parse_math=bool(b.ref.legend and cfg.math),
            )
    return top, bottom


def paper_figure(board, traces):
    """Lay out once in physical units. All exports use these axes, including the preview."""
    validate_design(board)
    cfg = board.paper
    for t in traces:
        check_band(t, intervals(t, board))
    if not any(len(t.order) for t in traces):
        raise ValueError("Show at least one drawable sample to preview.")
    with rc_context(
        {
            "font.family": FONTS[cfg.font],
            "mathtext.fontset": {
                "Sans": "dejavusans",
                "Serif": "dejavuserif",
                "STIX": "stix",
            }[cfg.font],
            "text.usetex": False,
        }
    ):
        fig = Figure(
            figsize=(cfg.width / 25.4, cfg.height / 25.4), dpi=144, layout="constrained"
        )
        canvas = FigureCanvasAgg(fig)
        fig.get_layout_engine().set(w_pad=0.12, h_pad=0.10, hspace=0.035)
        top, ratio = render(fig, board, traces, paper=True)
        canvas.draw()
        fig.set_layout_engine("none")
        renderer = canvas.get_renderer()
        for ax in fig.axes:
            box = ax.get_tightbbox(renderer)
            if (
                box.xmin < 0
                or box.ymin < 0
                or box.xmax > fig.bbox.width + 1
                or box.ymax > fig.bbox.height + 1
                or ax.bbox.width < 110
                or ax.bbox.height < 46
            ):
                raise ValueError(
                    "Content does not fit. Enlarge the page, shorten labels or reduce type size."
                )
        leg = top.get_legend()
        if leg is not None:
            box = leg.get_window_extent(renderer)
            if box.height > top.bbox.height + 1 or (
                cfg.legend != "Outside right" and box.width > top.bbox.width
            ):
                raise ValueError(
                    "Legend does not fit. Change position, shorten names or increase the page size."
                )
        return fig, top, ratio


def save_curves(b, destination):
    traces = evaluate(b)
    if not any(len(t.order) for t in traces):
        raise ValueError(
            "No drawable series. Change visibility, cuts or log scales first."
        )
    stamp = datetime.now(UTC)
    out = Path(
        tempfile.mkdtemp(
            dir=destination, prefix=stamp.strftime("HDS-curves-%Y%m%d-%H%M%S-")
        )
    )
    try:
        recipe = {
            "application": "HEP Data Studio / HDS-1.0.0",
            "time_utc": stamp.isoformat(),
            "title": b.title,
            "paper": asdict(b.paper),
            "guides": [{**asdict(g), "active": g.usable(b)} for g in b.guides],
            "intervals": "Y coordinates on the main panel only. Raw fields copied per series. No propagation into ratios.",
            "x_label": b.xlabel,
            "y_label": b.ylabel,
            "log_x": b.logx,
            "log_y": b.logy,
            "reference": b.ref.name,
            "ratio_panel": b.ratios,
            "grid": b.grid,
            "scope": "Visible series. Selected rows in original source order. One-based plot_order and segment. Blank order = not drawn.",
            "matching": "Identical finite binary64 X, unique on both sides. No interpolation. Ratios use plotted samples only.",
            "series": [],
        }
        with (out / "curves.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "series_id",
                    "series",
                    "source",
                    "source_row",
                    "x",
                    "y",
                    "plot_order",
                    "segment",
                    "point_status",
                    "ratio",
                    "ratio_status",
                    "y_lower",
                    "y_upper",
                    "interval_status",
                ]
            )
            for i, t in enumerate(traces, 1):
                c = t.layer
                src = c.study.src
                indices = np.zeros(len(t.rows), dtype=int)
                indices[t.order] = np.arange(1, len(t.order) + 1)
                file = f"series_{i:02d}.csv"
                err = intervals(t, b)
                rec = {
                    "print_legend": c.legend or c.name,
                    "uncertainty": asdict(c.errors),
                    "valid_intervals": int(err.valid.sum()) if err is not None else 0,
                    "id": i,
                    "name": c.name,
                    "source": src.path.name,
                    "sha256": src.digest,
                    **src.settings(),
                    **({"match": src.lineage} if src.lineage else {}),
                    **({"observables": provenance(src)} if src.formulas else {}),
                    "x": c.x,
                    "y": c.y,
                    "group": c.group,
                    "group_value": c.value,
                    "sort_within_runs": c.sort,
                    "source_fields": file,
                    "color": c.color,
                    "marker": c.marker,
                    "style": c.line,
                    "selected": len(t.rows),
                    "drawn": len(t.order),
                    "filters": [asdict(a) for a in c.study.cuts],
                    "mw_axes": units(c),
                }
                recipe["series"].append(rec)
                with (out / file).open("w", encoding="utf8", newline="") as part:
                    cells = csv.writer(part)
                    cells.writerow(src.raw.columns)
                    xidx = src.raw.columns.index(c.x)
                    yidx = src.raw.columns.index(c.y)
                    for j, r in enumerate(t.rows):
                        row = src.raw.row(int(r))
                        cells.writerow(row)
                        writer.writerow(
                            [
                                i,
                                c.name,
                                src.path.name,
                                r + 1,
                                row[xidx],
                                row[yidx],
                                indices[j] or "",
                                t.segment[j] or "",
                                t.reason[j] or "drawn",
                                repr(float(t.ratios[j]))
                                if np.isfinite(t.ratios[j])
                                else "",
                                t.status[j],
                                repr(float(err.lo[j]))
                                if err is not None and err.status[j] == "ok"
                                else "",
                                repr(float(err.hi[j]))
                                if err is not None and err.status[j] == "ok"
                                else "",
                                err.status[j] if err is not None else "disabled",
                            ]
                        )
        fig, ax, ratio = paper_figure(b, traces)
        recipe["axes_limits"] = [list(ax.get_xlim()), list(ax.get_ylim())]
        if ratio is not None:
            recipe["ratio_limits"] = list(ratio.get_ylim())
        with rc_context(
            {
                "savefig.bbox": None,
                "savefig.facecolor": "white",
                "savefig.transparent": False,
                "pdf.fonttype": 42,
            }
        ):
            for ext in ("svg", "pdf", "png"):
                fig.savefig(
                    out / ("figure." + ext),
                    format=ext,
                    dpi=b.paper.dpi,
                    bbox_inches=None,
                )
        fig.clear()
        (out / "comparison.json").write_text(
            json.dumps(recipe, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            encoding="utf8",
        )
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out
