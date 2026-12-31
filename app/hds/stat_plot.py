# SPDX-License-Identifier: GPL-3.0-only
"""One observation and fit renderer for the analysis view, print pages and compositions."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
from matplotlib.ticker import MaxNLocator

from .curve_plot import draw_guides
from .curves import LINES
from .statistics import EVENTS, fit
from .studio_spec import SYMBOLS, Paint


def chart_for(s, result=None):
    from .studio_data import Chart, Layer

    r = result or fit(s, s.fit)
    spec = r.spec
    a = r.data
    events = spec.kind == EVENTS
    ids = np.arange(len(a.x)) if events else a.ids
    layers = [
        Layer(
            "Weighted events"
            if spec.weight
            else "Events"
            if events
            else "Measurements",
            a.x,
            a.y,
            ids,
        )
    ]
    if r.fitted:
        layers.append(
            Layer(spec.model, a.x[a.eligible], r.pred[a.eligible], ids[a.eligible])
        )
    label = s.label(spec.x)
    name = s.src.path.name
    title = s.src.path.stem
    if name == "CW_pares.csv" and spec.x == "mass_GeV":
        label = "Dimuon mass  [GeV]"
        title = "Dimuon mass spectrum"
    if name == "resonance_control.csv" and spec.x == "mass_GeV":
        label, title = "Mass  [GeV]", "Simulated resonance"
    if name == "sparse_counts.csv" and spec.x == "energy_GeV":
        label, title = "Energy  [GeV]", "Sparse event counts"
    if name == "weighted_events.csv" and spec.x == "energy_GeV":
        label = "Energy  [GeV]"
        title = "Signed event weights"
    ylabel = (
        s.label(spec.y)
        if spec.y
        else "Sum of weights / bin"
        if spec.weight
        else "Events / bin"
    )
    if name == "calibration.csv" and spec.y == "response_GeV":
        label, ylabel, title = (
            "Reference  [GeV]",
            "Response  [GeV]",
            "Detector calibration",
        )
    return Chart(11, s, title, label, ylabel, layers, statistics=r)


def style(c, d):
    points = Paint(c.layers[0].label, "#087b85", "Circle", 3.65, 0.96, weight=1)
    t = (points,)
    if c.statistics.fitted:
        t += (Paint(c.layers[1].label, "#7747c9", "None", 3.5, 1, "Solid", 1.7),)
    legend = (
        "Upper left"
        if c.statistics.spec.y and c.layers[0].y[-1] > c.layers[0].y[0]
        else "Upper right"
    )
    return replace(d, layers=t, paper=replace(d.paper, legend=legend))


def dark_axes(ax):
    ax.set_facecolor("#111520")
    for side, spine in ax.spines.items():
        spine.set_color("#353e55")
        spine.set_visible(side in ("left", "bottom"))
    ax.tick_params(
        color="#414c68", labelsize=8.5, labelcolor="#abb9d3", length=3, pad=5
    )
    ax.grid(color="#242c3f", linewidth=0.58)
    ax.set_axisbelow(True)
    ax.yaxis.label.set_color("#c4d1e7")
    ax.xaxis.label.set_color("#c4d1e7")


def shade(ax, start, end, range_, dark):
    lo, hi = range_
    color = "#697d9f" if dark else "#6f89b2"
    for a, b in ((start, lo), (hi, end)):
        if b > a:
            ax.axvspan(a, b, color=color, lw=0, alpha=0.12, zorder=0.3)
    for x in (lo, hi):
        if start < x < end:
            ax.axvline(x, color=color, lw=0.8, ls=(0, (4, 4)), alpha=0.76, zorder=1)


def draw_stat(ax, low, c, d, dark=False):
    r = c.statistics
    a = r.data
    cfg = r.spec
    binned = cfg.kind == EVENTS
    ink = "#abbad3" if dark else "#344561"
    base = d.layers[0]
    tone = "#55ead2" if dark else base.color
    neutral = "#8191ae" if dark else "#8b99af"
    handles = []
    if binned:
        start, end = cfg.edges[0], cfg.edges[-1]
    else:
        padding = 0.035 * (np.ptp(a.x) or max(abs(a.x[0]), 1))
        start, end = a.x.min() - padding, a.x.max() + padding
    if binned:
        ax.stairs(
            a.y,
            cfg.edges,
            fill=True,
            color=tone,
            alpha=0.065,
            linewidth=0,
            zorder=0.6,
            gid="observed-yield",
        )
        ax.axhline(0, color=neutral, alpha=0.45, lw=0.6, zorder=0.7)
    active = a.eligible if r.fitted else np.ones(len(a.x), bool)
    for take, col, tag in [
        (active, tone, "observations"),
        (~active, neutral, "excluded"),
    ]:
        if not take.any():
            continue
        yy = a.y[take]
        size = base.size + (1 if dark else 0)
        bars = ax.errorbar(
            a.x[take],
            yy,
            yerr=[a.minus[take], a.plus[take]],
            fmt="none",
            elinewidth=max(0.35, 0.85 * base.weight),
            ecolor=col,
            capsize=1.95,
            capthick=0.8,
            alpha=base.alpha,
            zorder=3,
        )
        bars.lines[2][0].set_gid(tag + "-intervals")
        marks = ax.plot(
            a.x[take],
            yy,
            color=col,
            ls="none",
            ms=size,
            marker=SYMBOLS[base.marker],
            alpha=base.alpha,
            markeredgewidth=0.9 if base.marker in ("Ring", "Cross") else 0.25,
            markerfacecolor="none" if base.marker == "Ring" else col,
            zorder=4,
            gid=tag,
        )[0]
        if tag == "observations" and base.label:
            handles.append((marks, base.label))
    ax.set_xlim(start, end)
    ax.margins(y=0.12)
    if r.fitted:
        paint = d.layers[1]
        col = "#c0a0ff" if dark else paint.color
        xx, yy = r.line
        if binned:
            # Stepped predictions are bin integrals in the same units as observations.
            path_x, path_y = np.repeat(xx, 2)[1:-1], np.repeat(yy, 2)
        else:
            path_x, path_y = xx, yy
        line = ax.plot(
            path_x,
            path_y,
            ls=LINES[paint.stroke],
            lw=paint.weight + (0.4 if dark else 0),
            color=col,
            alpha=paint.alpha,
            zorder=2,
            gid="fit",
        )[0]
        line.get_path().should_simplify = False
        if paint.marker != "None":
            ax.plot(
                a.x[active],
                r.pred[active],
                ls="none",
                marker=SYMBOLS[paint.marker],
                color=col,
                alpha=paint.alpha,
                ms=paint.size,
                zorder=2,
                gid="model-samples",
            )
        if paint.label:
            handles.append((line, paint.label))
        if r.band_error is not None:
            delta = np.repeat(r.band_error, 2) if binned else r.band_error
            band = ax.fill_between(
                path_x,
                path_y - delta,
                path_y + delta,
                color=col,
                alpha=0.24 if dark else 0.18,
                lw=0,
                zorder=1.5,
                gid="confidence-band",
            )
            handles.append((band, f"{cfg.confidence * 100:.4g}% mean CI"))
        if r.components is not None and "B" in r.names:
            bg = r.components[1]
            line_bg = ax.plot(
                path_x,
                np.repeat(bg, 2) if binned else bg,
                ls=(0, (5, 2.7)),
                lw=1.5 if dark else 1.1,
                color="#ffba75" if dark else "#c05819",
                zorder=2.2,
                gid="fit-background",
            )[0]
            handles.append((line_bg, "Background"))
        if cfg.window:
            for target in (ax, low):
                if target is not None:
                    shade(target, start, end, (xx[0], xx[-1]), dark)
        if low is not None:
            if not dark:
                from .studio_render import configure

                configure(low, d)
            low.set_xlim(start, end)
            low.set_ylabel(
                "Dev. res." if cfg.poisson else "Pull", color=ink, fontsize=d.paper.size
            )
            low.axhspan(-2, 2, color=tone, alpha=0.085, lw=0)
            low.axhline(0, color=neutral, lw=0.8)
            for k in (-2, 2):
                low.axhline(k, color=neutral, ls=(0, (3, 3)), lw=0.65, alpha=0.9)
            outside = np.abs(r.pull) > 2
            for flag, color, kind in (
                (False, tone, "core"),
                (True, "#ff996e" if dark else "#ce4926", "tail"),
            ):
                ids = active & (outside == flag)
                if ids.any():
                    low.plot(
                        a.x[ids],
                        r.pull[ids],
                        ls="none",
                        marker="o",
                        color=color,
                        ms=max(2, min(base.size, 6)),
                        gid="pull-" + kind,
                    )
            span = max(3.1, float(np.nanmax(np.abs(r.pull))) * 1.18)
            low.set_ylim(-span, span)
            low.yaxis.set_major_locator(MaxNLocator(4, integer=True, symmetric=True))
    if not dark:
        for g in draw_guides(
            ax, SimpleNamespace(guides=d.guides, logx=False, logy=False), True
        ):
            handles.append((g, g.get_label()))
    return handles


def live(fig, c, d):
    fig.clear()
    bg = "#111520"
    fig.set_facecolor(bg)
    if c.has_pulls:
        ax, low = fig.subplots(
            2, 1, sharex=True, height_ratios=[3.35, 1.04], gridspec_kw={"hspace": 0.095}
        )
    else:
        ax, low = fig.subplots(), None
    for a in (ax, low):
        if a is not None:
            dark_axes(a)
    ax.set_ylabel(c.ylabel, fontsize=9, labelpad=9, parse_math=False)
    (low or ax).set_xlabel(c.xlabel, fontsize=9, labelpad=5, parse_math=False)
    ax.xaxis.set_major_locator(MaxNLocator(9))
    ax.yaxis.set_major_locator(MaxNLocator(6))
    ax._hds_keys = draw_stat(ax, low, c, d, True)
    return ax, low
