# SPDX-License-Identifier: GPL-3.0-only
"""Binned event yields and independent Y measurements. Weighted least squares and count likelihood."""

import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import least_squares
from scipy.special import chdtrc, chdtri, ndtr

from .figure_spec import number
from .inference import (
    BW_C,
    BW_E,
    LEVELS,
    POISSON,
    RESONANCES,
    VOIGT_C,
    VOIGT_E,
    WLS,
    Limit,
    covariance,
    deviance,
    exponential,
    gradient,
    prepare,
    resonance,
    resonance_names,
    resonance_start,
    solver_axes,
    summary,
    zscore,
)
from .project import require
from .spectrum import Spec, checked, default_spec, measure

EVENTS = "Events"
POINTS = "Measurements"
NONE = "Data only"
GAUSS = "Gaussian"
LORENTZ = "Lorentzian + constant"
EXP = "Exponential"
POLY = "Polynomial"
MODELS = (NONE, GAUSS, LORENTZ, *RESONANCES, EXP, POLY)


def labels(model, degree=1):
    if model in RESONANCES:
        return resonance_names(model)
    return {
        NONE: (),
        GAUSS: ("H", "μ", "σ"),
        LORENTZ: ("H", "μ", "γ", "B"),
        EXP: ("A", "k"),
        POLY: tuple(f"c{i}" for i in range(degree + 1)),
    }[model]


COVERAGE = math.erf(1 / math.sqrt(2))


@dataclass(frozen=True)
class FitSpec:
    x: str
    edges: tuple = ()
    closed: bool = True
    weight: str | None = None
    y: str | None = None
    minus: str | None = None
    plus: str | None = None
    model: str = NONE
    degree: int = 1
    window: tuple | None = None
    pulls: bool = True
    intervals: bool = True
    objective: str = WLS
    limits: tuple = ()
    confidence: float = 0.95
    band: bool = False
    compare: tuple = ()

    @property
    def poisson(self):
        return self.objective == POISSON

    def __post_init__(self):
        object.__setattr__(self, "edges", tuple(self.edges))
        object.__setattr__(
            self,
            "limits",
            tuple(Limit(**a) if isinstance(a, dict) else a for a in self.limits),
        )
        object.__setattr__(self, "compare", tuple(self.compare))
        if self.window is not None:
            object.__setattr__(self, "window", tuple(self.window))

    @property
    def kind(self):
        return POINTS if self.y else EVENTS

    def check(self, s):
        columns = s.src.numeric.columns
        require(
            self.x in columns and self.model in MODELS,
            "Select a numeric field and a supported model.",
        )
        require(
            type(self.degree) is int and 0 <= self.degree <= 4,
            "Use polynomial degree 0–4.",
        )
        require(all(type(k) is bool for k in (self.closed, self.pulls, self.intervals)))
        if self.y is None:
            require(
                self.minus is None
                and self.plus is None
                and all(number(z) for z in self.edges),
                "Invalid histogram settings.",
            )
            checked(self.edges)
            require(
                self.weight is None or self.weight in columns,
                "Select a numeric event weight.",
            )
        else:
            require(
                not self.edges
                and self.weight is None
                and all(k in columns for k in (self.y, self.minus, self.plus)),
                "Select Y and both absolute error columns.",
            )
        if self.window is not None:
            require(
                len(self.window) == 2
                and all(number(v) for v in self.window)
                and self.window[0] < self.window[1],
                "Fit limits must be finite and increasing.",
            )
        require(
            self.objective in (WLS, POISSON)
            and self.confidence in LEVELS
            and type(self.band) is bool,
            "Invalid objective or confidence level.",
        )
        require(
            len(self.limits) <= len(labels(self.model, self.degree))
            and all(isinstance(a, Limit) for a in self.limits),
            "Invalid parameter settings.",
        )
        require(
            len(set(self.compare)) == len(self.compare)
            and all(k in MODELS and k not in (NONE, self.model) for k in self.compare),
            "Select distinct comparison models.",
        )
        if self.model == NONE:
            require(not self.compare and not self.poisson)
        if self.poisson:
            require(
                self.y is None and self.weight is None,
                "Poisson likelihood requires unweighted event counts.",
            )
            require(
                POLY not in (self.model, *self.compare) or self.degree == 0,
                "Poisson polynomials are limited to a nonnegative constant.",
            )
        return self


