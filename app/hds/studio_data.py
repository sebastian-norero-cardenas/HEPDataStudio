# SPDX-License-Identifier: GPL-3.0-only
"""Read-only chart inputs in physical coordinates. Source row ids are zero-based in memory."""

from dataclasses import dataclass

import numpy as np

from .curves import evaluate
from .figure_spec import check_band, intervals
from .observable_plot import mask
from .region_plot import project
from .regions import LABELS, Flow
from .scans import Analysis
from .spectrum import measure

VIEWS = {
    17: "Distributions",
    18: "Relationships",
    12: "Inference",
    11: "Statistics",
    0: "Scatter",
    3: "Histogram",
    4: "Curves",
    5: "Scans",
    6: "Observables",
    7: "Match",
    8: "Regions",
}


@dataclass(frozen=True)
class Layer:
    label: str
    x: np.ndarray
    y: np.ndarray
    rows: np.ndarray
    z: np.ndarray | None = None
    ratio: np.ndarray | None = None
    trace: object = None
    paired: np.ndarray | None = None
    edges: np.ndarray | None = None


@dataclass(frozen=True)
class Grid:
    x: np.ndarray
    y: np.ndarray
    counts: np.ndarray
    scope: str


@dataclass
class Chart:
    page: int
    source: object
    title: str
    xlabel: str
    ylabel: str
    layers: list[Layer]
    logx: bool = False
    logy: bool = False
    colorlabel: str = ""
    ratio_label: str = ""
    grid: Grid | None = None
    split: str | None = None
    view: tuple | None = None
    links: tuple | None = None
    statistics: object = None
    frame: object = None
    analysis: object = None

    @property
    def has_pulls(self):
        return (
            self.statistics is not None
            and self.statistics.fitted
            and self.statistics.spec.pulls
        )

    def __post_init__(self):
        # These immutable inputs must follow edits in the source views, including renamed regions.
        if self.page in (17, 18):
            self.key = self.analysis.cfg
        elif self.page == 12:
            self.key = self.frame.seal
        elif self.page == 11:
            self.key = self.statistics.spec
        elif self.page == 8:
            self.key = self.source.regions.region
        elif self.page == 4:
            b = self.source
            self.key = (
                b.paper,
                tuple(b.guides),
                b.grid,
                tuple(
                    (a.name, a.marker, a.line, a.color, a.errors) for a in b.visible()
                ),
            )
        elif self.page == 3:
            self.key = self.source.hist
        elif self.page == 5:
            self.key = self.source.scan
        else:
            self.key = None

    @property
    def kind(self):
        return VIEWS[self.page]

    @property
    def points(self):
        return sum(len(layer.x) for layer in self.layers)

    @property
    def fingerprint(self):
        """Cosmetic history is per source, fields, population names and scale."""
        return (
            self.page,
            self.key,
            self.split,
            self.title,
            self.xlabel,
            self.ylabel,
            self.logx,
            self.logy,
            self.colorlabel,
            self.ratio_label,
            tuple(a.label for a in self.layers),
        )

    def check(self):
        if not self.points and self.grid is None:
            raise ValueError(
                f"No drawable values. Review {self.kind} fields, filters and scales."
            )
        if self.page == 17:
            return self
        for layer in self.layers:
            for col in (layer.x, layer.y):
                if not np.isfinite(col).all():
                    raise ValueError("Only finite coordinates can be drawn.")
                nz = np.abs(col[col != 0])
                if nz.size and (nz.max() > 1e280 or nz.min() < 1e-270):
                    raise ValueError(
                        "Rescale extreme coordinates in Observables first."
                    )
        return self


