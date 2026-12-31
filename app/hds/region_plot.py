# SPDX-License-Identifier: GPL-3.0-only
"""The live plot and exported plot use the same populations, styles and thresholds."""

import numpy as np
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .observable_plot import fmt
from .regions import LABELS, STATES

COLORS = ("#51e2c2", "#ff8798", "#ffc372", "#bb9aff")
PRINT = ("#008370", "#cc3f58", "#bc6506", "#754bc4")
SYMBOLS = ("o", "x", "D", "^")


def axis_label(s, k, log):
    text = s.label(k)
    if {"SI_LZ5T_ratio", "SDn_LZ5T_ratio", "SI_XENON1T_ratio", "run_id"} <= set(s.src.raw.columns):
        text = {
            "mass_GeV": "Candidate mass [GeV]",
            "omega_h2": "Ωh²",
            "SI_LZ5T_ratio": "LZ5T SI ratio",
            "SDn_LZ5T_ratio": "LZ5T SDn ratio",
            "SI_XENON1T_ratio": "XENON1T SI ratio",
        }.get(k, text)
    elif set(s.src.raw.columns) == {"event", "pt_min_GeV", "abs_eta_max", "mass_GeV", "recoil_GeV"}:
        text = {"mass_GeV": "Dimuon mass [GeV]", "pt_min_GeV": "Minimum pT [GeV]"}.get(k, text)
    return (text if len(text) <= 38 else text[:35] + "…") + ("   ·   log₁₀" if log else "")


def project(s):
    b = s.regions
    ok = np.ones(s.src.size, dtype=bool)
    coords = []
    for key, log in [(b.x, b.logx), (b.y, b.logy)]:
        vals = s.src.values(key)
        valid = np.isfinite(vals)
        if log:
            valid &= vals > 0
            vals = np.log10(vals, where=valid, out=np.full(len(vals), np.nan))
        ok &= valid
        coords.append(vals)
    for values in coords:
        v = values[ok]
        nz = np.abs(v[v != 0])
        if nz.size and (
            nz.max() > 1e285 or nz.max() < 1e-280 or (np.ptp(v) and np.ptp(v) < 1e-13 * nz.max())
        ):
            return *coords, np.zeros_like(ok), "Rescale these fields before plotting"
    return *coords, ok, "" if ok.any() else "No rows can be plotted on these axes"


def draw(fig, s, f, paper=False):
    fig.clear()
    fg, sub, bg, grid, colors = (
        ("#172742", "#475976", "white", "#dfe6f1", PRINT)
        if paper
        else ("#eaf0ff", "#a3b1cc", "#111520", "#262f41", COLORS)
    )
    fig.set_facecolor(bg)
    width, height = fig.get_size_inches() * fig.dpi
    x, y, ok, msg = project(s)
    b = s.regions
    if paper:
        fig.text(
            0.073,
            0.925,
            b.region.name,
            weight="bold",
            fontsize=15 if len(b.region.name) < 42 else 11,
            color=fg,
            parse_math=False,
        )
        fig.text(
            0.074,
            0.882,
            f"{s.src.size:,} source rows    /    {int(ok.sum()):,} plotted    /    {len(f.steps)} active cuts",
            color=sub,
            fontsize=9,
        )
        for j, name in enumerate(LABELS):
            fig.text(
                0.074 + j * 0.224,
                0.83,
                ("●   ", "×   ", "◇   ", "▲   ")[j] + f"{name}    {f.totals[j]:,}",
                color=colors[j],
                weight="bold",
                fontsize=10,
            )
    if msg:
        fig.text(0.5, 0.46, msg, color=sub, fontsize=10, ha="center")
        return None, x, y, ok
    left = 0.139 if paper else min(0.22, 93 / max(1, width))
    bottom = 0.153 if paper else min(0.36, 47 / max(1, height))
    top = 0.781 if paper else 1 - min(0.15, 19 / max(1, height))
    ax = fig.add_axes([left, bottom, 0.966 - left, top - bottom])
    ax.set_facecolor(bg)
    ax.tick_params(colors=sub, length=0, pad=6, labelsize=8.6)
    ax.set_axisbelow(True)
    ax.grid(True, color=grid, linewidth=0.65)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.margins(0.055, 0.125)
    for j, (axis, key, log) in enumerate(((ax.xaxis, b.x, b.logx), (ax.yaxis, b.y, b.logy))):
        axis.set_major_locator(
            MaxNLocator(
                nbins=(7 if width >= 670 else 5) if not j else max(2, min(7, int(height / 55))),
                integer=log or key is None,
            )
        )
        if log:
            axis.set_major_formatter(
                FuncFormatter(lambda v, _: f"1e{v:g}" if v == int(v) else f"10^{v:.2g}")
            )
        else:
            axis.set_major_formatter(FuncFormatter(lambda v, _: fmt(v)))
        axis.labelpad = 8
        axis.set_label_text(axis_label(s, key, log), color=sub, fontsize=9.3, parse_math=False)
    n = int(ok.sum())
    size = 48 if n < 250 else 20 if n < 2500 else 6 if n < 15000 else 2.6
    for j in (3, 2, 1, 0):
        take = ok & (f.code == j)
        if not take.any():
            continue
        attrs = (
            {"color": colors[j]}
            if j == 1
            else {
                "edgecolors": (bg if j == 0 and n < 2500 else colors[j]),
                "facecolors": ("none" if j == 2 and n < 2500 else colors[j]),
            }
        )
        pts = ax.scatter(
            x[take],
            y[take],
            marker=SYMBOLS[j],
            s=size,
            linewidths=(1.35 if j in (1, 2) else 0.9) if n < 2500 else (0.55 if j == 1 else 0),
            rasterized=n > 2500,
            alpha=0.94 if n <= 2500 else 0.56,
            zorder=3,
            **attrs,
        )
        pts.set_gid("hds-region-" + STATES[j])
    for j, (k, log, v) in enumerate(((b.x, b.logx, x), (b.y, b.logy, y))):
        low, high = v[ok].min(), v[ok].max()
        limits = set()
        for r in b.region.rules:
            if not r.enabled or r.name != k:
                continue
            val = r.cut.value
            if log and val <= 0:
                continue
            point = np.log10(val) if log else val
            if not low <= point <= high or point in limits:
                continue
            limits.add(point)
            (ax.axhline if j else ax.axvline)(
                point, ls=(0, (4, 4)), color=sub, alpha=0.74, lw=1, zorder=2
            )
            if len(limits) <= 3 and height > 240 and len(r.text) <= 11:
                ax.text(
                    0.985 if j else point,
                    point if j else 0.97,
                    " " + r.op + " " + r.text + " ",
                    transform=ax.get_yaxis_transform() if j else ax.get_xaxis_transform(),
                    ha="right" if j else "center",
                    va="center" if j else "top",
                    bbox={"facecolor": bg, "edgecolor": "none", "pad": 1.5},
                    fontsize=8.5,
                    color=fg,
                    zorder=2.1,
                    parse_math=False,
                )
    return ax, x, y, ok


