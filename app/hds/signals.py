# SPDX-License-Identifier: GPL-3.0-only
"""Several independent event samples, common selections, fixed normalisations.

Each signal is a separate hypothesis. MC uncertainties describe sums with
independent event contributions, conditional on fixed external factors.
"""

import math
import re
from dataclasses import dataclass

import numpy as np

from . import ratio_inputs
from .constraint_io import sha
from .cutflow import MAX_CUTS, Cut, depth
from .data import EXAMPLES
from .project import require
from .ratios import REL_FLOOR, Groups
from .suite_inputs import header
from .weight_io import table
from .weighted import finite_weights

TITLES = (
    "Resonances   ·   synthetic",
    "WJ01   ·   HCS split",
    "Control   ·   exact sums",
    "Control   ·   signed",
)
MODES = {"sum": "σ [pb]", "pb": "Direct pb", "average": "Generated"}
MAX_SAMPLES = 12


@dataclass(frozen=True)
class Sample:
    name: str
    signal: bool
    src: object
    norm: float | int | None = None

    def weights(self):
        s = self.src
        require(
            isinstance(self.name, str)
            and 0 < len(self.name) <= 42
            and self.name.isprintable()
            and self.name.strip() == self.name
            and self.name[0] not in "=+-@",
            "Use a short, distinct sample name.",
        )
        require(type(self.signal) is bool, "Select a sample role.")
        if s.mode == "sum":
            scale = math.fsum(s.nominal)
            require(
                valid(self.norm)
                and self.norm > 0
                and scale > REL_FLOOR * math.fsum(abs(s.nominal)),
                self.name
                + " requires σ > 0 in pb and a resolved positive total weight.",
            )
            factor = self.norm / scale
        elif s.mode == "average":
            require(
                type(self.norm) is int
                and len(s.keys) <= self.norm <= 2**53
                and (s.kind != "lhe" or self.norm == len(s.keys)),
                self.name + " requires the original generated count before cuts.",
            )
            factor = 1 / self.norm
        else:
            require(
                s.mode == "pb" and self.norm is None,
                "Direct pb must not be scaled a second time.",
            )
            factor = 1.0
        w = s.nominal * factor
        require(not np.any((s.nominal != 0) & (w == 0)), "Normalisation underflow.")
        finite_weights(w)
        return w


def valid(v):
    return type(v) in (int, float) and math.isfinite(v)


def sample(name, signal, src, norm=None):
    if norm is None and src.mode == "average":
        norm = len(src.keys)
    return Sample(name, signal, src, norm)


def source(name, raw):
    # Permit the original direct-pb column of the HCS dimuon export.
    if not name.lower().endswith((".lhe", ".lhe.gz")):
        cols, rows = header(raw)
        if "weight_pb" in cols:
            require(
                not {"nominal", "nominal_pb", "nominal_pb_average"} & set(cols),
                "Ambiguous nominal weights.",
            )
            raw = table(["nominal_pb" if k == "weight_pb" else k for k in cols], rows)
    return ratio_inputs.parse(name, raw)


@dataclass(frozen=True)
class Config:
    lumi: float
    observable: str
    low: float
    high: float
    bins: int
    cuts: tuple
    scan: str
    op: str
    start: float
    stop: float
    steps: int = 40
    origin: str = "Custom"


def fields(samples):
    if not samples:
        return []
    return [f for f in samples[0].src.fields if all(f in x.src.fields for x in samples)]


def extent(samples, field):
    lo = min(float(x.src.fields[field].min()) for x in samples)
    hi = max(float(x.src.fields[field].max()) for x in samples)
    pad = max(abs(lo) * 0.1, 1.0) if lo == hi else 0.0
    return lo - pad, hi + pad


def default(samples):
    names = fields(samples)
    require(names, "Samples need a common numeric observable with the same units.")
    lo, hi = extent(samples, names[0])
    return Config(1.0, names[0], lo, hi, 24, (), names[0], ">", lo, hi)


def parse_cuts(text):
    cuts = []
    for i, t in enumerate(text.splitlines(), 1):
        if not t.strip():
            continue
        m = re.fullmatch(r"\s*(.+?)\s*(>=|<=|==|!=|>|<)\s*([^\s]+)\s*", t)
        require(m is not None, "Check condition on line " + str(i) + ".")
        x, op, v = m.groups()
        cuts.append(Cut(x.strip(), op, float(v)))
    return tuple(cuts)


def criteria(cuts):
    return "\n".join(f"{c.field} {c.op} {c.value}" for c in cuts)


