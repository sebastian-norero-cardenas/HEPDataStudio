# SPDX-License-Identifier: GPL-3.0-only
"""Shared desktop and vector plots. All matrices have reco rows and truth columns, except covariances."""

from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, PercentFormatter

from . import line_pairs
from . import unfold as u

MODES = (
    "Spectrum",
    "Response",
    "Efficiency",
    "Refold",
    "Scan",
    "Errors",
    "Covariance",
    "Tables",
)
OPTIONS = (
    "Correlation",
    "Joint covariance",
    "Data only",
    "Calibration only",
    "Refold covariance",
)
TITLES = (
    "Mass spectrum",
    "Migration probability",
    "Acceptance and efficiency",
    "Detector space",
    "Regularization scan",
    "Statistical uncertainty",
    "Bin correlations",
    "Study tables",
)


@dataclass(frozen=True)
class View:
    mode: int = 0
    compare: bool = True
    matrix: int = 0


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    pale = light or paper
    bg, fg, sub, grid, mint, gold, lav, blue, rose = (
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
        if pale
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
    c = d.c
    a = d.cal
    e = d.edges
    x = (e[:-1] + e[1:]) / 2
    small = not paper and (fig.get_figwidth() < 7.3 or fig.get_figheight() < 3.8)
    size = 8 if small else 10
    m = v.mode
    fig.subplots_adjust(
        left=0.145 if small else 0.11,
        right=0.955,
        top=0.77 if paper or small else 0.85,
        bottom=0.22 if small else 0.14,
    )
    if paper:
        fig.suptitle(
            "Calibration & Unfolding     /     " + MODES[m],
            color=fg,
            fontsize=16,
            y=0.985,
        )
        desc = d.src.name
        if d.src.linked:
            desc += (
                "    ·    "
                + line_pairs.TRANSITIONS[c.link]
                + "    ·    QED "
                + ("OFF" if c.branch else "ON")
            )
        elif not d.diagnostic:
            desc += (
                "    ·    "
                + u.METHODS[c.method]
                + f"   /   {c.rank if c.method else c.steps}    ·    "
                + ("External counts" if d.src.counts else "Independent closure")
            )
        fig.text(0.5, 0.905, desc, color=sub, fontsize=10, ha="center")

    def axes(ax, xlabel, ylabel):
        ax.set_facecolor(bg)
        ax.set_axisbelow(True)
        ax.tick_params(colors=sub, labelsize=size, length=3)
        ax.set_xlabel(xlabel, fontsize=size, color=fg)
        ax.set_ylabel(ylabel, fontsize=size, color=fg)
        for p in ax.spines.values():
            p.set_visible(False)
        ax.yaxis.get_offset_text().set_color(sub)
        ax.grid(axis="y", color=grid, lw=0.65)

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
            handlelength=1.45,
            columnspacing=1,
        )

    def stair(ax, y, label, color, style="-", lw=2):
        ax.stairs(y, e, label=label, color=color, lw=lw, ls=style, baseline=None)

    def band(ax, y, err):
        ax.fill_between(
            e,
            np.r_[y - err, y[-1] - err[-1]],
            np.r_[y + err, y[-1] + err[-1]],
            step="post",
            color=mint,
            alpha=0.2,
        )

    if m in (0, 3):
        gs = fig.add_gridspec(2, 1, height_ratios=[3, 1], hspace=0.09)
        ax = fig.add_subplot(gs[0])
        low = fig.add_subplot(gs[1], sharex=ax)
        axes(ax, "", "Events / bin")
        axes(low, "Dimuon mass [GeV]", "Δ events")
        ax.tick_params(labelbottom=False)
        ax.set_xlim(e[0], e[-1])
        is_true = m == 0 and d.truth is not None
        if m == 0:
            ax.stairs(d.y, e, fill=True, color=lav, alpha=0.25, label="Observed")
            if is_true:
                stair(ax, d.truth, "Truth", fg, "--", 1.6)
            if v.compare:
                stair(ax, d.alt, "SVD" if not c.method else "Bayes", gold, ":", 1.9)
            band(ax, d.x, d.sigma)
            stair(ax, d.x, "Unfolded ± σ", mint)
        else:
            ax.errorbar(
                x,
                d.y,
                yerr=np.sqrt(d.y),
                fmt="o",
                ms=3,
                lw=1,
                color=fg,
                label="Observed",
            )
            band(ax, d.mu, np.sqrt(d.Vfold.diagonal()))
            stair(ax, d.mu, "Refolded ± σ", mint)
            stair(ax, d.b, "Feed / background", gold, "--")
        legend(ax, len(ax.get_legend_handles_labels()[0]))
        diff = d.x - d.truth if is_true else d.mu - d.y
        low.bar(x, diff, width=np.diff(e) * 0.85, color=np.where(diff >= 0, mint, rose))
        low.axhline(0, color=sub, lw=0.8)
        low.yaxis.set_major_locator(MaxNLocator(3))
    elif m in (1, 6):
        ax = fig.add_subplot(111)
        axes(
            ax,
            "Truth bin" if m == 1 else "Bin index",
            "Reco bin" if m == 1 else "Bin index",
        )
        ax.grid(False)
        if m == 1:
            mat = d.R
            cmap = LinearSegmentedColormap.from_list("migrate", [grid, lav, blue, mint])
            img = ax.imshow(
                np.ma.masked_less_equal(mat, 0),
                origin="lower",
                norm=LogNorm(
                    vmin=min(0.05, mat[mat > 0].min()) if np.any(mat > 0) else 0.01,
                    vmax=1.0,
                ),
                interpolation="nearest",
                cmap=cmap,
            )
        else:
            mat = (d.corr, d.V, d.Vdata, d.Vmc, d.Vfold)[v.matrix]
            limit = 1 if v.matrix == 0 else max(1e-12, np.abs(mat).max())
            cmap = LinearSegmentedColormap.from_list("sign", [rose, grid, mint])
            img = ax.imshow(
                mat,
                origin="lower",
                vmin=-limit,
                vmax=limit,
                cmap=cmap,
                interpolation="nearest",
            )
        if c.bins <= 9:
            for i, j in np.ndindex(mat.shape):
                if mat[i, j] != 0 or m == 6:
                    ax.text(
                        j,
                        i,
                        f"{mat[i, j]:.2g}",
                        ha="center",
                        va="center",
                        fontsize=size - 1,
                        color="#111520"
                        if (
                            not pale
                            and (
                                (m == 1 and mat[i, j] > 0.07)
                                or (m == 6 and abs(mat[i, j]) > 0.6 * limit)
                            )
                        )
                        else fg,
                    )
        loc = np.arange(0, c.bins, max(1, int(np.ceil(c.bins / 10))))
        ax.set_xticks(loc, loc + 1)
        ax.set_yticks(loc, loc + 1)
        bar = fig.colorbar(img, ax=ax, pad=0.04, aspect=26)
        bar.outline.set_visible(False)
        bar.ax.tick_params(which="both", colors=sub, labelsize=size - 1)
        bar.ax.yaxis.get_offset_text().set_color(sub)
        bar.set_label(
            "P(reco | truth)" if m == 1 else "ρ" if v.matrix == 0 else "Events²",
            color=fg,
            fontsize=size,
        )
    elif m == 2:
        ax = fig.add_subplot(111)
        axes(ax, "Mass [GeV]", "Fraction")
        for arr, den, title, color, style in [
            (a.acceptance, a.truth, "Available" if d.lp else "Acceptance", lav, "--"),
            (a.selection, a.accept, "Conditional", gold, ":"),
            (a.eff, a.truth, "Efficiency", mint, "-"),
            (a.purity, a.reco, "Purity", blue, "-."),
        ]:
            stair(ax, np.where(den, arr, np.nan), title, color, style)
        err = np.sqrt(u.divide(a.eff * (1 - a.eff), a.truth))
        ok = a.truth > 0
        ax.errorbar(x[ok], a.eff[ok], err[ok], fmt="o", color=mint, ms=3, lw=1)
        legend(ax, 4)
        ax.set_xlim(e[0], e[-1])
        ax.set_ylim(0, 1.07)
        ax.yaxis.set_major_formatter(PercentFormatter(1))
    elif m == 4:
        axes_list = fig.subplots(1, 2, gridspec_kw={"wspace": 0.32})
        for j, ax in enumerate(axes_list):
            rows = [r for r in d.path if r[0] == u.METHODS[j]]
            axes(
                ax, ("Iterations", "Retained modes")[j], "Relative L1" if not j else ""
            )
            if d.truth is not None:
                ax.plot(
                    [r[1] for r in rows],
                    [r[2] for r in rows],
                    "-o",
                    ms=3,
                    color=mint,
                    label="Closure",
                )
            ax.plot(
                [r[1] for r in rows],
                [r[3] for r in rows],
                "-o",
                ms=3,
                color=lav,
                label="Refold",
            )
            if j == c.method:
                ax.axvline(c.rank if j else c.steps, ls="--", color=gold, lw=1.2)
            ax.xaxis.set_major_locator(MaxNLocator(5, integer=True))
            ax.yaxis.set_major_formatter(PercentFormatter(1, 1))
            legend(ax, 2)
        ax = axes_list[0]
    else:
        ax = fig.add_subplot(111)
        axes(ax, "Mass [GeV]", "σ  [events]")
        for arr, name, col, style in [
            (d.Vdata, "Data only", lav, "--"),
            (d.Vmc, "Calibration only", gold, ":"),
            (d.V, "Joint", mint, "-"),
        ]:
            stair(ax, np.sqrt(arr.diagonal()), name, col, style)
        ax.set_ylim(bottom=0)
        ax.set_xlim(e[0], e[-1])
        legend(ax, 3)
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.2)
