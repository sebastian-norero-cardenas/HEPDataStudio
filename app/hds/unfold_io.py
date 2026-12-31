# SPDX-License-Identifier: GPL-3.0-only
"""Numerical exchange for calibration, closure and measured spectra."""

import json
from dataclasses import asdict, replace
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import line_pairs
from . import unfold as u
from . import unfold_inputs as inp
from .binned_io import match
from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table

SCHEMA = "hds.unfold/1"
BASE = ("calibration", "migration", "singular")
EXTRA = ("spectrum", "scan", "covariance", "refold_cov", "replicas")


def keys(d):
    return BASE if d.diagnostic else ("spectrum",) + BASE + EXTRA[1:]


def demo(j):
    return u.Study(
        inp.sample(j),
        u.Config(bins=5, rank=4) if j == 3 else u.Config(rank=20 if j == 2 else 14),
    )


def levels(raw):
    src = inp.Source(3 if sha(raw) == line_pairs.REFERENCE else 5, raw)
    return u.Study(src, u.Config(bins=5, rank=4))


def measured(src, c, raw, step=lambda i, n: None):
    require(not src.linked, "The paired HCS control is too small for this inversion.")
    edges, _, _ = inp.observations(raw)
    n = len(edges) - 1
    return u.Study(
        replace(src, counts=raw),
        replace(
            c, bins=n, low=float(edges[0]), high=float(edges[-1]), rank=min(n, c.rank)
        ),
        step,
    )


def summary(d):
    a = d.cal
    c = d.c
    r = {
        "source": d.src.name,
        "mode": "calibration"
        if d.diagnostic
        else "measurement"
        if d.src.counts
        else "closure",
        "events": a.total,
        "bins": c.bins,
        "generated": int(a.truth.sum()),
        "accepted": int(a.accept.sum()),
        "matched": int(a.cells.sum()),
        "lost": int(a.miss.sum()),
        "feed": int(a.feed.sum()),
        "efficiency": float(a.cells.sum() / a.truth.sum()) if a.truth.sum() else None,
        "rank": d.rank,
        "flags": d.flags,
    }
    if d.lp is not None:
        r.update(
            branch=("QED ON", "QED OFF")[c.branch],
            transition=line_pairs.TRANSITIONS[c.link],
            lhe_sha256=d.lp.digest,
        )
    if not d.diagnostic:
        r.update(
            method=u.METHODS[c.method],
            regularization=c.rank if c.method else c.steps,
            observed=int(d.y.sum()),
            background=float(d.b.sum()),
            unfolded=float(d.x.sum()),
            refolded=float(d.mu.sum()),
            truth=int(d.truth.sum()) if d.truth is not None else None,
            closure=d.closure,
            raw_error=u.distance(d.y, d.truth),
            refold_error=d.refold,
            valid=len(d.draws),
            rejected=d.failed,
            negative_bins=int((d.x < 0).sum()),
            total_sigma=float(np.sqrt(max(d.V.sum(), 0))),
        )
    return r


