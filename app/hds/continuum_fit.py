# SPDX-License-Identifier: GPL-3.0-only
"""Extended binned Poisson fits with integrated positive continua and normalized signals."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import betainc, ndtr, wofz, xlogy

from .project import require

MODELS = (
    "Exponential",
    "Power law",
    "Log-parabola",
    "Bernstein",
    "Exp. Chebyshev",
    "Laurent",
)
NODES, WEIGHTS = np.polynomial.legendre.leggauss(16)


def dev(n, y):
    return 2 * (y - n + xlogy(n, n) - xlogy(n, y))


def points(edges):
    return (
        (edges[1:] + edges[:-1])[:, None] + np.diff(edges)[:, None] * NODES
    ) * 0.5, np.diff(edges)[:, None] * WEIGHTS * 0.5


class Background:
    def __init__(self, x, kind, order):
        self.kind = kind
        a, b = x[0], x[-1]
        self.width = np.diff(x)
        self.pos = kind in (3, 5)
        self.name = MODELS[kind] + (f" {order}" if kind in (3, 4) else "")
        if self.pos:
            if kind == 3:
                z = (x - a) / (b - a)
                A = np.stack(
                    [
                        np.diff(betainc(i + 1, order - i + 1, z))
                        for i in range(order + 1)
                    ]
                )
            else:
                A = np.stack(
                    [-np.diff((x / a) ** (1 - j)) / (j - 1) for j in (2, 4, 6)]
                )
            self.A = A / A.sum(axis=1, keepdims=True)
            self.k = len(A)
        else:
            t, self.weights = points(x)
            z = 2 * (t - a) / (b - a) - 1
            u = 2 * np.log(t / a) / math.log(b / a) - 1
            if kind == 0:
                terms = [z]
            elif kind == 1:
                terms = [u]
            elif kind == 2:
                terms = [u, 2 * u**2 - 1]
            else:
                terms = list(
                    np.moveaxis(np.polynomial.chebyshev.chebvander(z, order), -1, 0)[1:]
                )
            self.terms = np.stack([np.ones_like(t), *terms])
            self.k = len(self.terms)
            self.matrix = self.terms.reshape(self.k, -1)

    def init(self, total):
        if self.pos:
            return np.full(self.k, total / self.k)
        return np.r_[math.log(total / self.width.sum()), np.zeros(self.k - 1)]

    def evaluate(self, p):
        if self.pos:
            return p @ self.A, self.A
        cells = np.exp(p @ self.matrix).reshape(self.weights.shape) * self.weights
        return cells.sum(1), np.einsum("ijk,jk->ij", self.terms, cells)


class Line:
    def __init__(self, x, c):
        self.x = x
        self.c = c
        self.nodes, self.weights = points(x)

    def signal(self, m, w):
        e = self.x - m
        if self.c.shape == 0:
            u = e / w
            s = np.where(u[:-1] >= 0, -np.diff(ndtr(-u)), np.diff(ndtr(u)))
            f = -np.exp(-0.5 * u * u) / (w * math.sqrt(2 * math.pi))
            dm = np.diff(f)
            dw = np.diff(f * u)
        elif self.c.shape == 1:
            a = w / 2
            s = np.diff(np.arctan(e / a)) / np.pi
            f = -1 / (np.pi * (e * e + a * a))
            dm = a * np.diff(f)
            dw = 0.5 * np.diff(e * f)
        else:
            a = 1 / (self.c.resolution * math.sqrt(2))
            z = (self.nodes - m + 1j * w * 0.5) * a
            val = wofz(z)
            slope = a * (-2 * z * val + 2j / math.sqrt(math.pi))
            s = (val.real * self.weights).sum(1)
            dm = -(slope.real * self.weights).sum(1)
            dw = -0.5 * (slope.imag * self.weights).sum(1)
        norm = s.sum()
        s = s / norm
        return s, (dm - s * dm.sum()) / norm, (dw - s * dw.sum()) / norm


@dataclass
class Fit:
    d: float
    p: np.ndarray
    mass: float
    width: float
    count: float
    bg: np.ndarray
    mu: np.ndarray
    quality: float
    background_boundary: bool


def solve(
    model,
    observed,
    base,
    line=None,
    *,
    mask=None,
    initial=None,
    fixed=None,
    signed=False,
    signal=None,
):
    """Fit rates and shape parameters. Signal coordinates ordered as mass, width, count."""
    n = observed if mask is None else observed[mask]
    fixed = {} if fixed is None else fixed
    k = model.k
    p = base.copy()
    N = float(n.sum())
    sqrt = math.sqrt(max(1, N))
    lim = 5 * max(1, N)
    if model.pos:
        scales = np.full(k, math.sqrt(max(10, p.sum())))
        bounds = [(1e-9, lim)] * k
    else:
        scales = np.full(k, 1 / math.sqrt(max(10, model.evaluate(p)[0].sum())))
        bounds = [(-45.0, 45.0)] + [(-16.0, 16.0)] * (k - 1)
    active = []
    if line is not None:
        c = line.c
        m, w, y = initial
        u0 = np.array([m, w, y], float)
        for a, h in fixed.items():
            u0[a] = h
        if signal is None and 0 in fixed and 1 in fixed:
            signal = line.signal(u0[0], u0[1])
        active = [a for a in range(3) if a not in fixed]
        bl = [(c.start, c.stop), (c.narrow, c.broad), (-N if signed else 0.0, lim)]
        factor = max(1.0, float(y) / sqrt)
        scale = [max(0.025, w * 0.25 / factor), max(0.04, w * 0.55 / factor), sqrt]
        bounds += [bl[a] for a in active]
        p = np.r_[p, u0[active]]
        scales = np.r_[scales, [scale[a] for a in active]]
    lo, hi = np.array(bounds).T / scales
    x0 = np.clip(p / scales, lo, hi)

    def evaluate(v, last=False):
        value = v * scales
        bg, db = model.evaluate(value[:k])
        if line is None:
            m = w = y = 0.0
            pred = bg
            mat = db
        else:
            u = u0.copy()
            u[active] = value[k:]
            m, w, y = u
            sig, dm, dw = signal if signal is not None else line.signal(m, w)
            pred = bg + y * sig
            if active:
                jac = [dm * y, dw * y, sig]
                mat = np.vstack([db, *[jac[a] for a in active]])
            else:
                mat = db
        if mask is not None:
            pred = pred[mask]
            mat = mat[:, mask]
        if last:
            return value[:k], m, w, y, bg, pred
        # Extend the objective smoothly below a small positive mean for trial steps.
        clipped = np.maximum(pred, 1.0e-10)
        score = 1 - n / clipped
        delta = np.minimum(pred - 1e-10, 0.0)
        val = (
            clipped - n + xlogy(n, n / clipped) + delta * (score + delta * 1e6)
        ).sum()
        return val, (mat @ (score + 2e6 * delta)) * scales

    result = minimize(
        evaluate,
        x0,
        method="L-BFGS-B",
        bounds=list(zip(lo, hi, strict=True)),
        jac=True,
        options={"ftol": 2.0e-13, "gtol": 2.0e-7, "maxiter": 240, "maxls": 60},
    )
    v = result.x

    def station(v):
        g = evaluate(v)[1]
        return float(np.max(abs(np.clip(v - g, lo, hi) - v)))

    quality = station(v)
    if quality > 2.0e-4:
        other = minimize(
            evaluate,
            v,
            method="SLSQP",
            bounds=list(zip(lo, hi, strict=True)),
            jac=True,
            options={"ftol": 1.0e-12, "maxiter": 350},
        )
        if station(other.x) < quality:
            v = other.x
            quality = station(v)
    params, m, w, y, bg, pred = evaluate(v, True)
    require(
        quality < 0.002 and np.min(pred) > 0 and np.isfinite(pred).all(),
        f"{model.name} fit did not converge. Review the range or the selected models.",
    )
    return Fit(
        max(0.0, float(dev(n, pred).sum())),
        params,
        float(m),
        float(w),
        float(y),
        bg,
        pred,
        quality,
        any(
            min(val - a, b - val) < 1.0e-6
            for val, (a, b) in zip(params, bounds[:k], strict=True)
        ),
    )
