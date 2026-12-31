# SPDX-License-Identifier: GPL-3.0-only
"""Blinding-safe summaries in Qt and vector exports."""

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from . import limits as lm
from . import observed as ob

MODES = ("Regions", "Brazil plot", "Profile", "CL curves", "Pulls", "Tables")


@dataclass(frozen=True)
class View:
    mode: int = 0
    active: int = -1
    unit: int = 0


def draw(fig, r, v, light=False, paper=False):
    fig.clear()
    pale = paper or light
    bg, fg, sub, grid, teal, amber, purple, pink, blue = (
        (
            "#fff",
            "#172741",
            "#425874",
            "#dce4ee",
            "#007e75",
            "#ab5c00",
            "#6a48b2",
            "#c04057",
            "#3f6bad",
        )
        if pale
        else (
            "#111520",
            "#f2f4ff",
            "#afbed9",
            "#27364e",
            "#5ee7cb",
            "#ffc16f",
            "#b9a0ff",
            "#fd87a4",
            "#75adff",
        )
    )
    green, yellow, med = (
        ("#46b877", "#f9d365", "#183345") if pale else ("#49d383", "#f4c860", "#142739")
    )
    c = r.c
    t = r.t
    fig.set_facecolor(bg)
    ax = fig.add_subplot()
    ax.set_facecolor(bg)
    small = (fig.get_figwidth() < 7 or fig.get_figheight() < 3.8) and not paper
    font = 8 if small else 10
    m = v.mode
    j = v.active
    u = v.unit
    level = f"{c.level}%"
    mode = lm.MODES[c.method]
    unit = lm.UNITS[u]
    k = r.main.coeff[u]
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=sub, labelsize=font, length=0, pad=6)
    ax.set_axisbelow(True)
    ax.grid(axis="x" if m == 4 else "y", color=grid, lw=0.9)
    ax.yaxis.offsetText.set_color(sub)
    ax.xaxis.offsetText.set_color(sub)
    if m != 4:
        ax.yaxis.set_major_locator(MaxNLocator(5))
    fig.subplots_adjust(
        left=(0.34 if small else 0.265) if m == 4 else (0.155 if small else 0.11),
        right=0.956,
        top=0.77 if paper or small else 0.86,
        bottom=0.24 if small else 0.155,
    )
    if paper:
        fig.suptitle(
            ob.STATES[r.r.state]
            + "    /    "
            + MODES[m]
            + "    ·    "
            + mode
            + "   "
            + level,
            fontsize=14,
            y=0.99,
            color=fg,
            parse_math=False,
        )
        fig.text(
            0.5,
            0.925,
            f"{t.name}   ·   {t.lumi:g} fb⁻¹   ·   {len(t.b)} bins   ·   {r.r.source or 'Design'}",
            ha="center",
            color=sub,
            fontsize=10,
            parse_math=False,
        )

    def axes(x, y):
        ax.set_xlabel(x, color=fg, fontsize=font, labelpad=8)
        ax.set_ylabel(y, color=fg, fontsize=font, labelpad=8)

    def legend(n):
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.012),
            ncols=n,
            fontsize=font - 1 if small else font,
            frameon=False,
            labelcolor=fg,
            handlelength=1.7,
            columnspacing=0.95,
            borderaxespad=0,
        )

    opened = r.r.state == 2
    if m == 0:
        x = np.arange(len(t.b)) + 1
        colors = {"SR": purple, "CR": teal, "VR": amber}
        for i, role in enumerate(r.r.roles):
            ax.axvspan(
                i + 0.51,
                i + 1.49,
                color=colors[role],
                alpha=0.12 if j != i else 0.24,
                lw=0,
            )
        ax.bar(x, t.b, 0.64, color=blue, alpha=0.62, label="Background")
        ax.bar(
            x, t.s, 0.64, color=purple, alpha=0.8, bottom=t.b, label="Signal · μ = 1"
        )
        counts = np.array(r.r.values, float)
        if np.isfinite(counts).any():
            ax.errorbar(
                x,
                counts,
                yerr=np.sqrt(counts),
                color=fg,
                fmt="o",
                ms=5,
                capsize=3,
                lw=1.3,
                label="Counts",
            )
        fitted = np.array([row[10] if opened else row[8] for row in r.bins], float)
        if np.any(np.isfinite(fitted)):
            ax.plot(
                x,
                fitted,
                "_",
                markersize=16,
                markeredgewidth=3,
                color=teal,
                label="S+B fit" if opened else "CR fit",
            )
        ax.set_ylim(
            0,
            max(
                max(t.s + t.b),
                max([0] + [v + np.sqrt(v) for v in counts if np.isfinite(v)]),
                max([0] + [v for v in fitted if np.isfinite(v)]),
            )
            * 1.14,
        )
        stride = max(1, int(np.ceil(len(x) / (10 if small else 18))))
        ax.set_xticks(
            x[::stride],
            [str(i) + " · " + r.r.roles[i - 1] for i in x[::stride]],
            rotation=35 if small or len(x) > 12 else 0,
        )
        axes(
            "Bin   /   "
            + ("SR released" if opened else "SR hidden" if r.r.state else "Design"),
            "Events",
        )
        legend(2 if small else 4)
    if m == 1:
        x = np.array([q for q, _ in r.scan])
        single = len(x) == 1
        y = np.array(
            [[lm.units(v, t.coeff[u]) for v in [*t.bands, t.upper]] for _, t in r.scan],
            float,
        )
        for i, col in [(0, yellow), (1, green)]:
            if single:
                if np.isfinite(y[0, 4 - i]):
                    ax.bar(
                        x,
                        y[0, 4 - i] - y[0, i],
                        0.55 - i * 0.2,
                        bottom=y[0, i],
                        color=col,
                        label=f"±{2 - i}σ",
                    )
            else:
                ax.fill_between(
                    x, y[:, i], y[:, 4 - i], color=col, label=f"±{2 - i}σ", lw=0
                )
        if single:
            ax.hlines(
                y[0, 2],
                x[0] - 0.34,
                x[0] + 0.34,
                color=med,
                ls="--",
                lw=2.6,
                label="Expected",
            )
            if opened and np.isfinite(y[0, 5]):
                ax.hlines(
                    y[0, 5],
                    x[0] - 0.34,
                    x[0] + 0.34,
                    color=pink,
                    lw=3,
                    label="Observed",
                )
            ax.set_xlim(x[0] - 0.65, x[0] + 0.65)
            ax.set_xticks(x, [f"{x[0]:g} fb⁻¹"])
        else:
            ax.plot(x, y[:, 2], "o--", color=med, lw=2, ms=4, label="Expected")
            if opened:
                ax.plot(
                    x,
                    y[:, 5],
                    "-o",
                    color=pink,
                    markeredgecolor=bg,
                    lw=2.3,
                    ms=6,
                    label="Observed",
                )
            if j >= 0:
                ax.axvline(x[j], color=sub, ls=":", lw=1.3)
            if len(x) <= 10:
                ax.set_xticks(x)
        ax.set_ylim(0, np.nanmax(y) * 1.14)
        axes(
            "Signal mass [GeV]" if c.axis else "Reference luminosity",
            level + " upper limit   /   " + unit,
        )
        legend(2 if small else 4)
    if m in (2, 3):
        a = np.asarray(r.tests, float)
        x = a[:, 0] * k
        if j >= 0:
            ax.axvline(x[j], ls=":", lw=1.25, color=sub)
        if m == 2:
            ax.plot(x, a[:, 1], ls="--", color=teal, lw=2, label="Asimov")
            if opened:
                ax.plot(x, a[:, 4], color=pink, lw=2.2, label="Observed")
                ax.plot(x, a[:, 5], color=blue, lw=1.4, ls=":", label="Upper test")
                ax.scatter(
                    r.main.mu * k, 0, s=60, color=amber, zorder=10, label="Best fit"
                )
            ax.axhline(1, ls=":", color=sub)
            ax.set_ylim(-0.15, max(5.0, min(16.0, np.nanmax(a[:, [1, 4]]) * 1.12)))
            axes("Tested " + unit, "−2 Δ ln L")
        else:
            for z, col, name in [(0, teal, "CLs"), (1, purple, "CLs+b")]:
                ax.plot(
                    x, a[:, 2 + z], color=col, lw=1.7, ls="--", label=name + " exp."
                )
                if opened:
                    ax.plot(
                        x[1:], a[1:, 6 + z], color=col, lw=2.25, label=name + " obs."
                    )
            ax.axhline(1 - c.level / 100, ls=":", color=amber, lw=1.6)
            for q, col in [(r.main.med, teal), (r.main.upper, pink)]:
                if q is not None:
                    ax.scatter(
                        q * k,
                        1 - c.level / 100,
                        color=col,
                        zorder=6,
                        edgecolor=bg,
                        s=65,
                    )
            ax.set_yscale("log")
            ax.set_ylim(0.001, 1.2)
            axes("Tested " + unit, "Confidence ratio")
        ax.set_xlim(0, x[-1])
        legend(2 if small else 4)
    if m == 4:
        pts = [
            (x, col, lab)
            for x, col, lab in [
                (r.control, amber, "CR only"),
                (r.main.null, blue, "Null fit"),
                (r.main.best, teal, "Best fit"),
            ]
            if x is not None
        ]
        if not pts:
            ax.set_axis_off()
            ax.text(
                0.5,
                0.5,
                "No visible fit yet",
                ha="center",
                transform=ax.transAxes,
                color=fg,
            )
        else:
            ordered = sorted(
                range(len(t.names)),
                key=lambda i: -max(abs(p.theta[i]) for p, _, _ in pts),
            )[: 8 if small else 14]
            ax.axvspan(-1, 1, color=teal, alpha=0.07)
            ax.axvline(0, color=sub, lw=1)
            ticks = np.arange(len(ordered))
            for i, (p, col, lab) in enumerate(pts):
                ax.scatter(
                    p.theta[ordered],
                    ticks + (i - (len(pts) - 1) / 2) * 0.18,
                    color=col,
                    label=lab,
                    s=23,
                )
            ax.set_yticks(ticks, [t.names[i][:24] for i in ordered])
            ax.invert_yaxis()
            edge = max(1.2, max(np.max(abs(z.theta)) for z, _, _ in pts) * 1.2)
            ax.set_xlim(-edge, edge)
            axes("Largest nuisance shifts [σ]", "")
            legend(3)
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=175, bbox_inches="tight", pad_inches=0.2)
