# SPDX-License-Identifier: GPL-3.0-only
"""Joint discovery fit with finite templates, conditional on the nominal weights."""

import math
from dataclasses import dataclass, replace

import numpy as np

from . import binned as bn
from . import mc_toys
from .project import require


@dataclass(frozen=True)
class Config:
    factor: float = 1.0
    minimum: float = 20.0
    limit: int = 10
    retain: float = 99.0
    target: float = 95.0
    manual: tuple | None = None
    seed: int = 36125
    toys: int = 2048


METHODS = ("BB by process", "Poisson lite", "Gaussian lite")


def validate(r, c):
    for x, lo, hi in [
        (c.factor, 0.01, 1e6),
        (c.minimum, 0, 1e9),
        (c.retain, 50, 100),
        (c.target, 50, 99.99),
    ]:
        require(
            bn.sb.valid(x) and lo <= x <= hi, f"Use a finite value in [{lo:g}, {hi:g}]."
        )
    require(
        type(c.limit) is int and 1 <= c.limit <= min(16, r.c.cells),
        "Use up to 16 groups within the fine grid.",
    )
    require(
        type(c.seed) is int and 0 <= c.seed < 2**32,
        "Seed must be an unsigned 32-bit integer.",
    )
    require(
        type(c.toys) is int and (c.toys == 0 or 100 <= c.toys <= 50000),
        "Choose zero or 100–50,000 toys per hypothesis.",
    )
    if c.manual is not None:
        bn.validate(r.d, replace(r.c, manual=c.manual))


@dataclass
class Fit:
    z: float
    theta: np.ndarray
    fitted: np.ndarray
    poisson: np.ndarray
    aux: np.ndarray
    scale: np.ndarray
    shift: np.ndarray
    steps: int

    @property
    def penalty(self):
        return float(self.theta @ self.theta)


def profile(s, a, y, v, method=0, *, observations=None):
    """Minimize the dual in one coordinate per data bin, with signed MC strata."""
    s, a, y, v = (np.asarray(t, dtype=float) for t in (s, a, y, v))
    require(
        method in (0, 1, 2)
        and s.ndim == 1
        and len(s) > 0
        and a.ndim == 2
        and y.ndim == 2
        and v.shape == y.shape
        and len(s) == len(a) == len(y)
        and all(np.isfinite(t).all() for t in (s, a, y, v))
        and np.all(s >= 0)
        and np.all(v >= 0)
        and np.all((y != 0) | (v == 0)),
        "Invalid finite-template inputs.",
    )
    b = y.sum(axis=1)
    require(np.all(b > 0), "Each fitted bin needs positive total background.")
    n = b + s
    if observations is not None:
        n = np.asarray(observations, dtype=float)
        require(
            method == 0
            and n.shape == b.shape
            and np.isfinite(n).all()
            and np.all(n > 0),
            "A positive reference count is required in each interval.",
        )
    if method == 1:
        y = b[:, None]
        v = v.sum(axis=1, keepdims=True)
    if method == 2:
        vv = v.sum(axis=1)
        augmented = np.column_stack([a, np.diag(np.sqrt(vv))])
        p = bn.fit(s, b, augmented)
        j = a.shape[1]
        return Fit(
            p.z,
            p.theta[:j],
            p.fitted,
            p.terms,
            p.theta[j:] ** 2,
            np.empty((len(s), 0)),
            np.sqrt(vv) * p.theta[j:],
            p.steps,
        )
    # A zero variance denotes a fixed component. A zero yield with zero
    # variance has no auxiliary measurement and contributes no shift.
    w = np.divide(v, y, out=np.zeros_like(v), where=y != 0)
    m = np.divide(y, w, out=np.zeros_like(y), where=w != 0)
    cov = a @ a.T
    u = np.zeros_like(s)
    for step in range(90):
        d = 1 + w * u[:, None]
        z = 1 - u
        g = n / z - (y / d).sum(axis=1) + cov @ u
        h = cov + np.diag(n / (z * z) + (v / d**2).sum(axis=1))
        du = np.linalg.solve(h, g)
        gain = float(g @ du)
        if gain <= 1e-18 * (1 + float(u @ u)):
            break
        # The exact objective difference uses log1p for both sorts of constraints.
        l = du / z
        k = -w * du[:, None] / d
        alpha = 1 / max(1.0, -1.02 * float(min(l.min(), k.min())))
        quad = 0.5 * float(du @ cov @ du)
        for _ in range(50):
            t = alpha * l
            e = alpha * k
            rest = (
                float(n @ (t - np.log1p(t)) + (m * (e - np.log1p(e))).sum())
                + alpha**2 * quad
            )
            if rest <= 0.999 * alpha * gain:
                u -= alpha * du
                break
            alpha *= 0.5
        else:
            raise ValueError("MC profile step failed. Merge sparse groups.")
    else:
        raise ValueError("MC fit did not converge. Review the inputs.")
    theta = -a.T @ u
    change = -w * u[:, None] / d
    shift = (y * change).sum(axis=1)
    fitted = b + shift + a @ theta
    require(
        np.all(fitted > 0) and np.allclose(fitted, n / z, rtol=3e-7, atol=1e-7),
        "MC profile is poorly conditioned. Review weights.",
    )
    # Evaluate gamma - 1 - log(gamma) accurately even with near-infinite MC.
    loss = change - np.log1p(change)
    small = np.abs(change) < 1e-4
    t = change[small]
    loss[small] = t * t * (0.5 - t / 3 + t * t / 4 - t**3 / 5)
    aux = 2 * (m * loss).sum(axis=1)
    terms = bn.dev(n - fitted, fitted)
    q = math.fsum(terms) + math.fsum(aux) + float(theta @ theta)
    require(math.isfinite(q), "Nonfinite likelihood.")
    return Fit(math.sqrt(q), theta, fitted, terms, aux, 1 + change, shift, step)


