# SPDX-License-Identifier: GPL-3.0-only
"""Regional data, process composition, modifier links and fit verification."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

MODES = (
    "Spectrum",
    "Yields",
    "Sources",
    "MC errors",
    "Profile",
    "Matrix",
    "pyhf",
    "Tables",
)
TITLES = (
    "Regional model",
    "Post-fit yields",
    "Shared modifiers",
    "Template statistics",
    "Profile likelihood",
    "Parameter correlations",
    "Independent fits",
    "Numerical tables",
)


def global_indices(d):
    i = [k for k, t in enumerate(d.e.types) if t not in ("staterror", "shapesys")]
    return i[:12] if len(i) > 1 else list(range(min(len(d.best), 9)))


def draw(fig, d, v, light=False, paper=False):
    fig.clear()
    mode, j, prior = v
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

    def short(t):
        return t[:11] + ("…" if len(t) > 11 else "")

    r = d.book["regions"][j]
    name = r["name"]
    sl = d.e.spans[name]
    n = len(r["observed"])
    x = np.arange(1, n + 1)
    colors = [blue, lav, gold, teal, rose, "#6aabbb", "#cd8563", "#9291cf"]

    def signal(s):
        return any(m["name"] == d.book["poi"] for m in s["modifiers"])

    ordered = sorted(r["samples"], key=signal)

    def pieces(region):
        out = []
        for a in sorted(region["samples"], key=signal):
            out.append((a["name"], d.after[region["name"], a["name"]]))
        return (
            out
            if len(out) <= 5
            else [*out[:4], ("Remaining", np.sum([v for _, v in out[4:]], axis=0))]
        )

    ax = axes([0.11, 0.37, 0.86, 0.41] if mode == 0 else [0.12, 0.18, 0.84, 0.62])
    if mode == 0:
        base = np.zeros(n)
        for i, (key, y) in enumerate(pieces(r)):
            ax.bar(
                x,
                y,
                width=0.88,
                bottom=base,
                color=colors[i],
                alpha=0.76,
                label=short(key),
            )
            base += y
        e = np.arange(n + 1) + 0.5
        y = d.post[sl]
        sd = d.band[sl]
        ax.stairs(y + sd, e, baseline=y - sd, color=fg, alpha=0.17, fill=True)
        if prior:
            ax.stairs(
                d.pre[sl],
                e,
                baseline=None,
                color=gold,
                lw=1.8,
                ls="--",
                label="Pre-fit",
            )
        ax.stairs(y, e, baseline=None, color=teal, lw=1.75)
        obs = d.e.y[sl]
        ax.errorbar(
            x,
            obs,
            yerr=np.sqrt(obs),
            fmt="o",
            color=fg,
            lw=1,
            ms=3.7,
            capsize=1.4,
            label="Data",
        )
        ax.set(xlim=(0.5, n + 0.5), ylim=(0, None))
        ax.tick_params(labelbottom=False)
        legend(ax, len(pieces(r)) + 1 + int(prior))
        yl(ax, "Events / bin")
        b = axes([0.11, 0.17, 0.86, 0.145])
        delta = obs - y
        b.bar(x, delta, width=0.78, color=np.where(delta >= 0, teal, rose))
        b.axhline(0, color=sub, lw=0.8)
        b.set_xlim(0.5, n + 0.5)
        b.set_xticks(x[:: max(1, int(np.ceil(n / 14)))])
        yl(b, "Data − fit")
        xl(b, "Bin")
    elif mode == 1:
        regs = d.book["regions"]
        xs = np.arange(len(regs))
        keys = list(dict.fromkeys(k for r in regs for k, _ in pieces(r)))
        allv = [dict(pieces(r)) for r in regs]
        base = np.zeros(len(regs))
        for i, k in enumerate(keys[:6]):
            v = np.array([np.sum(row.get(k, 0)) for row in allv])
            ax.bar(
                xs,
                v,
                width=0.57,
                bottom=base,
                label=short(k),
                color=colors[i],
                alpha=0.8,
            )
            base += v
        if len(keys) > 6:
            ax.bar(
                xs,
                np.array([sum(float(np.sum(a)) for a in row.values()) for row in allv])
                - base,
                width=0.57,
                bottom=base,
                label="Rest",
                color=sub,
            )
        ax.plot(xs, [sum(r["observed"]) for r in regs], "o", color=fg, label="Data")
        ax.set_xticks(
            xs, [short(r["name"]) for r in regs], rotation=25 if len(regs) > 5 else 0
        )
        yl(ax, "Events")
        legend(ax, len(keys) + 1)
    elif mode == 2:
        keys = list(dict.fromkeys(m["name"] for p in ordered for m in p["modifiers"]))[
            :12
        ]
        if not keys:
            ax.set_axis_off()
            ax.text(0.5, 0.5, "No modifiers in this region", color=fg, ha="center")
        else:
            ax.set_position([0.18, 0.25, 0.78, 0.66])
            ax.grid(False)
            shown = ordered[:12]
            for i, p in enumerate(shown):
                for k, key in enumerate(keys):
                    match = next((u for u in p["modifiers"] if u["name"] == key), None)
                    c = {
                        "normsys": lav,
                        "normfactor": teal,
                        "histosys": gold,
                        "staterror": blue,
                        "shapesys": rose,
                    }
                    ax.scatter(
                        k,
                        i,
                        s=75 if small else 150,
                        marker="s",
                        color=c[match["type"]] if match else line,
                        alpha=0.95 if match else 0.4,
                    )
            ax.set_xticks(
                range(len(keys)), [short(t) for t in keys], rotation=28, ha="right"
            )
            ax.set_yticks(range(len(shown)), [short(p["name"]) for p in shown])
            ax.set(xlim=(-0.6, len(keys) - 0.4), ylim=(len(shown) - 0.45, -0.55))
    elif mode == 3:
        count = 0
        for s in ordered:
            for m in s["modifiers"]:
                if m["type"] in ("staterror", "shapesys") and count < 8:
                    y = np.array(s["data"])
                    sd = np.asarray(m["data"])
                    a = np.divide(
                        sd * 100,
                        y,
                        out=np.full_like(sd, np.nan, dtype=float),
                        where=y > 0,
                    )
                    ax.plot(
                        x,
                        a,
                        "o-",
                        lw=1.7,
                        ms=3.4,
                        color=colors[count],
                        label=short(s["name"]),
                    )
                    count += 1
        if count:
            legend(ax, count)
        else:
            ax.text(
                0.5,
                0.5,
                "No template errors specified",
                transform=ax.transAxes,
                ha="center",
                color=fg,
            )
        ax.set_xticks(x[:: max(1, int(np.ceil(n / 15)))])
        xl(ax, "Bin")
        yl(ax, "Absolute MC error / nominal [%]")
    elif mode == 4:
        u, q = d.scan.T
        ax.axvspan(d.low, d.high, color=teal, alpha=0.14, label="Δ = 1 interval")
        ax.axhline(1, ls="--", color=gold)
        ax.plot(u, q, "o-", ms=3, lw=2, color=lav, label="HDS")
        if d.audit["refits"]:
            a = np.array(d.audit["refits"])
            ax.scatter(
                a[:, 0],
                a[:, 2],
                s=70,
                facecolors="none",
                edgecolors=gold,
                lw=1.8,
                label="pyhf",
            )
        ax.set_ylim(-0.15, min(7, max(1.5, q.max() * 1.15)))
        xl(ax, "Signal strength    /    " + d.book["poi"])
        yl(ax, "−2 ln likelihood ratio")
        legend(ax, 3)
    elif mode == 5:
        ids = global_indices(d)
        f = d.sd[ids]
        scale = np.outer(f, f)
        a = np.divide(
            d.V[np.ix_(ids, ids)], scale, out=np.zeros_like(scale), where=scale > 0
        )
        labels = [short(d.e.names[t]) for t in ids]
        ax.set_position([0.21, 0.25, 0.73, 0.67])
        ax.grid(False)
        ax.imshow(
            a,
            vmin=-1,
            vmax=1,
            aspect="auto",
            cmap=LinearSegmentedColormap.from_list("rho", [lav, bg, teal]),
        )
        ax.set_xticks(range(len(ids)), labels, rotation=25, ha="right")
        ax.set_yticks(range(len(ids)), labels)
        if len(ids) <= 8:
            for i, row in enumerate(a):
                for k, val in enumerate(row):
                    ax.text(
                        k,
                        i,
                        (
                            "—"
                            if not scale[i, k]
                            else f"{val:.2f}"
                            if abs(val) > 0.005
                            else "0"
                        ),
                        ha="center",
                        va="center",
                        color=bg if abs(val) > 0.6 else fg,
                        fontsize=fs,
                    )
    else:
        ref = d.audit
        ax.set_position([0.2, 0.19, 0.74, 0.68])
        ax.axvspan(d.low, d.high, color=teal, alpha=0.1)
        ax.scatter(d.mu, 1, s=76, color=teal)
        if ref["mu"] is not None:
            ax.scatter(ref["mu"], 0, s=76, color=gold)
        for i, v in enumerate([ref["mu"], d.mu]):
            if v is not None:
                ax.annotate(
                    f"{v:.7g}",
                    (v, i),
                    xytext=(0, 13),
                    textcoords="offset points",
                    color=fg,
                    ha="center",
                    fontsize=fs + 1,
                )
        ax.axvline(d.mu, ls="--", lw=1, color=lav)
        w = max(1e-6, d.high - d.low)
        ax.set(xlim=(d.low - 0.15 * w, d.high + 0.15 * w), ylim=(-0.5, 1.6))
        ax.set_yticks([0, 1], ["pyhf", "HDS"])
        xl(ax, "Best fit    /    " + d.book["poi"])
    return ax


def save(path, d, v):
    fig = Figure(figsize=(11.4, 7))
    draw(fig, d, v, paper=True)
    fig.savefig(path, dpi=185, bbox_inches="tight", pad_inches=0.18)
