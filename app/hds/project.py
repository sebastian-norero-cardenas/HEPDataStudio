# SPDX-License-Identifier: GPL-3.0-only
"""Portable Curves comparisons. Data and plain JSON only, no external path resolution."""

import hashlib
import json
import os
import re
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from .curves import LINES, MARKERS, Board, Series, validate
from .data import OPS, Cut, Study
from .expressions import provenance, restore
from .figure_spec import Guide, Paper, Uncertainty, number, validate_design

FORMAT = "hds.comparison/1"
STAT_FORMATS = ("hds.statistics/1", "hds.statistics/2", "hds.statistics/3", "hds.statistics/4")
MAX_BYTES = 256 * 1024 * 1024


def require(condition, reason="Invalid comparison file."):
    if not condition:
        raise ValueError(reason)


def record(s):
    src = s.src
    return {
        "name": src.path.name,
        **src.settings(),
        "sha256": src.digest,
        **({"match": src.lineage} if src.lineage else {}),
        "cuts": [asdict(k) for k in s.cuts],
        **({"paused_cuts": [
            [i, asdict(c)] for i, (index, c) in enumerate(s.filter_rows()) if index is None
        ]} if s.paused_cuts else {}),
        "x": s.x,
        "y": s.y,
        "color": s.color,
        "logx": s.logx,
        "logy": s.logy,
        **({"observables": provenance(src)} if src.formulas else {}),
    }


def pack(board):
    require(0 < len(board.series) <= 64, "Add at least one series before saving.")
    validate_design(board)
    validate(board.series)
    require(
        len({c.name for c in board.series}) == len(board.series),
        "Use a distinct name for each series before saving.",
    )
    board.repair_ref()
    sources = []
    studies = {}
    payload = {}
    layers = []
    for c in board.series:
        s = c.study
        if id(s) not in studies:
            src = s.src
            require(
                src.original and hashlib.sha256(src.original).hexdigest() == src.digest,
                "Original source bytes unavailable.",
            )
            studies[id(s)] = len(sources)
            member = f"data/{src.digest}.csv"
            payload[member] = src.original
            sources.append(record(s))
        layers.append(
            {
                "study": studies[id(s)],
                "x": c.x,
                "y": c.y,
                "name": c.name,
                "color": c.color,
                "marker": c.marker,
                "line": c.line,
                "sort": c.sort,
                "group": c.group,
                "value": c.value,
                "visible": c.visible,
                "errors": asdict(c.errors),
                "legend": c.legend,
            }
        )
    ref = board.series.index(board.ref) if board.ref is not None else None
    spec = {
        "format": "hds.comparison/2"
        if any("observables" in rec for rec in sources)
        else FORMAT,
        "sources": sources,
        "layers": layers,
        "reference": ref,
        "title": board.title,
        "xlabel": board.xlabel,
        "ylabel": board.ylabel,
        "logx": board.logx,
        "logy": board.logy,
        "ratios": board.ratios,
        "grid": board.grid,
        "cursor": board.cursor,
        "view": board.view,
        "paper": asdict(board.paper),
        "guides": [asdict(g) for g in board.guides],
    }
    payload["comparison.json"] = json.dumps(
        spec, allow_nan=False, ensure_ascii=False, indent=2
    ).encode()
    require(
        sum(map(len, payload.values())) <= MAX_BYTES
        and len(payload["comparison.json"]) <= 4 * 1024**2,
        "Comparison too large for a portable file (256 MiB of source data and metadata).",
    )
    return payload


def save_project(board, path):
    write_payload(path, pack(board))


def save_scan(s, path):
    write_payload(path, scan_payload(s))


def scan_payload(s):
    src = s.src
    expr = s.page == 6
    require(
        (expr or s.scan is not None)
        and src.original
        and hashlib.sha256(src.original).hexdigest() == src.digest,
        "Missing source data or scan.",
    )
    if s.scan is not None:
        s.scan.check(s)
    data = {
        "format": "hds.observables/1"
        if expr
        else "hds.scan/2"
        if src.formulas
        else "hds.scan/1",
        "source": record(s),
        "scan": asdict(s.scan) if s.scan is not None else None,
        "focus": None if s.focus is None else int(s.focus),
    }
    if expr:
        data["preview"] = {
            "field": s.active_formula,
            "axis": s.preview_axis,
            "reference": s.preview_ref,
            "log": s.preview_log,
        }
    payload = {
        "comparison.json": json.dumps(
            data, ensure_ascii=False, allow_nan=False, indent=2
        ).encode(),
        f"data/{src.digest}.csv": src.original,
    }
    require(
        sum(map(len, payload.values())) <= MAX_BYTES
        and len(payload["comparison.json"]) <= 4 * 1024**2,
        "Scan exceeds portable project limits.",
    )
    return payload