def from_histogram(s):
    h = s.hist or default_spec(s)
    return FitSpec(h.field, h.edges, h.closed)


@dataclass
class Sample:
    x: np.ndarray
    y: np.ndarray
    minus: np.ndarray
    plus: np.ndarray
    sigma: np.ndarray
    eligible: np.ndarray
    states: np.ndarray
    ids: np.ndarray
    dist: object = None
    sum2: np.ndarray | None = None
    weights: np.ndarray | None = None
    row_states: np.ndarray | None = None


def garwood(n):
    """Two-sided central Poisson intervals at one Gaussian standard deviation."""
    q = (1 - COVERAGE) / 2
    lo = np.zeros(len(n))
    use = n > 0
    lo[use] = chdtri(2 * n[use], 1 - q) / 2
    hi = chdtri(2 * (n + 1), q) / 2
    return n - lo, hi - n


def binned(s, spec):
    h = Spec(spec.x, spec.edges, closed=spec.closed)
    from types import SimpleNamespace

    d = measure(SimpleNamespace(src=s.src, hist=h, ids=s.ids))
    require(d.n > 0, "No events in the selected histogram range.")
    w = np.ones(len(s.ids)) if spec.weight is None else s.src.values(spec.weight)[s.ids]
    k = d.slots
    inside = (k >= 0) & (k < len(d.counts))
    require(
        np.isfinite(w[inside]).all(),
        "A weight in the histogram range is missing or nonfinite. Filter the invalid rows.",
    )
    with np.errstate(all="ignore"):
        squared = w[inside] ** 2
    require(
        np.isfinite(squared).all() and not np.any((squared == 0) & (w[inside] != 0)),
        "Rescale the weights to keep their squares representable.",
    )
    # fsum preserves cancellation between signed Monte Carlo contributions.
    buckets = [[] for _ in d.counts]
    for j, v in zip(k[inside], w[inside], strict=True):
        buckets[j].append(float(v))
    y = np.array([math.fsum(a) for a in buckets])
    sum2 = np.array([math.fsum(v * v for v in a) for a in buckets])
    sigma = np.sqrt(sum2)
    low, high = (
        garwood(d.counts) if spec.weight is None and spec.intervals else (sigma, sigma)
    )
    edges = np.asarray(spec.edges)
    centers = edges[:-1] + np.diff(edges) / 2
    states = np.where(
        d.counts == 0, "empty", np.where(sigma == 0, "zero_variance", "used")
    ).astype(object)
    if spec.window:
        lowx, highx = spec.window
        states[(edges[:-1] < lowx) | (edges[1:] > highx)] = "outside"
    if spec.poisson:
        states[states == "empty"] = "used"
    return Sample(
        centers, y, low, high, sigma, states == "used", states, s.ids, d, sum2, w
    )


def measured(s, spec):
    x, y, minus, plus = (
        s.src.values(k)[s.ids] for k in (spec.x, spec.y, spec.minus, spec.plus)
    )
    valid = np.isfinite(x) & np.isfinite(y) & np.isfinite(minus) & np.isfinite(plus)
    ok = valid & (minus > 0) & (plus > 0)
    require(ok.any(), "No finite measurements with positive absolute errors.")
    flags = np.where(valid, "invalid_error", "nonfinite").astype(object)
    flags[ok] = "used"
    if spec.window:
        flags[ok & ((x < spec.window[0]) | (x > spec.window[1]))] = "outside"
    states = flags[ok]
    return Sample(
        x[ok],
        y[ok],
        minus[ok],
        plus[ok],
        minus[ok],
        states == "used",
        states,
        s.ids[ok],
        row_states=flags,
    )