def divide(x, y):
    return np.divide(x, y, out=np.zeros_like(x, dtype=float), where=y != 0)


def strata(r):
    labels = []
    y = []
    v = []
    entries = []
    for p in r.d.r.backgrounds:
        x = p.sample.src.fields[r.c.field][p.selected]
        w = p.w[p.selected]
        idx = np.searchsorted(r.edges[1:-1], x, side="right")
        for sign in [1, -1]:
            keep = w * sign > 0
            if sign < 0 and not keep.any():
                continue
            g = bn.sb.Groups(idx[keep], r.c.cells)
            labels.append((p.name, sign))
            y.append(g.total(w[keep]))
            v.append(g.total(w[keep] ** 2))
            entries.append(np.bincount(idx[keep], minlength=r.c.cells))
    return labels, np.asarray(y).T, np.asarray(v).T, np.asarray(entries).T


class Study:
    def __init__(self, r, c):
        validate(r, c)
        self.r = r
        self.c = c
        self.labels, self.y, self.v, self.entries = strata(r)
        require(
            np.allclose(self.y.sum(axis=1), r.b)
            and np.allclose(self.v.sum(axis=1), r.squares[1:].sum(axis=0)),
            "Inconsistent fine cells.",
        )
        self.signed = any(sign < 0 for _, sign in self.labels)
        variance = self.v.sum(axis=1)
        self.total_eff = float(r.b.sum() ** 2 / variance.sum())
        require(
            self.total_eff * c.factor >= c.minimum - 1e-10,
            "Minimum effective count exceeds the full selection. Lower Min effective.",
        )

        def eligible(i, j, b):
            vv = math.fsum(variance[i:j])
            return vv > 0 and b * b * c.factor >= vv * c.minimum * (1 - 1e-12)

        def score(cuts, s, b, a):
            return profile(
                s, a, bn.merge(self.y, cuts), bn.merge(self.v, cuts) / c.factor
            ).z

        self.candidates = bn.frontier(
            r.s,
            r.b,
            r.a,
            replace(r.c, max_bins=c.limit),
            admissible=eligible,
            profile=score,
        )
        self.best = max(t.z for t in self.candidates)
        self.front_ref = [
            bn.fit(
                bn.merge(r.s, t.splits),
                bn.merge(r.b, t.splits),
                bn.merge(r.a, t.splits),
                False,
            )
            for t in self.candidates
        ]
        self.recommended = next(
            i
            for i, t in enumerate(self.candidates)
            if t.z + 1e-12 >= self.best * c.retain / 100
        )
        self.rec = self.candidates[self.recommended].splits
        self.source = score(r.splits, r.ss, r.bb, r.aa)
        self.splits = cuts = r.splits if c.manual is None else c.manual
        self.edges = r.edges[[0, *cuts, r.c.cells]]
        self.s, self.b, self.a, self.yy, self.vv, self.raw, self.sig2 = [
            bn.merge(t, cuts)
            for t in (r.s, r.b, r.a, self.y, self.v, self.entries, r.squares[0])
        ]
        require(
            np.all(self.b > 0) and np.all(self.b >= r.c.minimum),
            "Respect the original minimum background in every fitted bin.",
        )
        self.count = len(self.b)
        self.base = bn.fit(self.s, self.b, self.a)
        self.var = self.vv.sum(axis=1)
        self.neff = self.b**2 / self.var
        self.s_eff = divide(self.s**2, self.sig2)
        self.weighted = bool(
            np.any(np.abs(self.raw - divide(self.yy**2, self.vv)) > 1e-7)
        )
        self.below = self.neff * c.factor + 1e-9 < c.minimum
        self.fits = self.at(c.factor)
        self.p = self.fits[0]
        by_process = bn.merge(r.matrix.transpose(1, 0, 2), cuts) @ self.p.theta
        for j, bg in enumerate(r.d.r.backgrounds):
            for k, (name, _) in enumerate(self.labels):
                if name == bg.name:
                    by_process[:, j] += self.yy[:, k] * self.p.scale[:, k]
        self.negative = bool(np.any(by_process < -1e-8))
        self.loss = self.base.z - self.p.z
        require(
            min(t.z for t in self.fits) >= 0
            and max(t.z for t in self.fits) <= self.base.z + 1e-6,
            "Unexpected nested-fit ordering.",
        )
        self.grid = np.unique(
            np.append(np.geomspace(0.1, 100, 25), [1.0, 10.0, float(c.factor)])
        )
        self.scan = [self.at(f) for f in self.grid]
        self.needed = self.budget()
        self.toys = None
        if c.toys and np.any(self.s > 0):
            self.toys = mc_toys.simulate(
                self.s, self.b, self.var / c.factor, c.toys, c.seed
            )

    def at(self, f):
        return tuple(profile(self.s, self.a, self.yy, self.vv / f, i) for i in range(3))

    def budget(self):
        if self.base.z <= 0:
            return None
        goal = self.base.z * self.c.target / 100

        def passed(f):
            return profile(self.s, self.a, self.yy, self.vv / f).z >= goal

        if passed(1.0):
            return 1.0
        if not passed(1e6):
            return None
        lo, hi = 1.0, 1e6
        for _ in range(36):
            mid = math.sqrt(lo * hi)
            if passed(mid):
                hi = mid
            else:
                lo = mid
        return hi


def run(r, c=None):
    if c is None:
        c = Config(
            limit=min(r.c.cells, 10),
            minimum=min(20.0, float(r.b.sum() ** 2 / r.squares[1:].sum()) / 4),
        )
    try:
        with np.errstate(divide="raise", over="raise", invalid="raise"):
            return Study(r, c)
    except (ArithmeticError, np.linalg.LinAlgError) as e:
        raise ValueError(
            "Invalid numerical scale for finite MC. Review weights or merge bins."
        ) from e
