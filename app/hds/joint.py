# SPDX-License-Identifier: GPL-3.0-only
"""Poisson SR + CR fit with an independent validation sample.

An internal signal strength absorbs signal efficiency in the unconstrained
fit. At fixed physical strength the efficiency is profiled instead. The
validation innovation is independent of fitted coordinates by construction.
"""

import csv
import io
import math
from dataclasses import asdict, dataclass

import numpy as np
from scipy.optimize import brentq, least_squares
from scipy.stats import chi2

from .project import require

REGIONS = ("Signal", "Control", "Validation")
LABELS = ("Strength", "Bkg scale", "Tilt", "SR transfer", "VR transfer", "Efficiency")
DEMOS = (
    "Signal injection",
    "Expected counts",
    "Background only",
    "VR mismatch",
    "SR mismatch",
    "Control leakage",
)
HEADER = [
    "low_GeV",
    "high_GeV",
    "n_sr",
    "n_cr",
    "n_vr",
    "b_cr",
    "tf_sr",
    "tf_vr",
    "s_sr",
    "s_cr",
    "s_vr",
]


@dataclass(frozen=True)
class Config:
    sr: float = 1.0
    vr: float = 1.0
    sr_error: float = 0.06
    vr_error: float = 0.05
    rho: float = 0.55
    tilt: float = 0.12
    eff: float = 0.045
    inject: float = 1.4
    trials: int = 32
    seed: int = 45031

    def check(self):
        for k, v in asdict(self).items():
            a, b = {
                "seed": (0, 2**32 - 1),
                "trials": (0, 500),
                "inject": (0, 8),
                "rho": (-0.99, 0.99),
                "sr": (0.05, 10),
                "vr": (0.05, 10),
            }.get(k, (0, 0.75))
            require(
                type(v) in ((int,) if k in ("seed", "trials") else (int, float))
                and a <= v <= b,
                f"{k} must be between {a} and {b}.",
            )


class Sample:
    def __init__(self, rows, demo=None):
        arr = np.asarray(rows, dtype=float)
        require(
            arr.ndim == 2
            and arr.shape[1] == 11
            and 4 <= len(arr) <= 150
            and np.isfinite(arr).all(),
            "Expected 4–150 finite rows of 11 columns.",
        )
        lo, hi = arr[:, :2].T
        require(
            np.all(lo < hi)
            and (hi[:-1] == lo[1:]).all()
            and np.max(abs(arr[:, :2])) < 1.0e8
            and hi[-1] - lo[0] > 1.0e-7,
            "Bins must be contiguous and increasing.",
        )
        y = arr[:, 2:5].T
        require(
            y.min() >= 0
            and y.max() <= 1e8
            and y[1].sum() > 0
            and (demo == 1 or (y == np.floor(y)).all()),
            "Use integer counts and a nonempty control.",
        )
        require(
            np.all((arr[:, 5:8] > 0) & (arr[:, 5:8] < 1.0e8))
            and np.all((arr[:, 8:] >= 0) & (arr[:, 8:] < 1.0e8))
            and arr[:, 8].sum() > 0,
            "Check backgrounds, positive transfers and nonnegative signal templates.",
        )
        self.rows, self.demo, self.y = arr, demo, y
        self.edges = np.r_[lo, hi[-1]]
        self.signal = arr[:, 8:11].T
        self.n = len(lo)

    def csv(self):
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(self.rows)
        return out.getvalue().encode()


def read(raw):
    require(0 < len(raw) <= 256 * 1024, "Expected a region CSV up to 256 KiB.")
    try:
        data = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        require(
            next(data, None) == HEADER,
            "Use the HDS-45 region header. Export Inputs for a template.",
        )
        rows = [list(map(float, row)) for row in data]
    except (UnicodeError, csv.Error, OverflowError) as ex:
        raise ValueError("Invalid region CSV.") from ex
    return Sample(rows)


def sample(j=0):
    require(type(j) is int and 0 <= j < len(DEMOS), "Invalid demo.")
    e = np.linspace(66, 116, 21)
    x = (e[1:] + e[:-1]) / 2
    q = (x - 91) / 25

    def norm(v, n):
        return n * v / v.sum()

    b = norm(np.exp(-0.82 * q) * (1 + 0.13 * q**2), 11400)
    sr = 0.174 + 0.038 * q + 0.018 * q**2
    vr = 0.38 - 0.052 * q
    s = norm(np.exp(-0.5 * ((x - 91.6) / 3.25) ** 2), 255)
    sig = np.array([s, (0.72 if j == 5 else 0.08) * s, 0.035 * s])
    scale = np.array([1.38 if j == 4 else 1.0, 1.0, 1.30 if j == 3 else 1.0])
    bg = 1.14 * b * np.array([sr, np.ones(len(b)), vr]) * scale[:, None]
    rates = bg + (0.0 if j == 2 else 1.4) * sig
    counts = (
        rates
        if j == 1
        else np.vstack(
            [np.random.default_rng([45018, i]).poisson(a) for i, a in enumerate(rates)]
        )
    )
    return Sample(np.column_stack([e[:-1], e[1:], counts.T, b, sr, vr, sig.T]), j)


