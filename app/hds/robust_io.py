# SPDX-License-Identifier: GPL-3.0-only
"""Scenario provenance, portable studies, machine-readable evidence and figures."""

import csv
import io
import json
import math
import shutil
import tempfile
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .constraint_io import encode, hdms, num, sha
from .constraints import Config
from .data import EXAMPLES, Study, read_csv
from .project import MAX_BYTES, read_source, record, require, write_payload
from .robustness import XE_CODES, Evaluation, Plan, default, factors

FILES = ("study.json", "sensitivity.csv", "scenarios.csv")
SPEEDS = ((200, 514, 212), (220, 544, 232), (240, 574, 252))


@dataclass
class Xenon:
    raw: dict
    matrix: np.ndarray
    eligible: np.ndarray


def read_xe(s, raw):
    """Import only the complete, thermal-cap Combined design of MW77-21."""
    meta = json.loads(raw["study.json"])["meta"]
    region = meta["region"]
    policy = region["screen"]["policy"]
    require(
        region["robust"]["schema"] == "mw-xe-robustness/1"
        and region["robust"]["focus"] == "Combined"
        and policy["mode"] == "thermal_cap"
        and policy["parameter"] == 0.12
        and tuple(meta["scenarios"]) == XE_CODES,
        "Choose a Combined thermal-cap export with all 81 Xe scenarios.",
    )

    def rows(b):
        return csv.DictReader(io.StringIO(b.decode("utf-8-sig")), strict=True)

    n = s.src.size
    require(
        0 < n <= 20000 and "mass_GeV" in s.src.numeric.columns,
        "Select a xenon study of up to 20,000 rows.",
    )
    sens = list(rows(raw["sensitivity.csv"]))
    require(len(sens) == n, "Sensitivity and sample counts differ.")
    seen = set()
    eligible = np.empty(n, bool)
    omega = np.empty(n)
    for i, (r, b) in enumerate(zip(rows(s.src.original), sens, strict=True)):
        key = r["run_id"], r["contact_run_id"]
        require(
            all(key)
            and key not in seen
            and int(b["index"]) == i + 1
            and all(
                r[k] == b[k] for k in ("run_id", "contact_run_id", "joint", "omega_h2")
            )
            and b["eligible"] in ("True", "False")
            and not b["issue"],
            "Check the operation IDs, row order and source metadata.",
        )
        seen.add(key)
        eligible[i] = b["eligible"] == "True"
        omega[i] = float(b["omega_h2"])
    require(
        eligible.sum() == meta["eligible"]
        and np.isfinite(omega).all()
        and (omega >= 0).all(),
        "Inconsistent eligibility or abundance.",
    )
    values = np.full((n, 81), np.nan)
    keys = {k: j for j, k in enumerate(XE_CODES)}
    for r in rows(raw["scenarios.csv"]):
        i = int(r["index"]) - 1
        k = r["scenario"]
        require(
            0 <= i < n and k in keys and np.isnan(values[i, keys[k]]),
            "Duplicate or unknown Xe scenario.",
        )
        u, v, w, z = ("LNH".index(c) for c in k)
        factors_xe = (
            *SPEEDS[u],
            (1.2054, 1.23, 1.2546)[v],
            (0.24, 0.30, 0.36)[w],
            min(1.0, omega[i] * (0.9, 1.0, 1.1)[z] / 0.12),
        )
        require(
            all(
                math.isclose(float(r[f]), val, rel_tol=2e-14)
                for f, val in zip(
                    ("vRot_kms", "vEsc_kms", "vEarth_kms", "c_fm", "rho_GeV_cm3", "xi"),
                    factors_xe,
                )
            ),
            "Scenario code and physical inputs disagree.",
        )
        v9 = float(r["R9"])
        require(math.isfinite(v9) and v9 >= 0, "Invalid R9.")
        values[i, keys[k]] = v9
    require(np.isfinite(values).all(), "Incomplete scenario grid.")
    for v, b in zip(values, sens):
        require(
            all(
                float(b[k]) == number
                for k, number in (
                    ("low", v.min()),
                    ("nominal", v[40]),
                    ("high", v.max()),
                    ("above", (v > 1).sum()),
                    ("equal", (v == 1).sum()),
                )
            )
            and v[keys[b["minimum"]]] == v.min()
            and v[keys[b["maximum"]]] == v.max(),
            "Xe grid differs from sensitivity.csv.",
        )
        # At fixed halo speeds and nuclear parameters, the imported yield
        # must scale with rho and the (possibly saturated) local fraction.
        idx = int(b["index"]) - 1
        base = v.reshape(9, 3, 3)
        xi = np.minimum(1.0, omega[idx] * np.array([0.9, 1.0, 1.1]) / 0.12)
        pred = (
            base[:, 1:2, 2:3]
            * np.array([0.8, 1.0, 1.2])[None, :, None]
            * (xi / xi[2] if xi[2] else 0.0)
        )
        require(
            np.allclose(base, pred, rtol=1e-11, atol=0.0),
            "Xe density or fraction scaling is inconsistent.",
        )
    s.xe = Xenon(raw, values, eligible)


