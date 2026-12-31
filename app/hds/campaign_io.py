# SPDX-License-Identifier: GPL-3.0-only
"""Campaign files contain the source design and exact return receipts. Rebuild on open."""

import csv
import json
import shutil
import tempfile
from copy import copy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from . import adaptive_io as files
from .campaign import GOALS, HEADER, VIEWS, Campaign, Seed
from .constraint_io import encode
from .data import EXAMPLES, load
from .project import MAX_BYTES, require, write_payload

FORMAT = "hds.campaign/1"


def manifest(c):
    return {
        "format": FORMAT,
        "seed": json.loads(c.seed["comparison.json"]),
        "goal": c.goal,
        "budget": c.budget,
        "rounds": c.audit(),
    }


def save(c, path):
    payload = dict(c.seed)
    payload["comparison.json"] = encode(manifest(c))
    payload["receipts.json"] = json.dumps(
        [[raw.decode("utf-8") for raw in b.imports] for b in c.rounds],
        ensure_ascii=False,
    ).encode()
    require(
        len(payload["comparison.json"]) <= 4 * 1024**2
        and sum(map(len, payload.values())) <= MAX_BYTES,
        "Campaign exceeds portable project limits.",
    )
    write_payload(path, payload)


def reopen(z, d):
    seed = Seed(
        {
            f: z.read(f)
            for f in z.namelist()
            if f not in ("comparison.json", "receipts.json")
        }
    )
    seed["comparison.json"] = encode(d["seed"])
    s = seed.study()
    c = Campaign(s)
    groups = json.loads(z.read("receipts.json"))
    require(0 < len(groups) == len(d["rounds"]) <= 32)
    for i, (batch, raws) in enumerate(zip(d["rounds"], groups)):
        require(type(raws) is list and len(raws) == len(batch["imports"]) <= 1024)
        if i:
            c.goal = batch["goal"]
            c.budget = batch["budget"]
            c.advance()
        require(batch["id"] == c.now.token)
        for raw in raws:
            require(c.ingest(raw.encode("utf-8")) > 0)
    c.goal = d["goal"]
    c.budget = d["budget"]
    require(c.goal in GOALS and type(c.budget) is int and 1 <= c.budget <= 256)
    require(
        encode(manifest(c)) == encode(d),
        "Campaign receipts do not reproduce the saved plan.",
    )
    s.campaign = c
    s.page = 16
    return [s], None


def can_recount(c):
    return (
        c.a.p.metric == "pairs"
        and (c.a.p.x, c.a.p.y) == files.HCS
        and "events_sha256" in c.a.s.src.raw.columns
    )


def recount(c):
    require(can_recount(c), "Use the bundled dimuon study.")
    events = load(EXAMPLES / "CW_pares.csv")
    require(
        all(v == events.digest for v in c.a.s.src.raw["events_sha256"]),
        "Event file differs.",
    )
    lo, hi = (c.a.fixed["input.mass_" + k + "_gev"] for k in ("min", "max"))
    pt, eta, m = (events.values(k) for k in ("pt_min_GeV", "abs_eta_max", "mass_GeV"))
    keep = (m > lo) & (m < hi)

    def count(x, y):
        return int((keep & (pt > x) & (eta < y)).sum())

    require(
        len(c.a.xy) <= 500
        and all(count(*p) == v for p, v in zip(c.a.xy, c.a.values[:, 0])),
        "Check original cut counts.",
    )
    return c.ingest(
        files.csv_bytes(
            HEADER, ([*r[:5], count(r[2], r[3]), "done", ""] for r in c.now.rows(True))
        )
    )


def archived(c):
    with (EXAMPLES / "Xe/returns.csv").open() as f:
        stored = {
            (float(r["mass"]), float(r["gZp"]), r["code"]): r["R9"]
            for r in csv.DictReader(f)
        }
    data = [
        [*r[:5], stored[tuple(r[2:5])], "done", ""]
        for r in c.now.rows()
        if tuple(r[2:5]) in stored
    ]
    return c.ingest(files.csv_bytes(HEADER, data))


def example(kind="hcs"):
    s = files.example("xe" if kind == "split" else kind)
    if kind == "split":
        s.adaptive = replace(s.adaptive, budget=2)
    s.page = 16
    c = s.campaign = Campaign(s)
    if kind == "hcs":
        for i in range(3):
            if i:
                c.advance()
            recount(c)
    if kind in ("xe", "split"):
        archived(c)
    return s


def track_rows(c, b):
    for i, t in enumerate(b.after):
        origin = c.rounds[0].before[i]
        site = c.a.queue[t.rank - 1]
        yield [
            t.rank,
            *c.a.sources(site),
            t.code,
            *origin.left,
            *origin.right,
            *t.left,
            *t.right,
            t.low,
            t.high,
            t.fraction,
            t.fraction <= c.goal * (1 + 1e-10),
        ]


def export(c, dest):
    from matplotlib.figure import Figure

    from .campaign_plot import draw

    out = Path(tempfile.mkdtemp(prefix=".hds-", dir=dest))
    try:
        (out / "campaign.json").write_bytes(encode(manifest(c)))
        save(c, out / "campaign.hds")
        seed = out / "origin"
        seed.mkdir()
        files.write_tables(c.a.s, c.a, seed)
        (out / "progress.csv").write_bytes(
            files.csv_bytes(
                ["round", "tracks", "at_target", "median_fraction", "worst_fraction"],
                c.history(),
            )
        )
        (out / "scenarios.csv").write_bytes(
            files.csv_bytes(
                [
                    "scenario",
                    "round",
                    "tracks",
                    "at_target",
                    "median_fraction",
                    "worst_fraction",
                ],
                ([code, *r] for code in c.a.codes for r in c.history(code)),
            )
        )
        for k, b in enumerate(c.rounds, 1):
            p = out / f"round-{k:02d}"
            p.mkdir()
            (p / "ledger.csv").write_bytes(files.csv_bytes(HEADER, b.rows()))
            (p / "intervals.csv").write_bytes(
                files.csv_bytes(
                    [
                        "initial_rank",
                        "row_a",
                        "row_b",
                        "scenario",
                        "ax0",
                        "ay0",
                        "bx0",
                        "by0",
                        "ax",
                        "ay",
                        "bx",
                        "by",
                        "value_a",
                        "value_b",
                        "fraction",
                        "at_target",
                    ],
                    track_rows(c, b),
                )
            )
            (p / "sites.csv").write_bytes(
                files.csv_bytes(
                    ["proposal_id", "initial_rank", "x", "y", "scenarios"],
                    (
                        [pid, b.tasks[j].rank, *b.tasks[j].point, len(b.tasks[j].codes)]
                        for pid, j in b.index.items()
                    ),
                )
            )
            for j, raw in enumerate(b.imports, 1):
                (p / f"receipt-{j:03d}.csv").write_bytes(raw)
            a = copy(c.a)
            a.queue = b.tasks
            name, data = files.send_table(c.a.s, a, b.token)
            (p / name).write_bytes(data)
            if b.counts[0] < b.total:
                (p / "return-template.csv").write_bytes(b.template())
        for view in VIEWS:
            fig = Figure(figsize=(9.4, 5.8))
            draw(fig, c, len(c.rounds) - 1, view, None, 0, True)
            for ext in ("pdf", "svg", "png"):
                fig.savefig(out / (view.lower() + "." + ext), dpi=180)
            fig.clear()
        target = Path(dest) / datetime.now(UTC).strftime("Campaign-%Y%m%d-%H%M%S-%f")
        out.rename(target)
        return target
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