def residual(y, m):
    """Signed square root of Poisson deviance and derivative w.r.t. m."""
    pos = y > 0
    v = np.where(pos, y, 1.0)
    t = (m - v) / v
    near = (abs(t) < 1e-4) & pos
    dev = np.maximum(0.0, 2 * (m - y + y * (np.log(v) - np.log(m))))
    a = np.sqrt(1 - 2 * t[near] / 3 + t[near] ** 2 / 2 - 2 * t[near] ** 3 / 5)
    out = np.sign(m - y) * np.sqrt(dev)
    out[near] = np.sqrt(v[near]) * t[near] * a
    der = (1 - y / m) / np.where(out != 0, out, 1.0)
    der[near] = 1 / (np.sqrt(v[near]) * (1 + t[near]) * a)
    return out, der


class Model:
    def __init__(self, src, c):
        c.check()
        self.src, self.c = src, c
        a = src.rows
        self.s = src.signal
        self.b = np.array([c.sr * a[:, 6], np.ones(src.n), c.vr * a[:, 7]]) * a[:, 5]
        require(
            self.b.min() > 1e-8 and self.b.max() <= 1.0e9,
            "Out-of-range background prediction.",
        )
        self.logeff = math.log1p(c.eff)
        self.l = np.zeros((3, src.n, 4))
        self.l[:, :, 0] = 1.0
        self.l[:, :, 1] = math.log1p(c.tilt) * (
            (a[:, 0] + a[:, 1] - src.edges[0] - src.edges[-1])
            / (src.edges[-1] - src.edges[0])
        )
        self.l[0, :, 2] = math.log1p(c.sr_error)
        self.l[2, :, 2:] = math.log1p(c.vr_error) * np.array(
            [c.rho, np.sqrt(1 - c.rho**2)]
        )
        self.rho = c.rho

    def predict(self, z):
        b = self.b * np.exp(self.l @ z[1:5])
        s = self.s * np.exp(self.logeff * z[5])
        jac = np.concatenate(
            (s[..., None], b[..., None] * self.l, (self.logeff * z[0] * s)[..., None]),
            axis=2,
        )
        return b, s * z[0], jac

    def fit(self, y=None, mu=None, control=False, release=False, start=None):
        # Fitted data have exactly 2*n entries (n in control-only mode).
        y = self.src.y if y is None else y
        rows = slice(1, 2) if control else slice(0, 2)
        data = y[rows].ravel()
        free = [1, 2] if control else [1, 2, 3]
        if control:
            mu = 0.0
        if mu is None:
            free.insert(0, 0)
        elif mu and not control:
            free.append(5)
        prior = [i for i in free if i >= 2 and not (release and i == 3)]
        H = np.eye(6)[prior][:, free]
        z = np.zeros(6)
        z[0] = 0.0 if mu is None else mu
        z[1] = np.clip(np.log(max(1.0, y[1].sum()) / self.b[1].sum()), -16, 16)
        if start is not None:
            z[free] = start[free]
        if mu is None and start is None:
            z[0] = max(
                0.0, (y[0].sum() - self.b[0].sum() * np.exp(z[1])) / self.s[0].sum()
            )

        def calc(p, jac=False):
            z[free] = p
            b, s, J = self.predict(z)
            r, g = residual(data, (b[rows] + s[rows]).ravel())
            if jac:
                return np.vstack([J[rows].reshape(-1, 6)[:, free] * g[:, None], H])
            return np.r_[r, z[prior]]

        hi = np.array([1.0e8, 20.0, 12.0, 20.0 if release else 12.0, 12.0, 12.0])[free]
        low = np.array([0.0, -20.0, -12.0, -20.0 if release else -12.0, -12.0, -12.0])[
            free
        ]
        best = least_squares(
            calc,
            np.clip(z[free], low, hi),
            jac=lambda p: calc(p, True),
            bounds=(low, hi),
            x_scale="jac",
            ftol=1.0e-12,
            xtol=1.0e-12,
            gtol=1.0e-11,
            max_nfev=220,
        )
        z[free] = best.x
        require(
            best.success
            and np.all(best.x < hi - 1.0e-6)
            and all(i == 0 or v > l + 1.0e-6 for v, l, i in zip(best.x, low, free)),
            "Fit reached a numerical limit. Check scales or merge bins.",
        )
        if mu is None and z[0] < 1.0e-7:
            z[0] = 0.0
        r = calc(z[free])
        gradient = best.jac.T @ r
        if mu is None and z[0] == 0:
            gradient[0] = min(gradient[0], 0.0)
        require(
            np.max(np.abs(gradient) / np.maximum(1.0, np.linalg.norm(best.jac, axis=0)))
            < 0.001,
            "Fit did not converge. Check the region templates.",
        )
        return z, float(r @ r)

    def information(self, z, control=False):
        b, s, J = self.predict(z)
        ind = slice(1, 2) if control else slice(0, 2)
        a = J[ind].reshape(-1, 6)
        F = a.T @ (a / (b + s)[ind].reshape(-1, 1)) + np.diag(
            [0.0, 0.0, 1.0, 1.0, 1.0, 1.0]
        )
        if control:
            F[0, :] = F[:, 0] = 0.0
            F[0, 0] = 1.0
        diag = np.sqrt(np.diag(F))
        require(
            np.linalg.eigvalsh(F / np.outer(diag, diag))[0] > 1e-10,
            "Signal and background are not identifiable.",
        )
        cov = np.linalg.inv(F)
        if control:
            cov[0, 0] = 0.0
        return cov


