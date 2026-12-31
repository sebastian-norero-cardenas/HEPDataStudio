# SPDX-License-Identifier: GPL-3.0-only
"""Signal interpolation and validation views for the desktop and vector export."""

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

MODES = (
    "Morph",
    "Yield",
    "Efficiency",
    "Holdout",
    "Envelope",
    "Grid",
    "Global test",
    "Tables",
)
TITLES = (
    "Transport between simulated masses",
    "Expected yield at unit strength",
    "Selection efficiency",
    "Rebuild an omitted anchor",
    "Interpolation residual envelope",
    "Adaptive mass spacing",
    "Shared background trials",
    "Numerical tables",
)


def draw(fig, d, mode, index=None, light=False, paper=False):
    fig.clear()
    bg, fg, sub, line, green, gold, blue, pink, violet = (
        (
            "#ffffff",
            "#152640",
            "#485e78",
            "#dfE6ef",
            "#27b687",
            "#f1c157",
            "#166cad",
            "#b4295a",
            "#613cbc",
        )
        if paper or light
        else (
            "#111520",
            "#f1f5fe",
            "#abb9d2",
            "#29364b",
            "#45dfaf",
            "#ffc55a",
            "#7ac9ff",
            "#ff8fa7",
            "#bea8ff",
        )
    )
    fig.set_facecolor(bg)
    index = len(d.x) // 2 if index is None else index
    xs = d.x
    small = not paper and (fig.get_figwidth() < 6.8 or fig.get_figheight() < 4.2)
    fs = 8 if small else 10
    ax = fig.add_axes(
        [
            0.15 if small else 0.11,
            0.17 if small else 0.13,
            0.80 if small else 0.84,
            0.67 if small else 0.74,
        ],
        facecolor=bg,
    )
    if paper:
        fig.text(
            0.11,
            0.965,
            "HEP DATA STUDIO     /     " + TITLES[mode],
            fontsize=11,
            weight="bold",
            color=fg,
        )
        fig.text(
            0.95,
            0.965,
            ("Released" if d.open else "Blind")
            + "    ·    "
            + str(d.c.level)
            + "% CL    ·    "
            + str(len(xs))
            + " masses",
            ha="right",
            color=sub,
            fontsize=10,
        )
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=sub, labelsize=fs, length=0, pad=5)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=line, linewidth=0.75)

    def labels(x, y):
        ax.set_xlabel(x, fontsize=fs, color=fg, labelpad=7)
        ax.set_ylabel(y, fontsize=fs, color=fg, labelpad=7)

    def key(n):
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.03, 1, 0.1),
            mode="expand",
            borderaxespad=0,
            ncol=n,
            fontsize=fs - 1 if small else fs,
            frameon=False,
            labelcolor=fg,
            handlelength=1.55,
        )

    def mass_axis():
        ax.axvline(xs[index], color=gold, alpha=0.68, ls=":", lw=1.4)
        ax.margins(x=0.055)

    edges = d.edges
    unit = "Reconstructed mass  /  GeV" if d.model["edges"] else "Bin coordinate"
    p = d.pred[index]
    if mode in (0, 4):
        if mode == 0:
            if p.left == p.right:
                ax.stairs(
                    p.y, edges, color=green, lw=2.3, label=f"Anchor   {p.mass:g} GeV"
                )
                ax.stairs(p.y, edges, color=green, fill=True, alpha=0.15)
                key(1)
            else:
                for m, color in ((p.left, blue), (p.right, violet)):
                    ax.stairs(
                        d.nodes[m].y, edges, color=color, lw=1.5, label=f"{m:g} GeV"
                    )
                ax.stairs(
                    p.vertical, edges, color=gold, ls="--", lw=1.6, label="Vertical"
                )
                ax.stairs(p.y, edges, color=green, fill=True, alpha=0.14)
                ax.stairs(
                    p.y, edges, color=green, lw=2.3, label=f"Morph   {p.mass:g} GeV"
                )
                key(2 if small else 4)
        else:
            ax.stairs(
                d.high[index],
                edges,
                baseline=d.low[index],
                fill=True,
                alpha=0.42,
                color=gold,
                label="Diagnostic envelope",
            )
            ax.stairs(
                p.y, edges, color=green, lw=1.8, label=f"Nominal   {p.mass:g} GeV"
            )
            key(2)
        ax.set_ylim(bottom=0)
        labels(unit, "Selected events per bin")
    elif mode in (1, 2):
        if mode == 2 and not d.prod:
            ax.text(
                0.5,
                0.5,
                "Provide produced yields to estimate efficiency.",
                ha="center",
                color=fg,
                transform=ax.transAxes,
            )
            ax.set_axis_off()
            return ax
        values = np.array([q.eff if mode == 2 else q.y.sum() for q in d.pred])
        ax.plot(xs, values, color=green, lw=2, marker=".", ms=8, label="Grid")
        ax.scatter(
            d.m,
            values[d.anchor],
            color=blue,
            edgecolor=bg,
            s=62,
            zorder=4,
            label="Simulated",
        )
        ax.scatter(
            xs[index],
            values[index],
            s=140,
            facecolors="none",
            edgecolors=gold,
            zorder=5,
            lw=1.6,
            label="Selected",
        )
        if mode == 2:
            ax.yaxis.set_major_formatter(PercentFormatter(xmax=1))
        ax.margins(y=0.18)
        labels(
            "Hypothesis mass  /  GeV", "Efficiency" if mode == 2 else "Selected events"
        )
        key(3)
        mass_axis()
    elif mode == 3:
        j = int(np.argmin(abs(d.m[1:-1] - p.mass)))
        q = d.residuals[j][0]
        ax.stairs(q.vertical, edges, color=gold, ls="--", lw=1.5, label="Vertical")
        ax.stairs(d.y[j + 1], edges, color=blue, fill=True, alpha=0.25)
        ax.stairs(d.y[j + 1], edges, color=blue, lw=2, label=f"Hidden   {q.mass:g} GeV")
        ax.plot(
            d.centers,
            q.y,
            "o",
            ms=4.6,
            color=green,
            markeredgecolor=bg,
            markeredgewidth=0.5,
            label="Rebuilt",
            zorder=5,
        )
        ax.set_ylim(bottom=0)
        labels(unit, "Selected events per bin")
        key(3)
    elif mode == 5:
        mid = (xs[1:] + xs[:-1]) / 2
        score = [d.distance(a, b) for a, b in zip(xs, xs[1:])]
        ax.bar(
            mid,
            score,
            width=0.86 * np.diff(xs),
            color=[pink if v > d.c.tolerance else blue for v in score],
            alpha=0.8,
            label="Distance",
        )
        ax.axhline(d.c.tolerance, color=gold, ls="--", label="Target")
        ax.scatter(
            d.m, [0] * len(d.m), marker="D", color=green, zorder=4, label="Anchors"
        )
        ax.set_ylim(-0.05, 1.12 * max([0.10, d.c.tolerance] + list(score)))
        labels("Hypothesis mass  /  GeV", "Neighbour distance")
        mass_axis()
        key(3)
    elif mode == 6:
        for col, values, name in [
            (blue, d.coarse, "Anchors"),
            (green, d.scan.maxima, "Refined"),
        ]:
            x = np.sqrt(np.sort(values))
            ax.step(
                x,
                np.arange(len(x), 0, -1) / len(x),
                where="pre",
                color=col,
                lw=2,
                label=name,
            )
        ax.axvline(np.sqrt(d.scan.threshold), ls="--", color=gold, label="Threshold")
        ax.set_yscale("log")
        ax.set_ylim(0.8 / d.c.toys, 1.3)
        labels("Maximum local Z   /   σ", "Fraction at or above threshold")
        key(3)
    return ax


def save(path, d, mode, index=None):
    fig = Figure(figsize=(10.8, 6.45))
    draw(fig, d, mode, index, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.2)
