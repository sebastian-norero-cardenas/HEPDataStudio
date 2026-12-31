# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-template and complete upper-limit calibration."""

import math
from dataclasses import dataclass

import numpy as np

from .project import require


@dataclass
class Toys:
    mu: float
    q: float
    b: np.ndarray
    sb: np.ndarray

    @property
    def b_hits(self):
        return int(np.count_nonzero(self.b >= self.q - 1e-8))

    @property
    def sb_hits(self):
        return int(np.count_nonzero(self.sb >= self.q - 1e-8))

    @property
    def cls(self):
        return self.sb_hits / self.b_hits if self.b_hits else None

    @property
    def clsb(self):
        return self.sb_hits / len(self.sb)

    @property
    def se(self):
        if not self.b_hits or not self.sb_hits:
            return None
        return self.cls * math.sqrt(
            1 / self.b_hits + 1 / self.sb_hits - 2 / len(self.sb)
        )


def fixed_q(n, b, s, mu):
    lo = np.zeros(len(n))
    hi = lo + mu
    for _ in range(38):
        mid = (lo + hi) / 2
        up = ((n / (b + mid[:, None] * s) - 1) @ s) > 0
        lo = np.where(up, mid, lo)
        hi = np.where(up, hi, mid)
    best = b + ((lo + hi) / 2)[:, None] * s
    test = b + mu * s
    return 2 * np.maximum(0, (test - best - n * np.log(test / best)).sum(axis=1))


def quick(r):
    t = r.t
    mu = r.impact[-1][1]
    b = t.b
    s = t.s
    require(
        mu is not None and np.max(b + mu * s) < 1.0e11,
        "Disable toys for extreme yields.",
    )
    q = float(fixed_q(b[None, :], b, s, mu)[0])
    rng = np.random.Generator(np.random.PCG64(r.c.seed))

    def generate(rate):
        return np.concatenate(
            [
                fixed_q(
                    rng.poisson(rate, size=(min(1024, r.c.toys - j), len(b))), b, s, mu
                )
                for j in range(0, r.c.toys, 1024)
            ]
        )

    return Toys(mu, q, generate(b), generate(b + mu * s))


def dual_solver(t, c, n, k, z):
    """Dual fixed-strength fits for positive templates. Zeros activate box constraints."""
    b, A, Y, V = t.arrays(c, 1.0, t.lumi)
    del A
    split = t.d.yy.shape[1]
    w = np.divide(V, Y, out=np.zeros_like(Y), where=Y > 0)
    f = np.where(V == 0, Y, 0.0)
    aa = t.abg * c.background
    ss = t.asig * c.signal

    def point(x):
        a = aa + x[:, None, None] * ss
        w0 = np.broadcast_to(w, k.shape).copy()
        w0[:, :, split:] *= x[:, None, None]
        fixed = f[:, :split].sum(axis=1) + x[:, None] * f[:, split:].sum(axis=1)
        rhs = fixed + (a @ z[:, :, None])[:, :, 0]
        cov = a @ a.transpose(0, 2, 1)
        lower = -(1 - 1e-10) / np.maximum(w0.max(axis=2), 1.0e-10)
        u = np.zeros_like(n, dtype=float)

        def objective(v):
            return (
                -(n * np.log1p(-v)).sum(axis=1)
                - (k * np.log1p(w0 * v[:, :, None])).sum(axis=(1, 2))
                + (v * (0.5 * (cov @ v[:, :, None])[:, :, 0] - rhs)).sum(axis=1)
            )

        ix = np.arange(len(b))
        for _ in range(80):
            den = 1 + w0 * u[:, :, None]
            ratio = w0 / den
            g = (
                n / (1 - u)
                - (k * ratio).sum(axis=2)
                + (cov @ u[:, :, None])[:, :, 0]
                - rhs
            )
            blocked = ((u <= lower) & (g > 0)) | ((u >= 1 - 1e-10) & (g < 0))
            h = cov.copy()
            h[:, ix, ix] += n / (1 - u) ** 2 + (k * ratio * ratio).sum(axis=2) + 1.0e-10
            free = ~blocked
            h *= free[:, :, None] * free[:, None, :]
            h[:, ix, ix] += blocked
            delta = np.linalg.solve(h, (g * free)[:, :, None])[:, :, 0]
            active = (delta * g).sum(axis=1) > 1e-12
            if not active.any():
                break
            start = objective(u)
            alpha = np.ones(len(u))
            for _ in range(48):
                cand = np.clip(u - alpha[:, None] * delta, lower, 1 - 1e-10)
                slope = (g * (cand - u)).sum(axis=1)
                bad = active & (
                    (slope >= 0) | (objective(cand) > start + 1e-4 * slope + 1.0e-12)
                )
                if not bad.any():
                    break
                alpha[bad] *= 0.5
            else:
                raise ValueError(
                    "Full toy line search failed. Try coarser positive templates."
                )
            u[active] = cand[active]
        else:
            raise ValueError(
                "Full toy fit did not converge. Review empty bins and effective counts."
            )
        theta = z - (a.transpose(0, 2, 1) @ u[:, :, None])[:, :, 0]
        signal = (
            f[:, split:].sum(axis=1)
            + (k[:, :, split:] * w[:, split:] / den[:, :, split:]).sum(axis=2)
            + theta @ ss.T
        )
        deriv = (signal * u).sum(axis=1)
        return -2 * objective(u), deriv

    return point


def joint_batch(t, c, mu, n, k, z):
    point = dual_solver(t, c, n, k, z)
    lo = np.zeros(len(n))
    hi = lo + mu
    qtest, _top = point(hi)
    qzero, _bottom = point(lo)
    best = np.minimum(qzero, qtest)
    # Bracket the conditional maximum on [0, mu] for the one-sided statistic.
    for _ in range(15):
        x = (lo + hi) / 2
        q, g = point(x)
        best = np.minimum(best, q)
        hi = np.where(g >= 0, x, hi)
        lo = np.where(g >= 0, lo, x)
    return np.maximum(0, qtest - best)


def full(r, step=lambda _: None):
    c = r.c
    t = r.t
    require(
        not r.d.signed
        and len(t.signs) == 1
        and len(t.b) <= 16
        and 100 <= c.toys <= 5000,
        "Full calibration needs positive weights, up to 16 bins and 100–5,000 toys per hypothesis.",
    )
    b, a, y, v = t.arrays(c, 1.0, t.lumi)
    m = np.divide(y * y, v, out=np.zeros_like(v), where=v > 0)
    require(
        np.max(m) < 1.0e8 and max(b + r.mu * t.s) < 1e8,
        "Reduce the effective counts for calibration.",
    )
    ref = joint_batch(t, c, r.mu, b[None, :], m[None, :, :], np.zeros((1, a.shape[1])))[
        0
    ]
    require(abs(ref - r.p.z**2) < 1e-5, "Asimov toy cross-check failed.")
    rng = np.random.Generator(np.random.PCG64(c.seed))
    samples = []
    for i, inject in enumerate([0.0, r.mu]):
        blocks = []
        for j in range(0, c.toys, 128):
            step(i * c.toys + j)
            size = min(128, c.toys - j)
            n = rng.poisson(b + inject * t.s, size=(size, len(b)))
            k = rng.poisson(m, size=(size, *m.shape))
            z = rng.normal(size=(size, a.shape[1]))
            blocks.append(joint_batch(t, c, r.mu, n, k, z))
        samples.append(np.concatenate(blocks))
    return Toys(r.mu, r.p.z**2, *samples)
