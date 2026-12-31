# SPDX-License-Identifier: GPL-3.0-only
"""Expected upper limits from the background Asimov likelihood. No observed data."""

import csv
import io
import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtr, ndtri

from . import binned as bn
from . import mc_stats as mc
from . import reach as rc
from . import signals as sb
from .project import require

MODES = ("CLs", "CLs+b")
AXES = ("Luminosity", "Signal mass")
UNITS = ("μ", "Input σ [fb]", "Selected σ [fb]")
DEMO = (
    "X125   ·   mass window",
    "Nine signals   ·   mass scan",
    "Broad spectrum",
    "Window + pT > 65",
    "Low counts   ·   S3 B7",
    "WJ01   ·   charge control",
)
GRID = tuple(range(85, 166, 10))
QUANTILES = (-2, -1, 0, 1, 2)
CAP = 1e4


@dataclass(frozen=True)
class Config:
    level: int = 95
    method: int = 0
    axis: int = 0
    low: float = 3.0
    high: float = 300.0
    steps: int = 13
    focus: int = 0
    masses: tuple = ()
    signal: bool = True
    background: bool = True
    signal_mc: bool = True
    background_mc: bool = True
    signal_factor: float = 1.0
    tilt: float = 0.0
    curve: float = 0.0
    toys: int = 4096
    seed: int = 37125


def default(d):
    r = d.r.d
    lumi = r.base.lumi
    signals = r.r.signals
    scan = (
        tuple(q.name for q in signals) == tuple(f"X{x}" for x in GRID)
        and r.r.cfg.origin == sb.TITLES[0]
    )
    return Config(
        low=lumi / 10,
        high=lumi * 10,
        focus=r.m.focus,
        axis=int(scan),
        masses=GRID if scan else (),
    )


def mass_demo():
    """Shift the mass coordinate only. All alternatives share signal kinematics."""
    samples, c = sb.examples(0)
    rows = list(csv.reader(io.StringIO(samples[0].src.raw.decode())))
    signals = []
    for mass in GRID:
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        w.writerow(rows[0])
        for row in rows[1:]:
            w.writerow([row[0], f"{float(row[1]) + mass - 125:.7f}", *row[2:]])
        name = f"X{mass}"
        signals.append(
            sb.sample(
                name, True, sb.source(name + ".csv", out.getvalue().encode()), 0.009
            )
        )
    s = sb.run([*signals, *samples[2:]], replace(c, origin=sb.TITLES[0]))
    r = rc.run(
        s,
        replace(
            rc.default(s, 4),
            rates=((2.0, 2.0, 3.0),) * 9
            + ((2.0, 2.0, 3.0), (3.0, 2.0, 5.0), (6.0, 1.5, 7.0)),
        ),
    )
    b = bn.run(
        r,
        replace(
            bn.default(r),
            low=65.0,
            high=185.0,
            cells=24,
            max_bins=3,
            manual=tuple(range(2, 24, 2)),
        ),
    )
    return mc.run(b, mc.Config(limit=3, toys=0))


def example(i=0):
    if i == 1:
        return mass_demo()
    return mc.run(bn.run(bn.example([0, 0, 1, 2, 4, 3][i])))


def check(d, c):
    n = len(d.r.d.r.signals)
    require(
        type(c.level) is int
        and c.level in (90, 95)
        and type(c.method) is int
        and c.method in (0, 1)
        and type(c.axis) is int
        and c.axis in (0, 1),
        "Use 90 or 95%, CLs or CLs+b and a valid scan axis.",
    )
    require(type(c.focus) is int and 0 <= c.focus < n, "Select a signal.")
    require(
        all(
            type(v) is bool
            for v in [c.signal, c.background, c.signal_mc, c.background_mc]
        ),
        "Invalid uncertainty settings.",
    )
    require(
        all(sb.valid(v) and abs(v) <= 100 for v in [c.tilt, c.curve])
        and sb.valid(c.signal_factor)
        and 0.01 <= c.signal_factor <= 1.0e6,
        "Use signed shape percentages within ±100 and MC factors from 0.01 to 10⁶.",
    )
    require(
        sb.valid(c.low)
        and sb.valid(c.high)
        and 0 < c.low < d.r.d.base.lumi < c.high <= 1e14
        and type(c.steps) is int
        and 3 <= c.steps <= 41,
        "Use 3–41 points and bracket the original luminosity strictly.",
    )
    require(
        type(c.masses) is tuple
        and (
            not c.masses
            and c.axis == 0
            or n >= 2
            and len(c.masses) == n
            and all(sb.valid(v) and v > 0 for v in c.masses)
            and len(set(c.masses)) == n
        ),
        "Enter one distinct positive mass in GeV per signal, in input order. Use at least two signals for mass scans.",
    )
    require(
        type(c.toys) is int
        and (c.toys == 0 or 100 <= c.toys <= 50000)
        and type(c.seed) is int
        and 0 <= c.seed < 2**32,
        "Choose 0 or 100–50,000 trials per hypothesis, and an unsigned 32-bit seed.",
    )


