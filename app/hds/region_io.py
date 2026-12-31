# SPDX-License-Identifier: GPL-3.0-only
"""Persist definitions and original data. Recompute the cutflow on reopen."""

import csv
import hashlib
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .project import MAX_BYTES, read_source, record, require, write_payload
from .region_plot import draw, flow_figure, project
from .regions import STATES, Book, Flow, Region, Rule

FORMAT = "hds.regions/1"
RULES = "hds.rules/1"


def encode(obj):
    return json.dumps(obj, allow_nan=False, ensure_ascii=False, indent=2).encode()


def manifest(s):
    b = s.regions.check(s.src)
    return {
        "format": FORMAT,
        "source": record(s),
        "regions": asdict(b),
        "audit": [Flow(s.src, item).audit() for item in b.items],
    }


def save_regions(s, path):
    data = encode(manifest(s))
    src = s.src
    require(
        src.original and hashlib.sha256(src.original).hexdigest() == src.digest,
        "The original CSV is unavailable.",
    )
    require(
        len(data) + len(src.original) <= MAX_BYTES and len(data) <= 4 * 1024**2,
        "Regions exceed portable project limits.",
    )
    write_payload(path, {"comparison.json": data, f"data/{src.digest}.csv": src.original})


def parse_reg(spec):
    return Region(**{**spec, "rules": tuple(Rule(**r) for r in spec["rules"])})


def reopen_regions(z, d):
    s = read_source(z, d["source"], {})
    require(set(z.namelist()) == {"comparison.json", f"data/{s.src.digest}.csv"})
    cfg = d["regions"]
    s.regions = Book(**{**cfg, "items": tuple(parse_reg(k) for k in cfg["items"])}).check(s.src)
    s.page = 8
    require(
        json.loads(encode(manifest(s))) == d, "Saved definitions and recomputed cutflow differ."
    )
    return [s], None


def recipe(src, region):
    names = {r.name for r in region.rules}
    for key in tuple(names):
        if key in src.results:
            names.update(dependencies(src, key))
    return {
        "format": RULES,
        "region": asdict(region),
        "observables": [
            asdict(f) for f in sorted(src.formulas, key=lambda o: o.name) if f.name in names
        ],
    }


def dependencies(src, key):
    seen = set()
    pending = [key]
    while pending:
        col = pending.pop()
        if col not in seen and col in src.results:
            seen.add(col)
            pending.extend(src.results[col].inputs)
    return seen


def import_rules(s, path):
    path = Path(path)
    require(path.stat().st_size <= 4 * 1024**2, "Rules file too large.")
    spec = json.loads(path.read_bytes())
    require(spec["format"] == RULES, "Choose a rules.json export.")
    reg = parse_reg(spec["region"]).check(s.src)
    require(
        json.loads(encode(recipe(s.src, reg))) == spec,
        "Observable definitions differ. Check the target study.",
    )
    from dataclasses import replace

    return s.regions.append(replace(reg, name=s.regions.unique(reg.name))).check(s.src)


def export_regions(s, parent):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

    b = s.regions.check(s.src)
    f = Flow(s.src, b.region)
    now = datetime.now(UTC)
    folder = Path(tempfile.mkdtemp(dir=parent, prefix=now.strftime("HDS-regions-%Y%m%d-%H%M%S-")))
    try:
        fig = Figure(figsize=(9.5, 6.1), dpi=100)
        FigureCanvasAgg(fig)
        _, _, ok, _ = project(s)
        with PdfPages(folder / "regions.pdf") as pdf:
            if ok.any():
                draw(fig, s, f, True)
                pdf.savefig(fig, dpi=300)
                for suffix in ("svg", "png"):
                    fig.savefig(folder / ("regions." + suffix), dpi=300, facecolor="white")
            for i in range(0, max(len(f.steps), 1), 9):
                flow_figure(fig, f, f.steps[i : i + 9], i)
                pdf.savefig(fig)
        fig.clear()
        with (folder / "selected.csv").open("w", encoding="utf-8", newline="") as file:
            w = csv.writer(file)
            w.writerow(s.src.raw.columns)
            if len(f.ids):
                w.writerows(s.src.raw[f.ids].iter_rows())
        with (folder / "audit.csv").open("w", encoding="utf-8", newline="") as file:
            w = csv.writer(file)
            w.writerow(["source_row", "status", "plotted", *(f"rule_{i + 1}" for i in f.enabled)])
            for i, code in enumerate(f.code):
                w.writerow([i + 1, STATES[code], int(ok[i]), *(STATES[t[i]] for t in f.tests)])
        with (folder / "cutflow.csv").open("w", encoding="utf-8", newline="") as file:
            fields = [
                "step",
                "rule",
                "field",
                "op",
                "value",
                "before",
                "new_fail",
                "new_review",
                "passed",
                "failed",
                "review",
                "both",
                "efficiency",
                "acceptance",
            ]
            w = csv.DictWriter(file, fieldnames=fields)
            w.writeheader()
            w.writerows(f.steps)
        (folder / "rules.json").write_bytes(encode(recipe(s.src, b.region)))
        d = manifest(s)
        d.update(
            application="HEP Data Studio / HDS-1.0.0",
            utc=now.isoformat(),
            scope="Full source. Unweighted rows. Active region in CSV and figures. All regions in audit.",
            order=STATES,
            plotted=int(np.count_nonzero(ok)),
            selected_sha256=hashlib.sha256((folder / "selected.csv").read_bytes()).hexdigest(),
        )
        (folder / "regions.json").write_bytes(encode(d))
        return folder
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
