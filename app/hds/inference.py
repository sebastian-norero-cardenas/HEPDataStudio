# SPDX-License-Identifier: GPL-3.0-only
"""Statistical primitives for independent binned counts and measurements."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.special import gammaln, ndtri, voigt_profile, xlogy

from .figure_spec import number
from .project import require

WLS = "Least squares"
POISSON = "Poisson likelihood"
BW = "Breit–Wigner"
BW_C = BW + " + constant"
BW_E = BW + " + exponential"
VOIGT = "Voigt"
VOIGT_C = "Voigt + constant"
VOIGT_E = "Voigt + exponential"
RESONANCES = (BW, BW_C, BW_E, VOIGT, VOIGT_C, VOIGT_E)
LEVELS = (0.6826894921370859, 0.90, 0.95, 0.99)
NODES, WEIGHTS = np.polynomial.legendre.leggauss(24)


@dataclass(frozen=True)
class Limit:
    name: str
    initial: float | None = None
    low: float | None = None
    high: float | None = None
    fixed: bool = False

    def check(self):
        require(
            type(self.fixed) is bool
            and all(
                v is None or number(v) for v in (self.initial, self.low, self.high)
            ),
            "Supply finite numbers for parameter settings.",
        )
        require(
            not self.fixed or self.initial is not None,
            f"Set a value before fixing {self.name}.",
        )
        require(
            self.low is None or self.high is None or self.low < self.high,
            f"Bounds for {self.name} must increase. Use Fixed for equality.",
        )


def solver_axes(names, pivot, radius, y, binned):
    """Map dimensionless solver coordinates to parameters in the user's units.

    Shifting the centre keeps finite differences local even for a narrow
    window far from zero. Densities change inversely with X for counts,
    whereas areas do so proportionally for point measurements.
    """
    height = float(np.max(np.abs(y))) or 1.0
    density = height / radius if binned else height
    scales = {"S": height if binned else height * radius, "k": 1.0 / radius,
              "μ": radius, "γ": radius * 0.05, "Γ": radius * 0.05, "σ": radius * 0.05}
    offset = np.array([pivot if name == "μ" else 0.0 for name in names])
    units = np.array([scales.get(name, density) for name in names])
    require(np.all(np.isfinite(units) & (units > 0)), "Rescale the data before fitting.")
    return offset, units


def prepare(names, p0, bounds, limits):
    """Intersect explicit limits with the model domain and pack free coordinates."""
    low, high = (np.broadcast_to(x, (len(names),)).astype(float) for x in bounds)
    p = np.array(p0, dtype=float)
    free = np.ones(len(names), dtype=bool)
    seen = set()
    for item in limits:
        item.check()
        name = item.name
        require(name in names and name not in seen, "Unknown or repeated parameter.")
        seen.add(name)
        j = names.index(name)
        free[j] = not item.fixed
        if item.low is not None:
            low[j] = max(item.low, low[j])
        if item.high is not None:
            high[j] = min(item.high, high[j])
        require(low[j] < high[j], f"{name} limits are outside the model domain.")
        if item.initial is not None:
            require(low[j] <= item.initial <= high[j], f"{name} is outside its bounds.")
            p[j] = item.initial
        elif not low[j] < p[j] < high[j]:
            if np.isfinite(low[j]) and np.isfinite(high[j]):
                p[j] = low[j] * 0.5 + high[j] * 0.5
            elif np.isfinite(low[j]):
                p[j] = low[j] + max(1.0, 0.1 * abs(low[j]))
            else:
                p[j] = high[j] - max(1.0, 0.1 * abs(high[j]))
    require(free.any(), "Release at least one parameter for a fit.")
    return p, free, low, high


def resonance_names(model):
    names = ("S", "μ", "Γ")
    if model.startswith(VOIGT):
        names += ("σ",)
    if model.endswith("constant"):
        names += ("B",)
    if model.endswith("exponential"):
        names += ("B", "k")
    return names


def resonance_start(model, rates, x, pivot, scale):
    names = resonance_names(model)
    base = max(0.0, float(np.percentile(rates, 10))) if "B" in names else 0.0
    top = rates.max()
    width = scale * max(0.04, np.mean(rates >= 0.5 * (top + base)))
    guess = [
        max(top - base, top * 0.1) * math.pi * width,
        x[np.argmax(rates)],
        width * (1.55 if "σ" in names else 2),
    ]
    lo = [0.0, pivot - scale, scale * 1e-5]
    hi = [np.inf, pivot + scale, scale * 16]
    if "σ" in names:
        guess.append(0.45 * width)
        lo.append(1e-5 * scale)
        hi.append(scale * 8)
    if "B" in names:
        guess.append(max(0.001 * top, base))
        lo.append(0.0)
        hi.append(np.inf)
    if "k" in names:
        guess.append(0.0)
        lo.append(-50 / scale)
        hi.append(50 / scale)
    return names, guess, (lo, hi)


def voigt_bins(left, right, mu, sigma, gamma):
    """24-point Gauss-Legendre rule, geometrically subdivided for narrow cores."""
    a, b = left - mu, right - mu
    size = max(sigma, gamma)
    ids = None
    if np.max(b - a) > size * 2:
        extent = max(abs(a.min()), abs(b.max()))
        radii = size * 2.0 ** np.arange(max(1, math.ceil(math.log2(extent / size)) + 1))
        grid = np.r_[-radii[::-1], 0.0, radii]
        new_a, new_b, ids = [], [], []
        for i, (u, v) in enumerate(zip(a, b, strict=True)):
            borders = np.r_[u, grid[(grid > u) & (grid < v)], v]
            new_a.extend(borders[:-1])
            new_b.extend(borders[1:])
            ids.extend([i] * (len(borders) - 1))
        a, b = np.array(new_a), np.array(new_b)
    mid, half = (a + b) * 0.5, (b - a) * 0.5
    z = voigt_profile(mid[:, None] + half[:, None] * NODES, sigma, gamma)
    val = (z * WEIGHTS).sum(axis=1) * half
    return val if ids is None else np.bincount(ids, weights=val, minlength=len(left))


def exponential(height, k, x, pivot, edges):
    y = height * np.exp(k * (x - pivot))
    if edges is None:
        return y
    width = edges[1] - edges[0]
    t = k * width / 2
    correction = np.ones_like(t)
    np.divide(np.sinh(t), t, out=correction, where=t != 0)
    return y * width * correction


def resonance(model, params, x, pivot, edges):
    """Normalized nonrelativistic line shape. S is the area on the entire real axis."""
    s, mu, width = params[:3]
    half = width / 2
    is_voigt = model.startswith(VOIGT)
    if edges is None:
        pdf = (
            voigt_profile(x - mu, params[3], half)
            if is_voigt
            else half / (math.pi * ((x - mu) ** 2 + half**2))
        )
    else:
        left, right = edges
        pdf = (
            voigt_bins(left, right, mu, params[3], half)
            if is_voigt
            else np.arctan2((right - left) * half, half**2 + (left - mu) * (right - mu))
            / math.pi
        )
    background = np.zeros_like(pdf)
    if model.endswith("constant"):
        background = params[-1] * (np.ones_like(x) if edges is None else right - left)
    if model.endswith("exponential"):
        background = exponential(*params[-2:], x, pivot, edges)
    return s * pdf, background


def deviance(y, pred):
    """Signed square root of the exact Poisson deviance. Stable near the optimum."""
    require(
        np.all(np.isfinite(pred)) and (pred >= 0).all(),
        "Poisson means must be nonnegative and finite.",
    )
    nz = y > 0
    d = pred.copy().astype(float)
    a, b = y[nz], np.maximum(pred[nz], 1e-300)
    t = (b - a) / a
    close = np.abs(t) < 1e-4
    val = b - a + a * (np.log(a) - np.log(b))
    u = t[close]
    val[close] = a[close] * u**2 * (0.5 - u / 3 + u**2 / 4 - u**3 / 5)
    d[nz] = val
    return np.sign(y - pred) * np.sqrt(2 * np.maximum(d, 0))


def summary(r, y, minus, plus):
    mask = r.data.eligible
    if r.spec.objective == POISSON:
        m = r.pred[mask]
        ll = np.sum(xlogy(y, m) - m - gammaln(y + 1))
    else:
        # Split-normal errors with known scales. For event WLS use the estimated common scale.
        scales = (minus + plus) * 0.5 if r.data.dist is None else r.sigma[mask]
        ll = (
            -0.5 * r.score - np.log(scales).sum() - 0.5 * len(y) * math.log(2 * math.pi)
        )
    require(math.isfinite(ll), "Likelihood outside supported range.")
    r.loglike = float(ll)
    r.aic = 2 * (r.nfree - r.loglike)
    r.bic = math.log(len(y)) * r.nfree - 2 * r.loglike


def covariance(jac, free):
    norms = np.linalg.norm(jac, axis=0)
    require((norms > 0).all(), "A fit parameter is unconstrained.")
    _, singular, v = np.linalg.svd(jac / norms, full_matrices=False)
    require(
        singular[-1] > singular[0] * 1e-9,
        "Near-singular covariance. Release fewer parameters or extend the range.",
    )
    inv = (v.T / singular) / norms[:, None]
    small = inv @ inv.T
    err = np.sqrt(np.diag(small))
    require(
        np.all(np.isfinite(err)) and np.min(err) > 0,
        "Unreliable covariance. Rescale the data.",
    )
    cov = np.zeros((len(free), len(free)))
    corr = np.full_like(cov, np.nan)
    cov[np.ix_(free, free)] = small
    corr[np.ix_(free, free)] = np.clip(small / np.outer(err, err), -1, 1)
    return cov, corr


def zscore(level):
    return float(ndtri((1 + level) / 2))


def gradient(p, free, lo, hi, predict):
    """Model Jacobian. Use central steps unless a physical bound intervenes."""
    cols = []
    for j in np.flatnonzero(free):
        step = np.cbrt(np.finfo(float).eps) * max(abs(p[j]), 1.0)
        left = p.copy()
        right = p.copy()
        left[j] = max(p[j] - step, lo[j])
        right[j] = min(p[j] + step, hi[j])
        cols.append((predict(right) - predict(left)) / (right[j] - left[j]))
    return np.column_stack(cols)