@dataclass
class Result:
    spec: FitSpec
    data: Sample
    names: tuple = ()
    parameters: np.ndarray | None = None
    covariance: np.ndarray | None = None
    correlation: np.ndarray | None = None
    pred: np.ndarray | None = None
    pull: np.ndarray | None = None
    sigma: np.ndarray | None = None
    chi2: float | None = None
    dof: int = 0
    p: float | None = None
    pivot: float = 0.0
    scale: float = 1.0
    line: tuple | None = None
    free: np.ndarray | None = None
    starts: tuple = ()
    score: float | None = None
    loglike: float | None = None
    aic: float | None = None
    bic: float | None = None
    band_error: np.ndarray | None = None
    components: tuple | None = None
    ranking: tuple = ()

    @property
    def nfree(self):
        return int(self.free.sum())

    @property
    def ci(self):
        delta = zscore(self.spec.confidence) * self.errors
        return self.parameters - delta, self.parameters + delta

    @property
    def statistic(self):
        return "D" if self.spec.poisson else "χ²"

    @property
    def fitted(self):
        return bool(self.names)

    @property
    def errors(self):
        return np.sqrt(np.diag(self.covariance))

    @property
    def used(self):
        return int(self.data.eligible.sum()) if self.fitted else 0

    @property
    def alerts(self):
        d = self.data
        notes = []
        if d.row_states is not None:
            bad = len(d.row_states) - len(d.x)
            if bad:
                notes.append(f"{bad:,} invalid rows excluded")
        if self.fitted and d.dist is not None:
            excluded = int(np.isin(d.states, ["empty", "zero_variance"]).sum())
            if excluded:
                notes.append(f"{excluded} zero-variance bins omitted")
            inside = d.eligible
            effective = (
                self.pred[inside]
                if self.spec.poisson
                else (d.y[inside] / d.sigma[inside]) ** 2
            )
            if np.any(effective < 5):
                notes.append(
                    "Low expected counts · asymptotic p only"
                    if self.spec.poisson
                    else "Low effective counts · interpret χ² with care"
                )
            if self.spec.weight is None and (self.pred[inside] < 0).any():
                notes.append("Negative fitted yields · check model")
        if (
            self.fitted
            and self.spec.model in RESONANCES
            and any(
                v in ("Γ", "σ") and self.free[j] and self.ci[0][j] <= 0
                for j, v in enumerate(self.names)
            )
        ):
            notes.append("Width near zero · local interval only")
        if any(t["status"] != "ok" for t in self.ranking):
            notes.append("Some models unranked")
        if self.fitted and self.p < 0.01:
            notes.append("Poor agreement")
        return notes


def evaluate(model, params, x, pivot, scale, edges=None):
    """Bin integrals of rates over event bins. Measurement mode evaluates at X."""
    if edges is not None:
        left, right = edges
        width = right - left
    if model in RESONANCES:
        signal, bg = resonance(model, params, x, pivot, edges)
        return signal + bg
    if model == POLY:
        u = (x - pivot) / scale
        if edges is None:
            return np.polynomial.polynomial.polyval(u, params)
        # Exact polynomial average through degree four using centred bin moments.
        half = width / (2 * scale)
        terms = (
            np.ones_like(u),
            u,
            u**2 + half**2 / 3,
            u**3 + u * half**2,
            u**4 + 2 * u**2 * half**2 + half**4 / 5,
        )
        return width * sum(a * terms[j] for j, a in enumerate(params))
    if model == EXP:
        return exponential(*params, x, pivot, edges)
    height, center, spread = params[:3]
    if model == GAUSS:
        if edges is None:
            return height * np.exp(-0.5 * ((x - center) / spread) ** 2)
        a, b = (left - center) / spread, (right - center) / spread
        mass = np.where(a >= 0, ndtr(-a) - ndtr(-b), ndtr(b) - ndtr(a))
        return height * spread * math.sqrt(2 * math.pi) * mass
    if model == LORENTZ:
        base = params[3]
        if edges is None:
            return base + height / (1 + ((x - center) / spread) ** 2)
        return width * base + height * spread * np.arctan2(
            width * spread, spread**2 + (left - center) * (right - center)
        )
    raise ValueError("Unknown model.")


