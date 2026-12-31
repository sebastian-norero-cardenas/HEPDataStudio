# SPDX-License-Identifier: GPL-3.0-only
"""Horizontal interpolation of one binned signal, blind grid design and paired tests."""

from copy import deepcopy
from dataclasses import asdict, dataclass

import numpy as np

from . import mass_scan as ms
from . import workspace as ws
from .lee import exceed, interval
from .project import require

DEMO = ("Moving resonance + CR", "Irregular grid", "Rapid shape change")


@dataclass(frozen=True)
class Config:
    budget: int = 17
    tolerance: float = 0.40
    include: float | None = None
    toys: int = 4096
    seed: int = 48026
    target: float = 2.0
    level: int = 95


def signal(book):
    sr = [r for r in book["regions"] if r["role"] == "SR"]
    require(len(sr) == 1, "Provide exactly one ordered signal region.")
    hits = []
    for r in book["regions"]:
        for p in r["samples"]:
            if any(k["name"] == book["poi"] for k in p["modifiers"]):
                if r["role"] == "SR":
                    require(
                        p["modifiers"] == [ws.mod(book["poi"], "normfactor")],
                        "Signal needs only its strength modifier.",
                    )
                    hits.append(p)
                else:
                    require(not any(p["data"]), "Control regions must be signal-free.")
    require(
        len(hits) == 1 and sum(hits[0]["data"]) > 0,
        "Provide one positive-yield signal at each anchor.",
    )
    return hits[0]


def source(family, edges=None, produced=None):
    f = ms.canonical(family)
    require(len(f) >= 3, "At least three simulated masses are needed for validation.")
    y = [signal(b)["data"] for m, b in f]
    require(
        all(b - a >= 1e-8 for (a, _), (b, _) in zip(f, f[1:])), "Masses are too close."
    )
    if edges is not None:
        require(
            isinstance(edges, list) and len(edges) == len(y[0]) + 1,
            "Missing bin edges.",
        )
        edges = [float(ws.number(x, -1e9, 1e9)) for x in edges]
        require(min(np.diff(edges)) >= 1e-8, "Use increasing, resolved bin edges.")
    if produced is not None:
        require(
            isinstance(produced, list) and len(produced) == len(f),
            "Supply production at every sorted anchor.",
        )
        produced = [float(ws.number(v, 1e-12, 1e16)) for v in produced]
        require(
            all(sum(a) <= n * (1 + 1e-12) for a, n in zip(y, produced, strict=True)),
            "Selected yield exceeds produced yield.",
        )
    return dict(family=f, edges=edges, produced=produced)


def example(j=0):
    require(type(j) is int and 0 <= j < 3, "Choose an example.")
    full = ms.example(int(j == 1))
    ids = [0, 3, 5, 10, 13, 16] if j == 1 else range(0, 17, 4)
    f = [full[i] for i in ids]
    if j == 2:
        p = signal(f[2][1])
        y = np.array(p["data"])
        p["data"] = (0.45 * y + 0.32 * np.roll(y, 5)).tolist()
    # Keep the same process names and null control signal as the portable CSV.
    for _, book in f:
        for region in book["regions"]:
            for sample in region["samples"]:
                sample["name"] = "Signal" if sample["name"] == "X" else "Background"
            if region["role"] == "CR":
                region["samples"].append(
                    ws.process(
                        "Signal",
                        [0.0] * len(region["observed"]),
                        [ws.mod("mu", "normfactor")],
                    )
                )
    return source(
        f,
        list(range(90, 172, 2)),
        [float(100 * np.exp(-0.010 * (m - 130))) for m, _ in f],
    )


def tv(a, b):
    return float(np.abs(a / a.sum() - b / b.sum()).sum() / 2)


def transport(edges, a, b, t, output_edges=None):
    """Integrate the affine combination of inverse CDFs, with uniform within-bin density."""
    require(
        0 <= t <= 1
        and a.sum() > 0
        and b.sum() > 0
        and np.all(a >= 0)
        and np.all(b >= 0),
        "Invalid transport.",
    )
    if output_edges is None and (t == 0 or t == 1):
        v = a if t == 0 else b
        return v / v.sum()

    def cdf(v):
        c = np.r_[0.0, np.cumsum(v)]
        return c / c[-1]

    u, v = cdf(a), cdf(b)
    knots = np.union1d(u, v)
    du = np.diff(knots)

    # Each interval follows a single occupied bin. A knot may jump across empty bins.
    def inverse(c):
        i = np.searchsorted(c, knots[:-1], side="right") - 1
        fraction = (np.array([knots[:-1], knots[1:]]) - c[i]) / np.diff(c)[i]
        return edges[i] + fraction * np.diff(edges)[i]

    lo, hi = (1 - t) * inverse(u) + t * inverse(v)
    # Round-off may collapse a very small interval to one point.
    width = hi - lo
    cut = (edges if output_edges is None else output_edges)[:, None]
    frac = np.where(
        width > 0, np.clip((cut - lo) / np.where(width > 0, width, 1), 0, 1), cut > lo
    )
    frac[0] = 0
    frac[-1] = 1
    p = np.diff(frac, axis=0) @ du
    return p / p.sum()


