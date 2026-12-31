# SPDX-License-Identifier: GPL-3.0-only
"""Pointwise HistFactory limits and a common, finite-grid discovery test."""

from copy import deepcopy
from dataclasses import asdict, dataclass, replace

import numpy as np
from scipy.special import ndtr

from . import hypothesis as hyp
from . import mass_toys
from . import workspace as ws
from .lee import exceed, interval
from .project import require

DEMO = (
    "Peak + control region",
    "Known background",
    "Background only",
    "Shared systematic",
    "Single mass",
)


@dataclass(frozen=True)
class Config:
    level: int = 95
    toys: int = 4096
    seed: int = 48026
    target: float = 2.0
    first: int = 0
    last: int = -1
    stride: int = 1


def example(j=0):
    """Independent Gaussian integrals in fixed 2 GeV bins, on a shared observed spectrum."""
    require(type(j) is int and 0 <= j < len(DEMO), "Choose a search.")
    edges = np.arange(90, 172, 2, dtype=float)
    b = 50 * np.exp(-(edges[:-1] - 90) / 72)

    def shape(m):
        return (31 + 0.125 * (m - 130)) * np.diff(ndtr((edges - m) / (0.022 * m)))

    rng = np.random.default_rng(48033 if j == 2 else 48125)
    y = rng.poisson(b + (0 if j == 2 else 1.03) * shape(130)).tolist()
    ctrl = rng.poisson([420, 310]).tolist()
    mods = [] if j in (1, 4) else [ws.mod("rate", "normfactor")]
    if j == 3:
        mods = [ws.mod("rate", "normsys", {"lo": 0.92, "hi": 1.08})]
    out = []
    for m in (
        [130.0]
        if j == 4
        else [120.0, 130.0, 140.0]
        if j == 3
        else np.arange(110.0, 151.0, 2.5)
    ):
        signal = ws.process("X", shape(m), [ws.mod("mu", "normfactor")])
        bg = ws.process("continuum", b, deepcopy(mods))
        regions = [dict(name="SR", role="SR", observed=y.copy(), samples=[signal, bg])]
        if mods:
            regions.append(
                dict(
                    name="CR",
                    role="CR",
                    observed=ctrl.copy(),
                    samples=[ws.process("continuum", [420, 310], deepcopy(mods))],
                )
            )
        out.append((float(m), ws.project(regions)))
    return out


def template(book):
    """Signal values may change. The parameter structure and the entire null must not."""
    common = deepcopy(book)
    for r in common["regions"]:
        for p in r["samples"]:
            if any(m["name"] == book["poi"] for m in p["modifiers"]):
                p["data"] = [0] * len(p["data"])
                for m in p["modifiers"]:
                    if m["type"] == "histosys":
                        m["data"] = None
    return common


def canonical(family):
    require(1 <= len(family) <= 41, "Choose 1–41 masses.")
    a = []
    for mass, b in family:
        ws.number(mass, 1e-6, 1.0e8)
        ws.validate(b)
        b = deepcopy(b)
        b["regions"] = sorted(
            [r for r in b["regions"] if r["role"] != "VR"], key=lambda r: r["name"]
        )
        for r in b["regions"]:
            r["samples"].sort(key=lambda p: p["name"])
            for p in r["samples"]:
                p["modifiers"].sort(key=lambda m: m["name"])
        b["parameters"].sort(key=lambda p: p["name"])
        ws.validate(b)
        a.append((float(mass), b))
    a.sort(key=lambda x: x[0])
    require(len(set(m for m, _ in a)) == len(a), "Repeated mass.")
    base = template(a[0][1])
    require(
        all(template(b) == base for m, b in a),
        "All masses need identical counts, backgrounds, roles, auxiliary model and signal names.",
    )
    return a


def mask(source):
    return [(m, hyp.project(b)) for m, b in canonical(source)]


def default(source):
    from .workspace_fit import Engine

    full = mass_toys.route(Engine(source[0][1])) == "Full profile"
    return Config(toys=128 if full else 4096)


def release(d, source, analyst, reason, token, step=lambda i, n: None):
    require(not d.open, "Already open.")
    approval = hyp.decide(analyst, reason, token)
    require(mask(source) == d.family, "The mass grid, model or control counts changed.")
    return Study(canonical(source), d.c, approval, step)


