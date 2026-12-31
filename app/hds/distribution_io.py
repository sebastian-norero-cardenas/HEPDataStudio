# SPDX-License-Identifier: GPL-3.0-only
"""Portable studies and auditable numerical exports for Distribution Studio."""

import csv
import hashlib
import json
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np
from matplotlib.figure import Figure

from .data import EXAMPLES, Study, load
from .distribution_plot import draw
from .distributions import Settings, calculate
from .project import MAX_BYTES, read_source, record, require, write_payload
from .spectrum import dimuon

FORMAT = "hds.distribution/1"
EXAMPLES_MENU = (
    ("pt", "Dimuon pT"),
    ("mass", "Mass spectrum"),
    ("weights", "Signed weights"),
    ("tags", "Event categories"),
)


def example(key="pt", *, source=None):
    if key == "weights":
        s = Study(load(EXAMPLES / "weighted_events.csv"))
        c = Settings(
            "energy_GeV",
            weight="weight",
            bins="28",
            xlabel="Energy  [GeV]",
            title="Signed event weights",
        )
    elif key == "tags":
        s = Study(load(EXAMPLES / "ew22-events.csv"))
        c = Settings(
            "met_GeV",
            view="Bars",
            category="kept_lost_gained_neither",
            xlabel="Missing transverse energy  [GeV]",
            title="Event classification",
        )
    else:
        s = dimuon("mass", source)
        s.hist = None
        if key == "mass":
            c = Settings(
                "mass_GeV",
                split="recoil_GeV",
                threshold="20",
                bins="50",
                low="66",
                high="116",
                stack=True,
                title="Dimuon mass spectrum",
                xlabel="Dimuon mass  [GeV]",
            )
        else:
            c = Settings(
                "pt_min_GeV",
                view="KDE",
                split="recoil_GeV",
                threshold="20",
                norm="Density",
                bins="40",
                low="20",
                high="60",
                left="15",
                right="65",
                title="Muon momentum by pair recoil",
                xlabel="Minimum muon pT  [GeV]",
            )
    s.distribution = c
    s.page = 17
    return s


def manifest(s):
    return {
        "format": FORMAT,
        "sources": [record(t) for t in (s, *s.comparisons)],
        "settings": asdict(s.distribution),
    }


def encode(d):
    return json.dumps(
        d, allow_nan=False, ensure_ascii=False, indent=2, sort_keys=True
    ).encode()


def save(s, path):
    calculate(s, s.distribution)
    payload = {"comparison.json": encode(manifest(s))}
    for t in (s, *s.comparisons):
        src = t.src
        require(
            src.original and hashlib.sha256(src.original).hexdigest() == src.digest,
            "Original data unavailable.",
        )
        payload[f"data/{src.digest}.csv"] = src.original
    require(
        len(payload["comparison.json"]) <= 4 * 1024**2
        and sum(map(len, payload.values())) <= MAX_BYTES,
        "The project exceeds the portable file limit.",
    )
    write_payload(path, payload)


def reopen(z, d):
    require(isinstance(d["sources"], list) and 1 <= len(d["sources"]) <= 6)
    cache = {}
    s, *others = [read_source(z, v, cache) for v in d["sources"]]
    s.distribution = Settings(**d["settings"])
    s.comparisons = tuple(others)
    s.page = 17
    calculate(s, s.distribution)
    return [s], None


def cells(r, a):
    v = r.cfg.view
    d = a.data
    if v == "Histogram":
        e = r.edges
        for j, (n, total, q) in enumerate(zip(d["n"], d["sumw"], d["sumw2"])):
            ok = 0 < j < len(e)
            yield {
                "slot": j,
                "role": "bin" if ok else ("underflow" if j == 0 else "overflow"),
                "left": e[j - 1] if j else None,
                "right": e[j] if j < len(e) else None,
                "n": n,
                "sumw": total,
                "sumw2": q,
                "sigma_yield": np.sqrt(q),
                "height": d["y"][j - 1] if ok else None,
                "sigma_height": d["error"][j - 1] if ok else None,
            }
    elif v == "Bars":
        for j, row in enumerate(d["rows"]):
            yield dict(slot=j, **row)
    elif v in ("Tail", "CDF"):
        for row in zip(*(d[k] for k in ("x", "n", "sumw", "cdf", "tail")), strict=True):
            yield dict(zip(("x", "n", "sumw", "cdf", "strict_tail"), row))
    elif v == "Box":
        yield a.info
    else:
        for j, x in enumerate(d["x"]):
            yield {
                "x": x,
                "density": d["density"][j],
                "relative_width": d["width"][j] if v == "Violin" else None,
            }


