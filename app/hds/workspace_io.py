# SPDX-License-Identifier: GPL-3.0-only
"""Portable projects preserve holdouts and, when available, the original event ledger."""

import csv
from zipfile import BadZipFile, ZipFile

from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table
from .workspace import from_json, ingest, parse
from .workspace_fit import Study

SCHEMA = "hds.workspace-builder/1"
KEYS = (
    "regions",
    "spectra",
    "processes",
    "parameters",
    "profile",
    "pyhf",
    "correlations",
    "sources",
)


def summary(d):
    return {
        "estimate": d.mu,
        "low": float(d.low),
        "high": float(d.high),
        "left_bound": bool(d.left),
        "right_bound": bool(d.right),
        "deviance": d.cost,
        "events": d.events,
        "fit_bins": d.e.n,
        "vr_bins": len(d.e.y) - d.e.n,
        "total_coordinates": len(d.best),
        "reference": d.audit,
    }


def data(d, k):
    e = d.e
    if k == "regions":
        return ["region", "role", "fit", "observed", "pre", "post", "model_sd"], (
            [
                r["name"],
                r["role"],
                int(r["role"] != "VR"),
                e.y[s].sum(),
                d.pre[s].sum(),
                d.post[s].sum(),
                max(0.0, d.prediction[s, s].sum()) ** 0.5,
            ]
            for r in d.book["regions"]
            for s in [e.spans[r["name"]]]
        )
    if k == "spectra":
        return ["region", "bin", "observed", "pre", "post", "model_sd", "residual"], (
            [
                r,
                i + 1 - s.start,
                e.y[i],
                d.pre[i],
                d.post[i],
                d.band[i],
                e.y[i] - d.post[i],
            ]
            for r, s in e.spans.items()
            for i in range(s.start, s.stop)
        )
    if k == "processes":
        return ["region", "process", "bin", "pre", "post"], (
            [r, k, i + 1, d.before[r, k][i], a]
            for (r, k), arr in d.after.items()
            for i, a in enumerate(arr)
        )
    if k == "parameters":
        return ["name", "type", "initial", "fitted", "sd", "lower", "upper", "free"], (
            [
                n,
                e.types[i],
                e.init[i],
                d.best[i],
                d.sd[i],
                e.lo[i],
                e.hi[i],
                int(i in e.active),
            ]
            for i, n in enumerate(e.names)
        )
    if k == "profile":
        return ["poi", "delta_nll2"], d.scan
    if k == "pyhf":
        return ["poi", "delta_hds", "delta_pyhf"], d.audit["refits"]
    if k == "correlations":
        return ["row", "col", "covariance", "correlation"], (
            [
                x,
                y,
                d.V[i, j],
                d.V[i, j] / d.sd[i] / d.sd[j] if d.sd[i] * d.sd[j] else None,
            ]
            for i, x in enumerate(e.names)
            for j, y in enumerate(e.names)
        )
    if k == "sources":
        return ["region", "sample", "name", "type"], (
            [r["name"], s["name"], m["name"], m["type"]]
            for r in d.book["regions"]
            for s in r["samples"]
            for m in s["modifiers"]
        )
    raise ValueError("Unknown workspace table.")


def output(d, k):
    return table(*data(d, k))


def payload(d):
    files = {k + ".csv": output(d, k) for k in KEYS}
    files["workspace.json"] = encode(d.spec)
    files["model.json"] = encode(d.book)
    if d.raw is not None:
        files["events.csv"] = d.raw
    files["studio.json"] = encode(
        {
            "schema": SCHEMA,
            "summary": summary(d),
            "sha256": {k: sha(v) for k, v in files.items()},
        }
    )
    return files


def save(path, d):
    write_payload(path, payload(d))


def alike(x, y, atol=2e-6):
    if isinstance(x, dict):
        return (
            isinstance(y, dict)
            and set(x) == set(y)
            and all(alike(x[k], y[k], atol) for k in x)
        )
    if isinstance(x, (tuple, list)):
        return (
            isinstance(y, list)
            and len(x) == len(y)
            and all(alike(a, b, atol) for a, b in zip(x, y))
        )
    if type(x) is float:
        return type(y) in (float, int) and abs(x - y) <= atol + 1.0e-7 * abs(x)
    return type(x) == type(y) and x == y


def match(x, y, atol):
    if x == y:
        return True

    def eq(a, b):
        if a == b:
            return True
        try:
            return alike(float(a), float(b), atol)
        except ValueError:
            return False

    def rows(raw):
        return csv.reader(raw.decode().splitlines())

    return all(
        all(eq(a, b) for a, b in zip(r, s, strict=True))
        for r, s in zip(rows(x), rows(y), strict=True)
    )


def reopen(path, step=lambda i, n: None):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            expected = {k + ".csv" for k in KEYS} | {
                "workspace.json",
                "model.json",
                "studio.json",
            }
            require(
                names in (expected, expected | {"events.csv"})
                and len(names) == len(z.infolist())
                and sum(i.file_size for i in z.infolist()) <= 64 * 1024**2,
                "Unexpected workspace archive.",
            )
            h = parse(z.read("studio.json"))
            require(
                isinstance(h, dict)
                and set(h) == {"schema", "summary", "sha256"}
                and h["schema"] == SCHEMA
                and set(h["sha256"]) == names - {"studio.json"},
                "Invalid summary.",
            )
            blobs = {k: z.read(k) for k in h["sha256"]}
            require(
                all(sha(v) == h["sha256"][k] for k, v in blobs.items()),
                "Changed workspace member.",
            )
            d = Study(parse(blobs["model.json"]), blobs.get("events.csv"), step)
            require(
                d.spec == parse(blobs["workspace.json"]), "Changed exported likelihood."
            )
            for k in KEYS:
                require(
                    match(
                        output(d, k),
                        blobs[k + ".csv"],
                        0.0002 if k == "pyhf" else 2.0e-6,
                    ),
                    "Inconsistent " + k,
                )
            check = summary(d)
            require(
                alike(check["reference"], h["summary"]["reference"], 0.0005)
                and alike(
                    {**check, "reference": None}, {**h["summary"], "reference": None}
                ),
                "Changed summary.",
            )
            return d
    except (
        BadZipFile,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as ex:
        raise ValueError("Invalid HDS-1.0.0 study.") from ex


def load(path, step=lambda i, n: None):
    if path.suffix.lower() == ".zip":
        return reopen(path, step)
    require(path.stat().st_size <= 32 * 1024**2, "Input exceeds 32 MiB.")
    raw = path.read_bytes()
    if path.suffix.lower() == ".csv":
        return Study(ingest(raw)[0], raw, step)
    return Study(from_json(raw), None, step)
