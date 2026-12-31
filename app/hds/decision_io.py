# SPDX-License-Identifier: GPL-3.0-only
"""Decision projects retain the study and each local input. No external file during replay."""

import csv
import io
import json
import shutil
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from .constraint_io import encode, hdms, sha
from .constraints import Config, Test
from .data import EXAMPLES, Study, load, read_csv
from .decisions import (
    STATES,
    Decisions,
    Mapping,
    Plan,
    Reference,
    coord,
    geometry,
    initial,
    label,
)
from .hepdata import Slice, as_csv, read_file
from .project import MAX_BYTES, read_source, record, require, write_payload

FORMAT = "hds.decisions/1"
MENU = (
    ("si", "HDMS · direct detection"),
    ("cross", "HDMS · local LZ table"),
    ("logic", "Combined selection · synthetic"),
    ("bins", "Binned limit · synthetic"),
    ("band", "Error component · synthetic"),
    ("polygon", "Polygon with hole · synthetic"),
)


def from_hdms(path=None, *, payload=None):
    s = hdms(path, payload=payload)
    s.decisions = initial(s)
    s.page = 19
    return s


def example(key="si"):
    base = EXAMPLES / "decisions"

    def ref(file, sel, m):
        name, raw, _ = read_file(base / file)
        return Reference(name, raw, sel, m)

    if key in ("si", "cross"):
        s = from_hdms()
        if key == "cross":
            t = s.decisions.rules[0]
            r = ref(
                "LZ_local.yaml",
                Slice(),
                Mapping(
                    "LZ · log-log",
                    t.x,
                    t.y,
                    t.xu,
                    t.yu,
                    "GeV",
                    "cm²",
                    t.curve.ref,
                    mode="Log-log",
                    weight=t.weight,
                    gate=t.gate,
                    note="Same 26 local SI nodes. Interpolation comparison only.",
                ),
            )
            s.decisions = replace(
                s.decisions,
                rules=(t, r),
                expression="A AND B",
                view="Boundary",
                focus=1,
            )
        return s
    s = Study(load(base / "grid.csv"))

    def model(title, kind, **kw):
        return Mapping(
            title,
            "mass_GeV",
            "rate_pb",
            "GeV",
            "pb",
            "GeV",
            "pb",
            "HDS-23 · synthetic teaching grid",
            kind,
            **kw,
        )

    a = ref(
        "bins.yaml",
        Slice(fixed=((1, '"01"'),)),
        model("Binned ceiling", "Upper limit", mode="Bins"),
    )
    b = ref(
        "response.json", Slice(error="model"), model("Model envelope", "Inside band")
    )
    c = ref("veto.yaml", Slice(), model("Veto region", "Inside polygon"))
    if key == "logic":
        s.decisions = Plan((a, b, c), "A AND B AND NOT C", s.x, s.y)
    else:
        r = {"bins": a, "band": b, "polygon": c}[key]
        s.decisions = Plan((r,), "A", s.x, s.y, view="Boundary")
    s.page = 19
    return s


def serialize(t):
    if isinstance(t, Test):
        return {"test": asdict(t)}
    return {
        "filename": t.file,
        "sha256": t.digest,
        "slice": asdict(t.selection),
        "mapping": asdict(t.mapping),
    }


def manifest(s, a):
    c = a.cfg
    return {
        "format": FORMAT,
        "source": record(s),
        "config": {
            **{k: v for k, v in vars(c).items() if k != "rules"},
            "rules": [serialize(r) for r in c.rules],
        },
        "audit": a.audit(),
        "semantics": "Pass, Fail, Unknown. AND with Fail gives Fail. OR with Pass gives Pass. NOT leaves Unknown unchanged. Pointwise predicates only, no joint confidence level.",
        "geometry": "Interpolated segments never cross missing values. Bins are left closed, right open, except the final right edge. Polygon rings use linear physical coordinates. The first ring is the shell, later rings are holes.",
    }


def save(s, path, a=None):
    a = a or Decisions(s, s.decisions)
    doc = encode(manifest(s, a))
    src = s.src
    require(
        src.original and sha(src.original) == src.digest, "Original data unavailable."
    )
    blobs = {"comparison.json": doc, f"data/{src.digest}.csv": src.original}
    for t in a.cfg.rules:
        if isinstance(t, Reference):
            blobs["tables/" + t.digest] = t.raw
    require(
        len(doc) <= 4 * 1024**2 and sum(map(len, blobs.values())) <= MAX_BYTES,
        "Project too large.",
    )
    write_payload(path, blobs)


def reopen(z, d):
    s = read_source(z, d["source"], {})
    names = {"comparison.json", f"data/{s.src.digest}.csv"}
    c = d["config"]
    rules = []
    require(1 <= len(c["rules"]) <= 8)
    for obj in c["rules"]:
        if "test" in obj:
            t = Config.unpack(
                {"px": c["px"], "py": c["py"], "tests": [obj["test"]]}
            ).tests[0]
            require(t.enabled)
            rules.append(t)
        else:
            file = "tables/" + obj["sha256"]
            names.add(file)
            b = z.read(file)
            require(sha(b) == obj["sha256"], "Changed table bytes.")
            sel = obj["slice"]
            m = obj["mapping"]
            rules.append(
                Reference(
                    obj["filename"],
                    b,
                    Slice(
                        **{**sel, "fixed": tuple(tuple(pair) for pair in sel["fixed"])}
                    ),
                    Mapping(**{**m, "window": tuple(m["window"])}),
                )
            )
    require(set(z.namelist()) == names)
    s.decisions = Plan(**{**c, "rules": tuple(rules)})
    s.page = 19
    a = Decisions(s, s.decisions)
    require(
        encode(manifest(s, a)) == encode(d), "The source, mapping or decisions changed."
    )
    return [s], None


