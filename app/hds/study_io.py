# SPDX-License-Identifier: GPL-3.0-only
"""One source study with replayable analyses and explicitly separate editor drafts."""

import hashlib
import json
import tempfile
from copy import copy
from dataclasses import asdict, fields
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from . import project
from .expressions import Formula
from .project import require
from .quantities import LegacyWidth, WidthPreset, unpack
from .statistics import MODELS, NONE, Limit, labels

FORMAT = "hds.study/1"
PAGES = (0, 1, 2, 3, 5, 6, 8, 11, 12, 13, 14, 15, 16, 17, 18, 19)
COMPONENTS = {
    "table": (("hds.data/2",), ()),
    "analysis": (project.STAT_FORMATS, ("fit", "fit_quantities")),
    "observables": (("hds.observables/1",), ("scan", "active_formula", "preview_axis", "preview_log", "preview_ref")),
    "regions": (("hds.regions/1",), ("regions",)),
    "constraints": (("hds.constraints/1",), ("constraints",)),
    "robustness": (("hds.robustness/1",), ("robustness",)),
    "adaptive": (("hds.adaptive/1",), ("adaptive",)),
    "campaign": (("hds.campaign/1",), ("campaign",)),
    "distribution": (("hds.distribution/1",), ("distribution", "comparisons")),
    "relationship": (("hds.relationship/1",), ("relationship",)),
    "decisions": (("hds.decisions/1",), ("decisions",)),
}


def previews(s):
    return {m: t for m, t in s.quantity_drafts.items() if t[0] is not None or any(t[1:4])}


def has_draft(s):
    return bool(s.pending_edits or s.formula_draft or previews(s))


