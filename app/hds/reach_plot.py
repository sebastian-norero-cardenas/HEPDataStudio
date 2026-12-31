# SPDX-License-Identifier: GPL-3.0-only
"""Scientific figures for projected discovery and the null fit."""

import math
from dataclasses import dataclass

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .signal_plot import axis_name

MODES = ("Luminosity", "Thresholds", "Sources", "Correlations", "Null fit", "Tables")


@dataclass(frozen=True)
class View:
    mode: int = 0
    full: bool = False
    diagonal: bool = True
    covariance: bool = False
    gain: bool = False
    point: int = -1


def number(x):
    return f"{x:.3g}" if math.isfinite(x) else "—"


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    pale = paper or light
    bg, fg, sub, grid, mint, amber, purple, pink = (
        (
            "#ffffff",
            "#192946",
            "#415677",
            "#d6dfeb",
            "#007f73",
            "#b36400",
            "#6948b3",
            "#c63c61",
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
        )
    )
    fig.set_facecolor(bg)
    small = (fig.get_figwidth() < 7.0 or fig.get_figheight() < 3.7) and not paper
    font = 8 if small else 10
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=sub, labelsize=font, length=0, pad=6)
    ax.set_axisbelow(True)
    ax.yaxis.offsetText.set_color(sub)
    ax.xaxis.offsetText.set_color(sub)
    p = d.base
    mode = v.mode
    if paper:
        fig.suptitle(
            MODES[mode] + "    /    " + d.signal.name + "    ·    " + d.r.cfg.origin,
            fontsize=14,
            y=0.99,
            color=fg,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.928,
            f"One Asimov count   ·   {p.lumi:g} fb⁻¹ reference   ·   {len(d.r.cfg.cuts)} cuts   ·   fixed rate uncertainties",
            color=sub,
            ha="center",
            fontsize=10,
        )
    fig.subplots_adjust(
        left=(0.23 if mode == 2 else 0.16 if small else 0.105),
        right=(0.89 if mode in (0, 1) else 0.95),
        top=(0.79 if paper else 0.82 if small else 0.885),
        bottom=0.24 if small else 0.155,
    )

    def label(x, y):
        ax.set_xlabel(x, fontsize=font, color=fg, labelpad=8, parse_math=False)
        ax.set_ylabel(y, fontsize=font, color=fg, labelpad=8, parse_math=False)

    def note(s):
        ax.text(
            0.5,
            0.52,
            s,
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=font + 1,
            color=fg,
            parse_math=False,
        )

    def legend():
        leg = ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.027),
            ncols=3,
            fontsize=font - 1 if small else font,
            frameon=False,
            labelcolor=fg,
            handlelength=2,
            columnspacing=1.1,
            borderaxespad=0,
        )
        for t in leg.get_texts():
            t.set_parse_math(False)

    if mode != 3:
        ax.grid(axis="x" if mode == 2 else "y", color=grid, linewidth=0.8)
    if mode in (0, 1):
        projection = mode == 0
        points = d.curve if projection else d.scan
        x = np.array([t.lumi for t in points]) if projection else d.r.grid
        known = np.array([t.fit.known for t in points])
        prof = np.array([t.fit.z for t in points])
        diag = np.array([t.diag for t in points])
        if projection:
            ax.set_xscale("log")
            ax.xaxis.set_major_formatter(FuncFormatter(lambda t, _: number(t)))
            ax.tick_params(which="minor", length=0)
            if d.m.high / d.m.low < 12:
                ax.set_xticks(np.geomspace(d.m.low, d.m.high, 4))
        label(
            "Integrated luminosity [fb⁻¹]"
            if projection
            else axis_name(d.r.cfg.scan) + "  " + d.r.cfg.op + "  threshold",
            "Expected Z",
        )
        ax.set_xlim(x[0], x[-1])
        if not np.isfinite(prof).any():
            note("Undefined   /   " + (p.reason or "no valid background"))
            return ax
        top = max(
            5.65,
            1.15
            * max(float(np.nanmax(prof)), float(np.nanmax(diag)) if v.diagonal else 0),
        )
        if v.full or not projection:
            top = max(top, float(np.nanmax(known)) * 1.12)
        ax.set_ylim(0, top)
        ax.yaxis.set_major_locator(MaxNLocator(6))
        for target, col in [(3, purple), (5, amber)]:
            ax.axhline(target, color=col, lw=1.15, ls=(0, (3, 4)), alpha=0.8)
            if top < 48 or target == 5:
                ax.text(
                    1.012,
                    target,
                    f"{target}σ",
                    color=col,
                    fontsize=font,
                    va="center",
                    transform=ax.get_yaxis_transform(),
                )
        ax.plot(x, known, color=amber, ls="--", lw=1.9, label="Known B")
        if v.diagonal:
            ax.plot(x, diag, color=purple, ls=(0, (4, 2)), lw=2, label="Diagonal")
        ax.fill_between(x, prof, 0, color=mint, alpha=0.07)
        ax.plot(
            x,
            prof,
            color=mint,
            lw=2.5,
            label="Profiled",
            marker="." if not projection else None,
            ms=4,
        )
        if projection:
            if 0 < p.fit.ceiling < top:
                ax.axhline(p.fit.ceiling, color=mint, lw=1, ls=(0, (1, 3)), alpha=0.82)
            for n, t in d.targets.items():
                if t.status == "in range":
                    ax.vlines(t.profiled, 0, n, colors=mint, lw=1.1, ls=":")
                    ax.scatter(t.profiled, n, s=34, color=mint, zorder=5, edgecolors=bg)
        j = (
            v.point
            if 0 <= v.point < len(points)
            else int(np.argmin(abs(x - p.lumi)))
            if projection
            else len(x) // 2
        )
        ax.axvline(x[j], ls=":", lw=1.2, color=sub)
        if np.isfinite(prof[j]):
            ax.scatter(
                x[j], prof[j], color=mint, edgecolors=bg, lw=1.35, s=85, zorder=6
            )
        if projection and np.nanmax(known) > top:
            i = np.flatnonzero(known > top)[0]
            xx = x[0] if i == 0 else x[i] * (top / known[i]) ** 2
            ax.scatter(xx, top, marker="^", color=amber, s=42, clip_on=False)
        legend()
    elif mode == 2:
        if p.reason or not p.db:
            note("No valid background variance to display")
            return ax
        names = [t[0] for t in d.impact]
        y = [t[4] if v.gain else 100 * t[2] for t in d.impact]
        ax.barh(names, y, color=[purple, mint, amber, pink], height=0.46, alpha=0.87)
        ax.invert_yaxis()
        ax.set_xlim(0, max(1e-5, max(y) * 1.26))
        for j, t in enumerate(y):
            ax.text(
                t + max(y) * 0.022,
                j,
                number(t) + ("" if v.gain else " %"),
                color=fg,
                va="center",
                fontsize=font,
            )
        label(
            "Gain in Z when omitted"
            if v.gain
            else "Share of total background variance [%]",
            "",
        )
    elif mode == 3:
        names = [p.name[:12] for p in d.processes]
        a = np.array(d.covariance if v.covariance else d.correlation)
        lim = max(1e-20, float(np.max(abs(a)))) if v.covariance else 1
        palette = LinearSegmentedColormap.from_list("rates", [pink, bg, mint])
        panel = ax.imshow(a, cmap=palette, vmin=-lim, vmax=lim, interpolation="nearest")
        fig.colorbar(panel, ax=ax, pad=0.04, fraction=0.045).ax.tick_params(
            colors=sub, labelsize=font
        )
        ax.set_xticks(
            range(len(a)),
            names,
            rotation=40 if len(a) > 5 else 0,
            ha="right" if len(a) > 5 else "center",
        )
        ax.set_yticks(range(len(a)), names)
        for lab in [*ax.get_xticklabels(), *ax.get_yticklabels()]:
            lab.set_parse_math(False)
        for i, row in enumerate(a):
            for j, t in enumerate(row):
                if len(a) <= 7 or (not small and not v.covariance):
                    ax.text(
                        j,
                        i,
                        number(t)
                        if v.covariance
                        else f"{t:.2f}"
                        if math.isfinite(t)
                        else "—",
                        color=bg if abs(t) > 0.58 * lim else fg,
                        ha="center",
                        va="center",
                        fontsize=max(6, font - int(len(a) > 6)),
                    )
        ax.set_anchor("C")
        fig.subplots_adjust(
            bottom=0.28 if len(a) > 5 else 0.16,
            left=0.21 if small else 0.23,
            right=0.89 if small else 0.83,
        )
    elif mode == 4:
        if not d.profile:
            note(
                "Undefined background"
                if p.reason
                else "No nuisance shift   /   background fixed"
            )
            return ax
        u, _b, po, con, q = np.array(d.profile).T
        ax.plot(u, po, color=amber, lw=1.9, ls="--", label="Poisson")
        ax.plot(u, con, color=purple, lw=1.9, ls="--", label="Constraint")
        ax.plot(u, q, color=mint, lw=2.45, label="Total")
        ax.axvline(p.fit.pull, color=sub, lw=1, ls=":")
        ax.scatter(p.fit.pull, p.fit.z**2, s=65, color=mint, zorder=4, edgecolors=bg)
        ax.set_ylim(0, max(5.0, 1.27 * p.fit.known**2, 1.3 * p.fit.z**2))
        ax.set_xlim(max(u[0], -max(1.0, p.fit.pull * 0.5)), u[-1])
        label("Effective background shift [σ]", "−2 ln likelihood ratio")
        legend()
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7.0))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
