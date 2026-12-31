# SPDX-License-Identifier: GPL-3.0-only
"""Fiducial response, iterative Poisson updates and a direct truncated SVD."""

from dataclasses import dataclass

import numpy as np

from . import unfold_inputs as inp
from .project import require

METHODS = ("Iterative Bayes", "Truncated SVD")
PRIORS = ("Training spectrum", "Uniform per bin")


@dataclass(frozen=True)
class Config:
    bins: int = 20
    low: float = 66.0
    high: float = 116.0
    method: int = 0
    steps: int = 4
    rank: int = 14
    prior: int = 0
    replicas: int = 128
    seed: int = 43021
    branch: int = 0
    link: int = 1


def validate(c):
    for k, a, b in (
        ("bins", 2, 48),
        ("method", 0, 1),
        ("steps", 1, 32),
        ("rank", 1, c.bins),
        ("prior", 0, 1),
        ("replicas", 32, 2000),
        ("seed", 0, 2**32 - 1),
        ("branch", 0, 1),
        ("link", 0, 2),
    ):
        n = getattr(c, k)
        require(
            type(n) is int and a <= n <= b,
            f"{k} must be an integer between {a} and {b}.",
        )
    require(
        all(type(x) in (float, int) for x in (c.low, c.high))
        and 0 < c.low < c.high < 1e7,
        "Invalid mass range.",
    )


def divide(a, b):
    return np.divide(a, b, out=np.zeros_like(a, dtype=float), where=b > 0)


class Calibration:
    def __init__(self, events, edges):
        x, acc, y = events
        n = len(edges) - 1
        i, j = (np.searchsorted(edges, m, side="right") - 1 for m in (x, y))
        good = (i >= 0) & (i < n)
        seen = (j >= 0) & (j < n)
        common = good & seen

        def count(idx):
            return np.bincount(idx, minlength=n)

        self.total = len(x)
        self.truth = count(i[good])
        self.accept = count(i[good & (acc == 1)])
        self.reco = count(j[seen])
        self.feed = count(j[seen & ~good])
        self.cells = np.bincount(j[common] * n + i[common], minlength=n * n).reshape(
            n, n
        )
        found = self.cells.sum(0)
        self.miss = self.truth - found
        self.matrix = divide(self.cells, self.truth)
        self.eff = divide(found, self.truth)
        self.acceptance = divide(self.accept, self.truth)
        self.selection = divide(found, self.accept)
        self.stability = divide(self.cells.diagonal(), self.truth)
        self.purity = divide(self.cells.diagonal(), self.reco)
        require(
            np.all(self.miss >= 0)
            and np.all(self.cells.sum(1) + self.feed == self.reco)
            and np.all(found <= self.accept),
            "Response accounting failed.",
        )


def bayes_path(R, y, b, prior, steps):
    eff = R.sum(0)
    require(
        np.all(eff > 0) and np.all(prior > 0),
        "Cannot invert a bin with zero efficiency.",
    )
    x = prior * max(1.0, float(y.sum() - b.sum())) / (eff @ prior)
    for _ in range(steps):
        mu = R @ x + b
        require(
            not np.any((mu <= 0) & (y > 0)),
            "Observed bin has no support in the forward model.",
        )
        x = x * (R.T @ divide(y, mu)) / eff
        yield x


def decomp(R):
    U, s, V = np.linalg.svd(R, full_matrices=False)
    rank = int(np.sum(s > s[0] * 1e-10))
    return U, s, V, rank


def svd_path(dec, y, b):
    U, s, V, rank = dec
    return np.cumsum(V[:rank] * ((U[:, :rank].T @ (y - b)) / s[:rank])[:, None], axis=0)


def estimate(R, y, b, t, c):
    if c.method == 0:
        prior = t if c.prior == 0 else np.ones_like(t)
        for x in bayes_path(R, y, b, prior, c.steps):
            pass
        return x
    dec = decomp(R)
    require(c.rank <= dec[-1], "Truncation exceeds the numerical rank.")
    return svd_path(dec, y, b)[c.rank - 1]


def distance(x, ref):
    return (
        float(np.sum(np.abs(x - ref)) / np.sum(ref))
        if ref is not None and ref.sum()
        else None
    )


def gradient(x):
    return float(np.linalg.norm(np.diff(x, 2)) / max(1.0, abs(x).sum()))


def cov(x):
    return np.cov(x, rowvar=False, ddof=1)


def correlation(V):
    sd = np.sqrt(np.maximum(V.diagonal(), 0))
    return divide(V, np.outer(sd, sd))


