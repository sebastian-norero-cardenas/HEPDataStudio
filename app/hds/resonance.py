# SPDX-License-Identifier: GPL-3.0-only
"""Discrete mass-width searches in an unweighted, binned invariant mass spectrum."""

import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.special import ndtr, voigt_profile, xlogy

from .lee import interval
from .project import require
from .resonance_fit import fit

SIGNALS = ("Gaussian", "Breit–Wigner", "Voigt")
BACKGROUNDS = ("Exponential", "Power law", "Uniform")
DEMO = (
    "Voigt   ·   injection",
    "Gaussian   ·   narrow",
    "Breit–Wigner   ·   broad",
    "Background only",
    "Floating tilt",
)
NODES, WEIGHTS = np.polynomial.legendre.leggauss(32)


@dataclass(frozen=True)
class Config:
    shape: int = 2
    continuum: int = 0
    slope: float = 1.4
    tilt: bool = False
    resolution: float = 1.35
    start: float = 105.0
    stop: float = 145.0
    steps: int = 10
    depth: int = 2
    widths: tuple = (1.0, 2.0, 4.0)
    trials: int = 2048
    seed: int = 40125
    recover: int = 128


@dataclass(frozen=True)
class Injection:
    mass: float = 126.0
    width: float = 2.0
    signal: int = 50
    background: int = 4200
    seed: int = 4042


@dataclass(frozen=True)
class Spectrum:
    edges: tuple
    counts: tuple
    source: str
    truth: Injection | None = None
    generator: Config | None = None


def validate_edges(edges):
    require(
        type(edges) is tuple
        and 9 <= len(edges) <= 241
        and all(type(x) in (int, float) and 0 < x <= 1e8 for x in edges),
        "Use 8–240 positive mass bins in GeV.",
    )
    x = np.asarray(edges, float)
    require(
        np.min(np.diff(x)) >= max(1e-9, x[-1] * 1e-11),
        "Mass bins must be strictly increasing.",
    )
    return x


def validate(c, x):
    def number(t):
        return type(t) in (float, int) and math.isfinite(t)

    require(
        type(c.shape) is int
        and 0 <= c.shape <= 2
        and type(c.continuum) is int
        and 0 <= c.continuum <= 2
        and type(c.tilt) is bool,
        "Unknown model.",
    )
    require(
        number(c.slope) and -10 <= c.slope <= 10,
        "Background slope must be between −10 and 10.",
    )
    require(
        number(c.start) and number(c.stop) and x[0] <= c.start < c.stop <= x[-1],
        "Scan range must lie inside the spectrum.",
    )
    require(
        type(c.steps) is int
        and 1 <= c.steps <= 100
        and type(c.depth) is int
        and 0 <= c.depth <= 4,
        "Use 1–100 initial intervals and 0–4 refinements.",
    )
    floor = max(np.diff(x)) / 4
    require(
        number(c.resolution)
        and 0 < c.resolution <= x[-1] - x[0]
        and (c.shape != 2 or c.resolution >= floor),
        "For Voigt use σ at least one quarter of the largest bin.",
    )
    require(
        type(c.widths) is tuple
        and 1 <= len(c.widths) <= 12
        and all(number(t) and 0 < t <= x[-1] - x[0] for t in c.widths)
        and tuple(sorted(set(c.widths))) == c.widths,
        "Use 1–12 positive, increasing widths within the spectrum span.",
    )
    require(
        type(c.trials) is int
        and 64 <= c.trials <= 32768
        and type(c.seed) is int
        and 0 <= c.seed < 2**32
        and type(c.recover) is int
        and 0 <= c.recover <= 4096,
        "Use 64–32,768 trials, 0–4096 injections and a 32-bit nonnegative seed.",
    )
    k = (1 + c.steps * 2**c.depth) * len(c.widths)
    require(
        k <= 1200 and k * (c.trials + c.recover) * len(x) <= 500_000_000,
        "Reduce the grid, bins or trials for a single run.",
    )


def integrate(x, fn):
    nodes = (x[1:] + x[:-1])[:, None] * 0.5 + np.diff(x)[:, None] * 0.5 * NODES
    return (fn(nodes) @ WEIGHTS) * np.diff(x) * 0.5


def background(x, c):
    def density(t):
        if c.continuum == 0:
            return np.exp(-c.slope * (t - x[0]) / (x[-1] - x[0]))
        if c.continuum == 1:
            return (t / x[0]) ** (-c.slope)
        return np.ones_like(t)

    if c.continuum == 1:
        require(
            abs(c.slope) * math.log(x[-1] / x[0]) <= 20 and np.max(x[1:] / x[:-1]) <= 4,
            "Power-law range too wide. Use closer mass edges.",
        )
    b = integrate(x, density)
    b /= b.sum()
    r = np.zeros_like(b)
    if c.tilt:
        z = integrate(
            x, lambda t: density(t) * (t - x[0]) / (x[-1] - x[0])
        ) / integrate(x, density)
        z -= z @ b
        r = 0.95 * z / max(abs(z))
    return b, r


