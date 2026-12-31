# SPDX-License-Identifier: GPL-3.0-only
"""One renderer for the desktop canvas, Plot Studio and Composer."""

from dataclasses import replace

import numpy as np
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator

from .curves import LINES
from .studio_spec import SYMBOLS, Paint

DARK = (
    "#54e5cb",
    "#ba9bff",
    "#ffb56d",
    "#67b4ff",
    "#fe8ca6",
    "#c6e07d",
    "#e084ec",
    "#6bddff",
    "#f2d663",
    "#ee7778",
    "#90b5c6",
    "#cfbca5",
)
PRINT = (
    "#007e80",
    "#6c47c1",
    "#cb5b14",
    "#106dc9",
    "#c73d75",
    "#658502",
    "#963499",
    "#118ba8",
    "#956417",
    "#ba4141",
    "#345871",
    "#906139",
)
LOC = {
    "Lower centre": (0.329, 0.067),
    "Upper left": (0.055, 0.608),
    "Upper right": (0.610, 0.608),
    "Lower left": (0.055, 0.068),
    "Lower right": (0.61, 0.068),
}
MARKERS = ("Circle", "Square", "Triangle", "Diamond", "Down", "Hexagon")


def paints(r, dark):
    scatter = r.cfg.view == "Scatter"
    for i, a in enumerate(r.groups):
        style = (DARK if dark else PRINT)[i]
        mark = MARKERS[i % 6] if r.z is not None and r.cfg.group else "Circle"
        size = 4.4 if scatter and r.count < 500 else 2.65 if scatter else 4.6
        yield Paint(
            a.name,
            style,
            mark,
            size,
            0.88 if scatter else 0.95,
            "Points"
            if scatter or (r.cfg.view == "Errors" and not r.cfg.connect)
            else "Solid",
            1.45,
        )


def style(c, d):
    r = c.analysis
    paper = replace(
        d.paper,
        legend="Outside right"
        if r.cfg.view == "Errors"
        else "Upper left"
        if r.roi and r.cfg.position == "Upper right"
        else "Upper right",
    )
    return replace(d, layers=tuple(paints(r, False)), cmap=r.cfg.cmap, paper=paper)


def scatter(
    ax, r, styles, colors, normal, cmap, *, dark=False, zoom=False, raster=False
):
    k = "zoom" if zoom else "main"
    handles = []
    if len(r.context):
        j = r.context
        if zoom:
            j = j[r.inside(j)]
        if len(j):
            art = ax.scatter(
                r.x[j],
                r.y[j],
                s=5,
                linewidths=0,
                c=colors,
                alpha=0.33,
                zorder=1,
                gid=f"{k}-excluded",
                rasterized=raster,
            )
            handles.append((art, "Excluded"))
    for i, (a, p) in enumerate(zip(r.groups, styles, strict=True), 1):
        j = a.shown
        if zoom:
            j = j[r.inside(j)]
        mark = SYMBOLS[p.marker]
        kw = (
            {"color": p.color}
            if r.z is None
            else {"c": r.z[j], "norm": normal, "cmap": cmap}
        )
        if p.marker == "Ring":
            kw["facecolors"] = "none"
            if r.z is None:
                kw["edgecolors"] = p.color
        art = ax.scatter(
            r.x[j],
            r.y[j],
            s=(p.size * (1.2 if zoom else 1)) ** 2,
            marker=mark,
            alpha=p.alpha,
            linewidths=0.85 if p.marker in ("Ring", "Cross") else 0,
            gid=f"{k}-population-{i}",
            rasterized=raster,
            zorder=3,
            **kw,
        )
        if r.z is None or r.cfg.group:
            handles.append(
                (
                    Line2D(
                        [],
                        [],
                        ls="none",
                        color=p.color
                        if r.z is None
                        else ("#d2dcf7" if dark else "#27324a"),
                        marker=mark,
                        markerfacecolor="none" if p.marker == "Ring" else "auto",
                        ms=5,
                    ),
                    p.label,
                )
            )
        if len(j):
            art.set_picker(5)
    return handles


def curves(ax, r, styles):
    handles = []
    for i, (a, p) in enumerate(zip(r.groups, styles, strict=True), 1):
        ls = LINES[p.stroke]
        kw = {"color": p.color, "alpha": p.alpha, "lw": p.weight, "ls": ls}
        mark = SYMBOLS[p.marker]
        if r.cfg.view == "Errors":
            for axis, (lo, hi, ok) in r.errors.items():
                j = a.rows[ok[a.rows]]
                if not len(j):
                    continue
                x, y = r.x[j], r.y[j]
                args = (y, lo[j], hi[j]) if axis == "x" else (x, lo[j], hi[j])
                (ax.hlines if axis == "x" else ax.vlines)(
                    *args,
                    color=p.color,
                    alpha=p.alpha,
                    lw=p.weight * 0.78,
                    gid=f"errors-{axis}-{i}",
                )
                for side, z in enumerate((lo, hi)):
                    ax.plot(
                        z[j] if axis == "x" else x,
                        y if axis == "x" else z[j],
                        marker="|" if axis == "x" else "_",
                        color=p.color,
                        ms=6,
                        ls="none",
                        alpha=p.alpha,
                        gid=f"caps-{axis}-{i}-{side}",
                    )
        for j, path in enumerate(a.paths, 1):
            name = f"run-{i}-{j}"
            if path.lower is not None:
                if len(path.x) == 1:
                    ax.vlines(
                        path.x,
                        path.lower,
                        path.upper,
                        color=p.color,
                        gid=name + "-single",
                        lw=p.weight,
                    )
                else:
                    ax.fill_between(
                        path.x,
                        path.lower,
                        path.upper,
                        color=p.color,
                        alpha=0.24 * p.alpha,
                        lw=0,
                        gid=name + "-area",
                    )
                for side, bound in (("lower", path.lower), ("upper", path.upper)):
                    ax.plot(
                        path.x,
                        bound,
                        gid=name + "-" + side,
                        **{**kw, "lw": p.weight * 0.77},
                    )
            if path.y is not None:
                ax.plot(path.x, path.y, gid=name, **kw)
                if len(path.x) == 1 and r.cfg.view == "Steps":
                    ax.plot(
                        path.x,
                        path.y,
                        marker=mark,
                        color=p.color,
                        ms=p.size,
                        ls="none",
                        gid=name + "-single",
                    )
        if r.cfg.view == "Errors" or (r.cfg.view == "Band" and r.y is not None):
            ax.plot(
                r.x[a.rows],
                r.y[a.rows],
                ls="none",
                marker=mark,
                ms=p.size,
                mec=p.color,
                mfc="none" if p.marker == "Ring" else p.color,
                alpha=p.alpha,
                gid=f"centres-{i}",
            )
        legend = (
            Patch(facecolor=p.color, alpha=0.4)
            if r.cfg.view == "Band"
            else Line2D(
                [],
                [],
                marker=mark if r.cfg.view == "Errors" else "None",
                ms=p.size,
                **kw,
            )
        )
        label = p.label if len(styles) > 1 or r.cfg.group else ""
        if r.meaning:
            label = " · ".join(t for t in (label, r.meaning) if t)
        if label:
            handles.append((legend, label))
    return handles


