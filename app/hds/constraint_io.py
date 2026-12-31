# SPDX-License-Identifier: GPL-3.0-only
"""Portable checks, observed SI inputs from HDMS and paired track tests from HCS."""

import csv
import hashlib
import io
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .constraints import REASONS, STATES, Assessment, Config, Curve, Test, catalogue
from .data import EXAMPLES, Cut, Study, load, read_csv
from .project import MAX_BYTES, read_source, record, require, write_payload


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(obj):
    return json.dumps(
        obj, allow_nan=False, ensure_ascii=False, sort_keys=True, indent=2
    ).encode()


def hdms(path=None, *, payload=None):
    root = Path(path).parent if path else EXAMPLES / "HDMS"
    def content(name):
        return payload[name] if payload is not None else (root / name).read_bytes()

    meta = json.loads(content("analysis.json"))
    require(
        meta["policy"]["mode"] == "thermal_cap" and meta["policy"]["parameter"] == 0.12,
        "Choose a thermal-cap HDMS export with Ωh² reference 0.12.",
    )

    def rows(name):
        raw = content(name)
        require(
            sha(raw) == meta["files"][name], "HDMS table does not match analysis.json."
        )
        return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))

    def key(r):
        return (r["run_id"], r["contact_run_id"])

    samples = rows("samples.csv")
    si = {c.native: c for c in catalogue()}
    chosen = [c for c in si if c in meta["policy"]["curves"]]
    require(chosen, "No supported SI tables in this HDMS study.")
    revisions = {
        r["curve_id"]: r["revision_sha256"]
        for r in json.loads((EXAMPLES / "si_catalogue.json").read_text())
    }
    declared = {r["curve_id"]: r["revision_sha256"] for r in meta["curves"]}
    require(
        all(declared.get(key) == revisions[key] for key in chosen),
        "HDMS catalogue revision mismatch. Map your tables manually.",
    )
    grouped = {}
    for b in rows("limits.csv"):
        if b["curve_id"] not in chosen:
            continue
        group = grouped.setdefault(key(b), {})
        require(b["curve_id"] not in group, "Duplicate operation and curve.")
        group[b["curve_id"]] = b
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            *samples[0],
            "SI_mean_pb",
            "fraction",
            "SI_applicable",
            "SI_note",
            "HDMS_samples_sha256",
            "HDMS_limits_sha256",
        ]
    )
    seen = set()
    for r in samples:
        k = key(r)
        require(
            k not in seen and k in grouped and set(grouped[k]) == set(chosen),
            "Expected one complete SI record per pair of operation IDs.",
        )
        seen.add(k)
        g = grouped[k]
        b = g[chosen[0]]
        require(
            all(
                q["channel"] == "p_SI"
                and q["amplitudes_GeV_minus2"] == b["amplitudes_GeV_minus2"]
                and (q["mass_GeV"], q["species"], q["coupling"])
                == (r["mass_GeV"], b["species"], b["coupling"])
                for q in g.values()
            ),
            "Inconsistent SI metadata.",
        )
        sigma = xi = ""
        valid = False
        if (
            r["status"] == r["contact_status"] == "completed"
            and r["p_SI_pb"]
            and r["omega_h2"]
        ):
            pieces = [abs(float(r["p_SI_pb"]))]
            if " + " in b["species"]:
                pieces.append(abs(float(r["anti_p_SI_pb"])))
            sigma = sum(pieces) / len(pieces)
            omega = float(r["omega_h2"])
            xi = min(1.0, omega / 0.12) if np.isfinite(omega) and omega >= 0 else ""
            valid = b["coupling"] == "Equal SI"
            if valid:
                amps = json.loads(b["amplitudes_GeV_minus2"])
                require(
                    len(amps) == len(pieces)
                    and all(
                        np.isfinite(a["p_SI"]) and a["p_SI"] == a["n_SI"] for a in amps
                    ),
                    "Contradictory signed SI amplitudes.",
                )
        w.writerow(
            [
                *r.values(),
                sigma,
                xi,
                int(valid),
                b["coupling"],
                meta["files"]["samples.csv"],
                meta["files"]["limits.csv"],
            ]
        )
    require(len(seen) == len(grouped), "Unexpected unmatched operation.")
    s = Study(read_csv(Path("HDMS_SI.csv"), out.getvalue().encode()))
    tests = tuple(
        Test(
            si[c],
            "mass_GeV",
            "SI_mean_pb",
            "GeV",
            "pb",
            mode="Native",
            weight="fraction",
            gate="SI_applicable",
        )
        for c in chosen
    )
    s.constraints = Config(
        tests,
        "mass_GeV",
        "input.gZp" if "input.gZp" in s.src.numeric.columns else "omega_h2",
        logy=True,
    ).check(s.src)
    s.page = 13
    return s


def hcs(path=None, threshold=5):
    s = Study(load(Path(path) if path else EXAMPLES / "ew22-events.csv"))
    names = ("tag1_flow_GeV", "tag2_flow_GeV")
    require(
        {*names, "selected_EW17", "lhe_id"} <= set(s.src.numeric.columns),
        "Select an HCS EW22 events CSV.",
    )
    s.cuts = [Cut("selected_EW17", "=", "1")]
    s.refresh()
    tests = []
    for i, k in enumerate(names, 1):
        c = Curve(
            f"Track {i} · {threshold} GeV",
            (1.0, 5000.0),
            (float(threshold),) * 2,
            "1",
            "GeV",
            "MG-A28 · EW22",
            "EW22 threshold study",
            sha(encode([k, threshold])),
            "Tagged EFlowTrack pair. Kinematic selection only, before detector efficiency.",
        )
        tests.append(Test(c, "lhe_id", k, "1", "GeV", ">"))
    s.constraints = Config(tuple(tests), *names, "Projection").check(s.src)
    s.page = 13
    return s


