# SPDX-License-Identifier: GPL-3.0-only
"""Studio projects store the original source recipe. Only JSON and CSV are read."""

import csv
import hashlib
import json
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from . import project
from .figure_spec import intervals, number
from .project import MAX_BYTES, require
from .studio_data import prepare
from .studio_render import render
from .studio_spec import Design, layout, template

VERSION = "hds.plot/1"


@dataclass
class OpenFigure:
    page: int
    board: object
    split: str | None
    design: Design


def encoded(d):
    return json.dumps(d, allow_nan=False, ensure_ascii=False, indent=2).encode()


def origin(c):
    s = c.source
    if c.page == 18:
        from .relationship_io import manifest

        return manifest(s, c.analysis), {f"data/{s.src.digest}.csv": s.src.original}
    if c.page == 17:
        from .distribution_io import manifest

        return manifest(s), {
            f"data/{t.src.digest}.csv": t.src.original for t in (s, *s.comparisons)
        }
    if c.page in (4, 5, 6):
        payload = project.pack(s) if c.page == 4 else project.scan_payload(s)
        return json.loads(payload.pop("comparison.json")), payload
    if c.page == 7:
        return s.metadata(), {
            f"data/{src.digest}.csv": src.original for src in (s.a, s.b)
        }
    if c.page == 12:
        from .press import origin as profile_origin

        data = profile_origin(c)
    elif c.page == 11:
        from .stat_io import definition

        data = definition(s, c.statistics)
    elif c.page == 8:
        from .region_io import manifest

        data = manifest(s)
    else:
        data = {
            "format": "hds.single/1",
            "source": project.record(s),
            "view": c.view,
            "hist": asdict(s.hist) if c.page == 3 else None,
        }
    return data, {f"data/{s.src.digest}.csv": s.src.original}


def manifest(c, d, source):
    from .press import Art

    design = asdict(d)
    if d.art == Art():
        design.pop("art")
    return {
        "format": VERSION,
        "page": c.page,
        "split": c.split,
        "source": source,
        "design": design,
        "plotted": [len(a.x) for a in c.layers],
    }


def save_studio(c, d, path):
    d.validate(c)
    source, blob = origin(c)
    for key, data in blob.items():
        require(
            key == f"data/{hashlib.sha256(data).hexdigest()}.csv",
            "Source bytes have changed.",
        )
    raw = encoded(manifest(c, d, source))
    require(
        len(raw) <= 4 * 1024**2
        and len(raw) + sum(map(len, blob.values())) <= MAX_BYTES,
        "Plot project too large.",
    )
    project.write_payload(
        path, {**blob, "comparison.json": raw}, verify_project=c.page in (11, 12)
    )


def read_single(z, src, page):
    from .spectrum import Spec

    s = project.read_source(z, src["source"], {})
    require(set(z.namelist()) == {"comparison.json", f"data/{s.src.digest}.csv"})
    s.page = page
    if page == 3:
        s.hist = Spec(**src["hist"])
        require(
            s.hist.field in s.src.numeric.columns
            and all(
                type(getattr(s.hist, k)) is bool
                for k in ("closed", "grid", "log_y", "custom")
            )
        )
    elif src["view"] is not None:
        v = src["view"]
        require(len(v) == 2)
        for q, log in zip(v, (s.logx, s.logy), strict=True):
            require(
                len(q) == 2
                and all(number(x) for x in q)
                and q[0] < q[1]
                and (not log or q[0] > 0)
            )
        s.view = tuple(tuple(u) for u in v)
    return [s], None


def reconstruct(z, d):
    page = d["page"]
    formats = {
        18: ("hds.relationship/1",),
        17: ("hds.distribution/1",),
        12: ("hds.profileplot/1",),
        11: project.STAT_FORMATS,
        0: ("hds.single/1",),
        3: ("hds.single/1",),
        4: ("hds.comparison/1", "hds.comparison/2"),
        5: ("hds.scan/1", "hds.scan/2"),
        6: ("hds.observables/1",),
        7: ("hds.match/1",),
        8: ("hds.regions/1",),
    }
    require(
        type(page) is int
        and page in formats
        and d["source"]["format"] in formats[page],
        "Invalid source view.",
    )
    src = d["source"]
    if page == 12:
        from .press import reopen as profile_read

        studies, board = profile_read(z, src)
    else:
        studies, board = (
            read_single(z, src, page) if page in (0, 3) else project.decode(z, src)
        )
    obj = studies[0]
    if page == 4:
        obj = board
    if page == 7:
        from .matching import Match

        obj = Match(studies[0].src, studies[1].src, board)
    c = prepare(page, obj, d["split"])
    style = layout(d["design"]).validate(c)
    require(
        json.loads(encoded(manifest(c, style, src))) == d,
        "The saved plot does not reproduce its series counts.",
    )
    return studies, OpenFigure(page, board, c.split, style), c


