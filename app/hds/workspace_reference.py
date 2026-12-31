# SPDX-License-Identifier: GPL-3.0-only
"""Evaluate the actual exported document with the external pyhf runtime."""

import numpy as np

from .project import require


def compare(d, step):
    import pyhf
    from pyhf.exceptions import FailedMinimization

    e = d.e
    step(25, 40)
    try:
        w = pyhf.Workspace(d.spec)
        model = w.model()
        data = w.data(model)
        idx = []
        for k in model.config.par_order:
            s = model.config.par_slice(k)
            idx.extend(range(e.pos[k], e.pos[k] + s.stop - s.start))
        require(
            np.allclose(model.config.suggested_init(), e.init[idx]),
            "Mismatched initial parameters.",
        )
        require(np.allclose(data[: e.n], e.y[: e.n]), "Channel ordering mismatch.")

        def dev(p):
            return float(np.asarray(pyhf.infer.mle.twice_nll(p, data, model)).item())

        start = dev(e.init[idx])
        p = e.init.copy()
        for i in e.active:
            if e.types[i] in ("normsys", "histosys"):
                p[i] = 0.37

        def delta(t):
            a = e.eval(t)[0][: e.n]
            b = np.asarray(model.expected_actualdata(t[idx]))
            return float(np.max(abs(a - b) / np.maximum(1, abs(a))))

        drift = max(delta(t) for t in (p, e.init, d.best))
        errors = [
            abs(dev(t[idx]) - dev(d.best[idx]) - q)
            for q, t in d.profile_points.values()
        ]
        dl = float(max(errors))
        require(
            drift < 2.0e-7 and dl < 0.0002,
            "The exported likelihood differs from the native model.",
        )
    except (ValueError, TypeError, IndexError, KeyError, AssertionError) as ex:
        raise ValueError(
            "Cannot validate this workspace with pyhf. " + str(ex)[:160]
        ) from ex
    result = {
        "version": str(pyhf.__version__),
        "mean_error": drift,
        "delta_error": dl,
        "mu": None,
        "mu_error": None,
        "minimum_gap": None,
        "refits": [],
        "status": "unresolved",
        "initial_nll2": start,
    }
    try:
        step(26, 40)
        p = pyhf.infer.mle.fit(data, model, tolerance=1e-9, maxiter=2500)
        result["mu"] = float(p[model.config.poi_index])
        result["mu_error"] = abs(result["mu"] - d.mu)
        result["minimum_gap"] = abs(dev(p) - dev(d.best[idx]))
        for i, x in enumerate((d.low, d.high)):
            step(30 + 4 * i, 40)
            t = pyhf.infer.mle.fixed_poi_fit(
                float(x), data, model, tolerance=1.0e-9, maxiter=2500
            )
            result["refits"].append(
                [float(x), float(d.profile_points[x][0]), dev(t) - dev(p)]
            )
        diff = max(abs(a - b) for _, a, b in result["refits"])
        if (
            result["mu_error"] <= 5e-4
            and result["minimum_gap"] <= 2e-4
            and diff <= 2e-4
        ):
            result["status"] = "matched"
    except (FailedMinimization, ArithmeticError):
        pass
    return result
