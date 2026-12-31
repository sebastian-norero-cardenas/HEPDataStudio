# SPDX-License-Identifier: GPL-3.0-only
"""Discrete search diagnostics with explicit reference and empirical precision."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import lee
from . import lee_io as io
from . import observed as ob
from .plot_legend import above_axes

MODES = (
    "Local vs global",
    "Max q₀",
    "Tail probability",
    "Trial factor",
    "Correlation",
    "Tables",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    active: int = -1
    engine: int = -1
    metric: int = 0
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
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    ax.spines[:].set_visible(False)
    small = (fig.get_figwidth() < 7.6 or fig.get_figheight() < 3.9) and not paper
    font = 8 if small else 10
    ax.tick_params(colors=sub, labelsize=font, length=0, pad=6)
    ax.set_axisbelow(True)
    m = v.mode
    j = v.active
    e = d.ensembles[v.engine]
    x = np.array(d.x)
    z = np.asarray(d.grid)
    k = d.winner
    ax.yaxis.offsetText.set_color(sub)
    ax.xaxis.offsetText.set_color(sub)
    ax.yaxis.set_major_locator(MaxNLocator(5))
    if m != 4:
        ax.grid(axis="y", color=grid, lw=0.9)
    fig.subplots_adjust(
        left=0.16 if small else 0.11,
        right=0.95,
        top=0.79 if paper or small else 0.85,
        bottom=0.25 if small else 0.16,
    )
    name = lee.METHODS[e.method]
    if paper:
        fig.suptitle(
            "Global significance    /    "
            + MODES[m].replace("&", "and")
            + "    ·    "
            + ob.STATES[d.r.r.state],
            fontsize=14,
            y=0.99,
            color=fg,
        )
        fig.text(
            0.5,
            0.925,
            f"{d.count} tests    ·    {d.r.t.lumi:g} fb⁻¹    ·    {d.r.r.source or 'Design'}    ·    "
            + (f"{name}  /  {e.n:,} draws" if m != 4 else "Gaussian scores"),
            ha="center",
            color=sub,
        )

    def axes(a, b):
        ax.set_xlabel(a, color=fg, fontsize=font, labelpad=8)
        ax.set_ylabel(b, color=fg, fontsize=font, labelpad=8)

    def legend(n):
        above_axes(ax, n, font, fg, small, spacing=1.0)

    def ticks():
        if d.count <= 12:
            ax.set_xticks(x, [f"{a:g}" for a in x] if d.r.c.axis else [d.names[0]])
        if d.count == 1:
            ax.set_xlim(x[0] - 0.5, x[0] + 0.5)
        else:
            ax.margins(x=0.045)

    def marker(x):
        ax.axvline(x, color=sub, lw=1.2, ls=":", zorder=0)

    def prob(upper=1.12):
        ax.set_yscale("log")
        ax.set_ylim(bottom=min(0.01, max(1.0e-9, 0.55 / e.n)), top=upper)

    if m == 0:
        ticks()
        if j < 0:
            j = k
        marker(x[j])
        if d.opened:
            local = np.array([lee.ndtr(-np.sqrt(q)) for q in d.observed])
            globalp = np.asarray([p.p for _, p in e.points])
            hi = np.asarray([p.high for _, p in e.points])
            lo = np.asarray([p.low for _, p in e.points])
            if v.metric:
                local = np.sqrt(d.observed)
                globalp = np.asarray([p.z for _, p in e.points], float)
                lo = np.asarray([p.zlow for _, p in e.points], float)
                hi = np.asarray([p.zhigh for _, p in e.points], float)
                ax.axhline(0, color=sub, lw=1.0)
            else:
                bottom = max(1.0e-12, min(0.01, 0.5 / e.n, min(local) * 0.6))
                ax.set_yscale("log")
                ax.set_ylim(bottom, 1.35)
                globalp = np.where(globalp > 0, globalp, np.nan)
                lo = np.maximum(bottom, lo)
                for q, h in [(1, "1σ"), (2, "2σ"), (3, "3σ")]:
                    val = lee.ndtr(-q)
                    if val > bottom:
                        ax.axhline(val, color=grid, lw=1.3, ls="--")
                        ax.text(
                            1.01,
                            val,
                            h,
                            transform=ax.get_yaxis_transform(),
                            color=sub,
                            fontsize=font - 1,
                            va="center",
                        )
            ax.fill_between(x, lo, hi, color=amber, alpha=0.15, lw=0)
            ax.plot(
                x, local, "o-", color=teal, lw=2.35, ms=6, label="Local · asymptotic"
            )
            ax.plot(x, globalp, "o-", color=amber, lw=2.25, ms=6, label="Global · scan")
            ax.scatter(
                x[k],
                local[k],
                edgecolor=fg,
                facecolor=teal,
                s=103,
                zorder=6,
                lw=1.6,
                label="Peak",
            )
            if np.isfinite(globalp[j]):
                ax.scatter(
                    x[j], globalp[j], s=64, edgecolor=fg, facecolor=amber, zorder=6
                )
            axes(
                "Signal mass [GeV]" if d.r.c.axis else "Signal hypothesis",
                "Significance [σ]" if v.metric else "Tail probability",
            )
            legend(3)
        else:
            ax.bar(
                x,
                e.frequency / e.n,
                width=0.64 * (min(np.diff(x)) if len(x) > 1 else 1),
                color=teal,
                alpha=0.8,
                label="Background trials",
            )
            axes(
                "Signal mass [GeV]" if d.r.c.axis else "Signal hypothesis",
                "Peak frequency",
            )
            legend(1)
    if m == 1:
        rows = io.histogram(e)
        bins = np.array([r[0] for r in rows] + [rows[-1][1]])
        yy = np.asarray([r[2] / e.n for r in rows])
        ax.bar(
            bins[:-1] ** 2,
            yy,
            width=np.diff(bins**2) * 0.96,
            align="edge",
            color=blue,
            alpha=0.84,
            label="All maxima",
        )
        mx = e.maximum[e.maximum >= d.q - 1e-8]
        tail = np.histogram(np.sqrt(mx), bins=bins)[0] / e.n
        ax.bar(
            bins[:-1] ** 2,
            tail,
            width=np.diff(bins**2) * 0.96,
            align="edge",
            color=amber,
            label="At or above",
        )
        ax.axvline(
            d.q, color=pink, ls="--", lw=1.7, label="Observed" if d.opened else "Design"
        )
        ax.set_xlim(0, max(bins[-1] ** 2, d.q * 1.05))
        ax.set_yscale("log")
        ax.set_ylim(0.5 / e.n, max(yy.max() * 2, 0.2))
        if j >= 0:
            ax.axvspan(bins[j] ** 2, bins[j + 1] ** 2, color=purple, alpha=0.16)
        axes("Maximum q₀   ·   equal steps in √q₀", "Fraction per bin")
        legend(3)
    if m in (2, 3):
        yy = np.array([row[0].p for row in e.curve])
        ylocal = np.array([row[1] / e.n for row in e.curve])
        base = lee.ndtr(-z)
        ind = -np.expm1(d.count * np.log1p(-base))
        ax.axvline(d.z, color=pink, lw=1.5, ls=":")
        if j >= 0 and j != d.selected:
            marker(z[j])
        if m == 2:
            prob()
            ax.fill_between(
                z,
                np.maximum(0.5 / e.n, [t[0].low for t in e.curve]),
                [t[0].high for t in e.curve],
                color=amber,
                alpha=0.18,
            )
            ax.plot(
                z, np.where(yy > 0, yy, np.nan), lw=2.3, color=amber, label="Global"
            )
            ax.plot(z, base, lw=1.9, color=teal, label="Local asym.")
            if v.compare:
                ax.plot(z, ind, lw=1.6, color=purple, ls="--", label="Independent")
                if e.method:
                    ax.plot(
                        z,
                        [t[0].p or np.nan for t in d.ensembles[0].curve],
                        ls=":",
                        color=blue,
                        lw=2,
                        label="Gaussian",
                    )
            if e.tail.p:
                ax.scatter(d.z, e.tail.p, s=57, color=amber, edgecolor=fg, zorder=5)
            axes("Threshold √q₀   [σ]", "Tail probability")
        else:
            factor = np.divide(
                yy,
                ylocal,
                out=np.full_like(yy, np.nan),
                where=(ylocal * e.n >= 10) & (z > 0),
            )
            ax.plot(z, factor, color=amber, lw=2.3, label="Global / local")
            if v.compare:
                ax.plot(
                    z, ind / base, color=purple, lw=1.7, ls="--", label="Independent"
                )
            ax.axhline(d.count, color=teal, ls=":", lw=1.7, label="Test count")
            if e.factor and e.local.hits >= 10:
                ax.scatter(d.z, e.factor, s=57, color=amber, edgecolor=fg, zorder=5)
            ax.set_ylim(bottom=0)
            axes("Threshold √q₀   [σ]", "Trial factor")
        ax.set_xlim(0, max(z) * 1.01)
        legend(4)
    if m == 4:
        im = ax.imshow(
            d.corr,
            vmin=-1,
            vmax=1,
            cmap="RdBu_r",
            aspect="auto",
            interpolation="nearest",
        )
        ticks = np.arange(d.count)
        labels = [f"{a:g}" for a in x] if d.r.c.axis else ["1"]
        ax.set_xticks(ticks, labels)
        ax.set_yticks(ticks, labels)
        if d.count <= 12 and not small:
            for i, row in enumerate(d.corr):
                for k, val in enumerate(row):
                    ax.text(
                        k,
                        i,
                        f"{val:.2f}",
                        ha="center",
                        va="center",
                        fontsize=font - 1,
                        color="white" if abs(val) > 0.58 else "#122438",
                    )
        if j >= 0:
            ax.axhspan(j - 0.48, j + 0.48, facecolor="none", edgecolor=amber, lw=1.7)
        bar = fig.colorbar(im, ax=ax, fraction=0.042, pad=0.025)
        bar.ax.tick_params(colors=sub, labelsize=font)
        bar.outline.set_visible(False)
        axes(
            "Mass [GeV]    /    signed score correlation"
            if d.r.c.axis
            else "Single hypothesis",
            "",
        )
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
