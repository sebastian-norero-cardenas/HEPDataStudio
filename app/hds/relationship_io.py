# SPDX-License-Identifier: GPL-3.0-only
"""Recompute the plot from the source bytes, cuts and recipe on every reopen."""

import csv
import hashlib
import json
from dataclasses import asdict

import numpy as np

from .data import EXAMPLES, Cut, Study, load
from .ingest import load_table
from .project import MAX_BYTES, read_source, record, require, write_payload
from .relationships import Recipe, calculate

FORMAT = "hds.relationship/1"
EXAMPLES_MENU = (
    ("v0", "V⁰ decays"),
    ("nu", "Neutrinos"),
    ("steps", "Dimuon steps"),
    ("error", "Calibration"),
    ("band", "Interval with a gap"),
)


def example(name="v0"):
    if name == "nu":
        s = Study(load_table(EXAMPLES / "Neutrino_scan.csv"))
        s.x, s.y, s.color = "Sigma [eV]", "m_ee [eV]", "M [GeV]"
        s.logx = s.logy = True
        s.cuts = [Cut("M [GeV]", "≤", "1000")]
        c = Recipe(
            s.x,
            s.y,
            color=s.color,
            title="Neutrino mass scan",
            logx=True,
            logy=True,
            context=True,
            sample=True,
            limit="50",
            inset=True,
            x1="1e-6",
            x2="1e-2",
            y1="1e-7",
            y2="1e-2",
            position="Upper left",
            xlabel="Σ  [eV]",
            ylabel="mₑₑ  [eV]",
            cmap="plasma",
        )
    elif name == "steps":
        s = Study(load(EXAMPLES / "Dimuon_counts.csv"))
        c = Recipe(
            "center_GeV",
            "events",
            view="Steps",
            group="recoil",
            step="Edges",
            left="left_GeV",
            right="right_GeV",
            title="Dimuon spectrum by pair recoil",
            xlabel="Dimuon mass  [GeV]",
            ylabel="Events / GeV",
            ykind="Symmetric",
            ylo="sqrt_N",
            meaning="Statistical",
        )
    elif name == "error":
        s = Study(load(EXAMPLES / "calibration.csv"))
        c = Recipe(
            "reference_GeV",
            "response_GeV",
            view="Errors",
            ykind="Magnitudes",
            ylo="err_down",
            yhi="err_up",
            title="Response calibration · synthetic",
            xlabel="Reference  [GeV]",
            ylabel="Response  [GeV]",
            meaning="Total",
        )
    elif name == "band":
        s = Study(load(EXAMPLES / "interval_demo.csv"))
        c = Recipe(
            "mass_GeV",
            "",
            view="Band",
            ykind="Bounds",
            ylo="lower_pb",
            yhi="upper_pb",
            title="Interval without a central curve · synthetic",
            xlabel="Mass  [GeV]",
            ylabel="Cross section  [pb]",
            logy=True,
            centre=False,
            meaning="Confidence",
            level="95",
        )
    else:
        s = Study(load(EXAMPLES / "V0_decays.csv"))
        s.cuts = [Cut("beta", "≥", "0.94")]
        c = Recipe(
            "alpha",
            "qT_MeV",
            group="parent",
            title="Armenteros–Podolanski   ·   V⁰ decays",
            xlabel="Longitudinal asymmetry  α",
            ylabel="qT  [MeV/c]",
            sample=True,
            limit="650",
            context=True,
            inset=True,
            x1="0.68",
            x2="0.88",
            y1="73",
            y2="112",
        )
    s.refresh()
    s.relationship = c
    s.page = 18
    return s


def encode(doc):
    return json.dumps(
        doc, allow_nan=False, ensure_ascii=False, sort_keys=True, indent=2
    ).encode()


def evidence(r):
    out = []
    for i, a in enumerate(r.groups, 1):
        out.append(
            {
                "id": i,
                "name": a.name,
                "valid": len(a.rows),
                "rendered": len(a.shown),
                "runs": len(a.paths),
                "inset": int(r.inside(a.shown).sum()),
                "visible_rows_sha256": hashlib.sha256(
                    (a.shown + 1).astype("<u8").tobytes()
                ).hexdigest(),
            }
        )
    return {
        "populations": out,
        "selected": int(r.selected.sum()),
        "valid": int(r.valid.sum()),
        "displayed": r.count,
        "context": len(r.context),
        "scale": list(r.color_range) if r.color_range else None,
        "valid_intervals": {key: int(v[2].sum()) for key, v in r.errors.items()},
    }


def manifest(s, r):
    return {
        "format": FORMAT,
        "source": record(s),
        "settings": asdict(r.cfg),
        "result": evidence(r),
    }


