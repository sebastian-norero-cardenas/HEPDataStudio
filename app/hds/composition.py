# SPDX-License-Identifier: GPL-3.0-only
"""Immutable composition edits. A Panel owns a snapshot of its chart, never a live study."""

from dataclasses import dataclass, replace

import numpy as np

from .figure_spec import text_ok
from .project import require
from .studio_data import Chart
from .studio_spec import Design

GRIDS = {"1 × 1": (1, 1), "1 × 2": (1, 2), "2 × 2": (2, 2), "2 × 3": (2, 3)}
SIZES = {
    "Journal": ((150, 98), (180, 92), (180, 148), (210, 138)),
    "Landscape": ((190, 123), (228, 113), (228, 166), (270, 162)),
    "Presentation": ((240, 135), (260, 146), (270, 185), (310, 180)),
}
LEGENDS = ("Shared", "Per panel", "Hidden")
MODES = ("Off", "Ratio", "Residual")


@dataclass(frozen=True, eq=False)
class Panel:
    chart: Chart
    design: Design
    mode: str = "Off"

    @property
    def comparable(self):
        return self.chart.page in (4, 7) and len(self.chart.layers) > 1

    def axis(self, key):
        """Use the original quantity as well as the printed label and scale."""
        c = self.chart
        s = c.source

        def definition(src, name):
            if name not in src.results:
                return ()
            from .region_io import dependencies

            deps = dependencies(src, name)
            return tuple(f for f in src.formulas if f.name in deps)

        signature = ()
        if c.page == 4:
            from .curves import units

            fields = tuple(sorted({getattr(a.trace.layer, key) for a in c.layers}))
            kinds = set()
            for layer in c.layers:
                t = layer.trace.layer
                u = units(t)
                identity = () if u is None else u[:2] if key == "x" else u[2:]
                expr = definition(t.study.src, getattr(t, key))
                if identity or expr:
                    kinds.add((identity, expr))
            signature = frozenset(kinds) if kinds else ()
        elif c.page == 18:
            cfg = c.analysis.cfg
            fields = (
                (cfg.left, cfg.right)
                if key == "x" and c.analysis.boxes
                else (cfg.ylo, cfg.yhi)
                if key == "y" and c.analysis.y is None
                else (getattr(cfg, key),)
            )
            if cfg.view == "Scatter" and getattr(cfg, "abs" + key):
                fields += ("| |",)
        elif c.page == 17:
            cfg = c.analysis.cfg
            if cfg.view in ("Box", "Violin"):
                fields = (
                    ("populations", tuple(a.name for a in c.analysis.samples))
                    if key == "x"
                    else (cfg.x,)
                )
            elif cfg.view == "Bars":
                fields = (
                    (cfg.category, tuple(c.analysis.categories))
                    if key == "x"
                    else (cfg.metric, cfg.x, cfg.weight)
                )
            else:
                fields = (
                    (cfg.x,)
                    if key == "x"
                    else (
                        cfg.view,
                        cfg.norm if cfg.view == "Histogram" else "",
                        cfg.weight,
                        tuple(c.analysis.edges) if c.analysis.edges is not None else (),
                    )
                )
        elif c.page == 12:
            mode = self.design.art.mode
            indices = (
                (0, 1)
                if mode == "Joint"
                else ((0, None) if mode == "X profile" else (1, None))
            )
            index = indices[key == "y"]
            fields = (
                "profile",
                s.fit.x,
                s.fit.model,
                c.frame.names[index] if index is not None else "q1D",
            )
        elif c.page == 11:
            spec = c.statistics.spec
            fields = (
                (spec.x,)
                if key == "x"
                else (spec.y,)
                if spec.y
                else ("yield", spec.weight, spec.edges)
            )
        elif c.page == 3:
            fields = (
                (s.hist.field,) if key == "x" else (s.hist.mode, tuple(s.hist.edges))
            )
        elif c.page == 7:
            fields = (
                (s.spec.x or "Row A",) if key == "x" else (s.spec.left, s.spec.right)
            )
        elif c.page == 8:
            fields = (getattr(s.regions, key),)
        elif c.page == 6:
            fields = (
                (s.preview_axis,) if key == "x" else (s.active_formula, s.preview_ref)
            )
        elif c.page == 5:
            fields = (s.scan.fields[getattr(s.scan, key)],)
        else:
            fields = (getattr(s, key),)
        if c.page not in (4, 7):
            signature = tuple(
                d
                for name in fields
                if isinstance(name, str) and (d := definition(s.src, name))
            )
        return (
            fields,
            signature,
            getattr(self.design, key + "label"),
            getattr(c, "log" + key),
        )


