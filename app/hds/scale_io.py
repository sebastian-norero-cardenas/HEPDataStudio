# SPDX-License-Identifier: GPL-3.0-only
"""Portable scale studies with original input and full replay."""

import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .scale_inputs import LIMIT, MODES, csv_export, parse
from .scales import GRID, Settings
from .weight_io import Source, table
from .weighted import Recipe

FORMAT = "hds.scales/1"


def bins(r):
    def rows():
        for i in range(len(r.n)):
            x = r.row(i)
            yield [
                i,
                r.edges[i - 1] if i else "",
                r.edges[i] if i < len(r.edges) else "",
                r.n[i],
                x["nominal"],
                r.q[0, i],
                x["stat"],
                x["lower"],
                x["upper"],
                "|".join(x["lower_ids"]),
                "|".join(x["upper_ids"]),
                *r.y[1:, i],
            ]

    return table(
        [
            "slot",
            "low",
            "high",
            "N",
            "nominal",
            "sumw2",
            "stat",
            "scale_low",
            "scale_high",
            "low_ids",
            "high_ids",
            *["id_" + k for k in r.ids[1:]],
        ],
        rows(),
    )


def variations(r):
    return table(
        ["weight_id", "muR", "muF", "sumw", "sumw2", "ratio"],
        (
            [
                k,
                *r.grid[j],
                r.tot[j],
                r.qtot[j],
                float(r.tot[j]) / float(r.tot[0]) if r.tot[0] else "",
            ]
            for j, k in enumerate(r.ids)
        ),
    )


def paired(r, index):
    require(0 < index < len(r.ids), "Choose one alternative.")
    s, c = r.s, r.cfg
    raw = csv_export(s)
    source = Source.csv("Scale weights.csv", raw)
    nom = next(k for k, v in MODES.items() if v == s.mode)
    alt = next(k for k in source.columns if k.startswith(f"w:{r.ids[index]}:"))
    cfg = Recipe(
        "event",
        c.observable,
        "",
        nom,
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
    files = {
        "input.lhe" if s.kind == "lhe" else "input.csv": s.raw,
        "bins.csv": bins(r),
        "variations.csv": variations(r),
        "weights.csv": csv_export(s),
    }
    if s.kind == "lhe" and s.raw.startswith(b"\x1f\x8b"):
        files["input.lhe.gz"] = files.pop("input.lhe")
    meta = {
        "schema": FORMAT,
        "name": s.name,
        "origin": s.origin,
        "mode": s.mode,
        "unit": r.unit,
        "config": asdict(r.cfg),
        "rows": len(s.keys),
        "summary": r.summary,
        "points": [
            {"id": s.ids[k], "muR": k[0], "muF": k[1], "active": k in r.grid}
            for k in GRID
            if k in s.ids
        ],
        "statistical": "Poisson sumw2 at fixed normalisation. Total includes both flow bins.",
        "scale": "Envelope of complete predictions including nominal. Not a confidence interval.",
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    files["scales.json"] = encode(meta)
    require(sum(map(len, files.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return files


def save(path, r):
    write_payload(path, payload(r))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            origins = names & {"input.csv", "input.lhe", "input.lhe.gz"}
            require(
                len(z.namelist()) == len(names) == 5
                and len(origins) == 1
                and "scales.json" in names
                and z.getinfo("scales.json").file_size <= 65536
                and sum(f.file_size for f in z.infolist()) <= MAX_BYTES,
                "Choose a scale study ZIP.",
            )
            origin = origins.pop()
            require(z.getinfo(origin).file_size <= LIMIT)
            meta = json.loads(z.read("scales.json"))
            require(
                meta["schema"] == FORMAT
                and isinstance(meta["name"], str)
                and meta["name"].isprintable()
            )
            s = parse(meta["name"], z.read(origin))
            r = s.run(Settings(**meta["config"]))
            expected = payload(r)
            require(
                set(expected) == names
                and all(z.read(k) == v for k, v in expected.items()),
                "Replay mismatch. The saved data or predictions changed.",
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
        raise ValueError("Invalid scale study ZIP.") from e
