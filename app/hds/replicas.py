# SPDX-License-Identifier: GPL-3.0-only
"""Unweighted MC PDF replicas. Aggregate each full member before taking moments."""

import math

import numpy as np

from .distributions import sums
from .project import require
from .scales import EventBinning
from .weighted import finite_weights


def moments(x):
    # Shift the origin before estimating the dispersion, even for nearly flat bins.
    n, m = x.shape
    shifted = x - x[0]
    delta = np.array([math.fsum(a) / n for a in shifted.T])
    mean = np.array([math.fsum(a) / n for a in x.T])
    deviations = shifted - delta
    cov = np.empty((m, m))
    for i in range(m):
        for j in range(i + 1):
            cov[j, i] = cov[i, j] = math.fsum(deviations[:, i] * deviations[:, j]) / (
                n - 1
            )
    require(
        np.isfinite(cov).all()
        and not np.any((cov.diagonal() == 0) & np.any(shifted != 0, axis=0)),
        "PDF covariance outside numerical range.",
    )
    sd = np.sqrt(cov.diagonal())
    denom = np.outer(sd, sd)
    corr = np.full_like(cov, np.nan)
    np.divide(cov, denom, out=corr, where=denom > 0)
    np.clip(corr, -1.0, 1.0, out=corr)
    np.fill_diagonal(corr, 1.0)
    corr[sd == 0, :] = np.nan
    corr[:, sd == 0] = np.nan
    pct = np.percentile(x, [16, 50, 84], axis=0, method="linear")
    return mean, sd, pct, cov, corr


class Prediction(EventBinning):
    def __init__(self, s, c):
        require(
            type(c.points) is int and c.points in (7, 9),
            "Use a 7- or 9-point scale overlay.",
        )
        super().__init__(s, c)
        self.scales = s.scales.run(c) if s.scales else None
        self.unit = "pb" if s.mode != "sum" else "Σw"
        self.members = len(s.ids) - 1
        y = []
        totals = []
        # Last column is the inclusive contribution, including both flow bins.
        for i, raw in enumerate(s.weights):
            values = raw / self.div
            require(
                not np.any((raw != 0) & (values == 0)),
                "Weight underflow after normalisation.",
            )
            finite_weights(values)
            w = values[self.keep]
            _, a, q = sums(self.slots[self.keep], w, len(self.n))
            if i == 0:
                self.stat = np.sqrt(np.append(q, math.fsum(w * w)))
            y.append(a)
            totals.append(math.fsum(w))
        self.y = np.column_stack((np.array(y), np.array(totals)))
        self.nom = self.y[0]
        self.replicas = self.y[1:]
        self.mean, self.sd, self.pct, self.cov, self.corr = moments(self.replicas)
        self.factor = (
            1e6 if self.unit == "pb" and np.max(np.abs(self.y)) >= 1e6 else 1.0
        )
        self.display = "μb" if self.factor == 1e6 else self.unit
        self.summary = self.row(-1)
        self.summary.update(
            replicas=self.members,
            diagonal_only=math.sqrt(math.fsum(self.cov.diagonal()[:-1])),
            cov_sum=math.fsum(self.cov[:-1, :-1].flat),
        )
        if self.scales:
            require(
                np.array_equal(self.nom[:-1], self.scales.y[0])
                and self.nom[-1] == self.scales.tot[0],
                "Scale and PDF central predictions do not agree.",
            )
            self.summary.update(
                scale_low=float(self.scales.tot.min()),
                scale_high=float(self.scales.tot.max()),
            )

    def row(self, i):
        return {
            "count": self.count if i == -1 else int(self.n[i]),
            "central": float(self.nom[i]),
            "stat": float(self.stat[i]),
            "mean": float(self.mean[i]),
            "sd": float(self.sd[i]),
            "p16": float(self.pct[0, i]),
            "p50": float(self.pct[1, i]),
            "p84": float(self.pct[2, i]),
        }

    def limits(self, band):
        return (
            (self.pct[0], self.pct[2])
            if band
            else (self.mean - self.sd, self.mean + self.sd)
        )
