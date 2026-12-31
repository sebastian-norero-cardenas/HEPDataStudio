# SPDX-License-Identifier: GPL-3.0-only
"""Single-bin expected discovery with linear rate responses and Gaussian constraints.

The Asimov count n = S+B is held fixed. Under mu=0 the data constrain only
the projection of the nuisance vector onto the total background response.
The equivalent scalar shift has variance V = 1^T C_B 1. No matrix inverse
is needed, including for perfectly correlated or cancelling responses.
"""

import math
from dataclasses import dataclass, replace

from . import signals as sb
from .project import require

FAMILIES = ("Process norm", "Experimental", "Theory", "Luminosity")
EXAMPLES = (
    "Mass window   ·   synthetic",
    "Baseline   ·   synthetic",
    "WJ01   ·   HCS split",
    "Control   ·   exact",
    "Control   ·   signed",
)
NAN = math.nan


@dataclass(frozen=True)
class Model:
    # All entries in percent. The last two per-process responses can be signed.
    rates: tuple
    lumi: float = 1.5
    experimental: float = 100
    theory: float = 100
    low: float = 1
    high: float = 3000
    steps: int = 100
    focus: int = 0


def example(j=0):
    if j == 0:
        samples, c = sb.examples(0)
        return sb.run(
            samples,
            replace(c, cuts=c.cuts + sb.parse_cuts("mass_GeV > 115\nmass_GeV < 135")),
        )
    return sb.example(j - 1)


def default(r, focus=0):
    rates = [(2.0, 2.0, 3.0) if p.sample.signal else (3.0, 2.0, 4.0) for p in r.parts]
    if r.cfg.origin == sb.TITLES[0] and [p.name for p in r.parts] == [
        "X125",
        "X155",
        "Continuum",
        "Top",
        "Other",
    ]:
        rates = [(2, 2, 3), (2, 2, 3), (2, 2, 3), (3, 2, 5), (6, 1.5, 7)]
    l = r.cfg.lumi
    return Model(
        tuple(rates), low=max(1e-12, l / 30), high=min(1e12, l * 100), focus=focus
    )


def check(r, m):
    require(
        type(m.rates) is tuple
        and len(m.rates) == len(r.parts)
        and all(
            type(row) is tuple
            and len(row) == 3
            and all(sb.valid(x) and abs(x) <= 100 for x in row)
            and row[0] >= 0
            for row in m.rates
        ),
        "Enter a norm of 0–100% and signed responses of −100 to 100% for each sample.",
    )
    require(
        all(sb.valid(x) and 0 <= x <= 100 for x in (m.lumi, m.experimental, m.theory)),
        "Luminosity error and common shares must be 0–100%.",
    )
    require(type(m.focus) is int and 0 <= m.focus < len(r.signals), "Select a signal.")
    require(
        sb.valid(m.low)
        and sb.valid(m.high)
        and 1e-12 <= m.low <= r.cfg.lumi <= m.high <= 1e12
        and m.low < m.high
        and type(m.steps) is int
        and 10 <= m.steps <= 300,
        "Use an increasing range containing the input luminosity (10⁻¹² to 10¹² fb⁻¹) and 10–300 steps.",
    )


@dataclass(frozen=True)
class Fit:
    known: float = NAN
    z: float = NAN
    b0: float = NAN
    pull: float = NAN
    poisson: float = NAN
    ceiling: float = NAN


def deviance(signal, bkg):
    """Poisson deviance for mean bkg and positive count bkg + signal."""
    x = signal / bkg
    if abs(x) < 0.001:
        return (signal / math.sqrt(bkg)) ** 2 * (
            1 - x / 3 + x * x / 6 - x**3 / 10 + x**4 / 15 - x**5 / 21
        )
    return 2 * bkg * ((1 + x) * math.log1p(x) - x)


def fit(s, b, sigma):
    if not (0 <= s and b > 0 and sigma >= 0 and all(map(math.isfinite, (s, b, sigma)))):
        return Fit()
    known = math.sqrt(deviance(s, b))
    if sigma == 0:
        return Fit(known, known, b, 0.0, known * known, math.inf if s else 0.0)
    # Solve V*r^2 + (B+V)*r - S = 0 for r = n/b0 - 1.
    v = sigma * sigma
    residual = 2 * s / (b + v + math.hypot(b + v, 2 * sigma * math.sqrt(s)))
    pull = sigma * residual
    b0 = b + sigma * pull
    qp = deviance(residual * b0, b0)
    z = math.hypot(math.sqrt(qp), pull)
    require(
        all(map(math.isfinite, (known, b0, z, pull, qp))),
        "Rescale extreme event weights.",
    )
    return Fit(known, z, b0, pull, qp, s / sigma)


@dataclass(frozen=True)
class Point:
    lumi: float
    s: float
    b: float
    ds: float
    db: float
    db_diag: float
    fit: Fit
    diag: float
    reason: str

    def at(self, lumi):
        t = lumi / self.lumi
        return point(
            lumi,
            self.s * t,
            self.b * t,
            self.ds * t,
            self.db * t,
            self.db_diag * t,
            self.reason,
        )


def point(l, s, b, ds, db, dd, reason):
    return Point(
        l,
        s,
        b,
        ds,
        db,
        dd,
        fit(s, b, db) if not reason else Fit(),
        fit(s, b, dd).z if not reason else NAN,
        reason,
    )


@dataclass(frozen=True)
class Target:
    known: float = NAN
    profiled: float = NAN
    status: str = "undefined"


