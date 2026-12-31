# SPDX-License-Identifier: GPL-3.0-only
"""Reproducible discrete global tests. Refit trials replay on import."""

import io
import json
import math
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import binned_io as bio
from . import lee
from . import observed_io as previous
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.global-test/1"
TABLES = (
    "scan",
    "maxima",
    "tails",
    "trials",
    "correlations",
    "estimates",
    "profiled",
    "basis",
    "covariance",
)
EXTRA = "gaussian"
TAIL = ["hits", "N", "p", "p_low", "p_high", "Z", "Z_low", "Z_high"]


def data(d, key, preview=False):
    axis = "mass_GeV" if d.r.c.axis else "test_index"
    if key == "scan":
        return [
            "method",
            axis,
            "signal",
            "q_obs",
            "Z_local",
            "p_asymptotic",
            "threshold_q",
            "local_hits",
            "local_p",
            "global_hits",
            "global_p",
            "peak_count",
        ], [
            [
                lee.METHODS[e.method],
                x,
                d.names[i],
                q,
                math.sqrt(q) if q is not None else None,
                float(lee.ndtr(-math.sqrt(q))) if q is not None else None,
                d.q if q is None else q,
                l.hits,
                l.p,
                g.hits,
                g.p,
                e.frequency[i],
            ]
            for e in d.ensembles
            for i, (x, q, (l, g)) in enumerate(
                zip(d.x, d.observed, e.points, strict=True)
            )
        ]
    if key == "estimates":
        return [
            "method",
            "threshold_type",
            "reference",
            "q",
            "Z_threshold",
            "CI_percent",
            *TAIL,
            "local_hits",
            "local_p",
            "factor",
            "p_local_asym",
            "p_iid",
            "bonferroni",
            "zero_maxima",
        ], [
            [
                lee.METHODS[e.method],
                "observed" if d.opened else "design",
                d.names[d.winner],
                d.q,
                d.z,
                d.c.confidence,
                *asdict(e.tail).values(),
                e.local.hits,
                e.local.p,
                e.factor,
                d.p,
                d.independent,
                d.bonf,
                e.nulls,
            ]
            for e in d.ensembles
        ]
    if key == "maxima":
        return ["method", "Z_low", "Z_high", "count", "fraction"], [
            [lee.METHODS[e.method], lo, hi, int(k), int(k) / e.n]
            for e in d.ensembles
            for lo, hi, k in histogram(e)
        ]
    if key == "tails":
        return [
            "method",
            "Z_threshold",
            "q",
            *TAIL,
            "local_hits",
            "factor",
            "local_asym",
            "iid_asym",
            "bonferroni_asym",
        ], [
            [
                lee.METHODS[e.method],
                z,
                z * z,
                *asdict(t).values(),
                h,
                f,
                p,
                lee.iid(p, d.count) if z else None,
                min(1.0, d.count * p) if z else None,
            ]
            for e in d.ensembles
            for z, (t, h, f) in zip(d.grid, e.curve, strict=True)
            for p in [float(lee.ndtr(-z))]
        ]
    if key == "trials":
        return ["method", "prefix_size", "through", "fixed_threshold_q", *TAIL], [
            [lee.METHODS[e.method], i + 1, d.names[i], d.q, *asdict(t).values()]
            for e in d.ensembles
            for i, t in enumerate(e.prefix)
        ]
    if key == "correlations":
        return ["signal", *d.names], [
            [v, *row] for v, row in zip(d.names, d.corr, strict=True)
        ]
    if key == "basis":
        return ["whitened_index", *d.names], [
            [i + 1, *row] for i, row in enumerate(d.basis)
        ]
    if key == "covariance":
        labels = ["bin_" + str(i + 1) for i, yes in enumerate(d.r.mask) if yes]
        return ["bin", *labels], [
            [v, *row] for v, row in zip(labels, d.cov, strict=True)
        ]
    if key in ("profiled", EXTRA):
        e = next((x for x in d.ensembles if x.method == int(key == "profiled")), None)
        head = ["trial", "q_max", "peak_signal", *["q_" + name for name in d.names]]
        if not e:
            return head, []
        return head, (
            [i + 1, e.maximum[i], d.names[e.index[i]] if e.index[i] >= 0 else "", *row]
            for i, row in enumerate(e.samples[: 1000 if preview else None])
        )
    raise ValueError("Unknown global table.")


