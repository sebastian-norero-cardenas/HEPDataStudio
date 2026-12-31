# SPDX-License-Identifier: GPL-3.0-only
"""One plotting routine for desktop preview and reproducible vector figures."""

import csv
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .expressions import REASONS, provenance


def fmt(v):
    if not np.isfinite(v):
        return "—"
    if v != 0 and (abs(v) < 1e-3 or abs(v) >= 1e5):
        return f"{v:.4g}".replace("e-0", "e-").replace("e+0", "e")
    return f"{v:.6g}"


def mask(s):
    x = s.src.values(s.preview_axis)
    y = s.src.values(s.active_formula)
    valid = np.isfinite(x) & np.isfinite(y)
    if s.preview_log:
        valid &= y > 0
    return x, y, valid


def plot(fig, s, paper=False):
    fig.clear()
    fg, sub, grid, base, accent, amber, bg = (
        ("#19253d", "#415473", "#dee4ee", "#7864bb", "#008779", "#b35e12", "white")
        if paper
        else (
            "#eff2fd",
            "#a9b6d0",
            "#262f40",
            "#aa99fa",
            "#47eed1",
            "#ffc580",
            "#111520",
        )
    )
    fig.set_facecolor(bg)
    width, height = fig.get_size_inches() * fig.dpi
    slim = height < 220 and not paper
    x, y, ok = mask(s)
    sel = np.zeros(s.src.size, dtype=bool)
    sel[s.ids] = True
    if paper:
        rect = [0.13, 0.17, 0.82, 0.65]
    else:
        left = min(0.19, 75 / max(1, width))
        bottom = min(0.33, 27 / max(1, height))
        rect = [left, bottom, 0.965 - left, 0.925 - bottom]
    ax = fig.add_axes(rect, facecolor=bg)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(colors=sub, length=0, pad=6, labelsize=8 if slim else 9)
    ax.set_axisbelow(True)
    ax.grid(True, color=grid, lw=0.75)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=7, integer=s.preview_axis is None))
    ax.yaxis.set_major_locator(
        MaxNLocator(nbins=3 if slim else 5, integer=s.preview_log)
    )
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: fmt(x)))
    ax.yaxis.set_major_formatter(
        FuncFormatter(
            lambda v, _: (
                f"1e{int(v)}"
                if s.preview_log and v == int(v)
                else (f"10^{v:.3g}" if s.preview_log else fmt(v))
            )
        )
    )
    ax.margins(x=0.055, y=0.145)
    if paper:
        formula = next(f for f in s.src.formulas if f.name == s.active_formula)
        title = formula.name + " = " + formula.expression
        if len(title) > 56:
            title = formula.name
        fig.text(
            0.064,
            0.933,
            title,
            weight="bold",
            color=fg,
            fontsize=14,
            parse_math=False,
        )
        fig.text(
            0.064,
            0.877,
            f"{ok.sum():,} plotted of {s.src.size:,} rows     /     {(ok & sel).sum():,} plotted of {len(s.ids):,} selected",
            color=sub,
            fontsize=9,
        )
        ax.set_xlabel(s.label(s.preview_axis), labelpad=12, color=fg, parse_math=False)
        ax.set_ylabel(
            s.label(s.active_formula) + ("   ·   log" if s.preview_log else ""),
            labelpad=9,
            color=fg,
            parse_math=False,
        )
    if not ok.any():
        ax.set_axis_off()
        ax.text(
            0.5,
            0.5,
            "No representable pairs on this scale",
            ha="center",
            va="center",
            color=sub,
        )
        return ax, None, None, np.array([], dtype=int)
    with np.errstate(all="ignore"):
        yy = np.log10(y) if s.preview_log else y
        ref = s.src.values(s.preview_ref) if s.preview_ref else None
        if ref is not None and s.preview_log:
            ref = np.log10(ref)
        matched = (ok & np.isfinite(ref)) if ref is not None else None
        yr = np.r_[yy[ok], ref[matched]] if ref is not None else yy[ok]
        for vals in (x[ok], yr):
            nz = np.abs(vals[vals != 0])
            if len(nz) and (nz.max() > 1e290 or nz.max() < 1e-280):
                raise ValueError("Rescale this axis for plotting.")
            if np.ptp(vals) and np.ptp(vals) < 1e-12 * np.max(np.abs(vals)):
                raise ValueError(
                    "Subtract a reference value to resolve this narrow axis."
                )
    size = 46 if ok.sum() <= 200 else 15 if ok.sum() <= 2500 else 4
    if ref is not None:
        shift = matched & (ref != yy)
        ax.vlines(
            x[shift],
            ref[shift],
            yy[shift],
            colors=amber,
            alpha=0.56,
            lw=1.2,
            rasterized=shift.sum() > 2500,
        )
        a = ax.scatter(
            x[matched],
            ref[matched],
            s=size * 1.58,
            facecolors="none",
            edgecolors=amber,
            label=s.preview_ref,
            linewidths=1.15,
            zorder=3,
            rasterized=matched.sum() > 2500,
        )
        a.set_gid("hds-reference")
    for m, c, name, gid in (
        (ok & ~sel, base, "Other rows", "hds-context"),
        (ok & sel, accent, "Selected", "hds-selected"),
    ):
        if not m.any():
            continue
        marker = ax.scatter(
            x[m],
            yy[m],
            s=size,
            c=c,
            linewidths=0.7 if size > 15 else 0,
            edgecolors=bg,
            alpha=0.96 if size > 15 else 0.72,
            zorder=4,
            label=name,
            rasterized=m.sum() > 2500,
        )
        marker.set_gid(gid)
    if paper:
        legend = ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.17),
            ncols=3,
            fontsize=9,
            frameon=False,
            labelcolor=fg,
        )
        for txt in legend.get_texts():
            txt.set_parse_math(False)
    return ax, x, yy, np.flatnonzero(ok)


