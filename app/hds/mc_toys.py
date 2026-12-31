# SPDX-License-Identifier: GPL-3.0-only
"""Joint on/off discovery toys. One signal strength and one Poisson control per bin."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.special import xlogy

from .project import require


def statistic(n, m, tau, s):
    """Profile nonnegative backgrounds analytically, then a single common mu >= 0."""
    n, m, tau, s = (np.asarray(t, dtype=float) for t in (n, m, tau, s))
    w = 1 + tau
    null = (n + m) / w

    def ratio(y, x):
        return np.divide(y, x, out=np.zeros_like(y), where=x > 0)

    def bg(t):
        j = null - t
        k = m * t / w
        d = np.sqrt(j * j + 4 * k)
        return np.where(j >= 0, (j + d) / 2, ratio(2 * k, d - j))

    lo = np.zeros(len(n))
    if not np.any(s > 0):
        return lo
    if len(s) == 1:
        mu = np.maximum(0, (n[:, 0] - m[:, 0] / tau[0]) / s[0])
    else:
        rising = ((ratio(n, null) - 1) @ s) > 1e-12 * sum(s)
        hi = np.max(ratio(n, s), axis=1) * rising
        for _ in range(42):
            mid = (lo + hi) / 2
            t = mid[:, None] * s
            pos = ((ratio(n, t + bg(t)) - 1) @ s) > 0
            lo = np.where(pos, mid, lo)
            hi = np.where(pos, hi, mid)
        mu = (lo + hi) / 2
    t = mu[:, None] * s
    f = bg(t)
    diff = xlogy(n, ratio(t + f, null)) + xlogy(m, ratio(f, null)) - t - w * (f - null)
    q = 2 * diff.sum(axis=1)
    require(np.all(np.isfinite(q)) and min(q) > -1e-5, "Invalid toy likelihood.")
    return np.where(mu > 0, np.maximum(q, 0), 0.0)


@dataclass
class Calibration:
    expected: float
    null: np.ndarray
    alt: np.ndarray
    tails: list


def simulate(s, b, var, count, seed):
    tau = b / var
    expected = math.sqrt(statistic((s + b)[None, :], (tau * b)[None, :], tau, s)[0])
    require(
        np.max(s + b) < 1e10 and np.max(b * tau) < 1e10,
        "Toy means above 10¹⁰. Reduce the MC factor or disable toys.",
    )
    rng = np.random.Generator(np.random.PCG64(seed))

    def generate(mean):
        q = []
        for k in range(0, count, 1024):
            size = (min(1024, count - k), len(b))
            q.append(
                statistic(rng.poisson(mean, size), rng.poisson(b * tau, size), tau, s)
            )
        return np.sqrt(np.concatenate(q))

    null = generate(b)
    alt = generate(b + s)
    return summarize(expected, null, alt)


def summarize(expected, null, alt):
    count = len(null)
    tails = []
    for z in [0.0, 0.5, 1.0, 1.6448536269514722, 2.0, 2.5, 3.0, 4.0, 5.0]:
        hits = int(np.count_nonzero(null > z))
        p = hits / count
        t = 1.95996398454
        den = 1 + t * t / count
        mean = (p + t * t / (2 * count)) / den
        delta = t * math.sqrt(p * (1 - p) / count + t * t / (4 * count**2)) / den
        tails.append(
            [
                z,
                hits,
                p,
                max(0, mean - delta),
                min(1, mean + delta),
                math.erfc(z / math.sqrt(2)) / 2,
                int((alt > z).sum()) / count,
            ]
        )
    return Calibration(expected, null, alt, tails)