class Study:
    def __init__(self, src, c, step=lambda i, n: None):
        validate(c)
        self.src, self.c = src, c
        self.edges = np.linspace(c.low, c.high, c.bins + 1)
        if src.counts:
            self.edges, y, b = inp.observations(src.counts)
            require(
                len(y) == c.bins
                and self.edges[0] == c.low
                and self.edges[-1] == c.high,
                "Measured bins and settings differ.",
            )
        if src.linked:
            require(
                (c.low, c.high) == (66.0, 116.0), "HCS levels require [66,116) GeV."
            )
        require(np.all(np.diff(self.edges) > 0), "Unresolvable bin boundaries.")
        step(0, c.replicas)
        (train, test), self.lp = inp.inputs(src, c)
        self.cal = a = Calibration(train, self.edges)
        self.R = R = a.matrix
        self.dec = decomp(R)
        self.rank = self.dec[-1]
        self.truth = None
        self.test = None
        self.exposure = 0.0
        self.diagnostic = not src.counts and not len(test[0])
        self.path = []
        self.flags = []
        if not np.all(a.truth):
            self.flags.append("Empty calibration columns. Undefined probabilities.")
        if self.diagnostic:
            self.y, self.b = a.reco, a.feed
            self.flags.append("Calibration only. No independent observation supplied.")
            return
        if not src.counts:
            self.test = Calibration(test, self.edges)
            self.truth = self.test.truth
            self.exposure = self.test.total / a.total
            y = self.test.reco
            b = self.exposure * a.feed
            require(
                self.truth.sum() > 0, "Validation sample is empty in this mass window."
            )
        self.y, self.b = y, b
        require(
            np.all(a.truth > 0) and np.all(a.eff > 0),
            "Empty truth bin or zero efficiency. Merge bins or change the window.",
        )
        require(
            y.sum() > 0 and np.all((R.sum(1) + b > 0) | (y == 0)),
            "No counts or unsupported observed bin. Review range or merge bins.",
        )
        require(
            c.method == 0 or c.rank <= self.rank,
            "Truncation exceeds the numerical rank.",
        )
        if (
            c.rank < self.rank
            and self.dec[1][c.rank - 1] - self.dec[1][c.rank] <= 1e-10 * self.dec[1][0]
        ):
            require(
                c.method == 0,
                "Selected truncation splits degenerate singular values. Retain the whole block.",
            )
            self.flags.append(
                "SVD comparison splits degenerate modes. Change the rank."
            )
        if self.rank < c.bins:
            self.flags.append("Rank deficient response.")
        if np.min(a.cells.sum(0)) < 30:
            self.flags.append("Sparse calibration. Inspect the bootstrap.")
        prior = a.truth if not c.prior else np.ones(c.bins)
        paths = [
            list(bayes_path(R, y, b, prior, max(12, c.steps))),
            svd_path(self.dec, y, b),
        ]
        for method, seq in enumerate(paths):
            for k, x in enumerate(seq, 1):
                mu = R @ x + b
                self.path.append(
                    (
                        METHODS[method],
                        k,
                        distance(x, self.truth),
                        distance(mu, y),
                        gradient(x),
                        int((x < 0).sum()),
                        float(x.sum()),
                    )
                )
        self.x = paths[c.method][c.steps - 1 if not c.method else c.rank - 1]
        self.mu = R @ self.x + b
        self.alt = paths[1 - c.method][
            min(c.rank, self.rank) - 1 if c.method == 0 else c.steps - 1
        ]
        if np.any(self.x < 0):
            self.flags.append("Negative bins retained.")
        if np.any(self.mu < 0):
            self.flags.append("Nonphysical refolded bins.")
        if np.any(np.abs(self.x) > 1e12):
            self.flags.append("Unstable inversion.")
        self.bootstrap(step)
        self.closure = distance(self.x, self.truth)
        self.refold = distance(self.mu, self.y)

    def bootstrap(self, step):
        a, c = self.cal, self.c
        data, mc = np.random.SeedSequence(c.seed).spawn(2)
        rd, rm = np.random.default_rng(data), np.random.default_rng(mc)
        # Resample independent Poisson categories including lost and outside events.
        # The observed histogram and the entire calibration stream are independent.
        draws = []
        failures = 0
        for i in range(c.replicas):
            if i % 16 == 0:
                step(i, c.replicas)
            ys = rd.poisson(self.y)
            cells = rm.poisson(a.cells)
            t = cells.sum(0) + rm.poisson(a.miss)
            R = divide(cells, t)
            b = rm.poisson(a.feed) * self.exposure if self.test else self.b
            try:
                x = estimate(self.R, ys, self.b, a.truth, c)
                u = estimate(R, self.y, b, t, c)
                w = estimate(R, ys, b, t, c)
            except ValueError:
                failures += 1
                continue
            draws.append((x, u, w, R @ w + b))
        require(
            failures <= 0.05 * c.replicas,
            "Over 5% unusable replicas. Increase training statistics or merge bins.",
        )
        self.draws = np.array(draws)
        self.failed = failures
        if failures:
            self.flags.append(f"{failures} unusable replicas excluded.")
        self.Vdata, self.Vmc, self.V, self.Vfold = map(
            cov, self.draws.transpose(1, 0, 2)
        )
        self.corr = correlation(self.V)
        self.sigma = np.sqrt(self.V.diagonal())
        step(c.replicas, c.replicas)