def flow_figure(fig, f, steps, offset):
    fig.clear()
    fig.set_facecolor("white")
    fig.text(0.067, 0.93, "Cumulative cutflow", fontsize=15, weight="bold", color="#172742")
    fig.text(
        0.067,
        0.88,
        f"{f.region.name}    /    {f.src.size:,} source rows",
        parse_math=False,
        fontsize=10,
        color="#475976",
    )
    from matplotlib.patches import Rectangle

    cols = (0.064, 0.406, 0.582, 0.666, 0.745, 0.841, 0.92)
    for x, t in zip(
        cols, ["Condition", "Cumulative", "Pass", "Fail", "Review", "Step", "Total"], strict=True
    ):
        fig.text(
            x,
            0.792,
            t,
            weight="bold",
            fontsize=9,
            color="#475976",
            ha="left" if x < 0.5 else "right",
        )
    if not steps:
        fig.text(0.067, 0.68, "No active cuts. All rows pass.", color=PRINT[0])
    spacing = 0.082 if len(steps) <= 6 else 0.067
    for i, d in enumerate(steps):
        h = 0.72 - i * spacing
        cond = f.region.rules[d["rule"] - 1].label
        if len(cond) > 34:
            cond = cond[:31] + "…"
        fig.text(
            cols[0],
            h,
            f"{i + offset + 1:02}    {cond}",
            fontsize=8.5,
            color="#172742",
            parse_math=False,
        )
        for ratio, c in [(1, "#e3edf1"), (d["acceptance"], PRINT[0])]:
            fig.add_artist(
                Rectangle(
                    (cols[1], h - 0.003),
                    0.124 * ratio,
                    0.017,
                    facecolor=c,
                    transform=fig.transFigure,
                )
            )
        step = "—" if d["efficiency"] is None else f"{d['efficiency']:.1%}"
        stats = [d["passed"], d["new_fail"], d["new_review"], step, f"{d['acceptance']:.1%}"]
        for x, t, c in zip(cols[2:], stats, [*PRINT[:3], "#172742", "#172742"], strict=True):
            fig.text(x, h, str(t), fontsize=9, color=c, ha="right")
    if len(steps) <= 6:
        fig.add_artist(
            Rectangle(
                (0.063, 0.226),
                0.864,
                0.097,
                facecolor="#eff4f8",
                transform=fig.transFigure,
                zorder=0,
            )
        )
        for i, name in enumerate(LABELS):
            fig.text(
                0.082 + 0.207 * i,
                0.265,
                f"{name}    {f.totals[i]:,}",
                fontsize=10,
                color=PRINT[i],
                weight="bold",
            )
    fig.text(
        0.064,
        0.125,
        "Fail and Review count new losses among the previous survivors. Step uses those survivors as its denominator.",
        fontsize=8.6,
        color="#475976",
    )
    fig.text(
        0.064,
        0.081,
        "Total uses all source rows. The final classification evaluates every active constraint, even after a failure.",
        fontsize=8.6,
        color="#475976",
    )
