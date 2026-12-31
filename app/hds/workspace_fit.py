# SPDX-License-Identifier: GPL-3.0-only
"""Independent binned Poisson solver for the Statistical Workspace Builder."""

import numpy as np
from scipy.optimize import brentq, least_squares

from .joint import residual
from .project import require
from .workspace import specification, validate


def interpolation(lo, hi):
    # Degree six, fixed value one at zero and C2 endpoint conditions.
    k = np.arange(1, 7)
    rows = []
    rhs = []
    for sign, f in ((-1, lo), (1, hi)):
        power = float(sign) ** k
        rows.extend([power, sign * k * power, k * (k - 1) * power])
        w = sign * np.log(f)
        rhs.extend([f - 1, f * w, f * w * w])
    return lo, hi, np.linalg.solve(rows, rhs)


def norm(x, coeff):
    lo, hi, a = coeff
    if x <= -1 or x >= 1:
        w = -np.log(lo) if x < 0 else np.log(hi)
        f = np.exp(x * w)
        return f, f * w
    f, g = a[-1], 0.0
    for v in a[-2::-1]:
        g = f + x * g
        f = v + x * f
    return 1 + x * f, f + x * g


def shift(x, down, up):
    if x <= -1:
        return x * down, down
    if x >= 1:
        return x * up, up
    a = (up - down) / 16.0
    b = (up + down) * 0.5
    t = x * x
    return x * b + t * (15 - 10 * t + 3 * t * t) * a, b + x * (
        30 - 40 * t + 18 * t * t
    ) * a


