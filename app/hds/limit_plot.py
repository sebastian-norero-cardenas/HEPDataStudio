# SPDX-License-Identifier: GPL-3.0-only
"""Pointwise expected limits and diagnostics in Qt and vector exports."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import limits as lm

MODES = ("Brazil plot", "CL curves", "Impact", "Bin fit", "Toys", "Tables")


@dataclass(frozen=True)
class View:
    mode: int = 0
    active: int = -1
    unit: int = 0
    other: bool = True
    full: bool = False


def draw(fig, r, v, light=False, paper=False):
    fig.clear()
    pale = paper or light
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
        if pale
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
    green, yellow, med = (
        ("#46b877", "#f9d365", "#183345") if pale else ("#49d383", "#f4c860", "#142739")
    )
    c = r.c
    t = r.t
    fig.set_facecolor(bg)
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    small = (fig.get_figwidth() < 7 or fig.get_figheight() < 3.8) and not paper
    font = 8 if small else 10
    m = v.mode
    j = v.active
    u = v.unit
    level = f"{c.level}%"
    mode = lm.MODES[c.method]
    unit = lm.UNITS[u]
    k = t.coeff[u]
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=sub, labelsize=font, length=0, pad=6)
    ax.set_axisbelow(True)
    ax.grid(axis="x" if m == 2 else "y", color=grid, lw=0.9)
    ax.yaxis.offsetText.set_color(sub)
    ax.xaxis.offsetText.set_color(sub)
    if m != 2:
        ax.yaxis.set_major_locator(MaxNLocator(5))
    fig.subplots_adjust(
        left=(0.34 if small else 0.265) if m == 2 else (0.155 if small else 0.11),
        right=0.956,
        top=0.77 if paper or small else 0.86,
        bottom=0.24 if small else 0.155,
    )
    if paper:
        fig.suptitle(
            "Expected exclusion    /    "
            + MODES[m]
            + "    ·    "
            + mode
            + "   "
            + level,
            fontsize=14,
            y=0.99,
            color=fg,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.925,
            f"{t.name}   ·   {t.lumi:g} fb⁻¹   ·   {len(t.b)} bins   ·   {r.d.r.d.r.cfg.origin}",
            ha="center",
            color=sub,
            fontsize=10,
            parse_math=False,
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
            columnspacing=0.95,
            borderaxespad=0,
        )

    if m == 0:
        pts = r.scan
        x = np.array([p.x for p in pts])
        scale = np.array([p.coeff[u] for p in pts])
        y = np.asarray([p.bands for p in pts], float) * scale[:, None]
        ax.fill_between(
            x, y[:, 0], y[:, 4], color=yellow, alpha=0.86, lw=0, label="±2σ"
        )
        ax.fill_between(x, y[:, 1], y[:, 3], color=green, alpha=0.96, lw=0, label="±1σ")
        ax.plot(
            x,
            y[:, 2],
            "o--",
            color=med if np.isfinite(y[:, [1, 3]]).all() else fg,
            lw=2,
            ms=4,
            label=mode + " median",
            markeredgecolor=fg,
            markeredgewidth=0.7,
        )
        if v.other:
            ax.plot(
                x,
                np.asarray([p.other for p in pts], float) * scale,
                color="#6a318b" if pale else "#8438c3",
                ls="-.",
                lw=2,
                label=lm.MODES[1 - c.method],
            )
        if np.nanmax(y) > min(scale) * 0.5 and np.nanmax(y) < max(scale) * 4:
            ax.plot(x, scale, ls=":", lw=2, color=pink, label="μ = 1")
        if not c.axis:
            ax.set_xscale("log")
            ticks = np.unique([x[0], x[len(x) // 4], t.lumi, x[3 * len(x) // 4], x[-1]])
            if len(ticks) > 3 and min(np.diff(np.log(ticks))) < 0.1 * np.log(
                x[-1] / x[0]
            ):
                ticks = np.array([x[0], x[-1]])
            ax.set_xticks(ticks, [f"{a:.4g}" for a in ticks])
            ax.minorticks_off()
        else:
            if len(x) <= 10:
                ax.set_xticks(x, [f"{a:.5g}" for a in x], rotation=30 if small else 0)
        if j < 0:
            j = r.selected
        ax.axvline(x[j], ls=":", color=sub, lw=1.3)
        ax.scatter(x[j], y[j, 2], s=72, color=fg, edgecolor=med, zorder=5)
        ax.margins(x=0.025)
        ax.set_ylim(bottom=0, top=max(0.01, np.nanmax(y) * 1.13))
        axes(
            "Signal mass [GeV]" if c.axis else "Integrated luminosity [fb⁻¹]",
            level + " upper limit   /   " + unit,
        )
        legend(3 if small else 5)
    if m == 1:
        x = np.array(r.mu_grid) * k
        for h, col in [(0, teal), (1, purple)]:
            ax.plot(
                x,
                [lm.expected(a.z, h) for a in r.test],
                color=col,
                lw=2,
                label=lm.MODES[h],
            )
            value = r.sets[c.level, h][2]
            if value is not None:
                ax.scatter(value * k, 1 - c.level / 100, color=col, s=55, zorder=5)
        ax.axhline(
            1 - c.level / 100,
            ls="--",
            lw=1.4,
            color=amber,
            label=f"α = {1 - c.level / 100:.2g}",
        )
        if j >= 0:
            ax.axvline(x[j], ls=":", color=sub)
        ax.set_yscale("log")
        ax.set_ylim(0.001, 1.2)
        ax.set_xlim(0, x[-1])
        axes("Tested " + unit, "Expected confidence ratio")
        legend(3)
    if m == 2:
        yy = np.arange(len(r.impact))
        x = np.array([v[1] for v in r.impact], float) * k
        ax.barh(yy, x, 0.52, color=[teal] + [blue, purple, blue, purple, amber, sub])
        if j >= 0:
            ax.axhspan(j - 0.42, j + 0.42, lw=0, color=purple, alpha=0.12)
        ax.axvline(x[0], color=teal, ls=":", lw=1.35)
        labels = [x[0] for x in r.impact]
        if small:
            labels = [
                "Applied",
                "Fix S syst.",
                "Fix B syst.",
                "Fix S MC",
                "Fix B MC",
                "Fix all MC",
                "Data only",
            ]
        ax.set_yticks(yy, labels)
        ax.invert_yaxis()
        ax.set_xlim(0, np.nanmax(x) * 1.31)
        for i, value in enumerate(x):
            if np.isfinite(value):
                ax.annotate(
                    f"{value:.4g}",
                    (value, i),
                    xytext=(6, 0),
                    textcoords="offset points",
                    va="center",
                    color=fg,
                    fontsize=font,
                )
        axes("Median upper limit   /   " + unit, "")
    if m == 3:
        x = np.arange(len(t.b)) + 1
        if j >= 0:
            ax.axvspan(j + 0.54, j + 1.46, color=purple, alpha=0.1)
        ax.bar(x, t.b, width=0.7, color=blue, alpha=0.55, label="Asimov B")
        ax.bar(
            x,
            r.mu * t.s,
            bottom=t.b,
            width=0.7,
            color=amber,
            alpha=0.92,
            label="Tested signal",
        )
        ax.plot(
            x, r.p.fitted, "o", color=teal, markeredgecolor=bg, ms=7, label="Fitted S+B"
        )
        if len(x) <= 16:
            ax.set_xticks(x)
        else:
            ax.xaxis.set_major_locator(MaxNLocator(10, integer=True))
        axes(f"Bin   ·   tested μ = {r.mu:.4g}", "Expected events")
        legend(3)
    if m == 4:
        toy = r.joint if v.full else r.fast
        if toy is None:
            ax.text(
                0.5,
                0.5,
                "Enable pseudoexperiments to see the calibration.",
                transform=ax.transAxes,
                color=fg,
                ha="center",
            )
        else:
            n = len(toy.b)
            x = np.linspace(0, max(1, 2 * toy.q, np.quantile(toy.b, 0.999)), 150)
            for arr, color, name in [
                (toy.b, blue, "B toys"),
                (toy.sb, teal, "S+B toys"),
            ]:
                y = (n - np.searchsorted(np.sort(arr), x, side="left")) / n
                ax.step(
                    x,
                    np.where(y > 0, y, np.nan),
                    where="post",
                    color=color,
                    label=name,
                    lw=2,
                )
            ax.axvline(toy.q, color=amber, ls="--", label="Asimov")
            ax.set_yscale("log")
            ax.set_ylim(0.5 / n, 1.4)
            axes(
                f"Upper-limit qμ   ·   μ = {toy.mu:.4g}   ·   "
                + ("joint model" if v.full else "fixed templates"),
                "Fraction at or above",
            )
            legend(3)
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
