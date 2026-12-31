# SPDX-License-Identifier: GPL-3.0-only
"""Binned Asimov discovery. All partitions sum the same response templates."""

import math
from dataclasses import dataclass, replace
from itertools import combinations

import numpy as np

from . import reach as rc
from . import signals as sb
from .project import require

TITLES = (
    "Mass window   ·   synthetic",
    "Broad spectrum   ·   synthetic",
    "Window + pT > 65",
    "WJ01   ·   HCS split",
    "Control   ·   exact",
)
SHAPES = ("Tilt", "Curvature")
MAX_CELLS = 80


@dataclass(frozen=True)
class Config:
    field: str
    low: float
    high: float
    cells: int
    shapes: tuple
    max_bins: int = 10
    minimum: float = 5
    retain: float = 99
    manual: tuple | None = None
    templates: tuple = ()


def default(d):
    c = d.r.cfg
    low, high, n = c.low, c.high, min(MAX_CELLS, max(2, c.bins))
    # A cut can narrow the occupied range considerably. Keep all events.
    for t in c.cuts:
        if t.field == c.observable:
            if t.op in (">", ">="):
                low = max(low, t.value)
            if t.op in ("<", "<="):
                high = min(high, t.value)
    if low >= high:
        low, high = c.low, c.high
    if c.origin == sb.TITLES[0] and c.observable == "mass_GeV":
        if (low, high) == (115, 135):
            n = 20
        if (low, high) == (70, 190):
            low, high, n = 55, 247, 48
    shapes = tuple(
        (3.0, 2.0) if j == 0 else (-2.0, 3.0) if j == 1 else (1.0, 2.0)
        for j in range(len(d.r.backgrounds))
    )
    return Config(
        c.observable,
        low,
        high,
        n,
        shapes,
        min(n, 10),
        min(5.0, max(0.0, d.base.b / 15)),
    )


def example(i=0):
    if i == 2:
        d = rc.example()
        return rc.run(
            sb.run(
                d.samples, replace(d.cfg, cuts=(*d.cfg.cuts, sb.Cut("pt_GeV", ">", 65)))
            )
        )
    return rc.run(rc.example(i if i < 2 else i - 1))


def validate(d, c):
    require(
        not d.base.reason,
        "Cannot profile this selection: "
        + d.base.reason
        + ". Check the input weights.",
    )
    require(
        c.field in sb.fields(d.r.samples)
        and sb.valid(c.low)
        and sb.valid(c.high)
        and c.low < c.high,
        "Choose a shared field and an increasing range.",
    )
    require(
        type(c.cells) is int
        and 2 <= c.cells <= MAX_CELLS
        and type(c.max_bins) is int
        and 1 <= c.max_bins <= min(16, c.cells),
        "Use 2–80 fine cells and 1–16 groups up to the number of cells.",
    )
    require(
        sb.valid(c.minimum)
        and 0 <= c.minimum <= d.base.b
        and sb.valid(c.retain)
        and 50 <= c.retain <= 100,
        "Use a minimum background from 0 to the total yield and 50–100% retention.",
    )
    require(
        type(c.shapes) is tuple
        and len(c.shapes) == len(d.r.backgrounds)
        and all(
            type(t) is tuple
            and len(t) == 2
            and all(sb.valid(v) and abs(v) <= 100 for v in t)
            for t in c.shapes
        ),
        "Enter tilt and curvature responses between −100 and 100%.",
    )
    require(
        c.manual is None
        or (
            type(c.manual) is tuple
            and len(c.manual) < c.cells
            and all(type(i) is int and 0 < i < c.cells for i in c.manual)
            and list(c.manual) == sorted(set(c.manual))
        ),
        "Enter increasing interior cell numbers.",
    )
    require(
        type(c.templates) is tuple and len(c.templates) <= 6,
        "At most six additional shape sources.",
    )
    names = set()
    for name, rows in c.templates:
        require(
            isinstance(name, str)
            and name
            and len(name) <= 36
            and name.isprintable()
            and name[0].isalpha()
            and name not in (*SHAPES, *names),
            "Use distinct shape source names.",
        )
        names.add(name)
        require(
            len(rows) == len(c.shapes)
            and all(
                len(r) == c.cells and all(sb.valid(v) and abs(v) <= 100 for v in r)
                for r in rows
            ),
            "Template dimensions or percentages do not match the current fine grid.",
        )


def dev(s, b):
    return np.array(
        [rc.deviance(float(v), float(w)) for v, w in zip(s, b, strict=True)]
    )


@dataclass
class Profile:
    z: float
    theta: np.ndarray
    fitted: np.ndarray
    terms: np.ndarray
    penalty: float
    covariance: np.ndarray
    steps: int
    score: float