def scatter(s, split):
    ids = s.drawn
    x, y = s.src.values(s.x), s.src.values(s.y)
    if split is None:
        z = s.src.values(s.color)[ids] if s.color else None
        layers = [Layer("Selected", x[ids], y[ids], ids, z)]
    else:
        if s.color or split not in s.src.raw.columns:
            raise ValueError(
                "For categories, set Scatter colour to a single colour first."
            )
        col = s.src.raw[split]
        keys = col.unique(maintain_order=True).to_list()
        if not 1 <= len(keys) <= 12:
            raise ValueError("Choose a field with at most 12 categories.")
        layers = []
        for key in keys:
            take = ids[(col == key).to_numpy()[ids]]
            layers.append(Layer(key or "(blank)", x[take], y[take], take))
    return Chart(
        0,
        s,
        s.src.path.stem,
        s.label(s.x),
        s.label(s.y),
        layers,
        s.logx,
        s.logy,
        s.label(s.color) if s.color else "",
        split=split,
        view=s.view,
    )


def prepare(page, src, split=None):
    if page != 0 and split is not None:
        raise ValueError("Categories require Scatter.")
    return adapt(page, src, split).check()


def adapt(page, s, split):
    if page == 18:
        from .relationships import calculate

        r = calculate(s, s.relationship)
        layers = [
            Layer(
                a.name,
                r.x[a.shown],
                r.y[a.shown] if r.y is not None else np.array([]),
                a.shown,
                r.z[a.shown] if r.z is not None else None,
            )
            for a in r.groups
        ]
        return Chart(
            18,
            s,
            r.cfg.title,
            *r.labels,
            layers,
            r.cfg.logx,
            r.cfg.logy,
            r.cfg.color if r.z is not None else "",
            analysis=r,
        )
    if page == 17:
        from .distribution_plot import ordinate
        from .distributions import calculate

        r = calculate(s, s.distribution)
        c = r.cfg
        layers = []
        for a in r.samples:
            # Keep actual input membership, not an invented row per density ordinate.
            layers.append(Layer(a.name, a.x, np.array([]), a.ids))
        shapes = c.view in ("Box", "Violin")
        bars = c.view == "Bars"
        obs = c.xlabel or c.x
        return Chart(
            17,
            s,
            c.title,
            "" if shapes else (c.category or "Population") if bars else obs,
            obs if shapes else ordinate(c),
            layers,
            c.logx and not (shapes or bars),
            c.logy and c.view == "Histogram",
            analysis=r,
        )
    if page == 12:
        from .press import chart

        return chart(s)
    if page == 11:
        from .stat_plot import chart_for

        return chart_for(s)
    if page == 0:
        return scatter(s, split)
    if page == 3:
        d = measure(s)
        edges = np.array(d.spec.edges)
        if not d.n:
            raise ValueError("No rows in the chosen histogram range.")
        layer = Layer(
            d.spec.mode,
            edges[:-1] + np.diff(edges) * 0.5,
            d.heights,
            np.array([], int),
            edges=edges,
        )
        return Chart(
            page,
            s,
            s.src.path.stem,
            s.label(d.spec.field),
            d.spec.mode,
            [layer],
            False,
            d.spec.log_y,
        )
    if page == 4:
        layers = []
        for t in evaluate(s):
            check_band(t, intervals(t, s))
            j = t.order
            layers.append(
                Layer(
                    t.layer.legend or t.layer.name,
                    t.x[j],
                    t.y[j],
                    t.rows[j],
                    ratio=t.ratios[j] if s.ratios else None,
                    trace=t,
                )
            )
        return Chart(
            page,
            s,
            s.title,
            s.xlabel,
            s.ylabel,
            layers,
            s.logx,
            s.logy,
            ratio_label="Y / ref." if s.ratios else "",
            view=s.view,
        )
    if page == 5:
        a = Analysis(s)
        layers = []
        x, y = a.x.raw, a.y.raw
        grid = None
        if a.spec.projection == "Density" and len(a.rows):
            grid = Grid(a.x.edges, a.y.edges, a.density, "All drawable rows")
        other = a.rows[~a.keep[a.rows]]
        if len(other) and grid is None:
            layers.append(Layer("Other rows", x[other], y[other], other))
        if len(a.chosen) and (grid is None or len(a.ids) < s.src.size):
            layers.append(Layer("Selected", x[a.chosen], y[a.chosen], a.chosen))
        return Chart(
            page,
            s,
            s.src.path.stem,
            a.x.label,
            a.y.label,
            layers,
            a.x.log,
            a.y.log,
            grid=grid,
        )
    if page == 6:
        if not s.active_formula:
            raise ValueError("Apply or select an observable first.")
        x, y, ok = mask(s)
        sel = np.zeros(len(x), bool)
        sel[s.ids] = True
        layers = []
        if s.preview_ref:
            ref = s.src.values(s.preview_ref)
            m = ok & np.isfinite(ref)
            if s.preview_log:
                m &= ref > 0
            j = np.flatnonzero(m)
            layers.append(Layer(s.preview_ref, x[j], ref[j], j))
        for name, subset in (("Other rows", ~sel), ("Selected", sel)):
            j = np.flatnonzero(ok & subset)
            if j.size:
                layers.append(Layer(name, x[j], y[j], j))
        return Chart(
            page,
            s,
            s.src.path.stem,
            s.label(s.preview_axis),
            s.label(s.active_formula),
            layers,
            False,
            s.preview_log,
            links=(x[m], ref[m], y[m]) if s.preview_ref else None,
        )
    if page == 7:
        if s is None or s.conflicts or not s.compare:
            raise ValueError("Resolve Match keys and select both comparison fields.")
        j = np.flatnonzero(s.show)
        a = Layer("A · " + s.spec.left, s.x[j], s.left[j], s.ia[j], paired=s.ib[j])
        b = Layer(
            "B · " + s.spec.right,
            s.x[j],
            s.right[j],
            s.ib[j],
            ratio=s.ratio[j],
            paired=s.ia[j],
        )
        return Chart(
            page,
            s,
            "Matched values",
            s.spec.x or "Source row A",
            "A, B",
            [a, b],
            False,
            s.spec.log,
            ratio_label="B / A",
            links=(s.x[j], s.left[j], s.right[j]),
        )
    if page == 8:
        b = s.regions
        f = Flow(s.src, b.region)
        _, _, ok, msg = project(s)
        if msg:
            raise ValueError(msg)
        x, y = s.src.values(b.x), s.src.values(b.y)
        layers = []
        for i, name in enumerate(LABELS):
            ids = np.flatnonzero((f.code == i) & ok)
            layers.append(Layer(name, x[ids], y[ids], ids))
        return Chart(
            page, s, b.region.name, s.label(b.x), s.label(b.y), layers, b.logx, b.logy
        )
    raise ValueError("Unknown chart source.")


def grid_for(c, bins):
    """A density projection keeps the exact Scan edges. Otherwise one vote per displayed record."""
    if c.grid is not None:
        return c.grid
    if c.page not in (0, 5, 8):
        raise ValueError("Contours require Scatter, Regions or a Scan projection.")
    x, y = (np.concatenate([getattr(a, k) for a in c.layers]) for k in ("x", "y"))

    def edges(v, log):
        lo, hi = v.min(), v.max()
        if lo == hi:
            raise ValueError("Contours need a nonzero range on both axes.")
        e = (np.geomspace if log else np.linspace)(lo, hi, bins + 1)
        e[0], e[-1] = lo, hi
        if not (np.diff(e) > 0).all():
            raise ValueError("Reduce bin count or rescale the coordinates.")
        return e

    ex, ey = edges(x, c.logx), edges(y, c.logy)
    counts = np.histogram2d(x, y, bins=(ex, ey))[0].T.astype(np.int64)
    if int(counts.sum()) != len(x):
        raise ValueError("Density would lose source records.")
    return Grid(
        ex, ey, counts, "All drawable rows" if c.page != 0 else "Drawable selection"
    )
