# SPDX-License-Identifier: GPL-3.0-only
"""The same numeric arrays feed the interactive canvas and print exports."""

import numpy as np
from matplotlib.colors import to_rgba
from matplotlib.ticker import MaxNLocator

from .distributions import caption

SCREEN = ("#54e1cc", "#b39aff", "#ffb36a", "#70b5ff", "#f482a4", "#b9db73")
PAPER = ("#007d76", "#7047b8", "#c4620f", "#2267b1", "#b43762", "#65850a")
BG = "#111520"


def short(t, n=32):
    t = t.replace("\n", " ").replace("\t", " ")
    return t if len(t) <= n else t[: n - 1] + "…"


def ordinate(c):
    if c.view == "Histogram":
        if c.norm == "Yield":
            return "Sum of weights" if c.weight else "Events / bin"
        return "Fraction / bin" if c.norm == "Fraction" else "Probability density"
    if c.view == "Bars":
        return {
            "Count": "Count",
            "Yield": "Sum of weights",
            "Mean": ("Weighted mean" if c.weight else "Mean")
            + " · "
            + (c.xlabel or c.x),
        }[c.metric]
    return {"KDE": "Probability density", "CDF": "P(X ≤ x)", "Tail": "P(X > x)"}.get(
        c.view, ""
    )


