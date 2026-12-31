# SPDX-License-Identifier: GPL-3.0-only
"""Portable, recomputed inference analyses and independent numeric exports."""

import csv
import hashlib
import math
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path

from . import stat_io
from .profile import LEVEL1, LEVEL2, LEVELS, Plan, summarize
from .project import MAX_BYTES, STAT_FORMATS, record, require, write_payload
from .studio_io import encoded

VERSION = "hds.inference/1"


def save(s, path):
    plan = s.profile.check(s.fit)
    base = stat_io.fit(s, s.fit)
    raw = encoded(
        {
            "format": VERSION,
            "source": stat_io.definition(s, base),
            "inference": asdict(plan),
        }
    )
    require(
        hashlib.sha256(s.src.original).hexdigest() == s.src.digest,
        "Source data changed.",
    )
    require(
        len(raw) <= 4 * 1024**2 and len(raw) + len(s.src.original) <= MAX_BYTES,
        "Project too large.",
    )
    write_payload(
        path, {"comparison.json": raw, f"data/{s.src.digest}.csv": s.src.original},
        verify_project=True,
    )


def reopen(z, d):
    require(
        set(d) == {"format", "source", "inference"}
        and d["source"]["format"] in STAT_FORMATS[1:]
    )
    (s,), _ = stat_io.reopen(z, d["source"])
    s.profile = Plan(**d["inference"]).check(s.fit)
    require(asdict(s.profile) == d["inference"], "Incomplete inference settings.")
    s.page = 12
    return [s], None


def limits(report):
    pb = report.problem
    for i, scan in zip(pb.indices, report.scans, strict=True):
        se = math.sqrt(report.cov[i, i])
        for level, q, (a, b) in zip(LEVELS, LEVEL1, scan.intervals, strict=True):
            yield [
                pb.names[i],
                level,
                *a,
                *b,
                q,
                report.best.p[i] - math.sqrt(q) * se,
                report.best.p[i] + math.sqrt(q) * se,
            ]


def meta(s, r):
    pb = r.problem
    q = pb.base
    result = {
        "format": VERSION,
        "application": "HEP Data Studio / HDS-1.0.0",
        "source": record(s),
        "fit": asdict(s.fit),
        "plan": asdict(r.cfg),
        "model": stat_io.FUNCTIONS[q.spec.model],
        "selected_rows": len(s.ids),
        "fitted_events": int(pb.n.sum()),
        "bins": len(pb.n),
        "pivot": q.pivot,
        "model_parameters": pb.names,
        "values": r.best.p.tolist(),
        "limits": [asdict(l) for l in q.starts],
        "deviance_with_auxiliary": r.best.score,
        "free_parameters": q.nfree,
        "covariance": r.cov.tolist(),
        "correlation": [
            [float(z) if math.isfinite(z) else None for z in row] for row in r.corr
        ],
        "objective": "Independent Poisson deviance plus (parameter - auxiliary centre)^2 / error^2, if configured. Other free parameters are profiled at each point.",
        "profile": "q = D_conditional - D_min. One-dimensional endpoints use the nearest bracketed crossing around the optimum. Bounds and scan limits are not measured crossings.",
        "levels": LEVELS,
        "one_dimension": LEVEL1,
        "two_dimensions": LEVEL2,
        "interpretation": "Asymptotic chi-square reference levels. Boundaries, small samples and model discrepancy can affect coverage. The dashed local ellipse uses expected Fisher information.",
        "grid_order": "Rows by Y then X. Contours interpolate computed q, without extrapolation.",
        "toy_method": "Parametric bootstrap from the fitted model using default_rng(seed). Auxiliary values fluctuate around the generating parameter. Coverage is evaluated at the generating truth by refitting, not from the displayed grid. 95% Wilson intervals use only successful trials.",
        "simulation": summarize(r),
    }
    if r.null is not None:
        result["background_only"] = {
            "deviance": r.null.score,
            "parameters": {
                k: float(z)
                for k, z in zip(pb.names, r.null.p, strict=True)
                if k in ("B", "k")
            },
            "delta_deviance": r.q0,
            "boundary": r.null.boundary,
            "interpretation": "Reoptimized background with zero signal. No conversion to a discovery p-value or significance.",
        }
    return result


