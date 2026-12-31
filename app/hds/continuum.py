# SPDX-License-Identifier: GPL-3.0-only
"""Sideband forecasts, alternative shapes and model-profiled resonance extraction."""

import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.stats import chi2

from . import resonance as rs
from .continuum_fit import Background, Line, dev, solve
from .project import require

PENALTIES = ("AIC", "BIC", "One per parameter")
DEMO = (
    "Voigt   ·   open",
    "Voigt   ·   masked",
    "HCS   ·   dimuon control",
    "HCS   ·   Breit–Wigner",
    "Voigt   ·   alternative generator",
)
KEYS = ("Mass", "Width", "Signal yield")


@dataclass(frozen=True)
class Config:
    left: float = 117.0
    right: float = 135.0
    start: float = 123.0
    stop: float = 129.0
    narrow: float = 0.5
    broad: float = 5.0
    mass: float = 126.0
    width: float = 2.0
    resolution: float = 1.35
    shape: int = 2
    order: int = 3
    penalty: int = 0
    generator: int = 2
    inject: int = 50
    seed: int = 41126
    toys: int = 12
    points: int = 9
    models: tuple = (0, 1, 2, 3, 4, 5)


@dataclass(frozen=True)
class Spectrum:
    edges: tuple
    counts: tuple
    source: str = "Counts"

    @property
    def blind(self):
        return None in self.counts


def validate(s, c):
    x = rs.validate_edges(s.edges)
    require(
        type(s.counts) is tuple
        and len(s.counts) == len(x) - 1
        and all(v is None or (type(v) is int and 0 <= v <= 10**8) for v in s.counts),
        "Use one nonnegative integer per bin or a blank for a masked bin.",
    )
    require(
        type(s.source) is str and 0 < len(s.source) <= 140 and s.source.isprintable(),
        "Invalid source label.",
    )
    require(
        all(
            type(v) in (int, float) and math.isfinite(v)
            for v in (
                c.left,
                c.right,
                c.start,
                c.stop,
                c.mass,
                c.width,
                c.narrow,
                c.broad,
                c.resolution,
            )
        ),
        "Use finite mass coordinates.",
    )
    require(
        c.left in x
        and c.right in x
        and c.left <= c.start < c.stop <= c.right
        and c.start <= c.mass <= c.stop,
        "Set the sideband cuts on bin edges. Keep the mass range and reference inside the window.",
    )
    require(
        np.max(np.diff(x)) <= (x[-1] - x[0]) * 0.3 and (x[1:] / x[:-1]).max() <= 3,
        "Rebin the spectrum before fitting.",
    )
    require(
        0 < c.narrow < c.broad <= x[-1] - x[0]
        and c.narrow <= c.width <= c.broad
        and c.narrow >= np.max(np.diff(x)) * 0.05,
        "Review the width range and reference width.",
    )
    require(
        0 < c.resolution <= x[-1] - x[0]
        and (c.shape != 2 or c.resolution >= np.diff(x).max() * 0.25),
        "For Voigt use σ ≥ one quarter of the largest bin.",
    )
    require(
        all(
            type(i) is int
            for i in (
                c.shape,
                c.penalty,
                c.order,
                c.generator,
                c.toys,
                c.inject,
                c.points,
                c.seed,
            )
        )
        and 0 <= c.shape <= 2
        and 0 <= c.penalty <= 2
        and 2 <= c.order <= 5
        and 0 <= c.toys <= 512
        and 0 <= c.inject <= 10**7
        and 0 <= c.seed < 2**32
        and 7 <= c.points <= 31
        and c.points % 2,
        "Use 7–31 odd grid points, orders 2–5 and up to 512 replicas.",
    )
    require(
        type(c.models) is tuple
        and 1 <= len(c.models) <= 6
        and all(type(i) is int and 0 <= i < 6 for i in c.models)
        and tuple(sorted(set(c.models))) == c.models
        and c.generator in c.models,
        "Select the generator and at least one model.",
    )
    side = (x[1:] <= c.left) | (x[:-1] >= c.right)
    require(
        sum(x[1:] <= c.left) >= 2
        and sum(x[:-1] >= c.right) >= 2
        and side.sum() >= max(7, c.order + 3),
        "Use at least two bins on each side and enough bins to fit the selected order.",
    )
    if s.blind:
        require(
            all((v is None) == (not on) for v, on in zip(s.counts, side, strict=True)),
            "Blank cells must cover exactly the frozen signal window.",
        )
    n = np.array([0 if v is None else v for v in s.counts], float)
    require(
        0 < n[side].sum() and n.sum() <= 1e8,
        "Sidebands need events. Maximum total is 10⁸.",
    )
    return x, side, n


