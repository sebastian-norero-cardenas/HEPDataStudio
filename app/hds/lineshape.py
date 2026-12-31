# SPDX-License-Identifier: GPL-3.0-only
"""Forward folding of neutral-current mass spectra. Conditional shape analysis."""

import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import least_squares
from scipy.special import ndtr
from scipy.stats import chi2

from . import continuum as co
from .continuum_fit import dev
from .project import require

DEMO = (
    "HCS   ·   bare dimuons",
    "Closure   ·   Crystal Ball",
    "Closure   ·   Gaussian",
    "Closure   ·   bare",
    "Control   ·   no radiation",
)
WIDTHS = ("Fixed width", "Running width")
RESPONSES = ("None   ·   bare", "Gaussian", "Double Crystal Ball")
RADIATION = ("Off", "Fixed fraction", "Fit fraction")
PRODUCTION = ("Z only", "γ* + Z   ·   incoherent", "γ* / Z   ·   coherent")
PARS = ("Mass", "Width", "Slope", "FSR fraction")
TRUTH = (91.1876, 2.4952, 3.2, 0.65)
BETA = 0.11
BOUNDS = np.array([[88.0, 0.7, -1.0, 0.0], [94.0, 5.0, 9.0, 1.0]])


@dataclass(frozen=True)
class Config:
    scheme: int = 0
    production: int = 2
    radiation: int = 2
    fraction: float = 0.65
    response: int = 0
    sigma: float = 1.2
    exponent: float = 1.0
    scale: float = 0.0
    a_left: float = 1.5
    n_left: float = 3.0
    a_right: float = 2.0
    n_right: float = 4.0
    up: float = 0.62
    weak: float = 0.23122
    toys: int = 8
    seed: int = 42017


def validate(s, c):
    require(
        type(s.edges) is tuple
        and type(s.counts) is tuple
        and len(s.edges) == len(s.counts) + 1
        and 16 <= len(s.counts) <= 160,
        "Use 16–160 mass bins.",
    )
    require(
        all(type(x) in (int, float) and 0 < x <= 140 for x in s.edges)
        and min(np.diff(s.edges)) >= 0.249999
        and 55 <= s.edges[0] <= 84
        and 99 <= s.edges[-1] <= 140,
        "Cover 84–99 GeV within 55–140 GeV. Minimum bin width is 0.25 GeV.",
    )
    require(
        not s.blind
        and all(type(n) is int and 0 <= n <= 10**8 for n in s.counts)
        and 50 <= sum(s.counts) <= 10**8,
        "Use an open spectrum with 50 to 10⁸ unweighted events.",
    )
    require(
        type(s.source) is str and 0 < len(s.source) <= 150 and s.source.isprintable(),
        "Invalid source.",
    )
    require(
        all(
            type(x) is int and 0 <= x <= hi
            for x, hi in [
                (c.scheme, 1),
                (c.response, 2),
                (c.radiation, 2),
                (c.production, 2),
                (c.toys, 512),
                (c.seed, 2**32 - 1),
            ]
        ),
        "Choose listed models, 0–512 replicas and a 32-bit seed.",
    )
    for x, lo, hi, key in (
        (c.fraction, 0, 1, "FSR fraction"),
        (c.sigma, 0.35, 4, "Resolution"),
        (c.exponent, 0, 2, "Resolution power"),
        (c.scale, -0.02, 0.02, "Scale shift"),
        (c.a_left, 0.6, 6, "Left transition"),
        (c.a_right, 0.6, 6, "Right transition"),
        (c.n_left, 1.2, 30, "Left power"),
        (c.n_right, 1.2, 30, "Right power"),
        (c.up, 0, 1, "Up fraction"),
        (c.weak, 0.18, 0.3, "Weak mixing"),
    ):
        require(
            type(x) in (int, float) and lo <= x <= hi,
            f"{key} must lie between {lo} and {hi}.",
        )


def cb_cdf(z, c):
    """Double-sided CB with equal core scales. Power-law tails are integrated analytically."""
    a, b = c.a_left, c.a_right
    n, m = c.n_left, c.n_right
    left = math.exp(-a * a / 2) * n / a / (n - 1)
    right = math.exp(-b * b / 2) * m / b / (m - 1)
    root = math.sqrt(2 * math.pi)
    total = left + right + root * (ndtr(b) - ndtr(-a))
    y = left + root * (ndtr(z) - ndtr(-a))
    j = z < -a
    y[j] = left * np.power(1 + a / n * (-a - z[j]), 1 - n)
    j = z > b
    y[j] = total - right * np.power(1 + b / m * (z[j] - b), 1 - m)
    return y / total


def detector(edges, m, c):
    if not c.response:
        return (
            (m[None, :] >= edges[:-1, None]) & (m[None, :] < edges[1:, None])
        ).astype(float)
    sig = c.sigma * (m / 91.1876) ** c.exponent
    z = (edges[:, None] - (1 + c.scale) * m) / sig
    return np.maximum(0, np.diff(ndtr(z) if c.response == 1 else cb_cdf(z, c), axis=0))


