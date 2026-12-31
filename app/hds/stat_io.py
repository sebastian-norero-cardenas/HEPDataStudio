# SPDX-License-Identifier: GPL-3.0-only
"""Statistics recipes are portable. Results are recomputed from the original rows."""

import csv
import hashlib
import json
import math
from collections import Counter
from dataclasses import asdict, replace

from .inference import RESONANCES, VOIGT
from .project import MAX_BYTES, read_source, record, require, write_payload
from .quantities import (
    CONSTANTS, LEGACY_TEMPLATES, LegacyWidth, WidthPreset, formulas, records, resolved, unpack,
)
from .statistics import COVERAGE, EXP, GAUSS, LORENTZ, POLY, FitSpec, fit, labels
from .studio_io import encoded, finite

VERSION = "hds.statistics/2"
FUNCTIONS = {
    GAUSS: "H exp(-0.5 ((x-mu)/sigma)^2)",
    LORENTZ: "H / (1 + ((x-mu)/gamma)^2) + B, gamma is the half width",
    POLY: "sum_j c_j ((x-pivot)/scale)^j",
    EXP: "A exp(k (x-pivot))",
}


for key in RESONANCES:
    profile = (
        "Voigt(x-mu, sigma, Gamma/2)"
        if key.startswith(VOIGT)
        else "Breit-Wigner(x-mu, Gamma/2)"
    )
    extra = (
        " + B"
        if key.endswith("constant")
        else " + B exp(k (x-pivot))"
        if key.endswith("exponential")
        else ""
    )
    FUNCTIONS[key] = "S " + profile + extra


def audit(result):
    a = result.data
    counts = Counter(a.states)
    return {
        "points": len(a.x),
        "selected_rows": len(a.ids) if a.dist is not None else len(a.row_states),
        "usable_in_fit": result.used,
        "status_counts": dict(counts),
        "in_range": a.dist.n if a.dist is not None else len(a.ids),
    }


class QuantityError(ValueError):
    """Identify the row so the editor can take the user directly to the problem."""

    def __init__(self, index, item, reason):
        self.index = index
        self.item = item
        self.reason = str(reason)
        super().__init__(
            f"Check derived quantity '{item.name}'. {reason} "
            "In Statistics, open Derived quantities and edit or remove this row."
        )


def validate_quantities(s, r):
    """Keep a failing formula editable, but never publish or commit it as a result."""
    require(11 not in s.pending_edits, "Run or reset the pending fit in Statistics first.")
    for i, (item, result, issue) in enumerate(records(s, r)):
        if result is None:
            raise QuantityError(i, item, issue)


def recipe_format(items):
    # A new manual expression may share every character with the old preset.
    # Only UX-16 projects infer intent from its spelling. UX-17 records it.
    if not items:
        return VERSION
    if any(isinstance(t, WidthPreset) or t in LEGACY_TEMPLATES for t in items):
        return "hds.statistics/4"
    return "hds.statistics/3"


def definition(s, r):
    validate_quantities(s, r)
    items = formulas(s, r)
    if recipe_format(items) == "hds.statistics/4":
        items = tuple(resolved(t, s, r) if isinstance(t, LegacyWidth) else t for t in items)
    recipe = _recipe(s, r, items)
    if items:
        # Reject duplicate names, unsupported fields and stale preset metadata.
        unpack(recipe["derived"], r, s, legacy=recipe["format"] == "hds.statistics/3")
    return recipe


def _recipe(s, r, items):
    return {
        "format": recipe_format(items),
        **({"derived": [asdict(t) for t in items]} if items else {}),
        "source": record(s),
        "spec": asdict(r.spec),
        "audit": audit(r),
    }


def save_statistics(s, path):
    r = fit(s, s.fit)
    src = s.src
    raw = encoded(definition(s, r))
    require(
        hashlib.sha256(src.original).hexdigest() == src.digest, "Source bytes changed."
    )
    require(
        len(raw) <= 4 * 1024**2 and len(raw) + len(src.original) <= MAX_BYTES,
        "Study exceeds portable size limits.",
    )
    write_payload(
        path, {"comparison.json": raw, f"data/{src.digest}.csv": src.original},
        verify_project=True,
    )