def target(level, method, z=0):
    alpha = (100 - level) / 100
    return max(0.0, float(z - ndtri(alpha * (ndtr(z) if method == 0 else 1.0))))


def expected(qroot, method, z=0):
    return float(ndtr(z - qroot) / (ndtr(z) if method == 0 else 1.0))


class Template:
    def __init__(self, d, c, index):
        self.d = d
        self.c = c
        r = d.r
        study = r.d
        p = study.r.signals[index]
        self.name = p.name
        self.lumi = study.base.lumi
        self.input_fb = 1000 * math.fsum(p.pb)
        w = p.w[p.selected]
        xx = p.sample.src.fields[r.c.field][p.selected]
        idx = np.searchsorted(r.edges[1:-1], xx, side="right")
        fine = sb.Groups(idx, r.c.cells).total(w)
        self.s = bn.merge(fine, d.splits)
        require(
            np.all(fine >= 0) and self.s.sum() > 0 and self.input_fb > 0,
            self.name
            + " has no usable signal or negative fine cells. Revise cuts or hypothesis.",
        )
        self.selected_fb = float(self.s.sum() / self.lumi)
        y = []
        v = []
        self.signs = []
        for sign in [1, -1]:
            keep = w * sign > 0
            if not keep.any():
                continue
            g = sb.Groups(idx[keep], r.c.cells)
            self.signs.append(sign)
            y.append(bn.merge(g.total(w[keep]), d.splits))
            v.append(bn.merge(g.total(w[keep] ** 2), d.splits))
        self.y = np.asarray(y).T
        self.v = np.asarray(v).T / c.signal_factor
        self.b = d.b
        self.bv = d.vv / d.c.factor
        # Shared responses use the SAME Gaussian coordinate across processes.
        names = list(r.names)
        sig = np.zeros_like(d.a)
        new = []
        for j, share in enumerate(study.shares):
            family = rc.FAMILIES[j]
            delta = self.s * (*study.rates[p], study.m.lumi)[j] / 100
            if share:
                sig[:, names.index(family + " · shared")] = math.sqrt(share) * delta
            if share < 1:
                names.append(family + " · " + p.name)
                new.append(math.sqrt(1 - share) * delta)
        x = (np.arange(r.c.cells) + 0.5) * 2 / r.c.cells - 1
        for k, pattern in enumerate((x * c.tilt / 100, (2 * x**2 - 1) * c.curve / 100)):
            sig[:, r.nr + k] = bn.merge(bn.shape_response(fine, pattern), d.splits)
        self.asig = np.column_stack([sig, *new])
        self.abg = np.pad(d.a, ((0, 0), (0, len(new))))
        self.names = names
        self.coeff = (1.0, self.input_fb, self.selected_fb)
        self.parts = [*d.labels, *[(self.name, sign) for sign in self.signs]]

    def arrays(self, c, mu, lumi):
        f = lumi / self.lumi
        a = (c.background * self.abg + mu * c.signal * self.asig) * f
        y = np.column_stack([self.d.yy, mu * self.y]) * f
        v = (
            np.column_stack([c.background_mc * self.bv, mu**2 * c.signal_mc * self.v])
            * f**2
        )
        return self.b * f, a, y, v


class Curve:
    def __init__(self, t, c, lumi):
        self.t = t
        self.c = c
        self.lumi = lumi
        self.cache = {}

    def fit(self, mu):
        key = float(mu)
        if key not in self.cache:
            n, a, y, v = self.t.arrays(self.c, key, self.lumi)
            self.cache[key] = mc.profile(np.zeros_like(n), a, y, v, observations=n)
        return self.cache[key]

    def root(self, q):
        if q <= 0:
            return 0.0
        if not hasattr(self, "points"):
            approx = 1 / math.sqrt(
                float(np.sum(self.t.s**2 / self.t.b) * self.lumi / self.t.lumi)
            )
            self.points = [(0.0, 0.0)]
            mu = min(CAP, max(1.0e-9, approx * 0.25))
            while True:
                value = self.fit(mu).z
                if value < self.points[-1][1] - 1e-6:
                    break
                self.points.append((mu, value))
                if value >= 4.2 or mu >= CAP:
                    break
                mu = min(CAP, mu * 1.8)
        for (a, x), (b, y) in zip(self.points, self.points[1:]):
            if x <= q <= y:
                return float(
                    brentq(lambda u: self.fit(u).z - q, a, b, xtol=1e-11, rtol=1e-11)
                )
        return None

    def bands(self, level, method):
        return [self.root(target(level, method, z)) for z in QUANTILES]


