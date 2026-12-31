# SPDX-License-Identifier: GPL-3.0-only
"""Signed spectra and covariance of their difference. Same arrays on paper and screen."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator


def label(value):
    display = {
        "m_tt_GeV": "Top pair mass  [GeV]",
        "mass_GeV": "Mass  [GeV]",
        "jet_pt_GeV": "Jet transverse momentum  [GeV]",
        "shift_GeV": "Shifted mass  [GeV]",
    }
    if value in display:
        return display[value]
    return value.replace("_GeV", "  [GeV]").replace("_", " ")[:58]


def draw(fig, r, matrix=False, light=False, paper=False):
    fig.clear()
    bg, fg, sub, grid, a, b, neg = (
        ("#ffffff", "#192744", "#455674", "#dee6f1", "#00766e", "#6045b0", "#bb385a")
        if light or paper
        else (
            "#111520",
            "#ecf3ff",
            "#adbad3",
            "#283145",
            "#54e3cd",
            "#b49aff",
            "#ff809f",
        )
    )
    fig.set_facecolor(bg)
    compact = not paper and fig.get_figwidth() < 6.7
    small = not paper and fig.get_figheight() < 3.65
    size = 8 if compact or small else 10
    cfg = r.cfg
    obs = label(cfg.observable)
    if cfg.alternate and cfg.alternate != cfg.observable:
        obs += "  /  " + label(cfg.alternate)

    def style(ax):
        ax.set_facecolor(bg)
        ax.tick_params(axis="both", labelsize=size, colors=sub, length=0, pad=5)
        ax.spines[:].set_visible(False)
        ax.xaxis.set_major_locator(MaxNLocator(5 if compact else 8))
        ax.yaxis.set_major_locator(MaxNLocator(3 if small else 5))
        ax.yaxis.offsetText.set_color(sub)
        ax.xaxis.offsetText.set_color(sub)

    fig.subplots_adjust(
        left=0.184 if compact else 0.12,
        right=0.962,
        top=0.87 if paper else 0.91,
        bottom=0.26 if small else 0.15,
        hspace=0.16,
    )
    if paper:
        fig.suptitle(
            "Covariance of B − A" if matrix else "Weighted event comparison",
            color=fg,
            fontsize=15,
            y=0.98,
        )
        fig.text(
            0.535,
            0.925,
            f"A   {cut(cfg, cfg.a)}       /       B   {cut(cfg, cfg.b)}       ·       {cfg.mode}   /   divisor {r.scale}",
            ha="center",
            color=sub,
            fontsize=9,
            parse_math=False,
        )
    if matrix:
        ax = fig.add_subplot()
        style(ax)
        v = r.cov[1:-1, 1:-1]
        lim = float(np.max(np.abs(v))) or 1
        cm = LinearSegmentedColormap.from_list("paired", [neg, bg, a])
        image = ax.imshow(
            v,
            origin="lower",
            extent=(0.5, cfg.bins + 0.5, 0.5, cfg.bins + 0.5),
            interpolation="nearest",
            cmap=cm,
            vmin=-lim,
            vmax=lim,
            aspect="auto",
        )
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_locator(MaxNLocator(7, integer=True))
        ax.set_xlabel("Bin j", color=fg, fontsize=size)
        ax.set_ylabel("Bin i", color=fg, fontsize=size)
        bar = fig.colorbar(image, ax=ax, pad=0.04, aspect=26)
        bar.ax.tick_params(labelsize=size, colors=sub)
        bar.ax.yaxis.offsetText.set_color(sub)
        bar.outline.set_visible(False)
        bar.set_label("Covariance   [" + cfg.unit + "²]", color=fg, fontsize=size)
        if cfg.bins <= 8:
            for i, j in np.ndindex(v.shape):
                ax.text(
                    j + 1,
                    i + 1,
                    f"{v[i, j]:.3g}",
                    color=bg if abs(v[i, j]) > 0.63 * lim else fg,
                    ha="center",
                    va="center",
                    fontsize=size,
                )
        return (ax,)
    top, bottom = fig.subplots(
        2, 1, sharex=True, gridspec_kw={"height_ratios": [1.8, 1]}
    )
    for ax in (top, bottom):
        style(ax)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=grid, linewidth=0.75)
        ax.axhline(0, color=sub, linewidth=0.7, alpha=0.75)
        ax.set_xlim(cfg.low, cfg.high)
    e = r.edges
    mid = e[:-1] + np.diff(e) * 0.5
    for side, color, key in [(r.left, a, "A"), (r.right, b, "B")]:
        v = side.y[1:-1]
        err = side.error[1:-1]
        top.stairs(v, e, color=color, linewidth=1.9, baseline=None, label=key)
        top.stairs(v + err, e, baseline=v - err, fill=True, alpha=0.17, color=color)
    top.legend(frameon=False, labelcolor=fg, loc="upper right", ncols=2, fontsize=size)
    top.set_ylabel(cfg.unit + " / bin", fontsize=size, color=fg)
    v = r.delta[1:-1]
    bottom.bar(
        mid,
        v,
        width=np.diff(e) * 0.88,
        color=[a if k >= 0 else neg for k in v],
        alpha=0.68,
    )
    bottom.errorbar(
        mid,
        v,
        r.error[1:-1],
        fmt=".",
        markersize=3,
        capsize=2 if len(v) < 45 else 0,
        color=fg,
        linewidth=0.95,
    )
    bottom.set_ylabel("B − A", color=fg, fontsize=size)
    bottom.set_xlabel(obs, color=fg, fontsize=size, labelpad=6, parse_math=False)
    bottom.yaxis.set_major_locator(MaxNLocator(3, prune="upper"))
    return top, bottom


def cut(cfg, t):
    return f"{cfg.cut} > {t:g}" if t is not None else "no added cut"


def save(path, r, matrix):
    fig = Figure(figsize=(9.6, 6.5))
    draw(fig, r, matrix, paper=True)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.16, dpi=180)
