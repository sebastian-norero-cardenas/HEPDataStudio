# SPDX-License-Identifier: GPL-3.0-only
"""Propagate an independent auxiliary fit through the HDS-43 event response."""

import math
from dataclasses import replace

import numpy as np

from . import nuisance as nu
from . import unfold as u
from . import unfold_inputs as inp
from .project import require

DEMOS = (
    "Scale drift   ·   +1.20 GeV",
    "Nominal   ·   closure",
    "Scale + resolution",
    "Unconstrained by data   ·   prior only",
)


def control_for(base):
    if base.src.counts:
        return None
    return {1: 0, 0: 1}.get(base.src.kind)


def demo(j, c=None, method=0, step=lambda i, n: None):
    require(type(j) is int and j in range(4), "Unknown benchmark.")
    if j == 2:
        train, (x, a, y) = inp.synthetic()
        raw = inp.pairs_csv((train, (x, a, x + 1.12 * (y - x) + 0.75)))
        src = inp.Source(4, raw)
    else:
        src = inp.sample(int(j != 1))
    base = u.Study(src, u.Config(method=method, replicas=32))
    return Study(base, c or nu.Config(), None if j == 3 else j, step)


def center(x, m):
    require(x.sum() > 0, "Nonpositive unfolded total. A centroid cannot be reported.")
    return float(x @ m / x.sum())


class Transfer:
    def __init__(self, base, c):
        self.base = base
        self.c = c
        self.n = n = base.c.bins
        self.t = base.cal.truth
        train = inp.inputs(base.src, base.c)[0][0]
        x, _, y = train
        found = np.isfinite(y)
        self.y = y[found]
        self.residual = np.where(np.isfinite(x[found]), self.y - x[found], 0.0)
        i = np.searchsorted(base.edges, x[found], side="right") - 1
        self.col = np.where((i >= 0) & (i < n), i, n)
        self.score = (
            base.edges[:-1] + base.edges[1:] - base.edges[0] - base.edges[-1]
        ) / (base.edges[-1] - base.edges[0])

    def counts(self, z):
        # Reassign common training events, including migrations from outside. No test information.
        mass = (
            self.y
            + z[0] * self.c.scale
            + math.expm1(z[1] * math.log1p(self.c.width)) * self.residual
        )
        j = np.searchsorted(self.base.edges, mass, side="right") - 1
        n = self.n
        codes = np.where((j >= 0) & (j < n), j, n) * (n + 1) + self.col
        a = np.bincount(codes, minlength=(n + 1) ** 2).reshape(n + 1, n + 1)
        return a[:n, :n], a[:n, n]

    def operator(self, z, cells, feed, t):
        require(
            np.all(t > 0) and np.all(cells.sum(0) > 0),
            "Variation has an empty response column. Merge bins or reduce the variation.",
        )
        weight = np.exp(math.log1p(self.c.tilt) * z[3] * self.score)
        seen = cells.sum(1) + (feed if self.base.test else 0)
        weight *= (
            math.exp(z[2] * math.log1p(self.c.rate)) * seen.sum() / (weight @ seen)
        )
        op = (cells / t) * weight[:, None]
        bg = feed * self.base.exposure * weight if self.base.test else self.base.b
        return op, bg

    def solve(self, z, counts=None, mc=None, obs=None):
        cells, feed = self.counts(z) if counts is None else counts
        t = self.t
        if mc is not None:
            miss = t - cells.sum(0)
            cells = mc.poisson(cells)
            t = cells.sum(0) + mc.poisson(miss)
            if self.base.test:
                feed = mc.poisson(feed)
        op, b = self.operator(z, cells, feed, t)
        if self.base.c.method:
            s = np.linalg.svd(op, compute_uv=False)
            k = self.base.c.rank
            require(
                k == len(s) or s[k - 1] - s[k] > 1.0e-10 * s[0],
                "Unstable SVD truncation.",
            )
        y = self.base.y if obs is None else obs
        require(
            not np.any((op.sum(1) + b == 0) & (y > 0)),
            "Observed row outside response support.",
        )
        x = u.estimate(op, y, b, t, self.base.c)
        require(np.all(np.isfinite(x)) and x.sum() > 0, "Nonphysical solution.")
        return x, op, b