def fit(s, b, a, details=True):
    """Damped Newton fit of the convex null deviance on b + A theta > 0."""
    s, b, a = (np.asarray(v, dtype=float) for v in (s, b, a))
    require(
        s.ndim == 1
        and s.shape == b.shape
        and len(b)
        and a.ndim == 2
        and len(a) == len(b)
        and np.isfinite(a).all()
        and np.isfinite(s + b).all()
        and np.all(s >= 0)
        and np.all(b > 0),
        "A fitted bin needs nonnegative signal and positive background.",
    )
    n = s + b
    ident = np.eye(a.shape[1])
    th = np.zeros(a.shape[1])
    for step in range(70):
        shift = a @ th
        beta = b + shift
        res = s - shift
        score = th - a.T @ (res / beta)
        z = a / beta[:, None]
        h = ident + z.T @ (n[:, None] * z)
        delta = np.linalg.solve(h, score)
        improvement = score @ delta
        if improvement <= 1e-18 * (1 + th @ th):
            break
        factor = 1.0
        change = a @ delta
        pos = change > 0
        if pos.any():
            factor = min(1.0, 0.99 * float(np.min(beta[pos] / change[pos])))
        # Difference computed with log1p, avoiding a subtraction of two large NLL values.
        for _ in range(55):
            v = -factor * change / beta
            gap = np.sum(n * (v - np.log1p(v))) + 0.5 * factor**2 * (delta @ delta)
            if gap <= 0.999 * factor * improvement:
                th -= factor * delta
                break
            factor *= 0.5
        else:
            raise ValueError(
                "Null fit line search failed. Review rates or merge sparse bins."
            )
    else:
        raise ValueError("The null fit did not converge. Review the binning.")
    q = dev(res, beta)
    penalty = float(th @ th)
    value = math.sqrt(math.fsum(q) + penalty)
    require(math.isfinite(value) and np.isfinite(th).all(), "Invalid profile minimum.")
    if not details:
        return value
    return Profile(
        value,
        th,
        beta,
        q,
        penalty,
        np.linalg.inv(h),
        step,
        math.sqrt(max(0.0, improvement)),
    )


def shape_response(y, pattern):
    """Remove each process's rate component on the original fine grid."""
    total = math.fsum(y)
    if not total:
        return np.zeros(len(y))
    return y * (pattern - math.fsum(y * pattern) / total)


def responses(d, c, y):
    # y is background process x cell.
    mats = []
    names = []
    for j, f in enumerate(d.shares):
        coeff = [(*d.rates[b], d.m.lumi)[j] for b in d.r.backgrounds]
        t = y * np.asarray(coeff)[:, None] / 100
        if f:
            names.append(rc.FAMILIES[j] + " · shared")
            mats.append(t * math.sqrt(f))
        if f < 1:
            for k, b in enumerate(d.r.backgrounds):
                r = np.zeros_like(y)
                r[k] = t[k] * math.sqrt(1 - f)
                mats.append(r)
                names.append(rc.FAMILIES[j] + " · " + b.name)
    nr = len(names)
    x = (np.arange(c.cells) + 0.5) * 2 / c.cells - 1
    for j, u in enumerate((x, 2 * x * x - 1)):
        mats.append(
            np.array(
                [shape_response(v, u * c.shapes[k][j] / 100) for k, v in enumerate(y)]
            )
        )
        names.append("Shape · " + SHAPES[j])
    for name, t in c.templates:
        mats.append(
            np.array(
                [
                    shape_response(v, np.asarray(pattern) / 100)
                    for v, pattern in zip(y, t, strict=True)
                ]
            )
        )
        names.append("Shape · " + name)
    return names, nr, np.stack(mats, axis=-1)


@dataclass(frozen=True)
class Candidate:
    splits: tuple
    z: float
    known: float
    method: str
    count: int


def merge(x, splits):
    return np.add.reduceat(x, (0, *splits), axis=0)


def frontier(s, b, a, c, *, admissible=None, profile=None):
    """Exact search for small frontiers. Otherwise use DP seeds and full-fit refinement."""
    n = len(b)
    budget = 250
    ok = np.zeros((n + 1, n + 1), bool)
    merit = np.zeros((n + 1, n + 1))
    for i in range(n):
        for j in range(i + 1, n + 1):
            bg = math.fsum(b[i:j])
            if (
                bg > 0
                and bg >= c.minimum
                and (admissible is None or admissible(i, j, bg))
            ):
                ok[i, j] = True
                merit[i, j] = rc.deviance(math.fsum(s[i:j]), bg)
    dp = {0: (0.0, ())}
    out = []
    for k in range(1, c.max_bins + 1):
        nd = {}
        for j in range(k, n + 1):
            poss = [
                (v + merit[i, j], (*cuts, i) if i else ())
                for i, (v, cuts) in dp.items()
                if ok[i, j]
            ]
            if poss:
                nd[j] = max(poss, key=lambda t: t[0])
        dp = nd
        if n not in dp:
            break
        evaluated = {}

        def trial(cuts, evaluated=evaluated):
            if cuts in evaluated:
                return
            if not all(ok[l, r] for l, r in zip((0, *cuts), (*cuts, n), strict=True)):
                return
            x = merge(s, cuts)
            y = merge(b, cuts)
            z = (
                fit(x, y, merge(a, cuts), False)
                if profile is None
                else profile(cuts, x, y, merge(a, cuts))
            )
            evaluated[cuts] = (z, math.sqrt(math.fsum(dev(x, y))))

        def winner(evaluated=evaluated):
            return max(
                evaluated,
                key=lambda u: (round(evaluated[u][0], 11), tuple(-t for t in u)),
            )

        if math.comb(n - 1, k - 1) <= budget:
            method = "exhaustive"
            for cuts in combinations(range(1, n), k - 1):
                trial(cuts)
        else:
            method = "refined"
            trial(dp[n][1])
            trial(tuple(round(i * n / k) for i in range(1, k)))
            for i in range(1, n):
                if i not in out[-1].splits:
                    trial(tuple(sorted((*out[-1].splits, i))))
            for _ in range(2):
                best = winner()
                for j in range(k - 1):
                    start = best[j - 1] if j else 0
                    stop = best[j + 1] if j + 1 < len(best) else n
                    for cut in range(start + 1, stop):
                        trial((*best[:j], cut, *best[j + 1 :]))
                if winner() == best:
                    break
        best = winner()
        out.append(Candidate(best, *evaluated[best], method, len(evaluated)))
    require(out, "No admissible partition. Reduce the minimum background.")
    return out