def crossing(p, target, m):
    """Monotone inversion, independent of displayed grid and plot bounds."""
    if p.reason:
        return Target(status=p.reason)
    if not p.s:
        return Target(status="no signal")
    if not p.fit.known:
        return Target(status="unresolved")
    ideal = p.lumi * (target / p.fit.known) ** 2
    if p.fit.ceiling <= target:
        return Target(ideal, NAN, "ceiling")
    x = ideal
    if p.db:
        low = ideal
        for _ in range(84):
            if p.at(x).fit.z >= target:
                break
            low = x
            x *= 2
        else:
            return Target(ideal, NAN, "unresolved")
        for _ in range(60):
            mid = (low + x) / 2
            if p.at(mid).fit.z >= target:
                x = mid
            else:
                low = mid
    return Target(
        ideal,
        x,
        "below range"
        if x < m.low * (1 - 1e-11)
        else "above range"
        if x > m.high * (1 + 1e-11)
        else "in range",
    )


def response(y, rate, lum):
    return tuple(y * t / 100 for t in (*rate, lum))


def variance(values, f):
    # Convex mixture of independent and one shared unit-normal constraint.
    return (1 - f) * math.fsum(t * t for t in values) + f * math.fsum(values) ** 2


def parts(a, shares):
    return tuple(
        variance(v, f) for v, f in zip(zip(*a, strict=True), shares, strict=True)
    )


def norm(a):
    return math.hypot(*(x for row in a for x in row))


def cov(a, b, f, same):
    return math.fsum(
        x * y * (1 if same else share) for x, y, share in zip(a, b, f, strict=True)
    )


class Study:
    def __init__(self, r, m):
        check(r, m)
        self.r = r
        self.m = m
        self.signal = r.signals[m.focus]
        self.shares = (0.0, m.experimental / 100, m.theory / 100, 1.0)
        self.rates = dict(zip(r.parts, m.rates, strict=True))
        self.processes = [self.signal, *r.backgrounds]
        self.base, self.responses, self.variances = self.evaluate("flow", -1)
        p = self.base
        self.targets = {i: crossing(p, i, m) for i in (3, 5)}
        grid = {m.low, m.high, r.cfg.lumi}
        grid.update(
            m.low * (m.high / m.low) ** (i / m.steps) for i in range(1, m.steps)
        )
        self.curve = [p.at(x) for x in sorted(grid)]
        self.scan = [self.evaluate("scan", j)[0] for j in range(len(r.grid))]
        self.flow = [self.evaluate("flow", j)[0] for j in range(len(r.stages))]
        self.covariance = []
        self.correlation = []
        for i, a in enumerate(self.responses):
            row = []
            cor = []
            for j, b in enumerate(self.responses):
                v = cov(a, b, self.shares, i == j)
                scale = math.hypot(*a) * math.hypot(*b)
                row.append(v)
                cor.append(min(1.0, max(-1.0, v / scale)) if scale else NAN)
            self.covariance.append(row)
            self.correlation.append(cor)
        self.impact = []
        for i, t in enumerate(self.variances):
            remaining = math.sqrt(
                math.fsum(x for j, x in enumerate(self.variances) if j != i)
            )
            drop = fit(p.s, p.b, remaining).z if not p.reason else NAN
            self.impact.append(
                (
                    FAMILIES[i],
                    math.sqrt(t),
                    t / (p.db**2) if p.db else NAN,
                    drop,
                    drop - p.fit.z,
                )
            )
        # Positive null mean only. The nuisance coordinate is the effective
        # unit-normal direction of the summed background response.
        self.profile = []
        if not p.reason and p.db:
            for u in sorted(
                {
                    p.fit.pull,
                    0.0,
                    *(max(3.0, p.fit.pull + 2) * j / 80 for j in range(-80, 81)),
                }
            ):
                b = p.b + p.db * u
                if b <= 0:
                    continue
                q = deviance(p.s - p.db * u, b)
                self.profile.append((u, b, q, u * u, q + u * u))
        self.pulls = []
        if not p.reason:
            for j, f in enumerate(self.shares):
                rows = self.responses[1:]
                if f:
                    v = math.sqrt(f) * math.fsum(t[j] for t in rows)
                    self.add_pull(j, "Shared", v)
                if f < 1:
                    for t, row in zip(r.backgrounds, rows, strict=True):
                        self.add_pull(j, t.name, math.sqrt(1 - f) * row[j])

    def add_pull(self, j, key, v):
        p = self.base
        theta = p.fit.pull * (v / p.db) if p.db else 0.0
        self.pulls.append((FAMILIES[j], key, v, theta, v * theta))

    def evaluate(self, key, i):
        r = self.r
        ys = [float(getattr(t, key).y[i]) for t in self.processes]
        require(
            all(abs(v) <= 1e40 for v in ys), "Rescale the input yields for this model."
        )
        rows = [
            response(y, self.rates[t], self.m.lumi)
            for y, t in zip(ys, self.processes, strict=True)
        ]
        vs = parts(rows[1:], self.shares)
        b = float(getattr(r.bkg, key).y[i])
        reason = ""
        if ys[0] < 0:
            reason = "negative signal"
        elif b <= 0 or not math.isfinite(r.results[self.signal.name, key][i, 2]):
            reason = "invalid background"
        elif any(t < 0 for t in ys[1:]):
            reason = "negative component"
        p = point(
            r.cfg.lumi,
            ys[0],
            b,
            math.hypot(*rows[0]),
            math.sqrt(math.fsum(vs)),
            norm(rows[1:]),
            reason,
        )
        return p, rows, vs


def run(r, m=None):
    try:
        return Study(r, default(r) if m is None else m)
    except ArithmeticError as exc:
        raise ValueError("Rate model exceeds numerical range.") from exc
