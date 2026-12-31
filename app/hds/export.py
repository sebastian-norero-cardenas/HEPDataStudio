# SPDX-License-Identifier: GPL-3.0-only
"""Write a new directory, preserving source cell contents and each original row number."""

import csv
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .expressions import provenance
from .histogram import render
from .plot import build
from .spectrum import measure


def export(s, parent):
    parent = Path(parent)
    stamp = datetime.now(UTC)
    target = Path(
        tempfile.mkdtemp(dir=parent, prefix=stamp.strftime("HDS-%Y%m%d-%H%M%S-"))
    )
    try:
        raw = s.src.raw
        with (target / "selected.csv").open("w", encoding="utf8", newline="") as f:
            out = csv.writer(f)
            out.writerow(raw.columns)
            out.writerows(raw.row(int(i)) for i in s.ids)
        plot = (
            write_spectrum(s, target)
            if s.histogram_active
            else write_scatter(s, target)
        )
        from .table_data import export_view

        meta = {
            "application": "HEP Data Studio / HDS-1.0.0",
            "time_utc": stamp.isoformat(),
            "source": s.src.path.name,
            "source_sha256": s.src.digest,
            **s.src.settings(),
            **({"match": s.src.lineage} if s.src.lineage else {}),
            **({"observables": provenance(s.src)} if s.src.formulas else {}),
            "source_separator": s.src.sep,
            **({"table_view": export_view(s, target)} if s.page == 1 else {}),
            "input_rows": s.src.size,
            "selected_rows": len(s.ids),
            **plot,
            "filters_all": [
                dict(**asdict(c), exact=str(s.src.threshold(c)))
                if c.name in s.src.integers
                else dict(**asdict(c), binary64=s.src.threshold(c).hex())
                for c in s.cuts
            ],
            "indexing": "1-based CSV data records. Row positions exclude headers.",
        }
        (target / "study.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf8",
        )
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


def write_scatter(s, target):
    view = None
    if len(s.drawn):
        fig = Figure(figsize=(9.5, 6), layout="constrained")
        FigureCanvasAgg(fig)
        ax, artist = build(fig, s, paper=True)
        view = [list(ax.get_xlim()), list(ax.get_ylim())]
        fig.savefig(target / "figure.svg", format="svg")
        fig.savefig(target / "figure.png", format="png", dpi=240)
        fig.savefig(target / "figure.pdf", format="pdf")
        x, y = artist.get_offsets().T
        visible = (
            (x >= view[0][0])
            & (x <= view[0][1])
            & (y >= view[1][0])
            & (y <= view[1][1])
        )
        fig.clear()
    with (target / "rows.csv").open("w", encoding="utf8", newline="") as f:
        out = csv.writer(f)
        out.writerow(["selected_row", "source_row", "plotted", "center_in_view"])
        j = 0
        for k, i in enumerate(s.ids, 1):
            included = j < len(s.drawn) and i == s.drawn[j]
            out.writerow([k, i + 1, int(included), int(included and visible[j])])
            if included:
                j += 1
    return {
        "view": "scatter",
        "plotted_rows": len(s.drawn),
        "x": s.x,
        "y": s.y,
        "color": s.color,
        "log_x": s.logx,
        "log_y": s.logy,
        "axes_limits": view,
        "grid": s.grid,
        "point_size": s.size,
    }


def write_spectrum(s, target):
    d = measure(s)
    spec = d.spec
    with (target / "bins.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "bin",
                "low",
                "high",
                "upper_inclusive",
                "count",
                "fraction",
                "density",
                "cumulative_fraction",
            ]
        )
        total = 0
        for k, count in enumerate(d.counts):
            total += int(count)
            norm = [d.fractions[k], d.density[k], total / d.n] if d.n else ["", "", ""]
            w.writerow(
                [
                    k + 1,
                    spec.edges[k],
                    spec.edges[k + 1],
                    int(spec.closed and k == len(d.counts) - 1),
                    count,
                    *norm,
                ]
            )
    with (target / "rows.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["selected_row", "source_row", "classification", "bin"])
        for j, (row, k) in enumerate(zip(s.ids, d.slots, strict=True), 1):
            category = d.classification(k)
            w.writerow([j, row + 1, category, k + 1 if category == "bin" else ""])
    view = None
    if d.n:
        fig = Figure(figsize=(9.5, 6), layout="constrained")
        FigureCanvasAgg(fig)
        ax, _ = render(fig, s, d, paper=True)
        view = [list(ax.get_xlim()), list(ax.get_ylim())]
        for ext in ("svg", "pdf", "png"):
            fig.savefig(target / ("figure." + ext), format=ext, dpi=240)
        fig.clear()
    return {
        "view": "histogram",
        "plotted_rows": d.n,
        "axes_limits": view,
        "histogram": asdict(spec),
        "statistics": d.stats,
        "convention": "Left closed, right open except if closed=true for the last bin only.",
        "normalization": "Unit weights. Fraction = count / in_range. Density = fraction / bin width.",
        "statistics_scope": "Unbinned finite in-range values, population standard deviation (ddof=0).",
    }
