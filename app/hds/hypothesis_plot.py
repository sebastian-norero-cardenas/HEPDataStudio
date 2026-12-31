# SPDX-License-Identifier: GPL-3.0-only
"""Exclusion, discovery and validation figures with a visible release state."""

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
from scipy.special import ndtr

from .hypothesis_toys import exact

MODES = (
    "Exclusion",
    "Limits",
    "Profile",
    "Discovery",
    "Channels",
    "Toys",
    "pyhf",
    "Tables",
)
TITLES = (
    "Confidence level scan",
    "Signal strength limits",
    "One-sided test statistic",
    "Local significance",
    "Fitted channels",
    "Pseudoexperiment distributions",
    "Independent calculation",
    "Numerical tables",
)


def fmt(v, n=4):
    return "—" if v is None else f"{v:.{n}g}"


def draw(fig, d, mode, light=False, paper=False):
    fig.clear()
    bg, fg, sub, line, teal, blue, lav, gold, rose = (
        (
            "#ffffff",
            "#162844",
            "#445773",
            "#d5dfec",
            "#008071",
            "#2963be",
            "#7350b7",
            "#ae5605",
            "#c52b4e",
        )
        if light or paper
        else (
            "#111520",
            "#f3f6ff",
            "#b4c3de",
            "#2a3851",
            "#60e6cb",
            "#81beff",
            "#bca2ff",
            "#ffbe72",
            "#ff88a5",
        )
    )
    fig.set_facecolor(bg)
    small = not paper and (fig.get_figwidth() < 7.2 or fig.get_figheight() < 3.9)
    fs = 8 if small else 10

    def axes(rect):
        a = fig.add_axes(rect, facecolor=bg)
        for side in a.spines.values():
            side.set_visible(False)
        a.tick_params(labelsize=fs, colors=sub, length=0, pad=5)
        a.set_axisbelow(True)
        a.grid(axis="y", color=line)
        return a

    def legend(a, n):
        a.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.02, 1, 0.1),
            mode="expand",
            borderaxespad=0,
            ncol=min(n, 4 if small else 6),
            fontsize=fs - 1 if small else fs,
            frameon=False,
            labelcolor=fg,
            handlelength=1.35,
        )

    def xl(a, t):
        a.set_xlabel(t, fontsize=fs, color=fg)

    def yl(a, t):
        a.set_ylabel(t, fontsize=fs, color=fg)

    tag = "RELEASED" if d.open else "BLINDED"
    if paper:
        fig.text(0.105, 0.955, TITLES[mode], fontsize=15, color=fg, weight="bold")
        fig.text(
            0.965,
            0.955,
            f"{tag}    /    {d.c.level}% CL",
            fontsize=11,
            ha="right",
            color=teal,
        )
    ax = axes(
        [
            0.145 if small else 0.105,
            0.19 if small else 0.14,
            0.81 if small else 0.86,
            0.60 if small else 0.68,
        ]
    )

    def point(x, y, color):
        ax.scatter(x, y, s=54, facecolor=color, edgecolors=bg, linewidths=1.3, zorder=7)

    def msg(t):
        ax.set_axis_off()
        ax.text(
            0.5,
            0.5,
            t,
            ha="center",
            va="center",
            fontsize=fs + 2,
            color=sub,
            transform=ax.transAxes,
        )

    x, qa, q, _, _, obs, m2, m1, mid, p1, p2 = np.array(d.scan, dtype=float).T
    alpha = d.alpha
    end = max(d.median, d.upper or 0, d.limits[-1] or d.cap)
    stop = min(d.cap, max(end * 1.16, d.c.probe * 1.04 if d.c.probe < end * 1.8 else 0))
    direct = exact(d)
    if mode == 0:
        ax.set_yscale("log")
        threshold = alpha / 20
        floor = lambda a: np.maximum(a, threshold / 50)
        ax.fill_between(x, floor(m2), floor(p2), color=gold, alpha=0.46, label="±2σ")
        ax.fill_between(x, floor(m1), floor(p1), color=teal, alpha=0.63, label="±1σ")
        ax.plot(x, floor(mid), ls="--", color=fg, lw=1.9, label="Median")
        if d.open:
            ax.plot(x, floor(obs), color=lav, lw=2.6, label="Observed")
        ax.axhline(alpha, color=rose, ls=(0, (4, 3)), lw=1.45)
        candidates = sorted(
            {alpha, 1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001}
        )
        ax.set_yticks(
            [
                v
                for v in candidates
                if v > threshold * 0.99
                and (
                    v == alpha
                    or v in [1.0, 0.1, 0.01, 0.001]
                    and abs(np.log10(v / alpha)) > 0.15
                )
            ]
        )
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.set(xlim=(0, stop), ylim=(threshold, 1.22))
        for v, c in [(d.median, teal), (d.upper, lav)]:
            if v is not None:
                ax.vlines(v, threshold, alpha, color=c, linestyle=":", lw=1.6)
                point(v, alpha, c)
        if d.toys and d.toys[0]["cls"] is not None:
            t = d.toys[0]
            if t["cls"] > 0:
                ax.vlines(
                    d.c.probe,
                    max(t["lower"], threshold),
                    min(t["upper"] or 2.0, 1.2),
                    color=rose,
                    linewidth=2.4,
                )
                point(d.c.probe, t["cls"], rose)
        legend(ax, 4 if d.open else 3)
        xl(ax, "Signal strength   μ")
        yl(ax, "CLs")
    elif mode == 1:
        pos = [("Expected", d.median, teal)]
        if d.open:
            pos.append(("Observed", d.upper, lav))
        if direct:
            pos.append(("Exact", direct["limit"], blue))
        bound = max(stop, 1.2 * (direct["limit"] or d.cap) if direct else stop)
        ax.set(xlim=(0, bound * 1.10), ylim=(-0.75, len(pos) - 0.25))
        ax.set_yticks(range(len(pos)), [k for k, _, _ in pos])
        ax.invert_yaxis()
        for i, (_, val, c) in enumerate(pos):
            if val is not None:
                ax.hlines(i, 0, val, color=c, linewidth=2)
                point(val, i, c)
                ax.annotate(
                    fmt(val, 5),
                    (val, i),
                    xytext=(7, 7),
                    textcoords="offset points",
                    color=fg,
                    fontsize=fs,
                )
            else:
                ax.text(bound * 0.6, i, "Outside range", color=rose)
        for j, c in enumerate([gold, teal]):
            l, r = d.limits[j], d.limits[4 - j]
            if l is not None and r is not None:
                ax.plot(
                    [l, r],
                    [0, 0],
                    lw=15,
                    color=c,
                    alpha=0.82,
                    solid_capstyle="butt",
                    label=f"±{2 - j}σ",
                )
        if ax.get_legend_handles_labels()[0]:
            legend(ax, 2)
        xl(ax, f"Upper limit on μ   ·   {d.c.level}% CL")
    elif mode == 2:
        ax.plot(x, qa, color=teal, ls="--", lw=2, label="Background Asimov")
        if d.open:
            ax.plot(x, q, color=lav, lw=2.3, label="Observed")
        ax.set(xlim=(0, stop), ylim=(0, max(5, max(qa[x <= stop]) * 1.08)))
        yl(ax, "q̃μ")
        xl(ax, "Tested strength   μ")
        legend(ax, 2 if d.open else 1)
    elif mode == 3:
        if not d.open:
            msg("Local significance is hidden\nuntil the signal regions are released.")
        else:
            z = np.linspace(0, max(5, d.z + 1), 250)
            ax.semilogy(
                z,
                np.maximum(ndtr(-z), 1e-300),
                color=blue,
                lw=2.5,
                label="One-sided normal tail",
            )
            ax.axvline(d.z, ls=":", color=lav)
            if d.p0 > 0:
                ax.hlines(d.p0, 0, d.z, color=lav, ls="--")
                point(d.z, d.p0, lav)
            ax.set_xlim(0, z[-1])
            ax.text(
                0.96,
                0.85,
                f"Z = {fmt(d.z, 5)} σ\np₀ = {fmt(d.p0)}",
                color=fg,
                fontsize=fs + 3,
                ha="right",
                va="top",
                transform=ax.transAxes,
            )
            xl(ax, "Local significance   Z")
            yl(ax, "Local p₀")
    elif mode == 4:
        names = []
        cursor = 0
        for j, r in enumerate(d.e.regions):
            sl = d.e.spans[r["name"]]
            n = sl.stop - sl.start
            ids = np.arange(n) + cursor
            b = d.asimov.y[sl]
            ax.bar(
                ids,
                b,
                width=0.92,
                color=blue if r["role"] == "CR" else teal,
                alpha=0.68,
            )
            if d.open or r["role"] == "CR":
                y = d.e.y[sl]
                ax.errorbar(
                    ids,
                    y,
                    yerr=np.sqrt(y),
                    fmt="o",
                    markersize=4,
                    elinewidth=1.2,
                    color=fg,
                )
            names.append(
                (
                    ids.mean(),
                    r["name"][:12]
                    + (" · blind" if not d.open and r["role"] == "SR" else ""),
                )
            )
            cursor += n + 1
        ax.set_xticks(
            [p[0] for p in names],
            [p[1] for p in names],
            rotation=35 if len(names) > 4 else 0,
        )
        yl(ax, "Events per bin")
        ax.set_ylim(bottom=0)
    elif mode == 5:
        if d.toys is None:
            msg("Choose a toy count before release\nto compare the two hypotheses.")
        else:
            t, v = d.toys
            end = max(np.max(v[:, :2]), t["threshold"], 1.0) * 1.03
            edges = np.linspace(0, end, 36)
            for j, c, title in [
                (1, blue, "Background"),
                (0, teal, "Signal + background"),
            ]:
                counts = np.histogram(v[:, j], edges)[0] / len(v)
                ax.stairs(counts, edges, color=c, fill=True, alpha=0.23)
                ax.stairs(counts, edges, color=c, label=title, lw=1.7)
            ax.axvline(
                t["threshold"],
                color=rose,
                lw=2,
                ls="--",
                label="Data" if d.open else "Asimov",
            )
            ax.set(xlim=(0, end), ylim=(0, None))
            legend(ax, 3)
            xl(ax, f"q̃μ   at   μ = {d.c.probe:g}")
            yl(ax, "Fraction of trials")
    elif mode == 6:
        rows = d.audit["rows"]
        labels = list(dict.fromkeys(r[0] for r in rows))
        for j, v in enumerate(labels):
            pts = [r for r in rows if r[0] == v and r[4] is not None]
            a = [
                ["−2σ", "−1σ", "Median", "+1σ", "+2σ", "Observed", "Local p0"].index(
                    r[1]
                )
                for r in pts
            ]
            ax.scatter(
                np.array(a) + (j - (len(labels) - 1) / 2) * 0.075,
                [max(r[4], 1e-12) for r in pts],
                s=42,
                color=[teal, blue, gold, rose][j],
                label=f"μ {fmt(v, 3)}" if v else "p₀",
            )
        ax.set_yscale("log")
        ax.set_ylim(5e-13, max(0.002, (d.audit["maximum"] or 0) * 2))
        ax.axhline(5e-4, color=rose, ls="--")
        ax.set_xticks(
            range(7 if d.open else 5),
            ["−2σ", "−1σ", "Med.", "+1σ", "+2σ", "Obs.", "p₀"][: 7 if d.open else 5],
        )
        yl(ax, "Absolute difference")
        legend(ax, len(labels))
    return ax


def save(path, d, mode):
    fig = Figure(figsize=(10.8, 6.45))
    draw(fig, d, mode, paper=True)
    fig.savefig(path, dpi=185, bbox_inches="tight", pad_inches=0.2)