def histogram(e):
    import numpy as np

    counts, edges = np.histogram(
        np.sqrt(e.maximum),
        bins=40,
        range=(0, max(4.0, math.ceil(math.sqrt(float(e.maximum.max())) * 2) / 2)),
    )
    return list(zip(edges[:-1], edges[1:], counts, strict=True))


def output(d, key):
    h, rows = data(d, key)
    return table(
        h, ([bio.val(x) if x is not None else "" for x in row] for row in rows)
    )


def summary(d):
    e = d.best
    return {
        "state": lee.ob.STATES[d.r.r.state],
        "count": d.count,
        "reference": d.names[d.winner],
        "threshold": d.q,
        "threshold_Z": d.z,
        "local_asymptotic": d.p,
        "method": lee.METHODS[e.method],
        "local_hits": e.local.hits,
        "factor": e.factor,
        **asdict(e.tail),
    }


def payload(d):
    p = {"study/" + k: v for k, v in previous.payload(d.r).items()}
    p.update({k + ".csv": output(d, k) for k in TABLES})
    p["global.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(d.c),
            "summary": summary(d),
            "sha256": {k: sha(v) for k, v in p.items()},
        }
    )
    require(sum(map(len, p.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return p


def save(path, d):
    write_payload(path, payload(d))


def reopen(path, allow_open=False, progress=lambda i, n: None):
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            if "global.json" not in keys:
                return lee.run(previous.reopen(path, allow_open))
            require(
                len(keys) == len(z.infolist())
                and len(keys) <= 130
                and z.getinfo("global.json").file_size <= 2**20
                and sum(t.file_size for t in z.infolist()) <= MAX_BYTES,
                "Invalid study size.",
            )
            obj = json.loads(z.read("global.json"))
            require(
                obj["schema"] == SCHEMA
                and set(obj) == {"config", "summary", "schema", "sha256"}
                and set(obj["sha256"]) == keys - {"global.json"},
                "Invalid study metadata.",
            )
            inner = io.BytesIO()
            with ZipFile(inner, "w") as part:
                for k, h in obj["sha256"].items():
                    blob = z.read(k)
                    require(sha(blob) == h, "Study integrity check failed.")
                    if k.startswith("study/"):
                        part.writestr(k[6:], blob)
            r = previous.reopen(inner, allow_open)
            c = lee.Config(**obj["config"])
            d = lee.run(r, c, lambda i: progress(i, c.trials * len(r.scan)))
            require(
                keys
                == {
                    "global.json",
                    *("study/" + k for k in previous.payload(r)),
                    *(k + ".csv" for k in TABLES),
                },
                "Unexpected study members.",
            )
            for k in TABLES:
                require(
                    bio.match(z.read(k + ".csv"), output(d, k)),
                    k + " differs after replay.",
                )
            st = obj["summary"]
            e = summary(d)
            require(
                set(st) == set(e)
                and all(
                    math.isclose(st[k], v, abs_tol=1e-9, rel_tol=1e-9)
                    if isinstance(v, float)
                    else st[k] == v
                    for k, v in e.items()
                ),
                "Summary differs after replay.",
            )
            return d
    except (
        BadZipFile,
        IndexError,
        KeyError,
        AttributeError,
        TypeError,
        RecursionError,
        RuntimeError,
        NotImplementedError,
        OverflowError,
    ) as e:
        raise ValueError("Invalid global study.") from e
