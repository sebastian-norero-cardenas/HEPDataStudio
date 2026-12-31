# SPDX-License-Identifier: GPL-3.0-only
"""One histogram renderer for the Qt canvas and publication files."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import MaxNLocator
from matplotlib.patches import Patch

from .style import CARD

SCALE = LinearSegmentedColormap.from_list(
    "aqua", ["#b184fb", "#998bff", "#779cff", "#51c4f7", "#48e5cf", "#a6efaf"]
)
PRINT = LinearSegmentedColormap.from_list(
    "inks", ["#653bb6", "#415bbc", "#1679ba", "#068788", "#19856b"]
)


def heading(s):
    key = s.hist.field
    if s.src.example and s.src.path.name == "CW_pares.csv":
        if key == "mass_GeV":
            return "Dimuon mass spectrum"
        if key == "recoil_GeV":
            return "Dimuon recoil spectrum"
    return s.label(key)


def render(fig, s, d, paper=False, *, excluded=None):
    fig.clear()
    bg, fg, ticks, grid = (
        ("#ffffff", "#191e30", "#39445b", "#e0e6f0")
        if paper
        else (CARD, "#d3dbf0", "#a1aec9", "#292e41")
    )
    fig.set_facecolor(bg)
    ax = fig.add_subplot(111, facecolor=bg)
    rejected = int(excluded.sum()) if excluded is not None and not paper else 0
    if not d.n and not rejected:
        ax.set_axis_off()
        ax.text(
            0.5,
            0.5,
            "No entries in range\nCheck the bin edges and selection.",
            ha="center",
            va="center",
            linespacing=1.6,
            transform=ax.transAxes,
            color=ticks,
        )
        return ax, []
    spec = d.spec
    edges = np.array(spec.edges)
    h = d.heights
    n = len(h)
    ax.set_axisbelow(True)
    if spec.grid:
        ax.grid(axis="y", linewidth=0.65, color=grid)
    for side, spine in ax.spines.items():
        spine.set_color(grid)
        if side in ("right", "top"):
            spine.set_visible(False)
    # In Counts the full height gives the original sample. Relative scales
    # compare two shapes, each normalized by its own in-range total.
    heights = h
    if rejected:
        if spec.mode == "Counts":
            reference = h + excluded
        else:
            reference = excluded / rejected
            if spec.mode == "Density":
                reference = reference / np.diff(edges)
        heights = np.concatenate([h, reference])
    peak = float(heights.max())
    if spec.log_y:
        bottom = float(heights[heights > 0].min()) * 0.55
        ax.set_yscale("log")
        ax.set_ylim(bottom, peak * 1.6)
    else:
        bottom = 0.0
        ax.set_ylim(0, peak * 1.12)
        ax.yaxis.set_major_locator(
            MaxNLocator(nbins=6, integer=spec.mode == "Counts", steps=[1, 2, 2.5, 5, 10])
        )
    ax.set_xlim(edges[0], edges[-1])
    ax.xaxis.set_major_locator(MaxNLocator(nbins=10, steps=[1, 2, 2.5, 5, 10]))
    colors = (PRINT if paper else SCALE)(np.linspace(0.04, 0.96, n))
    if rejected:
        gray = "#9099aa"
        alpha = 0.80 if s.excluded_style == "Gray" else 0.30
        base = np.maximum(h, bottom) if spec.mode == "Counts" else np.full(n, bottom)
        mask = excluded > 0
        context = ax.bar(
            edges[:-1][mask], reference[mask] - base[mask],
            width=np.diff(edges)[mask], align="edge", bottom=base[mask],
            facecolor=gray, edgecolor=bg, alpha=alpha, linewidth=0.45 if n < 180 else 0,
            zorder=2.5,
        )
        for i, rect in zip(np.flatnonzero(mask), context, strict=True):
            rect.set_gid(f"hds-excluded-{i + 1}")
        if spec.mode != "Counts":
            # Keep overlapping reference bins legible even behind taller selected bars.
            ax.stairs(np.maximum(reference, bottom), edges, baseline=None,
                      color=gray, lw=1.35, alpha=min(1, alpha + 0.25), zorder=3.5,
                      gid="hds-excluded-profile")
        legend = ax.legend(
            handles=[
                Patch(facecolor=colors[0], label=f"Selected   {d.n:,}"),
                Patch(facecolor=gray, alpha=alpha, label=f"Excluded   {rejected:,}"),
            ],
            title="In range" if spec.mode == "Counts" else "Normalized separately",
            title_fontsize=9, fontsize=9, loc="best", labelcolor=fg,
            facecolor=bg, edgecolor=grid, handlelength=1, borderpad=0.85, labelspacing=0.7,
        )
        legend.get_title().set_color(ticks)
    drawn = np.maximum(h - bottom, 0)
    # The baseline on log Y is a view limit. Zero bins have no marker.
    bars = ax.bar(
        edges[:-1],
        drawn,
        width=np.diff(edges),
        align="edge",
        bottom=bottom,
        color=colors,
        edgecolor=bg,
        linewidth=0.45 if n < 180 else 0,
        alpha=0.91,
        zorder=3,
    )
    for j, rect in enumerate(bars):
        rect.set_gid(f"hds-bin-{j + 1}")
        if h[j] == 0:
            rect.set_visible(False)
    ax.tick_params(colors=ticks, labelsize=9, length=0, pad=8)
    ax.tick_params(colors=ticks, which="minor", length=2)
    key = spec.field
    ytitle = {"Counts": "Entries", "Fraction": "Fraction of entries", "Density": "Probability density"}[
        spec.mode
    ]
    if spec.mode == "Density" and s.src.example:
        if key.endswith("_GeV"):
            ytitle += "  [1/GeV]"
        if key == "qT_MeV":
            ytitle += "  [c/MeV]"
    ax.set_ylabel(ytitle, color=fg, labelpad=10, fontsize=10, parse_math=False)
    label = s.label(key)
    if s.src.example and key == "recoil_GeV":
        label = r"Dimuon $p_T$  [GeV]"
    ax.set_xlabel(label, color=fg, labelpad=8, fontsize=10, parse_math=bool(s.src.example))
    return ax, bars
