# SPDX-License-Identifier: GPL-3.0-only
"""Persist two complete CSVs and a declarative recipe. Reconstruct every pairing on load."""

import csv
import hashlib
import json
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .data import Study
from .matching import VERSION, Match, Recipe


def save_match(m, path):
    from .project import MAX_BYTES, write_payload

    meta = m.metadata()
    payload = {}
    for record, src in zip(meta["sources"], (m.a, m.b), strict=True):
        if hashlib.sha256(src.original).hexdigest() != src.digest:
            raise ValueError("Original CSV not available.")
        payload["data/" + src.digest + ".csv"] = src.original
    manifest = json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False).encode()
    payload["comparison.json"] = manifest
    if sum(map(len, payload.values())) > MAX_BYTES or len(manifest) > 4 * 1024**2:
        raise ValueError("This study exceeds portable file limits.")
    write_payload(path, payload)


def reopen(z, d):
    if d["format"] != VERSION or len(d["sources"]) != 2:
        raise ValueError("Expected two sources.")
    studies = []
    names = {"comparison.json"}
    for r in d["sources"]:
        name = r["name"]
        if (
            not isinstance(name, str)
            or name in ("", ".", "..")
            or "/" in name
            or "\0" in name
        ):
            raise ValueError("Invalid source name.")
        member = "data/" + r["sha256"] + ".csv"
        data = z.read(member)
        if hashlib.sha256(data).hexdigest() != r["sha256"]:
            raise ValueError("CSV fingerprint mismatch.")
        names.add(member)
        from .ingest import embedded

        studies.append(Study(embedded(name, data, r)))
    if names != set(z.namelist()):
        raise ValueError("Unexpected project member.")
    cfg = dict(d["recipe"])
    cfg["keys"] = tuple(tuple(k) for k in cfg["keys"])
    recipe = Recipe(**cfg)
    result = Match(studies[0].src, studies[1].src, recipe)
    if json.loads(json.dumps(result.metadata())) != d:
        raise ValueError("Rebuilt match differs from stored audit.")
    return studies, recipe


def export_match(m, parent):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from .match_plot import render

    stamp = datetime.now(UTC)
    target = Path(
        tempfile.mkdtemp(dir=parent, prefix=stamp.strftime("HDS-match-%Y%m%d-%H%M%S-"))
    )
    try:
        meta = m.metadata()
        meta.update(
            application="HEP Data Studio / HDS-1.0.0", created_utc=stamp.isoformat()
        )
        draws = False
        if m.show.any() and not m.conflicts:
            fig = Figure(figsize=(9.2, 6.1), dpi=100)
            FigureCanvasAgg(fig)
            draws = render(fig, m, True) is not None
            for ext in ("pdf", "svg", "png") if draws else ():
                fig.savefig(target / ("comparison." + ext), dpi=240, facecolor="white")
            fig.clear()
        if not draws:
            meta["plotted"] = 0
        if m.output:
            body = m.csv_bytes()
            (target / "matched.csv").write_bytes(body)
            meta["matched_sha256"] = hashlib.sha256(body).hexdigest()
        with (target / "audit.csv").open("w", encoding="utf8", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "row_a",
                    "row_b",
                    "match_status",
                    "output_row",
                    "comparison",
                    "value_a",
                    "value_b",
                    "b_minus_a",
                    "b_over_a",
                    "plotted",
                ]
            )

            def cell(x):
                return float(x) if np.isfinite(x) else None

            output = {r: i + 1 for i, r in enumerate(m.output)}
            for r in m.records:
                i = m.lookup.get(r)
                values = (
                    [cell(data[i]) for data in (m.left, m.right, m.delta, m.ratio)]
                    if i is not None
                    else [None] * 4
                )
                w.writerow(
                    [
                        *r.locations,
                        r.status,
                        output.get(r),
                        m.explanation(r),
                        *values,
                        int(draws and i is not None and m.show[i]),
                    ]
                )
            if len(m.scope) < m.b.size:
                scope = set(m.scope)
                for j in range(m.b.size):
                    if j not in scope:
                        w.writerow(
                            [
                                None,
                                j + 1,
                                "Outside B subset",
                                None,
                                None,
                                None,
                                None,
                                None,
                                None,
                                0,
                            ]
                        )
        (target / "match.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf8",
        )
        return target
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
