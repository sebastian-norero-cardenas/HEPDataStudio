# SPDX-License-Identifier: GPL-3.0-only
"""Declarative print styling. A portable template never changes physical fields or cuts."""

import itertools
import re
from dataclasses import asdict, dataclass, replace
from dataclasses import field as datafield

from .curves import LINES, MARKERS
from .data import number as threshold
from .figure_spec import Guide, Paper, number, text_ok, validate_design
from .press import Art, unpack
from .studio_data import grid_for

PALETTES = {
    "Meridian": ("#087e82", "#7756cc", "#de6930", "#b33865", "#2860b5", "#ad8106"),
    "Okabe–Ito": (
        "#0072b2",
        "#d55e00",
        "#009e73",
        "#cc79a7",
        "#e69f00",
        "#56b4e9",
        "#000000",
        "#f0e442",
    ),
    "Petal": ("#6646be", "#db4468", "#047ca7", "#f39c28", "#577545", "#993865"),
    "Atlantic": ("#0c3763", "#0e83c0", "#29856c", "#5b6292", "#b34f3a", "#9458a2"),
    "Graphite": ("#172337", "#53657e", "#8893a0", "#364252", "#697477", "#333333"),
}
MAPS = (
    "viridis",
    "PuBuGn",
    "YlGnBu",
    "RdPu",
    "Spectral",
    "magma",
    "cividis",
    "plasma",
    "inferno",
    "turbo",
    "coolwarm",
    "Blues",
    "Greys",
)
SYMBOLS = {**MARKERS, "Cross": "x", "Star": "*", "Hexagon": "h", "Ring": "o"}


@dataclass(frozen=True)
class Paint:
    label: str
    color: str
    marker: str = "Circle"
    size: float = 4
    alpha: float = 0.85
    stroke: str = "Points"
    weight: float = 1.35


DEFAULT_PAGE = Paper(180, 114, "Sans", 9, "Upper right", 300, False)


@dataclass(frozen=True)
class Design:
    title: str
    xlabel: str
    ylabel: str
    layers: tuple[Paint, ...]
    colorlabel: str = ""
    paper: Paper = DEFAULT_PAGE
    palette: str = "Meridian"
    cmap: str = "viridis"
    grid: bool = True
    guides: tuple[Guide, ...] = ()
    anchor: tuple | None = None
    raster: bool = False
    contours: bool = False
    bins: int = 32
    levels: str = ""
    filled: bool = False
    tone: str = "#253353"
    art: Art = datafield(default_factory=Art)

    @property
    def series(self):
        return ()

    def validate(self, c):
        validate_design(self)
        self.art.check(c, self)
        if (
            self.palette not in PALETTES
            or self.cmap not in MAPS
            or not valid_color(self.tone)
        ):
            raise ValueError("Choose a supported palette and contour colour.")
        for flag in (self.grid, self.raster, self.contours, self.filled):
            if type(flag) is not bool:
                raise ValueError("Invalid display flag.")
        if self.anchor is not None and (
            len(self.anchor) != 2
            or not all(number(t) and 0 <= t <= 1 for t in self.anchor)
        ):
            raise ValueError("Position the legend inside the page.")
        if len(self.layers) != len(c.layers):
            raise ValueError("Series changed. Reload the source view.")
        for p in self.layers:
            if not (
                valid_color(p.color)
                and p.marker in SYMBOLS
                and p.stroke in LINES
                and number(p.size)
                and 0.2 <= p.size <= 18
                and number(p.alpha)
                and 0.01 <= p.alpha <= 1
                and number(p.weight)
                and 0.2 <= p.weight <= 6
            ):
                raise ValueError("Choose a valid colour, marker, line and opacity.")
            if c.page != 3 and p.marker == "None" and p.stroke == "Points":
                raise ValueError("Choose a line or a marker.")
            if c.page not in (3, 4, 11, 12, 18) and p.stroke != "Points":
                raise ValueError("Only curves can join samples.")
            if c.page == 18:
                mode = c.analysis.cfg.view
                if (
                    mode in ("Steps", "Band")
                    or (mode == "Errors" and c.analysis.cfg.connect)
                ) and p.stroke == "Points":
                    raise ValueError("Connected runs require a visible line.")
                if mode == "Scatter" and p.stroke != "Points":
                    raise ValueError("Use a point style for scatter.")
                if (
                    mode == "Errors"
                    and not c.analysis.cfg.connect
                    and p.stroke != "Points"
                ):
                    raise ValueError("Enable Connect in Relationships first.")
        if self.raster and (
            c.page == 17 or (c.page == 18 and c.analysis.cfg.view != "Scatter")
        ):
            raise ValueError("Use vector output for this chart.")
        if c.page == 12 and (
            self.layers[0].stroke == "Points" or self.contours or self.raster
        ):
            raise ValueError("Profiles require a vector line style.")
        if c.page == 11 and (self.layers[0].stroke != "Points" or self.raster):
            raise ValueError("Statistics uses vector markers for observations.")
        for text in [
            self.title,
            self.xlabel,
            self.ylabel,
            self.colorlabel,
            *[p.label for p in self.layers],
            *[g.label for g in self.guides],
        ]:
            text_ok(text, self.paper.math)
        if any(not g.usable(c) for g in self.guides):
            raise ValueError("Guides on a logarithmic axis require positive bounds.")
        if (
            type(self.bins) is not int
            or not 4 <= self.bins <= 128
            or not isinstance(self.levels, str)
            or len(self.levels) > 180
        ):
            raise ValueError("Choose a grid of 4–128 bins per axis.")
        if self.filled and (not self.contours or c.colorlabel):
            raise ValueError(
                "For a count map, enable contours and remove the continuous colour field."
            )
        return self


