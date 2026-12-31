# SPDX-License-Identifier: GPL-3.0-only
"""Self-contained multi-region analyses and numerical tables."""

import csv
import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import joint as j
from .binned_io import match
from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table

KEYS = (
    "yields",
    "bins",
    "transfers",
    "profile",
    "parameters",
    "correlations",
    "predictions",
    "injections",
    "inputs",
)
SCHEMA = "hds.joint-regions/1"


def summary(d):
    return {
        "mu": d.par[0],
        "low": d.low,
        "high": d.high,
        "beta": d.par[1],
        "cost": d.cost,
        "vr_chi2": d.vscore,
        "vr_p": d.vprob,
        "release": d.relax,
        "injection": d.c.inject,
        "trials": len(d.trials),
        "mean": float(d.trials[:, 1].mean()) if len(d.trials) else None,
        "inside": int(sum(d.trials[:, 5])),
        "flags": d.flags,
    }


def data(d, key):
    y = d.src.y
    if key == "inputs":
        return j.HEADER, d.src.rows
    if key == "yields":
        return [
            "region",
            "included",
            "observed",
            "pre",
            "post",
            "background",
            "signal",
            "model_error",
            "cr_only_b",
            "deviance",
        ], (
            [
                name,
                int(i < 2),
                y[i].sum(),
                d.pre[i].sum(),
                d.post[i].sum(),
                d.b[i].sum(),
                d.s[i].sum(),
                d.yield_sd[i],
                d.cr_pred[i].sum(),
                d.dev[i],
            ]
            for i, name in enumerate(j.REGIONS)
        )
    if key == "bins":
        return [
            "region",
            "low_GeV",
            "high_GeV",
            "observed",
            "pre",
            "post",
            "background",
            "signal",
            "model_error",
            "cr_only_b",
            "vr_pull",
        ], (
            [
                name,
                *d.src.edges[k : k + 2],
                y[i, k],
                d.pre[i, k],
                d.post[i, k],
                d.b[i, k],
                d.s[i, k],
                d.sigma[i, k],
                d.cr_pred[i, k],
                d.vpull[k] if i == 2 else None,
            ]
            for i, name in enumerate(j.REGIONS)
            for k in range(d.src.n)
        )
    if key == "transfers":
        return ["low_GeV", "high_GeV", "sr_pre", "sr_post", "vr_pre", "vr_post"], (
            [
                *d.src.edges[k : k + 2],
                *[a[i, k] / a[1, k] for i in (0, 2) for a in (d.model.b, d.b)],
            ]
            for k in range(d.src.n)
        )
    if key == "profile":
        return ["mu", "delta_deviance"], d.scan
    if key == "parameters":
        return ["name", "nominal", "fitted", "local_error"], zip(
            j.LABELS, [1, 1, 0, 0, 0, 0], d.par, d.sd
        )
    if key == "correlations":
        return ["row", "column", "cov", "corr"], (
            [a, b, d.cov[u, v], d.corr[u, v]]
            for u, a in enumerate(j.LABELS)
            for v, b in enumerate(j.LABELS)
        )
    if key == "predictions":
        return ["region", "row_bin", "col_bin", "model_cov", "cr_only_b_cov"], (
            [a, u + 1, v + 1, d.C[i, u, v], d.cr_cov[i, u, v]]
            for i, a in enumerate(j.REGIONS)
            for u in range(d.src.n)
            for v in range(d.src.n)
        )
    if key == "injections":
        return [
            "index",
            "mu_hat",
            "beta_hat",
            "cost",
            "q_injected",
            "inside_q1",
        ], d.trials
    raise ValueError("Unknown table.")


def output(d, key):
    return table(*data(d, key))


def payload(d):
    out = {k + ".csv": output(d, k) for k in KEYS}
    out["joint.json"] = encode(
        {
            "schema": SCHEMA,
            "demo": d.src.demo,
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
            names = {k + ".csv" for k in KEYS}
            require(
                len(z.infolist()) == len(names) + 1
                and set(z.namelist()) == names | {"joint.json"}
                and sum(x.file_size for x in z.infolist()) < 18 * 1024**2
                and z.getinfo("joint.json").file_size < 32000,
                "Invalid region study.",
            )
            h = json.loads(z.read("joint.json"))
            require(
                set(h) == {"schema", "demo", "config", "summary", "sha256"}
                and h["schema"] == SCHEMA
                and set(h["config"]) == set(asdict(j.Config()))
                and set(h["sha256"]) == names,
                "Invalid joint manifest.",
            )
            raw = {k: z.read(k) for k in names}
            require(
                all(sha(v) == h["sha256"][k] for k, v in raw.items()), "Damaged tables."
            )
            src = (
                j.sample(h["demo"])
                if h["demo"] is not None
                else j.read(raw["inputs.csv"])
            )
            study = j.Study(src, j.Config(**h["config"]), step)
            for key in KEYS:
                require(
                    match(raw[key + ".csv"], output(study, key)),
                    f"Inconsistent {key} table.",
                )

            def same(x, y):
                import math

                if isinstance(x, dict):
                    return (
                        isinstance(y, dict)
                        and set(x) == set(y)
                        and all(same(x[k], y[k]) for k in x)
                    )
                if isinstance(x, (list, tuple)):
                    return (
                        isinstance(y, list)
                        and len(x) == len(y)
                        and all(same(i, k) for i, k in zip(x, y))
                    )
                if isinstance(x, float):
                    return type(y) in (int, float) and math.isclose(
                        x, y, rel_tol=1e-8, abs_tol=1e-9
                    )
                return type(x) is type(y) and x == y

            require(same(summary(study), h["summary"]), "Inconsistent joint summary.")
            return study
    except (
        BadZipFile,
        csv.Error,
        RuntimeError,
        TypeError,
        KeyError,
        RecursionError,
        OverflowError,
        AttributeError,
        IndexError,
    ) as e:
        raise ValueError("Invalid joint study.") from e
