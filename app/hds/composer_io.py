# SPDX-License-Identifier: GPL-3.0-only
"""Portable pages reference original CSVs by digest. All panels rebuild from their own recipes."""

import csv
import hashlib
import json
import shutil
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .composer_render import draw
from .composition import Composition, Page, Panel
from .project import MAX_BYTES, read_project, require, write_payload
from .studio_data import prepare
from .studio_io import (
    OpenFigure,
    encoded,
    finite,
    manifest,
    origin,
    reconstruct,
    tables,
)

FORMAT = "hds.composition/1"


class Sources:
    """A panel decoder can only see its own declared original files."""

    def __init__(self, blobs):
        self.blobs = blobs

    def namelist(self):
        return ["comparison.json", *self.blobs]

    def read(self, key):
        return self.blobs[key]


def describe(c, d):
    source, blobs = origin(c)
    return manifest(c, d, source), blobs


def detach(c, d):
    """Round-trip via the same source reader used when opening the project."""
    recipe, blobs = describe(c, d)
    return reconstruct(Sources(blobs), json.loads(encoded(recipe)))


def snapshot(c, d):
    _, info, chart = detach(c, d)
    return Panel(chart, info.design, "Ratio" if c.ratio_label else "Off")


def import_plot(path):
    studies, info = read_project(path)
    require(
        isinstance(info, OpenFigure),
        "Choose a single Plot Studio .hds file. Use Open to load an entire composition.",
    )
    if info.page == 7:
        from .matching import Match

        obj = Match(studies[0].src, studies[1].src, info.board)
    else:
        obj = info.board if info.page == 4 else studies[0]
    chart = prepare(info.page, obj, info.split)
    return Panel(chart, info.design, "Ratio" if chart.ratio_label else "Off")


def content(doc):
    doc.check()
    data = {}
    recipes = []
    for t in doc.panels:
        recipe, blobs = describe(t.chart, t.design)
        data.update(blobs)
        recipes.append({"mode": t.mode, "plot": recipe, "files": sorted(blobs)})
    return {"format": FORMAT, "page": asdict(doc.page), "panels": recipes}, data


def save_composition(doc, path):
    meta, blobs = content(doc)
    for key, data in blobs.items():
        require(
            key == f"data/{hashlib.sha256(data).hexdigest()}.csv",
            "Source data changed.",
        )
    body = encoded(meta)
    require(
        len(blobs) <= 64
        and len(body) <= 4 * 1024**2
        and len(body) + sum(map(len, blobs.values())) <= MAX_BYTES,
        "Page exceeds portable limits. Use fewer panels or smaller input files.",
    )
    write_payload(
        path, {**blobs, "comparison.json": body},
        verify_project=any(panel.chart.page in (11, 12) for panel in doc.panels),
    )


def reopen_composition(z, d):
    page = Page(**d["page"])
    items = d["panels"]
    require(isinstance(items, list) and 1 <= len(items) <= 6)
    cache = {}
    panels = []
    rebuilt = []
    for item in items:
        paths = item["files"]
        require(
            isinstance(paths, list)
            and 1 <= len(paths) <= 64
            and paths == sorted(set(paths))
        )
        for path in paths:
            require(path.startswith("data/") and path.endswith(".csv"))
            if path not in cache:
                cache[path] = z.read(path)
        subset = Sources({k: cache[k] for k in paths})
        _, info, chart = reconstruct(subset, item["plot"])
        panels.append(Panel(chart, info.design, item["mode"]))
        # reconstruct has already replayed the fit, checked the full input
        # recipe, and matched the plotted series. A new save may upgrade old
        # width presets. Comparing that new format to the old one would reject
        # a valid UX-16 page or require guessing an unlabelled unit on open.
        source = item["plot"]["source"]
        stats = source.get("study", {}) if chart.page == 12 else source
        if chart.page in (11, 12) and stats.get("format") == "hds.statistics/3":
            recipe = manifest(chart, info.design, source)
            files = [f"data/{chart.source.src.digest}.csv"]
        else:
            recipe, blobs = describe(chart, info.design)
            files = sorted(blobs)
        rebuilt.append({"mode": item["mode"], "plot": recipe, "files": files})
    require(
        set(z.namelist()) == set(cache) | {"comparison.json"},
        "Unexpected project files.",
    )
    doc = Composition(tuple(panels), page).check()
    require(
        json.loads(encoded({"format": FORMAT, "page": asdict(page), "panels": rebuilt})) == d,
        "Panel definitions or source results differ on reopen.",
    )
    return [], doc


