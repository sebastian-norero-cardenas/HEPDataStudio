# SPDX-License-Identifier: GPL-3.0-only
"""Coherent scale predictions on a single ensemble of independent events."""

import math
from dataclasses import dataclass

import numpy as np

from .distributions import sums
from .project import require
from .weighted import finite_weights

CORE = (
    (1.0, 1.0),
    (0.5, 0.5),
    (0.5, 1.0),
    (1.0, 0.5),
    (1.0, 2.0),
    (2.0, 1.0),
    (2.0, 2.0),
)
GRID = CORE + ((0.5, 2.0), (2.0, 0.5))


def pair(coord):
    r, f = coord
    return f"{r:g} × {f:g}"


@dataclass(frozen=True)
class Settings:
    observable: str
    low: float
    high: float
    bins: int
    points: int = 7
    cut: str = ""
    threshold: float | None = None
    generated: int = 0


class ObservableRanges:
    def default(self, field=None):
        field = field or next(iter(self.fields))
        lo, hi, n = self.limits(field)
        return Settings(
            field, lo, hi, n, generated=len(self.keys) if self.mode == "average" else 0
        )

    def limits(self, field):
        if self.kind == "lhe" and self.origin.get("dijet"):
            presets = {
                "max_abs_eta": (0, 5, 20),
                "delta_eta": (0, 6, 20),
                "mass_GeV": (40, 240, 20),
                "leading_pt_GeV": (20, 80, 20),
                "HT_GeV": (40, 160, 20),
            }
            if field in presets:
                return presets[field]
        a = self.fields[field]
        lo, hi = float(a.min()), float(a.max())
        pad = max((hi - lo) * 0.03, 1e-6 * max(abs(lo), 1))
        return lo - pad, hi + pad, 20


@dataclass
class Sample(ObservableRanges):
    name: str
    raw: bytes
    kind: str
    keys: list
    fields: dict
    weights: dict
    ids: dict
    mode: str
    origin: dict

    def __post_init__(self):
        n = len(self.keys)
        require(
            n and len(set(self.keys)) == n and self.fields,
            "Provide unique event IDs and at least one observable.",
        )
        require(
            self.name.isprintable() and 0 < len(self.name) <= 512, "Invalid input name."
        )
        require(
            self.mode in ("pb", "average", "sum")
            and set(self.weights) == set(self.ids)
            and set(self.ids) <= set(GRID),
            "Invalid scale family.",
        )
        require(len(set(self.ids.values())) == len(self.ids), "Repeated weight ID.")
        self.check(7)
        for key, arr in list(self.fields.items()) + list(self.weights.items()):
            require(
                arr.shape == (n,) and np.isfinite(arr).all(),
                f"Invalid input for {key}.",
            )

    def check(self, points):
        require(type(points) is int and points in (7, 9), "Choose 7 or 9 points.")
        missing = [pair(k) for k in GRID[:points] if k not in self.ids]
        require(
            not missing,
            f"Incomplete {points}-point grid. Missing "
            + ", ".join(missing)
            + ". No weights imputed.",
        )

    def run(self, cfg):
        try:
            with np.errstate(
                over="raise", invalid="raise", divide="raise", under="ignore"
            ):
                return Spectrum(self, cfg)
        except ArithmeticError as exc:
            raise ValueError("Numerical range exceeded. Rescale the input.") from exc


class EventBinning:
    def __init__(self, s, c):
        self.s, self.cfg = s, c

        def finite(x):
            return type(x) in (float, int) and math.isfinite(x)

        require(
            c.observable in s.fields
            and (c.cut in s.fields or c.cut == "")
            and (
                (c.cut and finite(c.threshold)) or (not c.cut and c.threshold is None)
            ),
            "Choose a field and a finite threshold together.",
        )
        require(
            finite(c.low)
            and finite(c.high)
            and c.low < c.high
            and math.isfinite(c.high - c.low)
            and type(c.bins) is int
            and 1 <= c.bins <= 200,
            "Use finite increasing bounds and 1 to 200 bins.",
        )
        n = len(s.keys)
        require(
            type(c.generated) is int
            and (
                (
                    s.mode == "average"
                    and n <= c.generated <= 2**53
                    and (s.kind != "lhe" or n == c.generated)
                )
                or (s.mode != "average" and c.generated == 0)
            ),
            "Check original generated count before cuts.",
        )
        self.div = c.generated or 1
        self.edges = np.linspace(c.low, c.high, c.bins + 1)
        require(
            np.all(np.diff(self.edges) > 0), "Bins are narrower than machine precision."
        )
        self.keep = s.fields[c.cut] > c.threshold if c.cut else np.ones(n, bool)
        self.slots = np.where(
            self.keep,
            np.searchsorted(self.edges, s.fields[c.observable], side="right"),
            -1,
        )
        size = c.bins + 2
        self.n = np.bincount(self.slots[self.keep], minlength=size)
        self.count = int(self.n.sum())

    def interval(self, i):
        if i == 0:
            return f"< {self.edges[0]:.6g}"
        if i == len(self.edges):
            return f"≥ {self.edges[-1]:.6g}"
        return f"[{self.edges[i - 1]:.6g}, {self.edges[i]:.6g})"


class Spectrum(EventBinning):
    def __init__(self, s, c):
        s.check(c.points)
        super().__init__(s, c)
        self.grid = GRID[: c.points]
        self.ids = [s.ids[k] for k in self.grid]
        size = len(self.n)
        values = []
        variance = []
        totals = []
        totals2 = []
        for k in self.grid:
            raw = s.weights[k]
            w = raw / self.div
            require(
                not np.any((raw != 0) & (w == 0)),
                "Weight underflow after normalisation.",
            )
            finite_weights(w)
            w = w[self.keep]
            _, y, q = sums(self.slots[self.keep], w, size)
            values.append(y)
            variance.append(q)
            totals.append(math.fsum(w))
            totals2.append(math.fsum(w * w))
        self.y = np.array(values)
        self.q = np.array(variance)
        self.tot = np.array(totals)
        self.qtot = np.array(totals2)
        self.lo = self.y.min(axis=0)
        self.hi = self.y.max(axis=0)
        self.stat = np.sqrt(self.q[0])
        self.unit = "pb" if s.mode != "sum" else "Σw"
        self.factor = (
            1e6 if self.unit == "pb" and np.max(np.abs(self.y)) >= 1e6 else 1.0
        )
        self.display = "μb" if self.factor == 1e6 else self.unit
        self.ratios = np.full_like(self.y, np.nan)
        np.divide(self.y, self.y[0], out=self.ratios, where=self.y[0] != 0)
        self.summary = self.row(None)

    def row(self, i):
        v = self.tot if i is None else self.y[:, i]
        count = self.count if i is None else int(self.n[i])

        def ids(target):
            return (
                [self.ids[j] for j, y in enumerate(v) if y == target] if count else []
            )

        a, b = min(v), max(v)
        return {
            "count": count,
            "nominal": float(v[0]),
            "stat": math.sqrt(self.qtot[0] if i is None else self.q[0, i]),
            "lower": float(a),
            "upper": float(b),
            "lower_ids": ids(a),
            "upper_ids": ids(b),
        }
