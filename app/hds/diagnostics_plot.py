# SPDX-License-Identifier: GPL-3.0-only
"""Linked figures for cut ranking, overlaps, failure accounting and spectra."""

from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import MaxNLocator

from .cutflow import NAMES
from .diagnostics import MATRICES, METRICS


@dataclass(frozen=True)
class View:
    mode: int = 0
    i: int = 0
    j: int = 0
    metric: int = 0
    matrix: int = 0
    weighted: bool = False


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    bg, fg, sub, grid, teal, iris, gold, rose = (
        (
            "#ffffff",
            "#192340",
            "#435778",
            "#dfe6ee",
            "#08756a",
            "#7051b4",
            "#aa580b",
            "#be395d",
        )
        if light or paper
        else (
            "#111520",
            "#f2f5ff",
            "#adbbd0",
            "#29354a",
            "#50dfc6",
            "#b8a1ff",
            "#ffbf75",
            "#ff86a8",
        )
    )
    fig.set_facecolor(bg)
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    ax.spines[:].set_visible(False)
    compact = not paper and (fig.get_figwidth() < 7.3 or fig.get_figheight() < 3.65)
    size = 8 if compact else 10
    ax.tick_params(colors=sub, length=0, labelsize=size, pad=6)
    ax.xaxis.offsetText.set_color(sub)
    ax.yaxis.offsetText.set_color(sub)
    ax.set_axisbelow(True)
    if paper:
        title = [
            "N−1   /   " + METRICS[v.metric],
            "Rejection by cut",
            MATRICES[v.matrix],
            "N−1   /   " + d.tags[v.i] + "   " + d.cuts[v.i].label(),
        ][v.mode]
        fig.suptitle(title[:88], fontsize=15, color=fg, y=0.988, parse_math=False)
        fig.text(
            0.5,
            0.925,
            f"{d.s.name[:42]}    ·    Strategy {d.side}    ·    {d.size:,} events    ·    {d.kept:,} selected",
            ha="center",
            fontsize=10,
            color=sub,
            parse_math=False,
        )
    if v.mode < 2:
        order = d.order(v.metric) if v.mode == 0 else list(range(d.n))
        page = d.n if paper else max(3, int(fig.get_figheight() * 1.85))
        start = order.index(v.i) // page * page
        order = order[start : start + page]
        fig.subplots_adjust(
            left=0.357 if compact else 0.289,
            right=0.973,
            top=(0.80 if paper else 0.827 if compact else 0.853),
            bottom=0.215 if compact else 0.15,
        )
        ax.set_ylim(len(order) - 0.5, -0.5)
        ax.set_yticks([])
        ax.grid(axis="x", color=grid)
        ax.xaxis.set_major_locator(
            MaxNLocator(4 if compact else 6, integer=v.mode == 1 or v.metric != 1)
        )
        trans = ax.get_yaxis_transform()
        for j, i in enumerate(order):
            if i == v.i and not paper:
                ax.axhspan(j - 0.44, j + 0.44, color=teal, alpha=0.07, lw=0)
            name = d.cuts[i].label()
            lim = 16 if compact else 30
            if len(name) > lim:
                name = name[: lim - 1] + "…"
            shade = teal if i == v.i else sub
            ax.text(
                -0.95 * fig.subplotpars.left / (1 - fig.subplotpars.left),
                j,
                d.tags[i],
                transform=trans,
                color=shade,
                weight="bold",
                va="center",
                fontsize=size,
            )
            ax.text(
                -0.029,
                j,
                name,
                transform=trans,
                ha="right",
                va="center",
                color=fg if i == v.i else sub,
                fontsize=size,
                parse_math=False,
            )
            if j:
                ax.axhline(j - 0.5, color=grid, lw=0.65)
        y = np.arange(len(order))
        if v.mode == 0:
            vals = [d.exclusive, d.gain.central / d.r.factor, d.first, d.total][
                v.metric
            ][order]
            err = (
                d.gain.stat[order] / d.r.factor
                if v.metric == 1
                else np.zeros_like(vals)
            )
            base = d.kept if v.metric == 0 else 0
            if base:
                ax.barh(
                    y,
                    [base] * len(y),
                    height=0.41,
                    color=iris,
                    alpha=0.87,
                    label="Full selection",
                )
            colors = [rose if v < 0 else teal for v in vals]
            ax.barh(
                y,
                vals,
                left=base,
                color=colors,
                height=0.41,
                alpha=0.9,
                label=(
                    "Recovered"
                    if not v.metric
                    else "Yield ± MC"
                    if v.metric == 1
                    else METRICS[v.metric]
                ),
            )
            if v.metric == 1:
                ax.errorbar(vals, y, xerr=err, fmt="none", ecolor=fg, lw=1.2, capsize=4)
            hi = max(0, float(max(base + vals + err)))
            lo = min(0, float(min(vals - err)))
            span = (hi - lo) or 1.0
            ax.set_xlim(
                lo - (span * 0.28 if lo < 0 else 0),
                hi + span * (0.49 if compact else 0.31),
            )
            for y0, val, e in zip(y, vals, err, strict=True):
                x = base + val + (e + 0.025 * span) * (1 if val >= 0 else -1)
                t = (
                    (f"+{val:,}  →  {base + val:,}" if not compact else f"+{val:,}")
                    if not v.metric
                    else f"{val:+.4g}"
                    if v.metric == 1
                    else f"{val:,}"
                )
                ax.text(
                    x,
                    y0,
                    t,
                    va="center",
                    ha="left" if val >= 0 else "right",
                    fontsize=size,
                    color=fg,
                )
            xlabel = [
                "Events without each cut",
                f"Signed change in yield  [{d.r.display}]",
                "First rejection in this order",
                "Events failing the condition",
            ][v.metric]
        else:
            for j, (key, x, col) in enumerate(
                [
                    ("All", d.total, iris),
                    ("First", d.first, gold),
                    ("Only", d.exclusive, teal),
                ]
            ):
                vals = x[order]
                ax.barh(
                    y + (j - 1) * 0.211,
                    vals,
                    height=0.168,
                    label=key,
                    color=col,
                    alpha=0.9,
                )
                if len(order) <= 5:
                    for row, val in enumerate(vals):
                        ax.annotate(
                            f"{val:,}",
                            (val, row + (j - 1) * 0.211),
                            xytext=(5, 0),
                            textcoords="offset points",
                            color=col,
                            va="center",
                            fontsize=size - 1,
                        )
            ax.set_xlim(0, max(d.total.max(), 1) * (1.27 if compact else 1.16))
            xlabel = "Rejected events"
        if d.n > page:
            xlabel += f"   ·   {start + 1}–{start + len(order)} of {d.n}"
        ax.set_xlabel(xlabel, color=fg, fontsize=size, labelpad=9)
    elif v.mode == 2:
        fig.subplots_adjust(
            left=0.113,
            right=0.94,
            bottom=0.155 if compact else 0.105,
            top=0.83 if paper else 0.945,
        )
        correlation = v.matrix == 0
        a = d.matrices[v.matrix].astype(float)
        if v.matrix == 2:
            np.fill_diagonal(a, np.nan)
        cmap = LinearSegmentedColormap.from_list(
            "failure", ([iris, grid, teal] if correlation else [grid, teal])
        )
        cmap.set_bad(bg)
        im = ax.imshow(
            a,
            vmin=-1 if correlation else 0,
            vmax=1
            if correlation
            else max(1, np.nanmax(a) if np.isfinite(a).any() else 1),
            cmap=cmap,
            interpolation="nearest",
        )
        tick = max(4, min(size, int(290 / d.n)))
        ax.set_xticks(range(d.n), d.tags, fontsize=tick, rotation=90 if d.n > 12 else 0)
        ax.set_yticks(range(d.n), d.tags, fontsize=tick)
        if d.n <= (6 if compact else 12):
            for (i, j), x in np.ndenumerate(a):
                label = (
                    "—"
                    if not np.isfinite(x)
                    else f"{x:.2f}"
                    if correlation
                    else f"{int(x):,}"
                )
                color = bg if abs(x) / im.norm.vmax > 0.61 else fg
                ax.text(
                    j,
                    i,
                    label,
                    ha="center",
                    va="center",
                    fontsize=min(size + 1, 74 / d.n),
                    color=color,
                )
        if not paper:
            ax.add_patch(
                Rectangle(
                    (v.j - 0.475, v.i - 0.475),
                    0.95,
                    0.95,
                    fill=False,
                    edgecolor=gold,
                    lw=2,
                )
            )
        cb = fig.colorbar(im, ax=ax, pad=0.05, fraction=0.05, shrink=0.95)
        cb.outline.set_visible(False)
        cb.ax.tick_params(colors=sub, length=0, labelsize=size)
        cb.set_label(MATRICES[v.matrix], color=fg, size=size)
        return ax, []
    else:
        fig.subplots_adjust(
            left=0.15 if compact else 0.116,
            right=0.965,
            bottom=0.217 if compact else 0.158,
            top=0.797 if paper else 0.81 if compact else 0.858,
        )
        i = v.i
        c = d.cuts[i]
        edges, hist = d.histogram(i)
        ax.grid(axis="y", color=grid)
        for idx, col, name in [
            (0, teal, "N−1"),
            (1, iris, "Selected"),
            (2, gold, "Recovered"),
        ]:
            n, w, mc = hist[idx]
            val = w / d.r.factor if v.weighted else n
            ax.stairs(
                val, edges, color=col, lw=1.75, label=name, fill=False, baseline=None
            )
            if idx == 2:
                ax.stairs(val, edges, color=col, fill=True, alpha=0.19)
            if v.weighted and not idx:
                ax.errorbar(
                    (edges[:-1] + edges[1:]) * 0.5,
                    val,
                    yerr=mc / d.r.factor,
                    fmt="none",
                    ecolor=teal,
                    alpha=0.85,
                    lw=1,
                )
        if edges[0] <= c.value <= edges[-1]:
            ax.axvline(c.value, color=rose, ls="--", lw=1.4)
        ax.set_xlim(edges[0], edges[-1])
        ax.axhline(0, color=sub, lw=0.7)
        ax.set_xlabel(
            NAMES.get(c.field, c.field)[:38]
            + ("  [GeV]" if c.field.endswith("_GeV") else ""),
            color=fg,
            fontsize=size,
            labelpad=7,
            parse_math=False,
        )
        ax.set_ylabel(
            f"Yield / bin  [{d.r.display}]" if v.weighted else "Events / bin",
            color=fg,
            fontsize=size,
            labelpad=7,
        )
        ax.yaxis.set_major_locator(MaxNLocator(5, integer=not v.weighted))
        order = []
    ax.legend(
        loc="lower left",
        bbox_to_anchor=(0, 1.025),
        borderaxespad=0,
        ncols=3,
        frameon=False,
        labelcolor=fg,
        fontsize=size - 1 if compact else size,
        handlelength=1.35,
        columnspacing=1.0,
    )
    return ax, order


def save(path, d, v):
    side = (
        max(7, 0.59 * d.n)
        if v.mode == 2
        else 6.5
        if v.mode == 3
        else max(6.5, d.n * 1.02)
    )
    fig = Figure(figsize=(max(10.5, side) if v.mode == 2 else 10.5, side))
    draw(fig, d, v, paper=True)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.18, dpi=180)