def subset(s, a):
    """Materialize passing rows and their original positions in a new independent study."""
    take = a.rows[a.joint == 0]
    require(len(take), "No records within all active bounds.")
    output = io.StringIO()
    w = csv.writer(output)
    names = list(s.src.raw.columns)
    for key in ("hds_row", "hds_sha256", "hds_decisions"):
        while key in names:
            key = "_" + key
        names.append(key)
    w.writerow(names)
    proof = a.audit()["decisions_sha256"]
    for i in take:
        w.writerow([*s.src.raw.row(int(i)), int(i) + 1, s.src.digest, proof])
    selected = Study(
        read_csv(Path("Within_" + s.src.path.name), output.getvalue().encode())
    )
    if {a.cfg.px, a.cfg.py} <= set(selected.src.numeric.columns):
        selected.x, selected.y = a.cfg.px, a.cfg.py
        selected.logx, selected.logy = a.cfg.logx, a.cfg.logy
    selected.page = 5 if selected.src.numeric.width >= 2 else 1
    selected.refresh()
    return selected


def manifest(s, a):
    return {
        "format": "hds.constraints/1",
        "source": record(s),
        "config": asdict(a.cfg),
        "audit": a.audit(),
        "interpretation": "Intersection of pointwise tests. No combined confidence level. Review means incomplete evidence.",
    }


def save(s, path):
    a = Assessment(s, s.constraints)
    data = encode(manifest(s, a))
    require(
        sha(s.src.original) == s.src.digest
        and len(data) <= 4 * 1024**2
        and len(data) + len(s.src.original) <= MAX_BYTES,
        "Check the source or reduce total saved nodes.",
    )
    write_payload(
        path, {"comparison.json": data, f"data/{s.src.digest}.csv": s.src.original}
    )


def reopen(z, d):
    s = read_source(z, d["source"], {})
    require(set(z.namelist()) == {"comparison.json", f"data/{s.src.digest}.csv"})
    s.constraints = Config.unpack(d["config"])
    s.page = 13
    a = Assessment(s, s.constraints)
    require(
        encode(manifest(s, a)) == encode(d), "Study differs from recomputed decisions."
    )
    return [s], None


def num(x):
    return float(x) if np.isfinite(x) else ""


def export(s, dest):
    from matplotlib.figure import Figure

    from .constraint_plot import draw

    a = Assessment(s, s.constraints)
    require(a.results, "Choose a curve first.")
    out = Path(tempfile.mkdtemp(prefix=".hds-", dir=dest))
    try:
        (out / "constraints.json").write_bytes(encode(manifest(s, a)))
        with (
            (out / "decisions.csv").open("w", newline="", encoding="utf8") as f,
            (out / "tests.csv").open("w", newline="", encoding="utf8") as g,
            (out / "within.csv").open("w", newline="", encoding="utf8") as h,
        ):
            wr = csv.writer(f)
            wt = csv.writer(g)
            wh = csv.writer(h)
            wt.writerow(
                [
                    "source_row",
                    "test",
                    "x",
                    "x_unit",
                    "value",
                    "y_unit",
                    "bound",
                    "ratio",
                    "state",
                    "reason",
                ]
            )
            wr.writerow(
                [
                    "source_row",
                    "joint",
                    *(r.test.curve.name for r in a.results.values()),
                ]
            )
            wh.writerow(s.src.raw.columns)
            for j, row in enumerate(a.rows):
                wr.writerow(
                    [
                        row + 1,
                        STATES[a.joint[j]],
                        *(STATES[r.state[j]] for r in a.results.values()),
                    ]
                )
                if a.joint[j] == 0:
                    wh.writerow(s.src.raw.row(int(row)))
                for r in a.results.values():
                    c = r.test.curve
                    wt.writerow(
                        [
                            row + 1,
                            c.name,
                            num(r.x[j]),
                            c.xu,
                            num(r.y[j]),
                            c.yu,
                            num(r.limit[j]),
                            num(r.ratio[j]),
                            STATES[r.state[j]],
                            REASONS[r.reason[j]],
                        ]
                    )
        for i, r in a.results.items():
            c = r.test.curve
            with (out / f"nodes-{i + 1}.csv").open(
                "w", newline="", encoding="utf8"
            ) as f:
                w = csv.writer(f)
                w.writerow(["x", "bound"])
                w.writerows(zip(c.x, c.y))
        for view in ("Limits", "Ratio", "Projection", "Atlas"):
            fig = Figure(figsize=(9.3, 5.7))
            draw(fig, s, a, view, True)
            for ext in ("pdf", "svg", "png"):
                fig.savefig(out / (view.lower() + "." + ext), dpi=180)
            fig.clear()
        target = Path(dest) / datetime.now(UTC).strftime("Constraints-%Y%m%d-%H%M%S-%f")
        out.rename(target)
        return target
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
