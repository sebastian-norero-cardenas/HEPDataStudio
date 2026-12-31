# SPDX-License-Identifier: GPL-3.0-only
"""Frozen region assignments, blinded data projection and bounded likelihood fits."""

import math
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import numpy as np
from scipy.optimize import brentq, minimize_scalar
from scipy.special import log_ndtr, ndtr, xlogy

from . import limits as lm
from . import mc_stats as mc
from .project import require

ROLES = ("SR", "CR", "VR")
SOURCES = ("Imported counts", "Synthetic exercise")
REASONS = ("Analysis approved", "Closure exercise", "Independent review")
DEMO = (
    "X125   ·   window",
    "Nine masses   ·   common data",
    "Broad spectrum",
    "Window + pT > 65",
    "Sparse counts   ·   S3 B7",
)
STATES = ("Design", "Blinded", "Open")


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def regions(base):
    n = len(base.t.b)
    if n == 8:
        return ("CR", "VR", "SR", "SR", "SR", "SR", "SR", "CR")
    if base.c.axis or n < 3:
        return ("SR",) * n
    return ("CR",) + ("SR",) * (n - 2) + ("VR",)


def demo_counts(base, kind=0):
    """Public exercises only. The fitting code never receives the injected strength."""
    strength = (0.36, 0.0, 1.0)[kind]
    rng = np.random.Generator(np.random.PCG64(38002 + kind))
    return tuple(map(int, rng.poisson(base.t.b + strength * base.t.s)))


def validate_counts(values, n):
    require(
        type(values) is tuple
        and len(values) == n
        and all(type(v) is int and 0 <= v <= 10**9 for v in values),
        "Provide one nonnegative integer count per bin (maximum 10⁹).",
    )


@dataclass(frozen=True)
class Record:
    roles: tuple
    values: tuple
    source: str = ""
    bound: str = ""
    opened: str = ""
    analyst: str = ""
    reason: str = ""

    @property
    def state(self):
        return 2 if self.opened else int(bool(self.bound))


def plan(base, roles=None):
    return Record(regions(base) if roles is None else roles, (None,) * len(base.t.b))


def validate(base, r):
    n = len(base.t.b)
    require(
        type(r.roles) is tuple
        and len(r.roles) == n
        and all(x in ROLES for x in r.roles)
        and "SR" in r.roles,
        "Assign one role per bin and keep at least one signal region.",
    )
    require(type(r.values) is tuple and len(r.values) == n, "Invalid data length.")
    for v, k in zip(r.values, r.roles, strict=True):
        visible = r.state == 2 or r.state == 1 and k != "SR"
        require(
            (type(v) is int and 0 <= v <= 10**9) if visible else v is None,
            "Counts do not match the blinding state.",
        )
    require(
        all(type(t) is str for t in (r.source, r.bound, r.opened, r.analyst, r.reason)),
        "Invalid record.",
    )
    require(
        r.source in SOURCES if r.state else not r.source,
        "Missing or invalid provenance.",
    )
    for stamp in (r.bound, r.opened):
        if stamp:
            dt = datetime.fromisoformat(stamp)
            require(
                dt.tzinfo == UTC and stamp == dt.isoformat(timespec="seconds"),
                "Use canonical UTC.",
            )
    if r.state == 2:
        require(
            r.bound
            and r.opened >= r.bound
            and r.reason in REASONS
            and 1 <= len(r.analyst) <= 48
            and r.analyst[0].isalnum()
            and all(x.isalnum() or x in " ._-" for x in r.analyst),
            "Enter an analyst ID and a valid review reason.",
        )
    else:
        require(
            not r.analyst and not r.reason,
            "Blinded record contains a release decision.",
        )


def attach(d, counts, source=SOURCES[0], stamp=None):
    require(d.r.state == 0, "Start a new design before importing data.")
    require(type(counts) is tuple and len(counts) == len(d.t.b), "Missing bins.")
    validate_counts(
        tuple(
            0 if k == "SR" and x is None else x
            for x, k in zip(counts, d.r.roles, strict=True)
        ),
        len(d.t.b),
    )
    visible = tuple(
        None if k == "SR" else x for k, x in zip(d.r.roles, counts, strict=True)
    )
    return run(
        d.base, replace(d.r, source=source, values=visible, bound=stamp or now())
    )


def unblind(d, counts, analyst, reason, confirmation, stamp=None):
    require(
        d.r.state == 1 and confirmation == "UNBLIND",
        "Type UNBLIND to release all signal regions.",
    )
    validate_counts(counts, len(d.t.b))
    require(
        all(x is None or x == y for x, y in zip(d.r.values, counts, strict=True)),
        "Visible counts differ from the frozen study.",
    )
    return run(
        d.base,
        replace(
            d.r,
            values=counts,
            opened=stamp or now(),
            analyst=analyst.strip(),
            reason=reason,
        ),
    )