def reopen(z, d):
    studies, info, c = reconstruct(z, d)
    fig, *_ = render(c, info.design)
    fig.clear()
    return studies, info


def finite(v):
    return float(v) if np.isfinite(v) else ""


def tabulate(c, folder):
    if c.page == 3:
        from .spectrum import measure

        hist = measure(c.source)
        with (folder / "bins.csv").open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(["bin", "low", "high", "count", "height"])
            for i, n in enumerate(hist.counts):
                w.writerow([i + 1, *hist.spec.edges[i : i + 2], n, hist.heights[i]])
        with (folder / "rows.csv").open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(["source_row", "status", "bin"])
            for row, k in zip(c.source.ids, hist.slots, strict=True):
                w.writerow(
                    [
                        row + 1,
                        hist.classification(k),
                        k + 1 if 0 <= k < len(hist.counts) else "",
                    ]
                )
        return
    with (folder / "points.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "series",
                "source_row",
                "paired_row",
                "x",
                "y",
                "colour",
                "ratio",
                "segment",
                "lower",
                "upper",
            ]
        )
        for j, a in enumerate(c.layers, 1):
            t = a.trace
            err = intervals(t, c.source) if t else None
            for i, row in enumerate(a.rows):
                k = t.order[i] if t else None
                valid = err is not None and err.valid[k]
                w.writerow(
                    [
                        j,
                        row + 1,
                        a.paired[i] + 1 if a.paired is not None else "",
                        a.x[i],
                        a.y[i],
                        a.z[i] if a.z is not None else "",
                        finite(a.ratio[i]) if a.ratio is not None else "",
                        t.segment[k] if t else "",
                        err.lo[k] if valid else "",
                        err.hi[k] if valid else "",
                    ]
                )


def tables(c, d, target, g, levels, info):
    if c.page == 18:
        from .relationship_io import tables as write_relationship

        write_relationship(c.source, c.analysis, target)
    elif c.page == 17:
        from .distribution_io import tables as write_distribution

        write_distribution(c.source, c.analysis, target)
        info["units"] = (
            "Per-population row membership. See analysis.json and values.csv for computed quantities."
        )
    elif c.page == 11:
        from .stat_io import save_tables

        info["statistics"] = save_tables(c, target)
    elif c.page != 12:
        tabulate(c, target)
    from .press import tables as write_art

    write_art(c, d, target, info)
    if g is not None:
        info["counts"] = {
            "scope": g.scope,
            "rows": int(g.counts.sum()),
            "levels": levels,
            "unit": "unweighted rows per cell",
            "rule": "Left inclusive, final edge included. Contours interpolate counts at bin centres. No confidence coverage.",
        }
        with (target / "cells.csv").open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(["x_low", "x_high", "y_low", "y_high", "count"])
            for j, i in np.ndindex(g.counts.shape):
                w.writerow([*g.x[i : i + 2], *g.y[j : j + 2], g.counts[j, i]])
    (target / "style.json").write_bytes(encoded(template(d)))
    (target / "figure.json").write_bytes(encoded(info))


def export_studio(c, d, parent):
    stamp = datetime.now(UTC)
    target = Path(
        tempfile.mkdtemp(dir=parent, prefix=stamp.strftime("HDS-plot-%Y%m%d-%H%M%S-"))
    )
    try:
        fig, bounds, g, levels = render(c, d)
        for suffix in ("pdf", "svg", "png"):
            fig.savefig(target / f"figure.{suffix}", dpi=d.paper.dpi, facecolor="white")
        info = manifest(c, d, origin(c)[0])
        info.update(
            application="HEP Data Studio / HDS-1.0.0",
            utc=stamp.isoformat(),
            view=c.kind,
            series=[a.label for a in c.layers],
            log=[c.logx, c.logy],
            legend_bounds=bounds,
            axes=[(ax.get_xlim(), ax.get_ylim()) for ax in fig.axes],
            units="Physical source coordinates. Row numbers are one-based. Histograms are indexed by bin.",
        )
        fig.clear()
        tables(c, d, target, g, levels, info)
        return target
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
