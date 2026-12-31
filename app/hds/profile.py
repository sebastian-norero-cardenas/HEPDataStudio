# SPDX-License-Identifier: GPL-3.0-only
"""Profile likelihood for independent Poisson bins with an optional Gaussian auxiliary measurement."""

import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import brentq, least_squares
from scipy.special import chdtri, wofz

from .figure_spec import number
from .inference import RESONANCES, VOIGT, covariance, deviance, exponential, solver_axes
from .project import require
from .statistics import EXP, GAUSS, LORENTZ, evaluate, fit, labels
from .statistics import example as study

LEVELS = (0.68, 0.95, 0.99)
LEVEL1 = tuple(float(chdtri(1, 1 - a)) for a in LEVELS)
LEVEL2 = tuple(float(chdtri(2, 1 - a)) for a in LEVELS)


@dataclass(frozen=True)
class Plan:
    x: str
    y: str
    grid: int = 31
    span: float = 4.0
    toys: int = 0
    seed: int = 140731
    auxiliary: str | None = None
    centre: float | None = None
    error: float | None = None

    def check(self, recipe):
        names = free_names(recipe)
        require(
            self.x != self.y and self.x in names and self.y in names,
            "Choose two different free parameters.",
        )
        require(
            type(self.grid) is int
            and self.grid in (15, 21, 31, 41, 61)
            and number(self.span)
            and self.span in (2.0, 3.0, 4.0, 5.0, 6.0),
            "Choose a supported grid and span.",
        )
        require(
            type(self.toys) is int
            and 0 <= self.toys <= 10000
            and type(self.seed) is int
            and 0 <= self.seed < 2**32,
            "Use 0–10,000 trials and an integer seed from 0 to 4294967295.",
        )
        if self.auxiliary is not None:
            require(
                self.auxiliary in names
                and number(self.centre)
                and number(self.error)
                and self.error > 0,
                "Use a free parameter, a finite auxiliary estimate and a positive absolute error.",
            )
        else:
            require(self.centre is None and self.error is None)
        return self


def free_names(recipe):
    require(
        recipe and recipe.poisson and recipe.weight is None and recipe.y is None,
        "Apply a Poisson fit to unweighted events in Statistics.",
    )
    fixed = {q.name for q in recipe.limits if q.fixed}
    names = tuple(k for k in labels(recipe.model, recipe.degree) if k not in fixed)
    require(len(names) >= 2, "Release at least two fit parameters in Statistics.")
    return names


def default(recipe):
    names = free_names(recipe)
    x, y = (
        ("Γ", "σ")
        if {"Γ", "σ"} <= set(names)
        else ("μ", "Γ")
        if {"μ", "Γ"} <= set(names)
        else names[:2]
    )
    return Plan(x, y)


def example(name="resonance"):
    s = study("resonance" if name == "calibrated" else name)
    s.page = 12
    s.profile = default(s.fit)
    if name == "calibrated":
        s.profile = replace(s.profile, auxiliary="σ", centre=0.4, error=0.06)
    if name == "resonance":
        s.profile = replace(s.profile, toys=100)
    return s


class Cancelled(Exception):
    pass


@dataclass
class Optimum:
    p: np.ndarray
    score: float
    boundary: tuple


