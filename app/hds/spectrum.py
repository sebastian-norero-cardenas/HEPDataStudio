# SPDX-License-Identifier: GPL-3.0-only
"""Numerical contract for 1D histograms. No GUI dependencies."""

import math
import re
from dataclasses import dataclass

import numpy as np

from .data import EXAMPLES, Cut, Study, load, number

MISSING = -2
UNDER = -1
RECOIL_EDGES = (0, 3, 6, 9, 12, 15, 18, 21, 24, 27, 30, 36, 42, 48, 54, 60, 80, 100, 180, 350)
MODES = ("Counts", "Fraction", "Density")
MAX_BINS = 500


def checked(edges):
    a = np.asarray(edges, dtype=np.float64)
    if a.ndim != 1 or not 2 <= len(a) <= MAX_BINS + 1:
        raise ValueError(f"Choose between 1 and {MAX_BINS} bins.")
    if not np.isfinite(a).all() or not (a[1:] > a[:-1]).all():
        raise ValueError("Edges must be finite and strictly increasing.")
    with np.errstate(over="ignore", under="ignore"):
        widths = np.diff(a)
    if not np.isfinite(widths).all() or np.min(widths) < np.finfo(float).tiny:
        raise ValueError("Bin width outside the supported numeric range. Rescale this observable.")
    return tuple(float(v) for v in a)


def uniform(low, high, count):
    if not 1 <= count <= MAX_BINS:
        raise ValueError(f"Choose between 1 and {MAX_BINS} bins.")
    if not math.isfinite(high - low) or low >= high:
        raise ValueError("Maximum must exceed minimum with a finite span.")
    return checked(np.linspace(low, high, count + 1))


def parse_edges(text):
    return checked([number(v) for v in re.split(r"[\s,;]+", text.strip()) if v])


@dataclass(frozen=True)
class Spec:
    field: str
    edges: tuple[float, ...]
    mode: str = "Counts"
    closed: bool = True
    log_y: bool = False
    grid: bool = True
    custom: bool = False

    def __post_init__(self):
        object.__setattr__(self, "edges", checked(self.edges))
        if self.mode not in MODES:
            raise ValueError("Unknown histogram scale.")


def default_spec(s, field=None):
    key = field if field is not None else s.x or s.y
    data = s.src.values(key)
    data = data[np.isfinite(data)]
    low, high = (float(data.min()), float(data.max())) if data.size else (0.0, 1.0)
    if low == high:
        pad = abs(low) * 0.05 or 0.5
        low, high = low - pad, high + pad
    n = min(50, max(5, math.ceil(math.sqrt(data.size))))
    # Keep the original limits when the floats are too close for uniform subdivision.
    try:
        edges = uniform(low, high, n)
    except ValueError:
        edges = checked([low, high])
    return Spec(key, edges)


def dimuon(scenario, src=None):
    """Prepared studies use only public controls. The reference counts live in checks/."""
    if scenario not in ("mass", "recoil"):
        raise ValueError("Unknown example")
    s = Study(src if src is not None else load(EXAMPLES / "CW_pares.csv"))
    s.cuts = [
        Cut("pt_min_GeV", ">", "20"),
        Cut("abs_eta_max", "<", "2.4"),
        Cut("mass_GeV", ">", "66"),
        Cut("mass_GeV", "<", "116"),
    ]
    if scenario == "recoil":
        s.hist = Spec("recoil_GeV", RECOIL_EDGES, "Density", closed=False, log_y=True, custom=True)
    else:
        s.hist = Spec("mass_GeV", uniform(66, 116, 100), closed=False)
    s.page = 3
    s.refresh()
    return s


@dataclass(frozen=True)
class Distribution:
    spec: Spec
    slots: np.ndarray  # one entry per selected record, in selection order
    counts: np.ndarray
    fractions: np.ndarray
    density: np.ndarray
    stats: dict

    @property
    def heights(self):
        return {"Counts": self.counts, "Fraction": self.fractions, "Density": self.density}[
            self.spec.mode
        ]

    @property
    def n(self):
        return self.stats["in_range"]

    def classification(self, k):
        if k == MISSING:
            return "nonfinite"
        if k == UNDER:
            return "underflow"
        if k == len(self.counts):
            return "overflow"
        return "bin"

    def bounds(self, k):
        edges = self.spec.edges
        if k == MISSING:
            return "Missing / nonfinite"
        if k == UNDER:
            return f"x < {edges[0]:.9g}"
        if k == len(self.counts):
            return f"x {'>' if self.spec.closed else '≥'} {edges[-1]:.9g}"
        close = "]" if k == len(self.counts) - 1 and self.spec.closed else ")"
        return f"[{edges[k]:.9g}, {edges[k + 1]:.9g}{close}"

    def range_filters(self):
        return [
            Cut(self.spec.field, "≥", repr(self.spec.edges[0])),
            Cut(self.spec.field, "≤" if self.spec.closed else "<", repr(self.spec.edges[-1])),
        ]

    def filters(self, k):
        name = self.spec.field
        edges = self.spec.edges
        if k == MISSING:
            raise ValueError("Nonfinite values have no numeric cut.")
        if k == UNDER:
            return [Cut(name, "<", repr(edges[0]))]
        if k == len(self.counts):
            return [Cut(name, ">" if self.spec.closed else "≥", repr(edges[-1]))]
        upper = "≤" if self.spec.closed and k == len(self.counts) - 1 else "<"
        return [Cut(name, "≥", repr(edges[k])), Cut(name, upper, repr(edges[k + 1]))]


def _classify(spec, values):
    """Assign values using exactly the same edge and nonfinite rules for both samples."""
    edges = np.asarray(spec.edges)
    size = len(edges) - 1
    slots = np.searchsorted(edges, values, side="right") - 1
    if spec.closed:
        slots[values == edges[-1]] = size - 1
    slots[~np.isfinite(values)] = MISSING
    inside = (slots >= 0) & (slots < size)
    counts = np.bincount(slots[inside], minlength=size)
    return slots, inside, counts


def excluded_counts(s, selected):
    full = _classify(selected.spec, s.src.values(selected.spec.field))[2]
    return full - selected.counts


def measure(s):
    spec = s.hist
    values = s.src.values(spec.field)[s.ids]
    edges = np.asarray(spec.edges)
    slots, inside, counts = _classify(spec, values)
    size = len(counts)
    n = int(counts.sum())
    fractions = counts / n if n else np.zeros(size)
    density = fractions / np.diff(edges)
    stats = {
        "in_range": n,
        "underflow": int((slots == UNDER).sum()),
        "overflow": int((slots == size).sum()),
        "nonfinite": int((slots == MISSING).sum()),
        "mean": None,
        "median": None,
        "std_population": None,
    }
    if n:
        data = values[inside].astype(np.longdouble)
        stats.update(
            mean=float(data.mean()),
            median=float(np.median(data)),
            std_population=float(data.std(ddof=0)),
        )
    return Distribution(spec, slots, counts, fractions, density, stats)
