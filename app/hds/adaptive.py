# SPDX-License-Identifier: GPL-3.0-only
"""Two-dimensional experimental designs. Only measured endpoints carry decisions."""

from dataclasses import dataclass
from itertools import combinations, pairwise
from math import exp, hypot, isfinite, log

import numpy as np
from scipy.spatial import Delaunay, QhullError, cKDTree

from .project import require
from .robustness import Evaluation
from .robustness import default as robust_default

VIEWS = ("Map", "Coverage", "Queue", "Budget")
STRATEGIES = ("Balanced", "Boundary", "Coverage")
MESHES = ("Grid", "Scattered")
ALL = "All active"
NOM = "Nominal"
LIMIT = 20000
COST_LIMIT = 256


@dataclass(frozen=True)
class Recipe:
    x: str
    y: str
    metric: str = ""
    target: float = 1.0
    logx: bool = False
    logy: bool = False
    mesh: str = "Grid"
    max_link: float = 0.35
    strategy: str = "Balanced"
    budget: int = 16
    scenario: str = ALL
    view: str = "Map"
    rank: int = 1

    def check(self, s):
        names = s.src.numeric.columns
        require(
            self.x in names and self.y in names and self.x != self.y,
            "Select two distinct numeric input axes.",
        )
        require(
            self.mesh in MESHES and self.strategy in STRATEGIES and self.view in VIEWS
        )
        require(type(self.logx) is bool and type(self.logy) is bool)
        require(
            type(self.budget) is int
            and 1 <= self.budget <= COST_LIMIT
            and type(self.rank) is int
            and 1 <= self.rank <= COST_LIMIT
        )
        require(type(self.max_link) in (int, float) and 0.01 <= self.max_link <= 1.42)
        require(type(self.target) in (int, float) and isfinite(self.target))
        if linked(s):
            require(
                not self.metric and self.target == 1.0,
                "Use the decisions defined in Robustness.",
            )
        else:
            require(
                self.metric in names and self.metric not in (self.x, self.y),
                "Choose a response column different from both input axes.",
            )
            require(self.scenario == NOM)
        return self


def linked(s):
    return s.xe is not None or bool(s.constraints and s.constraints.tests)


def initial(s):
    names = s.src.numeric.columns
    require(len(names) >= 2, "Choose a study with two numeric axes.")
    keys = [k for k in names if k.startswith("input.")]
    if linked(s):
        p = s.robustness or robust_default(s)
        x, y = keys[:2] if len(keys) > 1 else (p.px, p.py)
        return Recipe(x, y, logx=p.logx, logy=p.logy)
    x, y = names[:2]
    metric = next(
        (k for k in ("response", "ratio", "score", "R9") if k in names[2:]),
        names[2] if len(names) >= 3 else "",
    )
    return Recipe(x, y, metric, scenario=NOM)


def midpoint(a, b, logarithmic):
    if a == b:
        return a
    return exp((log(a) + log(b)) * 0.5) if logarithmic else 0.5 * a + 0.5 * b


@dataclass(frozen=True)
class Site:
    kind: str
    parents: tuple
    point: tuple
    uv: tuple
    span: float
    codes: tuple
    weight: float
    distance: float


def normal(values, logarithmic):
    lo, hi = float(min(values)), float(max(values))
    require(lo < hi, "Both axes need at least two distinct coordinates.")
    if logarithmic:
        require(lo > 0, "Log axes require strictly positive coordinates.")
        values = np.log(values)
    span = float(values.max()) - float(values.min())
    require(
        span > 0 and isfinite(span), "Reduce the coordinate range or change the scale."
    )
    return (values - values.min()) / span


def grid_structure(coords, all_positions):
    idx = {tuple(xy): j for j, xy in enumerate(coords)}
    levels = [np.unique(col[np.isfinite(col)]) for col in all_positions.T]
    step = [dict(pairwise(a)) for a in levels]
    pairs = []
    cells = []
    for i, (x, y) in enumerate(coords):
        x2 = step[0].get(x)
        y2 = step[1].get(y)
        j, k, m = (idx.get(key) for key in ((x2, y), (x, y2), (x2, y2)))
        if j is not None:
            pairs.append((i, j))
        if k is not None:
            pairs.append((i, k))
        if None not in (j, k, m):
            cells.append((i, j, m, k))
    return pairs, cells


