# SPDX-License-Identifier: GPL-3.0-only
"""Conditional cut scans, differential spectra and shared-event ratios.

A central statistical error is a first-order Poisson propagation through the
same function evaluated exactly on every PDF replica and scale point.
"""

import math
from dataclasses import dataclass, replace

import numpy as np

from .project import require
from .replicas import moments
from .scales import EventBinning, Settings
from .weighted import finite_weights

TITLES = (
    "Cut efficiency",
    "Differential yield",
    "Unit-area spectrum",
    "Selected / reference",
    "Ratio of unit-area spectra",
)
KEYS = ("efficiency", "differential", "shape", "ratio", "shape_ratio")
REL_FLOOR = 64 * np.finfo(float).eps


@dataclass(frozen=True)
class Config(Settings):
    start: float = 20.0
    stop: float = 80.0
    reference: float | None = None
    steps: int = 60


def divide(a, b, absolute):
    """Mask empty bins, cancellations, and unresolved residuals relative to sum |w|."""
    good = np.abs(b) > REL_FLOOR * absolute
    out = np.full(np.broadcast_shapes(np.shape(a), np.shape(b)), np.nan)
    return np.divide(a, b, out=out, where=good)


class Groups:
    """Keep a single partition shared by all variations. Accumulate signed sums with fsum."""

    def __init__(self, index, n):
        self.n = np.bincount(index, minlength=n)
        self.order = np.argsort(index, kind="stable")
        self.split = np.cumsum(self.n)[:-1]

    def total(self, w):
        return np.array(
            [math.fsum(part) for part in np.split(w[self.order], self.split)]
        )


def square_cov(grad, variance):
    # Columns correspond to disjoint event sets. This avoids subtracting
    # large, nearly identical variances for ratios close to one.
    a = grad * np.sqrt(variance)
    cov = np.zeros((len(a), len(a)))
    # Deterministic reduction for portable ZIP replay across BLAS implementations.
    for v in a.T:
        cov += np.outer(v, v)
    return cov


class Series:
    def __init__(self, y, mc, n):
        self.y = y
        self.central = y[0]
        self.mc = mc
        invalid = ~np.isfinite(self.central)
        mc[invalid, :] = np.nan
        mc[:, invalid] = np.nan
        self.stat = np.sqrt(np.diag(mc))
        self.mean, self.sd, self.low, self.high, self.p16, self.p50, self.p84 = np.full(
            (7, y.shape[1]), np.nan
        )
        self.pdf = np.full_like(mc, np.nan)
        self.bad_pdf = np.zeros(y.shape[1], int)
        self.bad_scale = np.zeros(y.shape[1], int)
        if n:
            x = y[1 : n + 1]
            self.bad_pdf = (~np.isfinite(x)).sum(axis=0)
            ok = self.bad_pdf == 0
            if ok.any():
                avg, sig, pct, cov, _ = moments(x[:, ok])
                self.mean[ok] = avg
                self.sd[ok] = sig
                self.p16[ok], self.p50[ok], self.p84[ok] = pct
                self.pdf[np.ix_(ok, ok)] = cov
        if len(y) > 1 + n:
            g = np.vstack((y[:1], y[n + 1 :]))
            self.bad_scale = (~np.isfinite(g)).sum(axis=0)
            self.low[:] = g.min(axis=0)
            self.high[:] = g.max(axis=0)

    def bounds(self, percentiles=False):
        return (
            (self.p16, self.p84)
            if percentiles
            else (self.mean - self.sd, self.mean + self.sd)
        )

    def row(self, i):
        return {
            k: float(v[i]) if np.isfinite(v[i]) else None
            for k, v in (
                ("central", self.central),
                ("mc", self.stat),
                ("mean", self.mean),
                ("pdf_sd", self.sd),
                ("p16", self.p16),
                ("median", self.p50),
                ("p84", self.p84),
                ("scale_min", self.low),
                ("scale_max", self.high),
            )
        }