def profile(n, a, y, v):
    """At n=0 the dual variable can reach 1 exactly. Use a projected Newton step."""
    if min(n) > 0:
        return mc.profile(np.zeros_like(n), a, y, v, observations=n)
    w = np.divide(v, y, out=np.zeros_like(v), where=y != 0)
    k = np.divide(y, w, out=np.zeros_like(y), where=w != 0)
    cov = a @ a.T
    pos = n > 0
    u = np.zeros(len(n))

    def objective(x):
        if np.any(x[pos] >= 1) or np.any(1 + w * x[:, None] <= 0):
            return math.inf
        return (
            0.5 * x @ cov @ x
            - n[pos] @ np.log1p(-x[pos])
            - (k * np.log1p(w * x[:, None])).sum()
            - x @ np.where(w == 0, y, 0).sum(axis=1)
        )

    for step in range(120):
        den = 1 + w * u[:, None]
        z = np.where(pos, 1 - u, 1.0)
        g = n / z - (y / den).sum(axis=1) + cov @ u
        free = ~((u >= 1) & (g <= 0))
        if np.max(np.abs(g * free)) < 2.0e-8:
            break
        H = cov + np.diag(n / z**2 + (v / den**2).sum(axis=1) + 1.0e-11)
        delta = np.zeros_like(u)
        delta[free] = np.linalg.solve(H[np.ix_(free, free)], g[free])
        base = objective(u)
        for direction in (delta, g * free / np.diag(H)):
            alpha = 1.0
            for _ in range(80):
                new = u - alpha * direction
                new[~pos] = np.minimum(1.0, new[~pos])
                slope = g @ (new - u)
                if slope < 0 and objective(new) <= base + 1.0e-4 * slope + 1.0e-12:
                    u = new
                    break
                alpha *= 0.5
            else:
                continue
            break
        else:
            raise ValueError("Zero-count fit failed. Review the binning.")
    else:
        raise ValueError("Zero-count fit did not converge.")
    scale = 1 / den
    theta = -a.T @ u
    shift = (y * (scale - 1)).sum(axis=1)
    fitted = (y * scale).sum(axis=1) + a @ theta
    require(min(fitted) > -1e-7 and all(fitted[pos] > 0), "Infeasible zero-bin fit.")
    fitted = np.maximum(fitted, 0.0)
    terms = 2 * (fitted - n + xlogy(n, n / np.maximum(fitted, 1.0e-300)))
    aux = 2 * (k * (scale - 1 - np.log(scale))).sum(axis=1)
    q = max(0.0, float(sum(terms + aux) + theta @ theta))
    require(
        abs(q + 2 * objective(u)) < 2e-6 * (1 + q),
        "Zero-count likelihood inconsistent.",
    )
    return mc.Fit(math.sqrt(q), theta, fitted, terms, aux, scale, shift, step)


class Restricted:
    def __init__(self, t, mask):
        self.t = t
        self.mask = mask
        self.s = t.s[mask]
        self.b = t.b[mask]
        self.lumi = t.lumi
        require(
            self.s.sum() > 0,
            "No signal remains in the inference bins. Review the validation regions.",
        )

    def arrays(self, c, mu, lumi):
        return tuple(x[self.mask] for x in self.t.arrays(c, mu, lumi))


def tails(q, a):
    """Wald transform of q-tilde with the physical lower bound at zero."""
    if a <= 1e-12:
        return 0.5, 0.5, 1.0
    h = math.sqrt(q) if q <= a * a else (q / a + a) / 2
    return (
        float(ndtr(-h)),
        float(ndtr(a - h)),
        float(math.exp(log_ndtr(-h) - log_ndtr(a - h))),
    )


