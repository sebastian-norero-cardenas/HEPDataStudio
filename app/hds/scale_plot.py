# SPDX-License-Identifier: GPL-3.0-only
"""Two linked panels and a scale grid. All values are from the same spectrum."""

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import MaxNLocator

from .scales import GRID, pair

LABELS = {
    "max_abs_eta": "Largest |η| of the two partons",
    "leading_pt_GeV": "Highest final-state pT  [GeV]",
    "mass_GeV": "Invariant mass  [GeV]",
    "delta_eta": "Parton separation  |Δη|",
    "HT_GeV": "Scalar sum of final-state pT  [GeV]",
}
ORDER = [0.5, 1.0, 2.0]


def draw(fig, r, focus=0, grid=False, light=False, paper=False):
    fig.clear()
    bg, fg, sub, line, mint, purple, amber, rose = (
        (
            "#ffffff",
            "#182846",
            "#435574",
            "#d8e1ed",
            "#007b70",
            "#7056bd",
            "#bf5808",
            "#bc426a",
        )
        if light or paper
        else (
            "#111520",
            "#edf3ff",
            "#a6b4d0",
            "#283347",
            "#57e3ca",
            "#b099ff",
            "#ffca7a",
            "#fa8ca6",
        )
    )
    fig.set_facecolor(bg)
    compact = not paper and (fig.get_figwidth() < 6.7 or fig.get_figheight() < 3.7)
    size = 8 if compact else 10
    c = r.cfg
    if paper:
        cut = f"{c.cut} > {c.threshold:g}" if c.cut else "inclusive"
        fig.suptitle(
            f"{r.s.name}    /    {c.points}-point scale envelope",
            color=fg,
            y=0.985,
            fontsize=14,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.92,
            f"{cut}   ·   {r.count:,} events   ·   {r.s.mode}   /   divisor {r.div:,}",
            ha="center",
            color=sub,
            fontsize=9,
            parse_math=False,
        )
    if grid:
        ax = fig.add_axes([0.117, 0.16, 0.85, 0.69 if paper else 0.76])
        ax.axis("off")
        ax.set_xlim(-0.5, 2.5)
        ax.set_ylim(-0.5, 2.5)
        mag = max(abs(r.tot - r.tot[0]).max(), 1e-30)
        for i, f in enumerate(ORDER):
            ax.text(
                i, -0.63, f"{f:g}", ha="center", va="center", fontsize=size, color=sub
            )
            ax.text(
                -0.62, i, f"{f:g}", ha="center", va="center", fontsize=size, color=sub
            )
        ax.text(1, -0.88, "μF / μF₀", ha="center", fontsize=size, color=fg)
        ax.text(
            -0.82,
            1,
            "μR / μR₀",
            ha="center",
            rotation=90,
            va="center",
            fontsize=size,
            color=fg,
        )
        for k in GRID:
            rr, ff = k
            x, y = ORDER.index(ff), ORDER.index(rr)
            active = k in r.grid
            if active:
                j = r.grid.index(k)
                shift = r.tot[j] - r.tot[0]
                col = (mint if shift > 0 else rose) if j else purple
                opacity = 0.12 + 0.34 * abs(shift) / mag
                top = ("ID " + r.ids[j]) if j else "Nominal"
                value = f"{r.tot[j] / r.factor:.6g}"
                diff = f"{shift / r.tot[0]:+.1%}" if r.tot[0] else "—"
            else:
                col = line
                opacity = 0.36
                top = "Excluded" if k in r.s.ids else "Unavailable"
                value = "—"
                diff = ""
            ax.add_patch(
                Rectangle((x - 0.475, y - 0.467), 0.95, 0.934, fc=col, alpha=opacity)
            )
            if active and (j == focus or not focus and not j):
                ax.add_patch(
                    Rectangle(
                        (x - 0.475, y - 0.467), 0.95, 0.934, fc="none", ec=col, lw=1.5
                    )
                )
            for off, txt, pt, color in [
                (0.23, top, size - 1, sub),
                (0, value, size + 2, fg),
                (-0.26, diff, size, fg),
            ]:
                ax.text(
                    x,
                    y + off,
                    txt[:18],
                    ha="center",
                    va="center",
                    color=color,
                    fontsize=pt,
                    parse_math=False,
                )
        ax.text(
            1,
            2.56,
            "Integrated yield   /   " + r.display,
            ha="center",
            va="bottom",
            color=fg,
            fontsize=size,
        )
        return ax, None
    fig.subplots_adjust(
        left=0.176 if compact else 0.122,
        right=0.972,
        bottom=0.23 if compact else 0.147,
        top=0.805 if paper else (0.826 if compact else 0.87),
        hspace=0.15,
    )
    top, ratio = fig.subplots(
        2, 1, sharex=True, gridspec_kw={"height_ratios": [2.25, 1]}
    )
    for ax in (top, ratio):
        ax.set_facecolor(bg)
        ax.spines[:].set_visible(False)
        ax.grid(axis="y", color=line, linewidth=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(colors=sub, labelsize=size, length=0, pad=4)
        ax.yaxis.offsetText.set_color(sub)
        ax.xaxis.offsetText.set_color(sub)
        ax.yaxis.set_major_locator(
            MaxNLocator(3 if compact else (4 if ax == ratio else 5))
        )
    top.tick_params(labelbottom=False)
    ratio.xaxis.set_major_locator(MaxNLocator(5 if compact else 8))
    top.set_ylabel(r.display + " / bin", color=fg, fontsize=size)
    ratio.set_ylabel("Ratio", color=fg, fontsize=size)
    field = LABELS.get(c.observable, c.observable)
    if r.s.kind == "csv" and c.observable != "mass_GeV":
        field = c.observable
    ratio.set_xlabel(field[:54], color=fg, fontsize=size, parse_math=False)
    e = r.edges
    if c.bins <= (5 if compact else 8):
        ratio.set_xticks(e)
    centers = e[:-1] + np.diff(e) / 2

    def stairs(ax, a, b, color, label=None):
        ax.stairs(a, e, baseline=b, fill=True, color=color, alpha=0.29, label=label)
        for v in (a, b):
            ax.stairs(v, e, baseline=None, color=color, lw=0.9)

    y = r.y[:, 1:-1] / r.factor
    stairs(top, y.max(axis=0), y.min(axis=0), purple, f"{c.points} scales")
    top.stairs(y[0], e, baseline=None, color=mint, lw=1.85, label="Nominal", zorder=5)
    top.errorbar(
        centers,
        y[0],
        yerr=r.stat[1:-1] / r.factor,
        fmt="none",
        ecolor=fg,
        capsize=2,
        lw=0.95,
        label="MC ±1σ",
        zorder=6,
    )
    top.axhline(0, color=sub, alpha=0.48, linewidth=0.7)
    top.use_sticky_edges = False
    top.margins(y=0.085)
    ratios = r.ratios[:, 1:-1]
    ratio.axhline(1, color=mint, lw=1.0, ls="--")
    for i, valid in enumerate(np.isfinite(ratios[0])):
        if not valid:
            ratio.axvspan(
                e[i], e[i + 1], facecolor=line, hatch="///", edgecolor=sub, alpha=0.36
            )
    if np.any(np.isfinite(ratios[0])):
        stairs(ratio, ratios.max(axis=0), ratios.min(axis=0), purple)
    else:
        ratio.text(
            0.5,
            0.5,
            "Zero nominal · ratio undefined",
            transform=ratio.transAxes,
            ha="center",
            color=fg,
            fontsize=size,
        )
    for j in range(1, len(r.grid)):
        if focus and j != focus:
            continue
        col = amber if focus else purple
        kw = {
            "color": col,
            "lw": 1.6 if focus else 0.7,
            "alpha": 1 if focus else 0.52,
            "baseline": None,
        }
        desc = ("ID " + r.ids[j][:10]) if focus else ("Variations" if j == 1 else None)
        top.stairs(y[j], e, **kw, label=desc)
        ratio.stairs(ratios[j], e, **kw)
    ratio.use_sticky_edges = False
    ratio.margins(y=0.12)
    ratio.set_xlim(e[0], e[-1])
    top.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.008),
        fontsize=size - 1 if compact else size,
        ncols=4,
        columnspacing=1.2,
        handlelength=1.45,
        frameon=False,
        labelcolor=fg,
    )
    if paper and focus:
        fig.text(
            0.96,
            0.02,
            "μR × μF   " + pair(r.grid[focus]),
            ha="right",
            color=fg,
            fontsize=9,
        )
    return top, ratio


def save(path, r, focus, grid):
    fig = Figure(figsize=(9.6, 6.55))
    draw(fig, r, focus, grid, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.18)