def hide(s, c):
    _, side, _ = validate(s, c)
    return Spectrum(
        s.edges,
        tuple(v if flag else None for v, flag in zip(s.counts, side, strict=True)),
        "Masked counts",
    )


def release(masked, c, full):
    require(masked.blind and not full.blind, "A complete second histogram is required.")
    require(
        hide(full, c) == masked,
        "The open histogram must match all saved edges and sideband counts.",
    )
    return Spectrum(full.edges, full.counts, "Matched release")


def penalty(c, n):
    return [2.0, math.log(n), 1.0][c.penalty]


def diagnostic(d, k, n):
    df = n - k
    return (
        d + 2 * k,
        d + k * math.log(n),
        df,
        float(chi2.sf(d, df)) if df > 0 else None,
    )


def errors(model, fit, line=None):
    _, jac = model.evaluate(fit.p)
    if line is not None:
        s, dm, dw = line.signal(fit.mass, fit.width)
        jac = np.vstack([jac, fit.count * dm, fit.count * dw, s])
    return jac


def covariance(jac, y):
    scale = np.maximum(np.linalg.norm(jac, axis=1), 1.0e-16)
    J = jac / scale[:, None]
    h = (J / y) @ J.T
    return (
        np.linalg.pinv(h, hermitian=True, rcond=1.0e-10)
        / scale[:, None]
        / scale[None, :]
    )


def side_fit(model, n, side):
    total = n[side].sum() / side.mean()
    a = solve(model, n, model.init(total), mask=side)
    J = errors(model, a)
    cov = covariance(J[:, side], a.mu)
    g = J[:, ~side].sum(1)
    a.error = math.sqrt(max(0.0, g @ cov @ g))
    a.band = np.sqrt(np.maximum(0, (J * (cov @ J)).sum(axis=0)))
    a.stats = diagnostic(a.d, model.k, int(side.sum()))
    return a


def probe(model, b, n, line, signal, signed=True):
    c = line.c
    fit = solve(
        model,
        n,
        b.p,
        line,
        initial=(c.mass, c.width, 0.0),
        fixed={0: c.mass, 1: c.width},
        signed=signed,
        signal=signal,
    )
    B = errors(model, fit)
    jac = np.vstack([B, signal[0]])
    fit.error = math.sqrt(max(0.0, covariance(jac, fit.mu)[-1, -1]))
    return fit


def free_fit(model, b, n, line):
    c = line.c
    # Scan fixed starts before the joint maximization to locate competing peaks.
    centers = np.linspace(c.start, c.stop, 5)
    candidates = []
    for m in np.unique(np.r_[centers, c.mass]):
        f = solve(
            model,
            n,
            b.p,
            line,
            initial=(m, c.width, max(0.0, n.sum() - b.bg.sum())),
            fixed={0: m, 1: c.width},
        )
        candidates.append(f)
    near = min(candidates, key=lambda r: r.d)
    results = [near]
    for w in [c.width, c.narrow + 0.8 * (c.broad - c.narrow)]:
        results.append(
            solve(model, n, near.p, line, initial=(near.mass, w, near.count))
        )
    for start in (b.p, model.init(max(n.sum() - near.count, 1))):
        results.append(
            solve(
                model,
                n,
                start,
                line,
                initial=(c.mass, c.width, max(near.count, 0.02 * n.sum())),
            )
        )
    if model.kind in (2, 4) and near.count > 0.4 * n.sum():
        for width in [c.narrow, c.broad]:
            results.append(
                solve(model, n, b.p, line, initial=(near.mass, width, near.count))
            )
    f = min(results, key=lambda r: r.d)
    f.starts = [f]
    for alt in sorted(results[1:], key=lambda r: r.d):
        if all(abs(alt.d - v.d) > 1e-3 for v in f.starts):
            f.starts.append(alt)
    return describe(model, f, n, line)


