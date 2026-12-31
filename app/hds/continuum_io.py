# SPDX-License-Identifier: GPL-3.0-only
"""Portable discrete-profile fits. Masked studies carry no signal-region counts."""

import csv
import io
import json
from dataclasses import asdict, replace
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import continuum as co
from . import resonance_io as old
from .binned_io import match
from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table

SCHEMA = "hds.continuum/1"
TABLES = (
    "counts",
    "sidebands",
    "models",
    "prediction",
    "spur",
    "replicas",
    "parameters",
    "spectra",
    "profiles",
    "contours",
    "intervals",
    "summary",
)


def read_csv(raw):
    require(len(raw) <= 2**20, "Input exceeds 1 MiB.")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(rows, None) == old.COLUMNS, "Expected low_GeV,high_GeV,count.")
    x = []
    n = []
    for row in rows:
        require(
            len(row) == 3 and len(n) < 240, "Use a single histogram of up to 240 bins."
        )
        a, b, k = row
        if not x:
            x.append(float(a))
        require(float(a) == x[-1], "Fix gaps, overlaps or bin ordering.")
        k = k.strip()
        require(
            not k or (k.isascii() and k.isdecimal()),
            "Use unsigned integer counts or leave the complete signal window blank.",
        )
        x.append(float(b))
        n.append(int(k) if k else None)
    s = co.Spectrum(
        tuple(x), tuple(n), "Masked counts" if None in n else "Imported counts"
    )
    co.rs.validate_edges(s.edges)
    return s


def transfer(s):
    return co.Spectrum(s.edges, s.counts, s.source)


