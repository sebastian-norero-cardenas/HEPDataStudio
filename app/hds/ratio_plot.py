# SPDX-License-Identifier: GPL-3.0-only
"""Cut response, differential spectra and ratios. Undefined bins stay open."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from .ratios import TITLES
from .scale_plot import LABELS


@dataclass(frozen=True)
class View:
    mode: int = 0
    mc: bool = True
    pdf: bool = True
    scale: bool = True
    quantiles: bool = False
    member: int = 0


def axis_unit(r, k):
    unit = "GeV" if r.cfg.observable.endswith("_GeV") else "unit x"
    return (
        "%",
        f"{r.display} / GeV" if unit == "GeV" else f"Density  [{r.display}]",
        "GeV⁻¹" if unit == "GeV" else "Density",
        "A / B",
        "Shape A / B",
    )[k]


def draw(fig, r, v, light=False, paper=False):
    fig.clear()
    white = light or paper
    bg, fg, sub, grid, mint, lav, blue, amber, red = (
        (
            "#ffffff",
            "#15263e",
            "#51617c",
            "#dfe6ee",
            "#037764",
            "#6f51be",
            "#086cbb",
            "#bd5000",
            "#bf3059",
        )
        if white
        else (
            "#111520",
            "#f0f4ff",
            "#aabbd3",
            "#2a374e",
            "#52e3c6",
            "#b59bff",
            "#70baff",
            "#ffc371",
            "#ff86a4",
        )
    )
    fig.set_facecolor(bg)
    m = v.mode
    c = r.cfg
    scan = m == 0
    compact = not paper and (fig.get_figwidth() < 7.1 or fig.get_figheight() < 3.9)
    double = m < 3 and (paper or fig.get_figheight() > 2.9)
    sz = 8 if compact else 10
    if paper:
        fig.suptitle(
            f"{r.s.name[:44]}    /    {TITLES[m]}",
            color=fg,
            fontsize=14,
            y=0.99,
            parse_math=False,
        )
        baseline = "inclusive" if c.reference is None else f"> {c.reference:g}"
        fig.text(
            0.5,
            0.926,
            f"{c.cut[:30]} > {c.threshold:g}     ·     Reference {baseline}     ·     {r.count:,} / {r.base:,} events     ·     {r.s.members} PDF replicas",
            fontsize=9,
            ha="center",
            color=sub,
            parse_math=False,
        )
    fig.subplots_adjust(
        left=0.156 if compact else 0.12,
        right=0.967,
        top=0.79 if paper else 0.829 if compact else 0.86,
        bottom=0.21 if compact else 0.15,
        hspace=0.17,
    )
    if double:
        ax, low = fig.subplots(
            2, 1, sharex=True, gridspec_kw={"height_ratios": [2.1, 1]}
        )
    else:
        ax = fig.add_subplot()
        low = None
    for a in [ax, low] if double else [ax]:
        a.set_facecolor(bg)
        a.spines[:].set_visible(False)
        a.set_axisbelow(True)
        a.grid(axis="y", color=grid, linewidth=0.7)
        a.tick_params(colors=sub, labelsize=sz, length=0, pad=5)
        a.xaxis.offsetText.set_color(sub)
        a.yaxis.offsetText.set_color(sub)
        a.yaxis.set_major_locator(MaxNLocator(3 if a is low else 5))
        a.xaxis.set_major_locator(MaxNLocator(5 if compact else 8))
        a.margins(y=0.1)
    x = r.thresholds if scan else r.locations
    axis = LABELS.get(c.cut if scan else c.observable, c.cut if scan else c.observable)

    def trace(a, y, col, name=None, lw=1.6, style="-", z=4):
        if scan:
            a.plot(x, y, color=col, label=name, lw=lw, ls=style, zorder=z)
        else:
            a.stairs(
                y,
                r.edges,
                baseline=None,
                color=col,
                label=name,
                lw=lw,
                ls=style,
                zorder=z,
            )

    def ribbon(a, lo, hi, color, alpha, label):
        if not np.isfinite(lo).any():
            return
        if scan:
            a.fill_between(x, lo, hi, color=color, alpha=alpha, label=label, lw=0)
        else:
            a.fill_between(
                np.repeat(r.edges, 2)[1:-1],
                np.repeat(lo, 2),
                np.repeat(hi, 2),
                color=color,
                alpha=alpha,
                label=label,
                lw=0,
            )

    def spectrum(a, idx, fac, legend=True):
        y = r.views[idx]
        central = y.central * fac
        if v.scale and r.s.scales:
            ribbon(
                a,
                y.low * fac,
                y.high * fac,
                lav,
                0.28,
                f"Scale ×{c.points}" if legend else None,
            )
            for curve in [y.low, y.high]:
                trace(a, curve * fac, lav, lw=0.8, z=2)
        if v.pdf and r.s.members:
            l, h = y.bounds(v.quantiles)
            ribbon(
                a,
                l * fac,
                h * fac,
                blue,
                0.4,
                ("PDF 16–84" if v.quantiles else "PDF ±σ") if legend else None,
            )
            trace(a, y.mean * fac, blue, lw=0.9, z=3)
        if v.mc and np.isfinite(central).any():
            a.errorbar(
                x,
                central,
                yerr=y.stat * fac,
                fmt="none",
                ecolor=fg,
                alpha=0.76,
                label="MC ±σ" if legend else None,
                elinewidth=0.85,
                capsize=1.8,
                zorder=3,
            )
        if not scan:
            for j in np.flatnonzero(~np.isfinite(central)):
                a.axvspan(
                    r.edges[j],
                    r.edges[j + 1],
                    facecolor=grid,
                    edgecolor=sub,
                    hatch="///",
                    alpha=0.63,
                )
        if idx in (1, 2):
            ref = r.ref_density if idx == 1 else r.ref_shape
            trace(a, ref[0] * fac, amber, "Reference", 1.5, "--")
        trace(a, central, mint, "Selected" if idx in (1, 2) else "Central", 2)
        if v.member:
            trace(
                a,
                y.y[v.member] * fac,
                red,
                r.labels[v.member][0] if legend else None,
                1.6,
            )
        if not np.isfinite(central).any():
            a.text(
                0.5,
                0.56,
                "Undefined denominator",
                color=fg,
                fontsize=sz + 1,
                ha="center",
                transform=a.transAxes,
                bbox={"edgecolor": "none", "facecolor": bg, "alpha": 0.9},
            )
        if idx == 4:
            a.axhline(1, ls=":", color=sub, lw=1)
        elif idx == 3 and np.isfinite(r.eff.central[r.index]):
            a.axhline(r.eff.central[r.index], ls=":", color=amber, lw=1.25)
        elif np.isfinite(central).any():
            a.axhline(0, color=sub, lw=0.8, alpha=0.75)

    fac = 100 if scan else 1 / r.factor if m == 1 else 1
    spectrum(ax, m, fac)
    ax.set_ylabel(
        ("Ratio  [%]" if r.signed else "Efficiency  [%]") if scan else axis_unit(r, m),
        color=fg,
        fontsize=sz,
    )
    if scan:
        ax.set_xlim(x[0], x[-1])
        if double:
            if v.mc:
                trace(low, 100 * r.eff.stat, fg, "MC", 1.3)
            if v.pdf and r.s.members:
                trace(low, 100 * r.eff.sd, blue, "PDF σ", 1.8)
            if v.scale and r.s.scales:
                diff = np.maximum(r.eff.high - r.eff.central, r.eff.central - r.eff.low)
                trace(low, 100 * diff, lav, "Max |Δ scale|", 1.6)
            if low.lines:
                low.legend(
                    loc="upper right",
                    fontsize=sz - 1,
                    ncols=3,
                    frameon=True,
                    edgecolor="none",
                    facecolor=bg,
                    labelcolor=fg,
                    handlelength=1.2,
                    columnspacing=0.8,
                )
            else:
                low.text(
                    0.5,
                    0.5,
                    "Select an uncertainty layer",
                    color=sub,
                    fontsize=sz,
                    transform=low.transAxes,
                    ha="center",
                )
            low.set_ylim(bottom=0)
            low.set_ylabel("Error  [pp]", color=fg, fontsize=sz)
        for a in [ax, low] if double else [ax]:
            a.axvline(c.threshold, color=amber, ls="--", lw=1.1)
        y = r.eff.central[r.index]
        if np.isfinite(y):
            ax.plot([c.threshold], [100 * y], "o", ms=6, color=amber, mec=bg, zorder=8)
            ax.text(
                0.97,
                0.8,
                f"{c.threshold:g}  →  {y * 100:.3f}%",
                ha="right",
                va="center",
                transform=ax.transAxes,
                color=amber,
                fontsize=sz + 1,
                weight="bold",
                bbox={"facecolor": bg, "alpha": 0.88, "edgecolor": "none", "pad": 3},
            )
    else:
        ax.set_xlim(c.low, c.high)
        if double:
            spectrum(low, m + 2, 1, False)
            low.set_ylabel("A / B" if m == 1 else "Shape A / B", color=fg, fontsize=sz)
    (low or ax).set_xlabel(axis[:52], color=fg, fontsize=sz, parse_math=False)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.016),
        ncols=6,
        handlelength=1.15,
        columnspacing=0.72,
        handletextpad=0.4,
        fontsize=sz - 1 if compact else sz,
        labelcolor=fg,
        frameon=False,
    )
    return ax, low


def save(path, r, v):
    fig = Figure(figsize=(10, 6.8))
    draw(fig, r, v, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.16)
