# SPDX-License-Identifier: GPL-3.0-only
"""One renderer for Qt and the vector inference exports."""

import math

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, PercentFormatter

from .inference import deviance
from .profile import LEVEL1, LEVEL2, LEVELS, summarize

DARK = "#111520"


def axis_name(pb, i):
    name = pb.names[i]
    desc = {
        "Γ": "Full width",
        "σ": "Gaussian width",
        "μ": "Centre",
        "γ": "Half width",
        "S": "Signal area",
        "B": "Background",
        "A": "Amplitude",
        "k": "Slope",
        "H": "Height",
    }
    if pb.model.startswith("Voigt") and name == "σ":
        desc[name] = "Resolution"
    units = (
        "  [GeV]"
        if name in ("Γ", "σ", "μ", "γ") and pb.base.spec.x.endswith("_GeV")
        else ""
    )
    return desc.get(name, "Parameter") + "  " + name + units


def annotation(r):
    pb = r.problem
    aux = r.cfg.auxiliary
    note = (
        "No auxiliary measurement"
        if aux is None
        else f"Auxiliary   {aux} = {r.cfg.centre:g} ± {r.cfg.error:g}"
    )
    return f"{pb.model}     /     {int(pb.n.sum()):,} events in {len(pb.n)} bins     /     {note}"


