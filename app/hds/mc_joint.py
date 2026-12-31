# SPDX-License-Identifier: GPL-3.0-only
"""Independent full-model pseudoexperiments with a constrained dual alternative."""

import numpy as np
from scipy.optimize import minimize
from scipy.special import xlogy

from .mc_stats import divide
from .mc_toys import summarize
from .project import require


def statistic(s, C, w, n, k, az):
    # F is negative half-deviance after dualizing the data and auxiliary Poissons.
    # A common free nonnegative signal restricts the dual to u.s >= 0.
    L = -1 / np.max(w, axis=1)
    U = np.ones(len(s))

    def fun(x):
        d = 1 + w * x[:, None]
        t = 1 - x
        val = -np.sum(xlogy(n, t)) - np.sum(xlogy(k, d)) + x @ (az + C @ x / 2)
        g = n / t - (k * w / d).sum(axis=1) + az + C @ x
        return val, g

    lo = L + 1.0e-10
    hi = U - 1.0e-10
    norm = s / np.linalg.norm(s)

    def fit(free):
        cons = (
            {"type": "ineq", "fun": lambda x: norm @ x, "jac": lambda x: norm}
            if free
            else ()
        )
        opt = minimize(
            fun,
            np.zeros(len(n)),
            jac=True,
            method="SLSQP",
            bounds=list(zip(lo, hi)),
            constraints=cons,
            options={"ftol": 1.0e-10, "maxiter": 250},
        )
        x = opt.x
        f, g = fun(x)
        if free and norm @ x < 1.0e-5:
            inside = (x > lo + 1.0e-6) & (x < hi - 1.0e-6)
            den = float(norm[inside] @ norm[inside])
            lam = (g[inside] @ norm[inside]) / den if den > 0 else 0.0
            g = g - max(0, lam) * norm
        err = max(abs(x - np.clip(x - g, lo, hi)))
        require(
            np.isfinite(f) and err < 0.003 and (not free or norm @ x >= -2.0e-7),
            "Joint fit failed stationarity. Try merging low-precision bins.",
        )
        return f, x, err

    f0, u, err = fit(False)
    if norm @ u >= 0:
        return 0.0, err
    f1, _v, e = fit(True)
    require(f1 >= f0 - 1.0e-6, "Joint fit did not resolve the likelihood ratio.")
    return np.sqrt(max(0, 2 * (f1 - f0))), max(err, e)


def run(d, step=lambda current: None):
    require(
        not d.signed and np.any(d.s > 0),
        "Full toys need positive-weight backgrounds and a nonempty signal.",
    )
    require(
        100 <= d.c.toys <= 5000 and d.count <= 16,
        "Full toys support 100–5,000 trials per hypothesis and up to 16 bins.",
    )
    a = d.a
    c = a @ a.T
    w = divide(d.vv, d.yy) / d.c.factor
    m = divide(d.yy, w)
    require(
        np.max(m) < 1e9 and np.max(d.b + d.s) < 1e9,
        "Reduce the MC scale for numerical toy studies.",
    )
    z, _ = statistic(d.s, c, w, d.s + d.b, m, np.zeros_like(d.b))
    require(abs(z - d.p.z) < 1e-5, "Asimov cross-check failed.")
    rng = np.random.Generator(np.random.PCG64(d.c.seed))
    result = []
    for mu in (0, 1):
        values = []
        for i in range(d.c.toys):
            step(i + mu * d.c.toys)
            v, _ = statistic(
                d.s,
                c,
                w,
                rng.poisson(d.b + mu * d.s),
                rng.poisson(m),
                a @ rng.normal(size=a.shape[1]),
            )
            values.append(v)
        result.append(np.array(values))
    return summarize(z, *result)
