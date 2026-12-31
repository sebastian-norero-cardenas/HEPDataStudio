# SPDX-License-Identifier: GPL-3.0-only
"""Portable, deterministic batches. Parameter tables contain inputs only."""

import csv
import io
import shutil
import tempfile
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

from . import robust_io
from .adaptive import NOM, VIEWS, Design, Recipe, initial, linked
from .constraint_io import encode, sha
from .constraints import Config
from .data import EXAMPLES, Study, load, number, read_csv
from .project import MAX_BYTES, read_source, record, require, write_payload
from .robustness import Plan, default

HCS = ("pt_min_gev", "abs_eta_max")
FORMAT = "hds.adaptive/1"


def csv_bytes(header, rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    w.writerows(rows)
    return out.getvalue().encode()


def collider():
    path = EXAMPLES / "CW_pares.csv"
    a = load(path)
    pt, eta, mass = (a.values(k) for k in ("pt_min_GeV", "abs_eta_max", "mass_GeV"))
    keep = (mass > 66) & (mass < 116)
    rows = [
        (x, y / 10, int((keep & (pt > x) & (eta < y / 10)).sum()), 66, 116, a.digest)
        for y in range(12, 31, 2)
        for x in range(12, 37, 2)
    ]
    b = csv_bytes(
        [*HCS, "pairs", "input.mass_min_gev", "input.mass_max_gev", "events_sha256"],
        rows,
    )
    s = Study(read_csv(Path("HCS_Dimuons.csv"), b))
    s.adaptive = Recipe(*HCS, "pairs", 20000.0, scenario=NOM, budget=8)
    s.page = 15
    return s


def example(kind="xe"):
    if kind == "hcs":
        return collider()
    s = robust_io.xenon() if kind == "xe" else robust_io.example()
    s.adaptive = initial(s)
    s.page = 15
    return s


def manifest(s, a):
    return {
        "format": FORMAT,
        "source": record(s),
        "settings": asdict(a.p),
        "plan": asdict(s.robustness or default(s)) if linked(s) else None,
        "constraints": asdict(s.constraints)
        if s.constraints and not s.xe and linked(s)
        else None,
        "xenon": {k: sha(v) for k, v in s.xe.raw.items()} if s.xe is not None else None,
        "audit": a.audit(),
        "scope": "Unevaluated proposals on sampled support. An edge brackets a change of decision. No interpolated label or confidence level.",
    }


def save(s, path):
    write_payload(path, pack_seed(s))


def pack_seed(s):
    a = Design(s, s.adaptive)
    data = encode(manifest(s, a))
    payload = {"comparison.json": data, f"data/{s.src.digest}.csv": s.src.original}
    if s.xe is not None:
        payload.update({"xe/" + k: v for k, v in s.xe.raw.items()})
    require(
        sha(s.src.original) == s.src.digest
        and len(data) <= 4 * 1024**2
        and sum(map(len, payload.values())) <= MAX_BYTES,
        "Check the source and the size of the saved study.",
    )
    return payload


def reopen(z, d):
    s = read_source(z, d["source"], {})
    parts = {"comparison.json", f"data/{s.src.digest}.csv"}
    if d["xenon"] is not None:
        parts.update("xe/" + k for k in robust_io.FILES)
        robust_io.read_xe(s, {k: z.read("xe/" + k) for k in robust_io.FILES})
    elif d["constraints"]:
        s.constraints = Config.unpack(d["constraints"])
    if d["plan"]:
        s.robustness = Plan(**d["plan"])
    s.adaptive = Recipe(**d["settings"])
    a = Design(s, s.adaptive)
    require(
        set(z.namelist()) == parts and encode(manifest(s, a)) == encode(d),
        "Adaptive design differs from the saved inputs or batch.",
    )
    s.page = 15
    return [s], None


def identity(s, a):
    project = manifest(s, a)
    for key in ("view", "rank"):
        project["settings"].pop(key)
    for key in ("x", "y", "logx", "logy", "color", "name"):
        project["source"].pop(key, None)
    for obj in ("plan", "constraints"):
        if project[obj]:
            for key in (
                "view",
                "selected",
                "focus",
                "px",
                "py",
                "logx",
                "logy",
                "a",
                "b",
            ):
                project[obj].pop(key, None)
    return sha(encode(project))


def ident(token, j):
    return "HDS_" + token[:12] + "_" + str(j + 1).zfill(3)


def destination(a):
    p = a.p
    if all(
        k.startswith("input.") and k[6:].isidentifier() for k in (p.x, p.y, *a.fixed)
    ):
        return "HDMS"
    if (
        (p.x, p.y) == HCS
        and set(a.fixed) == {"input.mass_min_gev", "input.mass_max_gev"}
        and 0 <= a.fixed["input.mass_min_gev"] < a.fixed["input.mass_max_gev"] <= 13000
        and all(v == 0 or v >= 1e-12 for v in a.fixed.values())
        and all(
            0 <= q.point[0] <= 13000
            and 0 < q.point[1] <= 13000
            and all(k == 0 or k >= 1e-12 for k in q.point)
            for q in a.queue
        )
    ):
        return "HCS"
    return "CSV"


def send_table(s, a, token):
    require(a.queue, "There are no proposals in this design.")
    p = a.p
    route = destination(a)
    if route == "HDMS":
        keys = [k[6:] for k in (p.x, p.y, *a.fixed)]
        return "HDMS.csv", csv_bytes(
            keys, ([*t.point, *a.fixed.values()] for t in a.queue)
        )
    if route == "HCS":
        return "HCS.csv", csv_bytes(
            ["point_id", *HCS, "mass_min_gev", "mass_max_gev"],
            (
                [
                    ident(token, i),
                    *t.point,
                    a.fixed["input.mass_min_gev"],
                    a.fixed["input.mass_max_gev"],
                ]
                for i, t in enumerate(a.queue)
            ),
        )
    return "parameters.csv", csv_bytes(
        [p.x, p.y, *a.fixed], ((*t.point, *a.fixed.values()) for t in a.queue)
    )


def return_code(a):
    return a.codes[a.focus]


def return_header(a):
    return ["campaign", "proposal_id", "x", "y", "scenario", "response"]


def template(a, token):
    return csv_bytes(
        return_header(a),
        (
            [token, ident(token, j), *t.point, return_code(a), ""]
            for j, t in enumerate(a.queue)
        ),
    )


def followup(s, a, raw):
    """Convert a returned, possibly partial batch to a new independent single-response scan."""
    require(0 < len(raw) <= 4 * 1024**2, "Use a returned CSV up to 4 MiB.")
    require(
        not (
            a.e
            and not a.e.xe
            and any(t.enabled and t.op != "≤" for t in s.constraints.tests)
        ),
        "Use inclusive upper bounds for a scalar response round.",
    )
    token = identity(s, a)
    key = return_code(a)
    table = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(
        table.fieldnames == return_header(a),
        "Use the original response template with its exact headers.",
    )
    expected = {ident(token, j): t for j, t in enumerate(a.queue)}
    received = {}
    seen = set()
    for r in table:
        pid = r["proposal_id"]
        require(
            None not in r
            and None not in r.values()
            and pid in expected
            and pid not in seen
            and r["campaign"] == token
            and r["scenario"] == key
            and (number(r["x"]), number(r["y"])) == expected[pid].point,
            "Mismatched campaign, duplicate proposal or altered coordinates.",
        )
        seen.add(pid)
        if r["response"].strip():
            value = number(r["response"])
            require(
                not a.e or (value >= 0 and not (a.e.xe and value == 1)),
                "Use a valid non-negative ratio. Exact Xe threshold ties require review.",
            )
            received[pid] = value
    require(received, "Enter the measured response for at least one proposed point.")
    p = a.p
    names = [p.x, p.y, *a.fixed]
    for col in (
        "response",
        "source_row",
        "proposal_id",
        "scenario",
        "campaign",
        "returned_sha256",
    ):
        while col in names:
            col = "_" + col
        names.append(col)
    rows = []
    h = sha(raw)
    for i, v in enumerate(a.xy):
        rows.append(
            [
                *v,
                *a.fixed.values(),
                "" if a.review[i] else a.values[i, a.focus],
                int(a.rows[i]) + 1,
                "",
                key,
                token,
                h,
            ]
        )
    for pid, t in expected.items():
        if pid in received:
            rows.append(
                [*t.point, *a.fixed.values(), received[pid], "", pid, key, token, h]
            )
    t = Study(read_csv(Path("Next_round.csv"), csv_bytes(names, rows)))
    require(names[-6] in t.src.numeric.columns, "Invalid response column.")
    t.adaptive = replace(
        p, metric=names[-6], scenario=NOM, mesh="Scattered", view="Map", rank=1
    )
    t.page = 15
    Design(t, t.adaptive)
    return t


def write_tables(s, a, out):
    token = identity(s, a)
    project = manifest(s, a)
    project["campaign"] = token
    project["destination"] = destination(a)
    project["returned_scenario"] = return_code(a)
    project["fixed_inputs"] = a.fixed
    (out / "plan.json").write_bytes(encode(project))
    if a.queue:
        name, data = send_table(s, a, token)
        (out / name).write_bytes(data)
        (out / "return-template.csv").write_bytes(template(a, token))
    keys = [
        "kind",
        "x",
        "y",
        "source_rows",
        "changed_scenarios",
        "codes",
        "unit_span",
        "clearance",
    ]

    def values(t):
        return [
            t.kind,
            *t.point,
            " ".join(map(str, a.sources(t))),
            len(t.codes),
            " ".join(t.codes),
            t.span,
            t.distance,
        ]

    (out / "queue.csv").write_bytes(
        csv_bytes(
            ["rank", "proposal_id", *keys],
            ([i + 1, ident(token, i), *values(t)] for i, t in enumerate(a.queue)),
        )
    )
    (out / "candidates.csv").write_bytes(
        csv_bytes(keys, (values(t) for t in a.edges + a.cells))
    )
    (out / "support.csv").write_bytes(
        csv_bytes(
            ["source_row", "x", "y", "status", *a.codes],
            (
                [
                    int(a.rows[i]) + 1,
                    *xy,
                    ("Low", "Mixed", "High", "Review")[a.status[i]],
                    *([""] * len(a.codes) if a.review[i] else a.values[i]),
                ]
                for i, xy in enumerate(a.xy)
            ),
        )
    )
    (out / "budget.csv").write_bytes(
        csv_bytes(
            ["points", "boundaries", "coverage", "targeted", "available"],
            (
                [
                    i,
                    sum(bool(t.codes) for t in a.queue[:i]),
                    sum(not t.codes for t in a.queue[:i]),
                    sum(len(t.codes) for t in a.queue[:i]),
                    a.total,
                ]
                for i in range(len(a.queue) + 1)
            ),
        )
    )


def export(s, dest):
    from matplotlib.figure import Figure

    from .adaptive_plot import draw

    a = Design(s, s.adaptive)
    out = Path(tempfile.mkdtemp(prefix=".hds-", dir=dest))
    try:
        write_tables(s, a, out)
        for view in VIEWS:
            fig = Figure(figsize=(9.4, 5.8))
            draw(fig, a, view, True)
            for ext in ("pdf", "svg", "png"):
                fig.savefig(out / (view.lower() + "." + ext), dpi=180)
            fig.clear()
        target = Path(dest) / datetime.now(UTC).strftime("Adaptive-%Y%m%d-%H%M%S-%f")
        out.rename(target)
        return target
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
