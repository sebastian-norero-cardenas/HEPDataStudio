# SPDX-License-Identifier: GPL-3.0-only
"""One common family input, one recalculable archive, explicit visible state."""

import csv
import io
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import mass_scan as ms
from . import workspace as ws
from .constraint_io import encode, sha
from .hypothesis import decide
from .hypothesis_reference import document
from .project import require, write_payload
from .weight_io import table
from .workspace_io import alike, match

KEYS = (
    "limits",
    "discovery",
    "maxima",
    "correlations",
    "prefix",
    "reference",
    "channels",
    "trials",
)
HEADER = [
    "mass_GeV",
    "region",
    "role",
    "bin",
    "observed",
    "background",
    "signal",
    "rate",
]
SCHEMA = "hds.mass-scan/1"


def from_csv(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(rows, None) == HEADER, "Expected " + ",".join(HEADER))
    bins = {}
    for row in rows:
        require(len(row) == len(HEADER), "Incomplete scan row.")
        m, name, role, i, n, b, s, rate = row
        mass = ws.number(float(m), 1e-6, 1e8)
        require(
            role in ("SR", "CR") and rate in ("fixed", "free"),
            "Use SR/CR and fixed/free.",
        )
        byname = bins.setdefault(mass, {})
        ch = byname.setdefault(ws.identifier(name), (role, rate, {}))
        k = int(i)
        require(
            1 <= k <= 120 and k not in ch[2] and ch[:2] == (role, rate),
            "Duplicate, inconsistent or invalid bin.",
        )
        ch[2][k] = [ws.number(float(t)) for t in (n, b, s)]
        require(len(bins) <= 41 and len(byname) <= 16, "Too many masses or regions.")
    out = []
    for m, byname in bins.items():
        regions = []
        for name, (role, rate, rr) in byname.items():
            require(
                sorted(rr) == list(range(1, len(rr) + 1)),
                "Use consecutive bins from 1.",
            )
            n, b, s = zip(*(rr[i] for i in sorted(rr)), strict=True)
            mods = [ws.mod("rate", "normfactor")] if rate == "free" else []
            samples = [
                ws.process("Background", b, mods),
                ws.process("Signal", s, [ws.mod("mu", "normfactor")]),
            ]
            regions.append(
                dict(name=name, role=role, observed=list(n), samples=samples)
            )
        out.append((m, ws.project(regions)))
    return ms.canonical(out)


def from_json(raw):
    obj = ws.parse(raw)
    ws.exact(obj, "schema points")
    require(
        obj["schema"] == "hds.mass-family/1" and isinstance(obj["points"], list),
        "Use a mass family with one HistFactory workspace per point.",
    )
    rows = []
    for r in obj["points"]:
        ws.exact(r, "mass_GeV workspace")
        rows.append((r["mass_GeV"], ws.from_json(encode(r["workspace"]))))
    return ms.canonical(rows)


def data(d, k):
    xs = d.x.tolist()
    if k == "limits":
        return [
            "mass_GeV",
            "minus2",
            "minus1",
            "median",
            "plus1",
            "plus2",
            "observed",
            "confidence_pct",
        ], (
            [x, *p.limits, p.upper, d.c.level]
            for x, p in zip(xs, d.points, strict=True)
        )
    if k == "discovery":
        return [
            "mass_GeV",
            "mu_hat",
            "q0",
            "Z_local",
            "p_local_asym",
            "threshold_Z",
            "local_hits",
            "global_hits",
            "trials",
            "p_local_MC",
            "p_global_MC",
            "low95",
            "high95",
            "Z_global",
        ], (
            [
                x,
                p.mu,
                p.q0,
                p.z,
                p.p0,
                p.z if d.open else d.c.target,
                l.hits,
                t.hits,
                t.n,
                l.p,
                t.p,
                t.low,
                t.high,
                t.z,
            ]
            for x, p, l, t in zip(xs, d.points, d.local, d.global_at, strict=True)
        )
    if k == "maxima":
        return ["trial", "max_q0", "max_Z", "exceeds"], (
            [i + 1, v, v**0.5, int(v >= d.threshold - 1e-8)]
            for i, v in enumerate(d.maxima)
        )
    if k == "correlations":
        return ["mass_GeV", *xs], (
            [x, *[None if np.isnan(v) else v for v in a]]
            for x, a in zip(xs, d.corr, strict=True)
        )
    if k == "prefix":
        return ["mass_GeV", "points", "threshold_q0", "hits", "trials", "p_global"], (
            [x, i + 1, d.threshold, d.prefix[i], d.c.toys, d.prefix[i] / d.c.toys]
            for i, x in enumerate(xs)
        )
    if k == "reference":
        return ["mass_GeV", "mu", "statistic", "native", "pyhf", "abs_difference"], (
            [x, *row]
            for x, p in zip(xs, d.points, strict=True)
            for row in p.audit["rows"]
        )
    if k == "channels":

        def channels():
            for x, p in zip(xs, d.points, strict=True):
                u = p.null.copy()
                u[p.e.poi] = 1.0
                s = p.e.eval(u)[0] - p.asimov.y
                for r in p.e.regions:
                    start = p.e.spans[r["name"]].start
                    for i, y in enumerate(r["observed"]):
                        yield [
                            x,
                            r["name"],
                            r["role"],
                            i + 1,
                            y if d.open or r["role"] == "CR" else None,
                            p.asimov.y[start + i],
                            s[start + i],
                        ]

        return [
            "mass_GeV",
            "region",
            "role",
            "bin",
            "count",
            "null",
            "signal_at_unit_strength",
        ], channels()
    require(k == "trials", "Unknown table.")
    return ["trial", *xs], ([i + 1, *a] for i, a in enumerate(d.samples))


