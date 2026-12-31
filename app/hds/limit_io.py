# SPDX-License-Identifier: GPL-3.0-only
"""Portable upper limits with replay of the profile, scans and optional toys."""

import io
import json
import math
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

from . import binned_io as bio
from . import limit_toys, mc_io
from . import limits as lm
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.expected-limits/1"
TABLES = (
    "brazil",
    "tests",
    "impact",
    "bins",
    "calibration",
    "limits",
    "responses",
    "auxiliary",
    "counting",
    "toys",
    "pulls",
)
BAND = ["minus2", "minus1", "median", "plus1", "plus2"]


def data(r, key):
    c = r.c
    t = r.t
    p = r.p
    if key == "brazil":
        return [
            "mass_GeV" if c.axis else "L_fb",
            "signal",
            "level",
            "method",
            "input_fb",
            "selected_fb",
            *[u + "_" + j for u in ["mu", "input_fb", "selected_fb"] for j in BAND],
            "other_method_mu",
        ], [
            [
                v.x,
                v.label,
                c.level,
                lm.MODES[c.method],
                *v.coeff[1:],
                *[lm.units(y, k) for k in v.coeff for y in v.bands],
                v.other,
            ]
            for v in r.scan
        ]
    if key == "tests":
        return [
            "mu",
            "input_fb",
            "selected_fb",
            "q_mu_A",
            "CLs",
            "CLsb",
            "q_data",
            "q_systematic",
            "q_MC",
        ], [
            [
                u,
                u * t.input_fb,
                u * t.selected_fb,
                a.z**2,
                lm.expected(a.z, 0),
                lm.expected(a.z, 1),
                sum(a.poisson),
                a.penalty,
                sum(a.aux),
            ]
            for u, a in zip(r.mu_grid, r.test, strict=True)
        ]
    if key == "impact":
        return ["model", "mu", "input_fb", "selected_fb", "percent_change"], [
            [
                name,
                u,
                lm.units(u, t.input_fb),
                lm.units(u, t.selected_fb),
                100 * (u / r.mu - 1) if u is not None else None,
            ]
            for name, u in r.impact
        ]
    if key == "bins":
        return [
            "bin",
            "low",
            "high",
            "S_ref",
            "B",
            "mu_S",
            "nominal",
            "fit",
            "q_data",
            "q_MC",
            "MC_shift",
        ], [
            [
                i + 1,
                r.d.edges[i],
                r.d.edges[i + 1],
                s,
                t.b[i],
                s * r.mu,
                t.b[i] + s * r.mu,
                p.fitted[i],
                p.poisson[i],
                p.aux[i],
                p.shift[i],
            ]
            for i, s in enumerate(t.s)
        ]
    if key == "calibration":
        return [
            "model",
            "seed",
            "toys_per_H",
            "tested_mu",
            "q_A",
            "hits_B",
            "hits_SB",
            "CLb",
            "CLsb",
            "CLs",
            "ratio_SE",
        ], [
            [
                name,
                c.seed,
                len(toy.b),
                toy.mu,
                toy.q,
                toy.b_hits,
                toy.sb_hits,
                toy.b_hits / len(toy.b),
                toy.clsb,
                toy.cls,
                toy.se,
            ]
            for name, toy in [("Fixed", r.fast), ("Joint", r.joint)]
            if toy
        ]
    if key == "limits":
        return [
            "level",
            "method",
            *[u + "_" + j for u in ["mu", "input_fb", "selected_fb"] for j in BAND],
        ], [
            [
                level,
                lm.MODES[method],
                *[lm.units(y, k) for k in t.coeff for y in values],
            ]
            for (level, method), values in r.sets.items()
        ]
    if key == "responses":
        return ["bin", "source", "B_response", "S_response", "combined_at_limit"], [
            [
                i + 1,
                name,
                t.abg[i, j],
                t.asig[i, j],
                c.background * t.abg[i, j] + r.mu * c.signal * t.asig[i, j],
            ]
            for i in range(len(t.s))
            for j, name in enumerate(t.names)
        ]
    if key == "auxiliary":
        return [
            "bin",
            "role",
            "process",
            "sign",
            "yield_ref",
            "variance_ref",
            "scale_fit",
        ], [
            [
                i + 1,
                "background" if j < len(r.d.labels) else "signal",
                name,
                sign,
                y[j],
                v[j],
                p.scale[i, j],
            ]
            for i in range(len(t.s))
            for y, v in [(list(r.d.yy[i]) + list(t.y[i]), list(t.bv[i]) + list(t.v[i]))]
            for j, (name, sign) in enumerate(t.parts)
        ]
    if key == "counting":
        return ["method", "k_median", "B", "S", "CLb", "mu_exact", "mu_asymptotic"], [
            [lm.MODES[v[0]], *v[1:]] for v in r.count
        ]
    if key == "toys":
        return ["trial", "fixed_B", "fixed_SB", "joint_B", "joint_SB"], [
            [
                i + 1,
                x,
                y,
                r.joint.b[i] if r.joint else None,
                r.joint.sb[i] if r.joint else None,
            ]
            for i, (x, y) in enumerate(zip(r.fast.b, r.fast.sb, strict=True))
        ] if r.fast else []
    if key == "pulls":
        return ["source", "theta", "penalty"], [
            [name, x, x * x] for name, x in zip(t.names, p.theta, strict=True)
        ]
    raise ValueError("Unknown limit table.")


