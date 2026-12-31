# SPDX-License-Identifier: GPL-3.0-only
"""Compute source membership, physical intervals and drawing paths independently of Qt."""

import math
from dataclasses import dataclass
from hashlib import sha256

import numpy as np

from .data import number
from .distributions import caption, label_value

VIEWS = ("Scatter", "Steps", "Errors", "Band")
STEPS = ("Post", "Pre", "Mid", "Edges")
KINDS = ("Off", "Symmetric", "Magnitudes", "Signed", "Bounds")
POSITIONS = ("Lower centre", "Upper left", "Upper right", "Lower left", "Lower right")
MEANINGS = (
    "Unspecified",
    "Statistical",
    "Systematic",
    "Total",
    "Confidence",
    "Credible",
    "Envelope",
    "Model spread",
)
MAPS = ("viridis", "plasma", "turbo", "cividis", "magma", "coolwarm")


def _setting_types(cls):
    """Materialize postponed annotations for the strict settings validators."""
    simple = {"str": str, "bool": bool}
    cls.__annotations__ = {k: simple[t] if isinstance(t, str) else t
                           for k, t in cls.__annotations__.items()}
    return cls


@dataclass(frozen=True)
@_setting_types
class Recipe:
    x: str
    y: str
    view: str = "Scatter"
    group: str = ""
    color: str = ""
    logx: bool = False
    logy: bool = False
    absx: bool = False
    absy: bool = False
    context: bool = False
    sample: bool = False
    limit: str = "50"
    seed: str = "22"
    cmap: str = "viridis"
    inset: bool = False
    x1: str = ""
    x2: str = ""
    y1: str = ""
    y2: str = ""
    position: str = "Lower centre"
    step: str = "Post"
    left: str = ""
    right: str = ""
    xkind: str = "Off"
    xlo: str = ""
    xhi: str = ""
    ykind: str = "Off"
    ylo: str = ""
    yhi: str = ""
    meaning: str = "Unspecified"
    level: str = ""
    centre: bool = True
    connect: bool = False
    title: str = ""
    xlabel: str = ""
    ylabel: str = ""


@dataclass
class Path:
    rows: np.ndarray
    x: np.ndarray
    y: np.ndarray | None = None
    lower: np.ndarray | None = None
    upper: np.ndarray | None = None


@dataclass
class Group:
    name: str
    rows: np.ndarray
    shown: np.ndarray
    paths: list


@dataclass
class Result:
    cfg: Recipe
    x: np.ndarray
    y: np.ndarray | None
    z: np.ndarray | None
    selected: np.ndarray
    valid: np.ndarray
    context: np.ndarray
    groups: list
    errors: dict
    boxes: tuple | None
    roi: tuple | None
    color_range: tuple | None
    segment: np.ndarray
    labels: tuple
    meaning: str

    @property
    def count(self):
        return sum(len(g.shown) for g in self.groups)

    @property
    def sampled(self):
        return np.concatenate([g.shown for g in self.groups])

    def inside(self, rows):
        if self.roi is None:
            return np.zeros(len(rows), bool)
        l, r, b, t = self.roi
        return (
            (self.x[rows] >= l)
            & (self.x[rows] <= r)
            & (self.y[rows] >= b)
            & (self.y[rows] <= t)
        )


def default(s):
    cols = s.src.numeric.columns
    return Recipe(
        s.x or cols[0], s.y or cols[-1], color=s.color or "", logx=s.logx, logy=s.logy
    )


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def field(src, key, role):
    check(key and key in src.numeric.columns, f"Choose a numeric field for {role}.")
    return src.values(key).astype(float)


def domain(x, log):
    return np.isfinite(x) & (x > 0 if log else True)


def interval(src, c, axis, centre, active, log):
    kind = getattr(c, axis + "kind")
    check(kind in KINDS and kind != "Off", f"Choose a {axis.upper()} interval.")
    a = field(src, getattr(c, axis + "lo"), axis.upper() + " uncertainty")
    b = (
        a
        if kind == "Symmetric"
        else field(src, getattr(c, axis + "hi"), axis.upper() + " upper uncertainty")
    )
    finite = np.isfinite(a) & np.isfinite(b)
    with np.errstate(over="ignore", invalid="ignore"):
        if kind == "Bounds":
            lo, hi = a, b
            wrong = lo > hi
            if centre is not None:
                wrong |= np.isfinite(centre) & ((centre < lo) | (centre > hi))
            reason = "Bounds must be ordered and contain the central value."
        elif kind == "Signed":
            wrong = (a > 0) | (b < 0)
            lo, hi = centre + a, centre + b
            reason = "Signed deviations require a non-positive lower and a non-negative upper value."
        else:
            wrong = (a < 0) | (b < 0)
            lo, hi = centre - a, centre + b
            reason = "Error magnitudes must be non-negative."
    bad = np.flatnonzero(active & finite & wrong)
    if len(bad):
        raise ValueError(f"{axis.upper()} · row {bad[0] + 1}. {reason}")
    valid = active & finite & domain(lo, log) & domain(hi, log)
    return lo, hi, valid


