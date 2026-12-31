# SPDX-License-Identifier: GPL-3.0-only
"""Projection of rows for display. Never mutate the population or its row order."""

import csv
import hashlib
import io
import json
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import polars as pl

from .data import Study
from .expressions import derive


def view(s, settings):
    all_rows = settings.get("all", False)
    field = settings.get("field")
    sort = settings.get("sort")
    if field not in s.src.raw.columns:
        field = None
    if sort not in s.src.raw.columns:
        sort = None
    return {
        "all": bool(all_rows),
        "field": field,
        "exact": bool(settings.get("exact", False)),
        "query": str(settings.get("query", "")),
        "sort": sort,
        "desc": bool(settings.get("desc", False)),
    }


def ordered(s, settings=None):
    spec = view(s, s.table_view if settings is None else settings)
    ids = np.arange(s.src.size, dtype=np.int64) if spec["all"] else s.ids
    query = spec["query"]
    if query:
        keys = [spec["field"]] if spec["field"] else s.src.raw.columns
        hits = np.zeros(s.src.size, dtype=bool)
        for k in keys:
            a = s.src.raw[k]
            matches = (
                (a == query)
                if spec["exact"]
                else a.str.to_lowercase().str.contains(query.lower(), literal=True)
            )
            hits |= matches.fill_null(False).to_numpy()
        ids = ids[hits[ids]]
    name = spec["sort"]
    if name and len(ids):
        if name in s.src.integers:
            vals = s.src.integers[name]
        elif name in s.src.numeric.columns:
            vals = s.src.numeric[name].fill_nan(None)
        elif name in s.src.labels:
            vals = s.src.labels[name]
        else:
            vals = s.src.raw[name].replace("", None)
        idx = pl.DataFrame({"key": vals.gather(ids), "idx": ids}).sort(
            "key", descending=spec["desc"], nulls_last=True, maintain_order=True
        )["idx"]
        ids = idx.to_numpy()
    elif spec["desc"]:
        ids = ids[::-1]
    return ids


def rect(model, r0, c0, r1, c1):
    from PySide6.QtCore import Qt

    buf = io.StringIO(newline="")
    out = csv.writer(buf, delimiter="\t", lineterminator="\r\n")
    for r in range(r0, r1 + 1):
        out.writerow(
            model.data(model.index(r, c), Qt.UserRole) for c in range(c0, c1 + 1)
        )
    return buf.getvalue()[:-2]


def candidate(old, src, retain):
    """Build off-screen before exchanging the study. No mutation on failure."""
    if old is not None:
        entry = {
            "name": old.src.path.name,
            "sha256": old.src.digest,
            "rows": old.src.size,
            "columns": old.src.raw.width - len(old.src.formulas),
            "reader": old.src.recipe,
        }
        src = replace(
            src, revision=old.src.revision + 1, history=old.src.history + (entry,)
        )
        if retain:
            src = derive(src, old.src.formulas)
    s = Study(src)
    if old is not None and retain:
        if any(c.name not in src.numeric.columns for _, c in old.filter_rows()):
            raise ValueError("A filter field is missing or no longer numeric.")
        s.set_filter_rows(
            (i is not None, replace(c, row=None)) for i, c in old.filter_rows()
        )
        if (
            all(
                k is None or k in src.numeric.columns for k in (old.x, old.y, old.color)
            )
            and old.y is not None
        ):
            s.x, s.y, s.color = old.x, old.y, old.color
            s.logx, s.logy = old.logx, old.logy
        s.refresh()
    s.page = 1
    return s


def save_table(s, path, *, verify=False):
    from .project import MAX_BYTES, record, require, write_payload

    src = s.src
    require(
        src.original and hashlib.sha256(src.original).hexdigest() == src.digest,
        "Original source unavailable.",
    )
    meta = {
        "format": "hds.data/2",
        "source": record(s),
        "view": view(s, s.table_view),
        "focus": s.focus if s.focus is None else int(s.focus),
        "page": s.page if s.page in (0, 1, 2, 3) else 1,
        "plot": {
            "window": s.view,
            "size": s.size,
            "grid": s.grid,
            "last_hist": s.last_hist,
            "hist": asdict(s.hist) if s.hist else None,
        },
    }
    blob = json.dumps(meta, allow_nan=False, ensure_ascii=False, indent=2).encode()
    require(
        len(blob) <= 4 * 1024**2 and len(src.original) + len(blob) <= MAX_BYTES,
        "Data project exceeds the portable size limit.",
    )
    write_payload(
        path, {"comparison.json": blob, f"data/{src.digest}.csv": src.original},
        verify_project=verify,
    )


def reopen_table(z, d):
    from .project import read_source, require

    s = read_source(z, d["source"], {})
    require(set(z.namelist()) == {"comparison.json", f"data/{s.src.digest}.csv"})
    s.table_view = view(s, d["view"])
    require(
        s.table_view == d["view"]
        and all(type(s.table_view[k]) is bool for k in ("all", "desc", "exact"))
    )
    require(type(d["page"]) is int and d["page"] in (0, 1, 2, 3))
    s.page = d["page"]
    if d["format"] == "hds.data/2":
        from .spectrum import Spec

        v = d["plot"]
        require(
            type(v["size"]) is int
            and 1 <= v["size"] <= 7
            and type(v["grid"]) is bool
            and type(v["last_hist"]) is bool
        )
        s.size, s.grid, s.last_hist = v["size"], v["grid"], v["last_hist"]
        if v["hist"] is not None:
            s.hist = Spec(**v["hist"])
            require(
                s.hist.field in s.src.numeric.columns
                and all(
                    type(getattr(s.hist, k)) is bool
                    for k in ("closed", "grid", "log_y", "custom")
                )
            )
        require(not s.histogram_active or s.hist is not None)
        if v["window"] is not None:
            require(len(v["window"]) == 2)
            for lim, log in zip(v["window"], (s.logx, s.logy), strict=True):
                require(
                    len(lim) == 2
                    and all(type(x) in (float, int) and np.isfinite(x) for x in lim)
                    and lim[0] < lim[1]
                    and (not log or lim[0] > 0)
                )
            s.view = tuple(tuple(x) for x in v["window"])
    else:
        require(s.page != 3)
    row = d["focus"]
    require(row is None or (type(row) is int and row in s.ids))
    s.focus = row
    return [s], None


def export_view(s, target):
    spec = view(s, s.table_view)
    ids = ordered(s)
    chosen = np.zeros(s.src.size, dtype=bool)
    chosen[s.ids] = True
    with (Path(target) / "view.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(s.src.raw.columns)
        w.writerows(s.src.raw.row(int(i)) for i in ids)
    with (Path(target) / "view_rows.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["view_row", "source_row", "selected"])
        w.writerows((j, int(i) + 1, int(chosen[i])) for j, i in enumerate(ids, 1))
    return {**spec, "visible": len(ids)}
