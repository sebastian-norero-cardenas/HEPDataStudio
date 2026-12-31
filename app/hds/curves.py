# SPDX-License-Identifier: GPL-3.0-only
"""Curve evaluation. A series refers to one open study and optionally one source group."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite

import numpy as np

from .data import EXAMPLES, Study, load
from .figure_spec import Guide, Paper, Uncertainty

COLORS = ("#43e4cc", "#74b9ff", "#bc9cff", "#ff99b7", "#ffbe73", "#e0e987", "#49c5e9", "#e1a4fa")
LINES = {"Solid": "-", "Dashed": "--", "Dotted": ":", "Dash-dot": "-.", "Points": "None"}
MARKERS = {
    "Circle": "o",
    "Square": "s",
    "Diamond": "D",
    "Triangle": "^",
    "Down": "v",
    "Plus": "P",
    "None": "None",
}


@dataclass(eq=False)
class Series:
    study: Study
    x: str
    y: str
    name: str
    color: str
    marker: str
    line: str = "Solid"
    sort: bool = False
    group: str | None = None
    value: str | None = None
    visible: bool = True
    errors: Uncertainty = field(default_factory=Uncertainty)
    legend: str = ""

    @property
    def from_mw(self):
        return self.x == "coordinate" and self.y == "value" and mw_table(self.study)


@dataclass
class Board:
    series: list[Series] = field(default_factory=list)
    ref: Series | None = None
    title: str = "Curve comparison"
    xlabel: str = ""
    ylabel: str = ""
    logx: bool = False
    logy: bool = False
    ratios: bool = False
    grid: bool = True
    cursor: float | None = None
    view: tuple | None = None
    demo: bool = False
    paper: Paper = field(default_factory=Paper)
    guides: list[Guide] = field(default_factory=list)

    def visible(self):
        return [c for c in self.series if c.visible]

    def repair_ref(self):
        rows = self.visible()
        if self.ref not in rows:
            self.ref = rows[0] if rows else None
        if len(rows) < 2:
            self.ratios = False

    def append(self, items):
        if not items:
            return
        if not self.series:
            self.xlabel = items[0].x
            self.ylabel = items[0].y
        self.series.extend(items)
        self.view = None
        self.repair_ref()

    def detach(self, study):
        self.series[:] = [c for c in self.series if c.study is not study]
        self.repair_ref()
        self.view = None


def mw_table(s):
    return {
        "series",
        "axis",
        "axis_unit",
        "quantity",
        "unit",
        "coordinate",
        "value",
        "sample_status",
        "plotted",
    }.issubset(s.src.raw.columns)


def suggest(s):
    cols = s.src.numeric.columns
    if mw_table(s) and {"coordinate", "value"}.issubset(cols):
        return "coordinate", "value", "series"
    if {"Mdm1_GeV", "omega_h2"}.issubset(cols):
        return "Mdm1_GeV", "omega_h2", "laSH" if "laSH" in cols else None
    return s.x or cols[0], s.y or cols[-1], None


def make_series(s, x, y, group=None, start=0, prefix=""):
    if x not in s.src.numeric.columns or y not in s.src.numeric.columns:
        raise ValueError(f"{s.src.path.name} needs numeric columns {x} and {y}.")
    if group is not None:
        values = s.src.raw[group].unique(maintain_order=True).to_list()
        if len(values) > 64:
            raise ValueError(
                f"{group} has {len(values):,} groups. Choose at most 64 groups per import."
            )
    else:
        values = [None]
    out = []
    for k, val in enumerate(values, start):
        name = prefix or s.src.path.stem
        if group is not None:
            name = (prefix + "  ·  " if prefix else "") + f"{group} = {val or '(blank)'}"
        c = Series(s, x, y, name, COLORS[k % len(COLORS)], list(MARKERS)[k % 6], group=group, value=val)
        out.append(c)
    return out


def demo(kind="five"):
    if kind == "spectrum":
        s = Study(load(EXAMPLES / "Dimuon_counts.csv"))
        s.x, s.y = "center_GeV", "events"
        s.refresh()
        items = make_series(s, s.x, s.y, "recoil")
        a, b = items
        a.name, b.name = "Low recoil", "High recoil"
        a.legend = r"$p_{\mathrm{T}}^{\mu\mu}<20$ GeV"
        b.legend = r"$p_{\mathrm{T}}^{\mu\mu}\geq 20$ GeV"
        a.color, b.color = "#20c5b6", "#fc865a"
        b.marker = "Circle"
        a.marker = "None"
        b.line = "Points"
        a.errors = Uncertainty("Band", low="sqrt_N")
        b.errors = Uncertainty("Bars", low="sqrt_N")
        board = Board(
            items,
            a,
            "Dimuon mass spectrum",
            r"$m_{\mu\mu}$  [GeV]",
            r"Simulated events / GeV   ($N \pm \sqrt{N}$)",
            logy=True,
            cursor=91.5,
            demo=True,
            paper=Paper(180, 114, "Sans", 9, "Upper left", 300, True),
            guides=[
                Guide("X region", 86, 96, "86–96 GeV", "Iris"),
                Guide("X line", 91.5, None, "91.5 GeV", "Slate"),
            ],
        )
        return s, board
    if kind == "five":
        s = Study(load(EXAMPLES / "SingletDM.csv"))
        s.x, s.y = "Mdm1_GeV", "omega_h2"
        s.refresh()
        items = make_series(s, s.x, s.y, "laSH")
        for c in items:
            c.name = f"laSH = {c.value}"
        b = Board(
            items,
            items[0],
            "SingletDM   /   Relic density",
            "Mdm1  [GeV]",
            "Ωh²",
            logy=True,
            cursor=62.5,
            demo=True,
        )
    else:
        s = Study(load(EXAMPLES / "all_samples.csv"))
        s.x, s.y = "coordinate", "value"
        s.refresh()
        items = make_series(s, s.x, s.y, "series")
        for c in items:
            i = s.src.raw["series"].to_list().index(c.value)
            c.name = s.src.raw.item(i, "label").split("   ")[-1] + " GeV"
        b = Board(
            items,
            items[0],
            "SingletDM   /   Coupling scan",
            "laSH",
            "Ωh²",
            logy=True,
            ratios=True,
            demo=True,
        )
    return s, b


def unique_name(name, others):
    used = {c.name for c in others}
    if name not in used:
        return name
    n = 2
    while f"{name} ({n})" in used:
        n += 1
    return f"{name} ({n})"


@dataclass
class Trace:
    layer: Series
    rows: np.ndarray
    x: np.ndarray
    y: np.ndarray
    reason: np.ndarray
    valid: np.ndarray
    order: np.ndarray
    segment: np.ndarray
    ratios: np.ndarray
    status: np.ndarray
    matched: dict

    def at(self, value):
        return np.flatnonzero(self.x == value)

    def path(self, relative=False):
        """Break before each new run, and never join across an unmatched quotient."""
        order = self.order
        y = self.ratios if relative else self.y
        where = np.flatnonzero(np.diff(self.segment[order])) + 1
        return np.insert(self.x[order], where, np.nan), np.insert(y[order], where, np.nan)


def trace(c, b):
    study = c.study
    src = study.src
    members = (
        np.arange(src.size)
        if c.group is None
        else np.flatnonzero((src.raw[c.group] == c.value).to_numpy())
    )
    keep = np.zeros(src.size, dtype=bool)
    keep[study.ids] = True
    positions = np.flatnonzero(keep[members])
    rows = members[positions]
    x, y = src.values(c.x)[rows], src.values(c.y)[rows]
    reason = np.full(len(rows), "", dtype=object)
    if b.logx:
        reason[x <= 0] = "nonpositive_x"
    if b.logy:
        reason[y <= 0] = "nonpositive_y"
    reason[~np.isfinite(x) | ~np.isfinite(y)] = "nonfinite"
    if c.from_mw:
        raw = src.raw
        ok = (
            (raw["sample_status"] == "completed") & (raw["plotted"].str.to_lowercase() == "true")
        ).to_numpy()
        reason[~ok[rows]] = "not_plotted_by_source"
    valid = reason == ""
    order = np.flatnonzero(valid)
    # Original order determines the run boundaries even if the user later sorts by X.
    segment = np.zeros(len(rows), dtype=int)
    if len(order):
        segment[order] = np.cumsum(np.r_[True, np.diff(positions[order]) > 1])
        if c.sort:
            order = order[np.lexsort((x[order], segment[order]))]
    return Trace(
        c,
        rows,
        x,
        y,
        reason,
        valid,
        order,
        segment,
        np.full(len(rows), np.nan),
        np.full(len(rows), "not_plotted", dtype=object),
        {},
    )


def evaluate(board):
    board.repair_ref()
    traces = [trace(c, board) for c in board.visible()]
    if not traces:
        return traces
    ref = next(t for t in traces if t.layer is board.ref)
    # Duplicates, including invalid samples at a known X, cannot silently select a match.
    for t in traces:
        for j, x in enumerate(t.x):
            if np.isfinite(x):
                t.matched[x] = j if x not in t.matched else None
    for t in traces:
        for j in t.order:
            x = t.x[j]
            if t.matched[x] is None:
                t.status[j] = "duplicate_x"
            elif x not in ref.matched:
                t.status[j] = "no_match"
            elif ref.matched[x] is None:
                t.status[j] = "duplicate_reference"
            else:
                k = ref.matched[x]
                if not ref.valid[k]:
                    t.status[j] = "invalid_reference"
                elif ref.y[k] == 0:
                    t.status[j] = "zero_reference"
                else:
                    q = float(t.y[j]) / float(ref.y[k])
                    if not isfinite(q) or (q == 0 and t.y[j] != 0):
                        t.status[j] = "out_of_range"
                    else:
                        t.ratios[j] = q
                        t.status[j] = "ok"
    return traces


def units(c):
    if not c.from_mw:
        return None
    raw = c.study.src.raw
    rows = np.flatnonzero((raw[c.group] == c.value).to_numpy()) if c.group else np.arange(raw.height)
    metadata = []
    for key in ("axis", "axis_unit", "quantity", "unit"):
        distinct = raw[key].gather(rows).unique().to_list()
        if len(distinct) != 1:
            raise ValueError(
                "This MW series mixes observables or units. Split it into compatible groups."
            )
        metadata.append(distinct[0])
    return tuple(metadata)


def validate(items):
    meta = {v for c in items if (v := units(c)) is not None}
    if len(meta) > 1:
        raise ValueError(
            "MW axis, observable or unit differs between series. Start another comparison."
        )