@dataclass
class Prediction:
    mass: float
    y: np.ndarray
    vertical: np.ndarray
    produced: float | None
    left: float
    right: float
    t: float

    @property
    def eff(self):
        return float(self.y.sum() / self.produced) if self.produced else None


class Grid:
    def __init__(self, model, c):
        self.model = source(**model)
        self.c = c
        f = self.model["family"]
        self.m = np.array([m for m, _ in f])
        self.y = np.array([signal(b)["data"] for m, b in f], float)
        self.edges = np.array(self.model["edges"] or range(self.y.shape[1] + 1), float)
        self.centers = (self.edges[1:] + self.edges[:-1]) / 2
        self.prod = self.model["produced"]
        require(
            type(c.budget) is int and len(f) <= c.budget <= 41,
            "Budget must cover all anchors, up to 41 masses.",
        )
        ws.number(c.tolerance, 0, 1)
        self.loo = []
        self.residuals = []
        for i, m in enumerate(self.m[1:-1], 1):
            p = self.predict(float(m), i)
            ref = self.y[i]
            res = p.y / p.y.sum() - ref / ref.sum()
            self.residuals.append((p, res))
            self.loo.append(
                dict(
                    mass=float(m),
                    left=p.left,
                    right=p.right,
                    tv=tv(p.y, ref),
                    vertical_tv=tv(p.vertical, ref),
                    shift=float(self.centers @ res),
                    yield_rel=float(p.y.sum() / ref.sum() - 1),
                    efficiency_rel=float(p.eff * self.prod[i] / ref.sum() - 1)
                    if self.prod
                    else None,
                )
            )
        self.worst = max(self.loo, key=lambda r: r["tv"])
        self.rate_error = max(abs(r["yield_rel"]) for r in self.loo)
        self.queue = []
        for a, b in zip(self.m, self.m[1:]):
            mid = float((a + b) / 2)
            p = self.predict(mid)
            gap = tv(p.y, p.vertical)
            error = max(
                max(r["tv"], abs(r["yield_rel"]))
                for r in self.loo
                if r["mass"] in (a, b)
            )
            self.queue.append(
                dict(
                    candidate=mid,
                    left=float(a),
                    right=float(b),
                    disagreement=gap,
                    nearby_error=error,
                    priority=gap + error,
                )
            )
        self.queue.sort(key=lambda r: -r["priority"])
        self.nodes = {m: self.predict(m) for m in self.m.tolist()}
        self.steps = []
        if c.include is not None:
            m = float(ws.number(c.include, float(self.m[0]), float(self.m[-1])))
            if m not in self.nodes:
                require(
                    len(self.nodes) < c.budget and min(abs(self.m - m)) >= 1e-8,
                    "Reserve a slot for the requested mass and avoid near duplicates.",
                )
                self.nodes[m] = self.predict(m)
                self.steps.append([m, "requested", None, None, None])
        while True:
            xs = sorted(self.nodes)
            score, a, b = max(
                ((self.distance(a, b), a, b) for a, b in zip(xs, xs[1:])),
                key=lambda z: z[0],
            )
            self.remaining = score
            if score <= c.tolerance or len(xs) >= c.budget or b - a < 2e-8:
                break
            m = (a + b) * 0.5
            self.nodes[m] = self.predict(m)
            self.steps.append([m, "adaptive", a, b, score])
        self.x = np.array(xs)
        self.pred = [self.nodes[m] for m in xs]
        self.anchor = np.isin(self.x, self.m)
        self.nominal = np.stack([p.y for p in self.pred])
        self.holdout_width = np.stack([self.envelope(p) for p in self.pred])
        self.sloped = np.stack([self.alternative(p) for p in self.pred])
        self.delta = self.holdout_width + np.abs(self.sloped - self.nominal)
        self.low = np.maximum(self.nominal - self.delta, 0)
        self.high = self.nominal + self.delta

    def predict(self, m, omit=None):
        ids = np.arange(len(self.m))
        if omit is not None:
            ids = np.delete(ids, omit)
        masses = self.m[ids]
        require(masses[0] <= m <= masses[-1], "Extrapolation is disabled.")
        k = int(masses.searchsorted(m))
        j = ids[k]
        if masses[k] == m:
            return Prediction(
                m,
                self.y[j].copy(),
                self.y[j].copy(),
                self.prod[j] if self.prod else None,
                m,
                m,
                0.0,
            )
        i = ids[k - 1]
        a, b = self.y[i], self.y[j]
        l, r = float(self.m[i]), float(self.m[j])
        t = (m - l) / (r - l)
        n = None
        if self.prod:
            u, v = self.prod[i], self.prod[j]
            n = float(np.exp((1 - t) * np.log(u) + t * np.log(v)))
            rate = n * ((1 - t) * a.sum() / u + t * b.sum() / v)
        else:
            rate = (1 - t) * a.sum() + t * b.sum()
        y = transport(self.edges, a, b, t) * rate
        vertical = ((1 - t) * (a / a.sum()) + t * (b / b.sum())) * rate
        return Prediction(m, y, vertical, n, l, r, t)

    def alternative(self, p):
        """Sensitivity to unresolved within-bin slopes, conserving each anchor bin."""
        if p.left == p.right or len(p.y) == 1:
            return p.y.copy()
        n = 8
        width = np.diff(self.edges)
        fraction = np.arange(n) / n
        fine = np.r_[
            (self.edges[:-1, None] + fraction * width[:, None]).ravel(), self.edges[-1]
        ]
        if np.any(np.diff(fine) <= 0):
            raise ValueError(
                "Bin width below floating-point resolution for slope test."
            )

        def split(mass):
            y = self.nodes[mass].y
            rho = y / width
            # A linear density with a limited slope stays nonnegative at both edges.
            change = np.gradient(rho, self.centers) * width
            slope = np.clip(change, -2 * rho, 2 * rho)
            sub = rho[:, None] + slope[:, None] * (fraction + 0.5 / n - 0.5)
            return (sub * width[:, None] / n).ravel()

        return (
            transport(fine, split(p.left), split(p.right), p.t, self.edges) * p.y.sum()
        )

    def envelope(self, p):
        """Descriptive per-bin envelope of translated held-out residuals and rate error."""
        if p.left == p.right:
            return np.zeros_like(p.y)
        max_shape = np.zeros_like(p.y)
        center = self.centers @ p.y / p.y.sum()
        for q, res in self.residuals:
            shift = center - self.centers @ q.y / q.y.sum()
            c = np.r_[0, np.cumsum(np.abs(res))]
            moved = np.diff(np.interp(self.edges - shift, self.edges, c))
            max_shape = np.maximum(max_shape, moved)
        return 4 * p.t * (1 - p.t) * (p.y.sum() * max_shape + p.y * self.rate_error)

    def distance(self, a, b):
        u, v = self.nodes[a].y, self.nodes[b].y
        return max(tv(u, v), float(abs(u.sum() - v.sum()) / max(u.sum(), v.sum())))

    def family(self):
        base = dict(self.model["family"])
        f = []
        for p in self.pred:
            b = deepcopy(base.get(p.mass, base[p.left]))
            if p.mass not in base:
                signal(b)["data"] = p.y.tolist()
            f.append((p.mass, b))
        return f


