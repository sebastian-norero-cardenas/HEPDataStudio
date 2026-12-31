# SPDX-License-Identifier: GPL-3.0-only
"""Corner and density graphics. Both live views and output use the same geometry."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_rgb
from matplotlib.patches import Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter, MaxNLocator

MINT = "#4af0cf"
BLUE = "#9a91f8"
CARD = "#111520"
LABEL = "#acb9d2"
FG = "#eff2fc"
GAP = 0.024
PAD = 0.066


def short(v):
    x = float(v)
    if x == 0:
        return "0"
    if abs(x) >= 10000 or abs(x) < 0.001:
        return f"{x:.1e}".replace("e-0", "e-").replace("e+0", "e")
    return f"{x:.4g}"


def rtext(v, places=2):
    if v is None:
        return "—"
    if abs(v) < 0.5 * 10**-places:
        return f"{0:.{places}f}"
    return f"{v:+.{places}f}".replace("-", "−")


def unit(d, rows):
    z = d.axis
    if z[0] == z[-1]:
        return np.full(len(rows), 0.5)
    return PAD + (1 - 2 * PAD) * ((d.display[rows] - z[0]) / (z[-1] - z[0]))


def unproject(d, u):
    if u <= PAD:
        return float(d.edges[0])
    if u >= 1 - PAD:
        return float(d.edges[-1])
    lo, hi = d.axis[[0, -1]]
    return d.physical(lo + (hi - lo) * (u - PAD) / (1 - 2 * PAD))


def blend(a, b, f):
    return (1 - f) * np.array(to_rgb(a)) + f * np.array(to_rgb(b))


def caption(d):
    name = d.label
    if len(name) > 20:
        name = name[:18] + "…"
    return name + ("  · log" if d.log else "")


def matrix_plot(fig, a, paper=False):
    fig.clear()
    bg, fg, mute = ("#ffffff", "#19233b", "#44516b") if paper else (CARD, FG, LABEL)
    cell, edge, base, active = (
        ("#f4f6fc", "#dce2ef", "#877bc6", "#007e73") if paper else ("#171e2d", "#282f44", BLUE, MINT)
    )
    fig.set_facecolor(bg)
    n = len(a.dims)
    spec = a.spec
    ax = fig.add_axes([0.063, 0.014, 0.923, 0.922] if not paper else [0.077, 0.043, 0.893, 0.842])
    ax.set(xlim=(0, n), ylim=(0, n))
    ax.set_axis_off()
    scale = min(fig.get_figwidth() * 0.92, fig.get_figheight() * 0.92) * 72 / n
    fs = max(6, min(10, scale * 0.097))
    textsize = max(8, min(21, scale * 0.195))
    selected = bool(len(a.ids) < a.study.src.size)

    def text(x, y, v, c, size=fs, bold=False, rotation=0, ha="center"):
        ax.text(
            x,
            y,
            v,
            ha=ha,
            va="center",
            rotation=rotation,
            fontsize=size,
            weight="bold" if bold else "normal",
            color=c,
            parse_math=False,
            clip_on=False,
        )

    for i, d in enumerate(a.dims):
        cap = caption(d)
        capsize = min(fs, scale * 1.48 / max(1, len(cap)))
        text(i + 0.5, n + 0.112 * n / 4, cap, fg if i in (spec.x, spec.y) else mute, capsize, True)
        text(-0.115 * n / 4, n - i - 0.5, cap, fg if i in (spec.x, spec.y) else mute, capsize, True, 90)
    for i, y in enumerate(a.dims):
        bottom = n - i - 1
        for j, x in enumerate(a.dims):
            key = f"{j + 1}-{i + 1}"
            focused = min(spec.x, spec.y) == j and max(spec.x, spec.y) == i
            p = a.pairs[i, j]
            heat = i != j and (i < j or spec.matrix == "Correlation")
            color = cell
            if heat and p.r is not None:
                tone = (
                    ("#5f4ac2" if paper else "#7651da")
                    if p.r < 0
                    else ("#189887" if paper else "#0d9e90")
                )
                color = blend(cell, tone, 0.09 + abs(p.r) * (0.37 if paper else 0.6))
            elif focused:
                color = blend(cell, active, 0.055)
            ax.add_patch(
                Rectangle(
                    (j + GAP, bottom + GAP),
                    1 - 2 * GAP,
                    1 - 2 * GAP,
                    facecolor=color,
                    edgecolor=active if focused else edge,
                    lw=1.35 if focused else 0.6,
                    gid=f"cell-{key}",
                )
            )
            if heat:
                v = p.r
                value = rtext(v)
                text(j + 0.5, bottom + 0.56, value, fg, textsize, True)
                text(
                    j + 0.5,
                    bottom + 0.33,
                    f"n = {p.selected:,}",
                    mute if paper else "#d3d9ee",
                    max(6, fs - 0.7),
                )
                if v is not None:
                    ax.plot([j + 0.235, j + 0.765], [bottom + 0.17] * 2, lw=1.4, color=edge)
                    ax.plot(
                        [j + 0.5, j + 0.5 + 0.265 * v],
                        [bottom + 0.17] * 2,
                        lw=2.1,
                        color=active if v > 0 else base,
                    )
            elif i == j:
                height = max(1, int(x.counts.max()))
                width = (1 - 2 * PAD) / len(x.counts)
                start = j + PAD + np.arange(len(x.counts)) * width
                for counts, c, tag in [(x.counts, base, "full"), (x.subset, active, "selected")]:
                    rects = ax.bar(
                        start,
                        counts / height * 0.71,
                        width=width * 0.87,
                        align="edge",
                        bottom=bottom + 0.178,
                        color=c,
                        alpha=0.67 if tag == "full" else 0.95,
                        lw=0,
                        zorder=2,
                    )
                    for k, rect in enumerate(rects):
                        rect.set_gid(f"hist-{i + 1}-{tag}-{k + 1}")
                if scale >= 65:
                    left = short(x.edges[0])
                    right = short(x.edges[-1])
                    small = min(fs * 0.82, 0.71 * scale / max(len(left), len(right)))
                    text(j + PAD, bottom + 0.098, left, mute, small, ha="left")
                    text(j + 1 - PAD, bottom + 0.098, right, mute, small, ha="right")
            else:
                valid = x.valid & y.valid
                for rows, col, tag in [
                    (np.flatnonzero(valid & ~a.keep), base, "context"),
                    (np.flatnonzero(valid & a.keep), active, "selected"),
                ]:
                    if not len(rows):
                        continue
                    bright = tag == "selected" and selected
                    alpha = (
                        0.92
                        if bright
                        else 0.70
                        if len(rows) < 500
                        else 0.35
                        if len(rows) < 4000
                        else 0.15
                    )
                    ms = min(20, (scale * 0.043) ** 2) if bright else min(9, (scale * 0.03) ** 2)
                    if len(rows) > 1000:
                        ms = min(ms, 2.3)
                    ax.scatter(
                        j + unit(x, rows),
                        bottom + unit(y, rows),
                        s=ms,
                        facecolor=col,
                        alpha=alpha,
                        edgecolor="none",
                        zorder=3 if bright else 2,
                        gid=f"pair-{key}-{tag}",
                        rasterized=len(rows) > 2500,
                    )
    if paper:
        fig.text(
            0.077, 0.956, f"{spec.matrix}    /    {spec.method}", fontsize=14, weight="bold", color=fg
        )
        fig.text(
            0.97,
            0.953,
            f"{len(a.ids):,} of {a.study.src.size:,} rows    ·    Pairwise valid n",
            ha="right",
            color=mute,
            fontsize=10,
        )
        fig.text(
            0.077,
            0.013,
            "Teal marks selected rows    ·    Purple marks context    ·    Diagonal counts share a scale within each variable",
            fontsize=8.4,
            color=mute,
        )
    return ax


def crosshair(matrix, plane, a, row):
    if row is None:
        return []
    marks = []
    n = len(a.dims)
    for i, y in enumerate(a.dims):
        if not y.valid[row]:
            continue
        for j, x in enumerate(a.dims[:i]):
            if not x.valid[row] or a.spec.matrix != "Corner":
                continue
            marks.append(
                matrix.scatter(
                    j + unit(x, [row]),
                    n - 1 - i + unit(y, [row]),
                    s=67,
                    facecolor="none",
                    edgecolor="#ffffff",
                    lw=1.1,
                    zorder=5,
                )
            )
    if a.x.valid[row] and a.y.valid[row]:
        marks.append(
            plane.scatter(
                [a.x.display[row]],
                [a.y.display[row]],
                s=124,
                facecolor="none",
                edgecolor="#ffffff",
                lw=1.4,
                zorder=6,
            )
        )
    return marks


def ticks(axis, d):
    if d.log:
        low, high = d.axis[0], d.axis[-1]
        pos = np.arange(np.ceil(low), np.floor(high) + 1)
        if len(pos) >= 2:
            axis.set_major_locator(FixedLocator(pos[:: max(1, int(np.ceil(len(pos) / 5)))]))
        else:
            axis.set_major_locator(MaxNLocator(4))
        axis.set_major_formatter(
            FuncFormatter(lambda z, _: short(10.0 ** float(z)) if -323 < z < 308 else "")
        )
    else:
        axis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=2))


def pair_plot(fig, a, paper=False):
    fig.clear()
    bg, fg, mute, grid = (
        ("#ffffff", "#1e2840", "#384a66", "#dfe5ef") if paper else (CARD, FG, LABEL, "#293047")
    )
    base, active = ("#8178bd", "#006f64") if paper else (BLUE, MINT)
    density = a.spec.projection == "Density"
    fig.set_facecolor(bg)
    ax = fig.add_axes(
        [0.148, 0.21, 0.804, 0.62] if paper else [0.153, 0.189, 0.798, 0.627 if density else 0.769]
    )
    ax.set_facecolor("#f7f8fc" if paper else "#151b29")
    ax.set_axisbelow(True)
    ax.grid(True, color=grid, lw=0.55)
    for line in ax.spines.values():
        line.set_color(grid)
    ax.tick_params(colors=mute, labelsize=8 if not paper else 9, pad=4, length=0)
    dx, dy = a.x, a.y
    for axis, d, setter, label in [
        (ax.xaxis, dx, ax.set_xlim, ax.set_xlabel),
        (ax.yaxis, dy, ax.set_ylim, ax.set_ylabel),
    ]:
        e = d.axis
        gap = (e[-1] - e[0]) * 0.037 or 0.5
        setter(e[0] - gap, e[-1] + gap)
        ticks(axis, d)
        label(caption(d), fontsize=9 if not paper else 11, color=fg, labelpad=6, parse_math=False)
        axis.get_offset_text().set_color(mute)
    if density:
        cmap = LinearSegmentedColormap.from_list(
            "counts",
            ["#ccc7ef", "#7561cd", "#1b83bd", "#006661"]
            if paper
            else ["#413679", "#7759d5", "#378ee3", "#44dddc"],
        )
        vmax = max(1, int(a.density.max()))
        norm = Normalize(0.5, vmax + 0.5)
        mesh = ax.pcolormesh(
            dx.axis, dy.axis, np.ma.masked_equal(a.density, 0), cmap=cmap, norm=norm, zorder=1
        )
        mesh.set_gid("density")
        cax = fig.add_axes([0.153, 0.901 if not paper else 0.872, 0.798, 0.027 if not paper else 0.018])
        cax.imshow(np.arange(256)[None, :], aspect="auto", cmap=cmap, extent=[0.5, vmax + 0.5, 0, 1])
        cax.set_axis_off()
        for xpos, ha, label in [
            (0, "left", "1"),
            (0.5, "center", "Source count / bin"),
            (1, "right", f"{vmax:,}"),
        ]:
            cax.text(
                xpos, 1.45, label, ha=ha, va="bottom", transform=cax.transAxes, color=mute, fontsize=8
            )
    if not density:
        rows = a.rows[~a.keep[a.rows]]
        if len(rows):
            ax.scatter(
                dx.display[rows],
                dy.display[rows],
                s=16 if len(rows) < 600 else 3,
                alpha=0.62 if len(rows) < 600 else 0.25,
                c=base,
                edgecolor="none",
                gid="source-context",
                rasterized=len(rows) > 2500,
            )
    rows = a.chosen
    if len(rows) and (not density or len(a.ids) < a.study.src.size):
        ax.scatter(
            dx.display[rows],
            dy.display[rows],
            s=37 if len(rows) < 70 else 14 if len(rows) < 700 else 3,
            facecolor=active,
            alpha=1 if len(rows) < 200 else 0.5,
            edgecolor=bg if len(rows) < 700 else "none",
            lw=0.8,
            zorder=3,
            gid="selected-points",
            rasterized=len(rows) > 2500,
        )
    if not len(a.rows):
        ax.text(
            0.5, 0.5, "No valid pairs", transform=ax.transAxes, ha="center", va="center", color=mute
        )
    if paper:
        fig.text(
            0.15,
            0.95,
            f"{a.spec.projection}    /    {a.spec.method}    {rtext(a.pair.r, 4)}",
            fontsize=14,
            weight="bold",
            color=fg,
        )
        fig.text(
            0.15,
            0.037,
            f"{a.pair.n:,} valid source pairs    ·    {a.pair.selected:,} valid selected pairs    ·    Unit counts",
            color=mute,
            fontsize=9,
        )
    return ax
