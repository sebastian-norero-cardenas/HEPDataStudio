# SPDX-License-Identifier: GPL-3.0-only
"""Linked event input and independent closure samples for HDS-43."""

import csv
import io
from dataclasses import dataclass

import numpy as np

from . import line_pairs
from .constraint_io import sha
from .data import EXAMPLES
from .project import require
from .weight_io import table

EVENTS = ["event", "split", "truth_GeV", "accepted", "reco_GeV"]
COUNTS = ["low_GeV", "high_GeV", "count", "background"]
ZPT = "2d74cefcd49058a1585fa50b6300e8a3a4aaa73c2ceed26dddde35fcabecdc06"
NAMES = (
    "Synthetic   ·   closure",
    "Synthetic   ·   scale drift",
    "ZPT01   ·   parent to bare",
    "DY01   ·   linked levels",
    "Imported   ·   linked events",
    "HCS   ·   imported levels",
)
LIMIT = 24 * 2**20


@dataclass(frozen=True)
class Source:
    kind: int
    raw: bytes
    counts: bytes = b""

    @property
    def linked(self):
        return self.kind in (3, 5)

    @property
    def name(self):
        return NAMES[self.kind]


def synthetic(drift=False, seed=43017, train=80000, test=32000):
    # Fixed seeds for independent MC and test streams. Changing the shape tests prior dependence.
    def sample(i, n):
        gen = np.random.default_rng([seed, i, 43])
        u = gen.random(n)
        mass = gen.uniform(61, 121, n)
        core = gen.normal(91.1 if not i else 91.9, 3.3 if not i else 3.0, n)
        shoulder = gen.normal(79.5, 2.65, n)
        mass = np.where(
            u < (0.49 if not i else 0.46),
            core,
            np.where(u < (0.60 if not i else 0.65), shoulder, mass),
        )
        acc = gen.random(n) < (0.87 - 0.00039 * (mass - 91) ** 2)
        found = acc & (gen.random(n) < 0.925)
        reco = (
            mass
            + gen.normal(0, 1.65 + 0.020 * np.abs(mass - 91), n)
            + (1.20 if i and drift else 0.0)
        )
        reco -= gen.exponential(2.5, n) * (gen.random(n) < 0.075)
        return mass, acc, np.where(found, reco, np.nan)

    return sample(0, train), sample(1, test)


def pairs_csv(groups):
    def records():
        eid = 0
        for split, (x, a, y) in zip(("train", "test"), groups, strict=True):
            for t, ok, m in zip(x, a, y, strict=True):
                eid += 1
                yield (
                    eid,
                    split,
                    "" if np.isnan(t) else format(t, ".12g"),
                    int(ok),
                    "" if np.isnan(m) else format(m, ".12g"),
                )

    return table(EVENTS, records())


def sample(j):
    if j in (0, 1):
        return Source(j, b"")
    if j == 2:
        return Source(j, (EXAMPLES / "ZPT01-response.csv").read_bytes())
    require(j == 3, "Unknown study.")
    return Source(3, line_pairs.read().raw)


def rows(raw, head):
    require(
        isinstance(raw, bytes) and 0 < len(raw) <= LIMIT,
        "Empty input or larger than 24 MiB.",
    )
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(reader, None) == head, "Expected " + ",".join(head))
    for j, row in enumerate(reader):
        require(
            len(row) == len(head) and j < 300000,
            "Invalid number of fields or over 300,000 events.",
        )
        yield row


def parse(raw):
    groups = [[], []]
    ids = set()
    for key, role, t, a, y in rows(raw, EVENTS):
        require(
            key.isascii()
            and key.isdigit()
            and len(key) <= 18
            and int(key) > 0
            and int(key) not in ids,
            "Expected unique positive integer IDs across both splits.",
        )
        ids.add(int(key))
        require(
            role in ("train", "test") and a in ("0", "1") and (a == "1" or not y),
            "Use train/test, accepted 0/1 and leave reco empty outside acceptance.",
        )

        def mass(s):
            if not s:
                return np.nan
            x = float(s)
            require(0 < x < 1e7, "Expected finite positive masses or empty fields.")
            return x

        groups[int(role == "test")].append((mass(t), int(a), mass(y)))
    require(groups[0], "Training events are required.")
    return tuple(np.asarray(g, float).reshape(-1, 3).T for g in groups)


def observations(raw):
    data = []
    for lo, hi, n, b in rows(raw, COUNTS):
        lft, right, v, bg = float(lo), float(hi), int(n), float(b)
        require(
            0 < lft < right < 1e7
            and (not data or data[-1][1] == lft)
            and 0 <= v <= 1e9
            and 0 <= bg <= 1e9
            and len(data) < 48,
            "Use 2–48 contiguous positive bins, integer counts and nonnegative background.",
        )
        data.append((lft, right, v, bg))
    require(len(data) >= 2, "At least two bins required.")
    lo, hi, y, b = np.array(data).T
    return np.r_[lo, hi[-1]], y, b


def inputs(src, c):
    require(
        type(src.kind) is int
        and 0 <= src.kind < len(NAMES)
        and type(src.raw) is bytes
        and type(src.counts) is bytes,
        "Invalid source.",
    )
    if src.kind in (0, 1):
        require(src.raw == b"", "Synthetic sources are regenerated.")
        return synthetic(src.kind == 1), None
    if src.linked:
        if src.kind == 3:
            require(sha(src.raw) == line_pairs.REFERENCE, "Changed DY01.")
        lp = line_pairs.read(src.raw)
        x, y, *_ = lp.comparison(
            lp.labels.index(("QED ON", "QED OFF")[c.branch]), c.link
        )
        require(not src.counts, "Linked level controls are calibration only.")
        return ((x, np.isfinite(y), y), np.empty((3, 0))), lp
    if src.kind == 2:
        require(sha(src.raw) == ZPT, "Changed ZPT01.")
    return parse(src.raw), None