def output(d, k):
    return table(*data(d, k))


def payload(d):
    files = {k + ".csv": output(d, k) for k in KEYS}
    files["family.json"] = encode(d.family)
    for i, p in enumerate(d.points):
        files[f"pyhf/{i + 1:02d}.json"] = encode(document(p))
    rec = dict(
        schema=SCHEMA,
        config=asdict(d.c),
        decision=asdict(d.decision) if d.open else None,
        results=d.summary(),
        sha256={k: sha(v) for k, v in files.items()},
    )
    files["mass.json"] = encode(rec)
    require(
        sum(map(len, files.values())) <= 96 * 1024**2,
        "Archive too large. Reduce mass points or trials.",
    )
    return files


def save(path, d):
    write_payload(path, payload(d))


def source(path):
    try:
        require(path.stat().st_size <= 100 * 1024**2, "Input exceeds 100 MiB.")
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return from_csv(path.read_bytes())
        if suffix == ".json":
            return from_json(path.read_bytes())
        require(suffix == ".zip", "Choose a mass CSV, family JSON or scan ZIP.")
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(z.infolist()) == len(names) <= 52
                and sum(i.file_size for i in z.infolist()) <= 96 * 1024**2
                and "mass.json" in names,
                "Not a mass scan archive.",
            )
            return {k: z.read(k) for k in names}
    except (
        BadZipFile,
        TypeError,
        IndexError,
        KeyError,
        AttributeError,
        RuntimeError,
        RecursionError,
    ) as exc:
        raise ValueError("Malformed scan input.") from exc


def reopen(item, step=lambda i, n: None, confirm=False):
    try:
        if isinstance(item, list):
            return ms.blind(item, step=step)
        rec = ws.parse(item["mass.json"])
        ws.exact(rec, "schema config decision results sha256")
        require(
            rec["schema"] == SCHEMA
            and set(item) == set(rec["sha256"]) | {"mass.json"}
            and "mass.json" not in rec["sha256"]
            and all(sha(item[k]) == v for k, v in rec["sha256"].items()),
            "Archive digest mismatch.",
        )
        family = ws.parse(item["family.json"])
        c = ms.Config(**rec["config"])
        a = rec["decision"]
        if a is not None:
            require(confirm, "Confirm opening released counts first.")
            ws.exact(a, "analyst reason utc")
            a = decide(a["analyst"], a["reason"], "UNBLIND", a["utc"])
        d = ms.Study(family, c, a, step)
        rebuilt = payload(d)
        require(
            set(item) == set(rebuilt) and alike(d.summary(), rec["results"], 5e-5),
            "Changed scan results.",
        )
        for k, v in rebuilt.items():
            if k != "mass.json":
                require(
                    match(v, item[k], 5e-5 if k == "reference.csv" else 2e-6)
                    if k.endswith(".csv")
                    else v == item[k],
                    "Recalculation failed for " + k,
                )
        return d
    except (TypeError, IndexError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError("Invalid scan study.") from exc