def loss(edges, m):
    # CDF of bare mass m*sqrt(1-x) with fractional loss x distributed as Beta(beta,1).
    return np.maximum(
        0, -np.diff(np.maximum(0, 1 - (edges[:, None] / m) ** 2) ** BETA, axis=0)
    )


def couple(c):
    z = c.weak
    ans = np.zeros(3)
    for q, isospin, w in [(2 / 3, 0.5, c.up), (-1 / 3, -0.5, 1 - c.up)]:
        v = isospin - 2 * q * z
        l = -0.5 + 2 * z
        ans += w * np.array([(v * v + 0.25) * (l * l + 0.25), q * q, -2 * q * v * l])
    return ans


def fixed_pole(m, g, scheme):
    den = math.hypot(1, g / m) if scheme else 1.0
    return m / den, g / den


def matrices(edges, c, step=0.125):
    # Midpoint integration of true mass. Split at each measured edge including noninteger bins.
    grid = np.unique(np.r_[np.linspace(46.0, 166.0, round(120 / step) + 1), edges])
    t = (grid[:-1] + grid[1:]) / 2
    ident = detector(edges, t, replace(c, response=0))
    radiated = loss(edges, t)
    if not c.response:
        return t, np.diff(grid), ident, radiated, ident, radiated
    reco = detector(edges, t, c)
    # Average the transfer on half-step daughter cells to reduce near-diagonal discretization errors.
    daughter = np.linspace(46.0, 166.0, round(240 / step) + 1)
    operator = detector(edges, daughter, c)
    folded = np.empty_like(reco)
    for j in range(0, len(t), 256):
        sl = slice(j, j + 256)
        mass = t[sl]
        x = np.maximum(0, 1 - (daughter[:, None] / mass) ** 2)
        prob = x**BETA
        w = -np.diff(prob, axis=0)
        # Distribute each interval between its two endpoints. Integrate x exactly
        # against beta*x**(beta-1) and interpolate the detector CDF in x.
        mean_loss = -np.diff(x * prob, axis=0) * BETA / (BETA + 1)
        right = np.clip(
            (x[:-1] * w - mean_loss) * (mass**2 / np.diff(daughter**2)[:, None]), 0, w
        )
        folded[:, sl] = np.einsum("ij,jk->ik", operator[:, :-1], w - right) + np.einsum(
            "ij,jk->ik", operator[:, 1:], right
        )
    return t, np.diff(grid), ident, radiated, reco, folded


class Kernel:
    def __init__(self, edges, c, step=0.125):
        self.edges = edges
        self.c = c
        self.t, self.width, self.hard, self.bare, self.det, self.rad = matrices(
            edges, c, step
        )
        self.log = np.log(self.t / 91.1876)
        self.s = self.t**2
        self.weights = couple(c)
        self.charge = self.s / (4 * c.weak * (1 - c.weak))

    def components(self, p, c):
        m, g, slope, _ = p
        q = self.s - m * m
        den = q * q + (g * self.s / m if c.scheme else g * m) ** 2
        base = self.width * np.exp(-slope * self.log) / self.t
        z, ph, mix = self.weights
        return np.array(
            [
                base * z * self.charge**2 / den,
                base * ph * (c.production >= 1),
                base * mix * self.charge * q / den * (c.production == 2),
            ]
        )

    def transfer(self, c):
        return (self.det, self.rad) if c.response else (self.hard, self.bare)

    def apply(self, p, c):
        pieces = self.components(p, c).sum(0)
        A, B = self.transfer(c)
        return (
            np.einsum("ij,j->i", A, pieces) * (1 - p[3])
            + np.einsum("ij,j->i", B, pieces) * p[3]
        )


@dataclass
class Fit:
    p: np.ndarray
    mu: np.ndarray
    pull: np.ndarray
    d: float
    dof: int
    prob: float
    boundary: bool
    errors: np.ndarray

    @property
    def review(self):
        return self.prob < 0.01 or max(abs(self.pull)) > 4


def fit(kernel, n, c, start=None):
    total = n.sum()
    k = 4 if c.radiation == 2 else 3
    first = np.array(TRUTH) if start is None else np.array(start, float)
    first[3] = c.fraction if c.radiation else 0.0

    def unpack(p):
        return np.r_[p, first[3]] if k == 3 else p

    def evaluate(p):
        a = kernel.apply(unpack(p), c)
        y = a * (total / a.sum())
        pull = np.sign(n - y) * np.sqrt(np.maximum(0, dev(n, y)))
        return y, pull

    v = least_squares(
        lambda p: evaluate(p)[1],
        first[:k],
        bounds=BOUNDS[:, :k],
        jac="3-point",
        x_scale="jac",
        ftol=1e-11,
        gtol=1e-9,
        xtol=1e-11,
        max_nfev=160,
    )
    require(
        v.success and v.optimality < 0.2,
        "Fit did not converge. Check the input and response.",
    )
    mu, pull = evaluate(v.x)
    D = float(pull @ pull)
    df = len(n) - 1 - k
    boundary = bool(np.min(abs(BOUNDS[:, :k] - v.x)) < 1.0e-5)
    # Expected Fisher matrix from derivatives of the normalized bin means.
    jac = []
    for j in range(k):
        dx = np.eye(k)[j] * 1.0e-5
        jac.append((evaluate(v.x + dx)[0] - evaluate(v.x - dx)[0]) / 2.0e-5)
    jac = np.array(jac)
    F = (jac / mu) @ jac.T
    require(np.linalg.cond(F) < 1.0e12, "Parameters are not separately identifiable.")
    err = np.sqrt(np.diag(np.linalg.inv(F)))
    return Fit(unpack(v.x), mu, pull, D, df, float(chi2.sf(D, df)), boundary, err)


