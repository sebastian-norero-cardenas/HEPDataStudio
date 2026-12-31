# SPDX-License-Identifier: GPL-3.0-only
"""Finite MC figures in native Qt and publication formats."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, ScalarFormatter
from scipy.special import ndtr

from .mc_stats import METHODS

MODES = ("MC budget", "Precision", "Methods", "Binning", "Toys", "Tables")


@dataclass(frozen=True)
class View:
    mode: int = 0
    active: int = -1
    cal: object = None


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    bg, fg, sub, grid, teal, amber, purple, pink, blue = (
        (
            "#fff",
            "#172741",
            "#425874",
            "#dce4ee",
            "#007e75",
            "#ab5c00",
            "#6a48b2",
            "#c04057",
            "#3f6bad",
        )
        if paper or light
        else (
            "#111520",
            "#f2f4ff",
            "#afbed9",
            "#27364e",
            "#5ee7cb",
            "#ffc16f",
            "#b9a0ff",
            "#fd87a4",
            "#75adff",
        )
    )
    fig.set_facecolor(bg)
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    small = (fig.get_figwidth() < 7 or fig.get_figheight() < 3.6) and not paper
    font = 8 if small else 10
    m = v.mode
    j = v.active
    fig.subplots_adjust(
        left=0.15 if small else 0.11,
        right=0.952,
        top=0.78 if paper or small else 0.87,
        bottom=0.24 if small else 0.15,
    )
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=sub, labelsize=font, length=0, pad=6)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=grid, lw=0.9)
    ax.yaxis.set_major_locator(MaxNLocator(5))
    if paper:
        fig.suptitle(
            "Monte Carlo statistics    /    "
            + MODES[m]
            + "    ·    "
            + d.r.d.signal.name,
            fontsize=14,
            y=0.99,
            color=fg,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.927,
            f"{d.r.d.base.lumi:g} fb⁻¹    ·    {d.count} bins    ·    MC ×{d.c.factor:g}    ·    Z fixed {d.base.z:.3f}    ·    Z process {d.p.z:.3f}",
            ha="center",
            color=sub,
            fontsize=10,
        )

    def axes(x, y):
        ax.set_xlabel(x, color=fg, fontsize=font, labelpad=8)
        ax.set_ylabel(y, color=fg, fontsize=font, labelpad=8)

    def legend(n):
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.012),
            ncols=n,
            fontsize=font - 1 if small else font,
            frameon=False,
            labelcolor=fg,
            handlelength=1.7,
            columnspacing=0.85,
            borderaxespad=0,
        )

    if m == 0:
        x = d.grid
        y = np.array([[t.z for t in row] for row in d.scan])
        ax.set_xscale("log")
        ax.set_xticks([10.0**i for i in range(-2, 7) if x[0] <= 10.0**i <= x[-1]])
        ax.xaxis.set_major_formatter(ScalarFormatter())
        ax.minorticks_off()
        ax.axhline(d.base.z, color=blue, ls="--", lw=1.5, label="Fixed MC")
        for k, c, style in [(2, purple, "-."), (1, amber, ":"), (0, teal, "-")]:
            ax.plot(
                x,
                y[:, k],
                ls=style,
                color=c,
                lw=2 if k != 1 else 3,
                label=["BB process", "Poisson lite", "Gaussian"][k],
            )
        ax.fill_between(x, y[:, 0], d.base.z, color=blue, alpha=0.08)
        ax.scatter(x, y[:, 0], color=teal, s=12)
        if d.needed and d.needed <= x[-1] and d.needed > 1:
            z = d.c.target * d.base.z / 100
            ax.vlines(d.needed, 0, z, color=purple, ls=":", lw=1.4)
            ax.scatter([d.needed], [z], s=56, marker="D", color=purple, zorder=6)
            if not small:
                ax.annotate(
                    f"{d.c.target:g}% at ×{d.needed:.2f}",
                    (d.needed, z),
                    xytext=(-9, -26),
                    textcoords="offset points",
                    ha="right",
                    color=purple,
                    fontsize=font,
                )
        k = j if j >= 0 else int(np.argmin(abs(x - d.c.factor)))
        ax.axvline(x[k], color=sub, ls=":", lw=1.2)
        ax.scatter(x[k], y[k, 0], s=76, color=amber, edgecolor=bg, zorder=7)
        ax.set_ylim(
            bottom=max(0, y[:, 0].min() - 0.14 * d.base.z),
            top=max(0.1, d.base.z * 1.09),
        )
        axes("Background MC multiplier   ·   fixed luminosity", "Expected Z")
        legend(2 if small else 4)
    if m == 1:
        xx = np.arange(1, d.count + 1)
        eff = d.neff * d.c.factor
        raw = d.raw.sum(axis=1) * d.c.factor
        if j >= 0:
            ax.axvspan(j + 0.55, j + 1.45, color=purple, alpha=0.13)
        if max(raw) / min(eff) > 15:
            ax.set_yscale("log")
        ax.bar(xx, raw, width=0.73, color=blue, alpha=0.32, label="Raw × factor")
        ax.bar(
            xx,
            eff,
            width=0.46,
            color=[pink if t else teal for t in d.below],
            label="Effective B",
        )
        if d.c.minimum:
            ax.axhline(d.c.minimum, color=amber, ls="--", lw=1.6, label="Search floor")
        if d.count <= 18:
            ax.set_xticks(xx)
        else:
            ax.xaxis.set_major_locator(MaxNLocator(10, integer=True))
        axes("Fitted bin    ·    pink below floor", "Background MC events")
        legend(3)
    if m == 2:
        xx = np.arange(4)
        if j >= 0:
            ax.axvspan(j - 0.43, j + 0.43, color=purple, alpha=0.12)
        f = d.fits
        bottom = np.zeros(4)
        for values, col, label in [
            ([sum(d.base.terms), *[sum(t.poisson) for t in f]], blue, "Data"),
            ([d.base.penalty, *[t.penalty for t in f]], purple, "Systematics"),
            ([0, *[sum(t.aux) for t in f]], teal, "MC constraint"),
        ]:
            ax.bar(xx, values, bottom=bottom, width=0.57, color=col, label=label)
            bottom += values
        for i, t in enumerate(bottom):
            ax.text(
                i,
                t + max(bottom) * 0.035,
                f"{np.sqrt(t):.3f}σ",
                va="bottom",
                ha="center",
                color=fg,
                fontsize=font,
            )
        ax.set_ylim(0, max(0.1, max(bottom) * 1.2))
        ax.set_xticks(
            xx,
            ["Fixed MC", *METHODS]
            if not small
            else ["Fixed", "Process", "Poisson", "Gaussian"],
        )
        axes("Same selection and edges", "Discovery statistic q₀")
        legend(3)
    if m == 3:
        xx = np.arange(1, len(d.candidates) + 1)
        yy = [t.z for t in d.candidates]
        ax.plot(xx, d.front_ref, "s--", color=blue, label="Fixed MC", ms=4)
        ax.plot(xx, yy, "o-", color=teal, label="BB process", lw=2, ms=5)
        ax.scatter(
            [d.recommended + 1],
            [yy[d.recommended]],
            color=amber,
            s=76,
            label="Suggested",
            zorder=5,
        )
        if j >= 0:
            ax.axvline(j + 1, ls=":", color=sub)
        ax.set_xticks(xx)
        ax.set_ylim(bottom=0)
        axes("Number of fitted bins", "Expected Z")
        legend(3)
    if m == 4:
        t = v.cal or d.toys
        if t is None:
            ax.text(
                0.5,
                0.5,
                "Set a nonzero toy count and supply a signal.",
                transform=ax.transAxes,
                color=fg,
                ha="center",
            )
        else:
            n = len(t.null)
            g = np.linspace(
                0, max(4, np.quantile(t.alt, 0.998) * 1.05, t.expected * 1.1), 120
            )
            ax.plot(g, ndtr(-g), ls="--", lw=1.7, label="Asymptotic H₀", color=purple)
            for sample, c, name in [
                (t.null, blue, "H₀ toys"),
                (t.alt, teal, "H₁ toys"),
            ]:
                y = (n - np.searchsorted(np.sort(sample), g, side="right")) / n
                ax.step(
                    g,
                    np.where(y > 0, y, np.nan),
                    where="post",
                    color=c,
                    label=name,
                    lw=2,
                )
            ax.axvline(t.expected, ls=":", color=amber, lw=1.8, label="Asimov")
            if j >= 0:
                ax.axvline(t.tails[j][0], color=sub, lw=1, ls="--")
            ax.set_yscale("log")
            ax.set_ylim(0.5 / n, 1.4)
            ax.set_xlim(0, max(5.1, g[-1]))
            axes(
                "Threshold on √q₀   ·   "
                + ("full model" if v.cal else "Poisson lite, MC only"),
                "Fraction above threshold",
            )
            legend(2 if small else 4)
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