class Study:
    def __init__(self, base, c, aux, step=lambda i, n: None):
        require(
            not base.diagnostic and not base.src.linked,
            "Requires an independent observation and training events.",
        )
        if type(aux) is int:
            require(
                (
                    aux == control_for(base)
                    or (aux == 2 and base.src.kind == 4 and not base.src.counts)
                ),
                "Synthetic control incompatible with this study.",
            )
            if aux == 2:
                train, (x, a, y) = inp.synthetic()
                require(
                    base.src.raw
                    == inp.pairs_csv((train, (x, a, x + 1.12 * (y - x) + 0.75))),
                    "Mixed sample changed.",
                )
        require(aux is None or type(aux) in (int, bytes), "Invalid auxiliary sample.")
        self.base, self.c = base, c
        self.ctrl = ctrl = nu.Control(c, aux)
        self.reco = tr = Transfer(base, c)
        require(
            len(tr.y) * c.trials <= 180000000,
            "Reduce trials for a large training sample.",
        )
        self.m = (base.edges[:-1] + base.edges[1:]) * 0.5
        self.flags = []
        center(base.x, self.m)
        self.nominal = tr.solve(np.zeros(4))[0]
        require(
            np.allclose(base.x, self.nominal, atol=1e-7, rtol=1e-9),
            "Original unfolding did not reproduce.",
        )
        self.moved = tr.counts(ctrl.z)
        self.x, self.R, self.b = tr.solve(ctrl.z, self.moved)
        self.refold = self.R @ self.x + self.b
        self.profiled = np.array(
            [[tr.solve(p)[0] for p in row] for row in ctrl.profile]
        )
        self.impacts = np.stack(
            [
                [x.sum() - self.x.sum(), center(x, self.m) - center(self.x, self.m)]
                for x in self.profiled.reshape(-1, len(self.m))
            ]
        ).reshape(4, 2, 2)
        self.anchors = np.array(
            [[tr.solve(sign * v)[0] for sign in (-1, 1)] for v in np.eye(4)]
        )
        self.closure = u.distance(self.x, base.truth)
        self.refold_error = u.distance(self.refold, base.y)
        if not ctrl.active:
            self.flags.append("Prior only. No auxiliary constraint.")
        if ctrl.active and ctrl.after > 2 * len(ctrl.y):
            self.flags.append("Large residual control deviance.")
        if np.max(abs(ctrl.z)) > 1:
            self.flags.append("Control fit extends beyond a template anchor.")
        if np.any(self.x < 0) or np.any(self.refold < 0):
            self.flags.append("Negative bins retained.")
        if self.base.src.kind == 2:
            self.flags.append("PYTHIA only. Variations are sensitivity tests.")
        self.propagate(step)

    def propagate(self, step):
        a, tr, c = self.ctrl, self.reco, self.c
        g, dy, mc = [
            np.random.default_rng(s) for s in np.random.SeedSequence(c.seed).spawn(3)
        ]
        chol = np.linalg.cholesky(a.cov)
        results = []
        profiles = []
        self.rejected = 0
        for k in range(c.trials):
            if k % 8 == 0:
                step(k, c.trials)
            z = a.z + chol @ g.normal(size=4)
            y = dy.poisson(self.base.y)
            try:
                require(max(abs(z)) <= nu.LIMIT, "Draw outside domain.")
                moved = tr.counts(z)
                sy = tr.solve(z, moved)[0]
                stat = tr.solve(a.z, self.moved, mc, y)[0]
                both = tr.solve(z, moved, mc, y)[0]
            except ValueError:
                self.rejected += 1
                continue
            results.append((stat, sy, both))
            profiles.append(z)
        require(
            self.rejected <= 0.05 * c.trials,
            "Over 5% unusable replicas. Check support, binning or calibration.",
        )
        if self.rejected:
            self.flags.append(f"{self.rejected} unusable replicas excluded.")
        self.draws = np.array(results)
        self.coordinates = np.array(profiles)
        self.stat, self.syst, self.total = map(u.cov, self.draws.transpose(1, 0, 2))
        self.corr = u.correlation(self.total)
        self.sd = np.sqrt(self.total.diagonal())
        self.integrated = np.std(self.draws.sum(2), axis=0, ddof=1)
        step(c.trials, c.trials)


def revise(base, c, aux, method, regularization, step):
    b = base.c
    if (method, regularization) != (b.method, b.steps if not b.method else b.rank):
        cfg = replace(b, method=method, **{("steps", "rank")[method]: regularization})
        base = u.Study(base.src, cfg, step)
    return Study(base, c, aux, step)
