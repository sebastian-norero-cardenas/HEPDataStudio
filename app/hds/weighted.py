# SPDX-License-Identifier: GPL-3.0-only
"""Paired compound-Poisson moments for unnormalised bin yields.

Each independent sampling unit is an event. A and B may select, reweight or
place the same event in different bins. Flow bins participate in all moments.
"""

import math
from dataclasses import dataclass

import numpy as np

from .distributions import sums
from .project import require


@dataclass(frozen=True)
class Recipe:
    identifier: str
    observable: str
    alternate: str
    weight_a: str
    weight_b: str
    cut: str
    a: float | None
    b: float | None
    low: float
    high: float
    bins: int
    mode: str = "sum"
    generated: int = 0

    def check(self, n):
        require(self.mode in ("sum", "pb", "average"), "Choose a weight convention.")
        require(
            all(
                type(v) in (int, float) and math.isfinite(v)
                for v in (self.low, self.high)
            )
            and self.low < self.high
            and math.isfinite(self.high - self.low),
            "Choose finite, ordered histogram bounds.",
        )
        require(type(self.bins) is int and 1 <= self.bins <= 200, "Use 1 to 200 bins.")
        require(
            type(self.generated) is int
            and 0 <= self.generated <= 2**53
            and (not self.generated or self.mode == "average" and self.generated >= n),
            "N generated must cover the full input before cuts.",
        )
        for v in (self.a, self.b):
            require(
                v is None or self.cut and type(v) in (int, float) and math.isfinite(v),
                "Choose a cut field and finite thresholds, or leave both thresholds empty.",
            )
        require(
            self.mode == "sum" or self.weight_a and self.weight_b,
            "Both weight fields are required for pb.",
        )
        require(
            all(
                type(x) is str and len(x) <= 256
                for x in [
                    self.identifier,
                    self.observable,
                    self.alternate,
                    self.weight_a,
                    self.weight_b,
                    self.cut,
                ]
            ),
            "Invalid column name.",
        )
        require(
            self.identifier
            and self.observable
            and self.identifier
            not in [
                self.observable,
                self.alternate,
                self.weight_a,
                self.weight_b,
                self.cut,
            ],
            "Keep the event ID separate from numeric columns.",
        )

    @property
    def unit(self):
        return "pb" if self.mode != "sum" else "Σw"


def finite_weights(w):
    with np.errstate(all="ignore"):
        q = w * w
    require(
        np.isfinite(q).all() and not np.any((w != 0) & (q == 0)),
        "Weights or squared weights out of range. Rescale the input.",
    )
    try:
        math.fsum(q)
    except OverflowError as exc:
        raise ValueError("Sum of squared weights out of range.") from exc


@dataclass
class Side:
    x: np.ndarray
    w: np.ndarray
    mask: np.ndarray

    def reduce(self, edges, scale):
        require(np.isfinite(self.x).all(), "Nonfinite observable.")
        self.raw = self.w.copy()
        self.w = self.raw / scale
        require(
            not np.any((self.w == 0) & (self.raw != 0)),
            "Weights underflow after scaling.",
        )
        finite_weights(self.w)
        self.slot = np.where(
            self.mask, np.searchsorted(edges, self.x, side="right"), -1
        )
        self.values = np.where(self.mask, self.w, 0.0)
        self.n, self.y, self.q = sums(
            self.slot[self.mask], self.w[self.mask], len(edges) + 1
        )
        self.error = np.sqrt(self.q)
        self.summary = {
            "selected": int(self.mask.sum()),
            "negative": int((self.values < 0).sum()),
            "positive": int((self.values > 0).sum()),
            "zero": int((self.mask & (self.values == 0)).sum()),
            "sumw": math.fsum(self.values),
            "sumw2": math.fsum(self.values * self.values),
            "error": math.sqrt(math.fsum(self.values * self.values)),
            "before_cuts": math.fsum(self.w),
        }


class Result:
    def __init__(self, cfg, keys, left, right):
        n = len(keys)
        cfg.check(n)
        require(n and len(set(keys)) == n, "The event IDs must be unique.")
        self.keys = keys
        self.cfg = cfg
        self.edges = np.linspace(cfg.low, cfg.high, cfg.bins + 1)
        require(
            np.isfinite(self.edges).all() and np.all(np.diff(self.edges) > 0),
            "Bins cannot be resolved in binary64.",
        )
        self.scale = (cfg.generated or n) if cfg.mode == "average" else 1
        self.left, self.right = left, right
        for side in (left, right):
            require(
                side.x.shape == side.w.shape == side.mask.shape == (n,)
                and side.mask.dtype == bool,
                "Inconsistent event arrays.",
            )
            side.reduce(self.edges, self.scale)
        a, b = left, right
        self.shared = a.mask & b.mask
        self.moved = self.shared & (a.slot != b.slot)
        self.diff = b.values - a.values
        finite_weights(self.diff)
        size = cfg.bins + 2
        # Avoid subtracting nearly equal marginal variances. Split a migration
        # into two contributions in different bins, keep one term otherwise.
        same = self.shared & ~self.moved
        aa = a.mask & ~same
        bb = b.mask & ~same
        slot = np.concatenate([a.slot[same], a.slot[aa], b.slot[bb]])
        change = np.concatenate([self.diff[same], -a.w[aa], b.w[bb]])
        _, self.delta, self.var = sums(slot, change, size)
        self.error = np.sqrt(self.var)
        self.independent = np.hypot(a.error, b.error)
        self.overlap = np.bincount(a.slot[same], minlength=size)
        # C[i,j] is the covariance of A_i and B_j. The subtraction in
        # D=B-A makes each migrated off-diagonal term enter with minus sign.
        products = a.values * b.values
        require(
            not np.any((a.values != 0) & (b.values != 0) & (products == 0)),
            "Products underflow. Rescale the weights.",
        )
        groups = {}
        for i, j, p in zip(
            a.slot[self.shared], b.slot[self.shared], products[self.shared], strict=True
        ):
            groups.setdefault((i, j), []).append(p)
        self.cross = np.zeros((size, size))
        for loc, values in groups.items():
            self.cross[loc] = math.fsum(values)
        self.cov = -self.cross - self.cross.T
        np.fill_diagonal(self.cov, self.var)
        self.cov[self.cov == 0] = 0.0
        require(
            all(
                np.isfinite(x).all()
                for x in (self.cross, self.cov, self.var, self.delta, self.independent)
            ),
            "Moments outside the supported range.",
        )
        q = math.fsum(self.diff * self.diff)
        self.summary = {
            "A": a.summary,
            "B": b.summary,
            "scale_divisor": self.scale,
            "shared": int(self.shared.sum()),
            "migrations": int(self.moved.sum()),
            "covariance": math.fsum(products),
            "delta": math.fsum(self.diff),
            "variance": q,
            "error": math.sqrt(q),
            "uncorrelated_error": math.hypot(a.summary["error"], b.summary["error"]),
        }

    def interval(self, j):
        if not j:
            return f"< {self.edges[0]:.7g}"
        if j == len(self.edges):
            return f"≥ {self.edges[-1]:.7g}"
        return f"[{self.edges[j - 1]:.7g}, {self.edges[j]:.7g})"
