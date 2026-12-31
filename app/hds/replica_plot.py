# SPDX-License-Identifier: GPL-3.0-only
"""Linked views of coherent member predictions, uncertainties and interval matrices."""

from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from .scale_plot import LABELS

TITLES = (
    "PDF uncertainty",
    "Replica distribution",
    "Correlation",
    "Covariance",
    "Bin predictions",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    band: int = 0
    scale: bool = False
    stat: bool = True
    member: int = 0
    slot: int = -1


def draw(fig, r, v, light=False, paper=False):
    fig.clear()
    bg, fg, sub, grid, mint, sky, amber, lav, neg = (
        (
            "#ffffff",
            "#162747",
            "#4b6180",
            "#dfe6ef",
            "#007463",
            "#147db0",
            "#b9620b",
            "#7854bf",
            "#bf3e66",
        )
        if light or paper
        else (
            "#111520",
            "#eef2ff",
            "#a6b4ca",
            "#2b374d",
            "#5de7c7",
            "#6ab5ff",
            "#ffca80",
            "#b296ff",
            "#fe809e",
        )
    )
    fig.set_facecolor(bg)
    compact = not paper and (fig.get_figwidth() < 6.8 or fig.get_figheight() < 3.6)
    size = 8 if compact else 10
    c = r.cfg
    unit = r.display
    f = r.factor
    obs = LABELS.get(c.observable, c.observable)
    band = "P16–84" if v.band else "Mean ± σ"
    if paper:
        cut = f"{c.cut} > {c.threshold:g}" if c.cut else "inclusive"
        fig.suptitle(
            f"{r.s.group}   /   {TITLES[v.mode]}",
            y=0.987,
            color=fg,
            fontsize=14,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.925,
            f"{r.members} replicas    ·    {cut}    ·    {r.count:,} events    ·    {r.s.mode} / {r.div:,}",
            ha="center",
            fontsize=9,
            color=sub,
            parse_math=False,
        )

    def style(ax):
        ax.set_facecolor(bg)
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(colors=sub, labelsize=size, length=0, pad=5)
        for axis in (ax.xaxis, ax.yaxis):
            axis.offsetText.set_color(sub)
        ax.use_sticky_edges = False

    fig.subplots_adjust(
        left=0.165 if compact else 0.119,
        right=0.96,
        bottom=0.235 if compact else 0.156,
        top=0.805 if paper else 0.82 if compact else 0.87,
        hspace=0.21,
    )

    def legend(ax):
        ax.legend(
            loc="lower center",
            bbox_to_anchor=(0.5, 1.008),
            ncols=6,
            handlelength=1.2,
            columnspacing=0.95 if not compact else 0.7,
            handletextpad=0.45,
            fontsize=size - 1 if compact else size,
            frameon=False,
            labelcolor=fg,
        )

    if v.mode in (2, 3):
        corr = v.mode == 2
        values = (r.corr if corr else r.cov / (f * f))[1:-2, 1:-2]
        vmax = 1 if corr else np.max(np.abs(values)) or 1
        # A neutral middle marks zero. Grey cells denote undefined correlation.
        bad = "#e6e9ef" if paper or light else "#394053"
        cm = LinearSegmentedColormap.from_list("PDF", [neg, bg, mint], N=257)
        cm.set_bad(bad)
        ax = fig.add_subplot()
        style(ax)
        extent = (0.5, c.bins + 0.5, 0.5, c.bins + 0.5)
        img = ax.imshow(
            values,
            origin="lower",
            extent=extent,
            interpolation="nearest",
            cmap=cm,
            vmin=-vmax,
            vmax=vmax,
            aspect="auto",
        )
        stride = max(1, int(np.ceil(c.bins / (7 if compact else 12))))
        ax.set_xticks(np.arange(1, c.bins + 1, stride))
        ax.set_yticks(np.arange(1, c.bins + 1, stride))
        ax.set_xlabel(
            "Bin j   ·   " + obs[:42], color=fg, fontsize=size, parse_math=False
        )
        ax.set_ylabel("Bin i", color=fg, fontsize=size)
        if c.bins <= (6 if compact else 10):
            for i, j in np.ndindex(values.shape):
                val = values[i, j]
                text = "—" if not np.isfinite(val) else f"{val:.2g}"
                ink = bg if abs(val) > 0.65 * vmax else fg
                ax.text(
                    j + 1,
                    i + 1,
                    text,
                    color=ink,
                    ha="center",
                    va="center",
                    fontsize=size,
                )
        cb = fig.colorbar(img, ax=ax, pad=0.035, aspect=24)
        cb.ax.tick_params(labelsize=size, colors=sub, length=0)
        cb.outline.set_visible(False)
        cb.ax.yaxis.offsetText.set_color(sub)
        cb.set_label(
            "Pearson ρ" if corr else f"Covariance  [{unit}²]", color=fg, fontsize=size
        )
        ax.set_title(
            "Grey = undefined"
            if corr and np.isnan(values).any()
            else f"{r.members} replicas   /   N − 1",
            color=sub,
            fontsize=size,
            pad=8,
        )
        return ax, None
    if v.mode == 1:
        ax = fig.add_subplot()
        style(ax)
        i = v.slot
        x = r.replicas[:, i] / f
        loc = r.mean[i] / f
        nominal = r.nom[i] / f
        a, b = [z[i] / f for z in r.limits(v.band)]
        k = min(30, max(4, round(np.sqrt(len(x)) * 1.6)))
        if np.ptp(x) == 0:
            pad = max(1, abs(loc)) * 0.02
            limits = (loc - pad, loc + pad)
        else:
            limits = None
        ax.axvspan(a, b, fc=sky, alpha=0.19, label=band)
        ax.hist(x, k, range=limits, color=mint, alpha=0.67, rwidth=0.91)
        ax.axvline(loc, color=mint, lw=2, label="Mean")
        ax.axvline(nominal, color=amber, lw=1.9, ls="--", label="Central")
        ax.scatter(x, np.zeros_like(x), marker="|", color=sky, s=48, zorder=5)
        if v.member:
            ax.axvline(x[v.member - 1], color=lav, lw=2, label=f"R{v.member}")
        ax.xaxis.set_major_locator(MaxNLocator(4 if compact else 7))
        ax.yaxis.set_major_locator(MaxNLocator(4 if compact else 6, integer=True))
        ax.set_xlabel(
            ("Integrated yield" if i == -1 else "Yield   /   " + r.interval(i))
            + "   ["
            + unit
            + "]",
            color=fg,
            fontsize=size,
        )
        ax.set_ylabel("Replicas", color=fg, fontsize=size)
        ax.grid(axis="y", color=grid, linewidth=0.7)
        legend(ax)
        return ax, None
    ax, low = fig.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [2.08, 1]})
    for part in (ax, low):
        style(part)
        part.grid(axis="y", color=grid, linewidth=0.7)
        part.yaxis.set_major_locator(MaxNLocator(3 if compact or part == low else 5))
    ax.tick_params(labelbottom=False)
    e = r.edges
    x = e[:-1] + np.diff(e) / 2
    if c.bins <= (5 if compact else 8):
        low.set_xticks(e)
    else:
        low.xaxis.set_major_locator(MaxNLocator(5 if compact else 8))
    inside = slice(1, -2)
    mean = r.mean[inside] / f
    nom = r.nom[inside] / f
    a, b = [z[inside] / f for z in r.limits(v.band)]

    def ribbon(plot, lo, hi, ink, title, opacity):
        plot.stairs(
            hi, e, baseline=lo, color=ink, alpha=opacity, fill=True, label=title
        )
        for z in (lo, hi):
            plot.stairs(z, e, baseline=None, color=ink, lw=0.85)

    if v.scale and r.scales:
        ribbon(
            ax,
            r.scales.lo[1:-1] / f,
            r.scales.hi[1:-1] / f,
            lav,
            f"Scale ×{c.points}",
            0.19,
        )
    ribbon(ax, a, b, sky, band, 0.37)
    ax.stairs(mean, e, baseline=None, color=mint, lw=2, label="Mean", zorder=4)
    if v.stat:
        ax.errorbar(
            x,
            nom,
            yerr=r.stat[inside] / f,
            fmt="none",
            color=fg,
            capsize=2,
            lw=0.9,
            label="MC ±1σ",
            zorder=5,
        )
    ax.plot(
        x,
        nom,
        "o",
        ms=3.9 if c.bins < 55 else 2,
        mec=bg,
        mew=0.4,
        mfc=amber,
        label="Central",
        zorder=6,
    )
    if v.member:
        current = r.y[v.member, inside] / f
        ax.stairs(current, e, baseline=None, color=neg, lw=1.5, label=f"R{v.member}")
    ax.axhline(0, color=sub, lw=0.7, alpha=0.6)
    ax.set_ylabel(unit + " / bin", color=fg, fontsize=size)
    ax.margins(y=0.1)
    valid = nom != 0
    for i in np.flatnonzero(~valid):
        low.axvspan(
            e[i], e[i + 1], hatch="///", facecolor=grid, edgecolor=sub, alpha=0.62
        )

    def relative(series):
        out = np.full_like(nom, np.nan)
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            np.divide(series - nom, np.abs(nom), out=out, where=valid)
            out *= 100
        out[~np.isfinite(out)] = np.nan
        return out

    low.axhline(0, color=amber, ls="--", lw=1)
    if valid.any():
        ribbon(low, relative(a), relative(b), sky, None, 0.3)
        low.stairs(relative(mean), e, baseline=None, color=mint, lw=1.45)
        if v.member:
            low.stairs(relative(current), e, baseline=None, color=neg, lw=1.3)
    else:
        low.text(
            0.5,
            0.5,
            "Zero central · relative shift undefined",
            transform=low.transAxes,
            color=fg,
            ha="center",
            fontsize=size,
        )
    low.margins(y=0.1)
    low.set_xlim(e[0], e[-1])
    low.set_ylabel("PDF Δ [%]", color=fg, fontsize=size)
    low.set_xlabel(obs[:54], color=fg, fontsize=size, parse_math=False)
    legend(ax)
    return ax, low


def save(path, r, v):
    fig = Figure(figsize=(9.8, 6.7))
    draw(fig, r, v, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.17)
