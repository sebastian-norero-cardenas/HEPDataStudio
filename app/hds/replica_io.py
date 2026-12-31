# SPDX-License-Identifier: GPL-3.0-only
"""Self-contained replica ensembles and results. Replay from the original inputs."""

import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import replica_inputs as inputs
from . import scale_io
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .scales import Settings
from .suite_inputs import LIMIT
from .weight_io import Source, table
from .weighted import Recipe

FORMAT = "hds.replicas/1"


def bins(r):
    def rows():
        for i in range(len(r.n)):
            row = r.row(i)
            yield [
                i,
                r.edges[i - 1] if i else "",
                r.edges[i] if i < len(r.edges) else "",
                *row.values(),
                r.scales.lo[i] if r.scales else "",
                r.scales.hi[i] if r.scales else "",
            ]

    return table(
        [
            "slot",
            "low_inclusive",
            "high_exclusive",
            *r.row(-1),
            "scale_min",
            "scale_max",
        ],
        rows(),
    )


def members(r):
    return table(
        [
            "member",
            "generator_id",
            "pdf_id",
            "total",
            *[f"slot_{j}" for j in range(len(r.n))],
        ],
        (
            [
                i,
                label,
                r.s.pdf + i if r.s.pdf is not None else "",
                r.y[i, -1],
                *r.y[i, :-1],
            ]
            for i, label in enumerate(r.s.ids)
        ),
    )


def matrices(r):
    n = len(r.n)
    return table(
        ["slot_i", "slot_j", "covariance", "correlation"],
        (
            [i, j, r.cov[i, j], r.corr[i, j] if r.sd[i] and r.sd[j] else ""]
            for i in range(n)
            for j in range(n)
        ),
    )


def paired(r, index):
    require(1 <= index <= r.members, "Choose one replica.")
    s, c = r.s, r.cfg
    base = next(k for k, v in inputs.si.MODES.items() if v == s.mode)
    alt = "member:" + str(index) + ":" + s.ids[index]
    require(alt not in s.fields, "This field name is reserved.")
    raw = table(
        ["event", *s.fields, base, alt],
        zip(s.keys, *s.fields.values(), s.weights[0], s.weights[index], strict=True),
    )
    source = Source.csv("PDF replica.csv", raw)
    cfg = Recipe(
        "event",
        c.observable,
        "",
        base,
        alt,
        c.cut,
        c.threshold,
        c.threshold,
        c.low,
        c.high,
        c.bins,
        s.mode,
        c.generated,
    )
    return source, source.run(cfg)


def payload(r):
    s = r.s
    path = (
        ("input.lhe.gz" if s.raw.startswith(b"\x1f\x8b") else "input.lhe")
        if s.kind == "lhe"
        else "input.csv"
    )
    files = {
        path: s.raw,
        "bins.csv": bins(r),
        "members.csv": members(r),
        "matrices.csv": matrices(r),
    }
    if r.scales:
        files["scales.csv"] = scale_io.variations(r.scales)
    meta = {
        "schema": FORMAT,
        "name": s.name,
        "origin": s.origin,
        "group": s.group,
        "mode": s.mode,
        "unit": r.unit,
        "config": asdict(r.cfg),
        "rows": len(s.keys),
        "summary": r.summary,
        "model": "Equal replica weights, excluding member 0. Sample covariance N-1. Linear p16, p50, p84. Fixed normalisation, central MC sumw2. Totals include both flow bins.",
        "slots": "0 below, last above or equal to high. Blank correlation for zero dispersion.",
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    files["replicas.json"] = encode(meta)
    require(
        sum(map(len, files.values())) <= MAX_BYTES, "Replica study exceeds 256 MiB."
    )
    return files


def save(path, r):
    write_payload(path, payload(r))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.namelist())
                and sum(x.file_size for x in z.infolist()) <= MAX_BYTES,
                "Invalid study size or duplicate file.",
            )
            if "scales.json" in names and "replicas.json" not in names:
                sc = scale_io.reopen(path)
                require(
                    sc.s.kind == "lhe",
                    "This scale study has no original LHE with replicas.",
                )
                return inputs.parse(sc.s.name, sc.s.raw).run(sc.cfg)
            keys = names & {"input.lhe", "input.lhe.gz", "input.csv"}
            require(
                len(names) in (5, 6)
                and len(keys) == 1
                and "replicas.json" in names
                and z.getinfo("replicas.json").file_size <= 65536,
                "Choose a PDF replica ZIP or a scale study with an LHE.",
            )
            src = keys.pop()
            require(z.getinfo(src).file_size <= LIMIT)
            meta = json.loads(z.read("replicas.json"))
            require(meta["schema"] == FORMAT and isinstance(meta["name"], str))
            r = inputs.parse(meta["name"], z.read(src)).run(Settings(**meta["config"]))
            expected = payload(r)
            require(
                set(expected) == names
                and all(z.read(k) == v for k, v in expected.items()),
                "Recalculated PDF predictions differ from the archived study.",
            )
            return r
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        RuntimeError,
        BadZipFile,
        RecursionError,
        OverflowError,
    ) as e:
        raise ValueError("Invalid replica study ZIP.") from e
