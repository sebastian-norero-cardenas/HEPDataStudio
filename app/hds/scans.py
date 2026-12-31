# SPDX-License-Identifier: GPL-3.0-only
"""Statistics on pairs of actual rows. Display transforms never change source fields."""

import math
from dataclasses import dataclass

import numpy as np

from .data import EXAMPLES, Cut, Study, load

BINS = (8, 12, 16, 20, 24, 32, 48, 64)
METHODS = ("Pearson", "Spearman")
MW_AXES = ("input.Mdm1", "input.laSH", "input.Mh", "omega_h2")
MW_FIELDS = {
    *MW_AXES,
    "run_id",
    "status",
    "group",
    "sample",
    "scan_id",
    "applicability",
}
MW_LABELS = {
    "input.Mdm1": "Mdm1 [GeV]",
    "input.laSH": "laSH",
    "input.Mh": "Mh [GeV]",
    "omega_h2": "Ωh²",
    "mass_GeV": "mχ [GeV]",
    "Xf": "Xf",
}


@dataclass(frozen=True)
class Scan:
    fields: tuple[str, ...]
    logs: tuple[bool, ...]
    x: int = 0
    y: int = 1
    bins: int = 16
    method: str = "Pearson"
    matrix: str = "Corner"
    projection: str = "Density"

    def check(self, study):
        n = len(self.fields)
        if not (
            2 <= n <= 6
            and len(set(self.fields)) == n
            and all(k in study.src.numeric.columns for k in self.fields)
        ):
            raise ValueError("Choose two to six distinct numeric columns.")
        if len(self.logs) != n or not all(type(v) is bool for v in self.logs):
            raise ValueError("Choose a scale for each variable.")
        if not (
            type(self.x) is int
            and type(self.y) is int
            and 0 <= self.x < n
            and 0 <= self.y < n
            and self.x != self.y
        ):
            raise ValueError("Choose two different axes.")
        if (
            self.method not in METHODS
            or self.matrix not in ("Corner", "Correlation")
            or self.projection not in ("Points", "Density")
            or type(self.bins) is not int
            or self.bins not in BINS
        ):
            raise ValueError("Unknown scan settings.")
        return self


def mw(s):
    return MW_FIELDS.issubset(s.src.raw.columns)


def label_for(s, k):
    if k in s.src.results:
        return s.label(k)
    if mw(s):
        return MW_LABELS.get(k, k)
    return s.label(k)


def default_scan(s):
    if mw(s) and set(MW_AXES) <= set(s.src.numeric.columns):
        return Scan(MW_AXES, (False, True, False, True))
    names = s.src.numeric.columns
    cols = list(dict.fromkeys([k for k in (s.x, s.y, s.color, *names) if k is not None]))
    fields = tuple(cols[:4])
    logs = tuple(s.logx if k == s.x else s.logy if k == s.y else False for k in fields)
    return Scan(fields, logs).check(s)


def example(kind):
    s = Study(
        load(
            EXAMPLES
            / {
                "joint": "MW_joint.csv",
                "refined": "MW_refined.csv",
                "events": "CW_pares.csv",
            }[kind]
        )
    )
    if kind == "events":
        s.scan = Scan(
            ("mass_GeV", "pt_min_GeV", "abs_eta_max", "recoil_GeV"),
            (False, False, False, False),
            bins=32,
        )
        s.cuts = [
            Cut("pt_min_GeV", ">", "20"),
            Cut("abs_eta_max", "<", "2.4"),
            Cut("mass_GeV", ">", "66"),
            Cut("mass_GeV", "<", "116"),
        ]
    else:
        s.scan = default_scan(s)
        if kind == "joint":
            s.cuts = [
                Cut("input.Mdm1", "≥", "58"),
                Cut("input.Mdm1", "≤", "95"),
                Cut("omega_h2", "≥", "0.08"),
                Cut("omega_h2", "≤", "0.16"),
            ]
    s.x, s.y = s.scan.fields[:2]
    s.color = None
    s.logx, s.logy = s.scan.logs[:2]
    s.page = 5
    s.refresh()
    return s


def ranks(data):
    # One mean rank per tie group. Ranks are recomputed after pairwise deletion.
    _, inv, n = np.unique(data, return_inverse=True, return_counts=True)
    return (np.cumsum(n) - (n - 1) * 0.5)[inv]


