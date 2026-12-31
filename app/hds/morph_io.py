# SPDX-License-Identifier: GPL-3.0-only
"""Anchor import and recalculable morph studies. One common model per scan."""

import csv
import io
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import mass_io as mass
from . import morph as mo
from . import workspace as ws
from .constraint_io import encode, sha
from .hypothesis import decide
from .project import require, write_payload
from .weight_io import table
from .workspace_io import alike, match

KEYS = (
    "templates",
    "rates",
    "validation",
    "residuals",
    "refinement",
    "candidates",
    "global",
    "paired",
    "sequence",
    "discovery",
    "limits",
    "reference",
)
HEADER = mass.HEADER + ["low_GeV", "high_GeV", "produced"]
SCHEMA = "hds.morph/1"


def from_csv(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    header = next(reader, None)
    if header == mass.HEADER:
        return mo.source(mass.from_csv(raw))
    require(
        header == HEADER, "Use a mass scan CSV or append low_GeV,high_GeV,produced."
    )
    bins, prod, rows = {}, {}, []
    for row in reader:
        require(len(row) == len(HEADER), "Incomplete row.")
        rows.append(row[:8])
        if row[2] == "SR":
            m = float(row[0])
            edges = (float(row[8]), float(row[9]))
            n = float(row[10]) if row[10] else None
            require(
                prod.setdefault(m, n) == n
                and bins.setdefault(int(row[3]), edges) == edges,
                "Inconsistent bins or production.",
            )
        else:
            require(not any(row[8:]), "Leave the three extra CR columns empty.")
    f = mass.from_csv(table(mass.HEADER, rows))
    require(
        len(prod) == len(f)
        and len(bins) > 0
        and all(bins[i][1] == bins[i + 1][0] for i in range(1, len(bins))),
        "Non-contiguous bin edges or missing SR.",
    )
    edges = [bins[1][0]] + [bins[i][1] for i in sorted(bins)]
    n = [prod[m] for m, _ in f]
    return mo.source(f, edges, n if any(x is not None for x in n) else None)


def data(d, k):
    if k == "templates":
        return [
            "mass_GeV",
            "origin",
            "left",
            "right",
            "fraction",
            "bin",
            "low",
            "high",
            "axis",
            "nominal",
            "diagnostic_low",
            "diagnostic_high",
            "vertical",
            "slope_variant",
            "holdout_width",
        ], (
            [
                p.mass,
                "anchor" if d.anchor[i] else "morph",
                p.left,
                p.right,
                p.t,
                j + 1,
                d.edges[j],
                d.edges[j + 1],
                "GeV" if d.model["edges"] else "bin",
                v,
                d.low[i, j],
                d.high[i, j],
                p.vertical[j],
                d.sloped[i, j],
                d.holdout_width[i, j],
            ]
            for i, p in enumerate(d.pred)
            for j, v in enumerate(p.y)
        )
    if k == "rates":
        return [
            "mass_GeV",
            "anchor",
            "produced",
            "efficiency",
            "selected",
            "centroid",
            "tv_vs_vertical",
        ], (
            [
                p.mass,
                int(d.anchor[i]),
                p.produced,
                p.eff,
                p.y.sum(),
                p.y @ d.centers / p.y.sum(),
                mo.tv(p.y, p.vertical),
            ]
            for i, p in enumerate(d.pred)
        )
    if k in ("validation", "candidates"):
        rows = d.loo if k == "validation" else d.queue
        return list(rows[0]), (list(r.values()) for r in rows)
    if k == "residuals":
        return [
            "held_out_GeV",
            "bin",
            "truth",
            "reconstructed",
            "vertical",
            "shape_difference",
        ], (
            [p.mass, j + 1, d.y[i, j], v, p.vertical[j], res[j]]
            for i, (p, res) in enumerate(d.residuals, 1)
            for j, v in enumerate(p.y)
        )
    if k == "refinement":
        return ["left", "right", "distance", "above_tolerance"], (
            [a, b, d.distance(a, b), int(d.distance(a, b) > d.c.tolerance)]
            for a, b in zip(d.x, d.x[1:])
        )
    if k == "sequence":
        return ["added_GeV", "origin", "left", "right", "distance"], d.steps
    if k == "global":
        return [
            "grid",
            "points",
            "q0_threshold",
            "hits",
            "trials",
            "p_global",
            "low95",
            "high95",
            "Z_global",
        ], (
            [s, n, q, t.hits, t.n, t.p, t.low, t.high, t.z]
            for s, n, q, t in [
                ("anchors", len(d.m), d.base_q, d.base_tail),
                ("anchors_at_refined_threshold", len(d.m), d.scan.threshold, d.common),
                ("refined", len(d.x), d.scan.threshold, d.peak),
            ]
        )
    if k == "paired":
        return ["trial", "anchor_max_q0", "refined_max_q0", "new_exceedance"], (
            [i + 1, u, v, int(u < d.scan.threshold - 1e-8 <= v)]
            for i, (u, v) in enumerate(zip(d.coarse, d.scan.maxima, strict=True))
        )
    return mass.data(d.scan, k)


def output(d, k):
    return table(*data(d, k))


def payload(d):
    files = {k + ".csv": output(d, k) for k in KEYS}
    files["anchors.json"] = encode(d.model)
    files["family.json"] = encode(d.scan.family)
    files["morph.json"] = encode(
        dict(
            schema=SCHEMA,
            config=asdict(d.c),
            decision=asdict(d.decision) if d.open else None,
            results=d.summary(),
            sha256={k: sha(v) for k, v in files.items()},
        )
    )
    require(
        max(len(v) for k, v in files.items() if k.endswith(".json")) <= 4 * 1024**2,
        "Reduce the number of regions or anchors.",
    )
    require(sum(map(len, files.values())) <= 96 * 1024**2, "Study exceeds 96 MiB.")
    return files


def save(path, d):
    write_payload(path, payload(d))


def source(path):
    try:
        require(path.stat().st_size <= 100 * 1024**2, "Input exceeds 100 MiB.")
        ext = path.suffix.lower()
        if ext == ".csv":
            return from_csv(path.read_bytes())
        if ext == ".json":
            return mo.source(mass.from_json(path.read_bytes()))
        require(ext == ".zip", "Choose a mass CSV, family JSON or morph ZIP.")
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(z.infolist()) == len(names) == len(KEYS) + 3
                and sum(x.file_size for x in z.infolist()) <= 96 * 1024**2
                and "morph.json" in names,
                "Invalid morph archive.",
            )
            return {k: z.read(k) for k in names}
    except (
        csv.Error,
        BadZipFile,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        IndexError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ValueError("Malformed anchor family.") from exc


def reopen(item, step=lambda i, n: None, confirm=False):
    try:
        if "family" in item:
            return mo.blind(item, step=step)
        rec = ws.parse(item["morph.json"])
        ws.exact(rec, "schema config decision results sha256")
        require(
            rec["schema"] == SCHEMA
            and set(item) == set(rec["sha256"]) | {"morph.json"}
            and "morph.json" not in rec["sha256"]
            and all(sha(item[k]) == v for k, v in rec["sha256"].items()),
            "Morph digest mismatch.",
        )
        a = rec["decision"]
        if a is not None:
            require(confirm, "Confirm before opening released totals.")
            ws.exact(a, "analyst reason utc")
            a = decide(a["analyst"], a["reason"], "UNBLIND", a["utc"])
        model = ws.parse(item["anchors.json"])
        ws.exact(model, "family produced edges")
        d = mo.Study(model, mo.Config(**rec["config"]), a, step)
        new = payload(d)
        require(
            set(item) == set(new) and alike(d.summary(), rec["results"], 5e-5),
            "Recalculated results differ.",
        )
        for k, v in new.items():
            if k != "morph.json":
                require(
                    match(v, item[k], 5e-5 if k == "reference.csv" else 2e-6)
                    if k.endswith(".csv")
                    else (
                        v == item[k]
                        if k == "anchors.json"
                        else alike(ws.parse(v), ws.parse(item[k]), 1e-10)
                    ),
                    "Recalculation failed for " + k,
                )
        return d
    except (
        TypeError,
        IndexError,
        KeyError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ValueError("Malformed morph study.") from exc