def template(x, c, m, w):
    if c.shape == 0:
        u = (x - m) / w
        v = np.where(u[:-1] >= 0, -np.diff(ndtr(-u)), np.diff(ndtr(u)))
    elif c.shape == 1:
        v = np.diff(np.arctan((x - m) / (w / 2))) / np.pi
    else:
        v = integrate(x, lambda t: voigt_profile(t - m, c.resolution, w / 2))
    require(v.sum() > 0.0 and np.min(v) >= 0, "Invalid signal template.")
    return v / v.sum()


def generate(edges, c, g):
    x = validate_edges(edges)
    validate(c, x)
    require(
        type(g.mass) in (int, float)
        and x[0] <= g.mass <= x[-1]
        and type(g.width) in (int, float)
        and 0 < g.width <= x[-1] - x[0]
        and type(g.signal) is int
        and 0 <= g.signal <= 10**7
        and type(g.background) is int
        and 1 <= g.background <= 10**7
        and type(g.seed) is int
        and 0 <= g.seed < 2**32,
        "Check injection parameters and seed.",
    )
    b, _ = background(x, c)
    mu = g.background * b + g.signal * template(x, c, g.mass, g.width)
    n = np.random.default_rng(g.seed).poisson(mu)
    return Spectrum(
        edges,
        tuple(map(int, n)),
        "Synthetic injection" if g.signal else "Synthetic background",
        g,
        c,
    )


def check(s):
    x = validate_edges(s.edges)
    require(
        type(s.source) is str
        and 0 < len(s.source) <= 160
        and all(ch.isprintable() for ch in s.source),
        "Invalid spectrum label.",
    )
    require(
        type(s.counts) is tuple
        and len(s.counts) == len(x) - 1
        and all(type(n) is int and 0 <= n <= 10**8 for n in s.counts)
        and 0 < sum(s.counts) <= 10**8,
        "Expect unweighted integer counts and a positive total up to 10⁸.",
    )
    require(
        (s.truth is None) == (s.generator is None), "Incomplete injection metadata."
    )
    if s.truth is not None:
        require(
            generate(s.edges, s.generator, s.truth) == s,
            "Injection does not match the spectrum.",
        )
    return x


def trial_batch(d, counts, step, offset):
    nr = len(counts)
    q = np.empty((nr, len(d.s)))
    best = np.empty(nr)
    for i in range(0, nr, 128):
        step(offset + i)
        a, y, _, _ = fit(counts[i : i + 128], d.b, d.r, d.s)
        q[i : i + len(a)] = a
        best[i : i + len(a)] = y[np.arange(len(a)), a.argmax(axis=1)] * counts[
            i : i + 128
        ].sum(axis=1)
    step(offset + nr)
    return q, best