class Problem:
    """A single immutable sample definition, shared by observed fits and toys."""

    def __init__(self, base, plan):
        self.base = base
        self.plan = plan.check(base.spec)
        self.names = base.names
        self.model = base.spec.model
        self.indices = tuple(self.names.index(n) for n in (plan.x, plan.y))
        self.aux = self.names.index(plan.auxiliary) if plan.auxiliary else None
        self.free = base.free.copy()
        self.lo = np.array(
            [v.low if v.low is not None else -np.inf for v in base.starts]
        )
        self.hi = np.array(
            [v.high if v.high is not None else np.inf for v in base.starts]
        )
        mask = base.data.eligible
        self.n = base.data.y[mask]
        self.x = base.data.x[mask]
        edges = np.array(base.spec.edges)
        self.bins = edges[:-1][mask], edges[1:][mask]
        self.edges = np.r_[self.bins[0], self.bins[1][-1]]
        self.width = np.diff(self.edges)
        self.offset, self.units = solver_axes(self.names, base.pivot, base.scale, self.n, True)
        self.cancel = lambda: False

    def predict(self, p):
        return evaluate(
            self.model, p, self.x, self.base.pivot, self.base.scale, self.bins
        )

    def derivative(self, p):
        """Bin integrals differentiated by edge fluxes. Gamma is the full width."""
        t = self.model
        a = self.edges
        pivot = self.base.pivot
        cols = []
        if t in RESONANCES:
            s, mu, width = p[:3]
            gamma = width / 2
            u = a - mu
            unit = p.copy()
            unit[0] = 1
            if "B" in self.names:
                unit[self.names.index("B")] = 0
            cols.append(self.predict(unit))
            if t.startswith(VOIGT):
                sigma = p[3]
                z = (u + 1j * gamma) / (sigma * math.sqrt(2))
                v = wofz(z) / (sigma * math.sqrt(2 * math.pi))
                density = v.real
                dg = -np.diff(v.imag)
                ds = (-np.diff(u * density) - gamma * dg) / sigma
                cols.extend([-s * np.diff(density), s * 0.5 * dg, s * ds])
            else:
                density = (gamma / math.pi) / (u * u + gamma * gamma)
                cols.extend([-s * np.diff(density), -s * np.diff(u * density) / width])
            if "B" in self.names and "k" not in self.names:
                cols.append(self.width)
        if t == EXP or t.endswith("exponential"):
            b, k = p[-2:]
            unit = exponential(1.0, k, self.x, pivot, self.bins)
            v = k * self.width / 2
            correction = np.zeros_like(v)
            small = np.abs(v) < 0.001
            correction[small] = v[small] / 3 - v[small] ** 3 / 45
            correction[~small] = 1 / np.tanh(v[~small]) - 1 / v[~small]
            cols.extend(
                [unit, b * unit * (self.x - pivot + self.width * 0.5 * correction)]
            )
        if t in (GAUSS, LORENTZ):
            height, mu, w = p[:3]
            u = a - mu
            if t == GAUSS:
                density = np.exp(-0.5 * (u / w) ** 2)
                unit = self.predict(np.array([1.0, mu, w]))
            else:
                density = 1 / (1 + (u / w) ** 2)
                unit = self.predict(np.array([1.0, mu, w, 0.0]))
            cols = [
                unit,
                -height * np.diff(density),
                height * (unit - np.diff(u * density)) / w,
            ]
            if t == LORENTZ:
                cols.append(self.width)
        return np.column_stack(cols)

    def solve(self, start, fixed=(), n=None, aux=None):
        if self.cancel():
            raise Cancelled()
        p = start.copy()
        free = self.free.copy()
        for i, value in fixed:
            p[i] = value
            free[i] = False
        if n is None:
            n = self.n
        if aux is None:
            aux = self.plan.centre

        origin, step = self.offset[free], self.units[free]

        def fun(q):
            if self.cancel():
                raise Cancelled()
            p[free] = origin + step * q
            d = deviance(n, self.predict(p))
            if self.aux is not None:
                d = np.append(d, (aux - p[self.aux]) / self.plan.error)
            return d

        def jac(q):
            p[free] = origin + step * q
            m = np.maximum(self.predict(p), 1.0e-180)
            d = deviance(n, m)
            factor = -1 / np.sqrt(m)
            use = np.abs(d) > 1e-7
            factor[use] = ((m[use] - n[use]) / m[use]) / d[use]
            j = self.derivative(p) * factor[:, None]
            if self.aux is not None:
                row = np.zeros(len(p))
                row[self.aux] = -1 / self.plan.error
                j = np.vstack((j, row))
            return j[:, free] * step

        bounds = ()
        if free.any():
            out = least_squares(
                fun,
                (p[free] - origin) / step,
                jac=jac,
                bounds=((self.lo[free] - origin) / step, (self.hi[free] - origin) / step),
                x_scale="jac",
                ftol=1.0e-10,
                gtol=1.0e-9,
                xtol=1.0e-10,
                max_nfev=160,
            )
            require(out.success, "Conditional fit did not converge.")
            p[free] = origin + step * out.x
            bounds = tuple(np.array(self.names)[free][out.active_mask != 0].tolist())
            score = out.fun @ out.fun
        else:
            d = fun([])
            score = d @ d
        require(np.isfinite(score), "Nonfinite likelihood.")
        return Optimum(p, float(score), bounds)

    def information(self, p):
        m = self.predict(p)
        require(np.all(m > 0), "Positive means are needed for the local covariance.")
        j = self.derivative(p) / np.sqrt(m)[:, None]
        if self.aux is not None:
            row = np.zeros(len(p))
            row[self.aux] = 1 / self.plan.error
            j = np.vstack((j, row))
        return covariance(j[:, self.free], self.free)

    def null_fit(self, best):
        # Shape parameters vanish with the signal. Only background parameters remain identifiable.
        if (
            not (self.model in RESONANCES or self.model == LORENTZ)
            or "B" not in self.names
            or not self.free[0]
            or self.lo[0] > 0
        ):
            return None
        fixed = [(0, 0.0)]
        for i in range(1, self.names.index("B")):
            fixed.append(
                (
                    i,
                    np.clip(self.plan.centre, self.lo[i], self.hi[i])
                    if i == self.aux
                    else best.p[i],
                )
            )
        start = best.p.copy()
        j = self.names.index("B")
        if self.free[j]:
            start[j] = np.clip(self.n.sum() / self.width.sum(), self.lo[j], self.hi[j])
        return self.solve(start, fixed)


