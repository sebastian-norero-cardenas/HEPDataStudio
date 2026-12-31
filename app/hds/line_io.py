# SPDX-License-Identifier: GPL-3.0-only
"""Portable inputs, deterministic replay, and tables for resonance response studies."""

import itertools
import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import continuum_io as old
from . import line_pairs as lp
from . import lineshape as ls
from .binned_io import match
from .constraint_io import encode, sha
from .project import require, write_payload
from .weight_io import table

TABLES = (
    "spectrum",
    "components",
    "stages",
    "response",
    "models",
    "paired",
    "closure",
    "counts",
    "events",
    "injection",
    "curves",
    "summary",
)
SCHEMA = "hds.response/1"


def run(s, c, pairs=None, step=lambda i, n: None):
    d = ls.Study(s, c, step)
    d.pairs = lp.read(pairs)
    return d


def summary(d):
    f = d.fit
    return {
        "events": d.total,
        "width_scheme": ls.WIDTHS[d.c.scheme],
        "production": ls.PRODUCTION[d.c.production],
        "response": ls.RESPONSES[d.c.response],
        "mass": float(f.p[0]),
        "width": float(f.p[1]),
        "pole_mass": float(d.pole[0]),
        "pole_width": float(d.pole[1]),
        "slope": float(f.p[2]),
        "fraction": float(f.p[3]),
        "deviance": f.d,
        "dof": f.dof,
        "p": f.prob,
        "max_pull": float(max(abs(f.pull))),
        "boundary": f.boundary,
        "review": bool(f.review),
        "outside_feed": float(d.feed.sum()),
        "replicas": d.c.toys,
        "linked_events": len(d.pairs.ids),
        "lhe_sha256": d.pairs.digest,
    }


def data(d, key):
    x = d.src.edges
    f = d.fit
    n = d.src.counts
    e = d.pairs

    def binned(names, *values):
        return ["low_GeV", "high_GeV", *names], list(
            zip(x[:-1], x[1:], *values, strict=True)
        )

    if key == "counts":
        return binned(["count"], n)
    if key == "spectrum":
        return binned(
            ["count", "expectation", "pull", "feed_from_outside"],
            n,
            f.mu,
            f.pull,
            d.feed,
        )
    if key == "curves":
        return ["case", "low_GeV", "high_GeV", "count", "expectation", "pull"], [
            (label, x[i], x[i + 1], n[i], fit.mu[i], fit.pull[i])
            for (label, _), fit in zip(d.models, d.fits, strict=True)
            for i in range(len(n))
        ]
    if key == "components":
        return binned(["Z", "photon", "interference", "total"], *d.pieces, f.mu)
    if key == "stages":
        return binned(["hard", "after_FSR", "observed_model"], *d.flow)
    if key == "response":
        return [
            "target_low",
            "target_high",
            *[f"from_{a}_{b}" for a, b in itertools.pairwise(x)],
        ], [(x[j], x[j + 1], *row) for j, row in enumerate(d.matrix)]
    if key == "models":
        return [
            "case",
            "scheme",
            "production",
            "radiation",
            "detector",
            "mass",
            "width",
            "slope",
            "fraction",
            "pole_mass",
            "pole_width",
            "deviance",
            "dof",
            "p_asym",
            "max_pull",
            "boundary",
            "se_m",
            "se_width",
            "se_slope",
            "se_fraction",
        ], [
            (
                label,
                ls.WIDTHS[c.scheme],
                ls.PRODUCTION[c.production],
                ls.RADIATION[c.radiation],
                ls.RESPONSES[c.response],
                *a.p,
                *ls.fixed_pole(*a.p[:2], c.scheme),
                a.d,
                a.dof,
                a.prob,
                max(abs(a.pull)),
                a.boundary,
                *a.errors,
                *([None] if len(a.errors) == 3 else []),
            )
            for (label, c), a in zip(d.models, d.fits, strict=True)
        ]
    if key == "paired":
        return [
            "branch",
            "transition",
            "LHE",
            "common_masses",
            "pass_A",
            "pass_B",
            "pass_both",
            "lost",
            "gained",
            "median_delta_GeV",
            "mean_delta_GeV",
        ], [e.summary(i, j) for i in range(2) for j in range(3)]
    if key == "events":
        return [
            "branch",
            "LHE_id",
            "hard",
            "bare",
            "reco",
            "pass_hard",
            "pass_bare",
            "pass_reco",
        ], [
            (
                e.labels[j],
                eid,
                *(float(m) if np.isfinite(m) else None for m in e.mass[j, :, i]),
                *map(int, e.passed[j, :, i]),
            )
            for j in range(2)
            for i, eid in enumerate(e.ids)
        ]
    if key == "closure":
        return [
            "trial",
            "mass",
            "width",
            "slope",
            "fraction",
            "truth_mass",
            "truth_width",
            "truth_slope",
            "truth_fraction",
            "sigma_mass",
            "sigma_width",
            "deviance",
            "boundary",
        ], [
            (j + 1, *a.p, *d.test, *a.errors[:2], a.d, a.boundary)
            for j, a in enumerate(d.toys)
        ]
    if key == "injection":
        return ["trial", *[f"bin_{i + 1}" for i in range(len(n))]], [
            (j + 1, *row) for j, row in enumerate(d.draws)
        ]
    if key == "summary":
        a = summary(d)
        return list(a), [list(a.values())]
    raise ValueError("Unknown table.")


