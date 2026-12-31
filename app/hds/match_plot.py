# SPDX-License-Identifier: GPL-3.0-only
"""Shared axes and row order for the live comparison and scientific export."""

import numpy as np
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .observable_plot import fmt

MINT = "#4be4c7"
VIOLET = "#b8a7ff"
GOLD = "#ffc277"


def render(fig, m, paper=False):
    fig.clear()
    bg, fg, sub, grid, a, b, r = (
        ("#ffffff", "#142237", "#42516d", "#dbe3ed", "#7650c2", "#007f73", "#bd6013")
        if paper
        else ("#111520", "#f0f3fc", "#a1aec7", "#283143", VIOLET, MINT, GOLD)
    )
    fig.set_facecolor(bg)
    spec = m.spec
    if m.conflicts or not m.show.any():
        msg = (
            f"{len(m.conflicts):,} conflicting keys   /   Review the key fields, subset or cardinality"
            if m.conflicts
            else "Choose two numeric fields to compare"
            if not m.compare
            else "No comparable pairs on these axes"
        )
        fig.text(0.5, 0.5, msg, ha="center", va="center", fontsize=10, color=sub, parse_math=False)
        return None
    width, height = fig.get_size_inches() * fig.dpi
    tiny = height < 195 and not paper
    bottom = 0.135 if paper else min(0.24, 24 / max(height, 1))
    left = 0.13 if paper else min(0.2, 86 / max(width, 1))
    right = 0.965
    top = 0.805 if paper else 0.947
    extent = top - bottom
    main = fig.add_axes([left, bottom + 0.36 * extent, right - left, 0.64 * extent])
    rat = fig.add_axes([left, bottom, right - left, 0.267 * extent], sharex=main)
    sel = np.flatnonzero(m.show)
    ri = sel[np.isfinite(m.ratio[sel])]
    x = m.x[sel]
    ya = m.left[sel]
    yb = m.right[sel]
    if spec.log:
        ya = np.log10(ya)
        yb = np.log10(yb)
    # These guards concern axis resolution, never the matching of identifiers.
    for vals in (x, np.r_[ya, yb], m.ratio[ri]):
        nz = np.abs(vals[vals != 0])
        if nz.size and (
            nz.max() > 1e285
            or nz.max() < 1e-280
            or (np.ptp(vals) and np.ptp(vals) < 1e-13 * nz.max())
        ):
            fig.clear()
            fig.text(
                0.5,
                0.5,
                "Rescale these values before plotting",
                color=sub,
                ha="center",
                fontsize=10,
            )
            return None
    for ax in (main, rat):
        ax.set_facecolor(bg)
        ax.tick_params(colors=sub, length=0, pad=5, labelsize=8 if tiny else 9)
        ax.set_axisbelow(True)
        ax.grid(True, color=grid, linewidth=0.7)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt(v)))
        ax.margins(x=0.04, y=0.14)
    main.tick_params(labelbottom=False)
    main.yaxis.set_major_locator(MaxNLocator(nbins=3 if tiny else 5, integer=spec.log))
    if spec.log:
        main.yaxis.set_major_formatter(
            FuncFormatter(lambda v, _: f"1e{v:g}" if v == int(v) else f"10^{v:.3g}")
        )
    rat.yaxis.set_major_locator(MaxNLocator(nbins=2 if tiny else 3))
    rat.xaxis.set_major_locator(MaxNLocator(nbins=7, integer=spec.x is None))
    rat.xaxis.set_major_formatter(FuncFormatter(lambda x, _: fmt(x)))
    main.set_ylabel("A, B" + ("   ·   log" if spec.log else ""), fontsize=9, color=sub, labelpad=8)
    rat.set_ylabel("B / A", fontsize=9, color=r, labelpad=10)
    size = (39 if not tiny else 20) if len(sel) < 300 else 13 if len(sel) < 2500 else 3
    dense = len(sel) > 2500
    main.vlines(x, ya, yb, colors=a, linewidths=0.95, alpha=0.45, rasterized=dense)
    am = main.scatter(
        x, ya, s=1.32 * size, edgecolors=a, facecolors="none", lw=1.1, zorder=3, rasterized=dense
    )
    bm = main.scatter(
        x,
        yb,
        s=0.81 * size,
        c=b,
        edgecolors=bg,
        lw=0.6 if size > 14 else 0,
        zorder=4,
        rasterized=dense,
    )
    am.set_gid("hds-match-a")
    bm.set_gid("hds-match-b")
    if len(ri):
        if m.ratio[ri].min() <= 1 <= m.ratio[ri].max():
            rat.axhline(1, color=r, alpha=0.5, ls=(0, (4, 4)), lw=0.9)
        rm = rat.scatter(
            m.x[ri], m.ratio[ri], s=0.58 * size, c=r, lw=0, rasterized=len(ri) > 2500, zorder=3
        )
        rm.set_gid("hds-match-ratio")
    else:
        rat.set_yticks([])
        rat.text(
            0.5,
            0.5,
            "Ratio unavailable",
            color=sub,
            transform=rat.transAxes,
            ha="center",
            va="center",
        )
    if paper:

        def title(x, y, text, c, fs, bold=False):
            fig.text(
                x,
                y,
                text[:82],
                color=c,
                fontsize=fs,
                weight="bold" if bold else "normal",
                parse_math=False,
            )

        title(
            0.057,
            0.93,
            "Matched values   /   " + (spec.value if spec.where else spec.rule),
            fg,
            14,
            True,
        )
        title(
            0.057,
            0.879,
            f"{len(m.pairs):,} pairs     ·     {len(sel):,} plotted     ·     {len(ri):,} ratios     ·     {len(m.output):,} output rows",
            sub,
            9,
        )
        title(0.057, 0.839, ("A    " + spec.left)[:42], a, 10, True)
        title(0.52, 0.839, ("B    " + spec.right)[:42], b, 10, True)
        rat.set_xlabel(
            (spec.x or "Source row") + "   ·   A",
            color=fg,
            fontsize=10,
            labelpad=9,
            parse_math=False,
        )
    return main, rat, sel, ri, ya, yb