def output(r, key):
    head, rows = data(r, key)
    return table(
        head, ([bio.val(x) if x is not None else "" for x in row] for row in rows)
    )


def summary(r):
    return {
        "signal": r.t.name,
        "level": r.c.level,
        "method": lm.MODES[r.c.method],
        "mu": r.mu,
        "upper_input_fb": r.mu * r.t.input_fb,
        "upper_selected_fb": r.mu * r.t.selected_fb,
        "CLs_ref": r.ref_cls,
        "CLsb_ref": r.ref_sb,
        "expected": True,
        "joint": bool(r.joint),
    }


def payload(r):
    a = {"mc/" + k: v for k, v in mc_io.payload(r.d).items()}
    a.update({k + ".csv": output(r, k) for k in TABLES})
    a["limits.json"] = encode(
        {
            "schema": SCHEMA,
            "config": asdict(r.c),
            "summary": summary(r),
            "definition": "Background-only Asimov upper limits. Median and pointwise Wald bands. Blank means the crossing is not resolved. Zero denotes a boundary. Rates in fb before and after the analysis cuts. No observed dataset. Fixed toys use a different threshold from joint toys. The counting comparison assumes known signal and background.",
            "sha256": {k: sha(v) for k, v in a.items()},
        }
    )
    require(sum(map(len, a.values())) <= MAX_BYTES, "Study exceeds 256 MiB.")
    return a


def save(path, r):
    write_payload(path, payload(r))


def reopen(path):
    try:
        with ZipFile(path) as z:
            keys = set(z.namelist())
            if "limits.json" not in keys:
                return lm.run(mc_io.reopen(path))
            require(
                len(keys) == len(z.infolist())
                and len(keys) <= 90
                and z.getinfo("limits.json").file_size <= 2**20
                and sum(t.file_size for t in z.infolist()) <= MAX_BYTES,
                "Invalid limits study size.",
            )
            m = json.loads(z.read("limits.json"))
            require(
                m["schema"] == SCHEMA and set(m["sha256"]) == keys - {"limits.json"},
                "Invalid limits schema.",
            )
            inner = io.BytesIO()
            with ZipFile(inner, "w") as prior:
                for k, v in m["sha256"].items():
                    blob = z.read(k)
                    require(sha(blob) == v, "Payload integrity error.")
                    if k.startswith("mc/"):
                        prior.writestr(k[3:], blob)
            d = mc_io.reopen(inner)
            a = m["config"]
            a["masses"] = tuple(a["masses"])
            r = lm.run(d, lm.Config(**a))
            if m["summary"]["joint"]:
                r.joint = limit_toys.full(r)
            require(
                keys
                == {
                    "limits.json",
                    *("mc/" + k for k in mc_io.payload(d)),
                    *(k + ".csv" for k in TABLES),
                },
                "Unexpected limits study content.",
            )
            for k in TABLES:
                require(
                    bio.match(z.read(k + ".csv"), output(r, k)),
                    "Recomputed " + k + " differs.",
                )
            st = m["summary"]
            expected = summary(r)
            require(
                st.keys() == expected.keys()
                and all(
                    math.isclose(st[k], v, rel_tol=1e-9, abs_tol=1e-9)
                    if isinstance(v, float)
                    else st[k] == v
                    for k, v in expected.items()
                ),
                "Limit summary mismatch.",
            )
            return r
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
        raise ValueError("Invalid limits study.") from ex