def propagate(J, V):
    return J @ V @ J.T


def validate(y, m, V):
    C = V + np.diag(m)
    r = y - m
    score = float(r @ np.linalg.solve(C, r))
    return score, float(chi2.sf(score, len(m))), r / np.sqrt(C.diagonal())


def experiment(model, step):
    c = model.c
    rng = np.random.default_rng(c.seed)
    rates = model.b + c.inject * model.s
    rows = []
    for i in range(c.trials):
        step(i, c.trials)
        obs = rng.poisson(rates)
        z, dev = model.fit(obs)
        _, truth = model.fit(obs, mu=c.inject, start=z)
        require(truth >= dev - 1.0e-5, "Trial profile found a lower minimum.")
        delta = max(0.0, truth - dev)
        rows.append([i, z[0], np.exp(z[1]), dev, delta, int(delta <= 1.0)])
    return np.array(rows).reshape(-1, 6)


class Study:
    def __init__(self, src, c=Config(), step=lambda i, n: None):
        self.src, self.c = src, c
        m = self.model = Model(src, c)
        z, self.cost = m.fit()
        self.z = z
        self.V = m.information(z)
        self.b, self.s, J = m.predict(z)
        self.post = self.b + self.s
        self.pre = m.b + m.s
        self.C = np.array([propagate(g, self.V) for g in J])
        self.sigma = np.sqrt(np.maximum(self.C.diagonal(axis1=1, axis2=2), 0.0))
        self.yield_sd = np.sqrt(np.maximum(self.C.sum((1, 2)), 0.0))
        T = np.eye(6)
        T[1, 1] = np.exp(z[1])
        T[4, 3:5] = c.rho, np.sqrt(1 - c.rho**2)
        self.par = T @ z
        self.par[1] = T[1, 1]
        self.cov = propagate(T, self.V)
        self.sd = np.sqrt(self.cov.diagonal())
        self.corr = self.cov / np.outer(self.sd, self.sd)
        self.dev = np.array(
            [np.sum(residual(y, p)[0] ** 2) for y, p in zip(src.y, self.post)]
        )
        self.vscore, self.vprob, self.vpull = validate(
            src.y[2], self.post[2], self.C[2]
        )
        self.cr, self.cr_cost = m.fit(control=True)
        self.cr_pred, _, cj = m.predict(self.cr)
        self.cr_cov = np.array([propagate(g, m.information(self.cr, True)) for g in cj])
        self.relax = None
        if c.sr_error > 0:
            try:
                rz, rc = m.fit(release=True, start=z)
                self.relax = (
                    float(rz[0]),
                    float((1 + c.sr_error) ** rz[3]),
                    max(0.0, self.cost - rc),
                )
            except ValueError:
                pass
        self.profile(step)
        self.trials = experiment(m, step)
        self.flags = []
        if self.z[0] > 0 and self.low == 0:
            self.flags.append("Interval includes zero.")
        if self.vprob < 0.01:
            self.flags.append("Validation tension (approximate p < 0.01).")
        if self.relax and self.relax[2] > 6.635:
            self.flags.append("Review SR transfer constraint.")
        if z[0] == 0:
            self.flags.append("Physical boundary at zero.")
        if self.post.min() < 5:
            self.flags.append("Small counts. Treat local diagnostics with caution.")
        if self.relax is None:
            self.flags.append("SR release diagnostic unavailable.")
        step(1, 1)

    def profile(self, step):
        mu = self.z[0]
        vals = {float(mu): 0.0}

        def q(x):
            if x not in vals:
                _, v = self.model.fit(mu=x, start=self.z)
                require(v >= self.cost - 1.0e-5, "Profile found a lower minimum.")
                vals[x] = max(0.0, v - self.cost)
            return vals[x]

        def root(a, b):
            return brentq(lambda t: q(t) - 1, a, b, xtol=1.0e-9)

        self.low = 0.0 if q(0.0) <= 1 else root(0.0, mu)
        high = mu + max(1.0e-6, self.sd[0] * 1.5)
        for _ in range(25):
            if q(high) >= 1:
                break
            high = mu + 2 * (high - mu)
        else:
            raise ValueError("Cannot bracket the upper profile crossing.")
        self.high = root(mu, high)
        bound = mu + 3.5 * (self.high - mu)
        grid = np.unique(
            np.r_[
                0.0,
                np.linspace(max(0.0, mu - 4 * (mu - self.low)), mu, 21),
                np.linspace(mu, bound, 21),
                self.low,
                self.high,
            ]
        )
        self.scan = []
        for i, x in enumerate(grid):
            step(i, len(grid))
            self.scan.append([x, q(x)])
        self.scan = np.array(self.scan)
