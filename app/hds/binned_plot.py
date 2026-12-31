# SPDX-License-Identifier: GPL-3.0-only
"""Binned discovery diagnostics for Qt and vector export."""

import math
from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from .signal_plot import axis_name

MODES = ("Spectrum", "Bin impact", "Pulls", "Correlations", "Binning", "Tables")


@dataclass(frozen=True)
class View:
    mode: int = 0
    density: bool = True
    band: bool = True
    post: bool = True
    active: int = -1


def draw(fig, r, v, light=False, paper=False):
    fig.clear()
    pale = paper or light
    bg, fg, sub, grid, mint, amber, purple, pink, blue = (
        (
            "#ffffff",
            "#192946",
            "#415677",
            "#d6dfeb",
            "#007f73",
            "#b36400",
            "#6948b3",
            "#c63c61",
            "#4172a5",
        )
        if pale
        else (
            "#111520",
            "#f2f4ff",
            "#b2bfd5",
            "#293750",
            "#55e5cf",
            "#ffc070",
            "#b59cff",
            "#ff83a2",
            "#72a8ef",
        )
    )
    fig.set_facecolor(bg)
    small = (fig.get_figwidth() < 7.0 or fig.get_figheight() < 3.9) and not paper
    font = 8 if small else 10
    mode = v.mode
    ratio = mode == 0 and not small
    if ratio:
        ax, bot = fig.subplots(
            2, 1, sharex=True, gridspec_kw={"height_ratios": [3.15, 1], "hspace": 0.10}
        )
    else:
        ax = fig.add_subplot()
    if paper:
        fig.suptitle(
            MODES[mode]
            + "    /    "
            + r.d.signal.name
            + "    ·    "
            + r.d.r.cfg.origin,
            fontsize=14,
            y=0.99,
            color=fg,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.932,
            f"Expected discovery   ·   {r.d.base.lumi:g} fb⁻¹   ·   {r.count} bins   ·   Z count {r.d.base.fit.z:.3f}   ·   Z binned {r.prof.z:.3f}",
            color=sub,
            ha="center",
            fontsize=10,
        )
    fig.subplots_adjust(
        left=(0.27 if mode == 2 else 0.145 if small else 0.1),
        right=0.95,
        top=(0.8 if paper else 0.79 if small and mode == 0 else 0.865),
        bottom=0.22 if small else 0.14,
    )
    for a in fig.axes:
        a.set_facecolor(bg)
        a.spines[:].set_visible(False)
        a.tick_params(colors=sub, labelsize=font, length=0, pad=6)
        a.set_axisbelow(True)
        a.yaxis.offsetText.set_color(sub)
        a.xaxis.offsetText.set_color(sub)
        if mode != 3:
            a.grid(axis="x" if mode == 2 else "y", color=grid, lw=0.85)
        if mode not in (2, 3):
            a.yaxis.set_major_locator(MaxNLocator(3 if a != ax else 5))

    def xlabel(a, t):
        a.set_xlabel(t, fontsize=font, color=fg, labelpad=7, parse_math=False)

    def ylabel(a, t):
        a.set_ylabel(t, fontsize=font, color=fg, labelpad=7, parse_math=False)

    def legend(n=3):
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.012),
            ncols=n,
            fontsize=font - 1 if small else font,
            frameon=False,
            labelcolor=fg,
            handlelength=1.62,
            columnspacing=1,
            borderaxespad=0,
        )

    p = r.prof
    edges = r.boundaries
    if mode == 0:
        width = np.diff(edges)
        scale = width if v.density else 1.0
        b = r.bb / scale
        post = p.fitted / scale
        n = (r.bb + r.ss) / scale
        err = np.sqrt(np.maximum(0, np.diag(r.post))) / scale
        x = (edges[1:] + edges[:-1]) / 2
        if v.active >= 0:
            ax.axvspan(
                edges[v.active], edges[v.active + 1], color=purple, alpha=0.10, lw=0
            )
        ax.stairs(b, edges, lw=0, color=blue, fill=True, alpha=0.22)
        ax.stairs(b, edges, lw=1.85, color=blue, label="Pre-fit B", baseline=None)
        if v.band:
            ax.stairs(
                post + err,
                edges,
                baseline=post - err,
                color=mint,
                alpha=0.21,
                fill=True,
                lw=0,
                label="Fit ±1σ",
            )
        ax.stairs(post, edges, lw=2.2, color=mint, label="Post-fit B", baseline=None)
        ax.stairs(n, edges, color=amber, lw=1.35, ls="--", baseline=None)
        ax.plot(
            x, n, marker="o", ms=5.6, mec=bg, ls="none", color=amber, label="Asimov S+B"
        )
        ax.set_xlim(edges[0], edges[-1])
        ax.set_ylim(bottom=0)
        ylabel(ax, "Events / unit" if v.density else "Events / bin")
        if ratio:
            bot.axhline(1, color=sub, lw=0.9, ls=":")
            bot.stairs(n / post, edges, color=amber, lw=1.65, baseline=None)
            bot.stairs(
                n / post, edges, color=amber, fill=True, baseline=1.0, alpha=0.14
            )
            if v.active >= 0:
                bot.axvspan(
                    edges[v.active], edges[v.active + 1], color=purple, alpha=0.10, lw=0
                )
            bot.margins(y=0.16)
            ylabel(bot, "n / B fit")
        xlabel(bot if ratio else ax, axis_name(r.c.field))
        legend(2 if small else 4)
    elif mode == 1:
        j = np.arange(1, r.count + 1)
        ax.bar(j - 0.19, r.terms, 0.36, color=blue, alpha=0.75, label="Known B")
        ax.bar(
            j + 0.19,
            p.terms,
            0.36,
            color=[amber if i == v.active else mint for i in range(r.count)],
            label="Profiled Poisson term",
        )
        ax.set_xticks(j[:: max(1, math.ceil(len(j) / 18))])
        ax.set_xlim(0.42, r.count + 0.58)
        ax.set_ylim(bottom=0)
        xlabel(
            ax,
            "Bin number    /    global penalty shown separately"
            if not small
            else "Bin number",
        )
        ylabel(ax, "Poisson deviance")
        legend()
    elif mode == 2:
        names = [
            t.replace("Process norm · ", "Norm / ")
            .replace(" · shared", "")
            .replace("Shape · ", "Shape / ")
            for t in r.names
        ]
        idx = sorted(range(len(names)), key=lambda i: -abs(p.theta[i]))[
            : (6 if small else 13)
        ]
        t = p.theta[idx]
        err = np.sqrt(np.diag(p.covariance)[idx])
        ax.axvspan(-1, 1, color=blue, alpha=0.14, label="Prior ±1σ")
        ax.axvline(0, color=sub, lw=1, ls=":")
        ax.errorbar(
            t,
            np.arange(len(idx)),
            xerr=err,
            capsize=3,
            fmt="o",
            ms=5,
            color=mint,
            label="Null fit ±1σ",
            lw=1.7,
        )
        ax.set_yticks(
            np.arange(len(idx)), [names[k][: 19 if not small else 13] for k in idx]
        )
        ax.invert_yaxis()
        for tick in ax.get_yticklabels():
            tick.set_parse_math(False)
        bound = max(1.35, float(np.max(abs(t) + err)) * 1.12)
        ax.set_xlim(-bound, bound)
        xlabel(ax, "Nuisance shift [σ]")
        legend()
    elif mode == 3:
        m = r.post if v.post else r.pre
        scale = np.sqrt(np.maximum(np.diag(m), 0))
        den = scale[:, None] * scale
        corr = np.divide(m, den, out=np.full_like(m, np.nan), where=den > 0)
        palette = LinearSegmentedColormap.from_list("bins", [pink, bg, mint])
        im = ax.imshow(corr, cmap=palette, vmin=-1, vmax=1, interpolation="nearest")
        fig.colorbar(im, ax=ax, pad=0.045, fraction=0.045).ax.tick_params(
            colors=sub, labelsize=font
        )
        ax.set_anchor("C")
        fig.subplots_adjust(left=0.19, right=0.84, top=0.83 if paper else 0.96)
        j = np.arange(0, r.count, max(1, math.ceil(r.count / 14)))
        ax.set_xticks(j, j + 1)
        ax.set_yticks(j, j + 1)
        xlabel(ax, "Bin number")
        if r.count <= (5 if small else 11):
            for i, row in enumerate(corr):
                for k, t in enumerate(row):
                    ax.text(
                        k,
                        i,
                        f"{t:.2f}" if math.isfinite(t) else "—",
                        color=bg if abs(t) > 0.56 else fg,
                        ha="center",
                        va="center",
                        fontsize=font - 1,
                    )
    elif mode == 4:
        u = np.arange(1, len(r.candidates) + 1)
        z = [t.z for t in r.candidates]
        ax.plot(
            u,
            [t.known for t in r.candidates],
            color=blue,
            lw=1.5,
            marker="s",
            ls="--",
            label="Known B",
        )
        ax.plot(u, z, lw=2.35, color=mint, marker="o", label="Profiled")
        ax.axhline(r.best * r.c.retain / 100, color=amber, ls=":", lw=1.15)
        ax.scatter(
            r.recommended + 1,
            z[r.recommended],
            color=amber,
            s=86,
            edgecolors=bg,
            zorder=4,
            label="Suggested",
        )
        if v.active >= 0:
            ax.axvline(v.active + 1, color=sub, lw=1, ls=":")
        ax.set_xlim(0.75, len(u) + 0.25)
        ax.set_xticks(u)
        ax.set_ylim(bottom=0)
        ylabel(ax, "Expected Z")
        xlabel(ax, "Number of fitted bins")
        legend()
    return ax


def save(path, r, v):
    fig = Figure(figsize=(11.4, 7.0))
    draw(fig, r, v, paper=True)
    fig.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
