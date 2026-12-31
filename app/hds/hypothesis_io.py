# SPDX-License-Identifier: GPL-3.0-only
"""Portable likelihood tests. Blind exports have no observed signal or source digest."""

from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import hypothesis as hyp
from . import workspace as ws
from .constraint_io import encode, sha
from .hypothesis_reference import document
from .hypothesis_toys import exact
from .project import require, write_payload
from .weight_io import table
from .workspace_io import alike, match

SCHEMA = "hds.inference/1"
KEYS = ("limits", "scan", "channels", "reference", "discovery", "toys", "tails")


def summary(d):
    return {
        "state": "released" if d.open else "blind",
        "level": d.c.level,
        "expected": d.limits,
        "observed": d.upper,
        "mu_hat": d.mu,
        "q0": d.q0,
        "z": d.z,
        "p0": d.p0,
        "exact": exact(d),
        "reference": d.audit,
        "toys": d.toys[0] if d.toys else None,
    }


def data(d, k):
    if k == "limits":
        return ["type", "n_sigma", "upper_mu", "level"], [
            ["expected", i, v, d.c.level]
            for i, v in zip(hyp.QUANTILES, d.limits, strict=True)
        ] + ([["observed", None, d.upper, d.c.level]] if d.open else [])
    if k == "scan":
        return [
            "mu",
            "q_asimov",
            "q_observed",
            "clsb",
            "clb",
            "cls_obs",
            "minus2",
            "minus1",
            "median",
            "plus1",
            "plus2",
        ], d.scan
    if k == "channels":
        rows = []
        for r in d.e.regions:
            a = d.e.spans[r["name"]]
            for i, t in enumerate(range(a.start, a.stop), 1):
                rows.append(
                    [
                        r["name"],
                        r["role"],
                        i,
                        d.e.y[t] if d.open or r["role"] == "CR" else None,
                        d.asimov.y[t],
                    ]
                )
        return ["region", "role", "bin", "count", "b_asimov"], rows
    if k == "reference":
        return ["mu", "statistic", "hds", "pyhf", "abs_difference"], d.audit["rows"]
    if k == "discovery":
        return ["mu_hat", "q0", "local_Z", "p0"], [
            [d.mu, d.q0, d.z, d.p0]
        ] if d.open else []
    if k == "toys":
        return ["trial", "q_sb", "q_b"] + (["q0_b"] if d.open else []), (
            [] if not d.toys else ([i, *r] for i, r in enumerate(d.toys[1], 1))
        )
    if k == "tails":
        out = []
        if d.toys:
            t = d.toys[0]
            out.append(
                [
                    "CLs",
                    d.c.probe,
                    d.c.toys,
                    t["signal_tail"],
                    t["background_tail"],
                    t["cls"],
                    t["lower"],
                    t["upper"],
                ]
            )
            if d.open:
                out.append(
                    [
                        "p0",
                        0,
                        d.c.toys,
                        t["discovery_tail"],
                        d.c.toys,
                        t["p0"],
                        *t["p0_band"],
                    ]
                )
        return [
            "statistic",
            "mu",
            "per_hypothesis",
            "numerator",
            "denominator",
            "value",
            "low95",
            "high95",
        ], out
    raise ValueError("Unknown inference table.")


def output(d, k):
    return table(*data(d, k))


def payload(d):
    files = {k + ".csv": output(d, k) for k in KEYS}
    files["model.json"] = encode(d.book)
    files["workspace.json" if d.open else "background_asimov.json"] = encode(
        document(d)
    )
    files["inference.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(d.c),
            "decision": asdict(d.decision) if d.open else None,
            "results": summary(d),
            "sha256": {k: sha(v) for k, v in files.items()},
        }
    )
    return files


def save(path, d):
    write_payload(path, payload(d))


def read_zip(path):
    with ZipFile(path) as z:
        names = set(z.namelist())
        require(
            len(z.infolist()) == len(names)
            and len(names) < 40
            and sum(t.file_size for t in z.infolist()) <= 64 * 1024**2,
            "Unexpected archive size or duplicate members.",
        )
        if "inference.json" not in names:
            rec = ws.parse(z.read("studio.json"))
            raw = z.read("model.json")
            require(
                rec["schema"] == "hds.workspace-builder/1"
                and sha(raw) == rec["sha256"]["model.json"],
                "Invalid workspace model.",
            )
            book = ws.parse(raw)
            ws.validate(book)
            return book
        return {k: z.read(k) for k in names}


def replay(files, step):
    rec = ws.parse(files["inference.json"])
    ws.exact(rec, "schema config decision results sha256")
    require(
        rec["schema"] == SCHEMA
        and set(files) == set(rec["sha256"]) | {"inference.json"}
        and "inference.json" not in rec["sha256"]
        and all(sha(files[k]) == v for k, v in rec["sha256"].items()),
        "Inference project integrity failure.",
    )
    book = ws.parse(files["model.json"])
    ws.validate(book)
    config = hyp.Config(**rec["config"])
    decision = rec["decision"]
    if decision is None:
        require(
            hyp.project(book) == book, "Blind archive contains signal observations."
        )
        d = hyp.blind(book, config, step)
    else:
        ws.exact(decision, "analyst reason utc")
        decision = hyp.decide(
            decision["analyst"], decision["reason"], "UNBLIND", decision["utc"]
        )
        d = hyp.Study(book, config, decision, step)
    regenerated = payload(d)
    require(
        set(files) == set(regenerated) and alike(summary(d), rec["results"], 5.0e-5),
        "Stored results differ from the recalculated study.",
    )
    for k, v in regenerated.items():
        if k == "inference.json":
            continue
        require(
            (v == files[k])
            if k.endswith(".json")
            else match(v, files[k], 5.0e-5 if k == "reference.csv" else 2.0e-6),
            "Recomputed content differs for " + k,
        )
    return d


def source(path):
    require(path.stat().st_size <= 64 * 1024**2, "Input exceeds 64 MiB.")
    try:
        if path.suffix.lower() == ".zip":
            return read_zip(path)
        if path.suffix.lower() == ".csv":
            return ws.ingest(path.read_bytes())[0]
        return ws.from_json(path.read_bytes())
    except (
        BadZipFile,
        AttributeError,
        TypeError,
        KeyError,
        IndexError,
        RecursionError,
        RuntimeError,
    ) as ex:
        raise ValueError("Cannot read this model.") from ex


def load(path, step=lambda i, n: None, confirm=False):
    try:
        item = source(path)
        if "inference.json" not in item:
            return hyp.blind(item, step=step)
        if ws.parse(item["inference.json"])["decision"] is not None:
            require(
                confirm, "This analysis contains released data. Confirm before opening."
            )
        return replay(item, step)
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as ex:
        raise ValueError("Invalid statistical inference project.") from ex