def start(model, degree, x, y, err, pivot, scale, edges):
    rates = y if edges is None else y / (edges[1] - edges[0])
    if model == POLY:
        cols = np.eye(degree + 1)
        matrix = np.stack(
            [evaluate(POLY, v, x, pivot, scale, edges) for v in cols], axis=1
        )
        coef, _, rank, _ = np.linalg.lstsq(matrix / err[:, None], y / err, rcond=None)
        require(rank == degree + 1, "The polynomial coefficients are not identifiable.")
        return tuple(f"c{i}" for i in range(degree + 1)), coef, (-np.inf, np.inf)
    peak = rates.max()
    require(
        peak > 0,
        "This model needs a positive peak. Try a polynomial for signed yields.",
    )
    if model in RESONANCES:
        return resonance_start(model, rates, x, pivot, scale)
    if model == EXP:
        use = rates > 0
        require(
            use.sum() >= 2 and np.ptp(x[use]) > 0,
            "Exponential fit needs two distinct positive samples.",
        )
        k, logh = np.polyfit((x[use] - pivot) / scale, np.log(rates[use]), 1)
        amp = np.clip(logh, np.log(peak) - 20, np.log(peak))
        return (
            ("A", "k"),
            [np.exp(amp), np.clip(k, -25, 25) / scale],
            ([0, -50 / scale], [np.inf, 50 / scale]),
        )
    base = max(0, float(np.percentile(rates, 10))) if model == LORENTZ else 0.0
    center = x[np.argmax(rates)]
    width = scale * max(0.04, np.mean(rates >= 0.5 * (peak + base)))
    init = [peak - base, center, width]
    lo = [0, pivot - scale, scale * 1e-5]
    hi = [np.inf, pivot + scale, scale * 8]
    if model == GAUSS:
        return ("H", "μ", "σ"), init, (lo, hi)
    return ("H", "μ", "γ", "B"), [*init, base], ([*lo, 0], [*hi, np.inf])


def fit(s, spec):
    spec.check(s)
    data = binned(s, spec) if spec.y is None else measured(s, spec)
    main = solve(data, spec)
    if not spec.compare:
        return main

    def row(r):
        return {
            "model": r.spec.model,
            "free": r.nfree,
            "n": r.used,
            "score": r.score,
            "dof": r.dof,
            "log_likelihood": r.loglike,
            "AIC": r.aic,
            "BIC": r.bic,
            "p_approx": r.p,
            "status": "ok",
        }

    rows = [row(main)]
    for model in spec.compare:
        # Reuse the same observations, error prescription and domain for every candidate.
        other = replace(spec, model=model, limits=(), compare=())
        try:
            rows.append(row(solve(data, other)))
        except (
            ValueError,
            OverflowError,
            FloatingPointError,
            np.linalg.LinAlgError,
        ) as exc:
            rows.append({"model": model, "status": str(exc)})
    valid = [v for v in rows if v["status"] == "ok"]
    for key in ("AIC", "BIC"):
        best = min(v[key] for v in valid)
        for v in valid:
            v["delta_" + key] = v[key] - best
    main.ranking = tuple(sorted(rows, key=lambda v: v.get("AIC", np.inf)))
    return main


