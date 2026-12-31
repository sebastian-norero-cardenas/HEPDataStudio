# SPDX-License-Identifier: GPL-3.0-only
"""Portable, replayable studies. The embedded HDS-43 input remains usable on its own."""

import json
from dataclasses import asdict
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import numpy as np

from . import nuisance as nu
from . import systematic as sy
from . import unfold as u
from . import unfold_io as old
from .binned_io import match
from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table

SCHEMA = "hds.nuisance/1"
TABLES = (
    "spectrum",
    "nuisances",
    "control",
    "templates",
    "impacts",
    "effects",
    "parameters",
    "covariance",
    "response",
    "replicas",
)


def keys(d):
    return (
        TABLES
        if d.ctrl.active
        else tuple(k for k in TABLES if k not in ("control", "templates"))
    )


def summary(d):
    a, b = d.ctrl, d.base
    return {
        "source": b.src.name,
        "calibration": (
            "CSV"
            if isinstance(a.aux, bytes)
            else "Prior only"
            if not a.active
            else "Synthetic"
        ),
        "corners": bool(d.c.joint and a.corners is not None),
        "method": u.METHODS[b.c.method],
        "regularization": b.c.rank if b.c.method else b.c.steps,
        "observed": int(b.y.sum()),
        "truth": int(b.truth.sum()) if b.test else None,
        "pre_total": float(b.x.sum()),
        "post_total": float(d.x.sum()),
        "stat": float(d.integrated[0]),
        "systematic": float(d.integrated[1]),
        "total_sd": float(d.integrated[2]),
        "pre_closure": b.closure,
        "post_closure": d.closure,
        "refold": d.refold_error,
        "centroid": sy.center(d.x, d.m),
        "shift_GeV": float(a.z[0] * d.c.scale),
        "sigma_shift_GeV": float(a.sigma[0] * d.c.scale),
        "width_factor": float((1 + d.c.width) ** a.z[1]),
        "rate_factor": float((1 + d.c.rate) ** a.z[2]),
        "tilt_log": float(np.log1p(d.c.tilt) * a.z[3]),
        "deviance_pre": a.before if a.active else None,
        "deviance_post": a.after if a.active else None,
        "penalized": a.cost if a.active else None,
        "control_bins": len(a.y),
        "valid": len(d.draws),
        "failed": d.rejected,
        "flags": d.flags,
    }


def data(d, key):
    require(key in keys(d), "Unknown result.")
    a, b = d.ctrl, d.base
    e = b.edges
    bins = range(len(d.m))
    labels = nu.LABELS
    if key == "spectrum":
        return (
            [
                "low_GeV",
                "high_GeV",
                "observed",
                "truth",
                "pre",
                "post",
                "refolded",
                "pre_background",
                "post_background",
                "stat",
                "systematic",
                "total",
            ],
            (
                (
                    e[i],
                    e[i + 1],
                    b.y[i],
                    b.truth[i] if b.test else None,
                    b.x[i],
                    d.x[i],
                    d.refold[i],
                    b.b[i],
                    d.b[i],
                    np.sqrt(d.stat[i, i]),
                    np.sqrt(d.syst[i, i]),
                    d.sd[i],
                )
                for i in bins
            ),
        )
    if key == "nuisances":
        J = (d.c.scale, d.c.width, d.c.rate, d.c.tilt)
        return (
            [
                "name",
                "parameter_step",
                "prior_mean",
                "prior_sigma",
                "post_mean",
                "post_sigma",
            ],
            ((name, J[j], 0, 1, a.z[j], a.sigma[j]) for j, name in enumerate(labels)),
        )
    if key == "control":
        return (
            ["low_GeV", "high_GeV", "count", "nominal", "post"],
            zip(a.edges[:-1], a.edges[1:], a.y, a.nom, a.post, strict=True),
        )
    if key == "templates":
        return (
            ["name", "low_GeV", "high_GeV", "down", "nominal", "up"],
            (
                (
                    name,
                    a.edges[i],
                    a.edges[i + 1],
                    a.updown[j, 0, i],
                    v,
                    a.updown[j, 1, i],
                )
                for j, name in enumerate(labels)
                for i, v in enumerate(a.nom)
            ),
        )
    if key == "impacts":
        return (
            ["name", "side", "delta_events", "delta_centroid_GeV", *labels],
            (
                (name, side, *d.impacts[j, k], *a.profile[j, k])
                for j, name in enumerate(labels)
                for k, side in enumerate(("down", "up"))
            ),
        )
    if key == "effects":
        return (
            [
                "name",
                "bin",
                "nominal",
                "minus1",
                "plus1",
                "central",
                "profiled_down",
                "profiled_up",
            ],
            (
                (name, i + 1, b.x[i], *d.anchors[j, :, i], d.x[i], *d.profiled[j, :, i])
                for j, name in enumerate(labels)
                for i in bins
            ),
        )
    if key == "parameters":
        cor = u.correlation(a.cov)
        return (
            ["row", "col", "pre_cov", "post_cov", "post_corr"],
            (
                (x, y, a.prior[i, j], a.cov[i, j], cor[i, j])
                for i, x in enumerate(labels)
                for j, y in enumerate(labels)
            ),
        )
    if key == "covariance":
        return (
            ["row", "col", "stat", "systematic", "joint", "correlation"],
            (
                (
                    i + 1,
                    j + 1,
                    d.stat[i, j],
                    d.syst[i, j],
                    d.total[i, j],
                    d.corr[i, j] if d.sd[i] * d.sd[j] else None,
                )
                for i in bins
                for j in bins
            ),
        )
    if key == "response":
        return (
            [
                "truth_bin",
                "reco_bin",
                "matched_pre",
                "matched_post",
                "operator_pre",
                "operator_post",
            ],
            (
                (
                    i + 1,
                    j + 1,
                    b.cal.cells[j, i],
                    d.moved[0][j, i],
                    b.R[j, i],
                    d.R[j, i],
                )
                for i in bins
                for j in bins
            ),
        )
    return (
        ["index", *labels]
        + [f"{k}_{i + 1}" for k in ("stat", "syst", "joint") for i in bins],
        (
            (j + 1, *z, *r.ravel())
            for j, (z, r) in enumerate(zip(d.coordinates, d.draws, strict=True))
        ),
    )