def preset(s):
    x = s.edges
    n = len(s.counts)
    if tuple(x) == tuple(range(66, 117)):
        c = co.dimuon()
    elif tuple(x) == tuple(range(85, 166)):
        c = co.Config()
    else:
        span = x[-1] - x[0]
        c = co.Config(
            left=x[max(2, n // 3)],
            right=x[min(n - 2, 2 * n // 3)],
            narrow=span * 0.02,
            broad=span * 0.1,
            width=span * 0.05,
            resolution=max(span * 0.025, max(np.diff(x)) * 0.3),
        )
    if s.blind:
        ix = [i for i, v in enumerate(s.counts) if v is None]
        c = replace(c, left=x[ix[0]], right=x[ix[-1] + 1])
    if not c.left <= c.start < c.stop <= c.right or tuple(x) not in (
        tuple(range(66, 117)),
        tuple(range(85, 166)),
    ):
        m = (c.left + c.right) / 2
        c = replace(c, start=(c.left + m) / 2, stop=(c.right + m) / 2, mass=m)
    return c


def summary(d):
    a = d.sidefits[d.choice]
    out = {
        "masked": d.blind,
        "selection": co.PENALTIES[d.c.penalty],
        "side_model": d.names[d.choice],
        "side_events": int(d.n[d.side].sum()),
        "side_p": a.stats[3],
        "side_boundary": a.background_boundary,
        "prediction": float(d.est[d.choice]),
        "stat_error": a.error,
        "min_B": float(d.est.min()),
        "max_B": float(d.est.max()),
    }
    if not d.blind:
        f = d.peak
        out.update(
            model=d.names[d.best],
            events=int(d.n.sum()),
            mass=f.mass,
            width=f.width,
            yield_fit=f.count,
            leak_percent=d.leak,
            deviance=f.d,
            dof=f.stats[2],
            p=f.stats[3],
            max_pull=float(abs(f.pull).max()),
            review=bool(d.review),
            boundary=bool(d.boundary),
            background_boundary=f.background_boundary,
            refinements=d.refinements,
        )
    return out


def data(d, key):
    names = d.names
    if key == "summary":
        obj = summary(d)
        return list(obj), [list(obj.values())]
    if key == "counts":
        return old.COLUMNS, list(
            zip(d.src.edges[:-1], d.src.edges[1:], d.src.counts, strict=True)
        )
    if key == "sidebands":
        return [
            "model",
            "k",
            "deviance",
            "AIC",
            "BIC",
            "dof",
            "p_asym",
            "delta_score",
            "window_background",
            "sigma_stat",
            "background_boundary",
        ], [
            (
                names[j],
                d.k[j],
                a.d,
                *a.stats,
                d.sidecost[j] - d.sidecost.min(),
                d.est[j],
                a.error,
                a.background_boundary,
            )
            for j, a in enumerate(d.sidefits)
        ]
    if key == "prediction":
        return [
            "bin",
            "region",
            "observed_side",
            "model",
            "prediction",
            "sigma_stat",
        ], [
            (
                i + 1,
                "side" if flag else "window",
                d.src.counts[i] if flag else None,
                names[j],
                a.bg[i],
                a.band[i],
            )
            for j, a in enumerate(d.sidefits)
            for i, flag in enumerate(d.side)
        ]
    if key == "spur":
        return [
            "generator",
            "fit",
            "signed_events",
            "sigma_Fisher",
            "signed_over_sigma",
        ], [
            (
                g,
                m,
                *d.spur[i, j],
                d.spur[i, j, 0] / d.spur[i, j, 1] if d.spur[i, j, 1] else None,
            )
            for i, g in enumerate(names)
            for j, m in enumerate(names)
        ]
    if key == "replicas":
        return [
            "generator",
            "fit",
            "trial",
            "injected",
            "signed_events",
            "sigma_Fisher",
            "bias",
        ], [
            (names[d.generator], name, i + 1, d.c.inject, y, err, y - d.c.inject)
            for j, name in enumerate(names)
            for i, (y, err) in enumerate(d.replica[j])
        ]
    if key == "parameters":
        phases = [("side", d.sidefits)] + ([] if d.blind else [("full", d.fits)])
        return ["sample", "model", "parameter", "value"], [
            (phase, names[j], i + 1, t)
            for phase, group in phases
            for j, f in enumerate(group)
            for i, t in enumerate(f.p)
        ]
    require(not d.blind, "Masked. Load matching counts to run signal extraction.")
    if key == "models":
        return [
            "model",
            "k",
            "deviance",
            "AIC",
            "BIC",
            "dof",
            "p_asym",
            "delta_score",
            "mass_GeV",
            "width_GeV",
            "events",
            "max_abs_pull",
            "background_boundary",
        ], [
            (
                names[j],
                d.k[j] + 3,
                f.d,
                *f.stats,
                d.cost[j] - d.score,
                f.mass,
                f.width,
                f.count,
                max(abs(f.pull)),
                f.background_boundary,
            )
            for j, f in enumerate(d.fits)
        ]
    if key == "spectra":
        return [
            "model",
            "bin",
            "data",
            "background",
            "signal",
            "fit",
            "pull",
            "sigma_fit",
        ], [
            (
                names[j],
                i + 1,
                n,
                f.bg[i],
                f.mu[i] - f.bg[i],
                f.mu[i],
                f.pull[i],
                f.band[i],
            )
            for j, f in enumerate(d.fits)
            for i, n in enumerate(d.n)
        ]
    if key == "profiles":
        return ["parameter", "x", "delta_envelope", *names], [
            (co.KEYS[i], x, d.envelope[i, j], *(d.raw[:, i, j] + d.pens - d.score))
            for i, axis in enumerate(d.axes)
            for j, x in enumerate(axis)
        ]
    if key == "contours":
        return ["mass_GeV", "width_GeV", "delta_envelope", *names], [
            (x, y, d.surface[i, j], *(d.maps[:, i, j] + d.pens - d.score))
            for i, y in enumerate(d.axes[1])
            for j, x in enumerate(d.axes[0])
        ]
    if key == "intervals":
        return [
            "parameter",
            "CL",
            "segment",
            "low",
            "high",
            "low_grid_limit",
            "high_grid_limit",
        ], [
            (co.KEYS[i], cl, k + 1, *part)
            for i, bands in enumerate(d.intervals)
            for cl, band in zip((0.682689492137, 0.95), bands, strict=True)
            for k, part in enumerate(band)
        ]
    raise ValueError("Unknown table.")


def keys(d):
    return [
        k
        for k in TABLES
        if not d.blind
        or k not in ("models", "spectra", "profiles", "contours", "intervals")
    ]


def output(d, key):
    return table(*data(d, key))


def payload(d):
    blobs = {k + ".csv": output(d, k) for k in keys(d)}
    blobs["continuum.json"] = encode(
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


def reopen(path, progress=lambda i, n: None, allow_open=False):
    try:
        with ZipFile(path) as z:
            allnames = set(z.namelist())
            require(
                len(allnames) == len(z.infolist()) <= 16
                and sum(a.file_size for a in z.infolist()) <= 48 * 2**20,
                "Invalid archive size.",
            )
            if "continuum.json" not in allnames:
                require(
                    "resonance.json" in allnames, "Use a resonance or background study."
                )
                require(allow_open, "Contains open counts.")
                r = old.reopen(path, progress)
                src = transfer(r.src)
                c = preset(src)
                return co.run(
                    src,
                    replace(c, shape=r.c.shape, resolution=r.c.resolution),
                    progress,
                )
            require(z.getinfo("continuum.json").file_size <= 2**20, "Invalid metadata.")
            meta = json.loads(z.read("continuum.json"))
            require(
                meta["schema"] == SCHEMA
                and set(meta) == {"schema", "config", "spectrum", "summary", "sha256"}
                and set(meta["sha256"]) == allnames - {"continuum.json"},
                "Invalid manifest.",
            )
            for k, digest in meta["sha256"].items():
                require(sha(z.read(k)) == digest, "Modified study.")
            o = meta["spectrum"]
            require(set(o) == {"edges", "counts", "source"}, "Invalid spectrum.")
            s = co.Spectrum(tuple(o["edges"]), tuple(o["counts"]), o["source"])
            require(s.blind or allow_open, "Contains open counts.")
            if s.blind:
                require(s.source == "Masked counts", "Invalid masked source.")
            cfg = meta["config"]
            c = co.Config(**{**cfg, "models": tuple(cfg["models"])})
            d = co.run(s, c, progress)
            require(
                allnames == {"continuum.json", *(key + ".csv" for key in keys(d))},
                "Unexpected table.",
            )
            for key in keys(d):
                require(
                    match(output(d, key), z.read(key + ".csv")),
                    key + " differs after replay.",
                )
            require(
                match(
                    table(list(meta["summary"]), [meta["summary"].values()]),
                    table(
                        sorted(summary(d)),
                        [[summary(d)[k] for k in sorted(summary(d))]],
                    ),
                ),
                "Summary differs.",
            )
            return d
    except (
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
        BadZipFile,
        RuntimeError,
        NotImplementedError,
    ) as e:
        raise ValueError("Invalid study.") from e
