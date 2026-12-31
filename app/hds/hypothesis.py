# SPDX-License-Identifier: GPL-3.0-only
"""One-sided inference on HistFactory channels, with a count-free signal projection."""

import math
from copy import copy, deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtr, ndtri

from . import workspace as ws
from .observed import REASONS, now, tails
from .project import require
from .workspace_fit import Engine

DEMO = (
    "Two signals · three backgrounds",
    "Two resonances · 18,200 MC",
    "Asimov · μ = 1.35",
    "Weighted templates",
    "Poisson template errors",
    "Sparse · 3 events",
    "Downward fluctuation",
    "Shared background error",
)
QUANTILES = (-2, -1, 0, 1, 2)


def example(j):
    require(type(j) is int and 0 <= j < len(DEMO), "Select a workspace.")
    if j < 5:
        return ws.example((0, 7, 1, 5, 6)[j])[0]
    if j < 7:
        return ws.project(
            [
                {
                    "name": "SR",
                    "role": "SR",
                    "observed": [3 if j == 5 else 1],
                    "samples": [
                        ws.process("Signal", [2.2], [ws.mod("mu", "normfactor")]),
                        ws.process("Background", [2.4], []),
                    ],
                }
            ]
        )
    b = ws.example(5)[0]
    for r in b["regions"]:
        for s in r["samples"]:
            if not any(m["name"] == "mu" for m in s["modifiers"]):
                s["modifiers"].append(
                    ws.mod("rate", "normsys", {"lo": 0.90, "hi": 1.12})
                )
    return b


@dataclass(frozen=True)
class Config:
    level: int = 95
    probe: float = 1.0
    toys: int = 0
    seed: int = 47019


@dataclass(frozen=True)
class Decision:
    analyst: str
    reason: str
    utc: str


def project(book):
    """Discard VR and all SR observations. Retain no source names, fits or digests."""
    ws.validate(book)
    plan = deepcopy(book)
    plan["regions"] = [r for r in plan["regions"] if r["role"] != "VR"]
    for r in plan["regions"]:
        if r["role"] == "SR":
            r["observed"] = [0] * len(r["observed"])
    ws.validate(plan)
    return plan


def decide(analyst, reason, token, stamp=None):
    require(token == "UNBLIND", "Type UNBLIND to release all signal channels.")
    a = analyst.strip()
    require(
        1 <= len(a) <= 48
        and a[0].isalnum()
        and all(c.isalnum() or c in " ._-" for c in a)
        and reason in REASONS,
        "Enter an analyst ID and a review reason.",
    )
    t = stamp or now()
    dt = datetime.fromisoformat(t)
    require(
        dt.tzinfo == UTC and dt.isoformat(timespec="seconds") == t, "Use UTC metadata."
    )
    return Decision(a, reason, t)


def blind(book, c=Config(), step=lambda i, n: None):
    return Study(project(book), c, None, step)


def release(d, book, analyst, reason, token, step=lambda i, n: None, stamp=None):
    require(d.decision is None, "This study has already been released.")
    decision = decide(analyst, reason, token, stamp)
    require(
        project(book) == d.book,
        "Templates, roles, settings or control counts differ from the blind plan.",
    )
    full = deepcopy(book)
    full["regions"] = [r for r in full["regions"] if r["role"] != "VR"]
    return Study(full, d.c, decision, step)


def expected(a):
    return [float(ndtr(z - a) / ndtr(z)) for z in QUANTILES]


def fluctuate(e, p, rng=None):
    """Construct auxiliary observations too. The prior widths and exposure stay fixed."""
    model = copy(e)
    means = e.eval(p)[0]
    require(np.all(means >= 0), "Negative expected bin count.")
    model.y = means if rng is None else rng.poisson(means).astype(float)
    model.gaussian_data = p.copy()
    model.poisson_data = e.tau * p
    if rng is not None:
        model.gaussian_data[e.g] = rng.normal(p[e.g], e.gauss[e.g])
        model.poisson_data[e.u] = rng.poisson(model.poisson_data[e.u])
    return model


def contrast(v, base):
    require(
        math.isfinite(v) and v >= base - 2.0e-5,
        "A conditional fit improved the global minimum. Review the model.",
    )
    return max(0.0, v - base)