def table(path, rows):
    it = iter(rows)
    first = next(it)
    with path.open("w", encoding="utf-8", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=list(first))
        w.writeheader()
        w.writerow(first)
        w.writerows(it)


def membership(s, r):
    for index, t in enumerate((s, *s.comparisons)):
        groups = {}
        for j, a in enumerate(r.samples, 1):
            if a.source == index:
                groups.update((row, (j, a, i)) for i, row in enumerate(a.ids))
        for row in t.ids:
            rec = {
                "source": index + 1,
                "source_row": row + 1,
                "population": "",
                "status": "omitted",
                "x": "",
                "weight": "",
                "slot": "",
                "outlier": "",
            }
            if row in groups:
                j, a, i = groups[row]
                rec.update(population=j, status="used", weight=a.w[i])
                if r.cfg.view != "Bars" or r.cfg.metric == "Mean":
                    if np.isfinite(a.x[i]):
                        rec["x"] = a.x[i]
                    else:
                        rec["status"] = "missing value"
                if a.slot is not None:
                    rec["slot"] = a.slot[i]
                    if r.cfg.view == "Histogram":
                        if a.slot[i] == 0:
                            rec["status"] = "underflow"
                        elif a.slot[i] == len(r.edges):
                            rec["status"] = "overflow"
                if "outlier" in a.data:
                    rec["outlier"] = int(a.data["outlier"][i])
            yield rec


def export(s, dest):
    r = calculate(s, s.distribution)
    out = Path(tempfile.mkdtemp(prefix=".hds-", dir=dest))
    try:
        save(s, out / "distribution.hds")
        tables(s, r, out)
        fig = Figure(figsize=(10, 6), layout="constrained")
        draw(fig, r, True)
        for ext in ("pdf", "svg", "png"):
            fig.savefig(out / ("figure." + ext), dpi=200)
        target = out.with_name("HDS-Distribution-" + out.name.split(".hds-")[-1])
        out.rename(target)
        return target
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise


def tables(s, r, out):
    d = manifest(s)
    d.update(
        application="HEP Data Studio / HDS-1.0.0",
        selected=r.selected,
        omitted=r.omitted,
        populations=[
            dict(id=i, name=a.name, source=a.source + 1, **a.info)
            for i, a in enumerate(r.samples, 1)
        ],
        conventions={
            "rows": "Source and row start at 1. All rows passing the study cuts appear in rows.csv.",
            "histogram": "Bins are left closed. Only the last right edge may be included. Slot 0 and N+1 are tails. Each probability uses in-range sumw and physical bin width for density.",
            "uncertainty": "Independent events, variance sumw2. Normalized errors use the delta method including total covariance. Stack shows total error in quadrature.",
            "KDE": "Gaussian in physical coordinates. Finite plot windows do not renormalize. Domain mass uses Gaussian integrals.",
            "empirical": "Right-continuous F(x) and strict P(X > x), computed separately.",
            "box": "Unweighted linear quartiles, outer observations inside 1.5 IQR. Violin widths scale to each individual maximum.",
            "bars": "Slots start at 0. For means only finite values enter sumw and valid. An undefined result is blank.",
        },
    )
    (out / "analysis.json").write_bytes(encode(d))
    table(out / "rows.csv", membership(s, r))
    table(
        out / "values.csv",
        (
            dict(population=i, name=a.name, **z)
            for i, a in enumerate(r.samples, 1)
            for z in cells(r, a)
        ),
    )
    if r.cfg.view == "Histogram" and r.cfg.stack:
        table(
            out / "stack.csv",
            (
                {"left": l, "right": u, "sumw": y, "sumw2": q, "sigma": np.sqrt(q)}
                for l, u, y, q in zip(
                    r.edges[:-1],
                    r.edges[1:],
                    sum(a.data["y"] for a in r.samples),
                    sum(a.data["sumw2"][1:-1] for a in r.samples),
                    strict=True,
                )
            ),
        )