def delta(value, best):
    d = value.score - best.score
    require(
        d >= -1e-5,
        "A conditional optimum beat the reference fit. Check starting values.",
    )
    return max(0.0, d)


@dataclass
class Scan:
    values: np.ndarray
    q: np.ndarray
    solutions: list
    intervals: list


@dataclass
class Report:
    problem: Problem
    best: Optimum
    cov: np.ndarray
    corr: np.ndarray
    null: Optimum | None
    scans: tuple
    grid: np.ndarray
    grid_p: np.ndarray
    grid_bounds: np.ndarray
    trials: list
    counts: np.ndarray | None

    @property
    def cfg(self):
        return self.problem.plan

    @property
    def q0(self):
        return delta(self.null, self.best) if self.null is not None else None

    @property
    def rho(self):
        return float(self.corr[self.problem.indices])


def coordinates(problem, i, best, cov):
    span = problem.plan.span * math.sqrt(cov[i, i])
    center = best.p[i]
    a = max(problem.lo[i], center - span)
    b = min(problem.hi[i], center + span)
    require(a < center < b, "The optimum is at the edge of the scan.")
    n = problem.plan.grid
    split = max(1, min(n - 2, round((n - 1) * (center - a) / (b - a))))
    return np.r_[
        np.linspace(a, center, split + 1), np.linspace(center, b, n - split)[1:]
    ], split


def scan_axis(pb, i, best, cov):
    axis, mid = coordinates(pb, i, best, cov)
    sols = [None] * len(axis)
    sols[mid] = best
    sides = []
    for direction in (-1, 1):
        last = mid
        limits = []
        for idx in range(
            mid + direction, -1 if direction < 0 else len(axis), direction
        ):
            current = pb.solve(sols[last].p, [(i, axis[idx])])
            sols[idx] = current
            q = delta(current, best)
            while len(limits) < 3 and q >= LEVEL1[len(limits)]:
                threshold = LEVEL1[len(limits)]

                def cross(v, seed=sols[last].p, level=threshold):
                    return delta(pb.solve(seed, [(i, v)]), best) - level

                point = brentq(
                    cross,
                    axis[last],
                    axis[idx],
                    xtol=max(np.finfo(float).tiny, 1e-7 * math.sqrt(cov[i, i])),
                )
                limits.append((float(point), "crossing"))
            last = idx
        status = "bound" if axis[last] in (pb.lo[i], pb.hi[i]) else "scan limit"
        while len(limits) < 3:
            limits.append((float(axis[last]), status))
        sides.append(limits)
    return Scan(
        axis,
        np.array([delta(z, best) for z in sols]),
        sols,
        list(zip(*sides, strict=True)),
    )


def map_axes(pb, best, scans, notify):
    x, y = scans
    i, j = pb.indices
    n = pb.plan.grid
    values = np.zeros((n, n))
    params = np.zeros((n, n, len(best.p)))
    bounds = np.empty((n, n), dtype=object)
    for b, v in enumerate(y.values):
        mid = int(np.argmin(abs(x.values - y.solutions[b].p[i])))
        for step in (1, -1):
            last = y.solutions[b]
            for a in range(mid if step == 1 else mid - 1, n if step == 1 else -1, step):
                fixed = ((i, x.values[a]), (j, v))
                try:
                    result = pb.solve(last.p, fixed)
                except (ValueError, FloatingPointError):
                    result = pb.solve(best.p, fixed)
                # A conditional minimum cannot be below either one-dimensional profile.
                if result.score - best.score + 1e-5 < max(x.q[a], y.q[b]):
                    raise ValueError(
                        "An inconsistent profile minimum was found. Review the fit range."
                    )
                values[b, a] = delta(result, best)
                params[b, a] = result.p
                bounds[b, a] = result.boundary
                last = result
        notify(
            0.09 + 0.71 * (b + 1) / n,
            f"Joint profile   ·   {(b + 1) * n:,} / {n * n:,} points",
        )
    return values, params, bounds