class Engine:
    def __init__(self, book):
        types = validate(book)
        self.book = book
        self.regions = sorted(
            book["regions"], key=lambda r: (r["role"] == "VR", r["name"])
        )
        self.n = sum(len(r["observed"]) for r in self.regions if r["role"] != "VR")
        self.y = np.concatenate([r["observed"] for r in self.regions]).astype(float)
        self.pos = {}
        self.spans = {}
        stats = {}
        fitted = set()
        cursor = 0
        for r in self.regions:
            n = len(r["observed"])
            self.spans[r["name"]] = slice(cursor, cursor + n)
            cursor += n
            for s in r["samples"]:
                for m in s["modifiers"]:
                    key = m["name"]
                    if r["role"] != "VR":
                        fitted.add(key)
                    if m["type"] in ("shapesys", "staterror"):
                        a, b = stats.setdefault(key, (np.zeros(n), np.zeros(n)))
                        a += s["data"]
                        b += np.square(m["data"])
        self.fitted = fitted
        self.names = []
        self.types = []
        coords = []
        overrides = {p["name"]: p for p in book["parameters"]}
        for k in sorted(types, key=lambda t: (t not in fitted, t)):
            kind = types[k]
            self.pos[k] = len(coords)
            if kind == "normfactor":
                m = overrides.get(k, {})
                coords.append(
                    (
                        m.get("inits", [1.0])[0],
                        *m.get("bounds", [[0.0, 10.0]])[0],
                        m.get("fixed", False),
                        0.0,
                        0.0,
                    )
                )
            elif kind in ("normsys", "histosys"):
                coords.append((0.0, -5, 5, False, 1.0, 0.0))
            else:
                a, b = stats[k]
                rel = np.divide(np.sqrt(b), a, out=np.zeros_like(a), where=a > 0)
                for v in rel:
                    coords.append(
                        (
                            1.0,
                            1.0e-10,
                            10.0,
                            not v,
                            v if kind == "staterror" else 0.0,
                            1.0 / v**2 if v and kind == "shapesys" else 0.0,
                        )
                    )
            count = len(coords) - self.pos[k]
            self.names.extend(
                [f"{k}[{i + 1}]" if k in stats else k for i in range(count)]
            )
            self.types.extend([kind] * count)
        self.init, self.lo, self.hi, fixed, self.gauss, self.tau = np.asarray(
            coords, float
        ).T
        self.gaussian_data = self.init.copy()
        self.poisson_data = self.tau.copy()
        self.active = np.flatnonzero(fixed == 0)
        self.poi = self.pos[book["poi"]]
        self.g = np.flatnonzero(self.gauss > 0)
        self.u = np.flatnonzero(self.tau > 0)
        self.items = []
        for r in self.regions:
            for s in r["samples"]:
                data = np.array(s["data"], float)
                operations = []
                for m in s["modifiers"]:
                    k, t, v = m["name"], m["type"], m["data"]
                    if t == "normsys":
                        v = interpolation(v["lo"], v["hi"])
                    if t == "histosys":
                        v = (data - v["lo_data"], v["hi_data"] - data)
                    operations.append((t, self.pos[k], v))
                self.items.append(
                    (
                        r["name"],
                        s["name"],
                        data,
                        sorted(operations, key=lambda z: z[0] != "histosys"),
                    )
                )
        self.unit = np.eye(len(coords))
        self.constraints = np.vstack(
            (self.unit[self.g] / self.gauss[self.g, None], self.unit[self.u])
        )

    def eval(self, p):
        y = np.zeros(len(self.y))
        J = np.zeros((len(y), len(p)))
        parts = {}
        for r, k, nominal, ops in self.items:
            a = nominal.copy()
            g = np.zeros((len(a), len(p)))
            for t, i, val in ops:
                if t == "histosys":
                    v, d = shift(p[i], *val)
                    a += v
                    g[:, i] += d
                elif t in ("normsys", "normfactor"):
                    v, d = norm(p[i], val) if t == "normsys" else (p[i], 1.0)
                    g *= v
                    g[:, i] += a * d
                    a *= v
                else:
                    ii = np.arange(len(a))
                    v = p[i + ii]
                    g *= v[:, None]
                    g[ii, i + ii] += a
                    a *= v
            parts[r, k] = a
            y[self.spans[r]] += a
            J[self.spans[r]] += g
        return y, J, parts

    def objective(self, p):
        y, J, _ = self.eval(p)
        m = y[: self.n]
        r, der = residual(self.y[: self.n], np.maximum(1.0e-13, m))
        # Continue below the physical domain for trial steps only.
        bad = m < 1.0e-13
        r[bad] += der[bad] * (m[bad] - 1.0e-13)
        r1 = (p[self.g] - self.gaussian_data[self.g]) / self.gauss[self.g]
        u = self.u
        r2, f = residual(self.poisson_data[u], self.tau[u] * p[u])
        G = self.constraints.copy()
        if len(u):
            G[-len(u) :] *= (f * self.tau[u])[:, None]
        return np.r_[r, r1, r2], np.vstack([der[:, None] * J[: self.n], G])

    def solve(self, mu=None, start=None):
        p = self.init.copy() if start is None else start.copy()
        idx = self.active
        if mu is not None:
            p[self.poi] = mu
            idx = idx[idx != self.poi]
        if len(idx):
            # TRF sets its initial trust radius from the starting vector. A profile
            # can leave only zero-centred nuisances at machine epsilon. Translate
            # the coordinates to keep a finite initial scale without changing the
            # physical start, domain, objective or derivative.
            x0 = p[idx]
            shift = float(np.linalg.norm(x0, ord=np.inf) < 0.5)
            lower, upper = self.lo[idx], self.hi[idx]

            def assign(v):
                p[idx] = np.clip(v - shift, lower, upper) if shift else v

            def cost(v):
                assign(v)
                return self.objective(p)

            opt = least_squares(
                lambda v: cost(v)[0],
                x0 + shift,
                jac=lambda v: cost(v)[1][:, idx],
                bounds=(lower + shift, upper + shift),
                x_scale="jac",
                ftol=1.0e-11,
                xtol=1.0e-11,
                gtol=1.0e-10,
                max_nfev=220,
            )
            require(opt.success, "No convergence. Check the free rates and the data.")
            assign(opt.x)
        m, _, parts = self.eval(p)
        require(
            np.all(m[: self.n] >= 0)
            and not np.any((m[: self.n] <= 0) & (self.y[: self.n] > 0))
            and all(
                a.min() >= -1.0e-7
                for (r, _), a in parts.items()
                if self.spans[r].start < self.n
            ),
            "Nonphysical fitted yields. Check template variations.",
        )
        r, _ = self.objective(p)
        return p, float(r @ r)

    def covariance(self, p, y, J):
        a = self.active
        Z = J[: self.n, a] / np.sqrt(np.maximum(1.0e-9, y[: self.n, None]))
        F = Z.T @ Z
        precision = np.divide(
            1.0, self.gauss**2, out=np.zeros_like(p), where=self.gauss > 0
        )
        precision[self.u] = self.tau[self.u] / p[self.u]
        F += np.diag(precision[a])
        s = F.diagonal() ** 0.5
        require(
            s.min() > 1.0e-10 and np.linalg.eigvalsh(F / np.outer(s, s))[0] > 1.0e-10,
            "The free parameters cannot be separated. Constrain a rate or add a control.",
        )
        V = np.zeros((len(p), len(p)))
        V[np.ix_(a, a)] = np.linalg.inv(F)
        return V


