# SPDX-License-Identifier: GPL-3.0-only
"""Conditional toys at one hypothesis, inclusive tails, finite-MC uncertainty."""

import numpy as np
from scipy.optimize import brentq
from scipy.special import xlogy
from scipy.stats import beta, poisson

from .hypothesis import contrast, fluctuate
from .project import require


def interval(k, n, alpha=0.025):
    return [
        0.0 if not k else float(beta.ppf(alpha / 2, k, n - k + 1)),
        1.0 if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - k)),
    ]


def simple(d):
    e = d.e
    return e.n == 1 and len(e.active) == 1


def exact(d):
    if not simple(d) or not d.open:
        return None
    n = float(d.e.y[0])
    if n != int(n):
        return None
    b = d.asimov.y[0]
    p = d.null.copy()
    p[d.e.poi] = 1.0
    s = float(d.e.eval(p)[0][0] - b)

    def value(u):
        return float(np.exp(poisson.logcdf(n, b + s * u) - poisson.logcdf(n, b)))

    limit = (
        float(brentq(lambda u: value(u) - d.alpha, 0, d.cap))
        if value(d.cap) <= d.alpha
        else None
    )
    return {"limit": limit, "cls": value(d.c.probe), "p0": float(poisson.sf(n - 1, b))}


def direct(n, b, s, mu, cap):
    fitted = np.clip(n, b, b + s * cap)

    def q(m):
        return np.maximum(0.0, 2 * (m - fitted + xlogy(n, fitted / m)))

    return np.where(n > b + s * mu, 0.0, q(b + s * mu)), q(b)


def calibrate(d, step):
    c = d.c
    n = c.toys
    rng = np.random.default_rng(c.seed)
    x = float(c.probe)
    e = d.reported
    start = d.best if d.open else d.null
    tested, _ = e.solve(x, start)
    qref = d.probe[2] if d.open else d.probe[1]
    # Both distributions use their own conditional generating parameters.
    if simple(d):
        b = float(d.asimov.y[0])
        sb = float(e.eval(tested)[0][0])
        s = (sb - b) / x
        bq, zq = direct(rng.poisson(b, n), b, s, x, d.cap)
        sq, _ = direct(rng.poisson(sb, n), b, s, x, d.cap)
    else:
        sq, bq, zq = np.empty((3, n))
        for j, param in enumerate([d.null, tested]):
            for i in range(n):
                if i % max(n // 180, 1) == 0:
                    step(68 + int(31 * (j * n + i) / (2 * n)), 100)
                toy = fluctuate(e, param, rng)
                p, v = toy.solve()
                # An optimum above the tested POI maps to zero for exclusion.
                # q0, unlike that statistic, requires a valid unconstrained maximum.
                if not j and d.open:
                    require(
                        p[e.poi] < d.cap - 1e-6,
                        "Toy hit the signal cap. Increase the POI upper bound.",
                    )
                q = 0.0 if p[e.poi] >= x else contrast(toy.solve(x, p)[1], v)
                if j:
                    sq[i] = q
                else:
                    bq[i] = q
                    zq[i] = (
                        contrast(toy.solve(0.0, p)[1], v)
                        if d.open and p[e.poi] > 1.0e-6
                        else 0.0
                    )

    def count(values, q):
        return int(np.count_nonzero(values >= q - 1e-8 * max(1.0, q)))

    ks, kb = count(sq, qref), count(bq, qref)
    ls, us = interval(ks, n)
    lb, ub = interval(kb, n)
    # Coverage of the rectangle is at least 95% by Bonferroni.
    out = {
        "threshold": qref,
        "signal_tail": ks,
        "background_tail": kb,
        "cls": ks / kb if kb else None,
        "lower": ls / ub,
        "upper": us / lb if lb > 0 else None,
        "p0": None,
        "discovery_tail": None,
        "p0_band": None,
    }
    if d.open:
        k = count(zq, d.q0)
        out.update(discovery_tail=k, p0=k / n, p0_band=interval(k, n, 0.05))
    return out, np.column_stack((sq, bq, zq) if d.open else (sq, bq))