class Search:
    def __init__(self, source, c, step):
        self.src = source
        self.c = c
        self.edges = x = check(source)
        validate(c, x)
        self.n = n = np.array(source.counts)
        self.total = N = int(n.sum())
        self.widths = np.array(c.widths)
        self.masses = np.linspace(c.start, c.stop, 1 + c.steps * 2**c.depth)
        self.labels = [(float(m), float(w)) for w in c.widths for m in self.masses]
        self.b, self.r = background(x, c)
        self.s = np.stack([template(x, c, m, w) for m, w in self.labels])
        designs = np.stack([self.b, self.b * self.r] if c.tilt else [self.b])
        basis = np.linalg.qr(designs.T)[0]
        require(
            np.min(np.linalg.norm(self.s - (self.s @ basis) @ basis.T, axis=1)) > 1e-7,
            "Signal and continuum cannot be separated.",
        )
        a, y, v, u = fit(n, self.b, self.r, self.s)
        self.q = a[0]
        self.yields = y[0] * N
        self.tilts = v[0]
        self.null_tilt = float(u[0])
        self.null = N * self.b * (1 + self.null_tilt * self.r)
        self.best = int(self.q.argmax())
        self.z = math.sqrt(float(self.q[self.best]))
        self.p = float(ndtr(-self.z))
        self.zmap = np.sqrt(self.q.reshape(len(self.widths), -1))
        self.profiles = self.zmap.max(axis=0)
        self.fit = self.components(self.best)
        self.boundary = c.tilt and (
            abs(self.null_tilt) > 0.99999
            or abs(v[0, self.best]) + y[0, self.best] > 0.99999
        )
        rng = np.random.default_rng([c.seed, 40])
        counts = rng.multinomial(N, self.null / N, size=c.trials)
        samples, _ = trial_batch(self, counts, step, 0)
        self.maxima = []
        self.reference_samples = samples[:, self.best].copy()
        self.levels = []
        self.index = samples.argmax(axis=1)
        fixed = self.q[self.best]
        self.local = interval(
            np.count_nonzero(samples[:, self.best] >= fixed - 1.0e-8), c.trials, 95
        )
        for k in range(c.depth + 1):
            jump = 2 ** (c.depth - k)
            ix = np.arange(len(self.q)).reshape(len(self.widths), -1)[:, ::jump].ravel()
            peak = int(ix[self.q[ix].argmax()])
            top = samples[:, ix].max(axis=1)
            self.maxima.append(top)
            t = interval(np.count_nonzero(top >= self.q[peak] - 1e-8), c.trials, 95)
            same = interval(np.count_nonzero(top >= fixed - 1e-8), c.trials, 95)
            self.levels.append(
                ((c.stop - c.start) / (c.steps * 2**k), len(ix), peak, t, same)
            )
        self.tail = self.levels[-1][3]
        self.recovery = []
        if source.truth and c.recover:
            g = source.truth
            gc = source.generator
            b0, _ = background(x, gc)
            mu = g.background * b0 + g.signal * template(x, gc, g.mass, g.width)
            rows = np.random.default_rng([c.seed, 40, 1]).poisson(
                mu, (c.recover, len(n))
            )
            qs, ys = trial_batch(self, rows, step, c.trials)
            self.recovery = [
                (int(i) if a > 1e-9 else -1, float(y), math.sqrt(a))
                for i, y, a in zip(qs.argmax(1), ys, qs.max(1), strict=True)
            ]
        self.scale = "σ" if c.shape == 0 else "Γ"

    def components(self, i):
        sig = self.s[i] * self.yields[i]
        bg = self.b * (
            self.total - self.yields[i] + self.total * self.tilts[i] * self.r
        )
        pred = np.maximum(bg + sig, 1e-300)
        err = self.n - pred
        pull = np.sign(err) * np.sqrt(
            np.maximum(0, 2 * (xlogy(self.n, self.n) - xlogy(self.n, pred) - err))
        )
        cols = [self.b, self.s[i]]
        if self.c.tilt:
            cols.append(self.b * self.r)
        X = np.column_stack(cols)
        I = X.T @ (X / np.maximum(pred[:, None], 1e-15))
        cov = np.linalg.pinv(I, hermitian=True)
        band = np.sqrt(np.maximum(0, ((X @ cov) * X).sum(1)))
        return bg, sig, pred, err, pull, band


def run(s, c, step=lambda _: None):
    return Search(s, c, step)


def demo(j=0):
    c = Config()
    g = Injection()
    if j == 1:
        c, g = (
            replace(c, shape=0, widths=(1.0, 1.5, 2.0)),
            replace(g, width=1.5, mass=118.0, seed=4043),
        )
    if j == 2:
        c, g = (
            replace(c, shape=1, continuum=1, slope=2.4, widths=(2.0, 4.0, 6.0)),
            replace(g, mass=134.0, width=4.0, signal=116, seed=4112),
        )
    if j == 3:
        g = replace(g, signal=0)
    if j == 4:
        c = replace(c, tilt=True, trials=256, recover=64, depth=1)
    return generate(tuple(range(85, 166)), c, g), c


def example(j=0):
    return run(*demo(j))


def for_data(s):
    x = check(s)
    a, b = x[0], x[-1]
    size = b - a
    return Config(
        start=float(a + 0.2 * size),
        stop=float(a + 0.8 * size),
        resolution=float(max(size * 0.022, np.diff(x).max() * 0.3)),
        widths=tuple(float(size * i) for i in (0.02, 0.05, 0.1)),
        recover=0,
    )


def from_suite(parent):
    require(
        parent.mode == 0 and not parent.study.distribution.weight,
        "Use an unweighted HCS selection for Poisson inference.",
    )
    pt = parent.pt.checkedId()
    s = Spectrum(
        tuple(range(66, 117)),
        tuple(map(int, parent.bins.sum(axis=0))),
        f"HCS dimuons · pT > {pt} GeV",
    )
    return s, replace(
        for_data(s),
        start=86.0,
        stop=96.0,
        resolution=0.9,
        widths=(1.5, 2.0, 2.5, 3.0, 3.5),
        continuum=1,
        slope=3.0,
        tilt=True,
        trials=512,
    )


def warning(d):
    if abs(d.fit[4]).max() > 4:
        return "Large residuals (>4). Review the background and signal model before interpreting significance."
    if d.boundary:
        return "Continuum tilt near its boundary. Check the shape model and the calibration."
    if not d.tail.hits:
        return "Empty global tail. Only a 95% bound is resolved. Increase trials for rare excursions."
    if d.tail.hits < 10:
        return "Few global exceedances. Check the 95% simulation interval or increase trials."
    return "Calibration covers this mass and width grid only. Bands are conditional on the selected template."
