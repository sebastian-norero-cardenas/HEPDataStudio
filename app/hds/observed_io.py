# SPDX-License-Identifier: GPL-3.0-only
"""Strict histogram import and projections safe for blinded publication."""

import csv
import io
import itertools
import json
import math
import re
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import binned_io as bio
from . import limit_io as previous
from . import limits as lm
from . import observed as ob
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.observed/1"
TABLES = ("regions", "limits", "profile", "confidence", "pulls", "audit")
TESTS = [
    "mu",
    "q_A",
    "expected_CLs",
    "expected_CLsb",
    "delta_nll2",
    "q_tilde",
    "observed_CLs",
    "observed_CLsb",
    "CLb",
    "deviance",
]
BANDS = ("minus2", "minus1", "median", "plus1", "plus2", "observed")


def template(d):
    edges = d.base.d.edges
    return table(
        ["low", "high", "count"],
        [[repr(float(a)), repr(float(b)), ""] for a, b in itertools.pairwise(edges)],
    )


def parse(d, blob):
    """Explicit bin identity. Hide malformed raw field values in error messages."""
    require(0 < len(blob) <= 1024**2, "Use a CSV up to 1 MiB.")
    try:
        rows = list(csv.reader(io.StringIO(blob.decode("utf-8-sig")), strict=True))
        heads = rows[0]
        n = len(d.t.b)
        hist = heads == ["low", "high", "count"]
        single = heads == ["count"] and n == 1
        require(
            (hist or single or heads == ["bin", "count"]) and len(rows) == n + 1,
            "Use low,high,count or bin,count with one row per bin. A single counting bin also accepts count.",
        )
        result = {}
        for row in rows[1:]:
            require(len(row) == len(heads), "Inconsistent row width.")
            if hist:
                a, b = map(float, row[:2])
                hits = [
                    i
                    for i in range(n)
                    if math.isclose(a, d.base.d.edges[i], rel_tol=1e-12, abs_tol=1e-12)
                    and math.isclose(
                        b, d.base.d.edges[i + 1], rel_tol=1e-12, abs_tol=1e-12
                    )
                ]
                require(
                    len(hits) == 1, "Histogram edges do not match the applied study."
                )
                i = hits[0]
            else:
                i = 0 if single else int(row[0]) - 1
            require(
                0 <= i < n and i not in result, "Duplicate or invalid bin identifier."
            )
            v = row[-1].strip()
            if v == "" and d.r.roles[i] == "SR" and not d.r.state:
                result[i] = None
            else:
                require(
                    re.fullmatch("[0-9]{1,10}", v) and int(v) <= 10**9,
                    "Counts must be nonnegative integers. Only blinded SR cells may be blank.",
                )
                result[i] = int(v)
        return tuple(result[i] for i in range(n))
    except (csv.Error, IndexError, UnicodeError, ValueError, OverflowError) as e:
        if (
            isinstance(e, ValueError)
            and not isinstance(e, UnicodeError)
            and str(e).startswith(
                (
                    "Counts must",
                    "Use low",
                    "Duplicate or",
                    "Histogram edges",
                    "Inconsistent row",
                )
            )
        ):
            raise
        raise ValueError(
            "Unreadable CSV. Check the UTF-8 encoding, bin identifiers and edges."
        ) from None