def xenon(path=None):
    folder = Path(path).parent if path else EXAMPLES / "Xe"
    raw = {f: (folder / f).read_bytes() for f in (*FILES, "samples.csv")}
    require(
        sum(map(len, raw.values())) <= MAX_BYTES - 4 * 1024**2,
        "Reduce the xenon input size.",
    )
    s = Study(read_csv(Path("HDMS_Xe.csv"), raw.pop("samples.csv")))
    read_xe(s, raw)
    s.robustness = default(s)
    s.page = 14
    return s


def example():
    s = hdms()
    s.robustness = replace(default(s), selected=72)
    s.page = 14
    return s


def manifest(s, e):
    return {
        "format": "hds.robustness/1",
        "source": record(s),
        "plan": asdict(e.plan),
        "config": asdict(s.constraints) if s.constraints and not e.xe else None,
        "xenon": {k: sha(v) for k, v in s.xe.raw.items()} if e.xe else None,
        "study": e.title,
        "groups": e.groups,
        "tests": e.names,
        "audit": e.proof(),
        "interpretation": (
            "Imported ideal Xe yield divided by ln(10). Original joint decisions retained separately."
            if e.xe
            else "Common multiplicative variations of prediction and bound. Density relative to the input SI convention. Other inputs fixed."
        )
        + " Discrete, unweighted design. No probability or combined confidence level.",
    }


def save(s, path):
    e = Evaluation(s, s.robustness)
    data = encode(manifest(s, e))
    payload = {"comparison.json": data, f"data/{s.src.digest}.csv": s.src.original}
    if e.xe:
        payload.update({"xe/" + k: v for k, v in s.xe.raw.items()})
    require(
        sha(s.src.original) == s.src.digest
        and len(data) <= 4 * 1024**2
        and sum(map(len, payload.values())) <= MAX_BYTES,
        "Check the source and the size of the saved tables.",
    )
    write_payload(path, payload)


def reopen(z, d):
    s = read_source(z, d["source"], {})
    parts = {"comparison.json", f"data/{s.src.digest}.csv"}
    if d["xenon"] is not None:
        parts.update("xe/" + k for k in FILES)
        read_xe(s, {k: z.read("xe/" + k) for k in FILES})
    else:
        s.constraints = Config.unpack(d["config"])
    require(set(z.namelist()) == parts)
    s.robustness = Plan(**d["plan"])
    e = Evaluation(s, s.robustness)
    require(
        encode(manifest(s, e)) == encode(d),
        "Saved sensitivity results differ from the recalculation.",
    )
    s.page = 14
    return [s], None


def switches(s, e):
    out = io.StringIO()
    w = csv.writer(out)
    names = list(s.src.raw.columns)
    for k in (
        "source_row",
        "source_sha256",
        "grid_sha256",
        "ratio_low",
        "ratio_nominal",
        "ratio_high",
        "min_changes",
        "witness",
    ):
        while k in names:
            k = "_" + k
        names.append(k)
    w.writerow(names)
    proof = sha(encode(manifest(s, e)))
    for i in e.sensitive():
        row = int(e.rows[i])
        w.writerow(
            [
                *s.src.raw.row(row),
                row + 1,
                s.src.digest,
                proof,
                e.low[i],
                e.central[i],
                e.high[i],
                e.steps[i],
                e.witness_code(i),
            ]
        )
    return out.getvalue().encode()


