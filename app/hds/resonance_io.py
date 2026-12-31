# SPDX-License-Identifier: GPL-3.0-only
"""Unweighted spectra and replayable model studies with sufficient inputs."""

import csv
import io
import json
import math
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np
from scipy.special import log_ndtr, ndtr

from . import resonance as rs
from .binned_io import match
from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table

SCHEMA = "hds.resonance/1"
TABLES = (
    "spectrum",
    "scan",
    "grid",
    "maxima",
    "recovery",
    "counts",
    "summary",
    "templates",
)
COLUMNS = ["low_GeV", "high_GeV", "count"]


def read_csv(raw):
    require(len(raw) <= 2**20, "Use at most 240 bins in a single CSV.")
    try:
        rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        require(
            next(rows, None) == COLUMNS,
            "Expected low_GeV,high_GeV,count. Export Counts for an example.",
        )
        x = []
        n = []
        for line, row in enumerate(rows, 2):
            require(len(row) == 3 and line <= 241, f"Invalid row {line}.")
            a, b, k = row
            require(
                k.strip().isascii() and k.strip().isdecimal(),
                f"Row {line} requires an unsigned integer count.",
            )
            if not x:
                x.append(float(a))
            require(float(a) == x[-1], f"Gap, overlap or unsorted bin at row {line}.")
            x.append(float(b))
            n.append(int(k))
        s = rs.Spectrum(tuple(x), tuple(n), "Imported spectrum")
        rs.check(s)
        return s
    except (UnicodeError, csv.Error, OverflowError) as e:
        raise ValueError("Invalid spectrum. Use UTF-8 CSV with three columns.") from e


def summary(d):
    g = d.src.truth
    return {
        "signal": rs.SIGNALS[d.c.shape],
        "background": rs.BACKGROUNDS[d.c.continuum],
        "bins": len(d.n),
        "events": d.total,
        "tests": len(d.labels),
        "mass_GeV": d.labels[d.best][0] if d.z else None,
        "width_GeV": d.labels[d.best][1] if d.z else None,
        "signal_events": float(d.yields[d.best]),
        "null_tilt": d.null_tilt,
        "q0": float(d.q[d.best]),
        "local_Z": d.z,
        "local_p_asym": d.p if d.p else None,
        "log10_p_local": float(log_ndtr(-d.z) / math.log(10)),
        "review_residuals": bool(max(abs(d.fit[4])) > 4),
        "local_hits": d.local.hits,
        "global_hits": d.tail.hits,
        "trials": d.tail.n,
        "global_p": d.tail.p,
        "p_low95": d.tail.low,
        "p_high95": d.tail.high,
        "global_Z": d.tail.z,
        "Z_low95": d.tail.zlow,
        "Z_high95": d.tail.zhigh,
        "max_abs_pull": float(np.max(abs(d.fit[4]))),
        "injected": g.signal if g else None,
        "recovery_runs": len(d.recovery),
    }