def export_observables(s, dest):
    if s.active_formula not in s.src.results:
        raise ValueError("Choose an applied observable.")
    now = datetime.now(UTC)
    out = Path(
        tempfile.mkdtemp(
            dir=dest, prefix=now.strftime("HDS-observables-%Y%m%d-%H%M%S-")
        )
    )
    try:
        _, _, ok = mask(s)
        with (out / "selection.csv").open("w", newline="", encoding="utf8") as stream:
            w = csv.writer(stream)
            w.writerow(s.src.raw.columns)
            w.writerows(s.src.raw.row(int(i)) for i in s.ids)
        with (out / "diagnostics.csv").open("w", newline="", encoding="utf8") as stream:
            w = csv.writer(stream)
            w.writerow(["source_row", "selected", "plotted", *s.src.results])
            sel = np.zeros(s.src.size, dtype=bool)
            sel[s.ids] = True
            for i in range(s.src.size):
                w.writerow(
                    [
                        i + 1,
                        int(sel[i]),
                        int(ok[i]),
                        *(REASONS[r.status[i]] for r in s.src.results.values()),
                    ]
                )
        meta = {
            "application": "HEP Data Studio / HDS-1.0.0",
            "created_utc": now.isoformat(),
            "source": s.src.path.name,
            "sha256": s.src.digest,
            **s.src.settings(),
            **({"match": s.src.lineage} if s.src.lineage else {}),
            "observables": provenance(s.src),
            "cuts": [asdict(c) for c in s.cuts],
            "rows": s.src.size,
            "selected": len(s.ids),
            "plotted": int(ok.sum()),
            "selected_plotted": int(ok[s.ids].sum()),
            "x": s.preview_axis,
            "y": s.active_formula,
            "log_y": s.preview_log,
            "reference": s.preview_ref,
            "scope": "Figure and diagnostics include unselected rows. Only selection.csv is filtered. Row indices start at 1. Unit compatibility requires user review.",
        }
        if ok.any():
            fig = Figure(figsize=(9, 6), dpi=110)
            FigureCanvasAgg(fig)
            plot(fig, s, True)
            for fmt_ in ("svg", "pdf", "png"):
                fig.savefig(out / ("projection." + fmt_), dpi=240, facecolor="white")
            fig.clear()
        (out / "observables.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf8",
        )
        return out
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