def format_value(x):
    return float(x) if np.isfinite(x) else ""


def result_rows(s, a):
    names = list(s.src.raw.columns)
    for key in (
        "hds_source_row",
        "hds_decision",
        "hds_partial",
        "hds_source_sha256",
        "hds_audit_sha256",
    ):
        while key in names:
            key = "_" + key
        names.append(key)
    yield names
    proof = a.audit()["decisions_sha256"]
    for i, j in enumerate(a.rows):
        yield [
            *s.src.raw.row(int(j)),
            int(j) + 1,
            STATES[a.joint[i]],
            int(a.partial[i]),
            s.src.digest,
            proof,
        ]


def passing(s, a):
    require(a.summary[0], "No rows pass this expression.")
    out = io.StringIO()
    w = csv.writer(out)
    for i, row in enumerate(result_rows(s, a)):
        if i == 0 or row[-4] == "Pass":
            w.writerow(row)
    t = Study(read_csv(Path("Pass_" + s.src.path.name), out.getvalue().encode()))
    if {a.cfg.px, a.cfg.py} <= set(t.src.numeric.columns):
        t.x, t.y, t.logx, t.logy = a.cfg.px, a.cfg.py, a.cfg.logx, a.cfg.logy
    t.page = 1
    t.refresh()
    return t


def export(s, dest):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from .decision_plot import draw

    a = Decisions(s, s.decisions)
    out = Path(tempfile.mkdtemp(prefix=".hds-", dir=dest))
    try:
        save(s, out / "decisions.hds", a)
        (out / "decisions.json").write_bytes(encode(manifest(s, a)))
        with (
            (out / "selected.csv").open("w", newline="", encoding="utf8") as fp,
            (out / "passing.csv").open("w", newline="", encoding="utf8") as gp,
        ):
            left, right = csv.writer(fp), csv.writer(gp)
            for i, row in enumerate(result_rows(s, a)):
                left.writerow(row)
                if not i or row[-4] == "Pass":
                    right.writerow(row)
        with (out / "trace.csv").open("w", newline="", encoding="utf8") as fp:
            w = csv.writer(fp)
            w.writerow(
                [
                    "source_row",
                    "decision",
                    "resolved_with_unknown",
                    *[n.text for n in a.trace],
                ]
            )
            for j, row in enumerate(a.rows):
                w.writerow(
                    [
                        row + 1,
                        STATES[a.joint[j]],
                        int(a.partial[j]),
                        *[STATES[v[j]] for v in a.trace.values()],
                    ]
                )
        with (out / "operands.csv").open("w", newline="", encoding="utf8") as fp:
            w = csv.writer(fp)
            w.writerow(
                [
                    "source_row",
                    "rule",
                    "used",
                    "name",
                    "decision",
                    "reason",
                    "x",
                    "x_unit",
                    "y",
                    "y_unit",
                    "lower",
                    "upper",
                    "on_boundary",
                    "segment",
                ]
            )
            for k, r in a.results.items():
                t = r.rule
                _x, _y, xu, yu = coord(t)
                if isinstance(t, Reference):
                    tab = t.table
                    sel = t.selection
                    meta = {
                        "table": tab.kind,
                        "metadata": tab.meta,
                        "x": tab.xs[sel.x].title,
                        "y": tab.ys[sel.y].title,
                        "fixed": [
                            {"axis": tab.xs[i].title, "value": json.loads(v)}
                            for i, v in sel.fixed
                        ],
                        "qualifiers": tab.ys[sel.y].qualifiers,
                        **serialize(t),
                    }
                    if sel.second >= 0:
                        meta.update(
                            upper_variable=tab.ys[sel.second].title,
                            upper_qualifiers=tab.ys[sel.second].qualifiers,
                        )
                    (out / f"{k}-source{Path(t.file).suffix.lower()}").write_bytes(
                        t.raw
                    )
                    (out / f"{k}-slice.csv").write_bytes(as_csv(geometry(t)[0]))
                    (out / f"{k}-metadata.json").write_bytes(encode(meta))
                for j, row in enumerate(a.rows):
                    w.writerow(
                        [
                            row + 1,
                            k,
                            int(k in a.used),
                            label(t),
                            STATES[r.state[j]],
                            r.why(j),
                            format_value(r.x[j]),
                            xu,
                            format_value(r.y[j]),
                            yu,
                            format_value(r.low[j]),
                            format_value(r.high[j]),
                            int(r.edge[j]),
                            r.segment[j] or "",
                        ]
                    )
        for view, key in (
            ("Parameter map", "map"),
            ("Boundary", "boundary"),
            ("Logic tree", "logic"),
        ):
            fig = Figure(figsize=(8.7, 5.3), layout="constrained")
            FigureCanvasAgg(fig)
            draw(fig, a, view, False)
            for suffix in ("pdf", "svg", "png"):
                fig.savefig(out / f"{key}.{suffix}", dpi=180)
            fig.clear()
        target = out.with_name("HDS-decisions-" + out.name[5:])
        out.rename(target)
        return target
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