def blind(source, c=None, step=lambda i, n: None):
    f = mask(source)
    return Study(f, c or default(f), None, step)


class Study:
    def __init__(self, family, c, decision=None, step=lambda i, n: None):
        self.family = canonical(family)
        self.c = c
        self.decision = decision
        self.open = decision is not None
        require(self.open or mask(self.family) == self.family, "Unmasked plan.")
        require(
            all(
                type(x) is int
                for x in [c.first, c.last, c.stride, c.level, c.toys, c.seed]
            )
            and 0 <= c.first < len(family)
            and (c.last == -1 or c.first <= c.last < len(family))
            and 1 <= c.stride <= 41,
            "Check the mass range and stride.",
        )
        require(
            c.level in (90, 95, 99) and 64 <= c.toys <= 65536 and 0 <= c.seed < 2**32,
            "Use 64–65,536 trials, a 32-bit seed and a supported level.",
        )
        ws.number(c.target, 0.05, 8.0)
        if c.last == len(self.family) - 1:
            self.c = c = replace(c, last=-1)
        chosen = self.family[c.first : None if c.last == -1 else c.last + 1 : c.stride]
        self.x = np.array([m for m, _ in chosen])
        k = len(chosen)
        require(
            k * c.toys <= 1200000,
            "Reduce the number of trials or masses (1.2 million fits maximum).",
        )
        self.points = []
        for i, (mass, book) in enumerate(chosen):

            def tick(a, b):
                step(round(680 * (i + a / b) / k), 1000)

            p = hyp.Study(book, hyp.Config(level=c.level), decision, tick)
            if i == 0:
                self.method = mass_toys.route(p.e)
                require(
                    self.method != "Full profile" or c.toys * k <= 32768,
                    "Use at most 32,768 full nuisance fits.",
                )
            else:
                first = self.points[0]
                require(
                    self.method == mass_toys.route(p.e)
                    and p.e.names == first.e.names
                    and all(
                        np.allclose(a, b, rtol=1e-6, atol=1e-7)
                        for a, b in [
                            (p.e.gauss, first.e.gauss),
                            (p.e.tau, first.e.tau),
                            (p.null, first.null),
                            (p.asimov.y, first.asimov.y),
                        ]
                    ),
                    "Non-identical null or auxiliary constraints across masses.",
                )
            self.points.append(p)
        self.matched = all(p.audit["matched"] for p in self.points)
        self.errors = [p.audit["maximum"] for p in self.points]
        self.samples = mass_toys.simulate(
            self.points, c.toys, c.seed, lambda i, n: step(680 + int(i / n * 315), 1000)
        )
        self.maxima = self.samples.max(axis=1)
        self.winner = (
            int(np.argmax([p.q0 for p in self.points]))
            if self.open
            else int(np.argmin([p.median for p in self.points]))
        )
        self.threshold = self.points[self.winner].q0 if self.open else c.target**2
        self.bounds = np.array([p.limits for p in self.points], float)
        self.observed = np.array([p.upper for p in self.points], float)
        self.local = []
        self.global_at = []
        for j, p in enumerate(self.points):
            q = p.q0 if self.open else self.threshold
            self.local.append(interval(exceed(self.samples[:, j], q), c.toys, 95))
            self.global_at.append(interval(exceed(self.maxima, q), c.toys, 95))
        self.peak = self.global_at[self.winner]
        self.fixed = self.local[self.winner]
        self.factor = (
            self.peak.hits / self.fixed.hits
            if self.threshold > 0 and self.fixed.hits
            else None
        )
        a = self.samples - self.samples.mean(axis=0)
        v = np.linalg.norm(a, axis=0)
        denom = np.outer(v, v)
        self.corr = np.divide(
            a.T @ a, denom, out=np.full_like(denom, np.nan), where=denom > 0
        )
        self.prefix = [
            exceed(col, self.threshold)
            for col in np.maximum.accumulate(self.samples, axis=1).T
        ]
        step(1000, 1000)

    def summary(self):
        return dict(
            open=self.open,
            masses=self.x.tolist(),
            method=self.method,
            mass=float(self.x[self.winner]),
            threshold=self.threshold,
            local=asdict(self.fixed),
            global_tail=asdict(self.peak),
            factor=self.factor,
            matched=self.matched,
            values=[[p.median, p.upper, p.mu, p.q0, p.p0, p.z] for p in self.points],
        )
