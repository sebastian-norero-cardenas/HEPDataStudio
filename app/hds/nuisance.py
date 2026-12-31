# SPDX-License-Identifier: GPL-3.0-only
"""Independent binned control model. Four Gaussian coordinates, two log-normal factors."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import ndtr

from .project import require
from .unfold_inputs import rows
from .weight_io import table

LABELS = ("Scale", "Resolution", "Rate", "Shape")
PAIRS = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))
HEADER = [
    "low_GeV",
    "high_GeV",
    "count",
    "nominal",
    "scale_down",
    "scale_up",
    "resolution_down",
    "resolution_up",
    "shape_down",
    "shape_up",
]
CORNER = [
    "scale_down_res_down",
    "scale_down_res_up",
    "scale_up_res_down",
    "scale_up_res_up",
]
LIMIT = 5.0


@dataclass(frozen=True)
class Config:
    scale: float = 1.2
    width: float = 0.15
    rate: float = 0.03
    tilt: float = 0.08
    r01: float = 0.25
    r02: float = 0.0
    r03: float = -0.15
    r12: float = 0.0
    r13: float = 0.0
    r23: float = 0.2
    trials: int = 128
    seed: int = 44021
    joint: int = 1


def validate(c):
    def check(v, a, b):
        require(
            type(v) in (int, float) and a <= v <= b,
            f"Expected a number from {a} to {b}.",
        )

    require(type(c.joint) is int and c.joint in (0, 1), "Invalid morph mode.")
    check(c.scale, 0.01, 5.0)
    for t in (c.width, c.rate, c.tilt):
        check(t, 0.001, 0.5)
    require(
        type(c.trials) is int
        and 32 <= c.trials <= 2000
        and type(c.seed) is int
        and 0 <= c.seed <= 2**32 - 1,
        "Expected 32–2000 trials and an integer seed.",
    )
    R = np.eye(4)
    for i, j in PAIRS:
        value = getattr(c, f"r{i}{j}")
        check(value, -0.99, 0.99)
        R[i, j] = R[j, i] = value
    require(
        np.linalg.eigvalsh(R)[0] >= 1e-4,
        "The correlation matrix must be positive definite.",
    )
    return R


def morph(z, minus, plus):
    # Log ratios at -1 and +1. Linear tangent extension keeps both value and slope continuous.
    a = (plus - minus) * 0.5
    b = (plus + minus) * 0.5
    t = max(-1.0, min(1.0, z))
    return (
        a * z + b * t * (2 * z - t),
        a + 2 * b * t,
        2 * b if abs(z) < 1.0 else np.zeros_like(b),
    )


def synthetic(z, exposure=42000.0):
    # z is in physical units, additive shift, width ratio, exposure ratio, log tilt.
    shift, w, r, tilt = z
    edges = np.linspace(66.0, 116.0, 41)

    def peak(mean, width):
        return np.diff(ndtr((edges - mean - shift) / (width * w)))

    p = 0.56 * peak(93.0, 2.6) + 0.24 * peak(80.0, 2.1) + 0.20 / 40
    p *= np.exp(tilt * ((edges[:-1] + edges[1:]) / 2 - 91.0) / 25.0)
    return exposure * r * p / p.sum()


INJECTIONS = ((1.2, 1.0, 1.0, 0.0), (0.0, 1.0, 1.0, 0.0), (0.75, 1.12, 1.0, 0.0))


def observation(j):
    require(type(j) is int and j in range(3), "Unknown auxiliary sample.")
    return np.random.default_rng([44091, j]).poisson(synthetic(INJECTIONS[j]))


def templates(c):
    result = []
    for sign in (-1, 1):
        result.append(
            np.array(
                [
                    synthetic((sign * c.scale, 1.0, 1.0, 0.0)),
                    synthetic((0.0, (1 + c.width) ** sign, 1.0, 0.0)),
                    synthetic((0.0, 1.0, 1.0, sign * math.log1p(c.tilt))),
                ]
            )
        )
    return np.linspace(66, 116, 41), synthetic((0.0, 1.0, 1.0, 0.0)), np.array(result)


def read(raw):
    vals = []
    require(0 < len(raw) < 2**20, "Control CSV exceeds 1 MiB.")
    head = HEADER + CORNER if b"scale_down_res_down" in raw.splitlines()[0] else HEADER
    for row in rows(raw, head):
        require(len(vals) < 240, "Control exceeds 240 bins.")
        lo, hi, n = float(row[0]), float(row[1]), int(row[2])
        require(
            0 < lo < hi <= 1e7 and (not vals or vals[-1][1] == lo) and 0 <= n <= 1e9,
            "Require contiguous mass bins with integer counts.",
        )
        data = [float(t) for t in row[3:]]
        require(
            all(1e-9 <= t <= 1e9 for t in data),
            "All template bins must be finite and strictly positive.",
        )
        vals.append([lo, hi, n, *data])
    require(len(vals) >= 5, "At least five control bins required.")
    arr = np.array(vals).T
    return (
        np.r_[arr[0], arr[1, -1]],
        arr[2],
        arr[3],
        arr[4:10].reshape(3, 2, -1).transpose(1, 0, 2),
        arr[10:] if len(arr) == 14 else None,
    )


def deviance(y, mu):
    idx = y > 0
    return float(
        max(0, 2 * ((mu - y).sum() + np.sum(y[idx] * np.log(y[idx] / mu[idx]))))
    )


class Control:
    def __init__(self, c, aux):
        self.c = c
        self.prior = validate(c)
        self.precision = np.linalg.inv(self.prior)
        self.aux = aux
        self.active = aux is not None
        self.corners = None
        if isinstance(aux, bytes):
            self.edges, self.y, self.nom, self.anchors, self.corners = read(aux)
        elif self.active:
            self.edges, self.nom, self.anchors = templates(c)
            self.y = observation(aux)
            self.corners = np.array(
                [
                    synthetic((i * c.scale, (1 + c.width) ** j, 1.0, 0.0))
                    for i in (-1, 1)
                    for j in (-1, 1)
                ]
            )
        else:
            self.edges = np.array([])
            self.y = self.nom = np.array([])
            self.anchors = np.empty((2, 3, 0))
        if self.active:
            require(self.y.sum() > 0, "Control has no events.")
            self.ratio = np.log(self.anchors / self.nom)
            require(
                np.max(np.abs(self.ratio)) < 10,
                "Control template ratios are too extreme.",
            )
            if self.corners is not None:
                self.cross = (
                    np.log(self.corners.reshape(2, 2, -1) / self.nom)
                    - self.ratio[:, 0, None]
                    - self.ratio[None, :, 1]
                )
                require(
                    np.max(abs(self.cross)) < 3, "Joint control ratios too extreme."
                )
        self.z = self.fit()
        self.post = self.predict(self.z)
        self.before = deviance(self.y, self.nom)
        self.after = deviance(self.y, self.post)
        self.cost = self.after + float(self.z @ self.precision @ self.z)
        H = self.eval(self.z)[2]
        require(np.linalg.eigvalsh(H)[0] > 1e-7, "Unidentified nuisance curvature.")
        self.cov = np.linalg.inv(H)
        self.sigma = np.sqrt(np.diag(self.cov))
        self.profile = np.array(
            [
                [self.fit((j, self.z[j] + s * self.sigma[j])) for s in (-1, 1)]
                for j in range(4)
            ]
        )
        self.updown = np.array(
            [[self.predict(s * z) for s in (-1, 1)] for z in np.eye(4)]
        )

    def parts(self, z):
        logmu = np.log(self.nom) + z[2] * math.log1p(self.c.rate)
        J = np.zeros((4, len(self.nom)))
        K = np.zeros((4, 4, len(self.nom)))
        J[2] = math.log1p(self.c.rate)
        for k, j in enumerate((0, 1, 3)):
            w, J[j], K[j, j] = morph(z[j], self.ratio[0, k], self.ratio[1, k])
            logmu += w
        if self.c.joint and self.corners is not None:

            def weight(t):
                return morph(t, np.array([1.0, 0.0]), np.array([0.0, 1.0]))

            a, da, dda = weight(z[0])
            b, db, ddb = weight(z[1])

            def term(p, q):
                return np.einsum("i,j,ijk->k", p, q, self.cross)

            logmu += term(a, b)
            J[0] += term(da, b)
            J[1] += term(a, db)
            K[0, 0] += term(dda, b)
            K[1, 1] += term(a, ddb)
            K[0, 1] = K[1, 0] = term(da, db)
        # Shape templates describe fractions. Only Rate alters the control exposure.
        w = np.exp(logmu - logmu.max())
        p = w / w.sum()
        mu = p * self.nom.sum() * math.exp(z[2] * math.log1p(self.c.rate))
        J -= (J @ p)[:, None]
        J[2] = math.log1p(self.c.rate)
        K -= (K @ p)[:, :, None]
        return mu, J, K

    def predict(self, z):
        return self.parts(z)[0] if self.active else self.nom.copy()

    def eval(self, z):
        val = 0.5 * z @ self.precision @ z
        g = self.precision @ z
        H = self.precision.copy()
        if self.active:
            mu, J, K = self.parts(z)
            delta = mu - self.y
            val += 0.5 * deviance(self.y, mu)
            g += J @ delta
            H += self.y.sum() * ((J * (mu / mu.sum())) @ J.T) + (K @ delta)
            H[2, 2] += delta.sum() * math.log1p(self.c.rate) ** 2
        return float(val), g, H

    def fit(self, fixed=None):
        free = np.arange(4)
        z = np.zeros(4)
        if fixed is not None:
            k, v = fixed
            require(abs(v) < LIMIT, "Impact outside the calibrated nuisance domain.")
            z = self.z.copy()
            z[k] = v
            free = np.delete(free, k)
        if not self.active:
            return z if fixed is None else self.prior[:, k] * v

        def objective(x):
            z[free] = x
            val, g, _ = self.eval(z)
            return val, g[free]

        fit = minimize(
            objective,
            z[free],
            method="L-BFGS-B",
            bounds=[(-LIMIT, LIMIT)] * len(free),
            jac=True,
            options={"ftol": 1e-14, "gtol": 1e-9, "maxiter": 250},
        )
        z[free] = fit.x
        # Polish small remaining scores after objective precision is exhausted.
        for _ in range(6):
            _, g, H = self.eval(z)
            block = H[np.ix_(free, free)]
            if np.linalg.eigvalsh(block)[0] <= 0 or max(abs(g[free])) < 1e-10:
                break
            delta = np.linalg.solve(block, g[free])
            if max(abs(delta)) > 0.05:
                break
            z[free] -= delta
        require(
            np.all(abs(z) < LIMIT - 1e-5) and np.max(abs(self.eval(z)[1][free])) < 1e-5,
            "Control fit did not converge in ±5σ. Check template range and control.",
        )
        return z.copy()

    def csv(self):
        require(self.active, "No control data.")
        return table(
            HEADER + (CORNER if self.corners is not None else []),
            zip(
                self.edges[:-1],
                self.edges[1:],
                self.y.astype(int),
                self.nom,
                *self.anchors.transpose(1, 0, 2).reshape(6, -1),
                *(self.corners if self.corners is not None else []),
                strict=True,
            ),
        )
