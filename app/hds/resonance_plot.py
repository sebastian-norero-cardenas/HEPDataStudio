# SPDX-License-Identifier: GPL-3.0-only
"""One renderer for the desktop and publication exports."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import resonance as rs
from .plot_legend import above_axes

MODES = (
    "Spectrum",
    "Mass scan",
    "Mass × width",
    "Refinement",
    "Global tail",
    "Recovery",
    "Tables",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    point: int = -1
    residual: int = 0
    truth: bool = True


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
    j = d.best if v.point < 0 else v.point
    small = (fig.get_figwidth() < 7.2 or fig.get_figheight() < 3.9) and not paper
    size = 8 if small else 10
    top = 0.78 if paper else (0.81 if small else 0.86)
    fig.subplots_adjust(
        left=0.15 if small else 0.1, right=0.96, top=top, bottom=0.21 if small else 0.14
    )
    if paper:
        fig.suptitle(
            "Resonance search    /    " + MODES[m], fontsize=15, color=fg, y=0.982
        )
        fig.text(
            0.5,
            0.914,
            f"{d.src.source}    ·    {d.total:,} events    ·    {rs.SIGNALS[d.c.shape]} + {rs.BACKGROUNDS[d.c.continuum]}    ·    {len(d.labels)} tests",
            ha="center",
            color=sub,
        )
        fig.text(0.5, 0.015, rs.warning(d), color=sub, ha="center", fontsize=9)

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

    truth = d.src.truth if v.truth and d.src.truth and d.src.truth.signal else None
    mx, _wx = d.labels[j]
    x = d.masses
    if m == 0:
        gs = fig.add_gridspec(2, 1, height_ratios=(3.1, 1), hspace=0.11)
        ax = style(fig.add_subplot(gs[0]))
        subax = style(fig.add_subplot(gs[1], sharex=ax))
        ax.tick_params(labelbottom=False)
        edges = d.edges
        w = np.diff(edges)
        centers = edges[:-1] + 0.5 * w
        b, _s, y, res, pull, err = d.fit
        ax.stairs(y / w, edges, baseline=b / w, fill=True, color=amber, alpha=0.24)
        ax.stairs(
            (y + err) / w,
            edges,
            baseline=np.maximum(y - err, 0) / w,
            fill=True,
            color=teal,
            alpha=0.22,
            label="Fit ± 1σ",
        )
        ax.stairs(y / w, edges, color=teal, lw=2, label="S + B", baseline=None)
        ax.stairs(
            b / w,
            edges,
            lw=1.9,
            ls="--",
            color=purple,
            label="Background",
            baseline=None,
        )
        ax.errorbar(
            centers,
            d.n / w,
            np.sqrt(d.n) / w,
            fmt="o",
            ms=3.2 if not small else 2.4,
            mew=0,
            lw=0.8,
            color=fg,
            ecolor=sub,
            label="Counts",
            zorder=5,
        )
        if truth:
            ax.axvline(truth.mass, color=amber, ls=":", lw=1.7, label="Injected mass")
        ax.set_xlim(edges[0], edges[-1])
        ax.set_ylim(bottom=0)
        if d.z > 0:
            i = d.best
            ax.text(
                0.98,
                0.91,
                f"m = {d.labels[i][0]:g} GeV    ·    {d.scale} = {d.labels[i][1]:g} GeV",
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=size,
                color=amber,
                bbox={"facecolor": bg, "edgecolor": "none", "alpha": 0.8},
            )
        yy = res if v.residual else pull
        if not v.residual:
            subax.axhspan(-1, 1, color=blue, alpha=0.10)
        subax.bar(
            centers,
            yy,
            width=w * 0.82,
            color=np.where(yy >= 0, teal, purple),
            alpha=0.94,
        )
        subax.axhline(0, lw=0.8, color=sub)
        limit = max(1.5, np.max(abs(yy)) * 1.12)
        subax.set_ylim(-limit, limit)
        subax.yaxis.set_major_locator(MaxNLocator(3, symmetric=True))
        axes(ax, "", "Events / GeV")
        axes(subax, "Invariant mass [GeV]", "n − fit" if v.residual else "Pull")
        legend(ax, 5)
        return ax
    if m == 5:
        gs = fig.add_gridspec(1, 2, wspace=0.27, width_ratios=(1.12, 1))
        ax = style(fig.add_subplot(gs[0]))
        right = style(fig.add_subplot(gs[1]))
        if d.recovery:
            g = d.src.truth
            vals = [d.labels[k][0] for k, _, _ in d.recovery if k >= 0]
            yy = [y for _, y, _ in d.recovery]
            delta = (x[1] - x[0]) / 2
            ax.hist(
                vals,
                bins=np.r_[x - delta, x[-1] + delta],
                color=teal,
                alpha=0.86,
                label="Peak mass",
            )
            right.hist(yy, bins=25, color=purple, alpha=0.88, label="Fitted yield")
            if truth:
                ax.axvline(g.mass, ls="--", color=amber, label="Injected")
            right.axvline(g.signal, ls="--", color=amber, label="Injected")
            axes(ax, "Mass [GeV]", "Experiments")
            axes(right, "Signal events", "")
            legend(ax, 2)
            legend(right, 2)
        else:
            ax.set_visible(False)
            right.set_visible(False)
            fig.text(
                0.5,
                0.5,
                "Use Inject to generate a recovery ensemble.",
                color=sub,
                ha="center",
            )
        return ax
    ax = style(fig.add_subplot())
    if m == 1:
        for i, (width, row) in enumerate(zip(d.widths, d.zmap, strict=True)):
            ax.plot(
                x,
                row,
                color=(teal, purple, blue, pink, amber)[i % 5],
                lw=2,
                ls=("-", "--", ":")[i // 5],
                label=f"{d.scale} {width:g}" if len(d.widths) <= 5 else None,
            )
        if len(d.widths) > 5:
            ax.plot(x, d.profiles, color=fg, lw=1.8, label="Max over widths")
        ax.axvline(mx, color=amber, ls=":")
        ax.scatter([mx], [np.sqrt(d.q[j])], s=58, c=amber, edgecolors=fg, zorder=4)
        if truth:
            ax.axvline(truth.mass, color=pink, ls="--", lw=1.3, label="Injected")
        ax.set_xlim(x[0], x[-1])
        ax.set_ylim(0, max(1.0, d.z * 1.14))
        axes(ax, "Mass hypothesis [GeV]", "Local Z [σ]")
        legend(ax, 6)
    elif m == 2:
        ax.grid(False)
        dx = (x[1] - x[0]) * 0.5
        im = ax.imshow(
            d.zmap,
            origin="lower",
            aspect="auto",
            extent=(x[0] - dx, x[-1] + dx, -0.5, len(d.widths) - 0.5),
            vmin=0,
            vmax=max(0.01, d.z),
            cmap="magma",
            interpolation="nearest",
        )
        ax.set_yticks(np.arange(len(d.widths)), [f"{w:g}" for w in d.widths])
        ax.scatter(
            [mx],
            [j // len(x)],
            marker="s",
            s=105,
            facecolors="none",
            edgecolors="#6df6da",
            linewidths=1.8,
        )
        bar = fig.colorbar(im, ax=ax, fraction=0.038, pad=0.026)
        bar.set_label("Local Z [σ]", color=fg, fontsize=size)
        bar.outline.set_visible(False)
        bar.ax.tick_params(colors=sub, labelsize=size)
        axes(ax, "Mass hypothesis [GeV]", d.scale + " [GeV]")
    elif m == 3:
        ks = np.arange(len(d.levels))
        for o, color, label in [
            (3, teal, "Each grid peak"),
            (4, amber, "Fixed threshold"),
        ]:
            ts = [row[o] for row in d.levels]
            yy = np.array([t.p for t in ts])
            ax.errorbar(
                ks + (o - 3.5) * 0.06,
                yy,
                yerr=[yy - [t.low for t in ts], [t.high for t in ts] - yy],
                lw=1.8,
                marker="o",
                color=color,
                capsize=4,
                label=label,
            )
        ax.set_xticks(ks, [f"{h:g}" for h, *_ in d.levels])
        ax.set_ylim(bottom=0)
        ax.set_xlim(-0.3, len(ks) - 0.7)
        legend(ax, 2)
        axes(ax, "Mass step [GeV]    /    coarse to fine", "Global p  ·  95% MC")
    elif m == 4:
        vals = np.sqrt(d.maxima[-1])
        high = max(4.0, np.max(vals) * 1.06)
        hist, bins = np.histogram(vals, 40, (0, high))
        h, _ = np.histogram(vals[d.maxima[-1] >= d.q[d.best] - 1e-8], bins=bins)
        ax.bar(
            bins[:-1],
            hist / d.c.trials,
            width=np.diff(bins) * 0.94,
            align="edge",
            color=blue,
            label="Null maxima",
        )
        ax.bar(
            bins[:-1],
            h / d.c.trials,
            width=np.diff(bins) * 0.94,
            align="edge",
            color=amber,
            label="At or above",
        )
        if d.z < high:
            ax.axvline(d.z, color=pink, ls="--", label="Observed")
        else:
            ax.text(
                0.98,
                0.95,
                f"Observed {d.z:.4g}σ  →",
                ha="right",
                va="top",
                color=amber,
                transform=ax.transAxes,
            )
        ax.set_yscale("log")
        ax.set_ylim(0.5 / d.c.trials, 1.0)
        ax.set_xlim(0, high)
        legend(ax, 3)
        axes(ax, "Maximum √q₀ over mass and width", "Fraction per bin")
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.18)