class Inference:
    def __init__(self, t, c, mask, counts):
        self.t = t
        self.c = c
        self.mask = mask
        self.slice = Restricted(t, mask)
        self.curve = lm.Curve(self.slice, c, t.lumi)
        self.bands = self.curve.bands(c.level, c.method)
        self.med = self.bands[2]
        require(
            self.med is not None and self.med > 0,
            "Expected median not resolved in the selected bins.",
        )
        self.coeff = (1.0, t.input_fb, float(self.slice.s.sum() / t.lumi))
        self.cache = {}
        self.mu = self.upper = self.q0 = self.z = self.p0 = self.best = self.null = None
        if counts is None:
            return
        self.n = counts[mask]
        self.null = self.fit(0.0)
        # Search multiple brackets to avoid assuming a quadratic observed profile.
        grid = np.r_[0.0, self.med * np.geomspace(0.005, 4.0, 16)]
        grid = np.unique(np.minimum(lm.CAP, grid))
        values = [self.loss(x) for x in grid]
        while grid[-1] < lm.CAP and (
            values[-1] <= min(values) + 8 or values[-1] < values[-2]
        ):
            grid = np.r_[grid, min(lm.CAP, grid[-1] * 2)]
            values.append(self.loss(grid[-1]))
        require(values[-1] > min(values) + 1e-8, "Could not bracket a finite best fit.")
        candidates = [0.0]
        for i in range(len(grid) - 1):
            if i == 0 or values[i] <= min(values[i - 1], values[i + 1]):
                out = minimize_scalar(
                    self.loss,
                    bounds=(grid[max(0, i - 1)], grid[i + 1]),
                    method="bounded",
                    options={"xatol": 1e-9},
                )
                require(out.success, "Signal-strength fit failed.")
                candidates.append(float(out.x))
        self.mu = min(candidates, key=self.loss)
        if self.loss(0) - self.loss(self.mu) < 1e-10:
            self.mu = 0.0
        self.best = self.fit(self.mu)
        self.q0 = max(0.0, self.null.z**2 - self.best.z**2)
        self.z = math.sqrt(self.q0)
        self.p0 = float(ndtr(-self.z))
        self.upper = self.crossing()

    def fit(self, x):
        key = float(x)
        if key not in self.cache:
            _, a, y, v = self.slice.arrays(self.c, key, self.t.lumi)
            self.cache[key] = profile(self.n, a, y, v)
        return self.cache[key]

    def loss(self, x):
        return self.fit(x).z ** 2

    def test(self, x):
        a = self.curve.fit(x).z
        if self.mu is None:
            return [x, a * a, lm.expected(a, 0), lm.expected(a, 1), *[None] * 6]
        delta = self.loss(x) - self.best.z**2
        require(delta >= -1e-6, "A lower minimum was found. Review the likelihood.")
        q = max(0.0, delta) if x > self.mu else 0.0
        sb, b, cls = tails(q, a)
        return [
            x,
            a * a,
            lm.expected(a, 0),
            lm.expected(a, 1),
            max(0.0, delta),
            q,
            cls,
            sb,
            b,
            self.loss(x),
        ]

    def crossing(self):
        def difference(x):
            return self.test(x)[6 + self.c.method] - (1 - self.c.level / 100)

        lo = self.mu
        hi = min(lm.CAP, lo + max(1e-8, self.med * 0.05))
        if self.c.method and not lo:
            lo = self.med * 1.0e-5
            if difference(lo) <= 0:
                return 0.0
        while hi > lo:
            if difference(hi) <= 0:
                return float(brentq(difference, lo, hi, xtol=1e-10))
            lo, hi = hi, min(lm.CAP, self.mu + (hi - self.mu) * 1.55)
        return None


class Study:
    def __init__(self, base, r):
        validate(base, r)
        self.base = base
        self.r = r
        self.c = c = base.c
        self.t = t = base.t
        self.mask = np.array([x != "VR" for x in r.roles])
        control = np.array([x == "CR" for x in r.roles])
        self.control = None
        if r.state and any(control):
            _, a, y, v = t.arrays(c, 0.0, t.lumi)
            self.control = profile(
                np.array(
                    [x for x, k in zip(r.values, r.roles, strict=True) if k == "CR"],
                    float,
                ),
                a[control],
                y[control],
                v[control],
            )
        data = np.asarray(r.values, float) if r.state == 2 else None
        self.scan = []
        points = (
            sorted((x, i) for i, x in enumerate(c.masses))
            if c.axis
            else [(t.lumi, c.focus)]
        )
        for x, i in points:
            if i == c.focus:
                self.selected = len(self.scan)
            hyp = t if i == c.focus else lm.Template(base.d, c, i)
            self.scan.append((x, Inference(hyp, c, self.mask, data)))
        self.main = m = self.scan[self.selected][1]
        stop = max(m.med * 2, (m.upper or 0) * 1.28, (m.mu or 0) + m.med * 1.35)
        xs = [*np.linspace(0, min(stop, lm.CAP), 57).tolist(), m.med, m.upper, m.mu]
        self.tests = [m.test(x) for x in sorted({x for x in xs if x is not None})]
        self.bins = []
        z = 0
        ic = 0
        for i, (k, x) in enumerate(zip(r.roles, r.values, strict=True)):
            cr = best = bg = None
            if self.control and k == "CR":
                cr = self.control.fitted[ic]
                ic += 1
            if k != "VR" and m.best is not None:
                best = m.best.fitted[z]
                bg = m.null.fitted[z]
                z += 1
            residual = None if x is None else (x - t.b[i]) / math.sqrt(t.b[i])
            self.bins.append(
                [
                    i + 1,
                    *base.d.edges[i : i + 2],
                    k,
                    t.b[i],
                    t.s[i],
                    x,
                    residual,
                    cr,
                    bg,
                    best,
                ]
            )


def run(base, r=None):
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            return Study(base, plan(base) if r is None else r)
    except (ArithmeticError, np.linalg.LinAlgError) as e:
        raise ValueError(
            "Numerical limits exceeded. Review the bins and counts."
        ) from e


def example(i=0):
    return run(lm.run(lm.example(i)))
