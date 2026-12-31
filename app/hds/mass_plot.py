# SPDX-License-Identifier: GPL-3.0-only
"""Mass selection and the discrete trials correction. Same renderer for paper and screen."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, PercentFormatter

MODES = (
    "Brazil plot",
    "Significance",
    "Global tail",
    "Correlation",
    "Range",
    "pyhf",
    "Spectrum",
    "Tables",
)
TITLES = (
    "Signal strength limits",
    "Local significance across the scan",
    "Maximum over the full search",
    "Correlation of simulated q₀",
    "Adding mass hypotheses",
    "Independent calculation",
    "Selected signal and fitted background",
    "Numerical tables",
)


def draw(fig, d, mode, index=None, light=False, paper=False):
    fig.clear()
    bg, fg, sub, line, green, gold, blue, pink, violet = (
        (
            "#ffffff",
            "#152640",
            "#485e78",
            "#dfE6ef",
            "#27b687",
            "#f1c157",
            "#166cad",
            "#b4295a",
            "#613cbc",
        )
        if paper or light
        else (
            "#111520",
            "#f1f5fe",
            "#abb9d2",
            "#29364b",
            "#45dfaf",
            "#ffc55a",
            "#7ac9ff",
            "#ff8fa7",
            "#bea8ff",
        )
    )
    fig.set_facecolor(bg)
    index = d.winner if index is None else index
    xs = d.x
    small = not paper and (fig.get_figwidth() < 6.8 or fig.get_figheight() < 4.2)
    fs = 8 if small else 10
    ax = fig.add_axes(
        [
            0.15 if small else 0.11,
            0.17 if small else 0.13,
            0.80 if small else 0.84,
            0.67 if small else 0.74,
        ],
        facecolor=bg,
    )
    if paper:
        fig.text(
            0.11,
            0.965,
            "HEP DATA STUDIO     /     " + TITLES[mode],
            fontsize=11,
            weight="bold",
            color=fg,
        )
        fig.text(
            0.95,
            0.965,
            ("Released" if d.open else "Blind")
            + "    ·    "
            + str(d.c.level)
            + "% CL    ·    "
            + str(len(xs))
            + " masses",
            ha="right",
            color=sub,
            fontsize=10,
        )
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=sub, labelsize=fs, length=0, pad=5)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=line, linewidth=0.75)

    def labels(x, y):
        ax.set_xlabel(x, fontsize=fs, color=fg, labelpad=7)
        ax.set_ylabel(y, fontsize=fs, color=fg, labelpad=7)

    def key(n):
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.03, 1, 0.1),
            mode="expand",
            borderaxespad=0,
            ncol=n,
            fontsize=fs - 1 if small else fs,
            frameon=False,
            labelcolor=fg,
            handlelength=1.55,
        )

    def mass_axis():
        margin = (
            max(np.ptp(xs) * 0.04, 0.0000001) if len(xs) > 1 else max(0.05 * xs[0], 0.1)
        )
        ax.set_xlim(xs[0] - margin, xs[-1] + margin)
        if len(xs) == 1:
            ax.set_xticks(xs)
        else:
            ax.xaxis.set_major_locator(MaxNLocator(5 if small else 9))
        ax.axvline(xs[index], color=sub, lw=1, ls=":", alpha=0.95, zorder=4)

    xname = "Mass hypothesis [GeV]"
    if mode == 0:
        low, a, med, b, high = d.bounds.T
        for l, u, color, tag in [(low, high, gold, "±2σ"), (a, b, green, "±1σ")]:
            if len(xs) == 1:
                ax.vlines(xs, l, u, color=color, lw=15, label=tag)
            else:
                ax.fill_between(
                    xs,
                    l,
                    u,
                    color=color,
                    alpha=0.83 if paper else 0.71,
                    label=tag,
                    linewidth=0,
                )
        ax.plot(
            xs,
            med,
            color=fg,
            ls=(0, (4, 3)),
            lw=1.7,
            marker="." if len(xs) == 1 else None,
            label="Median",
        )
        if d.open:
            ax.plot(
                xs,
                d.observed,
                color=violet,
                lw=2.4,
                marker="o",
                ms=4.7,
                mec=bg,
                mew=0.8,
                label="Observed",
                zorder=5,
            )
        selected = d.observed[index] if d.open else med[index]
        ax.scatter(
            xs[index], selected, s=68, ec=fg, fc=violet if d.open else green, zorder=6
        )
        ax.axhline(1, color=blue, alpha=0.9, lw=1.25, ls="-.")
        ax.set_ylim(bottom=0)
        labels(xname, f"Upper limit on μ  /  {d.c.level}% CL")
        key(4 if d.open else 3)
        mass_axis()
    elif mode == 1:
        if d.open:
            values = [p.z for p in d.points]
            ax.plot(xs, values, color=blue, lw=2, marker="o", ms=4, label="Local Z")
            ax.fill_between(xs, values, color=blue, alpha=0.12)
            ax.scatter(
                xs[d.winner],
                values[d.winner],
                s=65,
                fc=pink,
                ec=bg,
                label="Peak",
                zorder=5,
            )
            if d.peak.z is not None:
                ax.axhline(
                    d.peak.z, ls="--", lw=1.6, color=violet, label="Global Z at peak"
                )
            ax.set_ylim(min(0, d.peak.z or 0), max(values + [1.0]) * 1.15)
            labels(xname, "Significance [σ]")
        else:
            ax.plot(
                xs,
                [p.p for p in d.local],
                color=blue,
                marker="o",
                ms=4,
                label="Local tail",
            )
            ax.axhline(d.peak.p, ls="--", color=violet, label="Global tail")
            ax.yaxis.set_major_formatter(PercentFormatter(1))
            labels(xname, f"Null probability at {d.c.target:g}σ")
        mass_axis()
        key(3 if d.open else 2)
    elif mode == 2:
        cut = d.threshold**0.5
        z = d.maxima**0.5
        edges = np.linspace(0, max(z.max(), cut, 1.0) * 1.05, 44)
        v = np.histogram(z, edges)[0] / len(z)
        u = np.histogram(z[d.maxima >= d.threshold - 1e-8], edges)[0] / len(z)
        ax.stairs(v, edges, color=blue, fill=True, alpha=0.65, label="Max Z under B")
        ax.stairs(u, edges, color=pink, fill=True, label=f"Tail · {d.peak.hits:,}")
        ax.axvline(
            cut, color=gold, ls="--", label="Observed" if d.open else "Design target"
        )
        ax.set(xlim=(0, edges[-1]), ylim=(0, None))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        labels("Largest local Z per trial [σ]", "Trials per interval")
        key(3)
    elif mode == 3:
        ax.grid(False)
        palette = LinearSegmentedColormap.from_list(
            "scan", [pink, bg, "#396294", green]
        )
        im = ax.imshow(d.corr, vmin=-0.5, vmax=1, origin="lower", cmap=palette)
        ix = np.unique(
            np.linspace(0, len(xs) - 1, 5 if small else 7).round().astype(int)
        )
        names = [f"{xs[i]:g}" for i in ix]
        ax.set_xticks(ix, names, rotation=25)
        ax.set_yticks(ix, names)
        cb = fig.colorbar(im, ax=ax, pad=0.05, fraction=0.05, shrink=0.95)
        cb.outline.set_visible(False)
        cb.ax.tick_params(colors=fg, labelsize=fs)
        ax.scatter([index], [index], s=48, fc="none", ec=fg, marker="s")
        labels(xname, xname)
    elif mode == 4:
        values = np.array(d.prefix) / d.c.toys
        ax.step(xs, values, where="post", color=green, lw=2)
        ax.plot(xs, values, "o", color=green, ms=4, label="Global tail so far")
        ax.axhline(d.peak.p, ls="--", lw=1.4, color=violet, label="Full grid")
        ax.set_ylim(0, max(values[-1] * 1.15, 0.001))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        labels("Last mass included [GeV]", "Probability at fixed threshold")
        mass_axis()
        key(2)
    elif mode == 5:
        y = [max(a, 1e-12) if a is not None else np.nan for a in d.errors]
        ax.semilogy(xs, y, "o-", color=green, label="Max. difference")
        ax.axhline(5e-4, color=pink, ls="--", label="Review threshold")
        labels(xname, "Absolute difference")
        mass_axis()
        key(2)
    else:
        p = d.points[index]
        a = p.null.copy()
        a[p.e.poi] = 1
        s = p.e.eval(a)[0] - p.asimov.y
        pos = 0
        for r in p.e.regions:
            sl = p.e.spans[r["name"]]
            y = p.e.y[sl]
            b = p.asimov.y[sl]
            x = np.arange(len(b)) + pos
            ax.bar(
                x, b, color=blue, alpha=0.52, label="Background" if not pos else None
            )
            ax.bar(
                x,
                s[sl],
                color=green,
                bottom=b,
                label="Signal (μ = 1)" if not pos else None,
            )
            if d.open or r["role"] == "CR":
                ax.errorbar(
                    x,
                    y,
                    np.sqrt(y),
                    fmt=".",
                    ms=4,
                    color=fg,
                    elinewidth=1,
                    label="Counts" if not pos else None,
                )
            if len(p.e.regions) < 6:
                ax.text(
                    x.mean(),
                    1.015,
                    r["name"][:10],
                    transform=ax.get_xaxis_transform(),
                    color=sub,
                    ha="center",
                    fontsize=fs - 1,
                )
            pos += len(y) + 2
        ax.set_ylim(bottom=0)
        if len(p.e.regions) > 1:
            ax.set_yscale(
                "function", functions=(lambda y: np.sqrt(np.maximum(y, 0)), np.square)
            )
            top = ax.get_ylim()[1]
            ticks = np.linspace(0, np.sqrt(top), 7) ** 2
            ax.set_yticks(ticks, [f"{v:.3g}" for v in ticks])
        labels(
            f"Channel bins at {xs[index]:g} GeV",
            "Events  /  square root scale" if len(p.e.regions) > 1 else "Events",
        )
        key(3)
    return ax


def save(path, d, mode, index=None):
    fig = Figure(figsize=(10.8, 6.45))
    draw(fig, d, mode, index, paper=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.2)