def solve(data, spec):
    res = Result(spec, data)
    if spec.model == NONE:
        data.states[data.eligible] = "data"
        if data.row_states is not None:
            data.row_states[data.row_states == "used"] = "data"
        return res
    mask = data.eligible
    size = len(labels(spec.model, spec.degree)) - sum(int(a.fixed) for a in spec.limits)
    require(
        mask.sum() > size,
        f"Need at least {size + 1} usable bins or measurements in the fit range.",
    )
    x, y = data.x[mask], data.y[mask]
    edges = None
    if spec.y is None:
        arr = np.array(spec.edges)
        low_all, high_all = arr[:-1], arr[1:]
        edges = (low_all[mask], high_all[mask])
        lo, hi = edges[0].min(), edges[1].max()
    else:
        lo, hi = x.min(), x.max()
    require(np.isfinite(hi - lo) and hi > lo, "Select more than one distinct X value.")
    mid, r = float(lo + (hi - lo) * 0.5), float((hi - lo) * 0.5)
    res.pivot, res.scale = mid, r
    minus, plus = data.minus[mask], data.plus[mask]

    def errors(pred):
        if edges is not None:
            return data.sigma[mask]
        return np.where(pred <= y, minus, plus)

    def predict(params):
        return evaluate(spec.model, params, x, mid, r, edges)

    with np.errstate(over="raise", divide="raise", invalid="raise"):
        try:
            guess_error = np.sqrt(np.maximum(y, 1)) if spec.poisson else errors(y)
            if spec.poisson and spec.model == POLY:
                names, p0, bounds = ("c0",), [np.sum(y) / (hi - lo)], (0.0, np.inf)
            else:
                names, p0, bounds = start(
                    spec.model, spec.degree, x, y, guess_error, mid, r, edges
                )
            initial, free, lower, upper = prepare(names, p0, bounds, spec.limits)
            res.free = free
            res.names = names
            res.starts = tuple(
                Limit(
                    name,
                    float(ini),
                    float(a) if math.isfinite(a) else None,
                    float(b) if math.isfinite(b) else None,
                    not bool(active),
                )
                for name, ini, a, b, active in zip(
                    names, initial, lower, upper, free, strict=True
                )
            )

            # Fit and differentiate in the same unit-independent coordinates.
            # Fixed values stay in physical units and are never round-tripped.
            offset, units = solver_axes(names, mid, r, y, edges is not None)
            z0 = (initial - offset) / units
            zlo, zhi = (lower - offset) / units, (upper - offset) / units
            z_bounds = (zlo[free], zhi[free])
            origin, step = offset[free], units[free]

            def expand(xfree):
                full = initial.copy()
                full[free] = origin + step * xfree
                return full

            def residual(xfree):
                pred = predict(expand(xfree))
                if spec.poisson:
                    return deviance(y, pred)
                return (y - pred) / errors(pred)

            answer = least_squares(
                residual,
                z0[free],
                x_scale="jac",
                jac="3-point",
                bounds=z_bounds,
                ftol=1e-12,
                xtol=1e-12,
                gtol=1e-12,
                max_nfev=500,
            )
            require(
                answer.success and np.isfinite(answer.x).all(),
                "Fit did not converge. Review the data, model or interval.",
            )
            require(
                not np.any(answer.active_mask),
                "Fit at a parameter bound. Change the model or limits before using errors.",
            )
            p = expand(answer.x)
            pred = predict(p)
            if spec.poisson:
                require(
                    np.all(pred > 0),
                    "A Poisson mean reached zero. Choose a positive background or a narrower range.",
                )
                sigma = np.sqrt(pred)
            else:
                sigma = errors(pred)

            # Use expected Poisson information or absolute errors frozen at the optimum.
            def scaled(q):
                return (predict(expand(q)) - pred) / sigma

            jac = least_squares(
                scaled,
                answer.x,
                bounds=z_bounds,
                jac="3-point",
                max_nfev=1,
            ).jac
            # Report errors, correlations and exported covariance in physical units.
            cov, corr = covariance(jac / step, free)
            pulls = residual(answer.x)
            score = float(pulls @ pulls)
            require(math.isfinite(score), "Fit statistic exceeds numerical range.")
            if edges is None:
                xx = np.linspace(lo, hi, 501)
                line_x = xx
                line_bins = None
            else:
                in_view = (low_all >= lo) & (high_all <= hi)
                xx = arr[np.flatnonzero(in_view)[0] : np.flatnonzero(in_view)[-1] + 2]
                line_x = data.x[in_view]
                line_bins = (low_all[in_view], high_all[in_view])

            def line_y(v):
                return evaluate(spec.model, v, line_x, mid, r, line_bins)

            res.line = xx, line_y(p)
            if spec.model in RESONANCES:
                res.components = resonance(spec.model, p, line_x, mid, line_bins)
            if spec.band:
                z = z0.copy()
                z[free] = answer.x
                g = gradient(z, free, zlo, zhi, lambda v: line_y(expand(v[free]))) / step
                variance = np.einsum("ij,jk,ik->i", g, cov[np.ix_(free, free)], g)
                res.band_error = zscore(spec.confidence) * np.sqrt(
                    np.maximum(variance, 0.0)
                )
                require(np.isfinite(res.band_error).all(), "Invalid covariance band.")
        except (FloatingPointError, OverflowError, np.linalg.LinAlgError) as exc:
            raise ValueError(
                "Unstable fit. Rescale inputs or change the model or limits."
            ) from exc
    res.parameters = p
    res.covariance = cov
    res.correlation = corr
    res.score = score
    res.chi2 = None if spec.poisson else score
    res.dof = len(x) - res.nfree
    res.p = float(chdtrc(res.dof, score))
    res.pred, res.sigma, res.pull = (np.full(len(data.x), np.nan) for _ in range(3))
    res.pred[mask], res.sigma[mask], res.pull[mask] = pred, sigma, pulls
    if edges is not None:
        res.pred[in_view] = res.line[1]
    summary(res, y, minus, plus)
    return res