def output(d, k):
    return table(*data(d, k))


def original(d):
    mem = BytesIO()
    with ZipFile(mem, "w", ZIP_DEFLATED) as z:
        for name, content in old.payload(d.base).items():
            z.writestr(name, content)
    return mem.getvalue()


def payload(d):
    out = {k + ".csv": output(d, k) for k in keys(d)}
    out["unfold.zip"] = original(d)
    aux = d.ctrl.aux
    if d.ctrl.active:
        out["auxiliary.csv"] = aux if isinstance(aux, bytes) else d.ctrl.csv()
    out["nuisance.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(d.c),
            "aux": "external" if isinstance(aux, bytes) else aux,
            "summary": summary(d),
            "sha256": {k: sha(x) for k, x in out.items()},
        }
    )
    return out


def save(path, d):
    write_payload(path, payload(d))


def reopen(path, step=lambda i, n: None):
    try:
        with ZipFile(path) as f:
            names = set(f.namelist())
            require(
                len(names) == len(f.infolist()) <= 14
                and sum(t.file_size for t in f.infolist()) <= 80 * 2**20,
                "Invalid archive size.",
            )
            if "nuisance.json" not in names:
                b = old.reopen(path, step)
                return sy.Study(b, nu.Config(), sy.control_for(b), step)
            require(
                f.getinfo("nuisance.json").file_size <= 32000, "Invalid metadata size."
            )
            h = json.loads(f.read("nuisance.json"))
            require(
                set(h) == {"schema", "config", "summary", "aux", "sha256"}
                and h["schema"] == SCHEMA
                and set(h["config"]) == set(asdict(nu.Config()))
                and set(h["sha256"]) == names - {"nuisance.json"},
                "Invalid manifest.",
            )
            for k, v in h["sha256"].items():
                require(sha(f.read(k)) == v, "Changed payload.")
            base = old.reopen(BytesIO(f.read("unfold.zip")), step)
            aux = f.read("auxiliary.csv") if h["aux"] == "external" else h["aux"]
            d = sy.Study(base, nu.Config(**h["config"]), aux, step)
            expected = {"nuisance.json", "unfold.zip", *(k + ".csv" for k in keys(d))}
            if d.ctrl.active:
                expected.add("auxiliary.csv")
                require(
                    isinstance(aux, bytes)
                    or match(d.ctrl.csv(), f.read("auxiliary.csv")),
                    "Synthetic control changed.",
                )
            require(names == expected, "Unexpected contents.")
            for k in keys(d):
                require(
                    match(output(d, k), f.read(k + ".csv")),
                    f"{k} failed numerical replay.",
                )
            sm = summary(d)
            require(
                set(sm) == set(h["summary"])
                and match(
                    table(sm, [sm.values()]), table(sm, [[h["summary"][k] for k in sm]])
                ),
                "Summary changed.",
            )
            return d
    except (
        BadZipFile,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OverflowError,
        RecursionError,
        RuntimeError,
    ) as ex:
        raise ValueError("Invalid systematics study.") from ex
