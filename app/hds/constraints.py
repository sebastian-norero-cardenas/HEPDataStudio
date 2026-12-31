# SPDX-License-Identifier: GPL-3.0-only
"""Explicitly mapped physical bounds. No extrapolation or implicit combination of CLs."""

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .data import EXAMPLES, OPS, number
from .project import require

STATES = ("Within", "Outside", "Review", "Outside + review")
COLORS = ("#4ae2bf", "#ff879d", "#e9bb68", "#c9a5ff")
INKS = ("#008a77", "#cc3457", "#a56600", "#754ab4")
MODES = ("Linear", "Log X", "Log Y", "Log-log")
VIEWS = ("Limits", "Ratio", "Projection", "Atlas", "Records")
PALETTE = (
    "#88adff",
    "#bca1ff",
    "#69d7fa",
    "#ffac78",
    "#f59de4",
    "#61e1a0",
    "#d8d56c",
    "#a5b4ce",
)
UNITS = {
    "1": ("scalar", 1.0),
    "GeV": ("energy", 1.0),
    "MeV": ("energy", 0.001),
    "TeV": ("energy", 1000.0),
    "cm²": ("area", 1.0),
    "pb": ("area", 1e-36),
    "fb": ("area", 1e-39),
    "events": ("count", 1.0),
    "s": ("time", 1.0),
    "mm": ("length", 1.0),
    "cm": ("length", 10.0),
    "m": ("length", 1000.0),
    "eV": ("energy", 1e-9),
    "keV": ("energy", 1e-6),
    "nb": ("area", 1e-33),
}


def factor(a, b):
    require(
        a in UNITS and b in UNITS and UNITS[a][0] == UNITS[b][0],
        "Incompatible source and curve units.",
    )
    return 10.0 ** round(np.log10(UNITS[a][1] / UNITS[b][1]))


@dataclass(frozen=True)
class Curve:
    name: str
    x: tuple
    y: tuple
    xu: str
    yu: str
    ref: str
    source: str
    sha: str
    assumption: str
    cl: str = ""
    native: str = ""
    domain: tuple = ()

    def check(self):
        for t in (
            self.name,
            self.ref,
            self.source,
            self.assumption,
            self.cl,
            self.native,
        ):
            require(
                isinstance(t, str) and len(t) <= 300 and t.isprintable(),
                "Invalid reference text.",
            )
        require(
            0 < len(self.name.strip()) <= 50
            and self.ref.strip()
            and self.assumption.strip()
            and self.source.strip(),
            "Give the curve a name, citation and physical assumptions.",
        )
        require(
            self.xu in UNITS
            and self.yu in UNITS
            and len(self.sha) == 64
            and all(c in "0123456789abcdef" for c in self.sha),
            "Invalid curve metadata.",
        )
        require(
            2 <= len(self.x) == len(self.y) <= 30000
            and all(
                type(v) in (int, float) and np.isfinite(v)
                for p in (self.x, self.y)
                for v in p
            ),
            "Provide 2–30,000 finite pairs.",
        )
        require(
            all(a < b for a, b in zip(self.x, self.x[1:])),
            "X must increase strictly. Check duplicates and order.",
        )
        if self.native:
            require(self in catalogue(), "Inconsistent SI catalogue revision.")
        else:
            require(not self.domain, "Unexpected domain override.")
        return self

    @property
    def span(self):
        return self.domain or (self.x[0], self.x[-1])

    @property
    def modes(self):
        return (("Native",) if self.native else ()) + MODES

    def sample(self, points, mode):
        q = np.asarray(points, float)
        x, y = np.asarray(self.x), np.asarray(self.y)
        valid = np.isfinite(q) & (q >= self.span[0]) & (q <= self.span[1])
        t = q[valid]
        output = np.full(q.shape, np.nan)
        with np.errstate(all="ignore"):
            if mode == "Native":
                if self.native == "dd/SI/XENON1T":
                    a = 1e-44 * np.exp(
                        local_interpolant(np.log(t), np.log(x), np.log(y / 1e-44))
                    )
                else:
                    a = local_interpolant(t, x, y)
            else:
                xx = mode in ("Log X", "Log-log")
                yy = mode in ("Log Y", "Log-log")
                a = np.interp(
                    np.log(t) if xx else t,
                    np.log(x) if xx else x,
                    np.log(y) if yy else y,
                )
                if yy:
                    a = np.exp(a)
            k = np.searchsorted(x, t).clip(max=len(x) - 1)
            a = np.where(t == x[k], y[k], a)
            a[~np.isfinite(a)] = np.nan
            if self.native:
                a[a <= 0] = np.nan
            output[valid] = a
        return output

    def line(self, mode, left=None, right=None):
        lo, hi = self.span
        if left is not None:
            lo, hi = max(lo, left), min(hi, right)
        if hi <= lo:
            return np.empty(0), np.empty(0)
        x = np.asarray(self.x)
        xx = np.unique(
            np.r_[
                x[(x >= lo) & (x <= hi)],
                (np.geomspace if lo > 0 else np.linspace)(lo, hi, 700),
            ]
        )
        return xx, self.sample(xx, mode)


