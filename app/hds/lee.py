# SPDX-License-Identifier: GPL-3.0-only
"""Global background tail over the full, discrete HDS-38 family."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.special import betaincinv, ndtr, ndtri

from . import lee_toys as lt
from . import observed as ob
from .project import require

METHODS = ("Gaussian score", "Profile toys")
DEMO = (
    "Nine masses   ·   released demo",
    "Nine masses   ·   blind design",
    "X125   ·   single test",
    "Nine masses   ·   background demo",
)


@dataclass(frozen=True)
class Config:
    gaussian: int = 65536
    trials: int = 0
    seed: int = 39125
    confidence: int = 95
    target: float = 2.0


def check(c):
    require(
        type(c.gaussian) is int and 256 <= c.gaussian <= 262144,
        "Choose 256–262,144 Gaussian draws.",
    )
    require(
        type(c.trials) is int and (c.trials == 0 or 64 <= c.trials <= 32768),
        "Choose 64–32,768 full trials or 0 for Gaussian only.",
    )
    require(type(c.seed) is int and 0 <= c.seed < 2**32, "Use an unsigned 32-bit seed.")
    require(
        type(c.confidence) is int and c.confidence in (68, 90, 95, 99),
        "Choose a supported interval.",
    )
    require(
        type(c.target) in (int, float) and 0.05 <= c.target <= 8.0,
        "Choose a design threshold from 0.05 to 8σ.",
    )


def zvalue(p):
    return float(-ndtri(p)) if 0.0 < p < 1.0 else None


@dataclass(frozen=True)
class Tail:
    hits: int
    n: int
    p: float
    low: float
    high: float
    z: float | None
    zlow: float | None
    zhigh: float | None


def interval(k, n, cl):
    k = int(k)
    a = (1 - cl / 100) / 2
    low = float(betaincinv(k, n - k + 1, a)) if k else 0.0
    high = float(betaincinv(k + 1, n - k, 1 - a)) if k < n else 1.0
    return Tail(k, n, k / n, low, high, zvalue(k / n), zvalue(high), zvalue(low))


def exceed(values, q):
    return int(np.count_nonzero(values >= q - 1e-8))


def iid(p, n):
    return -math.expm1(n * math.log1p(-p))


class Ensemble:
    def __init__(self, d, arr, method):
        n, m = arr.shape
        self.n = n
        self.samples = arr
        self.method = method
        self.maximum = arr.max(axis=1)
        self.index = np.argmax(arr, axis=1)
        self.index[self.maximum <= 1e-10] = -1
        self.nulls = int(np.sum(self.index < 0))
        self.frequency = np.bincount(self.index + 1, minlength=m + 1)[1:]
        self.tail = interval(exceed(self.maximum, d.q), n, d.c.confidence)
        self.local = interval(exceed(arr[:, d.winner], d.q), n, d.c.confidence)
        self.factor = (
            self.tail.hits / self.local.hits if self.local.hits and d.q > 0 else None
        )
        self.points = []
        for i, q in enumerate(d.observed):
            q = d.q if q is None else q
            self.points.append(
                (
                    interval(exceed(arr[:, i], q), n, d.c.confidence),
                    interval(exceed(self.maximum, q), n, d.c.confidence),
                )
            )
        self.curve = []
        for z in d.grid:
            q = z * z
            h = exceed(self.maximum, q)
            one = exceed(arr[:, d.winner], q)
            self.curve.append(
                (
                    interval(h, n, d.c.confidence),
                    one,
                    h / one if one and q > 0 else None,
                )
            )
        self.prefix = []
        current = arr[:, 0]
        for i in range(m):
            current = np.maximum(current, arr[:, i])
            self.prefix.append(interval(exceed(current, d.q), n, d.c.confidence))


class Study:
    def __init__(self, r, c, step):
        check(c)
        self.r = r
        self.c = c
        self.opened = r.r.state == 2
        self.x = [v if r.c.axis else 1.0 for v, _ in r.scan]
        self.names = [p.t.name for _, p in r.scan]
        self.observed = [p.q0 for _, p in r.scan]
        self.count = len(r.scan)
        require(
            1 <= self.count <= 32 and self.count * c.gaussian <= 4500000,
            "Use up to 32 hypotheses and fewer Gaussian draws.",
        )
        self.winner = int(np.argmax(self.observed)) if self.opened else r.selected
        self.q = self.observed[self.winner] if self.opened else c.target**2
        self.z = math.sqrt(self.q)
        self.p = float(ndtr(-self.z))
        self.independent = iid(self.p, self.count) if self.q else None
        self.bonf = min(1.0, self.p * self.count) if self.q else None
        self.grid = sorted(
            {self.z, *np.linspace(0.05, min(8.0, max(4.0, self.z * 1.15)), 81).tolist()}
        )
        self.selected = self.grid.index(self.z)
        self.models = [lt.Model(p) for _, p in r.scan]
        self.basis, self.cov = lt.score(self.models)
        self.corr = np.clip(self.basis.T @ self.basis, -1, 1)
        self.ensembles = []
        a = lt.gaussian(self.basis, c.seed, c.gaussian)
        self.ensembles.append(Ensemble(self, a, 0))
        if c.trials:
            lt.shared(self.models)
            if self.opened:
                for model, (_, u) in zip(self.models, r.scan, strict=True):
                    q = lt.refit(
                        model,
                        u.n[None, :],
                        model.m[None, :, : model.split],
                        np.zeros((1, len(model.gauss))),
                    )[0]
                    require(
                        abs(q - u.q0) < 2e-5 * (1 + u.q0),
                        "Observed and batch fits disagree. Only the Gaussian diagnostic is available.",
                    )
            a = lt.profile(self.models, c.seed, c.trials, step)
            self.ensembles.append(Ensemble(self, a, 1))
        self.best = self.ensembles[-1]


def run(r, c=Config(), step=lambda _: None):
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            return Study(r, c, step)
    except (ArithmeticError, np.linalg.LinAlgError) as e:
        raise ValueError("Global test outside valid numerical range.") from e


def example(j=0):
    p = ob.example(0 if j == 2 else 1)
    if j == 1:
        return run(p)
    v = ob.demo_counts(p.base, int(j == 3))
    b = ob.attach(p, v, ob.SOURCES[1])
    return run(ob.unblind(b, v, "HDS-39", ob.REASONS[1], "UNBLIND"))
