# SPDX-License-Identifier: GPL-3.0-only
"""Positive binned mixtures. Profile the total analytically and fit fractions on a simplex."""

import numpy as np
from scipy.optimize import minimize

from .project import require


def root(n, d, low, high):
    """Solve sum n*d/(1+x*d) = 0 with a bracketed Newton step."""
    x = np.zeros(len(n))
    lo = np.full(len(n), float(low))
    hi = np.full(len(n), float(high))
    for _ in range(42):
        w = d / np.maximum(1 + x[:, None] * d, 1e-200)
        g = (n * w).sum(axis=1)
        h = (n * w**2).sum(axis=1)
        left = g > 1e-10
        right = g < -1e-10
        lo = np.where(left, x, lo)
        hi = np.where(right, x, hi)
        nxt = x + g / np.maximum(h, 1e-20)
        nxt = np.where(nxt < lo, np.where(lo == low, low, (lo + hi) / 2), nxt)
        nxt = np.where(
            nxt > hi, np.where((hi == high) & (high == 1.0), high, (lo + hi) / 2), nxt
        )
        nxt = np.where(left | right, nxt, x)
        if np.max(abs(nxt - x)) < 2e-11:
            return nxt
        x = nxt
    require(
        np.max(np.minimum(hi - lo, abs(g) / np.maximum(h, 1e-20))) < 1e-7,
        "Unresolved fraction. Review the mass range.",
    )
    return x


def joint(n, d, r, u):
    """Interior Newton steps. Check both shape boundaries and fall back to the primal fit."""
    size = len(n)
    s = np.zeros(size)
    v = u.copy()
    done = np.zeros(size, bool)
    # Here d=S/B-1 and B(v)=B*(1+v*r) at zero signal.
    for _ in range(14):
        den = 1 + s[:, None] * d + v[:, None] * r
        w = n / den
        a = (w * d).sum(axis=1)
        b = w @ r
        info = w / den
        aa = (info * d * d).sum(axis=1)
        bb = info @ (r * r)
        ab = (info * d) @ r
        det = aa * bb - ab * ab
        inv = 1 / np.maximum(det, 1e-18)
        ds = (bb * a - ab * b) * inv
        dv = (aa * b - ab * a) * inv
        done |= (abs(a) + abs(b) < 1e-7) & (abs(v) + s <= 1) & (s >= 0)
        if done.all():
            break
        scale = np.ones(size)
        delta = ds[:, None] * d + dv[:, None] * r
        scale = np.minimum(scale, 0.9 / np.maximum(0.9, (-delta / den).max(axis=1)))
        step = np.where(done | (det <= 1e-14), 0.0, scale)
        ns = s + step * ds
        nv = v + step * dv
        keep = (ns >= 0) & (ns <= 1) & (abs(nv) <= 1.5)
        s = np.where(keep, ns, s)
        v = np.where(keep, nv, v)
    for sign in (1.0, -1.0):
        ix = np.flatnonzero(~done)
        if not len(ix):
            break
        base = 1 + sign * r
        e = (d[ix] - sign * r) / base
        x = root(n[ix], e, 0, 1.0 - 1.0e-12)
        w = n[ix] / np.maximum(base + x[:, None] * (d[ix] - sign * r), 1.0e-14)
        ok = sign * (w @ r) >= -1.0e-7
        s[ix[ok]] = x[ok]
        v[ix[ok]] = sign * (1 - x[ok])
        done[ix[ok]] = True
    for i in np.flatnonzero(~done):

        def objective(y, i=i):
            den = np.maximum(1 + y[0] * d[i] + y[1] * r, 1e-14)
            w = n[i] / den
            return -(n[i] @ np.log(den)), -np.array([w @ d[i], w @ r])

        res = minimize(
            objective,
            [0.0, u[i]],
            jac=True,
            method="SLSQP",
            bounds=[(0, 1.0 - 1e-12), (-1, 1)],
            constraints={
                "type": "ineq",
                "fun": lambda y: 1 - y[0] + np.array([-1.0, 1.0]) * y[1],
            },
            options={"ftol": 1.0e-11, "maxiter": 120},
        )
        require(res.success, "Joint shape fit did not converge.")
        s[i], v[i] = res.x
    return s, v


def fit(n, b, r, templates):
    """Return the full q0 surface, signal fractions, tilt coefficients and null tilts."""
    n = np.atleast_2d(n).astype(float, copy=False)
    ds = templates / b - 1
    shape = bool(np.any(r))
    u = root(n, r, -1, 1) if shape else np.zeros(len(n))
    base = 1 + u[:, None] * r
    w = n / base
    active = w @ ds.T - (u * (w @ r))[:, None] > 1e-8
    q = np.zeros(active.shape)
    s = np.zeros_like(q)
    v = np.broadcast_to(u[:, None], q.shape).copy()
    ii, jj = np.nonzero(active)
    for i in range(0, len(ii), 2048):
        ix = ii[i : i + 2048]
        j = jj[i : i + 2048]
        data = n[ix]
        d = ds[j]
        if shape:
            x, t = joint(data, d, r, u[ix])
        else:
            x = root(data, d, 0, 1.0 - 1e-12)
            t = np.zeros_like(x)
        ratio = (1 + x[:, None] * d + t[:, None] * r) / base[ix]
        require((ratio > 0).all(), "Invalid mixture solution.")
        score = 2 * (data * np.log(ratio)).sum(axis=1)
        require(score.min() > -1e-5, "Fit failed to improve the null model.")
        q[ix, j] = np.maximum(0, score)
        s[ix, j] = x
        v[ix, j] = t
    return q, s, v, u
