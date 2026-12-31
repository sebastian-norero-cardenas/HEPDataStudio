# SPDX-License-Identifier: GPL-3.0-only
"""Portable binned fits with independent reconstruction of the rate input."""

import csv
import io
import json
import math
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import binned as bn
from . import reach_io
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.binned-likelihood/1"
TABLES = (
    "bins",
    "contributions",
    "pulls",
    "frontier",
    "covariance",
    "responses",
    "fine",
    "flows",
    "processes",
    "templates",
)
HEADER = ["source", "sample", "field", "cell", "low", "high", "percent"]


def parse_templates(raw, d, c):
    require(len(raw) <= 2**20, "Template CSV exceeds 1 MiB.")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    require(next(reader, []) == HEADER, "Use the exported template header.")
    grid = np.linspace(c.low, c.high, c.cells + 1)
    names = [b.name for b in d.r.backgrounds]
    store = {}
    for row in reader:
        require(len(row) == 7, "Invalid shape response row.")
        name, sample, field, index, lo, hi, value = row
        i = int(index) - 1
        require(
            field == c.field
            and sample in names
            and 0 <= i < c.cells
            and math.isclose(float(lo), grid[i], rel_tol=1e-12, abs_tol=1e-13)
            and math.isclose(float(hi), grid[i + 1], rel_tol=1e-12, abs_tol=1e-13),
            "Response grid or process mismatch.",
        )
        if name not in store:
            require(len(store) < 6, "Use at most six sources.")
            store[name] = [[None] * c.cells for _ in names]
        t = store[name][names.index(sample)]
        require(t[i] is None, "Repeated sample and cell in one source.")
        t[i] = float(value)
    require(store, "No responses found.")
    templates = tuple((k, tuple(tuple(row) for row in t)) for k, t in store.items())
    bn.validate(d, bn.replace(c, templates=templates))
    return templates


def val(x):
    if isinstance(x, (float, np.floating)):
        return format(x, ".12g") if math.isfinite(x) else ""
    return x


def data(r, key):
    n = r.count
    p = r.prof
    a = r.aa
    lo = r.boundaries
    if key == "bins":
        return [
            "bin",
            "low",
            "high",
            "S",
            "B",
            "Asimov",
            "B_fit",
            "pre_error",
            "post_error",
            "MC_error",
        ], [
            [
                i + 1,
                lo[i],
                lo[i + 1],
                r.ss[i],
                r.bb[i],
                r.ss[i] + r.bb[i],
                p.fitted[i],
                math.sqrt(max(0, r.pre[i, i])),
                math.sqrt(max(0, r.post[i, i])),
                r.mc[i],
            ]
            for i in range(n)
        ]
    if key == "contributions":
        return [
            "bin",
            "low",
            "high",
            "q_known",
            "q_poisson",
            "poisson_fraction",
            "residual",
        ], [
            [
                i + 1,
                lo[i],
                lo[i + 1],
                r.terms[i],
                p.terms[i],
                p.terms[i] / sum(p.terms) if sum(p.terms) > 0 else "",
                r.ss[i] + r.bb[i] - p.fitted[i],
            ]
            for i in range(n)
        ]
    if key == "pulls":
        return ["source", "pull", "post_width", "penalty"], [
            [name, p.theta[i], math.sqrt(p.covariance[i, i]), p.theta[i] ** 2]
            for i, name in enumerate(r.names)
        ]
    if key == "frontier":
        return [
            "bins",
            "Z_profile",
            "Z_known",
            "method",
            "evaluated",
            "suggested",
            "interior_cells",
            "interior_edges",
        ], [
            [
                i + 1,
                t.z,
                t.known,
                t.method,
                t.count,
                int(i == r.recommended),
                " ".join(map(str, t.splits)),
                " ".join(val(r.edges[k]) for k in t.splits),
            ]
            for i, t in enumerate(r.candidates)
        ]
    if key == "covariance":
        return ["bin_i", "bin_j", "pre_cov", "post_cov", "pre_corr", "post_corr"], [
            [
                i + 1,
                j + 1,
                r.pre[i, j],
                r.post[i, j],
                *(
                    m[i, j] / math.sqrt(m[i, i] * m[j, j])
                    if m[i, i] > 0 and m[j, j] > 0
                    else ""
                    for m in (r.pre, r.post)
                ),
            ]
            for i in range(n)
            for j in range(n)
        ]
    if key == "responses":
        return ["bin", *r.names], [[i + 1, *row] for i, row in enumerate(a)]
    if key == "fine":
        return ["cell", "low", "high", "S", "B", *r.names], [
            [i + 1, r.edges[i], r.edges[i + 1], r.s[i], r.b[i], *r.a[i]]
            for i in range(r.c.cells)
        ]
    if key == "flows":
        return ["sample", "folded_low", "folded_high"], r.flows
    if key == "processes":
        shift = bn.merge(r.matrix.transpose(1, 0, 2), r.splits) @ p.theta
        y = bn.merge(r.yields[1:].T, r.splits)
        return ["bin", "background", "pre", "shift", "post"], [
            [i + 1, b.name, y[i, j], shift[i, j], y[i, j] + shift[i, j]]
            for i in range(n)
            for j, b in enumerate(r.d.r.backgrounds)
        ]
    if key == "templates":
        t = r.c.templates or (("Custom", [[0] * r.c.cells for _ in r.d.r.backgrounds]),)
        return HEADER, [
            [
                name,
                b.name,
                r.c.field,
                i + 1,
                repr(float(r.edges[i])),
                repr(float(r.edges[i + 1])),
                str(percent),
            ]
            for name, rows in t
            for b, row in zip(r.d.r.backgrounds, rows, strict=True)
            for i, percent in enumerate(row)
        ]
    raise ValueError("Unknown table.")


