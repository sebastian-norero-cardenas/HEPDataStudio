# SPDX-License-Identifier: GPL-3.0-only
"""Scientific plots used by Qt and the vector exporter."""

from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import nuisance as nu
from . import unfold as u

MODES = (
    "Spectrum",
    "Control",
    "Templates",
    "Pulls",
    "Impacts",
    "Errors",
    "Covariance",
    "Tables",
)
TITLES = (
    "Unfolded spectrum",
    "Auxiliary measurement",
    "Control templates",
    "Nuisance estimates",
    "Profiled impacts",
    "Unfolded uncertainty",
    "Covariance explorer",
    "Study tables",
)
METRICS = ("Integrated yield", "Mass centroid")
MATRICES = (
    "Post-fit correlation",
    "Prior correlation",
    "Post-fit covariance",
    "Unfolded correlation",
    "Statistical covariance",
    "Systematic covariance",
    "Joint covariance",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    source: int = 0
    metric: int = 0
    matrix: int = 0
    compare: bool = True


def matrix(d, i):
    a = d.ctrl
    return (u.correlation(a.cov), a.prior, a.cov, d.corr, d.stat, d.syst, d.total)[i]


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    bg, fg, sub, grid, teal, gold, lav, sky, rose = (
        (
            "#ffffff",
            "#152746",
            "#465b73",
            "#e2e9f1",
            "#008372",
            "#ac5900",
            "#6943bf",
            "#2271a9",
            "#c53454",
        )
        if light or paper
        else (
            "#111520",
            "#f2f4ff",
            "#b4c3de",
            "#28354c",
            "#5be4c9",
            "#ffbd69",
            "#bca2ff",
            "#7dbdff",
            "#ff829d",
        )
    )
    fig.set_facecolor(bg)
    m = v.mode
    b, a = d.base, d.ctrl
    small = not paper and (fig.get_figwidth() < 7.2 or fig.get_figheight() < 3.75)
    size = 8 if small else 10
    fig.subplots_adjust(
        left=(0.205 if m in (3, 4) else 0.155)
        if small
        else (0.178 if m in (3, 4) else 0.115),
        right=0.946,
        top=0.77 if paper or small else 0.85,
        bottom=0.215 if small else 0.145,
    )
    if paper:
        fig.suptitle("Systematics    /    " + TITLES[m], color=fg, fontsize=16, y=0.985)
        title = (
            b.src.name
            + "    ·    "
            + u.METHODS[b.c.method]
            + "    ·    "
            + (
                "Prior only"
                if not a.active
                else "Joint templates"
                if a.corners is not None and d.c.joint
                else "Separate templates"
            )
        )
        if m == 2:
            title += "    ·    " + nu.LABELS[v.source]
        if m == 6:
            title += "    ·    " + MATRICES[v.matrix]
        fig.text(0.5, 0.90, title, color=sub, fontsize=10, ha="center")

    def style(ax, xlabel="", ylabel="", vertical=False):
        ax.set_facecolor(bg)
        ax.tick_params(colors=sub, labelsize=size, length=3)
        ax.set_xlabel(xlabel, color=fg, fontsize=size)
        ax.set_ylabel(ylabel, color=fg, fontsize=size)
        ax.set_axisbelow(True)
        ax.grid(axis="x" if vertical else "y", color=grid, lw=0.65)
        ax.yaxis.get_offset_text().set_color(sub)
        ax.xaxis.get_offset_text().set_color(sub)
        for sp in ax.spines.values():
            sp.set_visible(False)

    def legend(ax, n):
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.01, 1, 0.1),
            ncol=n,
            mode="expand",
            borderaxespad=0,
            frameon=False,
            fontsize=size - 1 if small else size,
            labelcolor=fg,
            handlelength=1.65,
            columnspacing=1,
        )

    def stairs(Y, name, color, ls="-", lw=2):
        ax.stairs(Y, e, baseline=None, label=name, color=color, lw=lw, ls=ls)

    if m in (0, 1, 2):
        gs = fig.add_gridspec(2, 1, height_ratios=[3, 1], hspace=0.10)
        ax = fig.add_subplot(gs[0])
        residual = fig.add_subplot(gs[1], sharex=ax)
        e = b.edges if m == 0 else a.edges
        x = (e[1:] + e[:-1]) * 0.5
        style(ax, "", "Events / bin")
        style(
            residual,
            "Mass [GeV]",
            "Δ events" if not m else "Residual" if m == 1 else "Ratio",
        )
        ax.tick_params(labelbottom=False)
        ax.set_xlim(e[0], e[-1])
        if m == 0:
            if v.compare:
                ax.stairs(b.x, e, fill=True, color=lav, alpha=0.18)
                stairs(b.x, "Pre-fit", lav, "--", 1.7)
            if b.test:
                stairs(b.truth, "Held-out truth", fg, ":", 2)
            ax.fill_between(
                e,
                np.r_[d.x - d.sd, d.x[-1] - d.sd[-1]],
                np.r_[d.x + d.sd, d.x[-1] + d.sd[-1]],
                step="post",
                color=teal,
                alpha=0.21,
            )
            stairs(d.x, "Post-fit ± σ" if a.active else "Prior ± σ", teal)
            diff = d.x - b.truth if b.test else d.refold - b.y
        elif m == 1:
            stairs(a.nom, "Pre-fit", lav, "--", 1.7)
            stairs(a.post, "Post-fit", teal)
            ax.errorbar(
                x,
                a.y,
                yerr=np.sqrt(a.y),
                color=fg,
                fmt="o",
                ms=3,
                lw=0.9,
                label="Control",
            )
            diff = (a.y - a.post) / np.sqrt(a.post)
        else:
            down, up = a.updown[v.source]
            stairs(down, "−1σ", sky, "--")
            stairs(a.nom, "Nominal", fg, ":")
            stairs(up, "+1σ", gold)
            for y, color in ((down, sky), (up, gold)):
                residual.stairs(y / a.nom, e, baseline=None, color=color, lw=1.5)
            residual.axhline(1, color=sub, lw=0.9)
        if m != 2:
            residual.bar(
                x, diff, width=0.85 * np.diff(e), color=np.where(diff >= 0, teal, rose)
            )
            residual.axhline(0, color=sub, lw=0.8)
        residual.yaxis.set_major_locator(MaxNLocator(3))
        legend(ax, len(ax.get_legend_handles_labels()[0]))
        return ax
    ax = fig.add_subplot(111)
    if m == 3:
        style(ax, "Standardized nuisance coordinate", vertical=True)
        p = np.arange(4)
        for val in (-1, 0, 1):
            ax.axvline(val, color=sub, alpha=0.5, ls=":" if val else "-", lw=0.9)
        ax.errorbar(
            np.zeros(4),
            p + 0.12,
            xerr=np.ones(4),
            fmt="o",
            ms=4,
            capsize=4,
            lw=2,
            label="Prior",
            color=lav,
        )
        ax.errorbar(
            a.z,
            p - 0.12,
            xerr=a.sigma,
            fmt="o",
            ms=5,
            capsize=5,
            lw=2,
            label="Fit" if a.active else "Unchanged",
            color=teal,
        )
        ax.set_yticks(p, nu.LABELS)
        ax.set_ylim(3.5, -0.5)
        span = max(1.35, max(abs(a.z) + a.sigma) * 1.15)
        ax.set_xlim(-span, span)
        legend(ax, 2)
    elif m == 4:
        values = d.impacts[:, :, v.metric] * (1000 if v.metric else 1)
        order = np.argsort(-np.max(abs(values), axis=1))
        style(
            ax, "Δ centroid [MeV]" if v.metric else "Δ unfolded events", vertical=True
        )
        for j, lab, color in ((0, "Fix at −1σ", sky), (1, "Fix at +1σ", gold)):
            vec = values[order, j]
            idx = np.arange(4) + (j - 0.5) * 0.33
            ax.barh(idx, vec, height=0.29, color=color, label=lab)
            for val, y in zip(vec, idx, strict=True):
                ax.text(
                    val + (0.02 if val >= 0 else -0.02) * np.max(abs(values)),
                    y,
                    f"{val:+.2f}",
                    ha="left" if val >= 0 else "right",
                    va="center",
                    color=fg,
                    fontsize=size - 1,
                )
        span = max(0.001, np.max(abs(values)) * (1.46 if small else 1.27))
        ax.set_xlim(-span, span)
        ax.axvline(0, color=sub, lw=0.9)
        ax.set_yticks(np.arange(4), [nu.LABELS[i] for i in order])
        ax.set_ylim(3.55, -0.55)
        legend(ax, 2)
    elif m == 5:
        e = b.edges
        style(ax, "Mass [GeV]", "σ  [events]")
        for V, name, col, ls in [
            (d.stat, "Statistical", lav, "--"),
            (d.syst, "Systematic", gold, ":"),
            (d.total, "Joint", teal, "-"),
        ]:
            stairs(np.sqrt(V.diagonal()), name, col, ls)
        ax.set_xlim(e[0], e[-1])
        ax.set_ylim(bottom=0)
        legend(ax, 3)
    elif m == 6:
        V = matrix(d, v.matrix)
        n = len(V)
        style(
            ax, "" if v.matrix < 3 else "Bin index", "" if v.matrix < 3 else "Bin index"
        )
        ax.grid(False)
        limit = 1 if v.matrix in (0, 1, 3) else max(1e-10, np.max(abs(V)))
        cmap = LinearSegmentedColormap.from_list("rel", [rose, grid, teal])
        image = ax.imshow(
            V,
            origin="upper",
            vmin=-limit,
            vmax=limit,
            cmap=cmap,
            interpolation="nearest",
        )
        if n <= 8:
            for i, j in np.ndindex(V.shape):
                ax.text(
                    j,
                    i,
                    f"{V[i, j]:.3g}",
                    ha="center",
                    va="center",
                    color="#101624"
                    if not (paper or light) and abs(V[i, j]) > 0.5 * limit
                    else fg,
                    fontsize=size,
                )
        loc = np.arange(0, n, max(1, int(np.ceil(n / 10))))
        labels = nu.LABELS if v.matrix < 3 else loc + 1
        ax.set_xticks(loc, labels, rotation=22 if v.matrix < 3 else 0)
        ax.set_yticks(loc, labels)
        bar = fig.colorbar(image, ax=ax, pad=0.05, aspect=26)
        bar.outline.set_visible(False)
        bar.ax.tick_params(colors=sub, labelsize=size)
        bar.ax.yaxis.get_offset_text().set_color(sub)
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=185, bbox_inches="tight", pad_inches=0.18)