def trials(pb, best, notify):
    plan = pb.plan
    generator = np.random.default_rng(plan.seed)
    means = pb.predict(best.p)
    rows = []
    data = []
    i, j = pb.indices
    for trial in range(plan.toys):
        n = generator.poisson(means)
        aux = (
            None
            if pb.aux is None
            else float(generator.normal(best.p[pb.aux], plan.error))
        )
        data.append(n)
        item = {"trial": trial + 1, "events": int(n.sum()), "auxiliary": aux}
        try:
            model = pb.solve(best.p, n=n, aux=aux)
            a = pb.solve(best.p, [(i, best.p[i])], n, aux)
            b = pb.solve(best.p, [(i, best.p[i]), (j, best.p[j])], n, aux)
            if model.score > min(a.score, b.score) + 1e-5:
                model = pb.solve(min(a, b, key=lambda k: k.score).p, n=n, aux=aux)
            if a.score > b.score + 1e-5:
                a = pb.solve(b.p, [(i, best.p[i])], n, aux)
            require(a.score <= b.score + 1e-5, "Inconsistent profile")
            q1 = delta(a, model)
            q2 = delta(b, model)
            item.update(
                status="ok",
                x_hat=float(model.p[i]),
                y_hat=float(model.p[j]),
                q_x=q1,
                q_xy=q2,
                deviance=model.score,
                boundary=" ".join(model.boundary),
            )
        except (
            ValueError,
            OverflowError,
            FloatingPointError,
            np.linalg.LinAlgError,
        ) as exc:
            item.update(status=str(exc))
        rows.append(item)
        if (trial + 1) % max(1, plan.toys // 100) == 0:
            notify(
                0.8 + 0.2 * (trial + 1) / plan.toys,
                f"Pseudoexperiments   ·   {trial + 1:,} / {plan.toys:,}",
            )
    return rows, np.asarray(data) if data else None


def summarize(report):
    rows = [r for r in report.trials if r["status"] == "ok"]
    size = len(rows)
    out = {
        "seed": report.cfg.seed,
        "requested": len(report.trials),
        "valid": size,
        "failed": len(report.trials) - size,
        "boundary": sum(bool(r["boundary"]) for r in rows),
    }
    if not size:
        return out
    for key, j in zip(("x", "y"), report.problem.indices, strict=True):
        samples = np.array([a[key + "_hat"] for a in rows])
        diff = samples - report.best.p[j]
        out[key] = {
            "truth": float(report.best.p[j]),
            "bias": float(diff.mean()),
            "std": float(samples.std(ddof=1)) if size > 1 else None,
            "bias_se": float(diff.std(ddof=1) / np.sqrt(size)) if size > 1 else None,
            "rmse": float(np.sqrt(np.mean(diff**2))),
        }
    for key, levels in (("q_x", LEVEL1), ("q_xy", LEVEL2)):
        vals = np.array([r[key] for r in rows])
        out[key] = []
        for target, threshold in zip(LEVELS, levels, strict=True):
            hits = int((vals <= threshold).sum())
            fraction = hits / size
            # 95% Wilson binomial interval, including all-success and all-failure cases.
            z = 1.959963984540054
            den = 1 + z * z / size
            center = (fraction + z * z / (2 * size)) / den
            half = (
                z
                * math.sqrt((fraction * (1 - fraction) + z * z / (4 * size)) / size)
                / den
            )
            out[key].append(
                {
                    "target": target,
                    "threshold": threshold,
                    "hits": hits,
                    "coverage": fraction,
                    "low": max(0.0, center - half),
                    "high": min(1.0, center + half),
                }
            )
    return out


def analyse(s, plan, notify=lambda *_: None, cancel=lambda: False):
    plan.check(s.fit)
    notify(0.005, "Fitting selected events")
    # Model ranking is independent of this likelihood and not recomputed at each grid point.
    base = fit(s, replace(s.fit, compare=(), band=False))
    pb = Problem(base, plan)
    pb.cancel = cancel
    best = pb.solve(base.parameters)
    require(
        not best.boundary,
        "A free parameter reached its bound. Inspect the fit in Statistics.",
    )
    cov, corr = pb.information(best.p)
    null = pb.null_fit(best)
    if null is not None:
        delta(null, best)
    notify(0.025, "Profiling " + plan.x)
    x = scan_axis(pb, pb.indices[0], best, cov)
    notify(0.06, "Profiling " + plan.y)
    y = scan_axis(pb, pb.indices[1], best, cov)
    grid, params, bounds = map_axes(pb, best, (x, y), notify)
    rows, counts = trials(pb, best, notify)
    notify(1.0, "Complete")
    pb.cancel = lambda: False
    return Report(pb, best, cov, corr, null, (x, y), grid, params, bounds, rows, counts)
