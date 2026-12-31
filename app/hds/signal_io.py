# SPDX-License-Identifier: GPL-3.0-only
"""Auditable comparisons with original sample weights and deterministic replay."""

import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import signals as sb
from .constraint_io import encode, sha
from .cutflow_io import clean
from .project import MAX_BYTES, require, write_payload
from .suite_inputs import LIMIT
from .weight_io import table

SCHEMA = "hds.signal-background/1"


def role(r, p):
    return "total" if p is r.bkg else "signal" if p.sample.signal else "background"


def output(r, key):
    head = {
        "flow": ["stage", "selection"],
        "scan": ["point", "threshold"],
        "hist": ["bin", "low", "high"],
    }[key]

    def rows():
        for p in r.all:
            a = getattr(p, key)
            for i, n in enumerate(a.count):
                if key == "hist":
                    x = [
                        i,
                        r.edges[i - 1] if i else "",
                        r.edges[i] if i < len(r.edges) else "",
                    ]
                    eff, err = "", ""
                else:
                    x = [i, r.grid[i] if key == "scan" else r.stages[i]]
                    ef, e = (
                        (p.eff, p.err) if key == "flow" else (p.scan_eff, p.scan_err)
                    )
                    eff, err = clean(ef[i]), clean(e[i])
                vals = ["", "", ""]
                if role(r, p) == "signal":
                    vals = [clean(x) for x in r.results[p.name, key][i]]
                yield [p.name, role(r, p), *x, n, a.y[i], a.mc[i], eff, err, *vals]

    return table(
        [
            "sample",
            "role",
            *head,
            "events",
            "yield",
            "mc",
            "efficiency",
            "efficiency_mc",
            "s_over_b",
            "s_over_sqrt_b",
            "z_asimov",
        ],
        rows(),
    )


def records(r):
    return table(
        ["sample", "event_key", "pb", "yield", "last_stage", "selected", "bin"],
        (
            [
                p.name,
                "id:" + k,
                p.pb[j],
                p.w[j],
                p.depth[j],
                int(p.selected[j]),
                p.bin_id[j] if p.selected[j] else "",
            ]
            for p in r.parts
            for j, k in enumerate(p.sample.src.keys)
        ),
    )


def payload(r):
    data = {key + ".csv": output(r, key) for key in ("flow", "hist", "scan")}
    data["events.csv"] = records(r)
    meta = []
    for i, x in enumerate(r.samples):
        k = f"inputs/{i + 1:02d}." + (
            "lhe.gz"
            if x.src.raw.startswith(b"\x1f\x8b")
            else "lhe"
            if x.src.kind == "lhe"
            else "csv"
        )
        data[k] = x.src.raw
        meta.append(
            {
                "name": x.name,
                "signal": x.signal,
                "file": k,
                "source": x.src.name,
                "mode": x.src.mode,
                "norm": x.norm,
            }
        )
    data["signals.json"] = encode(
        {
            "schema": SCHEMA,
            "samples": meta,
            "config": asdict(r.cfg),
            "summary": r.summary,
            "sha256": {k: sha(v) for k, v in data.items()},
            "model": "Alternative signals. Fixed normalisations in pb, luminosity in inverse fb. Nominal weights only. Independent MC sumw2. Scan after cuts, efficiencies relative to input. Flow includes underflow and overflow. Last visible bin includes upper edge. Known B, counting Asimov (arXiv:1007.1727 eq. 97).",
        }
    )
    require(sum(map(len, data.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return data


def save(path, r):
    write_payload(path, payload(r))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.infolist())
                and "signals.json" in names
                and z.getinfo("signals.json").file_size <= 2 * 1024 * 1024
                and sum(x.file_size for x in z.infolist()) <= MAX_BYTES,
                "Choose a Signal & Background archive.",
            )
            meta = json.loads(z.read("signals.json"))
            items = meta["samples"]
            require(
                meta["schema"] == SCHEMA
                and 2 <= len(items) <= sb.MAX_SAMPLES
                and len(names) == 5 + len(items),
                "Invalid comparison.",
            )
            cfg = meta["config"]
            cfg["cuts"] = tuple(sb.Cut(**x) for x in cfg["cuts"])
            samples = []
            for x in items:
                k = x["file"]
                require(
                    k.startswith("inputs/") and z.getinfo(k).file_size <= LIMIT,
                    "Invalid sample.",
                )
                src = sb.source(x["source"], z.read(k))
                samples.append(sb.Sample(x["name"], x["signal"], src, x["norm"]))
            r = sb.run(samples, sb.Config(**cfg))
            expected = payload(r)
            require(
                names == set(expected)
                and all(z.read(k) == b for k, b in expected.items()),
                "Recomputed analysis differs from the stored outputs.",
            )
            return r
    except (
        KeyError,
        IndexError,
        AttributeError,
        BadZipFile,
        TypeError,
        OverflowError,
        RecursionError,
        RuntimeError,
    ) as exc:
        raise ValueError("Invalid signal study.") from exc