def write_payload(path, payload, *, verify_project=False):
    """Keep the destination intact until all requested checks on the sibling file pass."""
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        work = Path(tmp.name)
    try:
        with ZipFile(work, "w", compression=ZIP_DEFLATED) as z:
            for key, blob in payload.items():
                z.writestr(key, blob)
        with ZipFile(work) as z:
            require(z.testzip() is None, "Cannot verify saved comparison.")
        if verify_project:
            # A sound ZIP may still contain an analysis the application cannot read.
            read_project(work)
        os.replace(work, path)
    finally:
        work.unlink(missing_ok=True)


def read_source(z, rec, cache):
    name, digest = rec["name"], rec["sha256"]
    require(
        isinstance(name, str)
        and name not in ("", ".", "..")
        and "/" not in name
        and "\0" not in name
    )
    require(re.fullmatch("[0-9a-f]{64}", digest))
    cache_key = (digest, json.dumps(rec.get("reader"), sort_keys=True))
    if cache_key not in cache:
        data = z.read(f"data/{digest}.csv")
        require(
            hashlib.sha256(data).hexdigest() == digest,
            "Source bytes do not match the recorded SHA-256.",
        )
        from .ingest import embedded

        cache[cache_key] = embedded(name, data, rec)
    from dataclasses import replace

    rev = rec.get("revision", 1)
    history = rec.get("history", [])
    require(type(rev) is int and type(history) is list and rev == 1 + len(history))
    for entry in history:
        require(
            isinstance(entry, dict)
            and isinstance(entry.get("name"), str)
            and isinstance(entry.get("sha256"), str)
            and re.fullmatch("[a-f0-9]{64}", entry["sha256"])
        )
    src = replace(
        cache[cache_key], path=Path(name), revision=rev, history=tuple(history)
    )
    if "match" in rec:
        require(
            rec["match"].get("format") == "hds.match/1"
            and rec["match"].get("output_rows") == src.size,
            "Invalid match provenance.",
        )
        src.lineage = rec["match"]
    if "observables" in rec:
        src = restore(src, rec["observables"])
    s = Study(src)
    for key in ("x", "y", "color"):
        require(
            rec[key] in src.numeric.columns
            or ((key != "y" or not src.numeric.width) and rec[key] is None)
        )
        setattr(s, key, rec[key])
    for key in ("logx", "logy"):
        require(type(rec[key]) is bool)
        setattr(s, key, rec[key])
    def read_cut(item):
        require(isinstance(item, dict))
        c = Cut(**item)
        require(
            c.name in src.numeric.columns
            and c.op in OPS
            and isinstance(c.text, str)
            and src.threshold(c) is not None
        )
        require(c.row is None or (type(c.row) is int and 1 <= c.row <= src.size))
        return c

    s.cuts = [read_cut(item) for item in rec["cuts"]]
    paused = rec.get("paused_cuts", [])
    require(isinstance(paused, list))
    validated = []
    last = -1
    for pair in paused:
        require(isinstance(pair, list) and len(pair) == 2)
        pos, item = pair
        require(type(pos) is int and last < pos <= len(s.cuts) + len(validated))
        validated.append((pos, read_cut(item)))
        last = pos
    s.paused_cuts = tuple(validated)
    s.refresh()
    return s


def read_project(path, *, review_polynomial=None):
    """Strict by default, with optional interactive recovery for a standalone UX-16 fit."""
    with ZipFile(path) as z:
        members = z.infolist()
        require(
            len(members) <= 65 and len({m.filename for m in members}) == len(members)
        )
        require(
            sum(m.file_size for m in members) <= MAX_BYTES
            and z.getinfo("comparison.json").file_size <= 4 * 1024**2
        )
        d = json.loads(z.read("comparison.json"))
        if review_polynomial is not None and d["format"] == "hds.statistics/3":
            from .stat_io import reopen

            return reopen(z, d, review_polynomial=review_polynomial)
        if d["format"] == "hds.composition/1":
            from .composer_io import reopen_composition

            return reopen_composition(z, d)
        if d["format"] == "hds.plot/1":
            from .studio_io import reopen

            return reopen(z, d)
        return decode(z, d)


