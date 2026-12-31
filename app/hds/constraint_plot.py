# SPDX-License-Identifier: GPL-3.0-only
"""A diagnostic view and a publication view share the same sampled bounds."""

import csv
import io
from dataclasses import replace
from pathlib import Path

import numpy as np

from .constraints import COLORS, INKS, PALETTE, STATES
from .project import require

PRINT = (
    "#285ec4",
    "#8045cc",
    "#0087a6",
    "#ab5427",
    "#ad3271",
    "#348333",
    "#897b16",
    "#3d4451",
)
MARKS = ("o", "X", "D", "P")


def axis_titles(r):
    t = r.test
    if t.curve.native:
        return r"Mass  $m_\chi$   [GeV]", (
            r"$\xi\,\sigma_{p}^{\rm SI}$" if t.weight else r"$\sigma_{p}^{\rm SI}$"
        ) + "   [cm²]"
    return f"{t.x}   [{t.curve.xu}]", (
        t.weight + " × " if t.weight else ""
    ) + f"{t.y}   [{t.curve.yu}]"


def plane(s, a, view):
    if view == "Projection" or not a.current:
        x = s.src.values(a.cfg.px)[a.rows]
        y = s.src.values(a.cfg.py)[a.rows]
        return x, y, (a.cfg.px, a.cfg.py), a.cfg.logx, a.cfg.logy
    r = a.current
    x = r.x
    y = r.ratio if view == "Ratio" else r.y
    titles = axis_titles(r)
    if view == "Ratio":
        titles = (titles[0], "Value / bound   ·   " + r.test.curve.name)
    finite = y[np.isfinite(y)]
    logy = bool(r.test.curve.native and (not len(finite) or min(finite) > 0))
    return x, y, titles, False, logy


def span(x):
    f = x[np.isfinite(x)]
    if not len(f):
        return None
    lo, hi = float(min(f)), float(max(f))
    dx = (hi - lo) * 0.055 if hi > lo else abs(lo) * 0.05 or 1.0
    return lo - dx, hi + dx


def draw(fig, s, a, view, printable=False):
    fig.clear()
    face, sub, grid, ink = (
        ("#ffffff", "#425570", "#d8e3ee", "#172942")
        if printable
        else ("#111520", "#a3b2cc", "#283044", "#ecf2ff")
    )
    fig.set_facecolor(face)
    ax = fig.add_subplot()
    fig.subplots_adjust(
        left=0.14 if printable else 0.135,
        right=0.968,
        top=0.83 if printable else 0.88,
        bottom=0.165,
    )
    ax.set_facecolor(face)
    ax.set_axisbelow(True)
    ax.grid(True, color=grid, lw=0.62)
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.tick_params(which="both", colors=sub, labelsize=9, length=3, pad=5)
    ax.xaxis.get_offset_text().set_color(sub)
    ax.yaxis.get_offset_text().set_color(sub)
    r = a.current
    atlas = view == "Atlas" and bool(r)
    x, y, (xl, yl), lx, ly = plane(s, a, view)
    valid = np.isfinite(x) & np.isfinite(y)
    if lx:
        valid &= x > 0
    if ly:
        valid &= y > 0
    if atlas:
        valid[:] = False
        lx = ly = all(t.test.curve.native for t in a.lines.values())
        if r.test.curve.native:
            yl = r"Observed SI upper limit   [cm²]"
    if lx:
        ax.set_xscale("log")
    if ly:
        ax.set_yscale("log")
    ax.set_xlabel(
        xl,
        color=ink,
        fontsize=10,
        labelpad=9,
        parse_math=bool(r and r.test.curve.native and view != "Projection"),
    )
    ax.set_ylabel(
        yl,
        color=ink,
        fontsize=10,
        labelpad=9,
        parse_math=bool(r and r.test.curve.native and view != "Projection"),
    )
    palette = INKS if printable else COLORS
    lines = PRINT if printable else PALETTE
    if view == "Ratio" and r:
        ax.axhline(
            1, color=lines[a.cfg.focus], linestyle="--", lw=1.5, label="Equality"
        )
    if view in ("Limits", "Atlas") and r:
        bounds = span(x) if not atlas else None
        for i, res in a.lines.items():
            t = res.test
            c = t.curve
            xx, yy = c.line(t.mode, *(bounds or ()))
            if not len(xx):
                continue
            title = (c.name if len(c.name) <= 19 else c.name[:16] + "…") + (
                " · " + c.cl[:14] if atlas and c.cl and len(a.lines) < 3 else ""
            )
            ax.plot(
                xx,
                yy,
                color=lines[i],
                lw=2.1 if i == a.cfg.focus else 1.7,
                ls=("-", "--", "-.", ":")[i % 4],
                label=title,
                zorder=3,
            )[0].set_gid("bound-" + str(i + 1))
            if atlas:
                idx = np.asarray(c.x)
                take = (idx >= c.span[0]) & (idx <= c.span[1])
                ax.scatter(
                    idx[take],
                    np.asarray(c.y)[take],
                    s=10,
                    facecolors=face,
                    edgecolors=lines[i],
                    lw=0.85,
                    zorder=4,
                )
        if bounds:
            ax.set_xlim(*bounds)
    if view == "Projection":
        for i, res in a.results.items():
            t = res.test
            if (
                not t.weight
                and len(set(t.curve.y)) == 1
                and t.y in (xl, yl)
                and t.yu == t.curve.yu
                and len(res.x)
                and np.isfinite(res.limit).all()
            ):
                (ax.axvline if t.y == xl else ax.axhline)(
                    t.curve.y[0], ls="--", color=lines[i], lw=1.35
                )
    if not atlas:
        for k in (2, 3, 0, 1):
            take = valid & (a.joint == k)
            if not take.any():
                continue
            ax.scatter(
                x[take],
                y[take],
                s=(34 if len(x) < 500 else 15)
                if not printable
                else (24 if len(x) < 500 else 10),
                marker=MARKS[k],
                facecolors=palette[k] if k != 2 else face,
                edgecolors=face if k != 2 else palette[k],
                lw=0.68 if k != 2 else 1.05,
                alpha=0.96,
                zorder=5,
                label=STATES[k] if printable else "_nolegend_",
            ).set_gid("joint-" + str(k))
        if not valid.any():
            ax.text(
                0.5,
                0.44,
                "No drawable coordinates",
                transform=ax.transAxes,
                color=sub,
                ha="center",
            )
    if printable:
        title = {
            "Limits": "Bound comparison",
            "Ratio": "Ratio to selected bound",
            "Projection": "Parameter projection",
            "Atlas": "Reference curves",
        }[view]
        if view == "Atlas" and all(t.test.curve.native for t in a.lines.values()):
            title = "SI limits   /   90% observed"
        fig.text(0.045, 0.938, title, fontsize=14, weight="bold", color=ink)
        fig.text(
            0.964,
            0.94,
            f"{len(a.rows):,} selected   /   {len(a.results)} tests",
            fontsize=9,
            color=sub,
            ha="right",
        )
        caption = (
            "Tabulated nodes and interpolation within each domain"
            if atlas
            else f"Intersection of tests   ·   {sum(valid):,} drawable   ·   {len(x) - sum(valid):,} omitted   ·   No combined confidence level"
        )
        fig.text(0.045, 0.028, caption, fontsize=8.5, color=sub)
    handles, _labels = ax.get_legend_handles_labels()
    if handles:
        if len(handles) > (6 if printable else 4):
            fig.subplots_adjust(top=0.76 if printable else 0.77)
        leg = ax.legend(
            loc="lower center",
            bbox_to_anchor=(0.5, 1.014),
            ncol=min(6 if printable else 4, len(handles)),
            borderaxespad=0,
            fontsize=8 if printable else 9,
            labelcolor=ink,
            frameon=False,
            columnspacing=1.1,
            handlelength=2.3,
        )
        for tx in leg.get_texts():
            tx.set_parse_math(False)
    return ax, x, y, valid


