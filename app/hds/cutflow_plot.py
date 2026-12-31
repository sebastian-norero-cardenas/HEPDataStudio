# SPDX-License-Identifier: GPL-3.0-only
"""Comparison plots for ordered selections. Curves use stage number, not cut identity."""

import math
from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

METRICS = ("Yield", "Step efficiency", "Cumulative efficiency")


@dataclass(frozen=True)
class View:
    trend: bool = False
    metric: int = 2
    mc: bool = True
    pdf: bool = True
    scale: bool = True


def draw(fig, r, v, light=False, paper=False, selected=None):
    fig.clear()
    bg, fg, sub, grid, teal, iris, gold = (
        ("#ffffff", "#16273c", "#4f6281", "#dfe6ee", "#007668", "#7151bd", "#a14b00")
        if light or paper
        else (
            "#111520",
            "#f0f4ff",
            "#adbbd0",
            "#273347",
            "#50e3c5",
            "#b8a2ff",
            "#ffc679",
        )
    )
    compact = not paper and (fig.get_figwidth() < 7.2 or fig.get_figheight() < 3.5)
    size = 8 if compact else 10
    colors = (teal, iris)
    fig.set_facecolor(bg)
    n = max(map(len, r.cfg.chains)) + 1
    if paper:
        title = METRICS[v.metric] if v.trend else "Event survival"
        fig.suptitle(
            f"{title}   /   {r.s.name[:46]}",
            color=fg,
            fontsize=14,
            y=0.986,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.925,
            f"{len(r.s.keys):,} events    ·    {r.shared:,} final events in common    ·    {r.only[0]:,} only A    ·    {r.only[1]:,} only B",
            ha="center",
            color=sub,
            fontsize=9,
        )
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.tick_params(colors=sub, length=0, labelsize=size, pad=5)
    ax.yaxis.offsetText.set_color(sub)
    ax.xaxis.offsetText.set_color(sub)
    if not v.trend:
        pagesize = 16 if paper else max(4, min(12, int(fig.get_figheight() * 1.9)))
        if paper:
            pagesize = n
        sel = selected[1] if selected else 0
        a = sel // pagesize * pagesize
        b = min(n, a + pagesize)
        ax.set_ylim(b - 0.5, a - 0.5)
        ax.set_yticks([])
        fig.subplots_adjust(
            left=0.39 if compact else 0.317,
            right=0.966,
            top=0.858 if paper else 0.962,
            bottom=0.202 if compact else 0.144,
        )
        ax.set_xlim(0, len(r.s.keys) * (1.28 if compact else 1.18))
        ax.grid(axis="x", color=grid, linewidth=0.8)
        ax.xaxis.set_major_locator(MaxNLocator(4 if compact else 7, integer=True))
        xlabel = "Surviving events" + (
            f"   /   stages {a}–{b - 1}" if b - a < n else ""
        )
        ax.set_xlabel(xlabel, color=fg, fontsize=size, labelpad=8)
        trans = ax.get_yaxis_transform()
        for i in range(a, b):
            if i > a:
                ax.axhline(i - 0.5, color=grid, lw=0.8)
        for j, (k, i) in enumerate(r.stages):
            if not a <= i < b:
                continue
            y = i - 0.194 + 0.388 * k
            color = colors[k]
            sel = selected == (k, i)
            label = r.names[j]
            cap = 18 if compact else 25
            if len(label) > cap:
                label = label[: cap - 1] + "…"
            if sel:
                ax.axhspan(y - 0.185, y + 0.185, color=color, alpha=0.08, zorder=0)
            ax.text(
                -0.602 if compact else -0.425,
                y,
                r.tags[j],
                color=color,
                va="center",
                fontsize=size - 1,
                weight="bold",
                transform=trans,
            )
            ax.text(
                -0.035,
                y,
                label,
                ha="right",
                va="center",
                color=fg if sel else sub,
                fontsize=size - 1 if compact else size,
                transform=trans,
                parse_math=False,
            )
            ax.barh(
                y,
                r.count[j],
                height=0.247,
                color=color,
                alpha=0.99 if sel else 0.84,
                edgecolor="none",
            )
            ax.annotate(
                f"{r.count[j]:,}",
                (r.count[j], y),
                xytext=(6, 0),
                textcoords="offset points",
                va="center",
                color=fg if sel else color,
                fontsize=size,
                weight="bold",
            )
        return ax

    fig.subplots_adjust(
        left=0.16 if compact else 0.124,
        right=0.965,
        top=0.79 if paper else 0.82 if compact else 0.852,
        bottom=0.207 if compact else 0.15,
    )
    ax.set_xlim(-0.18, max(n - 1, 0) + 0.18)
    step = max(1, math.ceil((n - 1) / (6 if compact else 12)))
    ticks = sorted({*range(0, n, step), n - 1})
    ax.set_xticks(ticks, ["Start" if not i else str(i) for i in ticks])
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.grid(axis="y", color=grid, lw=0.75)
    ax.set_xlabel("Stage in each strategy", color=fg, fontsize=size, labelpad=8)
    unit = "%" if v.metric else r.display
    ax.set_ylabel(f"{METRICS[v.metric]}  [{unit}]", color=fg, fontsize=size)
    s = r.series[v.metric]
    f = 100 if v.metric else 1 / r.factor
    for k, chain in enumerate(r.cfg.chains):
        col = colors[k]
        js = slice(0, r.ends[0] + 1) if not k else slice(r.ends[0] + 1, None)
        x = np.arange(len(chain) + 1)
        y = s.central[js] * f
        if v.scale and r.s.scales:
            low, high = s.low[js] * f, s.high[js] * f
            ax.fill_between(x, low, high, color=col, alpha=0.13, lw=0)
            for curve in [low, high]:
                ax.plot(x, curve, ls=":", color=col, alpha=0.84, lw=1)
        if v.pdf and r.s.members:
            lo, hi = s.bounds()
            ax.fill_between(x, lo[js] * f, hi[js] * f, color=col, alpha=0.35, lw=0)
        if v.mc and np.isfinite(y).any():
            ax.errorbar(
                x,
                y,
                yerr=s.stat[js] * f,
                color=col,
                fmt="none",
                capsize=4 if not k else 2,
                lw=1.3,
            )
        ax.plot(
            x,
            y,
            "o-" if not k else "s--",
            color=col,
            ms=6 if not k else 4,
            mec=bg,
            mew=0.65,
            lw=2,
            label=f"Strategy {'AB'[k]}",
            zorder=4,
        )
    if selected:
        ax.axvline(selected[1], color=gold, ls=":", lw=1.1, zorder=1)
    ax.axhline(0, color=sub, alpha=0.6, lw=0.65)
    ax.margins(y=0.13)
    labels = []
    if v.mc:
        labels.append("MC ±σ")
    if v.pdf and r.s.members:
        labels.append("PDF ±σ")
    if v.scale and r.s.scales:
        labels.append(f"Scale ×{r.cfg.points}")
    ax.legend(
        loc="lower left",
        bbox_to_anchor=(0, 1.02),
        borderaxespad=0,
        frameon=False,
        ncols=2,
        labelcolor=fg,
        handlelength=1.6,
        columnspacing=1.2,
        fontsize=size - 1 if compact else size,
    )
    ax.text(
        1,
        1.06,
        "  /  ".join(labels),
        color=sub,
        ha="right",
        va="bottom",
        transform=ax.transAxes,
        fontsize=size - 1,
    )
    return ax


def save(path, r, v):
    n = max(map(len, r.cfg.chains)) + 1
    fig = Figure(figsize=(10.5, 6.2 if v.trend else max(6.2, 1.05 * n)))
    draw(fig, r, v, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.18)
