# SPDX-License-Identifier: GPL-3.0-only
"""Print settings, user guides and explicit per-sample Y intervals."""

import math
import re
from dataclasses import dataclass

import numpy as np
from matplotlib.mathtext import MathTextParser

FONTS = {"Sans": "DejaVu Sans", "Serif": "DejaVu Serif", "STIX": "STIXGeneral"}
LEGENDS = ("Outside right", "Upper left", "Upper right", "Lower left", "Lower right", "Hidden")
MODES = ("None", "Bars", "Band", "Bars + band")
KINDS = ("Symmetric Δ", "Separate − / +", "Lower / upper")
PAPERS = {"Single column": (89, 76, 8), "Double column": (180, 114, 9), "Presentation": (240, 135, 12)}
GUIDES = ("X line", "Y line", "X region", "Y region")
COLORS = {
    "Iris": "#906BFF",
    "Aqua": "#15B4B2",
    "Gold": "#E2942E",
    "Rose": "#E86988",
    "Slate": "#7686A8",
}
MATH = MathTextParser("path")


@dataclass(frozen=True)
class Paper:
    width: int = 210
    height: int = 132
    font: str = "Sans"
    size: int = 9
    legend: str = "Outside right"
    dpi: int = 300
    math: bool = False


@dataclass(frozen=True)
class Guide:
    kind: str
    start: float
    end: float | None = None
    label: str = ""
    color: str = "Iris"

    def usable(self, board):
        log = board.logx if self.kind.startswith("X") else board.logy
        return not log or self.start > 0


@dataclass(frozen=True)
class Uncertainty:
    mode: str = "None"
    kind: str = "Symmetric Δ"
    low: str = ""
    high: str = ""


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def text_ok(s, use_math):
    if not isinstance(s, str) or len(s) > 2048:
        raise ValueError("Choose a shorter text label.")
    if not use_math or "$" not in s:
        return
    if len(re.findall(r"(?<!\\)\$", s)) % 2:
        raise ValueError("Close each math expression with a second $.")
    try:
        MATH.parse(s, dpi=100)
    except (ValueError, RuntimeError, OverflowError) as e:
        raise ValueError("Invalid math label. Check the expression inside $…$.") from e


def validate_design(board):
    p = board.paper
    if not (
        type(p.width) is int
        and 75 <= p.width <= 320
        and type(p.height) is int
        and 55 <= p.height <= 290
    ):
        raise ValueError("Width must be 75–320 mm and height 55–290 mm.")
    if not (
        type(p.size) is int
        and 6 <= p.size <= 18
        and p.font in FONTS
        and p.legend in LEGENDS
        and type(p.math) is bool
        and type(p.dpi) is int
        and p.dpi in (150, 240, 300, 600)
    ):
        raise ValueError("Invalid page settings. Use a font size from 6 to 18 pt.")
    for s in [board.title, board.xlabel, board.ylabel]:
        text_ok(s, p.math)
    if len(board.guides) > 12:
        raise ValueError("Up to 12 guides per figure.")
    for g in board.guides:
        if g.kind not in GUIDES or g.color not in COLORS or not number(g.start):
            raise ValueError("Invalid guide position.")
        if "region" in g.kind and not (number(g.end) and g.start < g.end):
            raise ValueError("A region needs two increasing limits.")
        if "line" in g.kind and g.end is not None:
            raise ValueError("A line has one coordinate.")
        text_ok(g.label, p.math)
    for layer in board.series:
        e = layer.errors
        if e.mode not in MODES or e.kind not in KINDS:
            raise ValueError("Invalid interval style.")
        if e.mode != "None":
            for name in [e.low] if e.kind == KINDS[0] else [e.low, e.high]:
                if name not in layer.study.src.numeric.columns:
                    raise ValueError("Select numeric columns for the Y interval.")
        text_ok(layer.legend, p.math)


@dataclass
class Intervals:
    lo: np.ndarray
    hi: np.ndarray
    status: np.ndarray

    @property
    def valid(self):
        return self.status == "ok"


def intervals(t, b):
    e = t.layer.errors
    if e.mode == "None":
        return None
    src = t.layer.study.src
    a = src.values(e.low)[t.rows]
    z = a if e.kind == KINDS[0] else src.values(e.high)[t.rows]
    reason = np.full(len(a), "ok", dtype=object)
    with np.errstate(invalid="ignore", over="ignore"):
        if e.kind == KINDS[2]:
            lo, hi = a, z
            reason[(lo > t.y) | (hi < t.y)] = "bounds_exclude_y"
        else:
            lo, hi = t.y - a, t.y + z
            reason[(a < 0) | (z < 0)] = "negative_error"
        reason[
            ~np.isfinite(lo) | ~np.isfinite(hi) | ~np.isfinite(t.y - lo) | ~np.isfinite(hi - t.y)
        ] = "nonfinite_error"
    if b.logy:
        reason[(lo <= 0) & (reason == "ok")] = "nonpositive_lower"
    reason[~t.valid] = "point_not_drawn"
    return Intervals(lo, hi, reason)


def interval_runs(t, err):
    """Never bridge missing intervals, filtered rows or distinct runs."""
    ok = err.valid[t.order]
    ids = np.flatnonzero(ok)
    if not len(ids):
        return
    seg = t.segment[t.order[ids]]
    for group in np.split(ids, np.flatnonzero((np.diff(ids) > 1) | (np.diff(seg) != 0)) + 1):
        yield t.order[group]


def check_band(t, err):
    if err is None or "band" not in t.layer.errors.mode.lower():
        return
    for part in interval_runs(t, err):
        dx = np.diff(t.x[part])
        if not (np.all(dx > 0) or np.all(dx < 0)):
            raise ValueError(
                f"{t.layer.name} needs ordered, distinct X values for a band. Sort by X or use bars."
            )