def table(path, header, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def numbers(s, r, dest):
    pb = r.problem
    (dest / "inference.json").write_bytes(encoded(meta(s, r)))
    table(
        dest / "intervals.csv",
        [
            "parameter",
            "level",
            "lower",
            "lower_status",
            "upper",
            "upper_status",
            "threshold",
            "local_lower",
            "local_upper",
        ],
        limits(r),
    )
    table(
        dest / "parameters.csv",
        ["name", "fixed", "estimate", "local_se", "original_fit"],
        (
            [
                name,
                not pb.free[i],
                r.best.p[i],
                math.sqrt(r.cov[i, i]),
                pb.base.parameters[i],
            ]
            for i, name in enumerate(pb.names)
        ),
    )
    for name, scan in zip(("x", "y"), r.scans, strict=True):
        table(
            dest / f"profile_{name}.csv",
            ["position", "q", "boundary", *pb.names],
            (
                [v, q, " ".join(sol.boundary), *sol.p]
                for v, q, sol in zip(scan.values, scan.q, scan.solutions, strict=True)
            ),
        )
    table(
        dest / "joint.csv",
        ["x", "y", "q", "boundary", *pb.names],
        (
            [u, v, r.grid[j, i], " ".join(r.grid_bounds[j, i]), *r.grid_p[j, i]]
            for j, v in enumerate(r.scans[1].values)
            for i, u in enumerate(r.scans[0].values)
        ),
    )
    alt = pb.predict(r.best.p)
    null = pb.predict(r.null.p) if r.null is not None else [""] * len(pb.n)
    table(
        dest / "bins.csv",
        ["left", "right", "observed", "fit", "background_only"],
        zip(*pb.bins, pb.n, alt, null, strict=True),
    )
    if r.trials:
        cols = [
            "trial",
            "events",
            "auxiliary",
            "x_hat",
            "y_hat",
            "q_x",
            "q_xy",
            "deviance",
            "boundary",
            "status",
        ]
        table(
            dest / "trials.csv",
            cols,
            ([item.get(k, "") for k in cols] for item in r.trials),
        )
        table(
            dest / "toy_counts.csv",
            ["trial", *(f"bin_{i + 1}" for i in range(len(pb.n)))],
            ([i + 1, *a] for i, a in enumerate(r.counts)),
        )
        stats = summarize(r)
        table(
            dest / "coverage.csv",
            [
                "test",
                "target",
                "threshold",
                "hits",
                "valid",
                "coverage",
                "low_95",
                "high_95",
            ],
            (
                [
                    test,
                    t["target"],
                    t["threshold"],
                    t["hits"],
                    stats["valid"],
                    t["coverage"],
                    t["low"],
                    t["high"],
                ]
                for test in ("q_x", "q_xy")
                for t in stats.get(test, [])
            ),
        )


def export(s, r, parent):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from .profile_plot import draw

    dest = Path(tempfile.mkdtemp(dir=parent, prefix="HDS-inference-"))
    try:
        require(
            s.profile == r.cfg and replace_config(s.fit) == r.problem.base.spec,
            "Re-run the inference before exporting.",
        )
        numbers(s, r, dest)
        for mode in ("profiles", "hypotheses", "toys"):
            if mode == "hypotheses" and r.null is None:
                continue
            if mode == "toys" and not r.trials:
                continue
            fig = Figure(figsize=(10.5, 6.3), dpi=120)
            FigureCanvasAgg(fig)
            draw(fig, r, mode, False)
            for ext in ("pdf", "svg", "png"):
                fig.savefig(dest / f"{mode}.{ext}", dpi=240, facecolor="white")
            fig.clear()
        return dest
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def replace_config(spec):
    from dataclasses import replace

    return replace(spec, compare=(), band=False)
