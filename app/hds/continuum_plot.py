# SPDX-License-Identifier: GPL-3.0-only
"""Shared figures for the background and extraction studio."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import continuum as co
from .plot_legend import above_axes

MODES = (
    "Sidebands",
    "Models",
    "Extraction",
    "Profiles",
    "Contours",
    "Spurious",
    "Injections",
    "Tables",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    model: int = -1
    parameter: int = 0
    compare: bool = True


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    pale = paper or light
    if pale:
        bg, fg, sub, grid, teal, amber, purple, pink, blue = (
            "#ffffff",
            "#152746",
            "#465b73",
            "#dfe8f3",
            "#00816f",
            "#ad5b00",
            "#7149b6",
            "#c13d5a",
            "#3770b4",
        )
    else:
        bg, fg, sub, grid, teal, amber, purple, pink, blue = (
            "#111520",
            "#f2f4ff",
            "#b4c3de",
            "#28354c",
            "#5be4c9",
            "#ffc16b",
            "#b799ff",
            "#ff8ca3",
            "#73abff",
        )
    fig.set_facecolor(bg)
    m = v.mode
    j = (d.choice if d.blind or m in (0, 1) else d.best) if v.model < 0 else v.model
    labels = [
        name.replace("Exp. Chebyshev", "Exp. Cheb.")
        .replace("Log-parabola", "Log parab.")
        .replace("Exponential", "Exp.")
        for name in d.names
    ]
    colors = (teal, purple, blue, pink, amber, "#99be63")
    metric = co.PENALTIES[d.c.penalty]
    small = not paper and (fig.get_figwidth() < 7.6 or fig.get_figheight() < 3.7)
    size = 8 if small else 10
    fig.subplots_adjust(
        left=0.16 if small else 0.105,
        right=0.95,
        top=0.77 if paper or small else 0.86,
        bottom=0.23 if small else 0.15,
    )
    if paper:
        fig.suptitle(
            "Background modelling     /     " + MODES[m], color=fg, fontsize=15, y=0.982
        )
        fig.text(
            0.5,
            0.914,
            f"{d.src.source}    ·    {co.rs.SIGNALS[d.c.shape]}    ·    {metric}    ·    {len(labels)} candidates    ·    {d.names[j]}",
            color=sub,
            ha="center",
            parse_math=False,
        )
        note = (
            "Only sideband observations used."
            if d.blind or m in (0, 1, 5, 6)
            else d.warning
        )
        fig.text(0.5, 0.017, note, color=sub, ha="center", fontsize=9)

    def style(ax):
        ax.set_facecolor(bg)
        ax.spines[:].set_visible(False)
        ax.tick_params(colors=sub, labelsize=size, length=0, pad=5)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=grid, linewidth=0.8)
        ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.yaxis.offsetText.set_color(sub)
        ax.xaxis.offsetText.set_color(sub)
        return ax

    def axes(ax, x, y):
        ax.set_xlabel(x, color=fg, fontsize=size, labelpad=8)
        ax.set_ylabel(y, color=fg, fontsize=size, labelpad=7)

    def legend(ax, n):
        above_axes(ax, n, size, fg, small)

    if m == 2:
        pair = fig.add_gridspec(2, 1, height_ratios=[3.0, 1.0], hspace=0.1)
        ax = style(fig.add_subplot(pair[0]))
        subax = style(fig.add_subplot(pair[1], sharex=ax))
        ax.tick_params(labelbottom=False)
        f = d.fits[j]
        w = np.diff(d.x)
        x = d.x[:-1] + 0.5 * w
        ax.stairs(f.mu / w, d.x, baseline=f.bg / w, fill=True, color=amber, alpha=0.24)
        ax.stairs(
            (f.mu + f.band) / w,
            d.x,
            baseline=np.maximum(f.mu - f.band, 0) / w,
            fill=True,
            color=teal,
            alpha=0.22,
            label="Fit ± 1σ",
        )
        ax.stairs(
            f.bg / w,
            d.x,
            baseline=None,
            color=purple,
            lw=1.9,
            ls="--",
            label="Background",
        )
        ax.stairs(f.mu / w, d.x, baseline=None, color=teal, lw=2, label="Signal + B")
        ax.errorbar(
            x,
            d.n / w,
            np.sqrt(d.n) / w,
            fmt="o",
            ms=3,
            mew=0,
            lw=0.8,
            color=fg,
            ecolor=sub,
            label="Data",
            zorder=5,
        )
        ax.set_ylim(bottom=0)
        ax.set_xlim(d.x[0], d.x[-1])
        legend(ax, 4)
        subax.bar(
            x,
            f.pull,
            width=0.82 * w,
            color=np.where(abs(f.pull) > 3, pink, np.where(f.pull > 0, teal, purple)),
            alpha=0.95,
        )
        subax.axhspan(-1, 1, color=blue, alpha=0.11)
        subax.axhline(0, color=sub, lw=1)
        lim = max(2.1, 1.09 * max(abs(f.pull)))
        subax.set_ylim(-lim, lim)
        subax.yaxis.set_major_locator(MaxNLocator(3, symmetric=True))
        axes(subax, "Invariant mass [GeV]", "Pull")
        axes(ax, "", "Events / GeV")
        return ax
    ax = style(fig.add_subplot())
    if m == 0:
        f = d.sidefits[j]
        w = np.diff(d.x)
        x = d.x[:-1] + 0.5 * w
        ax.axvspan(d.c.left, d.c.right, color=amber, alpha=0.115, label="Withheld")
        for edge in (d.c.left, d.c.right):
            ax.axvline(edge, color=amber, ls=":", lw=1.1)
        if v.compare:
            low = np.min([a.bg for a in d.sidefits], axis=0)
            high = np.max([a.bg for a in d.sidefits], axis=0)
            ax.stairs(
                high / w,
                d.x,
                baseline=low / w,
                fill=True,
                color=purple,
                alpha=0.3,
                label="Model range",
            )
        ax.stairs(
            (f.bg + f.band) / w,
            d.x,
            baseline=np.maximum(f.bg - f.band, 0) / w,
            fill=True,
            color=teal,
            alpha=0.2,
            label="Fit ± 1σ",
        )
        ax.stairs(f.bg / w, d.x, baseline=None, color=teal, lw=2)
        use = d.side
        ax.errorbar(
            x[use],
            (d.n / w)[use],
            (np.sqrt(d.n) / w)[use],
            fmt="o",
            ms=3,
            lw=0.9,
            color=fg,
            ecolor=sub,
            label="Sidebands",
        )
        ax.set_xlim(d.x[0], d.x[-1])
        ax.set_ylim(bottom=0)
        axes(ax, "Invariant mass [GeV]", "Events / GeV")
        legend(ax, 4)
    if m in (1, 6):
        fig.subplots_adjust(left=0.26 if small else 0.185)
        ax.set_yticks(range(len(labels)), labels)
        ax.set_ylim(len(labels) - 0.45, -0.55)
        ax.grid(False)
        ax.grid(axis="x", color=grid, lw=0.8)
        ax.axhspan(j - 0.39, j + 0.39, color=teal, alpha=0.06)
        if m == 1:
            for i, a in enumerate(d.sidefits):
                color = teal if i == j else purple
                ax.errorbar(
                    d.est[i], i, xerr=a.error, color=color, fmt="o", lw=2.1, capsize=5
                )
                ax.text(
                    0.98,
                    i,
                    f"Δ = {d.sidecost[i] - d.sidecost.min():.3g}",
                    transform=ax.get_yaxis_transform(),
                    va="center",
                    ha="right",
                    color=fg,
                    fontsize=size,
                )
            lo, hi = ax.get_xlim()
            ax.set_xlim(lo, hi + (hi - lo) * 0.45)
            axes(ax, "Predicted events in the window    /    ± 1σ", "")
            ax.set_title(
                f"Sideband scores    ·    {metric} difference from minimum",
                loc="left",
                color=sub,
                fontsize=size,
                pad=10,
            )
        else:
            if not d.c.toys:
                ax.text(
                    0.5,
                    0.5,
                    "Set replicas above zero.",
                    transform=ax.transAxes,
                    ha="center",
                    color=fg,
                )
                return ax
            for i, rows in enumerate(d.replica):
                a, b, med, h, k = np.percentile(
                    rows[:, 0] - d.c.inject, [2.5, 16, 50, 84, 97.5]
                )
                color = teal if j == i else purple
                ax.plot([a, k], [i, i], color=color, lw=1.4)
                ax.plot(
                    [b, h], [i, i], color=color, lw=7, alpha=0.6, solid_capstyle="round"
                )
                ax.scatter([med], [i], color=fg, s=25, zorder=5)
            ax.axvline(0, ls="--", color=amber)
            ax.set_title(
                "Median    /    central 68% and 95% of replicas",
                loc="left",
                color=sub,
                fontsize=size,
                pad=10,
            )
            axes(ax, "Fitted signal − injected mean [events]", "")
    if m == 3:
        a = v.parameter
        x = d.axes[a]
        q = d.envelope[a]
        if v.compare:
            for i, row in enumerate(d.raw):
                ax.plot(
                    x,
                    row[a] + d.pens[i] - d.score,
                    lw=1.25,
                    alpha=0.68,
                    color=colors[i],
                )
        ax.plot(
            x,
            d.raw[j, a] + d.pens[j] - d.score,
            color=purple,
            lw=2.1,
            ls="--",
            label=labels[j],
        )
        ax.plot(x, q, lw=2.4, marker="o", ms=3.6, color=teal, label="Envelope")
        for y, t in ((1, "68%"), (3.841459, "95%")):
            ax.axhline(y, color=amber, ls=":", lw=1.3)
            ax.text(
                0.995,
                y + 0.12,
                t,
                ha="right",
                va="bottom",
                color=amber,
                transform=ax.get_yaxis_transform(),
                fontsize=size,
            )
        ax.set_xlim(x[0], x[-1])
        ax.set_ylim(-0.1, 7.5)
        axes(
            ax,
            co.KEYS[a] + (" [GeV]" if a < 2 else " [events]"),
            "Δ penalized deviance",
        )
        legend(ax, 2)
    if m == 4:
        X, Y = d.axes[:2]
        ax.grid(False)
        im = ax.pcolormesh(
            X,
            Y,
            d.surface,
            cmap="magma_r",
            vmin=0,
            vmax=12,
            shading="nearest",
            rasterized=True,
        )
        ax.set_xlim(X[0], X[-1])
        ax.set_ylim(Y[0], Y[-1])
        for l, s, col in [(2.29575, "68%", "#008d89"), (5.99146, "95%", "#63f8e1")]:
            if d.surface.min() < l < d.surface.max():
                ax.contour(X, Y, d.surface, levels=[l], colors=[col], linewidths=1.9)
                ax.plot([], [], color=col, label=s)
        ax.scatter(
            [d.peak.mass],
            [d.peak.width],
            color="#22163b",
            edgecolors="white",
            marker="D",
            label="Minimum",
            s=52,
            clip_on=False,
        )
        axes(ax, "Mass [GeV]", ("σ" if not d.c.shape else "Γ") + " [GeV]")
        legend(ax, 3)
        bar = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.022)
        bar.set_label("Δ penalized deviance", color=fg, fontsize=size)
        bar.ax.tick_params(colors=sub, labelsize=size)
        bar.outline.set_visible(False)
    if m == 5:
        fig.subplots_adjust(
            left=0.26 if small else 0.19, bottom=0.33 if small else 0.235
        )
        z = d.spur[:, :, 0]
        hi = max(1.0, np.abs(z).max())
        ax.grid(False)
        im = ax.imshow(z, cmap="RdBu_r", aspect="auto", vmin=-hi, vmax=hi)
        for i, row in enumerate(z):
            for k, val in enumerate(row):
                ax.text(
                    k,
                    i,
                    f"{val:.2g}" if abs(val) > 1e-4 else "0",
                    ha="center",
                    va="center",
                    color="white" if abs(val) > 0.52 * hi else "#111b2b",
                    fontsize=size,
                )
        ax.set_xticks(range(len(labels)), labels, rotation=25, ha="right")
        ax.set_yticks(range(len(labels)), labels)
        ax.set_title(
            "Rows   /   generator      ·      Columns   /   fitted background",
            color=sub,
            fontsize=size,
            loc="left",
            pad=10,
        )
        bar = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
        bar.set_label("Signed signal [events]", color=fg, fontsize=size)
        bar.ax.tick_params(colors=sub, labelsize=size)
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.18)