class Study:
    def __init__(self, book, raw=None, step=lambda i, n: None):
        from .workspace import identity, ingest

        self.book = book
        self.events = None
        self.raw = raw
        if raw is not None:
            orig, self.events = ingest(raw)
            require(
                identity(book) == identity(orig),
                "The event ledger does not describe these yields.",
            )
        e = self.e = Engine(book)
        self.spec = specification(book)
        step(1, 40)
        self.pre, _, self.before = e.eval(e.init)
        self.best, self.cost = e.solve()
        self.mu = float(self.best[e.poi])
        self.post, J, self.after = e.eval(self.best)
        require(
            all(a.min() >= -1e-7 for a in self.after.values()),
            "A validation process has negative yield.",
        )
        self.V = e.covariance(self.best, self.post, J)
        self.sd = np.sqrt(self.V.diagonal())
        self.prediction = J @ self.V @ J.T
        self.band = np.sqrt(np.maximum(0.0, self.prediction.diagonal()))
        self.bound = bool(
            np.any(np.minimum(self.best - e.lo, e.hi - self.best)[e.active] < 1e-5)
        )
        self.profile(step)
        self.compare(step)
        step(40, 40)

    def profile(self, step):
        e = self.e
        center = self.mu
        sd = max(self.sd[e.poi], 1.0e-6)
        a, b = e.lo[e.poi], e.hi[e.poi]
        cache = {center: (0.0, self.best)}

        def q(x):
            if x not in cache:
                p, f = e.solve(x, self.best)
                require(
                    f >= self.cost - 1.0e-5,
                    "Profile has a lower minimum. Review free scales.",
                )
                cache[x] = max(0.0, f - self.cost), p
            return cache[x][0]

        def edge(limit, sign):
            x = center
            gap = sd
            for _ in range(30):
                x = np.clip(center + sign * gap, a, b)
                if q(x) >= 1:
                    return brentq(
                        lambda v: q(v) - 1, min(x, center), max(x, center), xtol=1.0e-8
                    ), False
                if x == limit:
                    return limit, True
                gap *= 2.0
            raise ValueError("Profile crossing unavailable.")

        self.low, self.left = edge(a, -1)
        self.high, self.right = edge(b, 1)
        grid = np.unique(
            np.r_[
                np.linspace(max(a, center - 3 * sd), center, 10),
                np.linspace(center, min(b, center + 3 * sd), 10),
                self.low,
                self.high,
            ]
        )
        self.scan = []
        for i, v in enumerate(grid):
            step(i + 3, 40)
            self.scan.append([v, q(v)])
        self.scan = np.array(self.scan)
        self.profile_points = cache

    def compare(self, step):
        from .workspace_reference import compare

        self.audit = compare(self, step)