def draw(fig, r, mode, dark=True):
    fig.clear()
    pb = r.problem
    ink = "#e3eaf8" if dark else "#19253d"
    grey = "#afbdd4" if dark else "#49566a"
    bg = DARK if dark else "#ffffff"
    grid = "#293247" if dark else "#dee5ee"
    tones = (
        ["#60f0d0", "#bb9bff", "#ffb56e"] if dark else ["#027969", "#6341bd", "#c65310"]
    )
    axis_x, axis_y = (axis_name(pb, i) for i in pb.indices)
    fig.set_facecolor(bg)
    short = fig.bbox.height < 395
    small = fig.bbox.width < 730
    size = 7.3 if small or short else 8.8
    fig.subplots_adjust(
        left=0.105 if small else 0.081,
        right=0.967,
        bottom=0.18 if short else 0.135,
        top=0.845 if not dark else 0.875,
        wspace=0.32 if not small else 0.42,
        hspace=0.51,
    )

    def style(ax):
        ax.set_facecolor(bg)
        ax.tick_params(colors=grey, labelsize=size, length=3, pad=4)
        for edge in ax.spines.values():
            edge.set_color(grid)
        ax.xaxis.set_major_locator(MaxNLocator(5))
        ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.grid(color=grid, linewidth=0.6, alpha=0.7)
        ax.set_axisbelow(True)
        return ax

    def text_axes(ax, x, y):
        ax.set_xlabel(x, fontsize=size + 1, color=ink, labelpad=6)
        ax.set_ylabel(y, fontsize=size + 1, color=ink, labelpad=7)

    def key(text, color, ls="-", mark=None):
        return Line2D(
            [], [], label=text, color=color, lw=1.8, ls=ls, marker=mark, markersize=6
        )

    def legend(items):
        fig.legend(
            handles=items,
            loc="upper center",
            bbox_to_anchor=(0.5, 0.986 if dark else 0.933),
            ncols=len(items),
            labelcolor=ink,
            frameon=False,
            handlelength=1.6,
            fontsize=size,
            columnspacing=1.4 if not small else 0.76,
            handletextpad=0.56,
        )

    if not dark:
        title = {
            "profiles": "Profile likelihood",
            "hypotheses": "Background-only test",
            "toys": "Pseudoexperiments",
        }[mode]
        fig.text(0.05, 0.95, title, fontsize=14, color=ink, weight="bold")
        fig.text(0.96, 0.953, annotation(r), ha="right", fontsize=8, color=grey)
        if mode == "profiles":
            detail = f"Grid {r.cfg.grid} × {r.cfg.grid}    /    Nominal asymptotic levels    /    1D thresholds  0.99, 3.84, 6.63    /    Joint thresholds  2.28, 5.99, 9.21"
        elif mode == "hypotheses":
            detail = f"ΔD = {r.q0:,.3f}    /    Same bins, background refitted    /    Lower panel shows signed deviance residuals for signal + background"
        else:
            stats = summarize(r)
            detail = f"Seed {r.cfg.seed}    /    {stats['valid']:,} valid, {stats['failed']:,} failed, {stats['boundary']:,} at bounds    /    Coverage at the fitted point with 95% Wilson intervals"
        fig.text(0.5, 0.021, detail, ha="center", va="bottom", fontsize=8, color=grey)
    if mode == "profiles":
        gs = fig.add_gridspec(2, 2, width_ratios=[1.48, 1])
        ax = style(fig.add_subplot(gs[:, 0]))
        x, y = [s.values for s in r.scans]
        i, j = pb.indices
        center = r.best.p[[i, j]]
        colors = (
            ["#287d85", "#254a67", "#283354", "#1f223e", "#151928"]
            if dark
            else ["#a8e8df", "#d7e6fa", "#e7e3fa", "#f1f1fb", "#fcfdff"]
        )
        cmap = LinearSegmentedColormap.from_list("Profile", colors)
        ax.contourf(
            x,
            y,
            np.minimum(r.grid, 23.99),
            levels=np.linspace(0, 24, 49),
            cmap=cmap,
            antialiased=False,
        )
        ax.grid(False)
        ax.contour(x, y, r.grid, levels=LEVEL2, colors=tones, linewidths=[2, 1.75, 1.5])
        cov = r.cov[np.ix_([i, j], [i, j])]
        t = np.linspace(0, math.tau, 401)
        ellipse = center[:, None] + math.sqrt(LEVEL2[0]) * np.linalg.cholesky(
            cov
        ) @ np.array([np.cos(t), np.sin(t)])
        local = "#e3ecff" if dark else "#36445e"
        ax.plot(
            *ellipse,
            ls=(0, (4, 3)),
            color=local,
            lw=1.15,
            alpha=0.9,
            gid="local-ellipse",
        )
        for v, func in zip(center, (ax.axvline, ax.axhline), strict=True):
            func(v, color=local, ls=":", lw=0.85, alpha=0.58)
        ax.plot(
            *center,
            marker="*",
            ms=13,
            mfc="#ffe78d" if dark else "#ffce48",
            mec="#362716",
            mew=0.65,
            gid="maximum",
        )
        ax.set(xlim=(x[0], x[-1]), ylim=(y[0], y[-1]))
        ax.text(
            0.055,
            0.92,
            f"ρ = {r.rho:+.3f}",
            transform=ax.transAxes,
            color=ink,
            fontsize=size + 1.5,
            weight="bold",
            bbox={
                "facecolor": bg,
                "alpha": 0.8,
                "edgecolor": "none",
                "boxstyle": "round,pad=.4",
            },
        )
        text_axes(ax, axis_x, axis_y)
        for h, (scan, k) in enumerate(zip(r.scans, (i, j), strict=True)):
            a = style(fig.add_subplot(gs[h, 1]))
            points = scan.values
            q = scan.q
            # Insert solved threshold crossings as actual samples on the 1D curves.
            extra = [
                (v, level)
                for pair, level in zip(scan.intervals, LEVEL1, strict=True)
                for v, status in pair
                if status == "crossing"
            ]
            pairs = sorted([*zip(points, q, strict=True), *extra])
            xx, yy = zip(*pairs, strict=True)
            t = np.linspace(points[0], points[-1], 200)
            a.plot(
                t,
                (t - r.best.p[k]) ** 2 / r.cov[k, k],
                ls=(0, (4, 3)),
                lw=1.05,
                color=grey,
                alpha=0.86,
            )
            for level, col in zip(LEVEL1, tones, strict=True):
                a.axhline(level, color=col, ls=(0, (4, 3)), lw=1, alpha=0.8)
            a.fill_between(xx, yy, 0, color=tones[0], alpha=0.08)
            a.plot(xx, yy, color=tones[0], lw=1.9, gid="profile-" + str(h))
            a.plot(r.best.p[k], 0, marker="o", color=tones[0], ms=4.2)
            a.set(xlim=(points[0], points[-1]), ylim=(-0.35, 8.5))
            a.set_yticks([0, 2, 4, 6, 8] if not short else [0, 4, 8])
            if h == 0:
                a.tick_params(axis="x", labelbottom=True)
                a.set_xlabel(
                    axis_x if not short else pb.names[i],
                    fontsize=size + 0.3,
                    color=ink,
                    labelpad=2,
                )
                a.set_ylabel("−2 Δln L", fontsize=size, color=ink)
            else:
                text_axes(a, axis_y, "−2 Δln L")
        legend(
            [
                *(
                    key(f"{100 * z:.0f}%", c)
                    for z, c in zip(LEVELS, tones, strict=True)
                ),
                key("Local 68% ellipse", local, "--"),
                key("Best fit", "#ffe78d" if dark else "#be8100", "None", "*"),
            ]
        )
        return ax
    if mode == "hypotheses":
        gs = fig.add_gridspec(2, 1, height_ratios=[2.7, 1], hspace=0.13)
        a = style(fig.add_subplot(gs[0]))
        b = style(fig.add_subplot(gs[1], sharex=a))
        a.tick_params(labelbottom=False)
        n = pb.n
        a.errorbar(
            pb.x,
            n,
            yerr=np.sqrt(n),
            fmt="o",
            color=ink,
            ms=3.8,
            lw=0.8,
            capsize=2,
            gid="observed",
        )
        for h, col in [(r.null, tones[2]), (r.best, tones[0])]:
            mean = pb.predict(h.p)
            a.stairs(mean, pb.edges, baseline=None, color=col, lw=1.75)
        a.set_ylabel("Events / bin", color=ink, fontsize=size + 1)
        b.axhline(0, color=grey, lw=1)
        b.axhspan(-2, 2, color=tones[0], alpha=0.1)
        d = deviance(n, pb.predict(r.best.p))
        b.scatter(pb.x, d, c=[tones[2] if abs(z) > 2 else tones[0] for z in d], s=15)
        a.set_xlim(pb.edges[[0, -1]])
        b.yaxis.set_major_locator(MaxNLocator(3, integer=True, symmetric=True))
        text_axes(
            b,
            "Mass  [GeV]" if pb.base.spec.x == "mass_GeV" else pb.base.spec.x,
            "Dev. res.",
        )
        legend(
            [
                key("Data", ink, "None", "o"),
                key(f"Signal + background   D = {r.best.score:.2f}", tones[0]),
                key(f"Background only   D = {r.null.score:.2f}", tones[2]),
            ]
        )
        return a
    if mode == "toys":
        rows = [x for x in r.trials if x["status"] == "ok"]
        sm = summarize(r)
        if not rows:
            fig.text(
                0.5, 0.5, "No successful pseudoexperiments", ha="center", color=ink
            )
            return None
        gs = fig.add_gridspec(1, 2, width_ratios=[1.06, 1])
        a = style(fig.add_subplot(gs[0]))
        x, y = (np.array([v[key] for v in rows]) for key in ("x_hat", "y_hat"))
        a.scatter(
            x,
            y,
            s=11 if len(x) > 200 else 19,
            alpha=0.59,
            color=tones[0],
            linewidths=0,
            gid="toy-estimates",
        )
        a.plot(
            *r.best.p[list(pb.indices)],
            marker="*",
            ms=14,
            mfc=tones[2],
            mec=ink,
            mew=0.6,
        )
        text_axes(a, axis_x, axis_y)
        b = style(fig.add_subplot(gs[1]))
        for offset, what, tone in ((-0.08, "q_x", tones[0]), (0.08, "q_xy", tones[1])):
            for k, value in enumerate(sm[what]):
                rate = value["coverage"]
                b.errorbar(
                    k + offset,
                    rate * 100,
                    yerr=[
                        [max(rate - value["low"], 0) * 100],
                        [max(value["high"] - rate, 0) * 100],
                    ],
                    fmt="o",
                    color=tone,
                    lw=1.65,
                    ms=6,
                    capsize=4,
                )
        for i, level in enumerate(LEVELS):
            b.plot([i - 0.38, i + 0.38], [level * 100] * 2, ":", color=grey, lw=1.4)
        b.set_xticks([0, 1, 2], ["68%", "95%", "99%"])
        b.set_ylim(
            max(
                0,
                100 * min(0.6, min(t["low"] for k in ("q_x", "q_xy") for t in sm[k]))
                - 5,
            ),
            102,
        )
        b.yaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        text_axes(b, "Nominal level", "Coverage")
        legend(
            [
                key(f"Fits  ·  {len(rows):,}", tones[0], "None", "o"),
                key("Truth", tones[2], "None", "*"),
                key("1D " + r.cfg.x, tones[0]),
                key("Joint", tones[1]),
                key("Nominal", grey, ":"),
            ]
        )
        return a
    raise ValueError("Unknown figure")