def data(d, key):
    if key == "counts":
        return COLUMNS, zip(
            d.src.edges[:-1], d.src.edges[1:], d.src.counts, strict=True
        )
    if key == "spectrum":
        return [
            *COLUMNS,
            "null",
            "background",
            "signal",
            "fit",
            "residual",
            "deviance_pull",
            "conditional_sigma",
        ], zip(d.edges[:-1], d.edges[1:], d.n, d.null, *d.fit, strict=True)
    if key == "scan":
        return [
            "mass_GeV",
            "width_GeV",
            "signal_events",
            "background_events",
            "tilt_numerator",
            "q0",
            "local_Z",
            "local_p_asym",
        ], [
            (*d.labels[i], y, d.total - y, t, q, math.sqrt(q), ndtr(-math.sqrt(q)))
            for i, (y, t, q) in enumerate(zip(d.yields, d.tilts, d.q, strict=True))
        ]
    if key == "grid":
        return [
            "step_GeV",
            "tests",
            "best_mass",
            "best_width",
            "peak_q0",
            "global_hits",
            "trials",
            "p",
            "p_low95",
            "p_high95",
            "Z",
            "Z_low95",
            "Z_high95",
            "fixed_q",
            "fixed_hits",
            "fixed_p",
        ], [
            (
                step,
                k,
                *(d.labels[i] if d.q[i] > 0 else (None, None)),
                d.q[i],
                t.hits,
                t.n,
                t.p,
                t.low,
                t.high,
                t.z,
                t.zlow,
                t.zhigh,
                d.q[d.best],
                f.hits,
                f.p,
            )
            for step, k, i, t, f in d.levels
        ]
    if key == "maxima":
        return [
            "trial",
            *["q_max_" + str(i) for i in range(len(d.levels))],
            "q_at_reference",
            "peak_mass",
            "peak_width",
        ], (
            (
                i + 1,
                *(v[i] for v in d.maxima),
                d.reference_samples[i],
                *(d.labels[k] if d.maxima[-1][i] > 1e-9 else (None, None)),
            )
            for i, k in enumerate(d.index)
        )
    if key == "recovery":
        return [
            "trial",
            "mass_GeV",
            "width_GeV",
            "signal_fit",
            "Z_local",
            "injected_mass",
            "injected_width",
            "signal_mean",
            "yield_error",
        ], [
            (
                j + 1,
                *(d.labels[k] if k >= 0 else (None, None)),
                y,
                z,
                d.src.truth.mass,
                d.src.truth.width,
                d.src.truth.signal,
                y - d.src.truth.signal,
            )
            for j, (k, y, z) in enumerate(d.recovery)
        ]
    if key == "summary":
        obj = summary(d)
        return list(obj), [list(obj.values())]
    if key == "templates":
        return [
            "bin",
            "background_fraction",
            "tilt_shape",
            *["signal_" + str(i + 1) for i in range(len(d.s))],
        ], ((i + 1, b, d.r[i], *d.s[:, i]) for i, b in enumerate(d.b))
    raise ValueError("Unknown table.")


def output(d, key):
    head, rows = data(d, key)
    return table(head, rows)


def payload(d):
    blobs = {key + ".csv": output(d, key) for key in TABLES}
    blobs["resonance.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(d.c),
            "spectrum": asdict(d.src),
            "summary": summary(d),
            "sha256": {k: sha(v) for k, v in blobs.items()},
        }
    )
    return blobs


def save(path, d):
    write_payload(path, payload(d))


def config(o):
    return rs.Config(**{**o, "widths": tuple(o["widths"])})


def reopen(path, progress=lambda i, n: None):
    try:
        with ZipFile(path) as z:
            files = {key + ".csv" for key in TABLES}
            require(
                len(z.infolist()) == len(files) + 1
                and set(z.namelist()) == files | {"resonance.json"}
                and sum(f.file_size for f in z.infolist()) <= 40 * 2**20
                and z.getinfo("resonance.json").file_size <= 2**20,
                "Invalid resonance study.",
            )
            meta = json.loads(z.read("resonance.json"))
            require(
                set(meta) == {"config", "schema", "spectrum", "summary", "sha256"}
                and meta["schema"] == SCHEMA
                and set(meta["sha256"]) == files,
                "Invalid metadata.",
            )
            for k in files:
                require(sha(z.read(k)) == meta["sha256"][k], "Modified study file.")
            c = config(meta["config"])
            o = meta["spectrum"]
            inj = rs.Injection(**o["truth"]) if o["truth"] is not None else None
            gen = config(o["generator"]) if o["generator"] is not None else None
            s = rs.Spectrum(
                tuple(o["edges"]), tuple(o["counts"]), o["source"], inj, gen
            )
            d = rs.run(
                s, c, lambda i: progress(i, c.trials + (c.recover if inj else 0))
            )
            for k in TABLES:
                require(
                    match(z.read(k + ".csv"), output(d, k)),
                    k + " does not match the new fit.",
                )
            obj = summary(d)
            require(
                set(meta["summary"]) == set(obj)
                and all(
                    math.isclose(v, meta["summary"][k], rel_tol=1.0e-9, abs_tol=1.0e-9)
                    if type(v) is float
                    else v == meta["summary"][k]
                    for k, v in obj.items()
                ),
                "Summary differs after replay.",
            )
            return d
    except (
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
        BadZipFile,
        RuntimeError,
        NotImplementedError,
    ) as e:
        raise ValueError("Malformed resonance study.") from e