def paint(fig, ax, r, d=None, compact=False):
    from .press_render import scale

    dark = d is None
    styles = tuple(paints(r, True)) if dark else d.layers
    c = r.cfg
    ink, muted, grid, bg = (
        ("#edf1fc", "#afbed9", "#293346", "#111520")
        if dark
        else ("#162844", "#455e81", "#dbe5ef", "#ffffff")
    )
    if dark:
        ax.set_facecolor(bg)
        if c.logx:
            ax.set_xscale("log")
        if c.logy:
            ax.set_yscale("log")
        for sp in ax.spines.values():
            sp.set_color(grid)
        ax.grid(True, lw=0.6, c=grid)
        ax.tick_params(which="both", colors=muted, labelsize=9)
        ax.set_axisbelow(True)
        ax.set_xlabel(r.labels[0], color=ink, labelpad=8, parse_math=False)
        ax.set_ylabel(r.labels[1], color=ink, labelpad=9, parse_math=False)
    zoom = None
    if c.view != "Scatter":
        handles = curves(ax, r, styles)
        ax.margins(x=0.045, y=0.10)
    else:
        cmap = c.cmap if dark else d.cmap
        raster = False if dark else d.raster
        normal = None
        if r.z is not None:
            normal = Normalize(*r.color_range)
            if not dark:
                from matplotlib.cm import ScalarMappable

                from .project import require

                sm = ScalarMappable(norm=normal, cmap=cmap)
                sm.set_array(r.z[r.valid])
                require(
                    d.art.scale.norm != "Log"
                    or r.color_range[0] > 0
                    or d.art.scale.low is not None,
                    "Check logarithmic colour limits.",
                )
                scale(fig, ax, sm, d, d.colorlabel)
                normal, cmap = sm.norm, sm.cmap
        handles = scatter(ax, r, styles, muted, normal, cmap, dark=dark, raster=raster)
        ax.update_datalim(np.column_stack((r.x[r.valid], r.y[r.valid])))
        ax.margins(x=0.05, y=0.09)
        ax.autoscale_view()
        if dark and r.z is not None:
            cb = fig.colorbar(ax.collections[-1], ax=ax, pad=0.02, aspect=34)
            cb.outline.set_visible(False)
            cb.set_label(c.color, color=ink, parse_math=False)
            cb.ax.tick_params(labelsize=8, colors=muted, length=2)
        if r.roi:
            zoom = ax.inset_axes([*LOC[c.position], 0.335, 0.313], zorder=7)
            zoom.set_facecolor("#1b2333" if dark else "#f7faff")
            for sp in zoom.spines.values():
                sp.set_color(muted)
            zoom.tick_params(
                which="both",
                labelsize=6 if compact else 7,
                colors=muted,
                pad=1.6,
                length=2,
            )
            for log, axis in [(c.logx, zoom.xaxis), (c.logy, zoom.yaxis)]:
                if not log:
                    axis.set_major_locator(MaxNLocator(3, prune="both"))
            if c.logx:
                zoom.set_xscale("log")
            if c.logy:
                zoom.set_yscale("log")
            zoom.set_xlim(*r.roi[:2])
            zoom.set_ylim(*r.roi[2:])
            zoom.grid(True, lw=0.45, c=grid)
            zoom.set_axisbelow(True)
            scatter(
                zoom,
                r,
                styles,
                muted,
                normal,
                cmap,
                dark=dark,
                zoom=True,
                raster=raster,
            )
            line = ax.indicate_inset_zoom(
                zoom,
                edgecolor="#92b8e5" if dark else "#526481",
                alpha=0.92,
                lw=1.1,
                zorder=4,
            )
            line.set_gid("linked-inset")
    handles = [(a, k) for a, k in handles if k]
    if dark and handles:
        leg = ax.legend(
            [h for h, k in handles],
            [k for h, k in handles],
            loc="best"
            if c.view == "Errors"
            else "upper left"
            if r.roi and c.position == "Upper right"
            else "upper right",
            ncols=2 if len(handles) > 5 else 1,
            fontsize=8.6,
            labelcolor=ink,
            facecolor=bg,
            edgecolor="none",
            framealpha=0.84,
        )
        for t in leg.get_texts():
            t.set_parse_math(False)
    return handles, zoom
