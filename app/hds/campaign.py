# SPDX-License-Identifier: GPL-3.0-only
"""Measured bisections of an immutable subset of the initial adaptive design."""

import csv
import io
import json
from dataclasses import dataclass, field, replace
from math import hypot, isfinite, log

from . import adaptive_io as files
from .adaptive import Design, initial, midpoint
from .constraint_io import encode, sha
from .data import number
from .project import require

GOALS = (
    0.5,
    0.25,
    0.125,
    0.0625,
    0.03125,
    0.015625,
    0.0078125,
    0.00390625,
    0.001953125,
    0.0009765625,
)
HEADER = [
    "campaign",
    "proposal_id",
    "x",
    "y",
    "scenario",
    "response",
    "status",
    "reason",
]
VIEWS = ("Frontiers", "Progress", "Ledger", "Scenarios")
MAX_HISTORY = 64 * 1024**2


class Seed(dict):
    """An in-memory adaptive project. Later edits to Scans cannot change its endpoints."""

    def namelist(self):
        return list(self)

    def read(self, k):
        return self[k]

    def study(self):
        return files.reopen(self, json.loads(self["comparison.json"]))[0][0]


@dataclass(frozen=True)
class Track:
    rank: int
    code: str
    left: tuple
    right: tuple
    low: float
    high: float
    fraction: float = 1.0


@dataclass(frozen=True)
class Task:
    point: tuple
    rank: int
    codes: tuple
    tracks: tuple


@dataclass
class Round:
    token: str
    tasks: list
    before: tuple
    budget: int
    goal: float
    results: dict = field(default_factory=dict)
    imports: list = field(default_factory=list)

    def __post_init__(self):
        self.index = {files.ident(self.token, j): j for j in range(len(self.tasks))}
        self.total = sum(len(t.codes) for t in self.tasks)
        self.after = self.before

    @property
    def counts(self):
        bad = sum(v[0] is None for v in self.results.values())
        return len(self.results) - bad, self.total - len(self.results), bad

    def state(self, j, code):
        if (j, code) not in self.results:
            return "pending"
        return "failed" if self.results[j, code][0] is None else "done"

    def rows(self, only_open=False):
        for pid, j in self.index.items():
            t = self.tasks[j]
            for c in t.codes:
                status = self.state(j, c)
                if only_open and status == "done":
                    continue
                value, reason = self.results.get((j, c), (None, ""))
                yield [self.token, pid, *t.point, c, value, status, reason]

    def template(self):
        return files.csv_bytes(HEADER, ([*r[:5], "", "", ""] for r in self.rows(True)))