def output(d, key):
    return table(*data(d, key))


def payload(d):
    result = {key + ".csv": output(d, key) for key in TABLES}
    result["comparison.csv"] = d.pairs.raw
    result["response.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(d.c),
            "spectrum": asdict(d.src),
            "summary": summary(d),
            "sha256": {k: sha(v) for k, v in result.items()},
        }
    )
    return result


def save(path, d):
    write_payload(path, payload(d))


def reopen(path, step=lambda i, n: None, allow_open=False):
    require(allow_open, "A line-shape study requires open counts.")
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            require(
                len(keys) == len(z.infolist()) <= 18
                and sum(k.file_size for k in z.infolist()) <= 36 * 2**20,
                "Invalid archive size.",
            )
            if "response.json" not in keys:
                require("continuum.json" in keys, "Use an HDS-41 or HDS-42 study.")
                r = old.reopen(path, step, allow_open=True)
                require(
                    not r.blind, "Release the full counts in Background & Signal first."
                )
                return run(r.src, ls.Config(), step=step)
            require(
                keys
                == {"response.json", "comparison.csv", *(k + ".csv" for k in TABLES)},
                "Unexpected study contents.",
            )
            item = json.loads(z.read("response.json"))
            require(
                set(item) == {"schema", "sha256", "spectrum", "config", "summary"}
                and item["schema"] == SCHEMA
                and set(item["sha256"]) == keys - {"response.json"},
                "Invalid response manifest.",
            )
            for k, v in item["sha256"].items():
                require(sha(z.read(k)) == v, "Modified study.")
            obj = item["spectrum"]
            require(
                set(obj) == {"edges", "counts", "source"}
                and set(item["config"]) == set(asdict(ls.Config())),
                "Invalid inputs.",
            )
            s = ls.co.Spectrum(tuple(obj["edges"]), tuple(obj["counts"]), obj["source"])
            d = run(s, ls.Config(**item["config"]), z.read("comparison.csv"), step)
            for k in TABLES:
                require(match(output(d, k), z.read(k + ".csv")), k + " failed replay.")
            keys = sorted(summary(d))
            require(
                set(item["summary"]) == set(keys)
                and match(
                    table(keys, [[item["summary"][k] for k in keys]]),
                    table(keys, [[summary(d)[k] for k in keys]]),
                ),
                "Inconsistent summary.",
            )
            return d
    except (
        BadZipFile,
        RuntimeError,
        AttributeError,
        TypeError,
        IndexError,
        KeyError,
        OverflowError,
        RecursionError,
        NotImplementedError,
    ) as err:
        raise ValueError("Invalid study.") from err