def data(d, key):
    r = d.r
    m = d.main
    c = d.c
    if key == "regions":
        return [
            "bin",
            "low",
            "high",
            "role",
            "B",
            "S",
            "count",
            "nominal_residual",
            "control_fit_B",
            "null_fit_B",
            "best_fit",
        ], d.bins
    if key == "limits":
        return [
            "mass_GeV" if c.axis else "L_fb",
            "signal",
            "method",
            "level",
            "input_fb",
            "fit_selection_fb",
            *[unit + "_" + k for unit in ("mu", "input_fb", "fit_fb") for k in BANDS],
            "mu_hat",
            "q0",
            "Z_local",
            "p0_local",
        ], [
            [
                x,
                u.t.name,
                lm.MODES[c.method],
                c.level,
                *u.coeff[1:],
                *[lm.units(y, a) for a in u.coeff for y in [*u.bands, u.upper]],
                u.mu,
                u.q0,
                u.z,
                u.p0,
            ]
            for x, u in d.scan
        ]
    if key in ("profile", "confidence"):
        return TESTS, d.tests
    if key == "pulls":
        return ["source", "CR_only", "null", "best"], [
            [
                name,
                *[
                    p.theta[i] if p is not None else None
                    for p in [d.control, m.null, m.best]
                ],
            ]
            for i, name in enumerate(d.t.names)
        ]
    if key == "audit":
        return ["stage", "UTC", "source", "roles", "analyst", "reason"], [
            [name, stamp, r.source, " ".join(r.roles), a, b]
            for name, stamp, a, b in [
                ("Freeze", r.bound, "", ""),
                ("Unblind", r.opened, r.analyst, r.reason),
            ]
            if stamp
        ]
    raise ValueError("Unknown table.")


def output(d, key):
    h, rows = data(d, key)
    return table(
        h, ([bio.val(x) if x is not None else "" for x in row] for row in rows)
    )


def summary(d):
    m = d.main
    return {
        "state": ob.STATES[d.r.state],
        "signal": d.t.name,
        "expected": m.med,
        "observed": m.upper,
        "mu_hat": m.mu,
        "q0": m.q0,
        "Z_local": m.z,
        "p0_local": m.p0,
        "level": d.c.level,
        "method": lm.MODES[d.c.method],
    }


def payload(d):
    ob.validate(d.base, d.r)
    p = {"expected/" + k: v for k, v in previous.payload(d.base).items()}
    p.update({k + ".csv": output(d, k) for k in TABLES})
    p["observed.json"] = encode(
        {
            "schema": SCHEMA,
            "record": asdict(d.r),
            "summary": summary(d),
            "sha256": {k: sha(v) for k, v in p.items()},
        }
    )
    require(sum(map(len, p.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return p


def save(path, d):
    write_payload(path, payload(d))


def reopen(path, allow_open=False):
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            if "observed.json" not in keys:
                return ob.run(previous.reopen(path))
            require(
                len(keys) == len(z.infolist())
                and len(keys) <= 110
                and z.getinfo("observed.json").file_size <= 2**20
                and sum(t.file_size for t in z.infolist()) <= MAX_BYTES,
                "Invalid observed study size.",
            )
            obj = json.loads(z.read("observed.json"))
            require(
                obj["schema"] == SCHEMA
                and set(obj) == {"record", "summary", "schema", "sha256"}
                and set(obj["sha256"]) == keys - {"observed.json"},
                "Invalid observed archive.",
            )
            raw = obj["record"]
            rec = ob.Record(
                **{**raw, "roles": tuple(raw["roles"]), "values": tuple(raw["values"])}
            )
            require(
                not rec.opened or allow_open,
                "This study contains released SR counts. Confirm viewing open results.",
            )
            inner = io.BytesIO()
            with ZipFile(inner, "w") as part:
                for k, h in obj["sha256"].items():
                    blob = z.read(k)
                    require(sha(blob) == h, "Study integrity check failed.")
                    if k.startswith("expected/"):
                        part.writestr(k[9:], blob)
            b = previous.reopen(inner)
            d = ob.run(b, rec)
            require(
                keys
                == {
                    "observed.json",
                    *("expected/" + k for k in previous.payload(b)),
                    *(k + ".csv" for k in TABLES),
                },
                "Unexpected study members.",
            )
            for k in TABLES:
                require(
                    bio.match(z.read(k + ".csv"), output(d, k)),
                    "Table differs after replay.",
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
        raise ValueError("Invalid observed study.") from e
