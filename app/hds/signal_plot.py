# SPDX-License-Identifier: GPL-3.0-only
"""Signal / background plots. A display multiplier never enters the study."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

TITLES = (
    "Stacked spectrum",
    "Comparative cutflow",
    "Efficiency and rejection",
    "Sensitivity scan",
)
MEASURES = ("Asimov Z   /   known B", "S / √B", "S / B")


@dataclass(frozen=True)
class View:
    mode: int = 0
    signal: int = 0
    factor: int = 1
    band: bool = True
    measure: int = 0
    roc: bool = False
    point: int = -1
    counts: bool = False


def axis_name(field):
    return field.replace("_GeV", " [GeV]").replace("_", " ")[:44]


def draw(fig, r, v, light=False, paper=False):
    fig.clear()
    pale = light or paper
    bg, fg, sub, grid, mint, amber = (
        ("#ffffff", "#122942", "#46637b", "#d9e2ed", "#007870", "#a54500")
        if pale
        else ("#111520", "#f2f4ff", "#b7c5d9", "#293750", "#58edd1", "#ffc174")
    )
    colors = [
        "#6690cb",
        "#7461b1",
        "#44b9b3",
        "#d78cb3",
        "#95b081",
        "#a68066",
        "#cb9c49",
        "#4e779a",
        "#dd8f75",
        "#588473",
        "#ae7490",
    ]
    accents = [amber, mint, "#dc5a86", "#7b86f7", "#9bb63c", "#00abd4", *colors]
    fig.set_facecolor(bg)
    small = not paper and (fig.get_figwidth() < 7.1 or fig.get_figheight() < 3.9)
    font = 8 if small else 10
    ratio = not small and v.mode == 0
    if ratio:
        ax, bottom = fig.subplots(
            2, 1, sharex=True, gridspec_kw={"height_ratios": [3.25, 1], "hspace": 0.12}
        )
    else:
        ax = fig.add_subplot()
    c = r.cfg
    signal = r.signals[v.signal]
    b = r.bkg
    if paper:
        fig.suptitle(
            TITLES[v.mode] + "   /   " + c.origin, fontsize=14, y=0.99, color=fg
        )
        fig.text(
            0.5,
            0.932,
            f"{c.lumi:g} fb⁻¹   ·   {len(c.cuts)} cuts   ·   {signal.name} vs total background   ·   nominal weights",
            ha="center",
            color=sub,
            fontsize=10,
            parse_math=False,
        )
    nlegend = (
        len(r.parts) + int(v.band) + 1
        if v.mode == 0
        else len(r.parts) + 1
        if v.mode == 1
        else len(r.signals) + 1
    )
    cols = 3 if small else 4
    h = min(0.34, (nlegend + cols - 1) // cols * (0.085 if small else 0.054))
    fig.subplots_adjust(
        left=0.148 if small else 0.112,
        right=0.952,
        top=(0.859 if paper else 0.929) - h,
        bottom=0.22 if small else 0.14,
    )
    for a in fig.axes:
        a.set_facecolor(bg)
        a.spines[:].set_visible(False)
        a.tick_params(colors=sub, labelsize=font, length=0, pad=5)
        a.xaxis.offsetText.set_color(sub)
        a.yaxis.offsetText.set_color(sub)
        a.set_axisbelow(True)
        a.grid(axis="y", color=grid, lw=0.85)
        a.yaxis.set_major_locator(MaxNLocator(4 if small else 6))

    def xlabel(a, text):
        a.set_xlabel(text, color=fg, labelpad=7, fontsize=font, parse_math=False)

    def ylabel(a, text):
        a.set_ylabel(text, color=fg, labelpad=7, fontsize=font, parse_math=False)

    def name(p):
        s = p.name
        return s if len(s) <= (11 if small else 18) else s[: (9 if small else 16)] + "…"

    if v.mode == 0:
        edges = r.edges
        plus = np.zeros(c.bins)
        neg = plus.copy()
        for j, p in enumerate(r.backgrounds):
            y = p.hist.y[1:-1]
            base = np.where(y >= 0, plus, neg)
            ax.bar(
                edges[:-1],
                y,
                width=np.diff(edges),
                bottom=base,
                color=colors[j],
                label=name(p),
                align="edge",
                alpha=0.84,
                edgecolor=bg,
                lw=0.33,
            )
            plus += np.maximum(y, 0)
            neg += np.minimum(y, 0)

        def extend(a):
            return np.r_[a, a[-1]]

        y = b.hist.y[1:-1]
        if v.band:
            err = b.hist.mc[1:-1]
            ax.fill_between(
                edges,
                extend(y - err),
                extend(y + err),
                step="post",
                alpha=0.27,
                color=fg,
                lw=0,
                label="B ± MC",
            )
        ax.stairs(y, edges, baseline=None, lw=1.1, color=fg, alpha=0.92)
        for j, p in enumerate(r.signals):
            label = name(p) + (f" ×{v.factor}" if v.factor != 1 else "")
            ax.stairs(
                v.factor * p.hist.y[1:-1],
                edges,
                label=label,
                baseline=None,
                color=accents[j],
                lw=2.25 if j == v.signal else 1.8,
                linestyle="-" if j == v.signal else "--",
            )
        ax.axhline(0, lw=0.8, color=sub)
        ax.set_xlim(c.low, c.high)
        ylabel(ax, "Events / bin")
        ax.margins(y=0.12)
        if ratio:
            z = r.results[signal.name, "hist"][1:-1, 0]
            bottom.stairs(z, edges, baseline=None, color=accents[v.signal], lw=1.65)
            bottom.fill_between(
                edges, 0, extend(z), step="post", color=accents[v.signal], alpha=0.16
            )
            bottom.set_ylim(bottom=0)
            bottom.yaxis.set_major_locator(MaxNLocator(3))
            ylabel(bottom, "S / B")
            if not np.isfinite(z).any():
                bottom.set_ylim(0, 1)
                bottom.text(
                    0.5,
                    0.47,
                    "No bins with defined S / B",
                    transform=bottom.transAxes,
                    color=sub,
                    ha="center",
                    fontsize=font,
                )
        xlabel(bottom if ratio else ax, axis_name(c.observable))
    elif v.mode == 1:
        steps = np.arange(len(r.stages))
        for j, p in enumerate([*r.backgrounds, b, *r.signals]):
            is_signal = p in r.signals
            color = (
                accents[r.signals.index(p)]
                if is_signal
                else fg
                if p == b
                else colors[j]
            )
            y = p.flow.y if v.counts else 100 * p.eff
            ax.plot(
                steps,
                y,
                lw=2 if is_signal or p == b else 1.2,
                color=color,
                marker="o" if is_signal else "s",
                ms=4,
                ls="--" if p == b else "-",
                label="Total B" if p == b else name(p),
            )
        ax.set_xticks(
            steps,
            [str(x) if x else "Start" for x in steps],
            rotation=90 if len(steps) > 14 else 0,
        )
        ax.set_xlim(-0.18, len(steps) - 0.82)
        xlabel(ax, "Common selection stage")
        ylabel(ax, "Expected events" if v.counts else "Efficiency [%]")
        if not r.signed:
            ax.set_ylim(bottom=0)
    else:
        rejection = 1 - b.scan_eff
        if v.mode == 2:
            for j, p in enumerate(r.signals):
                x = 100 * p.scan_eff if v.roc else r.grid
                y = 100 * (rejection if v.roc else p.scan_eff)
                ax.plot(
                    x,
                    y,
                    color=accents[j],
                    lw=2,
                    label=name(p),
                    marker="." if v.roc else None,
                    ms=4,
                )
                if v.point >= 0 and v.roc:
                    ax.scatter(x[v.point], y[v.point], c=accents[j], s=40, zorder=4)
            if not v.roc:
                ax.plot(
                    r.grid,
                    100 * rejection,
                    label="B rejection",
                    color=fg,
                    ls="--",
                    lw=1.8,
                )
            if not r.signed:
                ax.set_ylim(-2, 102)
            ylabel(
                ax,
                "Background rejection [%]" if v.roc else "Efficiency / rejection [%]",
            )
        else:
            for j, p in enumerate(r.signals):
                z = r.results[p.name, "scan"][:, 2 - v.measure]
                ax.plot(r.grid, z, lw=2.1, color=accents[j], label=name(p))
            if not any(
                np.isfinite(r.results[p.name, "scan"][:, 2 - v.measure]).any()
                for p in r.signals
            ):
                ax.text(
                    0.5,
                    0.55,
                    "No defined threshold points",
                    ha="center",
                    transform=ax.transAxes,
                    color=sub,
                    fontsize=font,
                )
            ax.set_ylim(bottom=0)
            ylabel(ax, MEASURES[v.measure])
        if not (v.mode == 2 and v.roc):
            if v.point >= 0:
                ax.axvline(r.grid[v.point], color=sub, ls=":", lw=1.45)
            ax.set_xlim(c.start, c.stop)
            xlabel(ax, axis_name(c.scan) + "   " + c.op + "   threshold")
        else:
            xlabel(ax, "Signal efficiency [%]")
    leg = ax.legend(
        loc="lower left",
        bbox_to_anchor=(0, 1.017),
        borderaxespad=0,
        ncols=cols,
        frameon=False,
        labelcolor=fg,
        fontsize=font - 1 if small else font,
        handlelength=1.4,
        columnspacing=1.22,
    )
    for t in leg.get_texts():
        t.set_parse_math(False)
    return ax


def save(path, r, v):
    f = Figure(figsize=(11, 6.8))
    draw(f, r, v, paper=True)
    f.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