def reopen(z, d, *, review_polynomial=None):
    s = read_source(z, d["source"], {})
    require(set(z.namelist()) == {"comparison.json", f"data/{s.src.digest}.csv"})
    if d["format"] == "hds.statistics/1":
        legacy = {
            "x",
            "edges",
            "closed",
            "weight",
            "y",
            "minus",
            "plus",
            "model",
            "degree",
            "window",
            "pulls",
            "intervals",
        }
        require(set(d["spec"]) == legacy, "Unexpected HDS-12 recipe.")
        d = {
            **d,
            "format": VERSION,
            "spec": {**json.loads(encoded(asdict(FitSpec("x")))), **d["spec"]},
        }
    s.fit = FitSpec(**d["spec"])
    s.page = 11
    r = fit(s, s.fit)
    problem = None
    items = ()
    if d["format"] in ("hds.statistics/3", "hds.statistics/4"):
        try:
            items = unpack(d.get("derived"), r, s, legacy=d["format"] == "hds.statistics/3")
        except ValueError as exc:
            # UX-16 allowed saving after a degree reduction. Only accept formulas
            # valid in the original coefficient domain. Do not run a different fit.
            if (review_polynomial is None or d["format"] != "hds.statistics/3"
                    or s.fit.model != POLY or s.fit.degree >= 4):
                raise
            items = unpack(d.get("derived"), replace(r, names=labels(POLY, 4)), s)
            problem = str(exc)
        s.fit_quantities[s.fit.model] = items
        s.fit_tab = "derived"
    # Validate source, settings, fit, row counts and the entire schema before
    # offering recovery. Never infer missing coefficients or relax archive checks.
    require(
        json.loads(encoded(_recipe(s, r, items))) == d,
        "Recomputed Statistics counts or recipe differ.",
    )
    if problem is not None and not review_polynomial(problem):
        return None
    return [s], None