@dataclass(frozen=True)
class Page:
    grid: str = "1 × 2"
    size: str = "Landscape"
    title: str = ""
    legend: str = "Per panel"
    labels: bool = True
    share_x: bool = False
    share_y: bool = False
    font: int = 8
    dpi: int = 300

    @property
    def shape(self):
        return GRIDS[self.grid]

    @property
    def capacity(self):
        r, c = self.shape
        return r * c

    @property
    def mm(self):
        return SIZES[self.size][list(GRIDS).index(self.grid)]


@dataclass(frozen=True)
class Composition:
    panels: tuple[Panel, ...]
    page: Page = Page()

    def check(self):
        p = self.page
        require(
            p.grid in GRIDS and p.size in SIZES and p.legend in LEGENDS,
            "Unsupported page settings.",
        )
        require(
            type(p.font) is int
            and 6 <= p.font <= 12
            and type(p.dpi) is int
            and p.dpi in (150, 240, 300, 600)
        )
        require(all(type(flag) is bool for flag in (p.labels, p.share_x, p.share_y)))
        text_ok(p.title, True)
        require(
            1 <= len(self.panels) <= p.capacity,
            "Choose a larger grid or remove panels first.",
        )
        for panel in self.panels:
            require(
                panel.mode in MODES and (panel.mode == "Off" or panel.comparable),
                "Lower plots require Curves with two visible series or Match.",
            )
            panel.design.validate(panel.chart)
        for k, shared in (("x", p.share_x), ("y", p.share_y)):
            if shared:
                ref = self.panels[0].axis(k)
                require(
                    all(t.axis(k) == ref for t in self.panels),
                    f"Shared {k.upper()} needs the same fields, labels and scale in every panel.",
                )
        return self

    def put(self, item, index=None):
        parts = list(self.panels)
        p = self.page
        if index is None:
            require(
                len(parts) < 6, "Six panels already in use. Replace the selected panel."
            )
            parts.append(item)
            if len(parts) > p.capacity:
                p = replace(
                    p,
                    grid=next(k for k, (r, c) in GRIDS.items() if r * c >= len(parts)),
                )
        else:
            parts[index] = item
        return Composition(tuple(parts), p).check()


@dataclass(frozen=True)
class Comparison:
    index: int
    ref: int
    x: np.ndarray
    y: np.ndarray
    rows: np.ndarray
    refrows: np.ndarray
    value: np.ndarray
    state: np.ndarray
    reference: np.ndarray


def comparisons(panel):
    """Only non-reference series are drawn. Keep failures as gaps with audit codes."""
    if panel.mode == "Off":
        return []
    c = panel.chart
    match = c.page == 7
    j = (
        0
        if match
        else next(i for i, a in enumerate(c.layers) if a.trace.layer is c.source.ref)
    )
    ref = c.layers[j]
    result = []
    for i, a in enumerate(c.layers):
        if i == j:
            continue
        n = len(a.x)
        if match:
            rr = ref.rows
            ry = ref.y
            state = np.full(n, "ok", object)
        else:
            t = a.trace
            r = ref.trace
            rr = np.full(n, -1, int)
            ry = np.full(n, np.nan)
            state = t.status[t.order].copy()
            for k, x in enumerate(a.x):
                m = r.matched.get(x)
                if m is not None:
                    rr[k] = r.rows[m]
                    if r.valid[m]:
                        ry[k] = r.y[m]
            # Zero denominators and ratio overflow do not disqualify a subtraction.
            state[np.isin(state, ["zero_reference", "out_of_range"])] = "ok"
        with np.errstate(all="ignore"):
            if panel.mode == "Ratio":
                state[(state == "ok") & (ry == 0)] = "zero_reference"
                y = np.divide(a.y, ry)
                state[(state == "ok") & (y == 0) & (a.y != 0)] = "out_of_range"
            else:
                y = np.subtract(a.y, ry)
        state[(state == "ok") & ~np.isfinite(y)] = "out_of_range"
        y[state != "ok"] = np.nan
        result.append(Comparison(i, j, a.x, a.y, a.rows, rr, y, state, ry))
    return result