def metrics(s, b):
    """Cowan et al. arXiv:1007.1727, eq. 97, known positive background."""
    if not (math.isfinite(s) and math.isfinite(b) and s >= 0 and b > 0):
        return (math.nan,) * 3
    x = s / b
    if not math.isfinite(x):
        return (math.nan,) * 3
    z = s / math.sqrt(b)
    # Avoid subtracting two almost equal terms for weak signals.
    if x < 1e-4:
        za = z * math.sqrt(1 - x / 3 + x * x / 6 - x**3 / 10 + x**4 / 15)
    else:
        za = math.sqrt(2 * ((s + b) * math.log1p(x) - s))
    return x, z, za


@dataclass
class Points:
    count: np.ndarray
    y: np.ndarray
    q: np.ndarray

    @property
    def mc(self):
        return np.sqrt(self.q)


def total(parts):
    return Points(
        sum(x.count for x in parts),
        np.array([math.fsum(row) for row in zip(*(x.y for x in parts), strict=True)]),
        sum(x.q for x in parts),
    )


def efficiency(p, den):
    """Poisson delta-method ratio for a subset and its own inclusive sample."""
    if abs(den.y[0]) <= REL_FLOOR * math.sqrt(den.q[0]) * math.sqrt(
        float(den.count[0])
    ):
        return np.full_like(p.y, np.nan), np.full_like(p.y, np.nan)
    e = p.y / den.y[0]
    var = (1 - e) ** 2 * p.q + e**2 * np.maximum(0, den.q[0] - p.q)
    return e, np.sqrt(var) / abs(den.y[0])


def subset(w, masks):
    n = []
    y = []
    q = []
    for mask in masks:
        a = w[mask]
        n.append(len(a))
        y.append(math.fsum(a))
        q.append(math.fsum(a * a))
    return Points(np.array(n), np.array(y), np.array(q))


class Component:
    def __init__(self, s, c, edges, grid):
        self.sample = s
        self.name = s.name
        self.pb = s.weights()
        self.w = self.pb * (1000 * c.lumi)
        require(not np.any((self.pb != 0) & (self.w == 0)), "Luminosity underflow.")
        finite_weights(self.w)
        self.depth = depth(s.src, c.cuts)
        self.flow = subset(self.w, (self.depth >= i for i in range(len(c.cuts) + 1)))
        mask = self.depth == len(c.cuts)
        self.selected = mask
        x = s.src.fields[c.observable]
        self.bin_id = np.searchsorted(edges, x, side="right")
        self.bin_id[x == edges[-1]] = c.bins
        g = Groups(self.bin_id[mask], c.bins + 2)
        w = self.w[mask]
        self.hist = Points(g.n, g.total(w), g.total(w * w))
        v = s.src.fields[c.scan][mask]
        compare = np.greater if c.op == ">" else np.less
        self.scan = subset(w, (compare(v, t) for t in grid))


def run(samples, c):
    try:
        with np.errstate(invalid="raise", divide="raise", over="raise", under="ignore"):
            return Study(tuple(samples), c)
    except ArithmeticError as exc:
        raise ValueError("Numerical range exceeded. Check weights and units.") from exc


class Study:
    def __init__(self, samples, c):
        require(
            2 <= len(samples) <= MAX_SAMPLES
            and any(t.signal for t in samples)
            and any(not t.signal for t in samples),
            "Use 2–12 samples, including a signal and a background.",
        )
        require(
            len({s.name.casefold() for s in samples}) == len(samples),
            "Duplicate sample name.",
        )
        require(
            len({sha(s.src.raw) for s in samples}) == len(samples),
            "Duplicate input file. Use distinct, independent samples.",
        )
        require(
            all(s.name.casefold() != "total background" for s in samples),
            "Total background is reserved.",
        )
        common = fields(samples)
        require(
            c.observable in common and c.scan in common and c.op in (">", "<"),
            "Choose a common spectrum and threshold field.",
        )
        require(
            all(valid(x) for x in (c.low, c.high, c.lumi, c.start, c.stop))
            and 0 < c.lumi
            and c.low < c.high
            and c.start < c.stop
            and type(c.bins) is int
            and 1 <= c.bins <= 120
            and type(c.steps) is int
            and 2 <= c.steps <= 100,
            "Check luminosity, increasing ranges, 1–120 bins and 2–100 scan steps.",
        )
        require(
            type(c.cuts) is tuple
            and len(c.cuts) <= MAX_CUTS
            and all(
                isinstance(t, Cut) and t.enabled is True and t.field in common
                for t in c.cuts
            ),
            "Use up to 32 active cuts on fields shared by every sample.",
        )
        require(
            isinstance(c.origin, str) and c.origin in ("Custom", *TITLES),
            "Unknown study type.",
        )
        self.cfg, self.samples = c, samples
        self.edges = np.linspace(c.low, c.high, c.bins + 1)
        self.grid = np.linspace(c.start, c.stop, c.steps + 1)
        require(
            np.all(np.diff(self.edges) > 0) and np.all(np.diff(self.grid) > 0),
            "Increase the plotted range.",
        )
        self.stages = ["Inclusive", *[t.label() for t in c.cuts]]
        self.parts = [Component(s, c, self.edges, self.grid) for s in samples]
        self.signals = [p for p in self.parts if p.sample.signal]
        self.backgrounds = [p for p in self.parts if not p.sample.signal]
        self.signed = any(np.any(p.w < 0) for p in self.parts)
        self.bkg = PointsGroup(self.backgrounds)
        self.all = [*self.parts, self.bkg]
        self.results = {}
        for p in self.all:
            for key in ("flow", "hist", "scan"):
                points = getattr(p, key)
                require(
                    np.all(np.isfinite(points.y)) and np.all(np.isfinite(points.q)),
                    "Nonfinite yields or variances.",
                )
            p.eff, p.err = efficiency(p.flow, p.flow)
            p.scan_eff, p.scan_err = efficiency(p.scan, p.flow)
        for p in self.signals:
            for key in ("flow", "hist", "scan"):
                bkg = getattr(self.bkg, key)
                floor = REL_FLOOR * np.sqrt(bkg.q) * np.sqrt(bkg.count)
                stats = np.array(
                    [
                        metrics(float(s), float(b) if b > f else 0.0)
                        for s, b, f in zip(getattr(p, key).y, bkg.y, floor, strict=True)
                    ]
                )
                self.results[p.name, key] = stats
        self.summary = {
            "lumi_fb": c.lumi,
            "signed": self.signed,
            "background": float(self.bkg.flow.y[-1]),
            "background_mc": float(self.bkg.flow.mc[-1]),
            "signals": [
                {
                    "name": p.name,
                    "yield": float(p.flow.y[-1]),
                    "mc": float(p.flow.mc[-1]),
                    "metrics": [
                        float(x) if math.isfinite(x) else None
                        for x in self.results[p.name, "flow"][-1]
                    ],
                }
                for p in self.signals
            ],
        }


