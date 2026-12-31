# SPDX-License-Identifier: GPL-3.0-only
"""Views of evaluated points, individual boundaries and a three-valued expression."""

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator

from .constraints import Test
from .decisions import COLOURS, PRINT, STATES, coord, count, geometry, interp, label

BG = "#111520"
PALETTE = (
    "#9f95ff",
    "#66c2ff",
    "#ef9eca",
    "#a2da85",
    "#f9b284",
    "#82dfc0",
    "#ddaefa",
    "#6c9aff",
)


def short(t, n=36):
    return t if len(t) <= n else t[: n - 1] + "…"


def heading(a, view):
    if view == "Boundary":
        return f"{a.keys[a.cfg.focus]}    ·    {label(a.current.rule)}"
    if view == "Logic tree":
        return "Decision path"
    return (
        "Direct detection   ·   SI"
        if a.cfg.px == "mass_GeV"
        and a.cfg.py == "input.gZp"
        and "SI_mean_pb" in [coord(r.rule)[1] for r in a.results.values()]
        else "Parameter selection"
    )


def region(ax, r, col):
    t = r.rule
    lines = []

    def line(x, y):
        lines.append(
            ax.plot(
                x, y, c=col, lw=1.9, zorder=4, marker="o" if len(x) == 1 else None, ms=4
            )[0]
        )

    if isinstance(t, Test):
        x = r.x[np.isfinite(r.x)]
        l, h = t.curve.span
        if len(x) and np.ptp(x) > 0:
            p = np.ptp(x) * 0.05
            lo, hi = np.min(x) - p, np.max(x) + p
            if hi > l and lo < h:
                l, h = max(l, lo), min(h, hi)
        u, v = t.curve.line(t.mode, l, h)
        line(u, v)
        return
    _, runs, shape = geometry(t)
    m = t.mapping
    if m.polygon:
        for ring in [shape.exterior, *shape.interiors]:
            line(*ring.xy)
        if m.window:
            x1, x2, y1, y2 = m.window
            ax.plot([x1, x2, x2, x1, x1], [y1, y1, y2, y2, y1], c=col, ls="--", lw=1.1)
        return
    # For long reference curves draw the interval around a narrow scan.
    xx = r.x[np.isfinite(r.x)]
    if m.mode in ("Log X", "Log-log"):
        xx = xx[xx > 0]
    clip = None
    if (
        m.mode != "Bins"
        and len(xx)
        and 0 < np.ptp(xx) < (runs[-1][-1].x - runs[0][0].x) / 8
    ):
        pad = np.ptp(xx) * 0.06
        if any(g[0].x <= xx.max() and g[-1].x >= xx.min() for g in runs):
            clip = (xx.min() - pad, xx.max() + pad)
    for g in runs:
        v = np.array([p.x for p in g])
        low = np.array([p.low if m.band else p.y for p in g])
        high = np.array([p.high for p in g]) if m.band else low
        if m.mode == "Bins":
            x = np.asarray([(p.left, p.right) for p in g]).flatten()
            y, z = np.repeat(low, 2), np.repeat(high, 2)
        else:
            first, last = (
                (max(v[0], clip[0]), min(v[-1], clip[1])) if clip else (v[0], v[-1])
            )
            if first > last:
                continue
            x = np.unique(
                np.r_[
                    v[(v >= first) & (v <= last)],
                    (np.geomspace if m.mode in ("Log X", "Log-log") else np.linspace)(
                        first, last, min(1000, len(g) * 40)
                    ),
                ]
            )
            y, z = interp(x, v, low, m.mode), interp(x, v, high, m.mode)
        line(x, y)
        if m.band:
            line(x, z)
            ax.fill_between(x, y, z, color=col, alpha=0.16, zorder=1)
            if len(x) == 1:
                ax.vlines(x, y, z, color=col, lw=1.5)