def subsample(rows, salt, limit):
    """Rank by a stable row key. No dependence on group iteration or global RNG."""
    if len(rows) <= limit:
        return rows.copy()
    prefix = sha256(salt.encode("ascii"))

    def rank(i):
        h = prefix.copy()
        h.update(str(int(i) + 1).encode("ascii"))
        return h.digest()

    return np.sort(np.asarray(sorted(rows, key=rank)[:limit], dtype=np.int64))


def segments(ids, valid):
    mask = valid[ids]
    bounds = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(np.int8)))
    return [ids[i:j] for i, j in bounds.reshape(-1, 2)]


def stepped(x, y, mode):
    if mode == "Pre":
        return np.repeat(x, 2)[:-1], np.repeat(y, 2)[1:]
    if mode == "Post":
        return np.repeat(x, 2)[1:], np.repeat(y, 2)[:-1]
    mid = x[:-1] + np.diff(x) / 2
    check(
        np.all((mid > x[:-1]) & (mid < x[1:])),
        "No representable midpoint. Rescale X or choose Pre or Post.",
    )
    return np.r_[x[0], np.repeat(mid, 2), x[-1]], np.repeat(y, 2)


def geometry(c, ids, valid, x, y, boxes, errors):
    paths = []
    if c.view == "Scatter":
        return paths
    if c.view == "Errors" and not c.connect:
        return paths
    for rows in segments(ids, valid):
        if boxes is not None:
            left, right = boxes
            check(
                np.all(left[rows[1:]] >= right[rows[:-1]]),
                "Intervals overlap or are out of order within a series.",
            )
            for ix in np.split(
                rows, np.flatnonzero(left[rows[1:]] != right[rows[:-1]]) + 1
            ):
                paths.append(
                    Path(
                        ix,
                        np.column_stack((left[ix], right[ix])).ravel(),
                        np.repeat(y[ix], 2),
                    )
                )
            continue
        u = x[rows]
        check(
            np.all(np.diff(u) > 0),
            "Use strictly increasing X within each connected run. Missing or filtered rows start a new run.",
        )
        if c.view == "Steps":
            px, py = stepped(u, y[rows], c.step)
            paths.append(Path(rows, px, py))
        elif c.view == "Band":
            lo, hi, _ = errors["y"]
            paths.append(
                Path(rows, u, None if y is None else y[rows], lo[rows], hi[rows])
            )
        else:
            paths.append(Path(rows, u, y[rows]))
    return paths