class PointsGroup:
    def __init__(self, parts):
        self.name = "Total background"
        self.flow = total([p.flow for p in parts])
        self.hist = total([p.hist for p in parts])
        self.scan = total([p.scan for p in parts])


def examples(index):
    root = EXAMPLES / "signals"
    tag = TITLES[index]

    def csv(name, signal, norm=None):
        f = root / (name + ".csv")
        return sample(name, signal, source(f.name, f.read_bytes()), norm)

    if index == 0:
        sets = [
            csv(name, i < 2, sig)
            for i, (name, sig) in enumerate(
                [
                    ("X125", 0.009),
                    ("X155", 0.007),
                    ("Continuum", 0.32),
                    ("Top", 0.165),
                    ("Other", 0.055),
                ]
            )
        ]
        return sets, Config(
            30,
            "mass_GeV",
            70,
            190,
            40,
            (Cut("pt_GeV", ">", 25), Cut("abs_eta", "<", 2.4), Cut("met_GeV", ">", 40)),
            "pt_GeV",
            ">",
            25,
            105,
            40,
            tag,
        )
    if index == 1:
        cols, rows = header((EXAMPLES / "weights" / "WJ01.csv").read_bytes())
        buckets = [[], [], []]
        for row in rows:
            e = dict(zip(cols, row, strict=True))
            i = 0 if int(e["W_pdg"]) == 24 else 1 if int(e["jet_pdg"]) == 21 else 2
            buckets[i].append(
                [
                    e["event"],
                    e["jet_pt_GeV"],
                    abs(float(e["jet_eta"])),
                    e["HT_over_2_GeV"],
                    e["XWGTUP_pb_average"],
                ]
            )
        sets = []
        for i, name in enumerate(("W+ jets", "W− gluon", "W− quark")):
            raw = table(
                [
                    "event",
                    "jet_pt_GeV",
                    "abs_eta",
                    "HT_over_2_GeV",
                    "nominal_pb_average",
                ],
                buckets[i],
            )
            sets.append(sample(name, i == 0, source(f"WJ01-{i}.csv", raw), 10000))
        return sets, Config(
            0.001,
            "jet_pt_GeV",
            30,
            160,
            26,
            (Cut("abs_eta", "<", 2.5), Cut("jet_pt_GeV", ">", 50)),
            "jet_pt_GeV",
            ">",
            50,
            150,
            40,
            tag,
        )
    sets = (
        [csv("S", True, 0.006), csv("B1", False), csv("B2", False, 8)]
        if index == 2
        else [csv("S", True, 0.006), csv("Signed", False)]
    )
    return sets, Config(
        1,
        "x",
        1,
        4,
        3,
        (
            Cut("x", ">", 1),
            Cut("y", "<=", 1 if index == 2 else 2),
            *([] if index == 2 else [Cut("x", ">", 2)]),
        ),
        "x",
        ">",
        0,
        5,
        10,
        tag,
    )


def example(i=0):
    return run(*examples(i))