def valid_color(color):
    return isinstance(color, str) and re.fullmatch("#[0-9a-fA-F]{6}", color)


def default(c):
    n = c.points
    paints = []
    for i, a in enumerate(c.layers):
        mark = "Circle"
        stroke = "Points"
        col = PALETTES["Meridian"][i % 6]
        if a.trace:
            mark = a.trace.layer.marker
            stroke = a.trace.layer.line
            col = a.trace.layer.color
        elif c.page == 8:
            col = ("#008378", "#d34457", "#cb7206", "#7352bc")[i]
            mark = ("Circle", "Cross", "Diamond", "Triangle")[i]
        elif c.page == 7 and i == 1:
            col = "#037e82"
        elif (
            a.label == "Other rows"
            or (i == 0 and c.page == 7)
            or (c.page == 6 and a.label != "Selected")
        ):
            mark = "Ring"
            col = "#8165bc" if a.label != "Other rows" else "#758399"
        elif a.label == "Selected":
            col = "#077d80"
        size = 4.8 if n < 250 else 3 if n < 2000 else 1.55 if n < 20000 else 1
        paints.append(
            Paint(a.label, col, mark, size, 0.91 if n < 500 else 0.65, stroke)
        )
    d = Design(c.title, c.xlabel, c.ylabel, tuple(paints), c.colorlabel)
    if c.page == 18:
        from .relationship_plot import style

        return style(c, d)
    if c.page == 17:
        return replace(
            d,
            layers=tuple(
                replace(t, label=a.name + f" ({len(a.ids):,})", alpha=1.0)
                for t, a in zip(d.layers, c.analysis.samples, strict=True)
            ),
        )
    if c.page == 12:
        from .press import style

        return style(c, d)
    if c.page == 11:
        from .stat_plot import style

        return style(c, d)
    if c.page == 4:
        d = replace(
            d,
            paper=c.source.paper,
            guides=tuple(g for g in c.source.guides if g.usable(c)),
            grid=c.source.grid,
        )
    if c.page == 8:
        gs = []
        for r in c.source.regions.region.rules:
            for axis, field, log in (
                ("X", c.source.regions.x, c.logx),
                ("Y", c.source.regions.y, c.logy),
            ):
                if r.enabled and field == r.name and (not log or r.cut.value > 0):
                    gs.append(Guide(axis + " line", r.cut.value, color="Slate"))
        d = replace(d, guides=tuple(gs[:12]))
    if c.page == 0:
        d = replace(d, grid=c.source.grid)
    if c.page == 3:
        d = replace(d, grid=c.source.hist.grid)
    if c.grid is not None:
        d = replace(d, cmap="Blues", bins=c.source.scan.bins)
    return d


def repaint(d, name):
    colors = PALETTES[name]
    return replace(
        d,
        palette=name,
        layers=tuple(
            replace(p, color=colors[i % len(colors)]) for i, p in enumerate(d.layers)
        ),
    )


def layout(data):
    obj = dict(data)
    if "art" in data:
        obj["art"] = unpack(data["art"])
    obj["layers"] = tuple(Paint(**a) for a in data["layers"])
    obj["guides"] = tuple(Guide(**g) for g in data["guides"])
    obj["paper"] = Paper(**data["paper"])
    if data["anchor"] is not None:
        obj["anchor"] = tuple(data["anchor"])
    return Design(**obj)


def template(d):
    page = asdict(d.paper)
    page.pop("math")
    return {
        "format": "hds.style/1",
        "paper": page,
        "palette": d.palette,
        "cmap": d.cmap,
        "tone": d.tone,
        "grid": d.grid,
        "accents": [
            {k: getattr(a, k) for k in ("color", "size", "alpha", "weight", "marker")}
            for a in d.layers
        ],
    }


def apply_template(c, d, doc):
    if (
        doc.get("format") != "hds.style/1"
        or len(doc["accents"]) > 64
        or "math" in doc["paper"]
    ):
        raise ValueError("Unknown print template.")
    fresh = repaint(d, doc["palette"])
    paints = list(fresh.layers)
    for i, a in enumerate(doc["accents"][: len(paints)]):
        if set(a) != {"color", "size", "alpha", "weight", "marker"}:
            raise ValueError("Unsupported template values.")
        if a["marker"] == "None" and paints[i].stroke == "Points":
            a = {**a, "marker": paints[i].marker}
        paints[i] = replace(paints[i], **a)
    return replace(
        fresh,
        paper=Paper(**doc["paper"], math=d.paper.math),
        cmap=doc["cmap"],
        tone=doc["tone"],
        grid=doc["grid"],
        layers=tuple(paints),
        anchor=None,
    ).validate(c)


def density(c, d):
    if not d.contours:
        return c.grid, ()
    g = grid_for(c, d.bins)
    low, high = int(g.counts.min()), int(g.counts.max())
    if low == high or min(g.counts.shape) < 2:
        raise ValueError("Contours require a varying two-dimensional count grid.")
    if d.levels.strip():
        lev = tuple(threshold(v) for v in d.levels.split(","))
        if (
            not 1 <= len(lev) <= 8
            or any(b <= a for a, b in itertools.pairwise(lev))
            or not low < lev[0] <= lev[-1] < high
        ):
            raise ValueError(
                f"Use 1–8 increasing levels strictly between {low} and {high} counts per cell."
            )
    else:
        lev = tuple(low + f * (high - low) for f in (0.1, 0.3, 0.6))
    return g, lev
