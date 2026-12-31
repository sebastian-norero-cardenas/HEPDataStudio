# SPDX-License-Identifier: GPL-3.0-only
"""Exact, bounded joins of original CSV records. Row indices are zero based internally."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .data import EXAMPLES, Study, load, read_csv
from .expressions import Formula, derive, reference

RULES = ("1 : 1", "1 : N", "N : 1")
MODES = ("Pairs only", "Keep A", "Full union")
PAIR = "Paired"
MISSING = ("Empty A key", "Empty B key")
ONLY = ("A only", "B only")
CONFLICT = ("Conflict A", "Conflict B")
VERSION = "hds.match/1"


@dataclass(frozen=True)
class Recipe:
    keys: tuple[tuple[str, str], ...]
    rule: str = RULES[0]
    output: str = MODES[0]
    where: str | None = None
    value: str | None = None
    x: str | None = None
    left: str | None = None
    right: str | None = None
    log: bool = False

    def check(self, a, b):
        if not 1 <= len(self.keys) <= 3 or any(len(k) != 2 for k in self.keys):
            raise ValueError("Choose one to three key pairs.")
        for side, src in enumerate((a, b)):
            keys = [t[side] for t in self.keys]
            if None in keys:
                raise ValueError(
                    "Choose a key on each side. Identifiers must match exactly."
                )
            if len(keys) != len(set(keys)) or not set(keys) <= set(src.raw.columns):
                raise ValueError("Choose distinct existing columns for each key.")
        if (
            self.rule not in RULES
            or self.output not in MODES
            or type(self.log) is not bool
        ):
            raise ValueError("Unknown matching mode.")
        if self.where is not None:
            if self.where not in b.raw.columns or not isinstance(self.value, str):
                raise ValueError("Choose an exact value for the B subset.")
        elif self.value is not None:
            raise ValueError("Choose a subset column.")
        for key, src in ((self.x, a), (self.left, a), (self.right, b)):
            if key is not None and key not in src.numeric.columns:
                raise ValueError("The comparison fields must be numeric.")
        return self


def original(src):
    return derive(src, ()) if src.formulas else src


def automatic(a, b):
    common = set(a.raw.columns) & set(b.raw.columns)
    key = next(
        (
            k
            for k in (
                "run_id",
                "event_id",
                "event",
                "id",
                "sample_id",
                "point_id",
                "ID",
            )
            if k in common
        ),
        None,
    )
    if key is None:
        key = next(
            (k for k in a.raw.columns if k in common and k.lower().endswith("_id")),
            None,
        )
    ca, cb = a.numeric.columns, b.numeric.columns
    y = next((k for k in ca if k in cb and k != key), None)
    return Recipe(
        ((key, key),),
        left=y,
        right=y,
    )


def demo(kind="thermal"):
    a = load(EXAMPLES / "MW_parent.csv")
    if kind == "thermal":
        return (
            a,
            load(EXAMPLES / "MW_limits.csv"),
            Recipe(
                (("run_id", "run_id"),),
                where="curve_id",
                value="dd/SI/LZ5T",
                x="mass_GeV",
                left="p_SI_pb",
                right="xi_sigma_pb",
                log=True,
            ),
        )
    if kind == "refinement":
        return (
            a,
            load(EXAMPLES / "MW_refined_13.csv"),
            Recipe(
                (("run_id", "run_id"),),
                output="Full union",
                x="mass_GeV",
                left="omega_h2",
                right="omega_h2",
                log=True,
            ),
        )
    raise ValueError("Unknown example.")


def keys_for(src, columns):
    cols = [src.raw.get_column(name).to_list() for name in columns]
    return [
        v if all(cell.strip() for cell in v) else None for v in zip(*cols, strict=True)
    ]


def index_of(keys, ids):
    indices = defaultdict(list)
    for i in ids:
        if keys[i] is not None:
            indices[keys[i]].append(i)
    return indices


@dataclass(frozen=True)
class Row:
    a: int | None
    b: int | None
    status: str

    @property
    def locations(self):
        return [
            None if self.a is None else self.a + 1,
            None if self.b is None else self.b + 1,
        ]


class Match:
    def __init__(self, a, b, spec):
        self.a, self.b = a, b = original(a), original(b)
        self.spec = spec.check(a, b)
        self.ak = keys_for(a, [k[0] for k in spec.keys])
        self.bk = keys_for(b, [k[1] for k in spec.keys])
        self.scope = (
            list(range(b.size))
            if spec.where is None
            else [i for i, item in enumerate(b.raw[spec.where]) if item == spec.value]
        )
        if spec.where and not self.scope:
            raise ValueError("No such B subset.")
        ai = index_of(self.ak, range(a.size))
        bi = index_of(self.bk, self.scope)
        # Detect violations before enumerating pairs. No many-to-many products.
        self.conflicts = set()
        for idx, allowed in ((ai, "N : 1"), (bi, "1 : N")):
            if spec.rule != allowed:
                self.conflicts.update(k for k, ids in idx.items() if len(ids) > 1)
        records = []
        for i, k in enumerate(self.ak):
            if k is None:
                records.append(Row(i, None, MISSING[0]))
            elif k in self.conflicts:
                records.append(Row(i, None, CONFLICT[0]))
            elif k in bi:
                records.extend(Row(i, j, PAIR) for j in bi[k])
            else:
                records.append(Row(i, None, ONLY[0]))
        for j in self.scope:
            k = self.bk[j]
            if k is None:
                records.append(Row(None, j, MISSING[1]))
            elif k in self.conflicts:
                records.append(Row(None, j, CONFLICT[1]))
            elif k not in ai:
                records.append(Row(None, j, ONLY[1]))
        self.records = records
        self.counts = Counter(r.status for r in records)
        self.pairs = [r for r in records if r.status == PAIR]
        self.output = (
            []
            if self.conflicts
            else [
                r
                for r in records
                if spec.output == "Full union"
                or r.status == PAIR
                or (spec.output == "Keep A" and r.a is not None)
            ]
        )
        self.ia = np.fromiter((r.a for r in self.pairs), dtype=int)
        self.ib = np.fromiter((r.b for r in self.pairs), dtype=int)
        self.x = a.values(spec.x)[self.ia]
        self.compare = spec.left is not None and spec.right is not None
        blank = np.full(len(self.pairs), np.nan)
        self.left = a.values(spec.left)[self.ia] if spec.left is not None else blank
        self.right = b.values(spec.right)[self.ib] if spec.right is not None else blank
        self.finite = np.isfinite(self.left) & np.isfinite(self.right)
        self.show = self.finite & np.isfinite(self.x)
        if spec.log:
            self.show &= (self.left > 0) & (self.right > 0)
        with np.errstate(all="ignore"):
            self.ratio = np.divide(
                self.right,
                self.left,
                out=blank.copy(),
                where=self.finite & (self.left != 0),
            )
            self.ratio[
                (~np.isfinite(self.ratio)) | ((self.ratio == 0) & (self.right != 0))
            ] = np.nan
            self.delta = self.right - self.left
            self.delta[~np.isfinite(self.delta)] = np.nan
        self.lookup = {r: i for i, r in enumerate(self.pairs)}

    def metadata(self):
        return {
            "format": VERSION,
            "sources": [
                {
                    "name": src.path.name,
                    "sha256": src.digest,
                    "rows": src.size,
                    **({"reader": src.recipe} if src.recipe else {}),
                }
                for src in (self.a, self.b)
            ],
            "recipe": asdict(self.spec),
            "scope_b": len(self.scope),
            "counts": dict(self.counts),
            "conflicting_keys": len(self.conflicts),
            "finite_pairs": int(self.finite.sum()),
            "finite_ratios": int(np.isfinite(self.ratio).sum()),
            "plotted": 0 if self.conflicts else int(self.show.sum()),
            "output_rows": len(self.output),
            "semantics": "Original raw CSV fields only. Exact case-sensitive text. Blank key components never match. Output in A order, then B order. Source row numbers start at 1. Arithmetic uses binary64. No weights or unit conversions.",
        }

    def key(self, row):
        return self.ak[row.a] if row.a is not None else self.bk[row.b]

    def explanation(self, row):
        if row.status != PAIR:
            return row.status
        if not self.compare:
            return PAIR
        i = self.lookup[row]
        if not self.finite[i]:
            return "Unavailable"
        if self.left[i] == 0:
            return "Zero divisor"
        if not np.isfinite(self.ratio[i]):
            return "Ratio range"
        if not np.isfinite(self.delta[i]):
            return "Delta range"
        if not self.show[i]:
            return "Off axis"
        return "Comparable"

    def csv_bytes(self):
        if self.conflicts:
            raise ValueError("Resolve conflicting keys before creating a table.")
        if not self.output:
            raise ValueError("The requested output has no rows.")
        buf = io.StringIO(newline="")
        w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
        a, b = self.a.raw, self.b.raw
        w.writerow(
            [
                "row_a",
                "row_b",
                "match_status",
                *("a." + c for c in a.columns),
                *("b." + c for c in b.columns),
            ]
        )
        empty_a = [""] * a.width
        empty_b = [""] * b.width
        for r in self.output:
            w.writerow(
                [
                    *r.locations,
                    r.status,
                    *(a.row(r.a) if r.a is not None else empty_a),
                    *(b.row(r.b) if r.b is not None else empty_b),
                ]
            )
        return buf.getvalue().encode("utf8")

    def study(self):
        """Detached materialization. Never mutates or depends on a live source selection."""
        src = read_csv(Path("Matched.csv"), self.csv_bytes())
        src.lineage = self.metadata()
        s = Study(src)
        s.page = 1
        s.preview_axis = "row_a" if self.spec.x is None else "a." + self.spec.x
        if s.preview_axis not in src.numeric.columns:
            s.preview_axis = None
        if self.compare:
            left, right = "a." + self.spec.left, "b." + self.spec.right
            if {left, right} <= set(src.numeric.columns):
                s.x, s.y = s.preview_axis, right
                s.logy = self.spec.log
                ra, rb = reference(left), reference(right)
                if max(len(ra), len(rb)) < 240:
                    s.src = derive(
                        src,
                        [
                            Formula("delta_ba", rb + " - " + ra),
                            Formula("b_over_a", rb + " / " + ra),
                        ],
                    )
                    s.active_formula = "b_over_a"
                    s.page = 6
                    from .scans import Scan

                    fields = tuple(
                        dict.fromkeys(
                            k for k in (s.x, left, right, "b_over_a") if k is not None
                        )
                    )
                    s.scan = Scan(
                        fields,
                        tuple(self.spec.log and k in (left, right) for k in fields),
                        x=0,
                        y=fields.index("b_over_a"),
                    )
        s.refresh()
        return s