def output(r, key):
    h, t = data(r, key)
    return table(h, ([val(x) for x in row] for row in t))


def summary(r):
    return {
        "signal": r.d.signal.name,
        "bins": r.count,
        "splits": list(r.splits),
        "known": val(r.known),
        "count": val(r.d.base.fit.z),
        "rates": val(r.rates.z),
        "profiled": val(r.prof.z),
        "penalty": val(r.prof.penalty),
        "poisson": val(math.fsum(r.prof.terms)),
        "negative_component": r.unstable,
    }


def payload(r):
    a = {"rates/" + k: v for k, v in reach_io.payload(r.d).items()}
    a.update({k + ".csv": output(r, k) for k in TABLES})
    a["binned.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(r.c),
            "summary": summary(r),
            "definition": "Asimov, joint Poisson counts with linear Gaussian nuisance shifts. Shared zero-integral shape modes. Fold flows. Fixed rates. No MC constraints or trials correction. Hessian covariance at the null. Templates table is a zero-valued form when none are imported.",
            "sha256": {k: sha(v) for k, v in a.items()},
        }
    )
    require(sum(map(len, a.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return a


def save(path, r):
    write_payload(path, payload(r))


def match(a, b):
    if a == b:
        return True

    def same(u, v):
        if u == v:
            return True
        try:
            return math.isclose(float(u), float(v), rel_tol=5e-10, abs_tol=5e-11)
        except ValueError:
            return False

    rows = lambda x: csv.reader(io.StringIO(x.decode()))
    return all(
        all(same(i, j) for i, j in zip(left, right, strict=True))
        for left, right in zip(rows(a), rows(b), strict=True)
    )


def reopen(path):
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            if "binned.json" not in keys:
                return bn.run(reach_io.reopen(path))
            require(
                len(keys) == len(z.infolist())
                and len(keys) <= 50
                and z.getinfo("binned.json").file_size <= 2**21
                and sum(x.file_size for x in z.infolist()) <= MAX_BYTES,
                "Invalid binned study size.",
            )
            meta = json.loads(z.read("binned.json"))
            require(meta["schema"] == SCHEMA, "Unknown binned model.")
            mem = io.BytesIO()
            with ZipFile(mem, "w") as inner:
                for key in keys:
                    if key.startswith("rates/"):
                        inner.writestr(key[6:], z.read(key))
            d = reach_io.reopen(mem)
            m = meta["config"]
            m["shapes"] = tuple(tuple(t) for t in m["shapes"])
            if m["manual"] is not None:
                m["manual"] = tuple(m["manual"])
            m["templates"] = tuple(
                (k, tuple(tuple(row) for row in t)) for k, t in m["templates"]
            )
            r = bn.run(d, bn.Config(**m))
            expected = payload(r)
            require(
                keys == set(expected) and set(meta["sha256"]) == keys - {"binned.json"},
                "Archive contents differ.",
            )
            for key, h in meta["sha256"].items():
                saved = z.read(key)
                require(
                    sha(saved) == h
                    and (
                        saved == expected[key]
                        if key.startswith("rates/")
                        else match(saved, expected[key])
                    ),
                    "Recomputed binned tables differ.",
                )
            original = meta["summary"]
            actual = summary(r)
            require(
                original.keys() == actual.keys()
                and all(
                    original[k] == v
                    or (
                        k
                        in ("known", "count", "rates", "profiled", "penalty", "poisson")
                        and math.isclose(
                            float(original[k]), float(v), rel_tol=1e-9, abs_tol=1e-10
                        )
                    )
                    for k, v in actual.items()
                ),
                "Recomputed fit differs from stored summary.",
            )
            return r
    except (
        KeyError,
        IndexError,
        AttributeError,
        BadZipFile,
        TypeError,
        OverflowError,
        RecursionError,
        RuntimeError,
        NotImplementedError,
    ) as ex:
        raise ValueError("Invalid binned study.") from ex
