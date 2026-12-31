# SPDX-License-Identifier: GPL-3.0-only
"""A common Poisson experiment for every point of a discrete mass search."""

from copy import copy

import numpy as np

from .hypothesis import contrast, fluctuate
from .project import require


def route(e):
    """Detect exactly the two linear forms with vectorisable likelihoods."""
    poi = e.book["poi"]
    if len(e.active) == 1:
        return "Known background"
    if (
        len(e.active) == 2
        and all(k == "normfactor" for k in e.types)
        and len(e.names) == 2
    ):
        j = 1 - e.poi
        if e.lo[j] == 0 and all(
            [m["name"] for m in p["modifiers"]] in ([poi], [e.names[j]])
            for r in e.regions
            for p in r["samples"]
        ):
            return "Common free rate"
    return "Full profile"


def profile(counts, b, s, cap, rate=None):
    """Poisson LRT. With one free common rate, profile the total and fit the signal fraction."""
    floating = rate is not None
    ns = counts.sum(axis=1)
    B, S = b.sum(), s.sum()
    r = s / b
    if floating:
        require(
            np.all(ns < rate * B),
            "A trial reached the background scale bound. Widen the model range.",
        )
        r = r * B / S - 1
    lo = np.zeros(len(counts))
    hi = np.full_like(lo, 1.0 if floating else cap)
    valid = (counts @ r) > (0 if floating else S) + 1e-10
    y = counts[valid]
    if len(y):
        a, h = lo[valid], hi[valid]
        for _ in range(36):
            mid = (a + h) * 0.5
            up = (y * (r / (1 + mid[:, None] * r))).sum(axis=1) > (0 if floating else S)
            a, h = np.where(up, mid, a), np.where(up, h, mid)
        lo[valid] = (a + h) * 0.5
    mu = lo * ns / S if floating else lo
    require(
        np.all(mu < cap - 1e-7),
        "A trial reached the signal cap. Increase the upper bound.",
    )
    ll = (counts * np.log1p(lo[:, None] * r)).sum(axis=1)
    return 2 * np.maximum(0, ll if floating else ll - lo * S)


def inputs(point):
    e = point.e
    params = point.null.copy()
    b = e.eval(params)[0]
    params[e.poi] = 1.0
    signal = e.eval(params)[0] - b
    if route(e) == "Common free rate":
        j = 1 - e.poi
        return b / point.null[j], signal, point.cap, e.hi[j]
    return b, signal, point.cap, None


def simulate(points, n, seed, step):
    first = points[0]
    method = route(first.e)
    rng = np.random.default_rng(seed)
    result = np.empty((n, len(points)))
    if method != "Full profile":
        terms = [inputs(p) for p in points]
        for p, t in zip(points, terms, strict=True):
            require(t[1].min() >= 0 and t[1].sum() > 0, "Invalid linear template.")
            if p.open:
                q = profile(p.e.y[None, :], *t)[0]
                require(
                    abs(p.q0 - q) < 2e-5 * (1 + q),
                    "Batch profile disagrees with the observed fit.",
                )
        # Draw rows once, outside the mass loop. Block size keeps memory bounded.
        for i in range(0, n, 512):
            k = min(n - i, 512)
            y = rng.poisson(first.asimov.y, (k, first.e.n))
            for j, t in enumerate(terms):
                result[i : i + k, j] = profile(y, *t)
            step(i + k, n)
    else:
        for i in range(n):
            trial = fluctuate(first.e, first.null, rng)
            par, loss = trial.solve(0.0, first.null)
            for j, p in enumerate(points):
                e = copy(p.e)
                e.y, e.gaussian_data, e.poisson_data = (
                    trial.y,
                    trial.gaussian_data,
                    trial.poisson_data,
                )
                fit, cost = e.solve()
                require(
                    fit[e.poi] < p.cap - 1e-6,
                    "A simulated fit reached the intensity cap.",
                )
                result[i, j] = contrast(loss, cost) if fit[e.poi] > 1.0e-6 else 0.0
            step(i + 1, n)
    require(np.isfinite(result).all(), "Non-finite scan statistic.")
    return result