def centered(a):
    if a.min() == a.max():
        return None
    with np.errstate(over="ignore", under="ignore"):
        delta = a - a.min()
        if not np.isfinite(delta).all():
            delta = a / np.max(np.abs(a))
        delta = delta / np.max(np.abs(delta))
        return delta - delta.mean()


def coefficient(x, y, method):
    if len(x) < 2:
        return None
    if method == "Spearman":
        x, y = ranks(x), ranks(y)
    x, y = centered(x), centered(y)
    if x is None or y is None:
        return None
    value = (x * y).sum() / math.sqrt((x * x).sum() * (y * y).sum())
    return max(-1.0, min(1.0, float(value)))


@dataclass
class Dimension:
    name: str
    label: str
    log: bool
    raw: np.ndarray
    display: np.ndarray
    valid: np.ndarray
    edges: np.ndarray
    idx: np.ndarray
    counts: np.ndarray
    subset: np.ndarray
    missing: int
    nonpositive: int

    @property
    def axis(self):
        return np.log10(self.edges) if self.log else self.edges

    def physical(self, v):
        return 10.0 ** float(v) if self.log else float(v)


def dimension(s, name, log, n, keep):
    a = s.src.values(name)
    good = np.isfinite(a)
    valid = good & (a > 0) if log else good
    values = a[valid]
    shown = np.full(a.shape, np.nan)
    shown[valid] = np.log10(values) if log else values
    if len(values):
        lo, hi = float(values.min()), float(values.max())
        if lo == hi:
            if log:
                lo, hi = lo / 1.25, hi * 1.25
            else:
                pad = abs(lo) * 0.05 or 0.5
                lo, hi = lo - pad, hi + pad
            n = 1
    else:
        lo, hi = (1.0, 10.0) if log else (0.0, 1.0)
    if not math.isfinite(hi - lo) or (log and lo <= 0):
        raise ValueError(f"Rescale {name} before plotting.")
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        edges = np.geomspace(lo, hi, n + 1) if log else np.linspace(lo, hi, n + 1)
    edges[0], edges[-1] = lo, hi
    edges = np.unique(edges)
    if not np.isfinite(edges).all() or len(edges) < 2:
        raise ValueError(f"Cannot construct bins for {name}.")
    idx = np.full(a.shape, -1, dtype=np.int32)
    idx[valid] = np.searchsorted(edges[1:-1], values, side="right")

    def count(mask):
        return np.bincount(idx[mask], minlength=len(edges) - 1)

    return Dimension(
        name,
        label_for(s, name),
        log,
        a,
        shown,
        valid,
        edges,
        idx,
        count(valid),
        count(valid & keep),
        int((~good).sum()),
        int((good & ~valid).sum()),
    )


@dataclass(frozen=True)
class Pair:
    n: int
    selected: int
    all_r: float | None
    r: float | None


class Analysis:
    def __init__(self, study):
        self.study = study
        spec = study.scan.check(study)
        self.spec = spec
        self.ids = study.ids.copy()
        self.keep = np.zeros(study.src.size, bool)
        self.keep[self.ids] = True
        self.dims = [
            dimension(study, k, l, spec.bins, self.keep)
            for k, l in zip(spec.fields, spec.logs, strict=True)
        ]
        self.pairs = {}
        for i, a in enumerate(self.dims):
            for j, b in enumerate(self.dims[: i + 1]):
                use = a.valid & b.valid
                selected = use & self.keep

                def corr(mask, a=a, b=b):
                    x, y = (a.raw, b.raw) if spec.method == "Spearman" else (a.display, b.display)
                    return coefficient(x[mask], y[mask], spec.method)

                r = corr(use)
                self.pairs[i, j] = self.pairs[j, i] = Pair(
                    int(use.sum()),
                    int(selected.sum()),
                    r,
                    r if np.array_equal(use, selected) else corr(selected),
                )
        self.x, self.y = self.dims[spec.x], self.dims[spec.y]
        self.pair = self.pairs[spec.x, spec.y]
        ok = self.x.valid & self.y.valid
        self.rows = np.flatnonzero(ok)
        self.chosen = np.flatnonzero(ok & self.keep)
        nx, ny = len(self.x.counts), len(self.y.counts)

        def table(rows):
            code = self.x.idx[rows] + nx * self.y.idx[rows]
            return np.bincount(code, minlength=nx * ny).reshape(ny, nx)

        self.density, self.highlight = table(self.rows), table(self.chosen)
