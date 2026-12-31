# SPDX-License-Identifier: GPL-3.0-only
"""Portable MC studies. Rebuild event inputs, fits, search and toy streams on read."""

import io
import json
import math
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import binned_io as bio
from . import mc_stats as mc
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.mc-statistics/1"
TABLES = (
    "projection",
    "bins",
    "methods",
    "frontier",
    "calibration",
    "strata",
    "responses",
    "pulls",
    "toys",
    "signal",
)


def data(d, key, cal=None):
    cal = cal or d.toys
    p = d.p
    if key == "projection":
        return [
            "MC_factor",
            "Z_process",
            "Z_lite",
            "Z_gauss",
            "Z_infinite",
            "retained_percent",
        ], [
            [
                f,
                *[u.z for u in t],
                d.base.z,
                100 * t[0].z / d.base.z if d.base.z else "",
            ]
            for f, t in zip(d.grid, d.scan, strict=True)
        ]
    if key == "bins":
        return [
            "bin",
            "low",
            "high",
            "S",
            "B",
            "raw_B",
            "sumw2_B",
            "N_eff_base",
            "N_eff",
            "relative_MC_pct",
            "below_floor",
            "B_fit",
            "MC_shift",
            "q_Poisson",
            "q_MC",
        ], [
            [
                i + 1,
                d.edges[i],
                d.edges[i + 1],
                d.s[i],
                d.b[i],
                int(sum(d.raw[i])),
                d.var[i],
                d.neff[i],
                d.neff[i] * d.c.factor,
                100 / math.sqrt(d.neff[i] * d.c.factor),
                int(d.below[i]),
                p.fitted[i],
                p.shift[i],
                p.poisson[i],
                p.aux[i],
            ]
            for i in range(d.count)
        ]
    if key == "methods":
        return ["method", "Z", "q_data", "q_systematic", "q_MC", "steps"], [
            [
                "Fixed templates",
                d.base.z,
                sum(d.base.terms),
                d.base.penalty,
                0,
                d.base.steps,
            ]
        ] + [
            [name, t.z, sum(t.poisson), t.penalty, sum(t.aux), t.steps]
            for name, t in zip(mc.METHODS, d.fits, strict=True)
        ]
    if key == "frontier":
        return [
            "bins",
            "Z_process",
            "Z_fixed",
            "Z_known",
            "method",
            "evaluated",
            "suggested",
            "splits",
            "edges",
        ], [
            [
                len(t.splits) + 1,
                t.z,
                d.front_ref[i],
                t.known,
                t.method,
                t.count,
                int(i == d.recommended),
                " ".join(map(str, t.splits)),
                " ".join(bio.val(d.r.edges[j]) for j in t.splits),
            ]
            for i, t in enumerate(d.candidates)
        ]
    if key == "calibration":
        return [
            "strict_Z_threshold",
            "hits_H0",
            "p_empirical",
            "Wilson95_low",
            "Wilson95_high",
            "asymptotic_H0",
            "power_H1",
        ], cal.tails if cal else []
    if key == "strata":
        out = []
        for i in range(d.count):
            for j, (name, sign) in enumerate(d.labels):
                y = d.yy[i, j]
                v = d.vv[i, j]
                out.append(
                    [
                        i + 1,
                        name,
                        sign,
                        int(d.raw[i, j]),
                        y,
                        v,
                        y * y / v * d.c.factor if v else 0.0,
                        v / y / d.c.factor if y else 0.0,
                        p.scale[i, j],
                        y * p.scale[i, j],
                    ]
                )
        return [
            "bin",
            "process",
            "sign",
            "raw",
            "yield",
            "sumw2",
            "N_eff",
            "w_eff",
            "gamma",
            "MC_adjusted",
        ], out
    if key == "signal":
        return ["bin", "signal", "S", "sumw2_S", "N_eff_signal_base"], [
            [i + 1, d.r.d.signal.name, d.s[i], d.sig2[i], d.s_eff[i]]
            for i in range(d.count)
        ]
    if key == "responses":
        return ["bin", *d.r.names], [[i + 1, *v] for i, v in enumerate(d.a)]
    if key == "pulls":
        return ["source", "fixed", "process", "lite", "gauss"], [
            [name, d.base.theta[i], *[f.theta[i] for f in d.fits]]
            for i, name in enumerate(d.r.names)
        ]
    if key == "toys":
        return ["index", "Z_H0", "Z_H1"], [
            [i + 1, x, y]
            for i, (x, y) in enumerate(zip(cal.null, cal.alt, strict=True))
        ] if cal else []
    raise ValueError("Unknown MC table.")


