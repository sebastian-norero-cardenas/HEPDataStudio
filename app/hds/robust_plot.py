# SPDX-License-Identifier: GPL-3.0-only
"""Row identity is preserved. Draw sampled points, never interpolated regions."""

import numpy as np
from matplotlib.ticker import MaxNLocator

from .robustness import COLORS, INKS, factors


def title(k):
    return {
        "mass_GeV": r"Mass  $m_\chi$   [GeV]",
        "input.gZp": r"Coupling  $g_{Z'}$",
    }.get(k, k[:52])


def draw(fig, e, view, printable=False):
    fig.clear()
    face, ink, sub, grid, accent = (
        ("#ffffff", "#142640", "#415777", "#d8e2ee", "#375cb3")
        if printable
        else ("#111520", "#eef3ff", "#a8b7d3", "#273146", "#91aaff")
    )
    palette = INKS if printable else COLORS
    fig.set_facecolor(face)
    p = e.plan
    ax = fig.add_subplot()
    ax.set_facecolor(face)
    tight = not printable and (fig.get_figwidth() < 6.4 or fig.get_figheight() < 3.8)
    fs = 8 if tight else 9
    fig.subplots_adjust(
        left=0.235 if view == "Drivers" else 0.137,
        right=0.958,
        bottom=0.17 if not tight else 0.21,
        top=0.834 if printable else 0.87,
    )
    ax.tick_params(which="both", labelsize=fs, colors=sub, pad=4, length=3)
    ax.set_axisbelow(True)
    ax.grid(axis="x" if view in ("Bands", "Drivers") else "both", color=grid, lw=0.65)
    for sp in ax.spines.values():
        sp.set_color(grid)
    for axis in (ax.xaxis, ax.yaxis):
        axis.get_offset_text().set_color(sub)

    def labels(x, y="", math=False):
        ax.set_xlabel(x, labelpad=8, color=ink, fontsize=fs + 1, parse_math=math)
        ax.set_ylabel(y, labelpad=7, color=ink, fontsize=fs + 1, parse_math=math)

    def legend(n):
        ax.legend(
            loc="lower center",
            bbox_to_anchor=(0.5, 1.02),
            ncol=n,
            frameon=False,
            fontsize=fs - 0.5,
            handletextpad=0.5,
            columnspacing=1.2,
            handlelength=1.6,
            labelcolor=sub,
            borderaxespad=0.2,
        )

    loc = np.empty((0, 2))
    ids = np.array([], dtype=int)
    if view in ("Map", "Compare"):
        x, y = e.x, e.y
        valid = np.isfinite(x) & np.isfinite(y)
        if p.logx:
            valid &= x > 0
        if p.logy:
            valid &= y > 0
        ids = np.flatnonzero(valid)
        loc = np.c_[x[ids], y[ids]]
        if len(ids):
            if p.logx:
                ax.set_xscale("log")
            if p.logy:
                ax.set_yscale("log")
        if view == "Map":
            tags = e.labels
            states = e.states
            markers = ("o", "D", "X", "s")
            cols = palette
            note = f"{len(ids):,} plotted    ·    {len(e.rows) - len(ids):,} omitted    ·    {p.mode}    /    {int(e.active.sum())} scenarios"
        else:
            tags = ("Stay low", "Rise", "Fall", "Stay high", "Review")
            states = e.transition
            markers = ("o", "^", "v", "X", "s")
            cols = (palette[0], palette[1], accent, palette[2], palette[3])
            note = f"A   {p.a}    →    B   {p.b}     ·     {(states == 1).sum()} rise   /   {(states == 2).sum()} fall across threshold    ·    {len(e.rows) - len(ids)} omitted"
        size = 45 if printable else 62
        if len(ids) > 650:
            size *= 0.38
        if len(ids) > 10000:
            size = 4
        for j, (tag, mark, col) in enumerate(zip(tags, markers, cols)):
            mask = (states == j) & valid
            light = tag == "Review"
            strong = mark in ("D", "^", "v")
            area = size * (1.35 if strong else 0.48 if light else 0.74)
            obj = ax.scatter(
                x[mask],
                y[mask],
                s=area,
                marker=mark,
                facecolor="none" if light else col,
                edgecolors=col if light else face,
                linewidths=1.0 if light else 0.6,
                alpha=0.76 if light else 1,
                label=tag,
                zorder=5 if strong else 3,
            )
            obj.set_gid("category-" + str(j))
        if not len(ids):
            ax.text(
                0.5,
                0.5,
                "No drawable coordinates",
                transform=ax.transAxes,
                color=sub,
                ha="center",
            )
        ax.margins(0.055, 0.075)
        if not p.logx:
            ax.xaxis.set_major_locator(MaxNLocator(nbins=7 if tight else 9))
        labels(title(p.px), title(p.py))
        for k, a in zip((p.px, p.py), (ax.xaxis, ax.yaxis)):
            a.label.set_parse_math(k in ("mass_GeV", "input.gZp"))
        legend(len(tags))
    elif view == "Bands":
        keep = np.flatnonzero(~e.review)
        n = 14
        with np.errstate(divide="ignore"):
            ids = keep[np.argsort(np.abs(np.log(e.central[keep])), kind="stable")[:n]]
        ids = ids[np.argsort(e.central[ids], kind="stable")]
        if not len(ids):
            ax.text(
                0.5,
                0.5,
                "No applicable rows",
                transform=ax.transAxes,
                color=sub,
                ha="center",
            )
        y = np.arange(len(ids))
        nom = e.central[ids]
        loc = np.c_[nom, y]
        if e.xe:
            low, high = e.low[ids], e.high[ids]
            cap = "R₉ scenario range"
            axis = r"Xenon response   $R_9$"
        else:
            active = [factors(p, k) for k, m in zip(e.codes, e.active) if m]
            pred = [a * b for a, b, c in active]
            band = [c for a, b, c in active]
            low, high = nom * min(pred), nom * max(pred)
            if min(band) < max(band):
                ax.axvspan(
                    min(band),
                    max(band),
                    facecolor=accent,
                    alpha=0.24,
                    label="Limit range",
                )
            cap = "Prediction range"
            axis = "Prediction / nominal limit   ·   maximum over tests"
        ax.axvline(1, color=accent, ls="--", lw=1.35)
        if len(low) and min(low) > 0 and max(high) / min(low) > 8:
            ax.set_xscale("log")
        for k, i in enumerate(ids):
            color = palette[e.states[i]]
            ax.plot(
                [low[k], high[k]],
                [k, k],
                lw=2.35,
                solid_capstyle="round",
                color=color,
                label=cap if not k else None,
            )
            ax.scatter(
                [nom[k]],
                [k],
                s=44,
                color=color,
                edgecolors=face,
                linewidths=0.85,
                zorder=5,
                label="Nominal" if not k else None,
            )
        ax.set_yticks(y, [f"#{e.rows[i] + 1}" for i in ids])
        ax.set_ylim(-0.85, max(0.85, len(ids) - 0.15))
        labels(axis, math=e.xe)
        if len(ids):
            legend(3)
        note = f"{len(ids)} closest to 1 by |log ratio|    ·    {p.mode}    ·    Bars span sampled extremes"
    elif view == "Drivers":
        names = e.modes[::-1]
        vals = e.diagnostics[::-1]
        y = np.arange(len(vals))
        ax.barh(
            y,
            vals,
            color=[accent] * (len(y) - 2) + [palette[0], palette[1]],
            height=0.54,
        )
        for i, v in enumerate(vals):
            ax.text(
                v + 0.025 * max(1, max(vals)),
                i,
                str(v),
                fontsize=fs + 1,
                color=ink,
                va="center",
                fontweight="bold",
            )
        ax.set_yticks(y, names)
        ax.set_xlim(0, max(1, max(vals)) * 1.16)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=7, integer=True))
        labels("Rows that change sides")
        missed = e.diagnostics[0] - e.diagnostics[1]
        ax.set_title(
            f"{missed} require multiple changes",
            loc="left",
            color=ink,
            pad=14,
            fontsize=fs + 2,
        )
        note = "All grid levels    ·    Single-group results overlap    ·    One at a time counts unique rows"
    else:
        raise ValueError(view)
    if printable:
        fig.text(
            0.038,
            0.945,
            e.title + "    /    " + view,
            fontsize=13,
            color=ink,
            weight="bold",
        )
        fig.text(
            0.961,
            0.945,
            f"{len(e.rows):,} selected     ·     {len(e.codes)} scenarios",
            ha="right",
            color=sub,
            fontsize=9,
        )
        fig.text(0.04, 0.038, note, color=sub, fontsize=8)
    return ax, ids, loc, note