class Study:
    def __init__(self, d, c):
        validate(d, c)
        self.d, self.c = d, c
        self.edges = np.linspace(c.low, c.high, c.cells + 1)
        require(np.all(np.diff(self.edges) > 0), "Increase the axis range.")
        yields = []
        flows = []
        squares = []
        for p in d.processes:
            x = p.sample.src.fields[c.field][p.selected]
            w = p.w[p.selected]
            idx = np.searchsorted(self.edges[1:-1], x, side="right")
            bins = sb.Groups(idx, c.cells)
            yy = bins.total(w)
            sq = bins.total(w * w)
            require(
                np.all(yy >= 0),
                "Negative fine-bin yield for "
                + p.name
                + ". Use fewer cells or a different range.",
            )
            require(
                not np.any((yy == 0) & (sq > 0)),
                "Cancelled fine-bin weight in "
                + p.name
                + ". Resolve it before fitting.",
            )
            yields.append(yy)
            squares.append(sq)
            flows.append((p.name, math.fsum(w[x < c.low]), math.fsum(w[x > c.high])))
        self.flows = flows
        self.yields = np.array(yields)
        self.s = self.yields[0]
        self.b = self.yields[1:].sum(axis=0)
        self.names, self.nr, self.matrix = responses(d, c, self.yields[1:])
        self.a = self.matrix.sum(axis=0)
        self.candidates = frontier(self.s, self.b, self.a, c)
        best = max(x.z for x in self.candidates)
        self.recommended = next(
            i
            for i, t in enumerate(self.candidates)
            if t.z + 1e-12 >= c.retain / 100 * best
        )
        self.recommendation = self.candidates[self.recommended].splits
        self.best = best
        self.squares = np.array(squares)
        self.pick(c.manual if c.manual is not None else self.recommendation)

    def pick(self, splits):
        """Evaluate an existing grid partition without changing event selection."""
        ss, bb, aa = [merge(v, splits) for v in [self.s, self.b, self.a]]
        require(
            np.all(bb >= self.c.minimum) and np.all(bb > 0),
            "Every fitted bin needs positive B meeting the selected minimum.",
        )
        prof = fit(ss, bb, aa)
        rates = fit(ss, bb, aa[:, : self.nr])
        known = dev(ss, bb)
        self.splits = tuple(splits)
        self.ss = ss
        self.bb = bb
        self.aa = aa
        self.count = len(ss)
        self.boundaries = self.edges[[0, *splits, self.c.cells]]
        self.prof = prof
        self.rates = rates
        self.terms = known
        self.known = math.sqrt(math.fsum(known))
        self.pre = aa @ aa.T
        self.post = aa @ prof.covariance @ aa.T
        self.mc = np.sqrt(merge(self.squares[1:].sum(axis=0), splits))
        self.unstable = bool(
            np.any(
                merge(self.yields[1:].T, splits)
                + (merge(self.matrix.transpose(1, 0, 2), splits) @ prof.theta)
                < -1e-9
            )
        )
        require(
            math.isclose(
                self.candidates[0].z, self.d.base.fit.z, rel_tol=2e-8, abs_tol=1e-8
            ),
            "One-bin check failed.",
        )
        require(
            self.d.base.fit.z - 1e-7 <= prof.z <= rates.z + 1e-7
            and rates.z <= self.known + 1e-7,
            "Inconsistent nested profile fits.",
        )


def run(d, c=None):
    try:
        with np.errstate(divide="raise", over="raise", invalid="raise"):
            return Study(d, c or default(d))
    except (ArithmeticError, np.linalg.LinAlgError) as ex:
        raise ValueError(
            "Fit outside numerical range. Review model or grouping."
        ) from ex