def lower_csv(path, series):
    with path.open("w", newline="", encoding="utf8") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "series",
                "reference_series",
                "source_row",
                "reference_row",
                "x",
                "y",
                "reference_y",
                "value",
                "status",
            ]
        )
        for a in series:
            for i, row in enumerate(a.rows):
                out.writerow(
                    [
                        a.index + 1,
                        a.ref + 1,
                        row + 1,
                        a.refrows[i] + 1 if a.refrows[i] >= 0 else "",
                        a.x[i],
                        a.y[i],
                        finite(a.reference[i]),
                        finite(a.value[i]),
                        a.state[i],
                    ]
                )


def export_composition(doc, parent):
    stamp = datetime.now(UTC)
    folder = Path(
        tempfile.mkdtemp(
            dir=parent, prefix=stamp.strftime("HDS-composer-%Y%m%d-%H%M%S-")
        )
    )
    try:
        fig, plots = draw(doc)
        for suffix in ("pdf", "svg", "png"):
            fig.savefig(
                folder / f"composition.{suffix}", dpi=doc.page.dpi, facecolor="white"
            )
        meta, _ = content(doc)
        meta.update(
            application="HEP Data Studio / HDS-1.0.0",
            utc=stamp.isoformat(),
            mm=doc.page.mm,
            units="Original numeric units. One-based series and CSV row numbers. Lower plots use linear Y, exact X for Curves and source pairs for Match. No interpolation or propagation of uncertainties.",
        )
        for i, (panel, plot, info) in enumerate(
            zip(doc.panels, plots, meta["panels"], strict=True)
        ):
            dest = folder / ("panel-" + chr(97 + i))
            dest.mkdir()
            c = panel.chart
            info.update(
                folder=dest.name,
                main=[plot.axes.get_xlim(), plot.axes.get_ylim()],
                source_view=c.kind,
                plotted=[len(a.x) for a in c.layers],
                series=[a.label for a in c.layers],
                log=[c.logx, c.logy],
            )
            if c.page == 3:
                from .spectrum import measure

                info.update(
                    selected_rows=len(c.source.ids),
                    in_range=measure(c.source).n,
                    unit="bins",
                )
            else:
                info.update(unit="drawable source rows")
            if c.page == 11:
                info.update(
                    unit="statistical observations and model samples", pulls=c.has_pulls
                )
                if c.has_pulls:
                    info.update(
                        lower=[plot.lower.get_xlim(), plot.lower.get_ylim()],
                        operation="signed Poisson deviance residual"
                        if c.statistics.spec.poisson
                        else "(Y - model) / fit_sigma",
                    )
            if plot.data:
                info.update(
                    lower=[plot.lower.get_xlim(), plot.lower.get_ylim()],
                    operation="Y / reference"
                    if panel.mode == "Ratio"
                    else "Y - reference",
                    reference_series=plot.data[0].ref + 1,
                    comparable=sum(int((q.state == "ok").sum()) for q in plot.data),
                )
                lower_csv(dest / "comparison.csv", plot.data)
            tables(c, panel.design, dest, plot.grid, plot.levels, info)
        fig.clear()
        (folder / "composition.json").write_bytes(encoded(meta))
        return folder
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