def description(r):
    a = r.data
    spec = r.spec
    meta = {
        "version": VERSION,
        "analysis": spec.kind,
        "settings": asdict(spec),
        "audit": audit(r),
        "warnings": r.alerts,
        "convention": "CSV row numbers and bin indices are one-based. Fit inputs keep their original units. Width presets convert energy units in the derived expression only.",
    }
    if a.dist is not None:
        meta.update(
            histogram={
                **a.dist.stats,
                "moments": "Unweighted X values inside the histogram range",
                "sum_w": math.fsum(a.y),
                "sum_w2": math.fsum(a.sum2),
                "negative_weights": int(
                    (
                        (a.weights < 0)
                        & (a.dist.slots >= 0)
                        & (a.dist.slots < len(a.y))
                    ).sum()
                ),
                "errors": "Central Poisson interval"
                if spec.intervals and spec.weight is None
                else "sqrt(sum_w2)",
                "central_coverage": COVERAGE
                if spec.intervals and spec.weight is None
                else None,
            }
        )
    else:
        meta.update(rejected_rows=int(len(a.row_states) - len(a.ids)))
    if r.fitted:
        meta.update(
            model=FUNCTIONS[spec.model],
            parameter_units="H, A, B and c_j are rates per X unit for Events, or Y values for Measurements. Centre and widths use X units. k uses reciprocal X units.",
            fit_domain=[r.pivot - r.scale, r.pivot + r.scale],
            solver="scipy.optimize.least_squares, TRF, 3-point numerical Jacobian, jacobian column scaling, ftol=xtol=gtol=1e-12, max_nfev=500",
            bounds="Peak and baseline nonnegative, centre within fitted support, widths from 1e-5 to 8 times scale. Exponential amplitude nonnegative, abs(k * scale) <= 50. Polynomial coefficients free.",
            evaluation="Analytic integral over the complete bin, no width division"
            if a.dist is not None
            else "Value at X",
            objective="Sum of squared pulls. Each pull is (observed - predicted) / fit_sigma.",
            fit_sigma="sqrt(sum_w2), excluding zero variance"
            if a.dist is not None
            else "Absolute Y error on the side of the prediction. At equality use the lower error.",
            method="Weighted least squares. Independent observations, absolute errors. Local covariance from the unscaled inverse information, with the final errors held fixed.",
            interpretation="Approximate chi-square upper-tail probability. Estimated variances, asymmetry, nonlinear response and low effective counts affect calibration. Descriptive fit only.",
            chi2=r.chi2,
            dof=r.dof,
            reduced_chi2=r.chi2 / r.dof if not spec.poisson else None,
            p_value=r.p,
            p_underflow=r.p == 0,
            pivot=r.pivot,
            scale=r.scale,
            names=r.names,
            parameters=r.parameters.tolist(),
            errors=r.errors.tolist(),
            covariance=r.covariance.tolist(),
            correlation=[
                [float(v) if math.isfinite(v) else None for v in row]
                for row in r.correlation
            ],
        )
        meta.update(
            statistic=r.statistic,
            statistic_value=r.score,
            free_parameters=r.nfree,
            bounds=[asdict(a) for a in r.starts],
            log_likelihood=r.loglike,
            AIC=r.aic,
            BIC=r.bic,
            comparison=r.ranking,
            information_criteria="Same observations and objective. BIC n is the number of fitted independent bins or measurements. Only free parameters count. Alternative models use automatic starts and bounds.",
            confidence_level=spec.confidence,
            confidence_intervals=[
                [float(a), float(b)] if free else None
                for a, b, free in zip(*r.ci, r.free, strict=True)
            ],
            interval_method="Local two-sided normal intervals, untruncated. Optional pointwise delta-method band for the fitted mean, not a prediction interval. Fixed errors are zero and their correlations undefined.",
        )
        if spec.model in RESONANCES:
            meta.update(
                parameter_units="S is signal area over the full real axis. Centre mu, intrinsic full width Gamma and Gaussian sigma use X units. B is background at the pivot in rate or Y units. k is reciprocal X.",
                profile="Nonrelativistic Breit-Wigner. Voigt convolves the unit-area shape with a Gaussian.",
            )
            if a.dist is not None:
                if spec.model.startswith(VOIGT):
                    meta["evaluation"] = (
                        "Bin integrals. Voigt uses 24-point Gauss-Legendre with geometric subdivision. Background integrated analytically."
                    )
                meta["window_yields"] = {
                    "signal": math.fsum(r.components[0]),
                    "background": math.fsum(r.components[1]),
                }
        if spec.poisson:
            meta.update(
                method="Independent Poisson counts. Maximum likelihood by minimizing deviance. Local expected Fisher covariance.",
                objective="D = 2 sum(mu - n + n log(n / mu)). For n=0 the contribution is 2 mu. Signed deviance residual is sign(n - mu) times the square root of each contribution.",
                fit_sigma="sqrt(mu) is the count standard deviation, not the denominator of the deviance residual.",
                deviance=r.score,
                interpretation="Approximate upper-tail probability using the asymptotic chi-square reference. Sparse bins and weak identification can invalidate the approximation.",
            )
        else:
            meta["likelihood_convention"] = (
                "Gaussian for symmetric errors, split normal for asymmetric errors. Estimated event variances give conditional, approximate model comparisons."
            )
    return meta


def data_header(r):
    return (
        ["bin", "left", "right", "entries", "sum_w2"]
        if r.data.dist is not None
        else ["source_row"]
    ) + [
        "x",
        "observed",
        "error_minus",
        "error_plus",
        "predicted",
        "fit_sigma",
        "deviance_residual" if r.spec.poisson else "pull",
        "status",
    ]


def row_at(r, i):
    a = r.data
    prefix = (
        [i + 1, *r.spec.edges[i : i + 2], a.dist.counts[i], a.sum2[i]]
        if a.dist is not None
        else [a.ids[i] + 1]
    )
    return [
        *prefix,
        a.x[i],
        a.y[i],
        a.minus[i],
        a.plus[i],
        *[finite(b[i]) if b is not None else "" for b in (r.pred, r.sigma, r.pull)],
        a.states[i],
    ]