def tree(ax, a, colors, ink, muted, grid, dark, j=None):
    ax.clear()
    ax.set_axis_off()
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    positions = []
    branches = []
    leaves = 0

    def place(n, d):
        nonlocal leaves
        if not n.children:
            x = leaves + 0.5
            leaves += 1
        else:
            xs = [place(c, d + 1) for c in n.children]
            x = sum(xs) / len(xs)
            for u in xs:
                branches.append((x, d, u, d + 1))
        positions.append((n, x, d))
        return x

    place(a.root, 0)
    levels = max(v[2] for v in positions) + 1
    if leaves > 6 or levels > 6:
        ax.text(
            0.02,
            0.94,
            "Expanded logic in trace.csv   ·   Counts per rule",
            color=ink,
            fontsize=10,
        )
        for i, k in enumerate(a.keys):
            r = a.results[k]
            ax.text(
                0.02,
                0.82 - i * 0.105,
                k + "   " + short(label(r.rule), 25),
                color=muted,
                fontsize=9,
                parse_math=False,
            )
            for z, val in enumerate(count(r.state)):
                ax.text(
                    0.54 + 0.15 * z,
                    0.82 - i * 0.105,
                    f"{val:,}",
                    color=colors[z],
                    fontsize=9,
                )
        return

    def xy(x, d):
        return x / leaves, 1 - (d + 0.5) / levels

    for x, d, u, v in branches:
        x, y = xy(x, d)
        u, w = xy(u, v)
        mid = (y + w) / 2
        ax.plot(
            [x, x, u, u],
            [y, mid, mid, w],
            color="#617391" if dark else "#8295af",
            lw=1.15,
            zorder=1,
        )
    width = min(0.41, 0.9 / leaves)
    height = min(0.29, 0.75 / levels)
    for n, x, d in positions:
        x, y = xy(x, d)
        vals = a.trace[n]
        tone = (
            colors[int(vals[j])]
            if j is not None
            else ("#ac9bf9" if dark else "#5e53ac")
        )
        ax.add_patch(
            FancyBboxPatch(
                (x - width / 2, y - height / 2),
                width,
                height,
                boxstyle="round,pad=0.002,rounding_size=0.021",
                ec=tone,
                fc="#192134" if dark else "#fafbff",
                lw=1.25,
                zorder=2,
            )
        )
        title = (
            n.op
            if n.children
            else n.op + " · " + short(label(a.results[n.op].rule), max(5, 39 // leaves))
        )
        ax.text(
            x,
            y + 0.17 * height,
            title,
            ha="center",
            va="center",
            color=ink,
            fontsize=8.6 if leaves < 4 else 7.2,
            fontweight="semibold",
            parse_math=False,
        )
        if j is not None:
            ax.text(
                x,
                y - 0.19 * height,
                STATES[int(vals[j])],
                ha="center",
                va="center",
                color=tone,
                fontsize=8.8,
            )
        else:
            for i, num in enumerate(count(vals)):
                ax.text(
                    x + (i - 1) * width * 0.306,
                    y - 0.19 * height,
                    f"{num:,}",
                    ha="center",
                    va="center",
                    color=colors[i],
                    fontsize=8.2 if leaves < 4 else 6.9,
                )


def draw(fig, a, view, dark=True, j=None):
    ax = fig.add_subplot()
    ink, muted, grid = (
        ("#edf2ff", "#b0c0d9", "#2b354a") if dark else ("#182743", "#435777", "#d8e2ee")
    )
    colors = COLOURS if dark else PRINT
    ax.set_facecolor(BG if dark else "white")
    fig.set_facecolor(BG if dark else "white")
    if not dark:
        fig.suptitle(
            short(heading(a, view), 59),
            color=ink,
            fontsize=13,
            fontweight="bold",
            parse_math=False,
        )
    if view == "Logic tree":
        tree(ax, a, colors, ink, muted, grid, dark, j)
        if not dark:
            fig.supxlabel(
                "Pass      /      Fail      /      Unknown       ·       "
                + short(a.root.text, 58),
                fontsize=9,
                color=ink,
            )
        return ax, None
    c = a.cfg
    boundary = view == "Boundary"
    if boundary:
        r = a.current
        x, y = r.x, r.y
        t = r.rule
        zx, zy, xu, yu = coord(t)
        weight = t.weight if isinstance(t, Test) else t.mapping.weight
        titlex = f"{zx}  [{xu}]"
        titley = (f"{weight} × " if weight else "") + f"{zy}  [{yu}]"
        states = r.state
        region(ax, r, "#aba1ff" if dark else "#4740a3")
        if isinstance(t, Test) and t.curve.native:
            titlex = "Mass  [GeV]"
            titley = "ξ × σ SI  [cm²]" if weight else "σ SI  [cm²]"
        logx, logy = False, False
        if isinstance(t, Test):
            logx = t.mode in ("Log X", "Log-log")
            logy = t.mode in ("Log Y", "Log-log") or bool(t.curve.native)
        else:
            logx = t.mapping.mode in ("Log X", "Log-log")
            logy = t.mapping.mode in ("Log Y", "Log-log")
    else:
        x, y, states = a.x, a.y, a.joint
        logx, logy = c.logx, c.logy
        titlex, titley = c.px, c.py
        if c.px == "mass_GeV":
            titlex = "Mass  [GeV]"
        if c.py == "input.gZp":
            titley = "Portal coupling   gZ′"
    mask = np.isfinite(x) & np.isfinite(y)
    if logx:
        mask &= x > 0
    if logy:
        mask &= y > 0
    for log, axis in ((logx, ax.xaxis), (logy, ax.yaxis)):
        if not log:
            axis.set_major_locator(MaxNLocator(8))
    if logx and (mask.any() or ax.has_data()):
        ax.set_xscale("log")
    if logy and (mask.any() or ax.has_data()):
        ax.set_yscale("log")
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.set_axisbelow(True)
    ax.grid(True, color=grid, lw=0.63)
    ax.tick_params(which="both", colors=muted, labelsize=9)
    ax.set_xlabel(titlex, parse_math=False, color=ink, labelpad=8)
    ax.set_ylabel(titley, parse_math=False, color=ink, labelpad=8)
    n = int(mask.sum())
    markers = ("o", "X", "D")
    size = 53 if n < 300 else 25 if n < 900 else 13 if n < 4000 else 5
    for i, col in enumerate(colors):
        ok = mask & (states == i)
        ax.scatter(
            x[ok],
            y[ok],
            s=size * (0.69 if i == 2 else 1),
            marker=markers[i],
            c=col,
            lw=0.35 if n < 300 else 0,
            alpha=0.92 if n < 900 else 0.82,
            zorder=3,
            gid="points-" + STATES[i],
        )
    if not n:
        ax.text(
            0.5,
            0.5,
            "No plottable coordinates",
            transform=ax.transAxes,
            color=ink,
            ha="center",
        )
    ax.margins(x=0.06, y=0.095)
    if not dark:
        handles = [
            Line2D(
                [],
                [],
                ls="none",
                marker=markers[i],
                c=col,
                ms=6,
                label=f"{STATES[i]}  {count(states)[i]:,}",
            )
            for i, col in enumerate(colors)
        ]
        if boundary:
            handles.append(Line2D([], [], c="#4740a3", lw=2, label="Reference"))
        ax.legend(
            handles=handles,
            loc="upper center",
            bbox_to_anchor=(0.5, 1.123),
            ncols=4,
            fontsize=9,
            frameon=False,
            labelcolor=ink,
        )
        fig.supxlabel(
            (
                "Individual rule " + a.keys[c.focus]
                if boundary
                else short(a.root.text, 58)
            )
            + f"    ·    {n:,} / {len(states):,} plotted",
            color=muted,
            fontsize=8,
        )
    return ax, (x, y, mask)