def describe(model, f, n, line):
    f.stats = diagnostic(f.d, model.k + 3, len(n))
    f.pull = np.sign(n - f.mu) * np.sqrt(np.maximum(0, dev(n, f.mu)))
    J = errors(model, f, line)
    f.cov = covariance(J, f.mu)
    f.band = np.sqrt(np.maximum(0, (J * (f.cov @ J)).sum(axis=0)))
    return f


def segments(x, z, cut):
    """All linearly interpolated connected regions, retaining grid-limit flags."""
    out = []

    def crossing(i, j):
        return float(x[i] + (x[j] - x[i]) * (cut - z[i]) / (z[j] - z[i]))

    for i, v in enumerate(z):
        if v > cut:
            continue
        if not i or z[i - 1] > cut:
            a = float(x[0]) if not i else crossing(i - 1, i)
        if i + 1 == len(x) or z[i + 1] > cut:
            b = float(x[-1]) if i + 1 == len(x) else crossing(i, i + 1)
            out.append((a, b, bool(a == x[0]), bool(b == x[-1])))
    return out


def axis(low, center, high, points):
    if center <= low + 1e-7 or center >= high - 1e-7:
        q = np.linspace(0, 1, points) ** 1.5
        return low + (high - low) * (q if center <= low + 1e-7 else 1 - q[::-1])
    t = np.linspace(-1, 1, points)
    return center + np.where(t < 0, center - low, high - center) * t * abs(t)