def units(mu, scale):
    return None if mu is None else mu * scale


@dataclass
class Point:
    x: float
    label: str
    coeff: tuple
    bands: list
    other: float | None


def grid(c, lumi):
    t = np.geomspace(c.low, c.high, c.steps)
    i = int(np.argmin(np.abs(np.log(t / lumi))))
    t[max(1, min(i, len(t) - 2))] = lumi
    return sorted(float(x) for x in t)


def ablations(c):
    return [
        ("Applied", c),
        ("Fix signal rates & shape", replace(c, signal=False)),
        ("Fix background systematics", replace(c, background=False)),
        ("Fix signal MC", replace(c, signal_mc=False)),
        ("Fix background MC", replace(c, background_mc=False)),
        ("Fix all MC", replace(c, signal_mc=False, background_mc=False)),
        (
            "Data statistics only",
            replace(
                c, signal=False, background=False, signal_mc=False, background_mc=False
            ),
        ),
    ]


class Study:
    def __init__(self, d, c):
        check(d, c)
        self.d = d
        self.c = c
        t = self.t = Template(d, c, c.focus)
        curve = self.curve = Curve(t, c, t.lumi)
        self.sets = {
            (level, j): curve.bands(level, j) for level in (90, 95) for j in (0, 1)
        }
        self.bands = self.sets[c.level, c.method]
        self.mu = self.bands[2]
        require(
            self.mu is not None and self.mu > 0,
            "Median not reached on the increasing branch up to μ = 10⁴. Check sensitivity and uncertainties.",
        )
        self.p = curve.fit(self.mu)
        self.reference = curve.fit(1.0)
        self.ref_cls = expected(self.reference.z, 0)
        self.ref_sb = expected(self.reference.z, 1)
        self.scan = []
        self.selected = 0
        values = (
            sorted((x, i) for i, x in enumerate(c.masses))
            if c.axis
            else [(x, c.focus) for x in grid(c, t.lumi)]
        )
        for x, index in values:
            tc = t if index == c.focus else Template(d, c, index)
            lumi = t.lumi if c.axis else x
            base = tc is t and lumi == t.lumi
            if base:
                self.selected = len(self.scan)
            u = curve if base else Curve(tc, c, lumi)
            self.scan.append(
                Point(
                    x,
                    tc.name,
                    tc.coeff,
                    u.bands(c.level, c.method),
                    u.root(target(c.level, 1 - c.method)),
                )
            )
        upper = max([v for v in self.bands if v is not None] + [self.mu * 1.2]) * 1.16
        self.mu_grid = sorted(
            v
            for v in {
                *np.linspace(0, upper, 51).tolist(),
                self.mu,
                self.sets[c.level, 1 - c.method][2],
            }
            if v is not None
        )
        self.test = [curve.fit(v) for v in self.mu_grid]
        self.impact = [
            (
                name,
                self.mu
                if j == 0
                else Curve(t, cc, t.lumi).root(target(c.level, c.method)),
            )
            for j, (name, cc) in enumerate(ablations(c))
        ]
        self.count = exact_check(t, c)
        self.joint = None
        self.fast = None
        if c.toys:
            from .limit_toys import quick

            self.fast = quick(self)


def exact_check(t, c):
    from scipy.stats import poisson

    b = float(sum(t.b))
    s = float(sum(t.s))
    k = int(poisson.ppf(0.5, b))
    clb = float(poisson.cdf(k, b))
    values = []
    for method in (0, 1):
        goal = (1 - c.level / 100) * (clb if not method else 1.0)
        hi = 1.0
        while poisson.cdf(k, b + hi * s) > goal and hi < 1.0e12:
            hi *= 2
        exact = brentq(lambda u, goal=goal: poisson.cdf(k, b + u * s) - goal, 0, hi)
        target_z = target(c.level, method)
        asym = brentq(
            lambda u, target_z=target_z: (
                math.sqrt(max(0.0, rc.deviance(-u * s, b + u * s))) - target_z
            ),
            0,
            max(hi * 2, 10.0 / s),
        )
        values.append((method, k, b, s, clb, exact, asym))
    return values


def run(d, c=None):
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            return Study(d, default(d) if c is None else c)
    except (ArithmeticError, np.linalg.LinAlgError) as exc:
        raise ValueError(
            "Limit calculation outside numerical range. Review the model."
        ) from exc
