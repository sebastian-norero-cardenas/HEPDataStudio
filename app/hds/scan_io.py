# SPDX-License-Identifier: GPL-3.0-only
"""Document the exact selection, pairwise availability, counts and plots."""

import csv
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .expressions import provenance
from .scan_plot import matrix_plot, pair_plot
from .scans import Analysis


def write_csv(path, header, records):
    with path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(records)


def export_scan(s, parent):
    a = Analysis(s)
    cfg = a.spec
    now = datetime.now(UTC)
    out = Path(
        tempfile.mkdtemp(dir=parent, prefix=now.strftime("HDS-scan-%Y%m%d-%H%M%S-"))
    )
    try:
        write_csv(
            out / "selection.csv",
            s.src.raw.columns,
            (s.src.raw.row(int(i)) for i in a.ids),
        )
        write_csv(
            out / "rows.csv",
            ["source_row", "selected", "in_pair", *[f"bin.{d.name}" for d in a.dims]],
            (
                [
                    i + 1,
                    int(a.keep[i]),
                    int(a.x.valid[i] and a.y.valid[i]),
                    *(int(d.idx[i] + 1) if d.valid[i] else "" for d in a.dims),
                ]
                for i in range(s.src.size)
            ),
        )
        write_csv(
            out / "histograms.csv",
            ["field", "bin", "left", "right", "source", "selected"],
            (
                [d.name, i + 1, d.edges[i], d.edges[i + 1], n, d.subset[i]]
                for d in a.dims
                for i, n in enumerate(d.counts)
            ),
        )
        write_csv(
            out / "correlations.csv",
            ["x", "y", "method", "n_source", "r_source", "n_selected", "r_selected"],
            (
                [
                    a.dims[j].name,
                    a.dims[i].name,
                    cfg.method,
                    p.n,
                    p.all_r,
                    p.selected,
                    p.r,
                ]
                for (i, j), p in sorted(a.pairs.items())
            ),
        )
        write_csv(
            out / "density.csv",
            [
                "x_bin",
                "y_bin",
                "x_left",
                "x_right",
                "y_left",
                "y_right",
                "source",
                "selected",
            ],
            (
                [
                    j + 1,
                    i + 1,
                    a.x.edges[j],
                    a.x.edges[j + 1],
                    a.y.edges[i],
                    a.y.edges[i + 1],
                    n,
                    a.highlight[i, j],
                ]
                for i, row in enumerate(a.density)
                for j, n in enumerate(row)
            ),
        )
        info = {
            "application": "HEP Data Studio / HDS-1.0.0",
            "format": "hds.scan.results/1",
            "created_utc": now.isoformat(),
            "source": s.src.path.name,
            "sha256": s.src.digest,
            **s.src.settings(),
            **({"match": s.src.lineage} if s.src.lineage else {}),
            **({"observables": provenance(s.src)} if s.src.formulas else {}),
            "source_rows": s.src.size,
            "selected_rows": len(a.ids),
            "spec": asdict(cfg),
            "cuts": [asdict(c) for c in s.cuts],
            "x": a.x.name,
            "y": a.y.name,
            "pair": asdict(a.pair),
            "availability": [
                {
                    "field": d.name,
                    "log10": d.log,
                    "missing_or_nonfinite": d.missing,
                    "off_log": d.nonpositive,
                    "valid": int(d.counts.sum()),
                    "selected_valid": int(d.subset.sum()),
                }
                for d in a.dims
            ],
            "row_map": "1-based source records excluding header. selection.csv is the selected subsequence in source order. Blank bin = unavailable.",
            "bin_rule": "Full valid source domain per field. Original-unit edges, left included, right excluded except at last bin. Unit counts. spec.x and spec.y are zero-based axis indices.",
            "statistics": "Pairwise valid rows only. Pearson uses displayed coordinates (log10 when active). Spearman uses average ranks per pair. Blank or null for n < 2 or constant input.",
            "scope": "Recorded samples. Counts do not estimate probabilities or certify physical validity. Complete CSV is embedded only when saving an .hds project.",
        }
        (out / "scan.json").write_text(
            json.dumps(info, indent=2, allow_nan=False, ensure_ascii=False) + "\n",
            encoding="utf8",
        )
        with rc_context(
            {
                "text.usetex": False,
                "pdf.fonttype": 42,
                "savefig.bbox": None,
                "savefig.transparent": False,
            }
        ):
            for name, shape, func in [
                ("matrix", (9, 9), matrix_plot),
                ("projection", (8.2, 6.5), pair_plot),
            ]:
                fig = Figure(figsize=shape, dpi=110)
                FigureCanvasAgg(fig)
                func(fig, a, True)
                for fmt in ("pdf", "svg", "png"):
                    fig.savefig(out / f"{name}.{fmt}", dpi=240, facecolor="white")
                fig.clear()
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out