def example(name="peak"):
    from .data import EXAMPLES, Study, load
    from .spectrum import dimuon, uniform

    if name in ("resonance", "peak", "gaussian"):
        s = dimuon("mass")
        s.fit = FitSpec(
            "mass_GeV",
            uniform(84, 98, 56),
            False,
            model=LORENTZ if name == "peak" else GAUSS,
            window=(86.0, 96.0),
        )
        if name == "resonance":
            s.fit = replace(
                s.fit,
                model=VOIGT_E,
                objective=POISSON,
                band=True,
                compare=(GAUSS, BW_C, VOIGT_C, BW_E),
            )
    elif name == "control":
        s = Study(load(EXAMPLES / "resonance_control.csv"))
        s.fit = FitSpec(
            "mass_GeV",
            uniform(75, 105, 100),
            False,
            model=VOIGT_E,
            objective=POISSON,
            band=True,
            limits=(Limit("σ", 0.8, fixed=True),),
            compare=(BW_E, VOIGT_C),
        )
    elif name == "sparse":
        s = Study(load(EXAMPLES / "sparse_counts.csv"))
        s.fit = FitSpec(
            "energy_GeV",
            uniform(0, 10, 50),
            False,
            model=EXP,
            degree=0,
            objective=POISSON,
            band=True,
            compare=(POLY,),
        )
    elif name == "weighted":
        s = Study(load(EXAMPLES / "weighted_events.csv"))
        s.fit = FitSpec("energy_GeV", uniform(0, 12, 24), weight="weight", model=EXP)
    elif name == "calibration":
        s = Study(load(EXAMPLES / "calibration.csv"))
        s.fit = FitSpec(
            "reference_GeV",
            y="response_GeV",
            minus="err_down",
            plus="err_up",
            model=POLY,
            degree=2,
        )
    else:
        raise ValueError("Unknown example.")
    s.page = 11
    return s


def probability(p):
    if p is None:
        return "—"
    if p < 1e-300:
        return "< 1e−300"
    return f"{p:.4g}"
