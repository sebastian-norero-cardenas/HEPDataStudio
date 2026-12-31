# SPDX-License-Identifier: GPL-3.0-only
"""Self-contained HDS-34 study with fully replayed HDS-33 inputs."""

import csv
import io
import json
import math
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import reach as rc
from . import signal_io
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.systematic-sensitivity/1"
TABLES = (
    "projection",
    "scan",
    "impact",
    "correlations",
    "profile",
    "targets",
    "flow",
    "pulls",
    "responses",
)
HEAD = [
    "L_fb",
    "S",
    "B",
    "sigma_S",
    "sigma_B",
    "sigma_B_diag",
    "Z_known",
    "Z_diagonal",
    "Z_profile",
    "Z_limit",
    "B_fit",
    "pull",
    "q_poisson",
    "q_constraint",
    "validity",
]


def val(t):
    if type(t) is float:
        return "" if not math.isfinite(t) else format(t, ".13g")
    return t


def fields(p):
    f = p.fit
    return [
        p.lumi,
        p.s,
        p.b,
        p.ds,
        p.db,
        p.db_diag,
        f.known,
        p.diag,
        f.z,
        "unbounded" if math.isinf(f.ceiling) else f.ceiling,
        f.b0,
        f.pull,
        f.poisson,
        f.pull**2,
        p.reason or "valid",
    ]


def data(d, key):
    if key == "projection":
        return HEAD, [fields(p) for p in d.curve]
    if key == "scan":
        return ["threshold", *HEAD], [
            [float(t), *fields(p)] for t, p in zip(d.r.grid, d.scan, strict=True)
        ]
    if key == "flow":
        return ["selection", *HEAD], [
            [t, *fields(p)] for t, p in zip(d.r.stages, d.flow, strict=True)
        ]
    if key == "impact":
        return [
            "source",
            "sigma_B",
            "variance_share",
            "Z_without",
            "gain_without",
        ], d.impact
    if key == "profile":
        return ["pull", "B_shifted", "q_poisson", "q_constraint", "q_total"], d.profile
    if key == "targets":
        return ["sigma", "known_fb", "profile_fb", "status"], [
            [i, t.known, t.profiled, t.status] for i, t in d.targets.items()
        ]
    if key == "correlations":
        return ["row", "column", "covariance", "correlation"], [
            [a.name, b.name, d.covariance[i][j], d.correlation[i][j]]
            for i, a in enumerate(d.processes)
            for j, b in enumerate(d.processes)
        ]
    if key == "pulls":
        return ["source", "scope", "response", "pull", "shift"], d.pulls
    if key == "responses":
        return [
            "name",
            "role",
            "yield",
            "norm",
            "experimental",
            "theory",
            "luminosity",
        ], [
            [
                p.name,
                "signal" if p is d.signal else "background",
                float(p.flow.y[-1]),
                *row,
            ]
            for p, row in zip(d.processes, d.responses, strict=True)
        ]
    raise ValueError("Unknown table.")


def output(d, key):
    h, rows = data(d, key)
    return table(h, ([val(x) for x in row] for row in rows))


def summary(d):
    return {
        "signal": d.signal.name,
        "base": dict(zip(HEAD, [val(x) for x in fields(d.base)], strict=True)),
        "targets": list(csv.DictReader(io.StringIO(output(d, "targets").decode()))),
    }


def payload(d):
    a = {"input/" + k: v for k, v in signal_io.payload(d.r).items()}
    a.update({k + ".csv": output(d, k) for k in TABLES})
    a["reach.json"] = encode(
        {
            "schema": SCHEMA,
            "model": asdict(d.m),
            "rows": [p.name for p in d.r.parts],
            "summary": summary(d),
            "definition": "One Asimov count. Linear Gaussian rate constraints, fixed fractional uncertainties. Norm, Exp, Theory in percent per sample. Common variance fractions in percent for Exp and Theory. Luminosity fully shared. Diagonal removes ALL off-diagonals. Nominal MC errors excluded. Local median discovery only.",
            "sha256": {k: sha(v) for k, v in a.items()},
        }
    )
    require(sum(map(len, a.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return a


def save(path, d):
    write_payload(path, payload(d))


def reopen(path):
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            if "reach.json" not in keys:
                return rc.run(signal_io.reopen(path))
            require(
                len(keys) == len(z.infolist())
                and len(keys) <= 32
                and z.getinfo("reach.json").file_size <= 2**20
                and sum(x.file_size for x in z.infolist()) <= MAX_BYTES,
                "Invalid study size.",
            )
            meta = json.loads(z.read("reach.json"))
            require(meta["schema"] == SCHEMA, "Unknown model.")
            mem = io.BytesIO()
            with ZipFile(mem, "w") as output_zip:
                for key in keys:
                    if key.startswith("input/"):
                        output_zip.writestr(key[6:], z.read(key))
            r = signal_io.reopen(mem)
            m = meta["model"]
            m["rates"] = tuple(tuple(row) for row in m["rates"])
            d = rc.run(r, rc.Model(**m))
            expected = payload(d)
            require(
                keys == set(expected)
                and all(z.read(k) == v for k, v in expected.items()),
                "Recomputed study differs from the saved results.",
            )
            return d
    except (
        KeyError,
        IndexError,
        AttributeError,
        BadZipFile,
        TypeError,
        OverflowError,
        RecursionError,
        RuntimeError,
        NotImplementedError,
    ) as err:
        raise ValueError("Invalid sensitivity or comparison archive.") from err
