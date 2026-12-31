# SPDX-License-Identifier: GPL-3.0-only
"""A common scale for each original edge. No model for the response between samples."""

from math import log2

import numpy as np

from .adaptive_plot import COLORS, PRINT
from .campaign_io import can_recount


def pct(v):
    return f"{v * 100:.5g}%" if v is not None else "—"


def title(c, t):
    if can_recount(c):
        return f"{t.left[0]:g} GeV"
    return f"#{t.rank}    {t.code}"


def draw(fig, c, k, view, code=None, index=0, printable=False):
    fig.clear()
    b = c.rounds[k]
    colors = PRINT if printable else COLORS
    mint, blue, red, _, gold, lav = colors
    bg, ink, sub, grid, soft = (
        ("#ffffff", "#122542", "#415878", "#d3ddeb", "#eef4fb")
        if printable
        else ("#111520", "#edf3fd", "#a5b5d2", "#2b374f", "#192337")
    )
    fig.set_facecolor(bg)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.set_axis_off()
    compact = fig.get_figwidth() < 6.7
    fs = 8 if compact else 9.7

    def text(x, y, t, color=ink, size=fs, bold=False, align="left"):
        ax.text(
            x,
            y,
            str(t),
            color=color,
            fontsize=size,
            weight="bold" if bold else "normal",
            va="center",
            ha=align,
            parse_math=False,
        )

    def line(x, y, a, h, color=grid, lw=1):
        ax.plot([x, a], [y, h], color=color, lw=lw, solid_capstyle="round")

    def dot(x, y, color, s=25):
        ax.scatter([x], [y], s=s, c=color, edgecolors=bg, linewidths=0.8, zorder=5)

    def legend(items):
        for x, (v, col) in zip(np.linspace(0.035, 0.68, len(items)), items):
            dot(x, 0.052, col, 26)
            text(x + 0.018, 0.052, v, sub, fs - 1)

    def row(i):
        y = 0.78 - i * dy
        if start + i == index and not printable:
            ax.axhspan(y - 0.43 * dy, y + 0.43 * dy, color=soft, xmin=0.007, xmax=0.991)
        hits.append((y, start + i))
        return y

    hits = []
    nrows = 7 if fig.get_figheight() < 4 else 10
    history = list(c.history(code, k + 1))
    if view == "Progress":
        n = len(history)
        text(0.03, 0.934, "Remaining bracket width", ink, fs + 2, True)
        text(0.97, 0.934, "Target  " + pct(c.goal), gold, fs, True, "right")
        if history[-1][1]:
            extent = max(-log2(c.goal), -log2(history[-1][3])) + 0.45
            Y = lambda v: 0.799 + log2(v) * 0.575 / extent
            x = np.linspace(0.138, 0.936, n)
            for j in range(0, int(extent) + 1, max(1, int(extent // 6))):
                y = Y(2 ** (-j))
                line(0.12, y, 0.962, y)
                text(0.103, y, pct(2 ** (-j)), sub, fs - 1, False, "right")
            ax.plot([0.12, 0.962], [Y(c.goal)] * 2, "--", lw=1.4, c=gold)
            for idx, color, size in [(4, lav, 74), (3, mint, 27)]:
                vals = [Y(t[idx]) for t in history]
                ax.plot(x, vals, c=color, lw=2.5 if idx == 4 else 1.5)
                for j, (a, y) in enumerate(zip(x, vals)):
                    dot(a, y, color, size)
            for j, a in enumerate(x):
                if j % max(1, (n + 6) // 8) == 0 or j == n - 1:
                    text(
                        a,
                        0.155,
                        "Start" if not j else f"R{j}",
                        sub,
                        fs - 1,
                        False,
                        "center",
                    )
            legend([("Widest", lav), ("Median", mint), ("Target", gold)])
        else:
            text(
                0.5, 0.5, "No targeted interval in this selection", sub, align="center"
            )
        return hits, 1
    if view == "Frontiers":
        items = [i for i, t in enumerate(b.after) if code is None or t.code == code]
    elif view == "Ledger":
        items = [i for i, t in enumerate(b.tasks) if code is None or code in t.codes]
    else:
        items = [v for v in c.a.codes if code is None or v == code]
    count = len(items)
    start = index // nrows * nrows
    section = items[start : start + nrows]
    dy = 0.61 / max(len(section) - 1, 5)
    text(
        0.024,
        0.946,
        {
            "Frontiers": "Original interval  /  measured refinement",
            "Ledger": "Proposals  /  response status",
            "Scenarios": "Scenario completeness",
        }[view],
        ink,
        fs + 1.6,
        True,
    )
    text(
        0.975,
        0.946,
        f"R{k + 1:02d}   ·   {start + 1 if count else 0}–{start + len(section)} / {count}",
        sub,
        fs - 1,
        False,
        "right",
    )
    if not section:
        text(0.5, 0.50, "No entries in this selection", sub, align="center")
        return hits, count
    if view == "Frontiers":
        x1, x2 = 0.207, 0.827
        x = lambda v: x1 + (x2 - x1) * v
        text(
            0.025,
            0.869,
            "MIN pT" if can_recount(c) else "SITE   /   TEST",
            sub,
            fs - 1.4,
            True,
        )
        text(0.972, 0.869, "WIDTH", sub, fs - 1.4, True, "right")
        for val in [0, 0.25, 0.5, 0.75, 1]:
            line(x(val), 0.122, x(val), 0.827)
            text(x(val), 0.869, pct(val), sub, fs - 1, False, "center")
        for i, j in enumerate(section):
            y = row(i)
            current = b.after[j]
            old = c.rounds[0].before[j]
            span = c.distance(old.left, old.right)
            X = lambda pt, origin=old.left, length=span: x(
                c.distance(origin, pt) / length
            )
            text(0.025, y, title(c, current), ink, fs - 0.45, True)
            line(x1, y, x2, y, grid, 6)
            for m in range(k + 1):
                t = c.rounds[m].after[j]
                if t.fraction >= 1:
                    continue
                line(X(t.left), y, X(t.right), y, blue, 5)
                if m == k:
                    continue
                for point in (t.left, t.right):
                    dot(X(point), y, blue, 21)
            l, r = X(current.left), X(current.right)
            resolved = current.fraction < 1
            col = mint if resolved else gold
            if resolved:
                line(l, y, r, y, mint, 6)
            for u in (l, r):
                dot(u, y, col, 47)
            text(0.972, y, pct(current.fraction), col, fs, True, "right")
        for position, (label, color) in zip(
            (0.033, 0.278, 0.522, 0.774),
            [
                ("Original", sub),
                ("Earlier", blue),
                ("Refined", mint),
                ("Unchanged", gold),
            ],
        ):
            dot(position, 0.052, color, 26)
            text(position + 0.018, 0.052, label, sub, fs - 1)
    else:
        pos = (
            [0.025, 0.155, 0.348, 0.548, 0.708, 0.858]
            if view == "Ledger"
            else [0.025, 0.22, 0.375, 0.548, 0.708, 0.858]
        )
        heads = (
            ["SITE", "X", "Y", "DONE", "OPEN", "FAILED"]
            if view == "Ledger"
            else ["TEST", "TRACKS", "WIDEST", "DONE", "OPEN", "FAILED"]
        )
        for a, t in zip(pos, heads):
            text(a, 0.87, t, sub, fs - 1.5, True)
        line(0.022, 0.837, 0.968, 0.837)
        for i, v in enumerate(section):
            y = row(i)
            if view == "Ledger":
                task = b.tasks[v]
                keys = [(v, u) for u in task.codes if code is None or u == code]
                fields = [
                    f"#{v + 1}",
                    *(f"{q:.4g}" if compact else f"{q:.7g}" for q in task.point),
                ]
            else:
                keys = [(j, v) for j, t in enumerate(b.tasks) if v in t.codes]
                values = [t.fraction for t in b.after if t.code == v]
                fields = [v, len(values), pct(max(values, default=None))]
            states = [b.state(*u) for u in keys]
            fields.extend(states.count(s) for s in ("done", "pending", "failed"))
            for a, t, col in zip(pos, fields, [ink, sub, sub, mint, gold, red]):
                text(a, y, t, col, fs - 0.55, True)
        legend([("Accepted", mint), ("Awaiting data", gold), ("Retry", red)])
    return hits, count