def publish(s, a):
    from .data import Study, read_csv
    from .press import Art, Overlay
    from .studio_data import prepare
    from .studio_spec import default

    view = a.cfg.view if a.cfg.view in ("Projection", "Ratio") else "Limits"
    x, y, (xl, yl), lx, ly = plane(s, a, view)
    good = np.isfinite(x) & np.isfinite(y)
    if lx:
        good &= x > 0
    if ly:
        good &= y > 0
    require(good.any(), "Choose a view with drawable points.")
    data = io.StringIO()
    w = csv.writer(data)
    w.writerow(["source_row", "axis_x", "axis_y", "decision", "source_sha256"])
    for j in np.flatnonzero(good):
        w.writerow([a.rows[j] + 1, x[j], y[j], STATES[a.joint[j]], s.src.digest])
    b = Study(read_csv(Path("Constraints.csv"), data.getvalue().encode()))
    b.x, b.y, b.logx, b.logy = "axis_x", "axis_y", lx, ly
    b.refresh()
    c = prepare(0, b, "decision")
    d = default(c)
    paints = tuple(
        replace(
            p,
            color=INKS[STATES.index(p.label)],
            marker=("Circle", "Cross", "Diamond", "Triangle")[STATES.index(p.label)],
        )
        for p in d.layers
    )
    overlays = []
    if view == "Limits":
        for i, item in a.lines.items():
            t = item.test
            cv = t.curve
            xx, yy = cv.line(t.mode, *span(x))
            if len(xx):
                overlays.append(
                    Overlay(
                        "Curve",
                        cv.name,
                        PRINT[i],
                        tuple(xx.tolist()),
                        tuple(yy.tolist()),
                        style=("Solid", "Dashed")[i % 2],
                        source=(cv.ref + " · " + t.mode)[:246],
                        checksum=cv.sha,
                    )
                )
    if view == "Ratio":
        overlays.append(
            Overlay("Curve", "Equality", PRINT[0], span(x), (1.0, 1.0), style="Dashed")
        )
    return c, replace(
        d,
        title="Constraint tests   /   " + view,
        xlabel=xl,
        ylabel=yl,
        layers=paints,
        art=Art(layers=tuple(overlays)),
        paper=replace(
            d.paper,
            math=bool(
                a.current and a.current.test.curve.native and view != "Projection"
            ),
        ),
    )
