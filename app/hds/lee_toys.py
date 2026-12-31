# SPDX-License-Identifier: GPL-3.0-only
"""Correlated background-only experiments on a predeclared discrete mass grid."""

import numpy as np

from .limit_toys import dual_solver
from .project import require


class Model:
    def __init__(self, inf):
        t = inf.t
        self.d = t.d
        self.lumi = t.lumi
        self.abg = t.abg[inf.mask]
        self.asig = t.asig[inf.mask]
        self.b, self.a, self.y, self.v = inf.slice.arrays(inf.c, 1.0, self.lumi)
        self.split = len(self.d.labels)
        self.s = inf.slice.s
        self.med = inf.med
        self.c = inf.c
        self.m = np.divide(
            self.y**2, self.v, out=np.zeros_like(self.v), where=self.v > 0
        )
        self.gauss = np.any(self.abg * self.c.background != 0, axis=0)

    def arrays(self, c, mu, lumi):
        require(mu == 1 and lumi == self.lumi, "Unexpected solver normalization.")
        return self.b, self.a, self.y, self.v


def score(models):
    t = models[0]
    a = t.abg * t.c.background
    cov = np.diag(t.b + t.v[:, : t.split].sum(axis=1)) + a @ a.T
    basis = np.linalg.solve(
        np.linalg.cholesky(cov), np.column_stack([m.s for m in models])
    )
    basis /= np.linalg.norm(basis, axis=0)
    return basis, cov


def shared(models):
    t = models[0]
    require(
        len(t.b) <= 16
        and all(
            len(m.y[0]) == t.split + 1 and np.min(m.y) >= 0 and m.m.max() < 1e8
            for m in models
        )
        and t.b.max() < 1e8,
        "Full trials require positive-weight templates, at most 16 fitted bins and counts below 10⁸.",
    )
    for m in models:
        require(
            np.array_equal(t.b, m.b)
            and np.array_equal(t.abg, m.abg)
            and np.array_equal(t.y[:, : t.split], m.y[:, : m.split])
            and np.array_equal(t.v[:, : t.split], m.v[:, : m.split]),
            "All masses must share the background model.",
        )


def inputs(t, rng, size):
    n = rng.poisson(t.b, (size, len(t.b)))
    k = rng.poisson(t.m[:, : t.split], (size, len(t.b), t.split))
    z = rng.standard_normal((size, len(t.gauss))) * t.gauss
    return n, k, z


def refit(t, n, k, z):
    """Profile the same data and background auxiliaries at every signal hypothesis."""
    size = len(n)
    counts = np.broadcast_to(t.m, (size, *t.m.shape)).copy()
    counts[:, :, : t.split] = k
    point = dual_solver(t, t.c, n, counts, z)
    null, g0 = point(np.zeros(size))
    idx = g0 < 0
    result = np.zeros(size)
    if not idx.any():
        return result
    point = dual_solver(t, t.c, n[idx], counts[idx], z[idx])
    lo = np.zeros(idx.sum())
    hi = lo + t.med * 1.5
    best = null[idx].copy()
    for _ in range(16):
        q, g = point(hi)
        best = np.minimum(best, q)
        if np.all(g >= 0):
            break
        hi = np.where(g < 0, hi * 2, hi)
    else:
        raise ValueError("Unbounded toy fit. Review templates or merge bins.")
    for _ in range(16):
        x = 0.5 * (lo + hi)
        q, g = point(x)
        best = np.minimum(best, q)
        hi = np.where(g >= 0, x, hi)
        lo = np.where(g >= 0, lo, x)
    result[idx] = np.maximum(0, null[idx] - best)
    require(np.isfinite(result).all(), "Non-finite toy likelihood.")
    return result


def profile(models, seed, size, step=lambda i: None):
    shared(models)
    t = models[0]
    rng = np.random.Generator(np.random.PCG64(seed))
    out = np.empty((size, len(models)))
    for start in range(0, size, 256):
        end = min(size, start + 256)
        n, k, z = inputs(t, rng, end - start)
        for j, m in enumerate(models):
            step(start * len(models) + j * (end - start))
            out[start:end, j] = refit(m, n, k, z)
    step(size * len(models))
    return out


def gaussian(basis, seed, n):
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, 39])))
    a = rng.standard_normal((n, len(basis))) @ basis
    return np.maximum(0, a) ** 2