def data(d, key):
    a = d.cal
    n = d.c.bins
    require(key in keys(d), "Unavailable table.")
    idx = range(n)
    e = d.edges

    def metric(k, t, i):
        return k[i] if t[i] > 0 else None

    if key == "calibration":
        return (
            [
                "bin",
                "low_GeV",
                "high_GeV",
                "truth",
                "accepted",
                "matched",
                "lost",
                "reco",
                "feed",
                "acceptance",
                "conditional_selection",
                "efficiency",
                "purity",
                "stability",
            ],
            (
                (
                    i + 1,
                    e[i],
                    e[i + 1],
                    a.truth[i],
                    a.accept[i],
                    a.truth[i] - a.miss[i],
                    a.miss[i],
                    a.reco[i],
                    a.feed[i],
                    metric(a.acceptance, a.truth, i),
                    metric(a.selection, a.accept, i),
                    metric(a.eff, a.truth, i),
                    metric(a.purity, a.reco, i),
                    metric(a.stability, a.truth, i),
                )
                for i in idx
            ),
        )
    if key == "migration":
        return (
            ["truth_bin", "reco_bin", "events", "probability"],
            (
                (i + 1, j + 1, a.cells[j, i], d.R[j, i] if a.truth[i] else None)
                for i in idx
                for j in idx
            ),
        )
    if key == "singular":
        return (
            ["mode", "singular_value", "supported"],
            ((i + 1, s, int(i < d.rank)) for i, s in enumerate(d.dec[1])),
        )
    if key == "spectrum":
        return (
            [
                "low_GeV",
                "high_GeV",
                "count",
                "background",
                "truth",
                "unfolded",
                "sigma",
                "refolded",
                "sigma_refolded",
                "sigma_data",
                "sigma_mc",
                "alternative",
            ],
            (
                (
                    e[i],
                    e[i + 1],
                    d.y[i],
                    d.b[i],
                    d.truth[i] if d.truth is not None else None,
                    d.x[i],
                    d.sigma[i],
                    d.mu[i],
                    np.sqrt(d.Vfold[i, i]),
                    np.sqrt(d.Vdata[i, i]),
                    np.sqrt(d.Vmc[i, i]),
                    d.alt[i],
                )
                for i in idx
            ),
        )
    if key == "scan":
        return (
            [
                "method",
                "setting",
                "truth_L1",
                "refold_L1",
                "roughness",
                "negative_bins",
                "total",
            ],
            d.path,
        )
    if key == "covariance":
        return (
            ["row", "col", "joint", "data_only", "calibration_only", "correlation"],
            (
                (
                    i + 1,
                    j + 1,
                    d.V[i, j],
                    d.Vdata[i, j],
                    d.Vmc[i, j],
                    d.corr[i, j] if d.sigma[i] * d.sigma[j] else None,
                )
                for i in idx
                for j in idx
            ),
        )
    if key == "refold_cov":
        return (
            ["row", "col", "refold_covariance"],
            ((i + 1, j + 1, d.Vfold[i, j]) for i in idx for j in idx),
        )
    return (
        ["trial"]
        + [f"{t}_{i + 1}" for t in ("data", "mc", "joint", "refold") for i in idx],
        ((i + 1, *v.ravel()) for i, v in enumerate(d.draws)),
    )


def output(d, key):
    return table(*data(d, key))


def payload(d):
    out = {k + ".csv": output(d, k) for k in keys(d)}
    if d.src.raw:
        out["events.csv"] = d.src.raw
    if d.src.counts:
        out["measured.csv"] = d.src.counts
    out["unfold.json"] = encode(
        {
            "schema": SCHEMA,
            "kind": d.src.kind,
            "config": asdict(d.c),
            "summary": summary(d),
            "sha256": {k: sha(v) for k, v in out.items()},
        }
    )
    return out


def save(path, d):
    write_payload(path, payload(d))


def reopen(path, step=lambda i, n: None):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.infolist()) <= 12
                and "unfold.json" in names
                and sum(m.file_size for m in z.infolist()) <= 48 * 2**20
                and z.getinfo("unfold.json").file_size <= 32000,
                "Expected an HDS unfolding ZIP.",
            )
            h = json.loads(z.read("unfold.json"))
            require(
                set(h) == {"schema", "kind", "config", "summary", "sha256"}
                and h["schema"] == SCHEMA
                and set(h["config"]) == set(asdict(u.Config()))
                and set(h["sha256"]) == names - {"unfold.json"},
                "Invalid manifest.",
            )
            for k, v in h["sha256"].items():
                require(sha(z.read(k)) == v, "Changed content.")

            def read(k):
                return z.read(k) if k in names else b""

            src = inp.Source(h["kind"], read("events.csv"), read("measured.csv"))
            d = u.Study(src, u.Config(**h["config"]), step)
            wanted = {k + ".csv" for k in keys(d)} | {"unfold.json"}
            if src.raw:
                wanted.add("events.csv")
            if src.counts:
                wanted.add("measured.csv")
            require(wanted == names, "Unexpected archive contents.")
            for k in keys(d):
                require(
                    match(output(d, k), z.read(k + ".csv")), f"{k} did not reproduce."
                )
            current = summary(d)
            require(
                set(current) == set(h["summary"])
                and match(
                    table(current, [list(current.values())]),
                    table(current, [[h["summary"][k] for k in current]]),
                ),
                "Inconsistent summary.",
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
        raise ValueError("Invalid unfolding study.") from ex