def masked(model):
    return dict(model, family=ms.mask(model["family"]))


def blind(model, c=None, step=lambda i, n: None):
    plan = masked(model)
    if c is None:
        c = Config(
            budget=max(17, len(plan["family"])), toys=ms.default(plan["family"]).toys
        )
    return Study(plan, c, None, step)


def release(d, model, analyst, reason, token, step=lambda i, n: None):
    require(
        not d.open and masked(model) == d.model,
        "Changed anchors, exposure, bins, controls or plan already released.",
    )
    return Study(model, d.c, ms.hyp.decide(analyst, reason, token), step)


class Study(Grid):
    def __init__(self, model, c, decision=None, step=lambda i, n: None):
        super().__init__(model, c)
        self.decision = decision
        self.open = decision is not None
        self.scan = ms.Study(
            self.family(), ms.Config(c.level, c.toys, c.seed, c.target), decision, step
        )
        s = self.scan
        self.matched = s.matched
        self.coarse = s.samples[:, self.anchor].max(axis=1)
        self.q = np.array([p.q0 if self.open else c.target**2 for p in s.points])
        self.base_q = float(self.q[self.anchor].max())
        self.base_tail = interval(exceed(self.coarse, self.base_q), c.toys, 95)
        self.common = interval(exceed(self.coarse, s.threshold), c.toys, 95)
        self.extra = s.peak.hits - self.common.hits
        self.peak = s.peak

    def summary(self):
        return dict(
            baseline=asdict(self.base_tail),
            common=asdict(self.common),
            base_q=self.base_q,
            added=self.extra,
            remaining=self.remaining,
            scan=self.scan.summary(),
        )