def encode(x):
    return json.dumps(x, default=asdict, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def quantity_row(t):
    return {"legacy": isinstance(t, LegacyWidth), "row": asdict(t)}


def drafts(s):
    return {
        "editors": {str(k): v for k, v in s.pending_edits.items()},
        "observable": s.formula_draft,
        "quantities": {
            m: [*row[:4], quantity_row(row[4]) if len(row) == 5 and row[4] else None]
            for m, row in previews(s).items()
        },
    }


def text(v):
    require(isinstance(v, str) and len(v) <= 32767 and "\0" not in v, "Invalid draft text.")
    return v


def editor(k, raw):
    # Never allow project-supplied field names to be used for arbitrary setattr.
    from .distributions import Settings, VIEWS as dist_views
    from .relationships import Recipe, VIEWS as rel_views

    if k == 19:
        return text(raw)
    require(type(raw) is dict)
    if k in (17, 18):
        cls, views = (Settings, dist_views) if k == 17 else (Recipe, rel_views)
        require(set(raw) == {f.name for f in fields(cls)} and raw["view"] in views)
        for f in fields(cls):
            if f.type is bool:
                require(type(raw[f.name]) is bool)
            else:
                text(raw[f.name])
        return cls(**raw)
    require(k in (11, 12))
    if k == 11:
        strings = "bins lo hi fitlo fithi last_model".split()
        indices = "kind x y weight minus plus errors stat_method model degree conf".split()
        flags = "closed band pulls".split()
        extra = ["rules", "candidates", "original_edges"]
    else:
        strings = "centre error toys seed".split()
        indices = "x y mesh span aux".split()
        flags, extra = [], []
    require(set(raw) == set(strings + indices + flags + extra), "Unexpected draft control.")
    out = raw.copy()
    for name in strings:
        text(out[name])
    for name in flags:
        require(type(out[name]) is bool)
    for name in indices:
        require(type(out[name]) is int and -1 <= out[name] < 1000000)
    if k == 11:
        import math
        require(all(type(raw[f]) is list for f in extra))
        require(raw["last_model"] in MODELS and all(m in MODELS for m in raw["candidates"]))
        out["rules"] = tuple(Limit(**v) for v in raw["rules"])
        for rule in out["rules"]:
            text(rule.name)
            rule.check()
        out["candidates"] = tuple(raw["candidates"])
        out["original_edges"] = tuple(raw["original_edges"])
        require(all(type(v) in (int, float) and math.isfinite(v) for v in out["original_edges"]))
    return out


def restore_quantity(v, model):
    require(type(v) is dict and set(v) == {"legacy", "row"} and type(v["legacy"]) is bool)
    # Inactive models are checked against their own symbols, never evaluated here.
    r = SimpleNamespace(fitted=True, names=labels(model, 4), spec=SimpleNamespace(x=""))
    row = v["row"]
    require(type(row) is dict and all(isinstance(a, str) for a in row.values()))
    r.spec.x = row.get("input_column", "")
    q, = unpack([row], r, legacy=v["legacy"])
    require(quantity_row(q) == v)
    return q


def restore_drafts(s, d):
    require(type(d) is dict and set(d) == {"editors", "observable", "quantities"})
    require(type(d["editors"]) is dict and type(d["quantities"]) is dict)
    for key, raw in d["editors"].items():
        require(key in ("11", "12", "17", "18", "19"))
        s.pending_edits[int(key)] = editor(int(key), raw)
    if d["observable"] is not None:
        require(all(isinstance(v, str) for v in d["observable"].values()))
        s.formula_draft = Formula(**d["observable"])
    for model, v in d["quantities"].items():
        require(model in MODELS and model != NONE and type(v) is list and len(v) == 5)
        i, name, expression, unit, binding = v
        require(i is None or (type(i) is int and 0 <= i < len(s.fit_quantities.get(model, ()))))
        q = restore_quantity(binding, model) if binding is not None else None
        require(q is None or isinstance(q, (WidthPreset, LegacyWidth)))
        s.quantity_drafts[model] = (i, text(name), text(expression), text(unit), q)
    require(json.loads(encode(drafts(s))) == d, "Draft did not reproduce.")


class Part:
    """Expose only the files declared by this individual analysis."""

    def __init__(self, data):
        self.data = data

    def namelist(self):
        return ["comparison.json", *self.data]

    def read(self, key):
        return self.data[key]


def analyses(s, tmp):
    from . import (adaptive_io, campaign_io, constraint_io, decision_io, distribution_io,
                   relationship_io, robust_io, table_data, stat_io, region_io)
    from .statistics import fit

    def capture(save, obj=s):
        save(obj, tmp)
        with ZipFile(tmp) as z:
            return {name: z.read(name) for name in z.namelist()}

    yield "table", capture(table_data.save_table)
    if s.fit is not None:
        yield "analysis", {"comparison.json": encode(stat_io.definition(s, fit(s, s.fit))),
                           f"data/{s.src.digest}.csv": s.src.original}
    if s.scan is not None or s.active_formula or s.preview_axis or s.page == 6:
        clone = copy(s)
        clone.page = 6
        yield "observables", project.scan_payload(clone)
    if s.regions is not None:
        yield "regions", capture(region_io.save_regions)
    if s.constraints is not None and s.constraints.tests:
        yield "constraints", capture(constraint_io.save)
    for key, module in (("robustness", robust_io), ("adaptive", adaptive_io),
                        ("distribution", distribution_io), ("relationship", relationship_io)):
        if getattr(s, key) is not None:
            yield key, capture(module.save)
    if s.decisions and s.decisions.rules:
        yield "decisions", capture(decision_io.save)
    if s.campaign is not None:
        yield "campaign", capture(campaign_io.save, s.campaign)


def save(study, path, *, keep=False):
    """Capture the last committed settings separately from any unfinished input."""
    require(keep or not has_draft(study), "Finish or keep pending edits before saving.")
    s = copy(study)
    s.pending_edits = {}
    s.quantity_drafts = {}
    s.formula_draft = None
    meta = {
        "format": FORMAT, "parts": {}, "page": s.page if s.page in PAGES else 1,
        "fit_tab": s.fit_tab, "excluded": s.excluded_style,
        "profile": asdict(s.profile) if s.profile is not None else None,
        "inactive": {m: [quantity_row(t) for t in entries] for m, entries in s.fit_quantities.items()
                     if entries and (not s.fit or m != s.fit.model)},
        "drafts": drafts(study) if keep else None,
    }
    payload = {}
    with tempfile.TemporaryDirectory(prefix="hds-study-") as td:
        for key, data in analyses(s, Path(td) / "part.hds"):
            recipe = json.loads(data.pop("comparison.json"))
            files = {}
            for name, blob in data.items():
                digest = "assets/" + hashlib.sha256(blob).hexdigest()
                payload.setdefault(digest, blob)
                files[name] = digest
            meta["parts"][key] = {"recipe": recipe, "files": files}
    payload["comparison.json"] = encode(meta)
    require(len(payload) <= 65 and len(payload["comparison.json"]) <= 4 * 1024**2
            and sum(map(len, payload.values())) <= project.MAX_BYTES, "Study exceeds portable limits.")
    project.write_payload(path, payload, verify_project=True)


def reopen(z, d):
    require(set(d) == {"format", "parts", "page", "drafts", "fit_tab", "profile", "inactive", "excluded"})
    parts = d["parts"]
    require(type(parts) is dict and "table" in parts and set(parts) <= COMPONENTS.keys())
    cache = {}
    for key in z.namelist():
        if key != "comparison.json":
            b = z.read(key)
            require(key == "assets/" + hashlib.sha256(b).hexdigest(), "Study data changed.")
            cache[key] = b
    used = set()
    s = None
    for key, (formats, attrs) in COMPONENTS.items():
        if key not in parts:
            continue
        part = parts[key]
        require(set(part) == {"recipe", "files"} and part["recipe"]["format"] in formats)
        files = part["files"]
        require(type(files) is dict and "comparison.json" not in files and len(files) <= 64)
        used.update(files.values())
        source = Part({name: cache[ref] for name, ref in files.items()})
        (item,), board = project.decode(source, part["recipe"])
        require(board is None)
        if s is None:
            s = item
        else:
            require(item.src.digest == s.src.digest, "Analysis belongs to a different source.")
            if key == "analysis":
                require(encode(project.record(item)) == encode(project.record(s)), "Selection differs from fit.")
            for attr in attrs:
                setattr(s, attr, getattr(item, attr))
    require(used == set(cache))
    if d["profile"] is not None:
        from .profile import Plan
        require(s.fit is not None)
        s.profile = Plan(**d["profile"]).check(s.fit)
    require(type(d["inactive"]) is dict)
    for m, rows in d["inactive"].items():
        require(m in MODELS and m != NONE and (not s.fit or m != s.fit.model))
        require(type(rows) is list and 1 <= len(rows) <= 32)
        formulas = tuple(restore_quantity(row, m) for row in rows)
        require(len({t.name for t in formulas}) == len(formulas))
        s.fit_quantities[m] = formulas
    if d["drafts"] is not None:
        restore_drafts(s, d["drafts"])
    require(type(d["page"]) is int and d["page"] in PAGES)
    require(d["page"] in (1, 2) or s.src.numeric.width, "No numeric fields.")
    require(d["excluded"] in ("Hidden", "Gray", "Faded"))
    s.page = d["page"]
    s.fit_tab = text(d["fit_tab"])
    s.excluded_style = d["excluded"]
    return [s], None
