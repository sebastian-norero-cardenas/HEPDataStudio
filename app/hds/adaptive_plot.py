# SPDX-License-Identifier: GPL-3.0-only
"""Measured values, candidate sites and the actual funded batch."""

import numpy as np
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

COLORS = ("#49d8bd", "#84b5ff", "#fb819d", "#8b93ae", "#ffc56c", "#c2a0ff")
PRINT = ("#00786f", "#235abc", "#c43d60", "#888fa4", "#ac5100", "#6e47b7")


def axis(name):
    return {
        "input.Mdm": "Mdm   [GeV]",
        "input.gZp": "gZp",
        "input.YpD": "YpD",
        "pt_min_gev": "Minimum pT   [GeV]",
        "abs_eta_max": "Maximum |η|",
    }.get(name, name[:48])


def draw(fig, a, view, printable=False):
    fig.clear()
    compact = not printable and fig.get_figheight() < 3.9
    bg, ink, muted, grid = (
        ("#ffffff", "#152740", "#4a5c76", "#d0dcea")
        if printable
        else ("#111520", "#ecf3ff", "#a9b6ce", "#263046")
    )
    c = PRINT if printable else COLORS
    fig.set_facecolor(bg)
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    ax.set_axisbelow(True)
    fig.subplots_adjust(
        left=0.112, right=0.961, bottom=0.164, top=0.828 if printable else 0.866
    )
    fs = 8.5
    ax.tick_params(colors=muted, which="both", labelsize=fs, pad=4, length=3)
    for axisline in (ax.xaxis, ax.yaxis):
        axisline.get_offset_text().set_color(muted)
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.grid(True, color=grid, lw=0.55)

    def labels(x, y):
        ax.set_xlabel(x, color=ink, labelpad=8, fontsize=10, parse_math=False)
        ax.set_ylabel(y, color=ink, labelpad=8, fontsize=10, parse_math=False)

    p = a.p
    q = a.queue
    n = len(q)
    xy = np.array([s.point for s in q]).reshape(-1, 2)
    indices = np.arange(n)
    coords = xy
    if view in ("Map", "Coverage"):
        if p.logx:
            ax.set_xscale("log")
        else:
            ax.xaxis.set_major_locator(MaxNLocator(nbins=8))
        if p.logy:
            ax.set_yscale("log")
        else:
            ax.yaxis.set_major_locator(MaxNLocator(nbins=7))
        labels(axis(p.x), axis(p.y))
        ax.margins(0.055, 0.078)
        if view == "Coverage":
            if a.cells:
                faces = [a.xy[list(t.parents)] for t in a.cells]
                dist = np.array([t.distance for t in a.cells])
                cmap = LinearSegmentedColormap.from_list(
                    "sampling",
                    ["#eff6fc", "#8bdcde", "#4783be"]
                    if printable
                    else ["#17223b", "#174654", "#317885"],
                )
                norm = Normalize(0, max(dist))
                mesh = PolyCollection(
                    faces, edgecolors=bg, linewidths=0.45, cmap=cmap, norm=norm
                )
                mesh.set_array(dist)
                ax.add_collection(mesh)
                cb = fig.colorbar(mesh, ax=ax, shrink=0.94, pad=0.025, aspect=24)
                cb.ax.tick_params(labelsize=8, colors=muted)
                cb.outline.set_edgecolor(grid)
                cb.set_label("Centre to nearest sample", color=ink, size=9)
            ax.scatter(*a.xy.T, s=9, color=muted, zorder=3)
            if a.review.any():
                ax.scatter(*a.xy[a.review].T, s=23, marker="x", color=c[2], zorder=3)
            note = f"{len(a.cells)} supported cells    ·    {a.uncertain} in review    ·    Distances in normalised coordinates"
            ax.set_title(
                "Sampling gaps    /    supported cells",
                color=ink,
                pad=14,
                loc="left",
                fontsize=10,
            )
        else:
            if a.edges:
                artist = LineCollection(
                    [a.xy[list(t.parents)] for t in a.edges],
                    colors=c[4],
                    linewidths=[
                        0.75 + 1.65 * len(t.codes) / len(a.codes) for t in a.edges
                    ],
                    alpha=0.58,
                    zorder=2,
                )
                artist.set_gid("brackets")
                ax.add_collection(artist)
            handles = []
            for j, tag in enumerate(("Low", "Both sides", "High", "Review")):
                mask = a.status == j
                if not mask.any():
                    continue
                dots = ax.scatter(
                    *a.xy[mask].T,
                    marker=("o", "D", "X", "s")[j],
                    facecolors=c[j] if j != 3 else "none",
                    edgecolors=bg if j != 3 else c[j],
                    linewidths=0.65,
                    s=(34 if j == 1 else 25) if len(mask) < 800 else 7,
                    zorder=3,
                )
                dots.set_gid("source-" + str(j))
                handles.append(
                    Line2D(
                        [],
                        [],
                        ls="none",
                        marker=("o", "D", "X", "s")[j],
                        color=c[j],
                        markersize=5,
                        label=tag,
                    )
                )
            for j, tag in enumerate(("Refine", "Explore")):
                if any(bool(t.codes) == (j == 0) for t in q):
                    handles.append(
                        Line2D(
                            [],
                            [],
                            marker="o",
                            lw=0,
                            color=c[4 + j],
                            markersize=8,
                            label=tag,
                        )
                    )
            ax.legend(
                handles=handles,
                ncol=len(handles),
                loc="lower center",
                bbox_to_anchor=(0.5, 1.02),
                frameon=False,
                handlelength=1.1,
                handletextpad=0.4,
                columnspacing=1.3,
                labelcolor=muted,
                fontsize=8,
            )
            note = f"{a.chosen:,} / {a.total:,} edge–scenario pairs targeted    ·    {a.blocked} blocked edges    ·    {len(a.codes)} scenarios"
        for j, site in enumerate(q):
            x, y = site.point
            color = c[4 if site.codes else 5]
            size = (94 if compact else 143 if printable else 203) if n <= 24 else 54
            dot = ax.scatter(
                x,
                y,
                s=size,
                marker="o",
                color=color,
                edgecolors=bg,
                linewidths=1.0,
                zorder=5,
            )
            dot.set_gid("proposal-" + str(j + 1))
            if n <= 24:
                ax.text(
                    x,
                    y,
                    str(j + 1),
                    fontsize=5.6 if compact else 6.6 if printable else 7.4,
                    fontweight="bold",
                    ha="center",
                    va="center_baseline",
                    color=bg,
                    zorder=6,
                )
    elif view == "Queue":
        ax.set_position([0.04, 0.12, 0.92, 0.735 if printable else 0.81])
        ax.axis("off")
        start = (min(n, p.rank) - 1) // 12 * 12 if n else 0
        indices = indices[start : start + 12]

        def row(y, fields, ink, bold):
            for x, v in zip((0.012, 0.099, 0.267, 0.466, 0.661, 0.854), fields):
                ax.text(
                    x,
                    y,
                    v,
                    transform=ax.transAxes,
                    ha="left",
                    va="center",
                    color=ink,
                    size=8.3,
                    weight="bold" if bold else "normal",
                    parse_math=False,
                )

        row(
            0.97,
            ("Rank", "Goal", p.x[:13], p.y[:13], "Source rows", "Changes"),
            muted,
            True,
        )
        pos = []
        for l, j in enumerate(indices):
            t = q[j]
            y = 0.89 - l * 0.074
            pos.append((0.05, y))
            ax.axhline(y + 0.037, color=grid, lw=0.7)
            rows = " / ".join(map(str, a.sources(t)))
            if len(rows) > 16:
                rows = rows[:14] + "…"
            row(
                y,
                (
                    str(j + 1),
                    t.kind,
                    f"{t.point[0]:.8g}",
                    f"{t.point[1]:.8g}",
                    rows,
                    str(len(t.codes)) if t.codes else "—",
                ),
                c[4] if t.codes else c[5],
                False,
            )
        coords = np.array(pos).reshape(-1, 2)
        ax.set(xlim=(0, 1), ylim=(0, 1))
        note = f"Ranks {start + 1 if n else 0}–{start + len(indices)} of {n}    ·    Full precision and all source rows in queue.csv"
    elif view == "Budget":
        x = np.arange(n + 1)
        counts = np.cumsum([0] + [len(t.codes) for t in q])
        coords = np.c_[x[1:], counts[1:]]
        ax.plot(x, counts, lw=1.9, color=c[1])
        ax.fill_between(x, counts, 0, color=c[1], alpha=0.10)
        for j, t in enumerate(q):
            ax.scatter(
                j + 1,
                counts[j + 1],
                s=46 if n < 40 else 12,
                color=c[4 if t.codes else 5],
                zorder=4,
                edgecolors=bg,
            )
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=9))
        ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=7))
        ax.set_xlim(-0.25, max(1, n) + 0.35)
        ax.set_ylim(0, max(1, counts[-1]) * 1.14)
        labels("New parameter points", "Edge–scenario pairs targeted")
        ax.set_title(
            f"{a.chosen:,} targeted   /   {a.total:,} available",
            loc="left",
            fontsize=11,
            pad=12,
            color=ink,
        )
        note = "Flat steps fund coverage. Each point costs one place in the batch."
    else:
        raise ValueError(view)
    if not n:
        ax.text(
            0.5,
            0.5,
            "No new sites for these settings",
            transform=ax.transAxes,
            ha="center",
            color=ink,
            bbox={"facecolor": bg, "edgecolor": grid, "boxstyle": "round,pad=.6"},
        )
    if printable:
        fig.text(
            0.04,
            0.944,
            a.title + "    /    " + view,
            color=ink,
            fontsize=13,
            weight="bold",
        )
        fig.text(
            0.96,
            0.944,
            f"{p.strategy}     ·     {n} proposals     /     {p.budget} slots",
            ha="right",
            color=muted,
            size=9,
        )
        fig.text(0.04, 0.035, note, color=muted, size=8)
    return ax, indices, coords, note