class Campaign:
    def __init__(self, s):
        snap = replace(s, adaptive=s.adaptive or initial(s), campaign=None)
        self.seed = Seed(files.pack_seed(snap))
        src = self.seed.study()
        a = self.a = Design(src, src.adaptive)
        require(a.queue, "Choose a non-empty batch in Adaptive scan.")
        require(
            not (
                a.e
                and not a.e.xe
                and any(t.enabled and t.op != "≤" for t in src.constraints.tests)
            ),
            "Use inclusive upper bounds for scalar response ratios.",
        )
        self.budget = a.p.budget
        self.goal = GOALS[3]
        self.used = set(a.measured)
        tracks = []
        tasks = []
        for j, t in enumerate(a.queue):
            ids = []
            for code in t.codes:
                k = a.codes.index(code)
                l, r = t.parents
                vl, vr = float(a.values[l, k]), float(a.values[r, k])
                require(
                    (vl > a.p.target) != (vr > a.p.target),
                    "Response ratio cannot reconstruct both decisions.",
                )
                ids.append(len(tracks))
                tracks.append(
                    Track(j + 1, code, tuple(a.xy[l]), tuple(a.xy[r]), vl, vr)
                )
            tasks.append(Task(t.point, j + 1, a.codes, tuple(ids)))
        self.rounds = [
            Round(files.identity(src, a), tasks, tuple(tracks), self.budget, self.goal)
        ]
        self.used.update(t.point for t in tasks)
        self.nbytes = 0

    @property
    def now(self):
        return self.rounds[-1]

    def distance(self, p, q):
        return hypot(
            *(
                log(a) - log(b) if lg else a - b
                for a, b, lg in zip(p, q, (self.a.p.logx, self.a.p.logy))
            )
        )

    def ingest(self, raw):
        """Validate the whole receipt before changing a single task."""
        b = self.now
        require(0 < len(raw) <= 12 * 1024**2, "Use a CSV up to 12 MiB.")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        require(
            reader.fieldnames in (HEADER, HEADER[:6]),
            "Keep the response template headings.",
        )
        update = {}
        seen = set()
        for r in reader:
            require(
                None not in r and None not in r.values(), "Malformed response record."
            )
            j = b.index.get(r["proposal_id"])
            code = r["scenario"]
            require(
                r["campaign"] == b.token
                and j is not None
                and code in b.tasks[j].codes
                and (number(r["x"]), number(r["y"])) == b.tasks[j].point,
                "Wrong round, point, scenario or coordinates.",
            )
            key = j, code
            require(key not in seen, "Duplicate proposal and scenario in one receipt.")
            seen.add(key)
            status = r.get("status", "").strip().lower()
            reason = r.get("reason", "").strip()
            val = r["response"].strip()
            if not status and not val and not reason:
                continue
            if status == "failed":
                require(
                    not val
                    and 0 < len(reason) <= 240
                    and reason.isprintable()
                    and reason[0] not in "=+@-",
                    "A failure needs a short text reason and no response.",
                )
                entry = (None, reason)
            else:
                require(
                    status in ("", "done") and val and not reason,
                    "Supply a value or mark failed with a reason.",
                )
                x = number(val)
                require(
                    not self.a.e or (x >= 0 and not (self.a.e.xe and x == 1)),
                    "Invalid ratio or ambiguous Xe threshold.",
                )
                entry = x, ""
            old = b.results.get(key)
            if old == entry:
                continue
            require(
                old is None or (old[0] is None and entry[0] is not None),
                "A previously recorded result conflicts. No rows imported.",
            )
            update[key] = entry
        require(seen, "No response rows.")
        if not update:
            return 0
        require(
            self.nbytes + len(raw) <= MAX_HISTORY and len(b.imports) < 1024,
            "Receipt storage limit. Consolidate new rows.",
        )
        merged = b.results | update
        after = list(b.before)
        for j, t in enumerate(b.tasks):
            for i in t.tracks:
                track = b.before[i]
                value = merged.get((j, track.code), (None, ""))[0]
                if value is None:
                    continue
                if (value > self.a.p.target) == (track.low > self.a.p.target):
                    item = replace(track, left=t.point, low=value)
                else:
                    item = replace(track, right=t.point, high=value)
                origin = self.rounds[0].before[i]
                fraction = self.distance(item.left, item.right) / self.distance(
                    origin.left, origin.right
                )
                require(
                    isfinite(fraction) and 0 < fraction < track.fraction,
                    "No resolvable contraction at this scale.",
                )
                after[i] = replace(item, fraction=fraction)
        b.after = tuple(after)
        b.results = merged
        b.imports.append(raw)
        self.nbytes += len(raw)
        return len(update)

    def planned(self):
        require(
            self.goal in GOALS and type(self.budget) is int and 1 <= self.budget <= 256
        )
        if self.now.counts[0] != self.now.total:
            return []
        pool = {}
        for i, t in enumerate(self.now.after):
            if t.fraction <= self.goal * (1 + 1e-10):
                continue
            pt = tuple(
                midpoint(a, b, lg)
                for a, b, lg in zip(t.left, t.right, (self.a.p.logx, self.a.p.logy))
            )
            if pt in self.used or not all(isfinite(v) for v in pt):
                continue
            if any(
                l != r and not min(l, r) < v < max(l, r)
                for l, r, v in zip(t.left, t.right, pt)
            ):
                continue
            pool.setdefault((t.rank, pt), []).append(i)
        tasks = []
        seen = set()
        for (rank, p), ids in pool.items():
            require(p not in seen, "Coincident tracks need a new design.")
            seen.add(p)
            tasks.append(
                Task(p, rank, tuple(self.now.after[i].code for i in ids), tuple(ids))
            )
        tasks.sort(
            key=lambda q: (
                -round(max(self.now.after[i].fraction for i in q.tracks), 10),
                -len(q.codes),
                q.rank,
                q.point,
            )
        )
        return tasks[: self.budget]

    @property
    def status(self):
        _done, pending, bad = self.now.counts
        if bad:
            return "Retry failures"
        if pending:
            return "Awaiting results"
        if not self.now.after:
            return "Coverage complete"
        if max(t.fraction for t in self.now.after) <= self.goal * (1 + 1e-10):
            return "Target reached"
        if len(self.rounds) >= 32:
            return "Round limit"
        return "Ready to refine" if self.planned() else "Resolution limit"

    def advance(self):
        require(self.status == "Ready to refine", self.status)
        prev = self.now
        tasks = self.planned()
        token = sha(
            encode(
                [
                    prev.token,
                    self.goal,
                    self.budget,
                    [[t.point, t.rank, t.codes] for t in tasks],
                    list(prev.rows()),
                ]
            )
        )
        self.rounds.append(Round(token, tasks, prev.after, self.budget, self.goal))
        self.used.update(t.point for t in tasks)

    def history(self, code=None, upto=None):
        groups = [self.rounds[0].before] + [b.after for b in self.rounds[:upto]]
        for k, tracks in enumerate(groups):
            vals = sorted(t.fraction for t in tracks if code is None or t.code == code)
            n = len(vals)
            yield (
                k,
                n,
                sum(v <= self.goal * (1 + 1e-10) for v in vals),
                (vals[(n - 1) // 2] + vals[n // 2]) / 2 if n else None,
                max(vals, default=None),
            )

    def audit(self):
        return [
            {
                "id": b.token,
                "goal": b.goal,
                "budget": b.budget,
                "counts": b.counts,
                "positions": len(b.tasks),
                "imports": [sha(v) for v in b.imports],
                "ledger": sha(files.csv_bytes(HEADER, b.rows())),
                "tracks": sha(
                    encode(
                        [
                            [t.rank, t.code, t.left, t.right, t.low, t.high, t.fraction]
                            for t in b.after
                        ]
                    )
                ),
            }
            for b in self.rounds
        ]