class Study:
    def __init__(self, book, c, decision, step):
        self.book = book
        self.decision = decision
        self.c = c
        self.open = decision is not None
        require(
            self.open or project(book) == book, "Signal observations in a blind plan."
        )
        require(
            not any(r["role"] == "VR" for r in book["regions"]),
            "Use fitted channels only.",
        )
        e = self.e = Engine(book)
        self.cap = float(e.hi[e.poi])
        require(
            e.lo[e.poi] == 0 and self.cap >= 1 and e.init[e.poi] <= self.cap,
            "Set the signal strength range from zero to at least one.",
        )
        require(
            type(c.level) is int
            and c.level in (90, 95, 99)
            and type(c.probe) in (int, float)
            and 1.0e-5 <= c.probe <= self.cap
            and type(c.toys) is int
            and (c.toys == 0 or 20 <= c.toys <= 50000)
            and type(c.seed) is int
            and 0 <= c.seed < 2**32,
            "Check confidence level, probe, seed and toy count.",
        )
        self.alpha = (100 - c.level) / 100
        self.best = self.mu = self.q0 = self.p0 = self.z = self.cost = None
        step(1, 100)
        if self.open:
            self.best, self.cost = e.solve()
            self.mu = float(self.best[e.poi])
            require(
                self.mu < self.cap - 1e-6,
                "Increase the upper bound on the signal strength and repeat the analysis.",
            )
            self.null, loss = e.solve(0.0, self.best)
            self.q0 = contrast(loss, self.cost) if self.mu > 1.0e-6 else 0.0
            self.z = math.sqrt(self.q0)
            self.p0 = float(ndtr(-self.z))
        else:
            self.null = e.init.copy()
            self.null[e.poi] = 0.0
        self.asimov = asimov = fluctuate(e, self.null)
        require(
            np.all(asimov.y > 0),
            "The background prediction must be positive in every fitted bin.",
        )
        m, jac, _ = asimov.eval(self.null)
        asimov.covariance(self.null, m, jac)
        self.qa = {0.0: 0.0}
        self.obs = {}
        self.totals = {}

        def null_test(x):
            x = float(x)
            if x not in self.qa:
                _, value = asimov.solve(x, self.null)
                self.qa[x] = value
            return self.qa[x]

        def obs_test(x):
            x = float(x)
            if x not in self.obs:
                if x <= self.mu:
                    q = 0.0
                else:
                    _, v = e.solve(x, self.best)
                    q = contrast(v, self.cost)
                self.obs[x] = q
            return self.obs[x]

        def upper(fn):
            s = min(1.0, self.cap)
            while fn(s) < 0:
                if s == self.cap:
                    return None
                s = min(2 * s, self.cap)
            return float(brentq(fn, 0.0, s, xtol=1e-7))

        self.limits = []
        for i, z in enumerate(QUANTILES):
            threshold = float(z - ndtri(self.alpha * ndtr(z))) ** 2
            self.limits.append(upper(lambda x, t=threshold: null_test(x) - t))
            step(3 + 4 * i, 100)
        self.median = self.limits[2]
        require(
            self.median is not None,
            "Median limit outside the scan. Increase the POI upper bound.",
        )
        self.upper = None

        def evaluate(x):
            a = math.sqrt(null_test(x))
            q = obs_test(x) if self.open else None
            b = tails(q, a) if self.open else (None, None, None)
            return [float(x), a * a, q, *b, *expected(a)]

        if self.open:
            self.upper = upper(lambda x: self.alpha - evaluate(x)[5])
        step(26, 100)
        edges = [v for v in self.limits + [self.upper] if v is not None]
        end = (
            self.cap
            if None in self.limits or self.open and self.upper is None
            else min(self.cap, 1.2 * max(edges))
        )
        grid = sorted(
            set(
                np.linspace(0, end, 33).tolist()
                + edges
                + [float(c.probe)]
                + ([self.mu] if self.open else [])
            )
        )
        self.scan = []
        for i, x in enumerate(grid):
            self.scan.append(evaluate(x))
            step(27 + int(26 * (i + 1) / len(grid)), 100)
        self.probe = evaluate(c.probe)
        a = np.array([r[1] for r in self.scan])
        require(
            np.all(np.diff(a) >= -1.0e-5),
            "Non-monotone Asimov profile. Review the POI range.",
        )
        if self.open:
            require(
                np.all(np.diff([r[2] for r in self.scan]) >= -1.0e-5),
                "Non-monotone observed profile.",
            )
        from .hypothesis_reference import verify

        self.audit = verify(self, step)
        self.toys = None
        if c.toys:
            from .hypothesis_toys import calibrate

            self.toys = calibrate(self, step)
        step(100, 100)

    @property
    def reported(self):
        return self.e if self.open else self.asimov