def save(s, path):
    r = calculate(s, s.relationship)
    doc = encode(manifest(s, r))
    src = s.src
    require(
        src.original and hashlib.sha256(src.original).hexdigest() == src.digest,
        "Source bytes unavailable.",
    )
    require(
        len(doc) <= 4 * 1024**2 and len(doc) + len(src.original) <= MAX_BYTES,
        "Portable source is too large.",
    )
    write_payload(
        path, {"comparison.json": doc, f"data/{src.digest}.csv": src.original}
    )


def reopen(z, d):
    s = read_source(z, d["source"], {})
    s.relationship = Recipe(**d["settings"])
    s.page = 18
    r = calculate(s, s.relationship)
    require(
        encode(manifest(s, r)) == encode(d),
        "Settings or row membership do not reproduce the saved relationship.",
    )
    return [s], None


def fieldval(a, i):
    return a[i] if a is not None and np.isfinite(a[i]) else ""


def tables(s, r, out):
    doc = manifest(s, r)
    doc["conventions"] = {
        "coordinates": "Mapped physical coordinates before log display. X of an explicit interval is its arithmetic midpoint. No centre is imputed for a band.",
        "rows": "1-based original records. Selected includes invalid and unsampled records. The display mask is independent of the study.",
        "sampling": "Rank by SHA-256 of ASCII hds22|source_digest|decimal_seed|1-based_row, ascending within each group. Restore source order. Fingerprint the 1-based visible rows as little-endian unsigned 64-bit integers.",
        "colour": "Default scale from every drawable selected record before sampling. For publication overrides see figure.json.",
        "level": "Statistical meaning and level are user declarations. No interval fitting.",
        "steps": "Pre changes at the previous X, post at the next X, mid at their physical midpoint. A new run after each gap.",
    }
    (out / "relationship.json").write_bytes(encode(doc))
    n = s.src.size
    group = np.zeros(n, int)
    shown = np.zeros(n, bool)
    shown[r.sampled] = True
    context = np.zeros(n, bool)
    context[r.context] = True
    inside = r.inside(np.arange(n)) & (context | shown)
    with (out / "paths.csv").open("w", newline="", encoding="utf8") as fp:
        w = csv.writer(fp)
        w.writerow(["group", "run", "vertex", "x", "y", "lower", "upper"])
        for i, a in enumerate(r.groups, 1):
            group[a.rows] = i
            for j, path in enumerate(a.paths, 1):
                for k, x in enumerate(path.x):
                    w.writerow(
                        [
                            i,
                            j,
                            k + 1,
                            x,
                            fieldval(path.y, k),
                            fieldval(path.lower, k),
                            fieldval(path.upper, k),
                        ]
                    )
    with (out / "rows.csv").open("w", newline="", encoding="utf8") as fp:
        w = csv.writer(fp)
        w.writerow(
            [
                "source_row",
                "selected",
                "drawable",
                "displayed",
                "context",
                "inset",
                "group",
                "run",
                "x",
                "y",
                "colour",
                "left",
                "right",
                "x_low",
                "x_high",
                "y_low",
                "y_high",
                "status",
            ]
        )
        for j in range(n):
            ends = []
            for k in ("x", "y"):
                lo, hi, ok = r.errors.get(k, (None, None, None))
                ends.extend([lo[j], hi[j]] if ok is not None and ok[j] else ["", ""])
            status = (
                "context"
                if context[j]
                else "excluded"
                if not r.selected[j]
                else "invalid"
                if not r.valid[j]
                else "not sampled"
                if not shown[j]
                else "interval omitted"
                if any(not t[2][j] for t in r.errors.values())
                else "displayed"
            )
            w.writerow(
                [
                    j + 1,
                    int(r.selected[j]),
                    int(r.valid[j]),
                    int(shown[j]),
                    int(context[j]),
                    int(inside[j]),
                    group[j] or "",
                    r.segment[j] or "",
                    fieldval(r.x, j),
                    fieldval(r.y, j),
                    fieldval(r.z, j),
                    *([fieldval(t, j) for t in r.boxes] if r.boxes else ["", ""]),
                    *ends,
                    status,
                ]
            )
    with (out / "selected.csv").open("w", newline="", encoding="utf8") as fp:
        w = csv.writer(fp)
        w.writerow(s.src.raw.columns)
        w.writerows(s.src.raw[np.flatnonzero(r.selected)].iter_rows())


def export(s, dest):
    import shutil

    from .studio_data import prepare
    from .studio_io import export_studio
    from .studio_spec import default

    c = prepare(18, s)
    out = export_studio(c, default(c), dest)
    try:
        save(s, out / "relationship.hds")
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out