def local_interpolant(t, x, y):
    """Blend adjacent parabolas to obtain the interval cubic of the supplied SI tables."""
    i = np.searchsorted(x, t, side="right").clip(1, len(x) - 1) - 1
    j = i.clip(1, len(x) - 3)
    u = x[j - 1]
    v = x[j]
    w = x[j + 1]
    z = x[j + 2]
    a, b, c, d = y[j - 1], y[j], y[j + 1], y[j + 2]
    steep = ((a > 0) & (b > 1.4 * a) & (c > 1.4 * b) & (d > 1.4 * c)) | (
        (d > 0) & (c > 1.4 * d) & (b > 1.4 * c) & (a > 1.4 * b)
    )
    steep &= i == j
    a, b, c, d = [np.where(steep, np.log(f), f) for f in (a, b, c, d)]
    slope = (c - b) / (w - v)
    left = (slope - (b - a) / (v - u)) / (w - u)
    right = ((d - c) / (z - w) - slope) / (z - v)
    mix = np.clip((t - v) / (w - v), 0.0, 1.0)
    result = b + (t - v) * (slope + (t - w) * ((1 - mix) * left + mix * right))
    return np.where(steep, np.exp(result), result)


@lru_cache
def catalogue():
    from . import reference
    if not reference.enabled():
        return ()
    data = json.loads((EXAMPLES / "si_catalogue.json").read_text())
    return tuple(
        Curve(
            r["name"],
            tuple(r["mass"]),
            tuple(r["bound"]),
            "GeV",
            "cm²",
            r["source"],
            r["table"],
            r["source_sha256"],
            "Elastic SI contact, equal signed nucleon couplings. Check halo and density fraction.",
            "90% observed",
            r["curve_id"],
            tuple(r["domain_GeV"]),
        )
        for r in data
    )


def custom(dataset, cols, name, xu, yu, ref, assumption, cl):
    keys, records, filename, sha = dataset
    require(cols[0] != cols[1], "Choose different coordinate columns.")
    x, y = [tuple(number(row[keys.index(k)]) for row in records) for k in cols]
    return Curve(
        name, x, y, xu, yu, ref, filename + " · " + ", ".join(cols), sha, assumption, cl
    ).check()


@dataclass(frozen=True)
class Test:
    curve: Curve
    x: str
    y: str
    xu: str
    yu: str
    op: str = "≤"
    mode: str = "Linear"
    weight: str = ""
    gate: str = ""
    enabled: bool = True

    def check(self, src):
        c = self.curve.check()
        require(
            self.x in src.numeric.columns
            and self.y in src.numeric.columns
            and all(
                not k or k in src.numeric.columns for k in (self.gate, self.weight)
            ),
            "The selected columns are no longer available.",
        )
        require(
            self.op in ("≤", "≥", "<", ">")
            and self.mode in c.modes
            and type(self.enabled) is bool,
            "Choose a valid comparison and interpolation.",
        )
        if c.native:
            require(self.op == "≤", "Observed SI curves are upper bounds.")
            if "HDMS_limits_sha256" in src.raw.columns and self.y == "SI_mean_pb":
                require(
                    self.gate == "SI_applicable" and self.yu == "pb",
                    "The HDMS mean uses pb and requires the SI_applicable flag.",
                )
        if self.mode in ("Log X", "Log-log"):
            require(min(c.x) > 0, "Log X needs positive X nodes.")
        if self.mode in ("Log Y", "Log-log"):
            require(min(c.y) > 0, "Log Y needs positive Y nodes.")
        factor(self.xu, c.xu)
        factor(self.yu, c.yu)
        return self

    @property
    def mapping(self):
        return (
            self.x,
            self.y,
            self.xu,
            self.yu,
            self.weight,
            self.curve.xu,
            self.curve.yu,
        )


