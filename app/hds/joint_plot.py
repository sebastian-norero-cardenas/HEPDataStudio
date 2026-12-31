# SPDX-License-Identifier: GPL-3.0-only
"""The same plotting code serves the dialog and paper exports."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

from .joint import LABELS

MODES = (
    "Signal",
    "Control",
    "Validation",
    "Transfer",
    "Profile",
    "Matrix",
    "Recovery",
    "Tables",
)
TITLES = (
    "Signal region    /    included",
    "Control region    /    included",
    "Validation region    /    held out",
    "Background transfer factors",
    "Signal strength profile",
    "Fitted correlations",
    "Injection and recovery",
    "Study tables",
)


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    m, compare, cr = v
    bg, ink, sub, grid, teal, blue, lav, gold, rose = (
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

    def axes(pos):
        a = fig.add_axes(pos, facecolor=bg)
        for sp in a.spines.values():
            sp.set_visible(False)
        a.tick_params(colors=sub, labelsize=fs, length=0, pad=5)
        a.yaxis.get_offset_text().set_color(sub)
        a.set_axisbelow(True)
        a.grid(axis="y", color=grid, lw=0.8)
        return a

    def legend(a, n):
        a.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.015, 1, 0.12),
            borderaxespad=0,
            mode="expand",
            frameon=False,
            ncol=n,
            fontsize=fs - 1 if small else fs,
            labelcolor=ink,
            handlelength=1.45,
            columnspacing=0.8,
        )

    def xlabel(a, t):
        a.set_xlabel(t, fontsize=fs, color=ink)

    def ylabel(a, t):
        a.set_ylabel(t, fontsize=fs, color=ink)

    e = d.src.edges
    x = (e[1:] + e[:-1]) / 2
    ax = axes([0.112, 0.37, 0.855, 0.46] if m <= 2 else [0.12, 0.19, 0.84, 0.64])
    if m <= 2:
        a = ax
        y = d.src.y[m]
        pred = d.post[m]
        a.stairs(d.b[m], e, fill=True, color=blue, alpha=0.3, label="Bkg")
        a.stairs(
            pred, e, baseline=d.b[m], fill=True, color=teal, alpha=0.5, label="Signal"
        )
        if compare:
            a.stairs(
                d.pre[m], e, baseline=None, color=lav, lw=1.55, ls="--", label="Pre-fit"
            )
        if cr:
            a.stairs(
                d.cr_pred[m],
                e,
                baseline=None,
                color=gold,
                lw=1.45,
                ls=":",
                label="CR only",
            )
        a.stairs(
            pred + d.sigma[m],
            e,
            baseline=pred - d.sigma[m],
            fill=True,
            color=teal,
            alpha=0.22,
        )
        a.stairs(pred, e, baseline=None, color=teal, lw=1.95, label="Fit ± σ")
        a.errorbar(
            x,
            y,
            fmt="o",
            ms=3.6,
            color=ink,
            lw=1,
            yerr=np.sqrt(y),
            capsize=1.6,
            label="Data",
        )
        a.set_ylim(bottom=0)
        a.set_xlim(e[0], e[-1])
        a.tick_params(labelbottom=False)
        ylabel(a, "Events / bin")
        legend(a, 4 + compare + cr)
        p = axes([0.112, 0.17, 0.855, 0.16])
        r = d.vpull if m == 2 else (y - pred) / np.sqrt(pred)
        t = max(2.5, 1.12 * max(abs(r)))
        p.axhspan(-1, 1, color=lav, alpha=0.1)
        p.bar(x, r, width=np.diff(e) * 0.82, color=np.where(r >= 0, teal, rose))
        p.axhline(0, color=sub, lw=0.8)
        p.set(xlim=(e[0], e[-1]), ylim=(-t, t), yticks=[-2, 0, 2])
        ylabel(p, "Pull" if m == 2 else "Pearson")
        xlabel(p, "Mass [GeV]")
    elif m == 3:
        for i, color, title, idx in ((0, teal, "SR", 3), (2, gold, "VR", 4)):
            ratio = d.b[i] / d.b[1]
            sd = ratio * np.log1p(d.c.sr_error if i == 0 else d.c.vr_error) * d.sd[idx]
            ax.stairs(
                ratio + sd, e, baseline=ratio - sd, fill=True, color=color, alpha=0.2
            )
            ax.stairs(
                d.model.b[i] / d.model.b[1],
                e,
                baseline=None,
                color=color,
                ls="--",
                label=title + " prior",
            )
            ax.stairs(
                ratio, e, baseline=None, color=color, lw=2, label=title + " fit ± σ"
            )
        ax.set(xlim=(e[0], e[-1]), ylim=(0, None))
        xlabel(ax, "Mass [GeV]")
        ylabel(ax, "Background / CR")
        legend(ax, 4)
    elif m == 4:
        u, q = d.scan.T
        ax.axvspan(d.low, d.high, color=teal, alpha=0.12, label="Δ = 1 interval")
        ax.axhline(1, ls="--", color=gold, lw=1.25)
        ax.axvline(d.z[0], color=teal, ls=":", lw=1.6)
        ax.plot(u, q, "o-", color=lav, lw=2, ms=3, label="Profile")
        ax.scatter([d.z[0]], [0.0], s=45, c=teal, zorder=5, label="Best fit")
        ax.set_xlim(max(0, d.z[0] - 3.6 * max(d.z[0] - d.low, d.high - d.z[0])), max(u))
        ax.set_ylim(-0.24, 6.0)
        xlabel(ax, "Signal strength μ")
        ylabel(ax, "−2 ln likelihood ratio")
        legend(ax, 3)
    elif m == 5:
        ax.set_position([0.19, 0.2, 0.76, 0.73])
        ax.grid(False)
        ax.imshow(
            d.corr,
            cmap=LinearSegmentedColormap.from_list("HDS", [lav, bg, teal]),
            vmin=-1,
            vmax=1,
            aspect="auto",
        )
        labels = ["μ", "β", "Tilt", "SR", "VR", "Eff."] if small else LABELS
        ax.set_xticks(range(6), labels, rotation=0 if small else 14)
        ax.set_yticks(range(6), labels)
        for i, line in enumerate(d.corr):
            for k, r in enumerate(line):
                ax.text(
                    k,
                    i,
                    f"{r:.2f}" if abs(r) > 0.005 else "0",
                    fontsize=fs,
                    ha="center",
                    va="center",
                    color=bg if abs(r) > 0.65 else ink,
                )
    elif m == 6:
        if len(d.trials):
            v = d.trials[:, 1]
            ax.hist(
                v,
                bins=max(8, int(np.sqrt(len(v)))),
                color=blue,
                alpha=0.6,
                rwidth=0.9,
                label="Recovered",
            )
            ax.axvline(d.c.inject, color=gold, lw=2, ls="--", label="Injected")
            ax.axvline(np.mean(v), color=teal, lw=2, label="Mean fit")
            legend(ax, 3)
            xlabel(ax, "Recovered strength μ")
            ylabel(ax, "Experiments")
        else:
            ax.set_axis_off()
            ax.text(
                0.5,
                0.5,
                "Set trials above zero to simulate recovery.",
                transform=ax.transAxes,
                color=ink,
                ha="center",
            )
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.18)