def mesh_structure(uv, limit):
    require(len(uv) >= 3, "Scattered mode needs at least three non-collinear points.")
    order = np.lexsort((uv[:, 1], uv[:, 0]))
    try:
        mesh = Delaunay(uv[order])
    except QhullError as err:
        raise ValueError(
            "The samples do not span a plane. Check the axes or choose Grid."
        ) from err
    require(not len(mesh.coplanar), "Some points are indistinguishable at this scale.")
    pairs = set()
    cells = []
    for tri in mesh.simplices:
        ids = tuple(sorted(map(int, order[tri])))
        edges = list(combinations(ids, 2))
        if all(hypot(*(uv[i] - uv[j])) <= limit for i, j in edges):
            cells.append(ids)
            pairs.update(edges)
    return sorted(pairs), cells


class Design:
    def __init__(self, s, p):
        self.p = p.check(s)
        self.s = s
        self.rows = s.ids.copy()
        n = len(self.rows)
        require(3 <= n <= LIMIT, "Select 3 to 20,000 rows in Scans.")
        positions = np.column_stack([s.src.values(k) for k in (p.x, p.y)]).astype(float)
        self.xy = positions[self.rows]
        require(
            np.isfinite(self.xy).all(),
            "Filter out missing or non-finite coordinates in Scans.",
        )
        self.fixed = {}
        require(
            not p.metric.startswith("input."),
            "Select an output column as the response.",
        )
        for name in s.src.raw.columns:
            if name.startswith("input.") and name not in (p.x, p.y):
                require(
                    name in s.src.numeric.columns,
                    "Select a numeric two-parameter scan.",
                )
                v = s.src.values(name)[self.rows]
                require(
                    np.isfinite(v).all() and np.all(v == v[0]),
                    f"Fix {name} to one value in Scans before projecting.",
                )
                self.fixed[name] = float(v[0])
        self.uv = np.column_stack(
            [normal(col, lg) for col, lg in zip(self.xy.T, (p.logx, p.logy))]
        )
        require(
            len(np.unique(self.uv, axis=0)) == n,
            "Repeated coordinates. Fix other parameters or remove duplicates before planning.",
        )
        self.e = None
        if linked(s):
            e = self.e = Evaluation(s, s.robustness or robust_default(s))
            self.options = (
                ALL,
                NOM,
                *[
                    code
                    for code, use in zip(e.codes, e.active)
                    if use and code != e.nominal
                ],
            )
            require(
                p.scenario in self.options,
                "Choose a scenario available in the active Robustness design.",
            )
            self.codes = (
                tuple(code for code, use in zip(e.codes, e.active) if use)
                if p.scenario == ALL
                else (e.nominal if p.scenario == NOM else p.scenario,)
            )
            cols = [e.codes.index(code) for code in self.codes]
            self.values = e.ratios[:, cols]
            self.above = e.out[:, cols]
            self.review = e.review.copy()
            self.focus = self.codes.index(e.nominal) if e.nominal in self.codes else 0
            self.title = (
                "Xe response" if e.xe else "SI limits" if e.native else "Upper limits"
            )
        else:
            self.title = "CSV threshold"
            self.codes = (NOM,)
            self.options = (NOM,)
            self.focus = 0
            self.values = s.src.values(p.metric)[self.rows, None].astype(float)
            self.review = ~np.isfinite(self.values[:, 0])
            self.above = self.values > p.target
        self.status = np.where(
            self.review,
            3,
            np.where(self.above.all(axis=1), 2, np.where(self.above.any(axis=1), 1, 0)),
        )
        edges, cells = (
            grid_structure(self.xy, positions)
            if p.mesh == "Grid"
            else mesh_structure(self.uv, p.max_link)
        )
        self.edge_count = len(edges)
        self.blocked = 0
        self.uncertain = 0
        self.cell_count = len(cells)
        self.edges = []
        self.cells = []
        self.tree = cKDTree(self.uv)
        # Exclude even coordinates hidden by a study filter.
        self.previous = {tuple(r) for r in positions if np.isfinite(r).all()}
        self.measured = frozenset(self.previous)
        candidates = []
        for i, j in edges:
            if self.review[i] or self.review[j]:
                self.blocked += 1
                continue
            diff = np.flatnonzero(self.above[i] != self.above[j])
            if not len(diff):
                continue
            length = hypot(*(self.uv[i] - self.uv[j]))
            codes = tuple(self.codes[k] for k in diff)
            candidates.append(("Boundary", (i, j), length, codes))
        for ids in cells:
            if any(self.review[i] for i in ids):
                self.uncertain += 1
                continue
            candidates.append(("Coverage", ids, 0.0, ()))
        self.duplicates = 0
        if candidates:
            centres = np.array(
                [np.mean(self.uv[list(ids)], axis=0) for _, ids, _, _ in candidates]
            )
            radii = self.tree.query(centres)[0]
            for (kind, ids, span, codes), centre, distance in zip(
                candidates, centres, radii
            ):
                vertices = self.xy[list(ids)]
                if len(ids) == 3:
                    pt = tuple(
                        float(
                            exp(sum(map(log, col)) / 3)
                            if lg
                            else sum(float(x) / 3 for x in col)
                        )
                        if min(col) != max(col)
                        else float(col[0])
                        for col, lg in zip(vertices.T, (p.logx, p.logy))
                    )
                else:
                    pt = tuple(
                        midpoint(float(min(col)), float(max(col)), lg)
                        for col, lg in zip(vertices.T, (p.logx, p.logy))
                    )
                if (
                    distance < 1e-12
                    or pt in self.previous
                    or not all(
                        isfinite(k) and (a == k == b if a == b else a < k < b)
                        for k, a, b in zip(pt, vertices.min(0), vertices.max(0))
                    )
                ):
                    self.duplicates += 1
                    continue
                self.previous.add(pt)
                if kind == "Boundary":
                    weight = span * len(codes) / len(self.codes)
                else:
                    weight = distance
                obj = Site(
                    kind,
                    ids,
                    pt,
                    tuple(map(float, centre)),
                    span,
                    codes,
                    float(weight),
                    float(distance),
                )
                (self.edges if codes else self.cells).append(obj)
        for pool in (self.edges, self.cells):
            pool.sort(key=lambda t: (-round(t.weight, 13), t.point))
        self.queue = self.allocate()
        self.total = sum(len(t.codes) for t in self.edges)
        self.chosen = sum(len(t.codes) for t in self.queue)
        self.worst = max([t.distance for t in self.cells], default=0.0)

    def allocate(self):
        # A deterministic prefix for every budget, including mixed campaigns.
        result = []
        pools = [self.edges, self.cells]
        distances = [np.full(len(pool), np.inf) for pool in pools]
        points = [np.array([t.uv for t in pool]).reshape(-1, 2) for pool in pools]
        weights = [np.array([t.weight for t in pool]) for pool in pools]
        used = [np.zeros(len(pool), dtype=bool) for pool in pools]
        for rank in range(1, self.p.budget + 1):
            if self.p.strategy == "Balanced":
                primary = int(rank % 4 == 0)
                sources = [primary, 1 - primary]
            else:
                sources = [int(self.p.strategy == "Coverage")]
            group = next((i for i in sources if not used[i].all()), None)
            if group is None:
                break
            w = weights[group]
            gap = distances[group]
            # Boundary priority keeps a floor for clustered crossings.
            score = (
                w * (0.7 + 0.3 * np.minimum(1, gap / 0.18))
                if group == 0
                else np.minimum(w, gap) * (0.7 + 0.3 * np.minimum(1, gap / 1.4143))
            )
            allowed = (~used[group]) & (gap > 1e-12)
            if not allowed.any():
                break
            j = int(np.argmax(np.where(allowed, np.round(score, 13), -1.0)))
            selected = pools[group][j]
            result.append(selected)
            used[group][j] = True
            for g in range(2):
                delta = points[g] - selected.uv
                distances[g] = np.minimum(
                    distances[g], np.hypot(delta[:, 0], delta[:, 1])
                )
                used[g] |= distances[g] <= 1e-12
        return result

    def sources(self, site):
        return tuple(int(self.rows[i]) + 1 for i in site.parents)

    def audit(self):
        from .constraint_io import encode, sha

        def item(t):
            return [t.kind, self.sources(t), t.point, t.codes]

        return {
            "rows": len(self.rows),
            "review": int(self.review.sum()),
            "edges": len(self.edges),
            "blocked": self.blocked,
            "coverage": len(self.cells),
            "unresolved": self.uncertain,
            "collapsed": self.duplicates,
            "decisions": sha(
                self.status.astype("u1").tobytes() + self.above.astype("u1").tobytes()
            ),
            "targeted": self.chosen,
            "crossings": self.total,
            "codes": self.codes,
            "candidates": sha(encode([item(t) for t in self.edges + self.cells])),
            "batch": [item(t) for t in self.queue],
        }