def output(d, key, cal=None):
    header, values = data(d, key, cal)
    return table(header, ([bio.val(v) for v in row] for row in values))


def summary(d):
    return {
        "signal": d.r.d.signal.name,
        "bins": d.count,
        "splits": list(d.splits),
        "suggested": list(d.rec),
        "fixed": d.base.z,
        "process": d.p.z,
        "lite": d.fits[1].z,
        "gaussian": d.fits[2].z,
        "budget": d.needed,
        "weighted": d.weighted,
        "signed": d.signed,
        "below": int(sum(d.below)),
        "toy_asimov": d.toys.expected if d.toys else None,
        "toy_median": float(np.median(d.toys.alt)) if d.toys else None,
    }


def payload(d):
    files = {"study/" + k: v for k, v in bio.payload(d.r).items()}
    files.update({key + ".csv": output(d, key) for key in TABLES})
    files["mc.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(d.c),
            "summary": summary(d),
            "definition": "Conditional on fixed event normalizations and linear responses. Signed strata, weighted effective Poisson approximation. No auxiliary for empty strata. MC factor scales background precision only. Toys use aggregate Poisson on/off bins without Gaussian systematics. Local expected discovery.",
            "sha256": {k: sha(v) for k, v in files.items()},
        }
    )
    require(sum(map(len, files.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return files


def save(path, d):
    write_payload(path, payload(d))


def reopen(path):
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            if "mc.json" not in keys:
                return mc.run(bio.reopen(path))
            require(
                len(keys) == len(z.infolist())
                and len(keys) <= 70
                and z.getinfo("mc.json").file_size <= 2**20
                and sum(t.file_size for t in z.infolist()) <= MAX_BYTES,
                "Invalid MC study size.",
            )
            m = json.loads(z.read("mc.json"))
            require(
                m["schema"] == SCHEMA and set(m["sha256"]) == keys - {"mc.json"},
                "Invalid MC study schema.",
            )
            inner = io.BytesIO()
            with ZipFile(inner, "w") as prior:
                for k, v in m["sha256"].items():
                    blob = z.read(k)
                    require(sha(blob) == v, "MC payload integrity error.")
                    if k.startswith("study/"):
                        prior.writestr(k[6:], blob)
            r = bio.reopen(inner)
            args = m["config"]
            if args["manual"] is not None:
                args["manual"] = tuple(args["manual"])
            d = mc.run(r, mc.Config(**args))
            require(
                keys
                == {
                    "mc.json",
                    *("study/" + k for k in bio.payload(r)),
                    *(k + ".csv" for k in TABLES),
                },
                "Unexpected MC study content.",
            )
            for k in TABLES:
                require(
                    bio.match(z.read(k + ".csv"), output(d, k)),
                    "Recomputed " + k + " differs.",
                )
            st = m["summary"]
            expected = summary(d)
            require(
                st.keys() == expected.keys()
                and all(
                    math.isclose(st[k], v, rel_tol=1e-9, abs_tol=1e-9)
                    if isinstance(v, float)
                    else st[k] == v
                    for k, v in expected.items()
                ),
                "MC summary mismatch.",
            )
            return d
    except (
        BadZipFile,
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        RecursionError,
        OverflowError,
        RuntimeError,
        NotImplementedError,
    ) as ex:
        raise ValueError("Invalid MC study.") from ex