def variants(c):
    return [
        ("Z  ·  fixed", replace(c, scheme=0, production=0, response=0, radiation=0)),
        ("Z  ·  running", replace(c, scheme=1, production=0, response=0, radiation=0)),
        ("γ* + Z", replace(c, production=1, response=0, radiation=0)),
        ("γ* / Z", replace(c, production=2, response=0, radiation=0)),
        ("Coherent + FSR", replace(c, production=2, response=0, radiation=2)),
        ("Applied model", c),
    ]


class Study:
    def __init__(self, s, c, step=lambda i, n: None):
        validate(s, c)
        self.src, self.c = s, c
        self.x = np.array(s.edges, float)
        self.n = n = np.array(s.counts, float)
        self.total = int(n.sum())
        self.kernel = kernel = Kernel(self.x, c, 0.125 if c.response else 0.03125)
        self.models = variants(c)
        reference = (
            Kernel(self.x, replace(c, response=0), 0.03125) if c.response else kernel
        )
        self.fits = []
        for i, (_, setting) in enumerate(self.models):
            step(i, c.toys + 7)
            self.fits.append(fit(kernel if setting.response else reference, n, setting))
        self.fit = f = self.fits[-1]
        self.pole = fixed_pole(f.p[0], f.p[1], c.scheme)
        p = f.p
        blocks = kernel.components(p, c)
        A, B = kernel.transfer(c)
        transfer = A * (1 - p[3]) + B * p[3]
        pcs = np.einsum("ij,kj->ki", transfer, blocks)
        self.pieces = pcs * self.total / pcs.sum()
        density = blocks.sum(0)
        self.flow = np.array(
            [
                np.einsum("ij,j->i", op, density)
                for op in [
                    kernel.hard,
                    kernel.hard * (1 - p[3]) + kernel.bare * p[3],
                    transfer,
                ]
            ]
        )
        self.kept = self.flow.sum(1) / density.sum()
        self.flow = self.flow * (self.total / self.flow[-1].sum())
        self.matrix = np.zeros((len(n), len(n)))
        for i, (a, b) in enumerate(zip(self.x[:-1], self.x[1:], strict=True)):
            mask = (kernel.t >= a) & (kernel.t < b)
            self.matrix[:, i] = transfer[:, mask] @ (
                density[mask] / density[mask].sum()
            )
        self.feed = f.mu - self.matrix @ self.flow[0]
        require(
            self.feed.min() > -1.0e-6 and self.matrix.sum(0).max() <= 1.00000001,
            "Probability transfer mismatch.",
        )
        self.feed = np.maximum(0, self.feed)
        self.test = np.array(TRUTH)
        if c.radiation != 2:
            self.test[3] = c.fraction if c.radiation else 0.0
        self.toys = []
        self.draws = np.empty((0, len(n)), dtype=np.int64)
        if c.toys:
            finer = Kernel(self.x, c, 0.0625 if c.response else 0.015625)
            expected = finer.apply(self.test, c)
            self.draws = np.random.default_rng([42, c.seed]).multinomial(
                self.total, expected / expected.sum(), size=c.toys
            )
            for j, row in enumerate(self.draws):
                step(6 + j, c.toys + 7)
                self.toys.append(fit(kernel, row.astype(float), c))
        step(c.toys + 7, c.toys + 7)
        self.warning = (
            "Poor shape fit. Check residuals, radiation and acceptance."
            if f.review
            else "Conditional shape fit. Validate the response before interpreting parameters."
        )
        if f.boundary:
            self.warning = "A fit parameter reached a bound. Check model sensitivity."


def demo(i=0):
    if i == 0:
        return co.demo(2)[0], Config()
    c = Config(response=[0, 2, 1, 0, 0][i], scheme=1, radiation=0 if i == 4 else 2)
    x = np.arange(66, 117, dtype=float)
    p = np.array(TRUTH)
    if i == 4:
        p[3] = 0
    y = Kernel(x, c, 0.0625 if c.response else 0.015625).apply(p, c)
    data = np.random.default_rng([42, 100 + i]).multinomial(60000, y / y.sum())
    return co.Spectrum(tuple(range(66, 117)), tuple(map(int, data)), DEMO[i]), c
