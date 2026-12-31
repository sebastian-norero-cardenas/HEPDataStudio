# SPDX-License-Identifier: GPL-3.0-only
"""Plots of the applied model, reference fits, and independent matched control."""

from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import lineshape as ls
from .plot_legend import above_axes

MODES = (
    "Spectrum",
    "γ* / Z",
    "Folding",
    "Response",
    "Models",
    "HCS levels",
    "Closure",
    "Tables",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    model: int = 5
    branch: int = 0
    link: int = 0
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
    j = v.model
    small = not paper and (fig.get_figwidth() < 7.8 or fig.get_figheight() < 3.7)
    size = 8 if small else 10
    fig.subplots_adjust(
        left=0.15 if small else 0.105,
        right=0.965,
        top=0.78 if paper or small else 0.85,
        bottom=0.23 if small else 0.15,
    )
    if paper:
        fig.suptitle(
            "Line shape & detector response     /     " + MODES[m],
            color=fg,
            fontsize=15,
            y=0.98,
        )
        text = (
            d.pairs.name + "   ·   " + d.pairs.labels[v.branch]
            if m == 5
            else d.src.source[:65]
            + "   ·   "
            + ls.WIDTHS[d.c.scheme]
            + "   ·   "
            + ls.RESPONSES[d.c.response]
        )
        if m in (0, 4):
            text = d.src.source[:55] + "    ·    " + d.models[j][0]
        if m == 6:
            text = (
                "Synthetic closure   ·   "
                + ls.RESPONSES[d.c.response]
                + "    ·    "
                + str(len(d.toys))
                + " replicas"
            )
        fig.text(0.5, 0.92, text, ha="center", color=sub, parse_math=False)
        fig.text(
            0.5,
            0.018,
            "Matched events only. Missing masses excluded."
            if m == 5
            else "Conditional mass model   ·   Simulation study",
            color=sub,
            ha="center",
            fontsize=9,
        )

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

    x = d.x
    center = (x[:-1] + x[1:]) / 2
    w = np.diff(x)

    def split(ratio=3):
        pp = fig.add_gridspec(2, 1, height_ratios=[ratio, 1], hspace=0.12)
        ax = style(fig.add_subplot(pp[0]))
        bottom = style(fig.add_subplot(pp[1], sharex=ax))
        ax.tick_params(labelbottom=False)
        return ax, bottom

    if m == 0:
        ax, low = split()
        f = d.fits[j]
        if v.compare:
            ref = 3 if j != 3 else 5
            ax.stairs(
                d.fits[ref].mu / w,
                x,
                baseline=None,
                color=purple,
                linestyle="--",
                linewidth=1.7,
                label=d.models[ref][0],
            )
        ax.stairs(f.mu / w, x, fill=True, color=teal, alpha=0.16)
        ax.stairs(
            f.mu / w, x, color=teal, linewidth=2, label=d.models[j][0], baseline=None
        )
        ax.errorbar(
            center,
            d.n / w,
            yerr=np.sqrt(d.n) / w,
            fmt=".",
            color=fg,
            ms=4,
            elinewidth=1,
            label="Data",
        )
        low.axhspan(-1, 1, color=purple, alpha=0.13)
        low.axhline(0, lw=0.9, color=sub)
        low.bar(
            center,
            f.pull,
            width=0.90 * w,
            color=np.where(abs(f.pull) > 3, pink, np.where(f.pull > 0, teal, purple)),
        )
        low.yaxis.set_major_locator(MaxNLocator(3, integer=True))
        ax.set_xlim(x[0], x[-1])
        axes(ax, "", "Events / GeV")
        axes(low, "Dimuon mass [GeV]", "Pull")
        legend(ax, 3)
    elif m == 1:
        ax, low = split(2)
        z, ph, it = d.pieces
        for a, col, label in [
            (z, teal, "Z"),
            (ph, amber, "Photon"),
            (
                f0 := z + ph + it,
                purple,
                "Coherent total" if d.c.production == 2 else "Total",
            ),
        ]:
            if np.any(a > 0):
                ax.stairs(
                    a / w,
                    x,
                    baseline=None,
                    color=col,
                    label=label,
                    lw=1.8,
                    ls="--" if a is f0 else "-",
                )
        ax.set_yscale("log")
        ax.set_xlim(x[0], x[-1])
        legend(ax, 3)
        low.axhline(0, lw=0.8, color=sub)
        low.bar(center, it / w, width=w * 0.91, color=np.where(it > 0, teal, pink))
        axes(ax, "", "Events / GeV")
        axes(low, "Dimuon mass [GeV]", "Interference\nper GeV")
    elif m == 2:
        ax, low = split(2.5)
        for t, col, name, st in zip(
            d.flow,
            [amber, purple, teal],
            ["Born", "After radiation", "Observed model"],
            ["-", "--", ":"],
            strict=True,
        ):
            ax.stairs(t / w, x, baseline=None, color=col, label=name, lw=2.2, ls=st)
        ax.set_yscale("log")
        low.axhline(1, lw=0.9, color=sub)
        low.stairs(d.flow[1] / d.flow[0], x, baseline=None, color=purple, ls="--")
        low.stairs(d.flow[2] / d.flow[0], x, baseline=None, color=teal, lw=1.8)
        ax.set_xlim(x[0], x[-1])
        legend(ax, 3)
        axes(ax, "", "Events / GeV")
        axes(low, "Dimuon mass [GeV]", "Ratio to Born")
    elif m == 3:
        ax = style(fig.add_subplot())
        ax.grid(False)
        cmap = LinearSegmentedColormap.from_list(
            "response", [bg, blue, purple, teal, amber]
        )
        im = ax.pcolormesh(
            x,
            x,
            np.ma.masked_less(d.matrix, 1.0e-5),
            cmap=cmap,
            norm=LogNorm(vmin=1.0e-5, vmax=1.0),
        )
        ax.plot([x[0], x[-1]], [x[0], x[-1]], color=fg, ls=":", lw=0.8)
        cb = fig.colorbar(im, ax=ax, pad=0.03)
        cb.set_label("Probability per bin", color=sub, fontsize=size)
        cb.ax.tick_params(colors=sub, labelsize=size)
        axes(ax, "Produced mass [GeV]", "Final mass [GeV]")
    elif m == 4:
        ax = style(fig.add_subplot())
        fig.subplots_adjust(left=0.3 if small else 0.25)
        vals = np.array([f.d for f in d.fits])
        y = np.arange(len(vals))
        ax.barh(y, vals, color=[teal if i == j else purple for i in y], height=0.56)
        for i, q in enumerate(vals):
            ax.text(
                q + max(vals) * 0.014,
                i,
                f"{q:.4g}",
                va="center",
                color=fg,
                fontsize=size,
            )
        ax.set_yticks(y, [p[0] for p in d.models])
        ax.set_xlim(0, max(0.001, max(vals) * 1.23))
        ax.invert_yaxis()
        axes(ax, "Poisson deviance   ·   each shape refitted", "")
    elif m == 5:
        a, b, both, _aa, _bb = d.pairs.comparison(v.branch, v.link)
        ax, low = split(2.4)
        ids = np.array(d.pairs.ids)[both]
        delta = b[both] - a[both]
        for ii, col, l in [(0, amber, "Initial"), (1, teal, "Final")]:
            masses = [a, b][ii][both]
            ax.scatter(
                ids, masses, s=21, marker=["o", "D"][ii], label=l, color=col, alpha=0.85
            )
        ax.vlines(ids, a[both], b[both], color=sub, alpha=0.65, lw=0.9)
        ax.axhspan(66, 116, color=purple, alpha=0.085)
        low.axhline(0, lw=0.8, color=sub)
        low.vlines(ids, 0, delta, color=blue)
        low.scatter(ids, delta, s=15, color=np.where(delta < 0, pink, teal))
        if not len(ids):
            ax.text(
                0.5,
                0.5,
                "No common masses",
                color=fg,
                ha="center",
                transform=ax.transAxes,
            )
        axes(ax, "", "Pair mass [GeV]")
        axes(low, "LHE event ID", "Δm [GeV]")
        legend(ax, 2)
    else:
        ax = style(fig.add_subplot())
        k = v.parameter
        if d.toys:
            vals = np.array([q.p[k] for q in d.toys])
            ax.hist(
                vals,
                bins=min(28, max(6, int(np.sqrt(len(vals))))),
                color=purple,
                alpha=0.62,
                edgecolor=bg,
                label="Refitted",
            )
            ax.axvline(d.test[k], color=amber, lw=2, label="Injected")
            ax.axvline(vals.mean(), color=teal, ls="--", lw=2, label="Mean")
            legend(ax, 3)
        else:
            ax.text(
                0.5,
                0.5,
                "Set replicas above zero to run closure.",
                ha="center",
                color=sub,
                transform=ax.transAxes,
            )
        axes(ax, ls.PARS[k] + (" [GeV]" if k < 2 else ""), "Replicas")
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=185, bbox_inches="tight", pad_inches=0.18)