def calculate(s, c):
    for k, v in vars(c).items():
        check(
            type(v) is Recipe.__annotations__[k]
            and (not isinstance(v, str) or len(v) <= 1024),
            "Invalid relationship setting.",
        )
    check(
        c.view in VIEWS
        and c.step in STEPS
        and c.cmap in MAPS
        and c.position in POSITIONS
        and c.meaning in MEANINGS
        and c.xkind in KINDS
        and c.ykind in KINDS,
        "Unknown relationship settings.",
    )
    src = s.src
    scatter = c.view == "Scatter"
    stepped_bins = c.view == "Steps" and c.step == "Edges"
    band = c.view == "Band"
    no_center = band and not c.centre
    selected = np.zeros(src.size, bool)
    selected[s.ids] = True
    check(len(s.ids), "No rows pass the current study cuts.")
    errors = {}
    boxes = None
    meaning = ""
    if c.view in ("Errors", "Band"):
        meaning = c.meaning
        if c.level.strip():
            level = number(c.level)
            check(0 < level < 100, "Enter a level strictly between 0 and 100 percent.")
            check(
                c.meaning in ("Confidence", "Credible"),
                "Select Confidence or Credible to label a probability level.",
            )
            meaning += f" {level:.10g}%"
        elif c.meaning in ("Confidence", "Credible"):
            raise ValueError("Enter the declared interval level in percent.")
    if stepped_bins:
        left, right = (field(src, k, "interval edge") for k in (c.left, c.right))
        finite = np.isfinite(left) & np.isfinite(right)
        check(
            not np.any(finite & selected & (left >= right)),
            "Each left edge must be smaller than its right edge.",
        )
        valid = domain(left, c.logx) & domain(right, c.logx)
        boxes = (left, right)
        with np.errstate(invalid="ignore", over="ignore"):
            x = left + (right - left) / 2
        valid &= np.isfinite(x)
    else:
        x = field(src, c.x, "X")
        if scatter and c.absx:
            x = np.abs(x)
        valid = domain(x, c.logx)
    y = None if no_center else field(src, c.y, "Y")
    if y is not None:
        if scatter and c.absy:
            y = np.abs(y)
        valid &= domain(y, c.logy)
    if c.view == "Errors":
        check(c.xkind != "Off" or c.ykind != "Off", "Choose errors on X, Y or both.")
        for key, vec, log in (("x", x, c.logx), ("y", y, c.logy)):
            if getattr(c, key + "kind") != "Off":
                errors[key] = interval(src, c, key, vec, selected & valid, log)
        check(
            any(a[2].any() for a in errors.values()),
            "No valid error interval. Review fields and logarithmic axes.",
        )
    if band:
        check(
            not no_center or c.ykind == "Bounds",
            "A band without a centre needs absolute lower and upper bounds.",
        )
        errors["y"] = interval(src, c, "y", y, selected & valid, c.logy)
        valid &= errors["y"][2]
    context = (
        np.flatnonzero(valid & ~selected)
        if scatter and c.context
        else np.array([], dtype=int)
    )
    z = None
    color_range = None
    if scatter and c.color:
        z = field(src, c.color, "colour")
        valid &= np.isfinite(z)
    good = selected & valid
    check(
        good.any(), "No valid rows. Review selection, mappings and logarithmic scales."
    )
    if z is not None:
        lo, hi = float(z[good].min()), float(z[good].max())
        if hi == lo:
            delta = abs(lo) * 0.05 or 0.5
            lo, hi = lo - delta, hi + delta
        color_range = (lo, hi)
    if scatter and c.sample:
        check(
            c.limit.isascii()
            and c.limit.isdecimal()
            and 1 <= int(c.limit) <= 10_000_000,
            "Choose a sample size of 1 to 10,000,000 per group.",
        )
        check(
            c.seed.isascii() and c.seed.isdecimal() and 0 <= int(c.seed) < 2**32,
            "Seed must be an integer between 0 and 4294967295.",
        )
    if c.group:
        keys = label_value(src, c.group, np.arange(src.size))
        groups = {}
        for j, k in enumerate(keys):
            if good[j]:
                groups.setdefault(k, [])
                check(
                    len(groups) <= 12, "Choose a field with at most 12 drawable groups."
                )
        for j, k in enumerate(keys):
            if k in groups:
                groups[k].append(j)
        parts = [(caption(k), np.array(v, dtype=np.int64)) for k, v in groups.items()]
    else:
        parts = [("Selected", np.arange(src.size))]
    series = []
    segment = np.zeros(src.size, dtype=np.int64)
    for name, ids in parts:
        rows = ids[good[ids]]
        shown = (
            subsample(rows, f"hds22|{src.digest}|{int(c.seed)}|", int(c.limit))
            if scatter and c.sample
            else rows
        )
        paths = geometry(c, ids, good, x, y, boxes, errors)
        for j, p in enumerate(paths, 1):
            segment[p.rows] = j
        series.append(Group(name, rows, shown, paths))
    roi = None
    if scatter and c.inset:
        roi = tuple(number(t) for t in (c.x1, c.x2, c.y1, c.y2))
        for lo, hi, log in [(roi[0], roi[1], c.logx), (roi[2], roi[3], c.logy)]:
            check(
                lo < hi and (not log or lo > 0) and math.isfinite(hi - lo),
                "Inset limits must be increasing and positive on log axes.",
            )
    xl = c.xlabel.strip() or (f"{c.left} – {c.right}" if stepped_bins else c.x)
    yl = c.ylabel.strip() or (f"{c.ylo} – {c.yhi}" if no_center else c.y)
    if scatter and c.absx:
        xl = "|" + xl + "|"
    if scatter and c.absy:
        yl = "|" + yl + "|"
    return Result(
        c,
        x,
        y,
        z,
        selected,
        good,
        context,
        series,
        errors,
        boxes,
        roi,
        color_range,
        segment,
        (xl, yl),
        meaning,
    )