class Study(EventBinning):
    def __init__(self, s, c):
        def finite(v):
            return type(v) in (float, int) and math.isfinite(v)

        require(
            c.cut in s.fields and finite(c.threshold),
            "Choose a scan variable and a threshold.",
        )
        require(
            finite(c.start)
            and finite(c.stop)
            and c.start < c.stop
            and math.isfinite(c.stop - c.start)
            and type(c.steps) is int
            and 1 <= c.steps <= 100,
            "Use increasing scan limits and 1–100 steps.",
        )
        require(
            c.reference is None or finite(c.reference),
            "Use a finite lower reference cut, or leave it blank.",
        )
        require(
            type(c.points) is int and c.points in (7, 9), "Choose 7 or 9 scale points."
        )
        # The reference fixes the baseline. A higher threshold selects a subset of it.
        super().__init__(
            s,
            replace(
                c, cut=c.cut if c.reference is not None else "", threshold=c.reference
            ),
        )
        self.cfg = c
        self.unit = "Σw" if s.mode == "sum" else "pb"
        self.reference_n = self.n.copy()
        self.base = self.count
        x = s.fields[c.cut][self.keep]
        scan = np.linspace(c.start, c.stop, c.steps + 1)
        require(
            np.all(np.diff(scan) > 0),
            "Scan resolution exceeds floating-point precision.",
        )
        self.thresholds = t = np.unique(np.append(scan, c.threshold))
        self.index = h = int(np.searchsorted(t, c.threshold))
        steps = Groups(np.searchsorted(t, x, side="left"), len(t) + 1)
        # Thresholds are strict. Slice j belongs to threshold k precisely if j > k.
        passing = np.arange(len(t) + 1)[None, :] > np.arange(len(t))[:, None]
        self.accepted = passing @ steps.n
        self.count = int(self.accepted[h])
        m = c.bins + 2
        bins = self.slots[self.keep]
        keep = x > c.threshold
        self.n = np.bincount(bins[keep], minlength=m)
        groups = Groups(bins + (~keep) * m, 2 * m)
        ref = Groups(bins, m)
        visible = (bins > 0) & (bins < m - 1)
        pv = visible & keep
        self.labels = []
        result = []
        for label, raw in s.variations(c.points):
            self.labels.append(label)
            weights = raw / self.div
            require(
                not np.any((raw != 0) & (weights == 0)),
                "Underflow after normalisation.",
            )
            finite_weights(weights)
            w = weights[self.keep]
            if len(result) == 0:
                self.signed = bool(np.any(w < 0))
                scan_q = steps.total(w * w)
                split_q = groups.total(w * w).reshape(2, m)
            absw = np.abs(w)
            sorted_w = w[steps.order]
            # Evaluate the inclusive sum directly and the tail on disjoint slices.
            slices = steps.total(w)
            tail = np.array([math.fsum(slices[k + 1 :]) for k in range(len(t))])
            # Re-sum at every cut for signed data so a small surviving term is not lost.
            if np.any(w < 0):
                tail = np.array([math.fsum(sorted_w[k:]) for k in steps.split])
            tail[self.accepted == self.base] = math.fsum(w)
            tail[h] = math.fsum(w[keep])
            a = groups.total(w)[:m]
            b = ref.total(w)
            result.append(
                (
                    tail,
                    math.fsum(w),
                    math.fsum(absw),
                    a,
                    b,
                    ref.total(absw),
                    math.fsum(w[pv]),
                    math.fsum(w[visible]),
                    math.fsum(absw[pv]),
                    math.fsum(absw[visible]),
                )
            )
        (
            self.passed,
            self.total,
            den_abs,
            self.a,
            self.b,
            b_abs,
            ai,
            bi,
            ai_abs,
            bi_abs,
        ) = map(np.array, zip(*result, strict=True))
        self.selected = self.passed[:, h]
        self.visible_a, self.visible_b = ai, bi
        self.selected_q = split_q[0]
        self.reference_q = split_q.sum(axis=0)
        self.factor = (
            1e6 if self.unit == "pb" and np.max(np.abs(self.total)) >= 1e6 else 1.0
        )
        self.display = "μb" if self.factor == 1e6 else self.unit
        self.width = width = np.diff(self.edges)
        self.locations = self.edges[:-1] + width / 2
        eff = divide(self.passed, self.total[:, None], den_abs[:, None])
        ge = divide(passing.astype(float) - eff[0, :, None], self.total[0], den_abs[0])
        self.eff = Series(eff, square_cov(ge, scan_q), s.members)
        self.rejected_q = float(math.fsum(scan_q[~passing[h]]))
        self.passed_q = float(math.fsum(scan_q[passing[h]]))
        self.base_q = math.fsum(scan_q)
        inside = np.s_[:, 1:-1]
        a, b = self.a[inside], self.b[inside]
        q = split_q[inside].reshape(-1)
        eye = np.eye(c.bins)
        unit = divide(a, ai[:, None], ai_abs[:, None])
        self.ref_density = b / width
        self.ref_shape = divide(b, bi[:, None], bi_abs[:, None]) / width
        self.density = Series(
            a / width, np.diag(self.selected_q[1:-1] / width**2), s.members
        )
        gs = divide(eye - unit[0, :, None], ai[0], ai_abs[0]) / width[:, None]
        self.shape = Series(unit / width, square_cov(gs, q[: c.bins]), s.members)
        ratio = divide(a, b, b_abs[inside])
        inv = divide(1.0, b[0], b_abs[0, 1:-1])
        # Independent pass and fail contributions, with the pass events shared by both yields.
        gp = (1 - ratio[0]) * inv
        gf = -ratio[0] * inv
        self.ratio = Series(
            ratio, square_cov(np.hstack((np.diag(gp), np.diag(gf))), q), s.members
        )
        # Ratio of shapes = bin acceptance times the inverse visible acceptance.
        factor = divide(bi, ai, ai_abs)
        factor[np.abs(bi) <= REL_FLOOR * bi_abs] = np.nan
        norm = ratio * factor[:, None]
        deriv = divide(ratio[0], ai[0], ai_abs[0])[:, None]
        jac = np.hstack(
            (
                np.diag(gp) * factor[0] + deriv * (1 - factor[0]),
                np.diag(gf) * factor[0] + deriv,
            )
        )
        self.relative = Series(norm, square_cov(jac, q), s.members)
        self.views = (self.eff, self.density, self.shape, self.ratio, self.relative)
        self.summary = {
            "reference": self.base,
            "selected": self.count,
            "reference_sum": float(self.total[0]),
            "selected_sum": float(self.selected[0]),
            "outside": int(self.n[0] + self.n[-1]),
            "signed": self.signed,
            "efficiency": self.eff.row(h),
            "replicas": s.members,
            "scale_points": c.points if s.scales else 0,
        }