def save_tables(c, folder):
    r = c.statistics
    validate_quantities(c.source, r)
    a = r.data
    meta = description(r)
    meta["source"] = record(c.source)
    if formulas(c.source, r):
        rows = list(records(c.source, r))
        data = [
            {
                **asdict(item),
                **(asdict(result) if result else {}),
                "confidence": r.spec.confidence,
                "warning": issue,
            }
            for item, result, issue in rows
        ]
        meta.update(
            version=recipe_format([row for row, _, _ in rows]),
            derived=data,
            constants=CONSTANTS,
            propagation="First-order full covariance. Constant / parameter uses inverted local limits when finite. Lifetime and proper decay length presets use the input energy unit. Custom units are labels.",
        )
        with (folder / "derived.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=(
                    "name",
                    "expression",
                    "unit",
                    "value",
                    "error",
                    "confidence",
                    "lower",
                    "upper",
                    "method",
                    "warning",
                    *(("preset", "input_unit", "input_column") if meta["version"] == "hds.statistics/4" else ()),
                ),
            )
            writer.writeheader()
            for row in data:
                # Quote formula-like user text when opened in spreadsheets.
                writer.writerow(
                    {
                        k: "'" + v
                        if isinstance(v, str)
                        and v.lstrip().startswith(("=", "+", "-", "@"))
                        else v
                        for k, v in row.items()
                    }
                )
    (folder / "statistics.json").write_bytes(encoded(meta))
    with (folder / ("bins.csv" if a.dist is not None else "measurements.csv")).open(
        "w", encoding="utf8", newline=""
    ) as f:
        writer = csv.writer(f)
        writer.writerow(data_header(r))
        writer.writerows(row_at(r, i) for i in range(len(a.x)))
    with (folder / "rows.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        if a.dist is not None:
            writer.writerow(["source_row", "weight", "bin", "status"])
            for i, j, w in zip(a.ids, a.dist.slots, a.weights, strict=True):
                writer.writerow(
                    [
                        i + 1,
                        finite(w),
                        j + 1 if 0 <= j < len(a.y) else "",
                        a.dist.classification(j),
                    ]
                )
        else:
            writer.writerow(["source_row", "status"])
            writer.writerows(
                (i + 1, status)
                for i, status in zip(c.source.ids, a.row_states, strict=True)
            )
    if r.fitted:
        with (folder / "parameters.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "parameter",
                    "estimate",
                    "standard_error",
                    "fixed",
                    "initial",
                    "lower_bound",
                    "upper_bound",
                    "confidence",
                    "ci_lower",
                    "ci_upper",
                ]
            )
            for j, t in enumerate(r.starts):
                writer.writerow(
                    [
                        t.name,
                        r.parameters[j],
                        r.errors[j],
                        t.fixed,
                        t.initial,
                        t.low,
                        t.high,
                        r.spec.confidence,
                        *([q[j] for q in r.ci] if not t.fixed else ["", ""]),
                    ]
                )
        if r.ranking:
            with (folder / "model_comparison.csv").open(
                "w", encoding="utf8", newline=""
            ) as f:
                tab = csv.DictWriter(
                    f,
                    fieldnames=[
                        "model",
                        "free",
                        "n",
                        "score",
                        "dof",
                        "log_likelihood",
                        "AIC",
                        "delta_AIC",
                        "BIC",
                        "delta_BIC",
                        "p_approx",
                        "status",
                    ],
                )
                tab.writeheader()
                tab.writerows(r.ranking)
        if r.components is not None or r.band_error is not None:
            with (folder / "fit_curve.csv").open("w", encoding="utf8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "x",
                        "left",
                        "right",
                        "mean",
                        "signal",
                        "background",
                        "ci_lower",
                        "ci_upper",
                    ]
                )
                xx, yy = r.line
                for j, y in enumerate(yy):
                    pos = (
                        [xx[j], "", ""]
                        if a.dist is None
                        else [xx[j] + (xx[j + 1] - xx[j]) / 2, xx[j], xx[j + 1]]
                    )
                    components = (
                        [q[j] for q in r.components]
                        if r.components is not None
                        else ["", ""]
                    )
                    ci = (
                        [y - r.band_error[j], y + r.band_error[j]]
                        if r.band_error is not None
                        else ["", ""]
                    )
                    writer.writerow([*pos, y, *components, *ci])
        for k in ("covariance", "correlation"):
            with (folder / f"{k}.csv").open("w", encoding="utf8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["parameter", *r.names])
                writer.writerows(
                    [name, *(finite(value) for value in row)]
                    for name, row in zip(r.names, getattr(r, k), strict=True)
                )
    return meta["audit"]
