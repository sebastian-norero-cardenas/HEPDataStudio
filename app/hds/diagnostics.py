# SPDX-License-Identifier: GPL-3.0-only
"""Event-level diagnostics on one applied strategy, preserving original stage numbers."""

import math
from dataclasses import replace

import numpy as np

from . import cutflow as cf
from .project import require
from .ratios import Groups, Series, divide, square_cov

METRICS = (
    "Exclusive events",
    "Absolute yield change",
    "First rejected",
    "All failures",
)
MATRICES = ("Failure correlation φ", "Shared failures", "Only this pair fails")
QUANTITIES = ("n_minus_one", "gain", "retention", "acceptance_change")


def example(i=0):
    r = cf.example(int(i == 1))
    if i == 2:
        a = r.cfg.a
        r = cf.run(r.s, replace(r.cfg, a=(*a, replace(a[0], value=25))))
    return run(r)


def run(r, k=0, bins=20):
    try:
        with np.errstate(invalid="raise", divide="raise", over="raise", under="ignore"):
            return Diagnostics(r, k, bins)
    except ArithmeticError as exc:
        raise ValueError("Numerical range exceeded in cut diagnostics.") from exc


class Diagnostics:
    def __init__(self, r, k, bins):
        require(type(k) is int and k in (0, 1), "Select strategy A or B.")
        require(type(bins) is int and 4 <= bins <= 80, "Choose between 4 and 80 bins.")
        self.r, self.k, self.bins = r, k, bins
        self.s = r.s
        self.side = "AB"[k]
        self.stages = [i for i, c in enumerate(r.cfg.chains[k], 1) if c.enabled]
        require(
            bool(self.stages),
            f"Strategy {self.side} has no active cuts. Enable at least one in Cutflow Studio.",
        )
        self.cuts = [r.cfg.chains[k][i - 1] for i in self.stages]
        self.tags = [self.side + str(i) for i in self.stages]
        self.n = len(self.tags)
        self.size = len(self.s.keys)
        self.fail = np.array([~c.apply(self.s) for c in self.cuts])
        self.nfail = self.fail.sum(axis=0)
        self.full = self.nfail == 0
        self.kept = int(self.full.sum())
        self.multiple = int((self.nfail >= 2).sum())
        self.first_index = np.where(self.full, -1, self.fail.argmax(axis=0))
        self.first = np.bincount(self.first_index[~self.full], minlength=self.n)
        self.total = self.fail.sum(axis=1)
        self.only = self.fail & (self.nfail == 1)
        self.exclusive = self.only.sum(axis=1)
        require(
            np.array_equal(self.full, r.mask(k, len(r.cfg.chains[k])))
            and self.multiple + int(self.exclusive.sum()) + self.kept == self.size,
            "Selection mismatch.",
        )
        f = self.fail.astype(np.int64)
        self.shared = f @ f.T
        g = f[:, self.nfail == 2]
        self.pair = g @ g.T
        np.fill_diagonal(self.pair, 0)
        # Phi of the two binary failure indicators is independent of signs and order.
        v = self.total.astype(float)
        sigma = np.sqrt(v * (self.size - v))
        denom = np.outer(sigma, sigma)
        self.phi = np.full((self.n, self.n), np.nan)
        np.divide(
            self.size * self.shared - np.outer(v, v),
            denom,
            out=self.phi,
            where=denom > 0,
        )
        np.clip(self.phi, -1, 1, out=self.phi)
        np.fill_diagonal(self.phi, np.where(sigma > 0, 1.0, np.nan))
        self.matrices = (self.phi, self.shared, self.pair)
        self.weights = self.s.nominal / r.div
        self._uncertainties()
        self.summary = {
            "strategy": self.side,
            "events": self.size,
            "selected": self.kept,
            "active": self.tags,
            "first": self.first.tolist(),
            "exclusive": self.exclusive.tolist(),
            "multiple": self.multiple,
            "unit": r.unit,
            "rows": [
                dict(
                    tag=t,
                    **{
                        q: s.row(i)
                        for q, s in zip(QUANTITIES, self.series, strict=True)
                    },
                )
                for i, t in enumerate(self.tags)
            ],
        }

    def _uncertainties(self):
        # Disjoint cells are the selected set, one cell per exclusive loss and
        # the common remainder. Ratios fluctuate with those same events.
        cell = np.where(
            self.full, 0, np.where(self.nfail == 1, 1 + self.first_index, self.n + 1)
        )
        groups = Groups(cell, self.n + 2)
        q = groups.total(self.weights**2)
        n = self.n
        base = np.zeros((n, n + 2))
        base[:, 0] = 1
        gain = np.eye(n, n + 2, k=1)
        minus = base + gain
        signed_rows = []
        y = []
        abs_minus = []
        abs_all = []
        for _, raw in self.s.variations(self.r.cfg.points):
            w = raw / self.r.div
            cells = groups.total(w)
            signed_rows.append(cells[1:-1])
            if (w < 0).any():
                vals = [w[self.full | m] for m in self.only]
                y.append([math.fsum(a) for a in vals])
                abs_minus.append([math.fsum(abs(a)) for a in vals])
                abs_all.append(math.fsum(abs(w)))
            else:
                y.append(cells[0] + cells[1:-1])
                abs_minus.append(y[-1])
                abs_all.append(self.r.yield_.y[len(y) - 1, 0])
        inc = np.array(signed_rows)
        y = np.array(y)
        absolute = np.array(abs_minus)
        den = self.r.yield_.y[:, 0, None]
        absolute_den = np.array(abs_all)[:, None]
        base_y = self.r.yield_.y[:, self.r.ends[self.k], None]
        retention = divide(base_y, y, absolute)
        relative = divide(inc, den, absolute_den)
        gr = divide(
            base - retention[0, :, None] * minus, y[0, :, None], absolute[0, :, None]
        )
        gd = divide(gain - relative[0, :, None], den[0], absolute_den[0])
        self.minus, self.gain, self.retention, self.change = self.series = tuple(
            Series(x, square_cov(jac, q), self.s.members)
            for x, jac in ((y, minus), (inc, gain), (retention, gr), (relative, gd))
        )

    def order(self, metric=0):
        key = (self.exclusive, abs(self.gain.central), self.first, self.total)[metric]
        return np.argsort(-key, kind="stable").tolist()

    def recover(self, i, j=None):
        mask = self.only[i]
        if j is not None and i != j:
            return (
                mask | self.only[j] | (self.fail[i] & self.fail[j] & (self.nfail == 2))
            )
        return mask

    def compare(self, i, j=None):
        a = self.r.cfg.chains[self.k]
        omit = {self.stages[i]}
        if j is not None:
            omit.add(self.stages[j])
        b = tuple(
            replace(c, enabled=False) if u in omit else c for u, c in enumerate(a, 1)
        )
        return cf.run(self.s, replace(self.r.cfg, a=a, b=b))

    def histogram(self, i):
        x = self.s.fields[self.cuts[i].field]
        use = self.full | self.only[i]
        domain = x[use] if use.any() else x
        low, high = float(domain.min()), float(domain.max())
        pad = max(1, abs(high), abs(low)) * 0.05 if high == low else 0.0
        with np.errstate(over="ignore", invalid="ignore"):
            edges = np.linspace(low - pad, high + pad, self.bins + 1)
        require(
            np.isfinite(edges).all() and np.all(np.diff(edges) > 0),
            "Observable range cannot be binned at this precision.",
        )

        # Closed rightmost bin. All three masks are contained in the N-1 domain.
        def hist(mask):
            idx = np.searchsorted(edges, x[mask], side="right").clip(1, self.bins) - 1
            g = Groups(idx, self.bins)
            w = self.weights[mask]
            return g.n, g.total(w), np.sqrt(g.total(w * w))

        return edges, [hist(mask) for mask in (use, self.full, self.only[i])]
