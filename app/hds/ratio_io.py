# SPDX-License-Identifier: GPL-3.0-only
"""Portable cut scans. All values in the archives use the input units."""

import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import ratio_inputs as inputs
from . import replica_io, scale_io
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .ratios import KEYS, REL_FLOOR, Config
from .suite_inputs import LIMIT
from .weight_io import table

FORMAT = "hds.ratios/1"


def clean(v):
    return float(v) if np.isfinite(v) else ""


def rows(r, k):
    v = r.views[k]
    for i in range(len(v.central)):
        coord = (
            [r.edges[i], r.edges[i + 1], r.n[i + 1], r.reference_n[i + 1]]
            if k
            else [r.thresholds[i], "", r.accepted[i], r.base]
        )
        yield [i, *coord, *v.row(i).values(), v.bad_pdf[i], v.bad_scale[i]]


def coordinates(r, k):
    return table(
        [
            "index",
            "low" if k else "threshold",
            "high",
            "selected",
            "reference",
            *r.views[k].row(0),
            "invalid_replicas",
            "invalid_scales",
        ],
        rows(r, k),
    )


def matrix(r):
    return table(
        ["quantity", "i", "j", "mc_cov", "pdf_cov"],
        (
            [key, i, j, clean(x), clean(v.pdf[i, j])]
            for key, v in zip(KEYS, r.views, strict=True)
            for (i, j), x in np.ndenumerate(v.mc)
        ),
    )


def bins(r):
    return table(
        [
            "variation",
            "id",
            "slot",
            "selected",
            "reference",
            "selected_sumw2",
            "reference_sumw2",
        ],
        (
            [
                name,
                weight,
                i,
                r.a[k, i],
                r.b[k, i],
                "" if k else r.selected_q[i],
                "" if k else r.reference_q[i],
            ]
            for k, (name, weight) in enumerate(r.labels)
            for i in range(len(r.n))
        ),
    )


def variations(r):
    return table(
        ["quantity", "variation", "id", "index", "value"],
        (
            [key, name, weight, i, clean(y)]
            for key, v in zip(KEYS, r.views, strict=True)
            for k, (name, weight) in enumerate(r.labels)
            for i, y in enumerate(v.y[k])
        ),
    )


def selected(r):
    return table(
        ["variation", "id", "threshold", "selected", "reference", "efficiency"],
        (
            [name, weight, x, r.passed[k, i], r.total[k], clean(r.eff.y[k, i])]
            for k, (name, weight) in enumerate(r.labels)
            for i, x in enumerate(r.thresholds)
        ),
    )


def payload(r):
    s = r.s
    name = (
        ("input.lhe.gz" if s.raw.startswith(b"\x1f\x8b") else "input.lhe")
        if s.kind == "lhe"
        else "input.csv"
    )
    files = {
        name: s.raw,
        "yields.csv": bins(r),
        "thresholds.csv": selected(r),
        "variations.csv": variations(r),
        "covariance.csv": matrix(r),
    }
    for k, key in enumerate(KEYS):
        files[key + ".csv"] = coordinates(r, k)
    meta = {
        "schema": FORMAT,
        "name": s.name,
        "origin": s.origin,
        "mode": s.mode,
        "unit": r.unit,
        "config": asdict(r.cfg),
        "summary": r.summary,
        "reference": "All events unless a strict lower bound is given. Apply every tested threshold strictly inside this reference.",
        "normalization": "Efficiency uses all reference events, including flows. Differential spectra divide by bin width. Shapes use visible integrals. Shape ratios use both visible integrals.",
        "mc": "Linearized common-event Poisson covariance. Independent strata are disjoint threshold slices or passing and failing events per bin.",
        "pdf": "Equal replicas, member zero excluded, sample covariance N-1. Linear P16/50/84. Incomplete ensembles left blank.",
        "slots": "yields.csv uses 0 below, 1 to B visible, B+1 above. All other tables use zero-based indices, without flows.",
        "denominator_floor_relative_to_sum_abs": float(REL_FLOOR),
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    files["ratios.json"] = encode(meta)
    require(
        sum(map(len, files.values())) <= MAX_BYTES, "Study exceeds the 256 MiB limit."
    )
    return files


def save(path, r):
    write_payload(path, payload(r))


def transfer(r):
    s = inputs.parse(r.s.name, r.s.raw)
    return s.run(s.from_settings(r.cfg))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.namelist())
                and sum(x.file_size for x in z.infolist()) <= MAX_BYTES,
                "Invalid size or duplicate name.",
            )
            if "ratios.json" not in names:
                if "replicas.json" in names:
                    return transfer(replica_io.reopen(path))
                if "scales.json" in names:
                    return transfer(scale_io.reopen(path))
                raise ValueError("Choose a Ratios, Systematics or PDF replicas study.")
            src = names & {"input.lhe", "input.lhe.gz", "input.csv"}
            require(
                len(src) == 1
                and len(names) == 11
                and z.getinfo("ratios.json").file_size <= 65536,
                "Invalid ratio study.",
            )
            key = src.pop()
            require(z.getinfo(key).file_size <= LIMIT, "Input too large.")
            meta = json.loads(z.read("ratios.json"))
            require(
                meta["schema"] == FORMAT and isinstance(meta["name"], str),
                "Unknown ratios format.",
            )
            r = inputs.parse(meta["name"], z.read(key)).run(Config(**meta["config"]))
            files = payload(r)
            require(
                set(files) == names and all(z.read(k) == v for k, v in files.items()),
                "Predictions differ from the reconstructed study.",
            )
            return r
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        RuntimeError,
        BadZipFile,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ValueError("Invalid ratio archive.") from exc