def draw(fig, r, printable=False, *, panel=None, design=None, standard=False):
    if panel is None:
        fig.clear()
    c = r.cfg
    colors = PAPER if printable else SCREEN
    bg, ink, sub, grid = (
        ("#ffffff", "#182843", "#354b65", "#d4dfea")
        if printable
        else (BG, "#e2e9fa", "#acb9d4", "#293143")
    )
    if standard:
        from matplotlib import rcParamsDefault
        colors = rcParamsDefault["axes.prop_cycle"].by_key()["color"]
        bg, ink, sub, grid = "white", "black", "black", "#b0b0b0"
    if panel is None:
        fig.set_facecolor(bg)
        ax = fig.add_subplot()
        ax.set_facecolor(bg)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        for z in ("bottom", "left"):
            ax.spines[z].set_color(grid)
        ax.tick_params(
            axis="both", which="both", colors=sub, labelsize=9, length=3, pad=5
        )
        ax.grid(True, axis="y", lw=0.7, color=grid)
    else:
        ax = panel
        colors = [p.color for p in design.layers]
    k = len(r.samples)
    v = c.view
    shapes = v in ("Box", "Violin")
    bars = v == "Bars"
    islog = c.logx and not (shapes or bars)
    if islog:
        ax.set_xscale("log")
    if v == "Histogram" and c.logy:
        ax.set_yscale("log")
    if panel is None and not (shapes or bars):
        ax.grid(True, axis="x", lw=0.55, color=grid, alpha=0.6)
    if v in ("Tail", "CDF"):
        left = min(a.x.min() for a in r.samples)
        right = max(a.x.max() for a in r.samples)
        if islog:
            factor = np.exp(max(0.02, 0.03 * (np.log(right) - np.log(left))))
            left, right = left / factor, right * factor
        else:
            pad = 0.033 * (right - left) or abs(left) * 0.05 or 0.5
            left, right = left - pad, right + pad
        ax.set_xlim(left, right)
        ax.set_ylim(-0.02, 1.06)
    base = 0
    variance = 0
    for i, a in enumerate(r.samples):
        color = colors[i]
        d = a.data
        label = short(a.name, 31) + f"   ({len(a.ids):,})"
        if design:
            label = design.layers[i].label
        opacity = design.layers[i].alpha if design else 1.0
        if v == "Histogram":
            e = r.edges
            y = d["y"]
            upper = base + y
            x = e[:-1] + np.diff(e) * 0.5
            if islog:
                x = np.exp((np.log(e[:-1]) + np.log(e[1:])) / 2)
            if c.stack:
                ax.stairs(
                    upper,
                    e,
                    baseline=np.broadcast_to(base, y.shape),
                    fill=True,
                    color=color,
                    alpha=0.8 * opacity,
                    lw=0.7,
                    edgecolor=bg,
                    label=label,
                )
                base = upper
                variance = variance + d["sumw2"][1:-1]
            else:
                ax.stairs(y, e, fill=True, alpha=0.16 * opacity, color=color)
                ax.stairs(y, e, lw=1.65, edgecolor=color, label=label)
            if c.errors and (not c.stack or i == k - 1):
                err = np.sqrt(variance) if c.stack else d["error"]
                show = err > 0
                if c.logy:
                    show &= upper > 0
                ax.errorbar(
                    x[show],
                    upper[show],
                    err[show],
                    fmt="none",
                    elinewidth=0.95,
                    capsize=1.9,
                    color=ink if c.stack else color,
                    alpha=0.85,
                )
            ax.set_xlim(e[0], e[-1])
        elif v == "KDE":
            x = d["x"]
            y = d["density"]
            ax.fill_between(x, 0, y, alpha=0.14 * opacity, color=color)
            ax.plot(x, y, lw=2.1, color=color, label=label)
            peak = np.argmax(y)
            ax.scatter(
                x[peak],
                y[peak],
                s=38,
                edgecolors=color,
                linewidths=1.65,
                facecolors=bg,
                zorder=5,
            )
            ax.set_xlim(x[0], x[-1])
        elif v in ("CDF", "Tail"):
            head, end = (0.0, 1.0) if v == "CDF" else (1.0, 0.0)
            xx = np.r_[left, d["x"], right]
            yy = np.r_[head, d[v.lower()], end]
            ax.step(xx, yy, where="post", lw=1.85, color=color, label=label)
            ax.fill_between(xx, 0, yy, step="post", alpha=0.085 * opacity, color=color)
            if len(xx) <= 40:
                ax.scatter(xx[1:-1], yy[1:-1], s=14, color=color)
        elif shapes:
            inf = a.info
            if v == "Box":
                box = {
                    "med": inf["median"],
                    "whislo": inf["lower"],
                    "whishi": inf["upper"],
                    "q1": inf["q1"],
                    "q3": inf["q3"],
                    "fliers": a.x[d["outlier"]],
                }
                ax.bxp(
                    [box],
                    positions=[i],
                    widths=0.45,
                    manage_ticks=False,
                    patch_artist=True,
                    boxprops={
                        "facecolor": to_rgba(color, 0.22 * opacity),
                        "edgecolor": color,
                        "linewidth": 1.5,
                    },
                    whiskerprops={"color": color},
                    capprops={"color": color},
                    medianprops={"color": color, "lw": 2.2},
                    flierprops={
                        "marker": "o",
                        "markeredgecolor": color,
                        "markerfacecolor": "none",
                        "markersize": 3,
                        "alpha": 0.66,
                    },
                )
            else:
                w = 0.39 * d["width"]
                ax.fill_betweenx(
                    d["x"],
                    i - w,
                    i + w,
                    facecolor=to_rgba(color, 0.26 * opacity),
                    edgecolor=color,
                    lw=1.45,
                )
                ax.vlines(i, inf["min"], inf["max"], color=color, lw=1.4)
                ax.hlines(
                    [inf["min"], inf["max"]], i - 0.04, i + 0.04, color=color, lw=1.4
                )
                ax.vlines(i, inf["q1"], inf["q3"], color=color, lw=5)
                ax.scatter(
                    i,
                    inf["median"],
                    s=40,
                    c=bg,
                    edgecolors=color,
                    linewidths=1.8,
                    zorder=4,
                )
        elif bars:
            rows = d["rows"]
            x = np.arange(len(rows)) + (i - (k - 1) / 2) * 0.76 / k
            values = [
                row["value"] if row["value"] is not None else np.nan for row in rows
            ]
            err = (
                [row["error"] for row in rows]
                if c.metric != "Mean" and c.errors
                else None
            )
            ax.bar(
                x,
                values,
                0.72 / k,
                color=color,
                alpha=0.82 * opacity,
                label=label,
                yerr=err,
                error_kw={"ecolor": ink, "lw": 1, "capsize": 3},
            )
            for j, value in enumerate(values):
                if np.isnan(value):
                    ax.text(
                        x[j],
                        0,
                        "n/a",
                        ha="center",
                        va="bottom",
                        color=color,
                        fontsize=8,
                    )
    obs = c.xlabel or c.x
    if shapes or bars:
        ticks = (
            [
                (
                    short(design.layers[j].label, 26)
                    if design
                    else short(a.name, 23) + f"\nn = {len(a.ids):,}"
                )
                for j, a in enumerate(r.samples)
            ]
            if shapes
            else [short(caption(z), 20) for z in r.categories]
        )
        if bars and len(set(ticks)) < len(ticks):
            ticks = [
                f"{i + 1} · {short(caption(z), 15)}" for i, z in enumerate(r.categories)
            ]
        rotate = len(ticks) > 4 or (bars and max(map(len, ticks)) > 15)
        ax.set_xticks(
            range(len(ticks)),
            ticks,
            rotation=43 if rotate else 0,
            ha="right" if rotate else "center",
            parse_math=False,
            fontsize=8 if rotate else 9,
        )
        if shapes:
            ax.set_xlim(-0.56, k - 0.44)
        if bars and panel is None:
            ax.set_xlabel(
                short(c.category or "Population", 65),
                color=ink,
                labelpad=8,
                parse_math=False,
            )
    elif panel is None:
        ax.set_xlabel(
            short(obs, 65), fontsize=10, color=ink, labelpad=8, parse_math=False
        )
    if panel is None and not shapes and (k > 1 or (printable and not bars)):
        leg = ax.legend(
            loc="best" if not bars else "upper right",
            frameon=True,
            facecolor=bg,
            framealpha=0.9,
            edgecolor="none",
            fontsize=8.6,
            labelcolor=ink,
            borderpad=0.7,
            handlelength=2.1,
            labelspacing=0.7,
            ncol=2 if k > 3 else 1,
        )
        for t in leg.get_texts():
            t.set_parse_math(False)
    if v == "KDE":
        ax.set_ylim(0, ax.get_ylim()[1] * 1.07)
    if v in ("Histogram", "Bars") and not (v == "Histogram" and c.logy):
        bottom, top = ax.get_ylim()
        if bottom < 0:
            ax.axhline(0, c=sub, lw=0.9)
        if (v == "Histogram" and c.norm == "Yield" and not c.weight) or (
            bars and c.metric == "Count"
        ):
            ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=7))
        ax.set_ylim(bottom, top * 1.11 if top > 0 else top)
    if panel is not None:
        from matplotlib.patches import Patch

        return (
            [
                (Patch(color=p.color, alpha=p.alpha), p.label)
                for p in design.layers
                if p.label
            ]
            if not shapes
            else []
        )
    ax.set_ylabel(
        short(obs if shapes else ordinate(c), 60),
        fontsize=10,
        color=ink,
        labelpad=10,
        parse_math=False,
    )
    if printable and c.title.strip():
        ax.set_title(
            short(c.title, 68),
            fontsize=13,
            loc="left",
            pad=14,
            color=ink,
            parse_math=False,
        )
    return ax