class Study:
    def __init__(self, src, c, step):
        self.src = src
        self.c = c
        self.x, self.side, n = validate(src, c)
        self.n = n
        self.blind = src.blind
        self.line = line = Line(self.x, c)
        self.models = models = [Background(self.x, i, c.order) for i in c.models]
        self.names = [m.name for m in models]
        self.k = k = np.array([m.k for m in models])
        B = len(models)
        total = B * (
            1 + B + c.toys + (0 if self.blind else 1 + 3 * c.points + c.points**2)
        )
        counter = 0

        def tick():
            nonlocal counter
            counter += 1
            if counter % 8 == 0 or counter == total:
                step(counter, total)

        self.sidefits = []
        for model in models:
            self.sidefits.append(side_fit(model, n, self.side))
            tick()
        self.sidecost = np.array([a.d for a in self.sidefits]) + k * penalty(
            c, self.side.sum()
        )
        self.choice = int(np.argmin(self.sidecost))
        self.est = np.array([a.bg[~self.side].sum() for a in self.sidefits])
        self.generator = c.models.index(c.generator)
        self.spur = np.zeros((B, B, 2))
        self.replica = np.zeros((B, c.toys, 2))
        signal = line.signal(c.mass, c.width)
        self.truth = self.sidefits[self.generator].bg + c.inject * signal[0]
        require(self.truth.sum() < 1e9, "Review the sideband extrapolation.")
        self.samples = np.random.default_rng([c.seed, 41]).poisson(
            self.truth, (c.toys, len(n))
        )
        for j, (model, b) in enumerate(zip(models, self.sidefits, strict=True)):
            for i, a in enumerate(self.sidefits):
                p = probe(model, b, a.bg, line, signal)
                self.spur[i, j] = p.count, p.error
                tick()
            for i, row in enumerate(self.samples):
                p = probe(model, b, row, line, signal)
                self.replica[j, i] = p.count, p.error
                tick()
        if self.blind:
            return
        self.fits = []
        for model, b in zip(models, self.sidefits, strict=True):
            self.fits.append(free_fit(model, b, n, line))
            tick()
        self.pens = penalty(c, len(n)) * k
        self.refinements = 0
        while True:
            found = self.profiles(tick)
            if not found:
                break
            self.refinements += 1
            require(
                self.refinements <= 2,
                "Competing minima remain unresolved. Use a smaller window.",
            )
            counter = 0
            for j, f in found.items():
                best = solve(
                    models[j], n, f.p, line, initial=(f.mass, f.width, f.count)
                )
                require(
                    best.d <= f.d + 1e-5,
                    "Unstable profile. Restrict the parameter range.",
                )
                best.starts = [best, *self.fits[j].starts]
                self.fits[j] = describe(models[j], best, n, line)
        f = self.peak
        self.envelope = (self.raw + self.pens[:, None, None]).min(axis=0) - self.score
        self.surface = (self.maps + self.pens[:, None, None]).min(axis=0) - self.score
        require(
            min(self.envelope.min(), self.surface.min()) > -2e-4,
            "An additional likelihood minimum was found. Narrow the mass range.",
        )
        self.envelope = np.maximum(0, self.envelope)
        self.surface = np.maximum(0, self.surface)
        self.intervals = [
            [segments(x, z, chi2.ppf(cl, 1)) for cl in (0.682689492137, 0.95)]
            for x, z in zip(self.axes, self.envelope, strict=True)
        ]
        self.leak = float(100 * self.line.signal(f.mass, f.width)[0][self.side].sum())
        self.boundary = (
            f.background_boundary
            or f.count < 1.0e-6
            or min(
                f.mass - c.start, c.stop - f.mass, f.width - c.narrow, c.broad - f.width
            )
            < 1.0e-5
        )
        self.review = f.stats[3] < 0.01 or abs(f.pull).max() > 4
        self.warning = (
            "Poor fit. Inspect residuals before interpreting the profiles."
            if self.review
            else "Fit near a boundary. Nominal intervals need a coverage study."
            if self.boundary
            else "Nominal profile intervals. Selection and boundary effects require coverage checks."
        )

        if f.background_boundary:
            self.warning = (
                ("Poor fit. " if self.review else "")
                + "Background coefficient at a bound. Check sensitivity to the model limits."
            )

    def profiles(self, tick):
        c, models, line, n = self.c, self.models, self.line, self.n
        B = len(models)
        improvements = {}
        self.cost = np.array([f.d for f in self.fits]) + self.pens
        self.best = int(np.argmin(self.cost))
        f = self.peak = self.fits[self.best]
        self.score = float(self.cost.min())
        high = max(
            f.count
            + 5 * max(math.sqrt(n.sum()) * 0.15, math.sqrt(max(0.0, f.cov[-1, -1]))),
            1.4 * f.count + 10,
        )
        high = min(4 * n.sum(), high)
        self.axes = [
            axis(c.start, f.mass, c.stop, c.points),
            axis(c.narrow, f.width, c.broad, c.points),
            axis(0.0, f.count, high, c.points),
        ]
        self.raw = np.zeros((B, 3, c.points))
        self.maps = np.zeros((B, c.points, c.points))
        self.maxgrad = 0.0
        signals = [[line.signal(m, w) for m in self.axes[0]] for w in self.axes[1]]
        for j, (model, a) in enumerate(zip(models, self.fits, strict=True)):

            def at(fixed, signal=None, a=a, model=model, j=j):
                r = min(
                    (
                        solve(
                            model,
                            n,
                            init.p,
                            line,
                            initial=(init.mass, init.width, init.count),
                            fixed=fixed,
                            signal=signal,
                        )
                        for init in a.starts
                    ),
                    key=lambda fit: fit.d,
                )
                if r.d < improvements.get(j, a).d - 1e-5:
                    improvements[j] = r
                self.maxgrad = max(self.maxgrad, r.quality)
                tick()
                return r.d

            for i, w in enumerate(self.axes[1]):
                for h, m in enumerate(self.axes[0]):
                    self.maps[j, i, h] = at({0: m, 1: w}, signals[i][h])
            for i, xx in enumerate(self.axes):
                for h, v in enumerate(xx):
                    self.raw[j, i, h] = at({i: v})
        return improvements


def run(src, c, step=lambda i, n: None):
    return Study(src, c, step)


def dimuon():
    return Config(
        left=85.0,
        right=97.0,
        start=90.5,
        stop=91.5,
        narrow=1.0,
        broad=3.5,
        mass=91.0,
        width=2.5,
        resolution=0.9,
        inject=200,
    )


def demo(j=0):
    if j in (2, 3):
        from .suite_data import mass, recoil_counts

        _, r = mass()
        s = Spectrum(
            tuple(range(66, 117)),
            tuple(map(int, recoil_counts(r).sum(axis=0))),
            "HCS dimuons · pT > 20 GeV",
        )
        return s, dimuon() if j == 2 else replace(dimuon(), shape=1)
    p, _ = rs.demo()
    s = Spectrum(p.edges, p.counts, "HDS-40 synthetic Voigt")
    c = Config(generator=0 if j == 4 else 2)
    return (hide(s, c) if j == 1 else s), c


def example(j=0):
    return run(*demo(j))