def decode(z, d):
    if d["format"] == "hds.study/1":
        from .study_io import reopen
        return reopen(z, d)

    if d["format"] == "hds.decisions/1":
        from .decision_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.relationship/1":
        from .relationship_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.distribution/1":
        from .distribution_io import reopen

        return reopen(z, d)
    if d["format"] in ("hds.data/1", "hds.data/2"):
        from .table_data import reopen_table

        return reopen_table(z, d)
    if d["format"] == "hds.campaign/1":
        from .campaign_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.adaptive/1":
        from .adaptive_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.robustness/1":
        from .robust_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.constraints/1":
        from .constraint_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.inference/1":
        from .profile_io import reopen

        return reopen(z, d)
    if d["format"] in STAT_FORMATS:
        from .stat_io import reopen

        return reopen(z, d)
    if d["format"] == "hds.regions/1":
        from .region_io import reopen_regions

        return reopen_regions(z, d)
    if d["format"] == "hds.match/1":
        from .match_io import reopen

        return reopen(z, d)
    if d["format"] in ("hds.scan/1", "hds.scan/2", "hds.observables/1"):
        from .scans import Analysis, Scan

        expr = d["format"] == "hds.observables/1"
        s = read_source(z, d["source"], {})
        require(set(z.namelist()) == {"comparison.json", f"data/{s.src.digest}.csv"})
        if not expr:
            require(bool(s.src.formulas) == (d["format"] == "hds.scan/2"))
        spec = d["scan"]
        if spec is not None or not expr:
            spec = dict(spec)
            for k in ("fields", "logs"):
                spec[k] = tuple(spec[k])
            s.scan = Scan(**spec).check(s)
        row = d["focus"]
        require(row is None or (type(row) is int and row in s.ids))
        s.focus = row
        if expr:
            cfg = d["preview"]
            require(cfg["field"] is None or cfg["field"] in s.src.results)
            require(type(cfg["log"]) is bool)
            require(
                all(
                    cfg[k] is None or cfg[k] in s.src.numeric.columns
                    for k in ("axis", "reference")
                )
            )
            s.active_formula = cfg["field"]
            s.preview_axis = cfg["axis"]
            s.preview_ref = cfg["reference"]
            s.preview_log = cfg["log"]
            s.page = 6
        else:
            s.page = 5
            Analysis(s)
        return [s], None
    require(d["format"] in (FORMAT, "hds.comparison/2"), "Unknown comparison format.")
    require(
        any("observables" in rec for rec in d["sources"])
        == (d["format"] == "hds.comparison/2")
    )
    require(1 <= len(d["sources"]) <= len(d["layers"]) <= 64)
    cache = {}
    studies = [read_source(z, item, cache) for item in d["sources"]]
    require(
        set(z.namelist()) == {"comparison.json", *(f"data/{h}.csv" for h, _ in cache)}
    )
    board = Board()
    for key in ("title", "xlabel", "ylabel", "logx", "logy", "ratios", "grid"):
        require(type(d[key]) is type(getattr(board, key)))
        setattr(board, key, d[key])
    for layer in d["layers"]:
        layer = dict(layer)
        index = layer.pop("study")
        require(type(index) is int and 0 <= index < len(studies))
        layer["errors"] = Uncertainty(**layer["errors"])
        c = Series(studies[index], **layer)
        src = c.study.src
        require(c.x in src.numeric.columns and c.y in src.numeric.columns)
        require(
            c.marker in MARKERS
            and c.line in LINES
            and re.fullmatch("#[0-9a-fA-F]{6}", c.color)
        )
        require(
            isinstance(c.name, str)
            and c.name.strip()
            and c.name not in {t.name for t in board.series}
        )
        require(
            type(c.sort) is bool
            and type(c.visible) is bool
            and (c.line, c.marker) != ("Points", "None")
        )
        if c.group is not None:
            require(
                c.group in src.raw.columns
                and isinstance(c.value, str)
                and (src.raw[c.group] == c.value).any()
            )
        else:
            require(c.value is None)
        board.series.append(c)
    idx = d["reference"]
    if board.visible():
        require(
            type(idx) is int
            and 0 <= idx < len(board.series)
            and board.series[idx].visible
        )
        board.ref = board.series[idx]
    else:
        require(idx is None)
    require(not board.ratios or len(board.visible()) >= 2)
    board.paper = Paper(**d["paper"])
    board.guides = [Guide(**r) for r in d["guides"]]
    board.cursor = d["cursor"]
    require(board.cursor is None or number(board.cursor))
    if d["view"] is not None:
        require(len(d["view"]) == 2)
        for ends, log in zip(d["view"], (board.logx, board.logy), strict=True):
            require(
                len(ends) == 2
                and all(number(v) for v in ends)
                and ends[0] < ends[1]
                and (not log or ends[0] > 0)
            )
        board.view = tuple(tuple(ends) for ends in d["view"])
    validate(board.series)
    validate_design(board)
    return studies, board