@dataclass(frozen=True)
class Config:
    tests: tuple
    px: str
    py: str
    view: str = "Limits"
    focus: int = 0
    logx: bool = False
    logy: bool = False

    def check(self, src):
        require(
            len(self.tests) <= 8
            and len({t.curve.name for t in self.tests}) == len(self.tests),
            "Use up to eight distinctly named tests.",
        )
        for t in self.tests:
            t.check(src)
        require(
            self.view in VIEWS
            and type(self.focus) is int
            and 0 <= self.focus < max(len(self.tests), 1)
            and self.px in src.numeric.columns
            and self.py in src.numeric.columns
            and type(self.logx) is bool
            and type(self.logy) is bool,
            "Invalid projection.",
        )
        if self.tests:
            require(
                self.tests[self.focus].enabled,
                "Keep at least one curve enabled and selected.",
            )
        return self

    @classmethod
    def unpack(cls, raw):
        tests = []
        for t in raw["tests"]:
            o = t["curve"]
            c = Curve(
                **{
                    **o,
                    "x": tuple(o["x"]),
                    "y": tuple(o["y"]),
                    "domain": tuple(o["domain"]),
                }
            )
            tests.append(Test(**{**t, "curve": c}))
        return cls(**{**raw, "tests": tuple(tests)})


def initial(s):
    a = s.src.numeric.columns
    return Config((), a[0], a[-1], "Projection")


REASONS = (
    "Within",
    "Outside",
    "Missing coordinate",
    "Beyond curve domain",
    "Check applicability",
    "Invalid fraction",
    "Invalid SI input",
    "Numerical range",
)


class Result:
    def __init__(self, s, t):
        self.test = t
        c = t.curve

        def get(k):
            return np.asarray(s.src.values(k)[s.ids], float)

        raw = get(t.y)
        mass = get(t.x)
        w = get(t.weight) if t.weight else np.ones(len(raw))
        with np.errstate(all="ignore"):
            x = self.x = mass * factor(t.xu, c.xu)
            y = self.y = raw * w * factor(t.yu, c.yu)
            bound = self.limit = c.sample(x, t.mode)
            self.ratio = np.divide(
                y, bound, out=np.full_like(y, np.nan), where=bound != 0
            )
            bad = (
                (~np.isfinite(bound))
                | (~np.isfinite(y))
                | ((y == 0) & (raw != 0) & (w != 0))
                | ((x == 0) & (mass != 0))
            )
            reason = np.where(OPS[t.op](y, bound), 0, 1)
            reason[bad] = 7
            reason[(x < c.span[0]) | (x > c.span[1])] = 3
            if c.native:
                reason[(raw < 0) | (mass <= 0)] = 6
            reason[(w < 0) | (w > 1) | ~np.isfinite(w)] = 5
            if t.gate:
                reason[get(t.gate) != 1] = 4
            reason[~np.isfinite(mass) | ~np.isfinite(raw)] = 2
        self.reason = reason
        self.state = reason.clip(max=2)
        self.ratio[(reason > 1) | ~np.isfinite(self.ratio)] = np.nan


def counts(a):
    return [int(v) for v in np.bincount(a, minlength=4)]


class Assessment:
    def __init__(self, s, config):
        self.cfg = config.check(s.src)
        self.rows = s.ids.copy()
        self.results = {
            i: Result(s, t) for i, t in enumerate(config.tests) if t.enabled
        }
        fail = np.zeros(len(s.ids), bool)
        review = fail.copy()
        for r in self.results.values():
            fail |= r.state == 1
            review |= r.state == 2
        if not self.results:
            review[:] = True
        self.joint = fail.astype(int) + 2 * review
        self.summary = counts(self.joint)
        self.current = self.results.get(config.focus)
        self.lines = {
            i: r
            for i, r in self.results.items()
            if r.test.mapping == self.current.test.mapping
        }

    def audit(self):
        h = hashlib.sha256()
        h.update(self.rows.astype("<i8").tobytes())
        for a in [self.joint] + [r.reason for r in self.results.values()]:
            h.update(a.astype("u1").tobytes())
        return {
            "counts": dict(zip(STATES, self.summary)),
            "decisions_sha256": h.hexdigest(),
            "by_curve": {
                r.test.curve.name: dict(zip(STATES, counts(r.state)))
                for r in self.results.values()
            },
        }