def subset(s, e):
    require(len(e.sensitive()), "No changes in this selection.")
    t = Study(read_csv(Path("Switches_" + s.src.path.name), switches(s, e)))
    p = e.plan
    t.x, t.y, t.logx, t.logy = p.px, p.py, p.logx, p.logy
    t.page = 5
    t.refresh()
    return t


def write_tables(out, s, e):
    (out / "robustness.json").write_bytes(encode(manifest(s, e)))
    (out / "switches.csv").write_bytes(switches(s, e))
    p = e.plan
    with (out / "rows.csv").open("w", newline="", encoding="utf8") as f:
        wr = csv.writer(f)
        wr.writerow(
            [
                "source_row",
                "original_joint",
                "stability",
                "low",
                "nominal",
                "high",
                "min_changes",
                "witness",
                "scenario_A",
                "ratio_A",
                "scenario_B",
                "ratio_B",
                "transition",
                "above_or_failing",
                "active_count",
                "nominal_max_test",
            ]
        )
        for i, r in enumerate(e.rows):
            wr.writerow(
                [
                    r + 1,
                    e.original[i],
                    e.labels[e.states[i]],
                    num(e.low[i]),
                    num(e.central[i]),
                    num(e.high[i]),
                    e.steps[i] or "",
                    e.witness_code(i),
                    p.a,
                    num(e.ratios[i, e.ia]),
                    p.b,
                    num(e.ratios[i, e.ib]),
                    ("low-low", "low-high", "high-low", "high-high", "review")[
                        e.transition[i]
                    ],
                    "" if e.review[i] else e.out[i, e.active].sum(),
                    e.active.sum(),
                    "" if e.review[i] or e.xe else e.names[e.leader[i]],
                ]
            )
    with (out / "scenarios.csv").open("w", newline="", encoding="utf8") as f:
        wr = csv.writer(f)
        wr.writerow(
            [
                "scenario",
                "active",
                "low_side",
                "high_side",
                "review",
                "changes_from_nominal",
            ]
            + ([] if e.xe else ["density_factor", "prediction_factor", "limit_factor"])
        )
        for j, k in enumerate(e.codes):
            wr.writerow(
                [
                    k,
                    int(e.active[j]),
                    e.summary(j),
                    e.out[:, j].sum(),
                    e.review.sum(),
                    (e.out[:, j] != e.out[:, e.mid]).sum(),
                    *(() if e.xe else factors(p, k)),
                ]
            )
    with (out / "ratios.csv").open("w", newline="", encoding="utf8") as f:
        wr = csv.writer(f)
        wr.writerow(["source_row", *e.codes])
        for i, r in enumerate(e.rows):
            wr.writerow(
                [r + 1, *(([""] * len(e.codes)) if e.review[i] else e.ratios[i])]
            )
    with (out / "sides.csv").open("w", newline="", encoding="utf8") as f:
        wr = csv.writer(f)
        wr.writerow(["source_row", *e.codes])
        for i, r in enumerate(e.rows):
            wr.writerow(
                [
                    r + 1,
                    *(
                        ["review"] * len(e.codes)
                        if e.review[i]
                        else ("high" if flag else "low" for flag in e.out[i])
                    ),
                ]
            )
    with (out / "drivers.csv").open("w", newline="", encoding="utf8") as f:
        wr = csv.writer(f)
        wr.writerow(["groups", "scenarios", "switches"])
        wr.writerows(
            (k, int(m.sum()), v) for k, m, v in zip(e.modes, e.masks, e.diagnostics)
        )
    if e.xe:
        (out / "xe").mkdir()
        for k, v in s.xe.raw.items():
            (out / "xe" / k).write_bytes(v)
        (out / "xe" / "samples.csv").write_bytes(s.src.original)


def export(s, dest):
    from matplotlib.figure import Figure

    from .robust_plot import draw
    from .robustness import VIEWS

    e = Evaluation(s, s.robustness)
    out = Path(tempfile.mkdtemp(prefix=".hds-", dir=dest))
    try:
        write_tables(out, s, e)
        for view in VIEWS:
            fig = Figure(figsize=(9.3, 5.7))
            draw(fig, e, view, True)
            for ext in ("pdf", "svg", "png"):
                fig.savefig(out / (view.lower() + "." + ext), dpi=180)
            fig.clear()
        target = Path(dest) / datetime.now(UTC).strftime("Robustness-%Y%m%d-%H%M%S-%f")
        out.rename(target)
        return target
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
