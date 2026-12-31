# SPDX-License-Identifier: GPL-3.0-only
"""Finite sensitivity grids. Preserve observations and the original vetoes."""

import hashlib
from dataclasses import dataclass
from itertools import product

import numpy as np

from .constraints import STATES, Assessment
from .project import require

VIEWS = ("Map", "Bands", "Drivers", "Compare")
LABELS = ("Always in", "Switches", "Always out", "Review")
XELABELS = ("Below", "Crosses", "Above", "Review")
COLORS = ("#50debf", "#ffc064", "#ff819b", "#8596c1")
INKS = ("#007e6f", "#b45c00", "#c53156", "#60739a")
XE_GROUPS = ("Velocities", "Fermi c", "Density", "Fraction")
XE_CODES = tuple(map("".join, product("LNH", repeat=4)))


@dataclass(frozen=True)
class Plan:
    px: str
    py: str
    logx: bool = False
    logy: bool = False
    density: float = 20.0
    prediction: float = 10.0
    limit: float = 5.0
    mode: str = "All groups"
    view: str = "Map"
    a: str = "NNN"
    b: str = "HHL"
    selected: int = 0

    def check(self, s):
        require(
            self.px in s.src.numeric.columns
            and self.py in s.src.numeric.columns
            and type(self.logx) is bool
            and type(self.logy) is bool,
            "Select two available numeric columns.",
        )
        require(
            type(self.selected) is int
            and 0 <= self.selected < s.src.size
            and self.view in VIEWS
        )
        require(
            all(
                type(x) in (int, float) and 0 <= x <= 95 and round(x, 1) == x
                for x in (self.density, self.prediction, self.limit)
            ),
            "Choose a variation between 0 and 95% in steps of 0.1%.",
        )
        return self


def default(s):
    if s.xe is not None:
        cols = s.src.numeric.columns
        y = next(
            (
                v
                for v in ("input.gZp", "input.YpD", "input.laSH", "omega_h2")
                if v in cols
            ),
            cols[-1],
        )
        return Plan(
            "mass_GeV",
            y,
            False,
            bool(np.all(s.src.values(y) > 0)),
            0,
            0,
            0,
            a="NNNN",
            b="LNHN",
        )
    c = s.constraints
    require(
        c is not None and any(t.enabled for t in c.tests),
        "Open Constraints and enable an upper bound first. You can also open an example or import a xenon study here.",
    )
    native = all(t.curve.native for t in c.tests if t.enabled)
    return Plan(
        c.px,
        c.py,
        c.logx,
        c.logy,
        20.0 if native else 0.0,
        b="HHL" if native else "NHL",
    )


def grid(p):
    spans = (p.density, p.prediction, p.limit)
    return tuple(map("".join, product(*("LNH" if x else "N" for x in spans))))


def scale(level, span):
    return 1.0 + {"L": -1, "N": 0, "H": 1}[level] * span / 100.0


def factors(p, code):
    return tuple(
        scale(c, x)
        for c, x in zip(code, (p.density, p.prediction, p.limit), strict=True)
    )


class Evaluation:
    """One row per source record. Calculations are independent of the projection."""

    def __init__(self, s, p):
        self.plan = p.check(s)
        self.rows = s.ids.copy()
        n = len(self.rows)
        require(n > 0, "The current selection is empty. Adjust the filters in Scans.")
        self.xe = s.xe is not None
        self.groups = XE_GROUPS if self.xe else ("Density", "Prediction", "Limit")
        self.labels = XELABELS if self.xe else LABELS
        self.codes = XE_CODES if self.xe else grid(p)
        self.nominal = "N" * len(self.groups)
        self.mid = self.codes.index(self.nominal)
        self.modes = ("All groups", "One at a time", *self.groups)
        require(
            p.mode in self.modes and p.a in self.codes and p.b in self.codes,
            "Choose two scenarios available in this grid.",
        )
        require(
            n * len(self.codes) <= 4_000_000,
            "Use Scans to select fewer rows (maximum 4 million evaluations).",
        )
        self.changes = np.array([sum(c != "N" for c in k) for k in self.codes])
        self.masks = [np.ones(len(self.codes), bool), self.changes <= 1]
        for j in range(len(self.groups)):
            self.masks.append(
                np.array(
                    [
                        code[:j] + code[j + 1 :] == self.nominal[1:]
                        for code in self.codes
                    ]
                )
            )
        self.active = self.masks[self.modes.index(p.mode)]
        if self.xe:
            require(
                p.density == p.prediction == p.limit == 0,
                "Imported scenarios have fixed physical inputs.",
            )
            self.ratios = s.xe.matrix[self.rows].copy()
            self.review = ~s.xe.eligible[self.rows] | (self.ratios == 1).any(axis=1)
            self.original = np.array(s.src.raw["joint"].to_list())[self.rows]
            self.out = self.ratios > 1
            self.native = False
            self.title = "Xenon   /   R₉"
            self.names = ()
        else:
            self.bounds(s, p)
        self.out[self.review, :] = False
        self.ratios[self.review, :] = np.nan
        self.states = self.classify(self.active)
        self.counts = np.bincount(self.states, minlength=4)
        self.flip = (self.out != self.out[:, [self.mid]]) & self.active
        self.steps = np.where(self.flip, self.changes, 99).min(axis=1)
        self.steps[self.steps == 99] = 0
        self.witness = np.where(self.flip, self.changes, 99).argmin(axis=1)
        self.diagnostics = np.array([(self.classify(m) == 1).sum() for m in self.masks])
        self.low = self.ratios[:, self.active].min(axis=1)
        self.high = self.ratios[:, self.active].max(axis=1)
        self.central = self.ratios[:, self.mid]
        self.ia, self.ib = self.codes.index(p.a), self.codes.index(p.b)
        self.transition = np.where(
            self.review, 4, self.out[:, self.ia].astype(int) * 2 + self.out[:, self.ib]
        )
        self.x, self.y = (s.src.values(k)[self.rows] for k in (p.px, p.py))

    def bounds(self, s, p):
        a = Assessment(s, s.constraints)
        rs = list(a.results.values())
        require(
            rs and all(r.test.op in ("≤", "<") for r in rs),
            "Enable only upper bounds (< or ≤) in Constraints. Kinematic lower cuts need a different response model.",
        )
        self.native = all(r.test.curve.native for r in rs)
        require(
            self.native or not p.density,
            "Density scaling needs only native SI limits. Reset the ranges for these tests.",
        )
        self.title = "SI limits" if self.native else "Upper bounds"
        self.names = tuple(r.test.curve.name for r in rs)
        self.original = np.array(STATES)[a.joint]
        self.review = a.joint >= 2
        n = len(self.rows)
        self.ratios = np.zeros((n, len(self.codes)))
        self.out = np.zeros_like(self.ratios, dtype=bool)
        self.leader = np.argmax(
            np.stack([np.nan_to_num(r.ratio, nan=-1) for r in rs]), axis=0
        )
        # A single change of normalisation applies coherently across active tests.
        # Compare in the original units to honour strict/inclusive endpoints.
        with np.errstate(all="ignore"):
            for r in rs:
                self.review |= (r.limit <= 0) | (r.y < 0)
                for i, k in enumerate(self.codes):
                    rho, y, b = factors(p, k)
                    lhs = r.y * (rho * y)
                    rhs = r.limit * b
                    value = lhs / rhs
                    self.review |= (
                        ~np.isfinite(value)
                        | ~np.isfinite(rhs)
                        | (rhs <= 0)
                        | ((value == 0) & (r.y > 0))
                    )
                    self.out[:, i] |= lhs >= rhs if r.test.op == "<" else lhs > rhs
                    self.ratios[:, i] = np.maximum(value, self.ratios[:, i])
        require(
            np.array_equal(
                self.out[~self.review, self.mid], a.joint[~self.review] == 1
            ),
            "Nominal decisions have changed.",
        )

    def classify(self, mask):
        failed = self.out[:, mask]
        return np.where(
            self.review, 3, failed.any(axis=1).astype(int) + failed.all(axis=1)
        )

    def proof(self):
        h = hashlib.sha256()
        for x in (
            self.rows.astype("<i8"),
            self.states.astype("u1"),
            self.out.astype("u1"),
            self.review.astype("u1"),
            self.active.astype("u1"),
            self.transition.astype("u1"),
            np.where(self.review[:, None], 0, self.ratios).astype("<f8"),
        ):
            h.update(x.tobytes())
        return {
            "counts": dict(zip(self.labels, map(int, self.counts))),
            "switches": dict(zip(self.modes, map(int, self.diagnostics))),
            "scenarios": self.codes,
            "active": [k for k, m in zip(self.codes, self.active) if m],
            "sha256": h.hexdigest(),
        }

    def witness_code(self, i):
        return self.codes[self.witness[i]] if self.steps[i] else ""

    def summary(self, idx):
        return int((~self.review & ~self.out[:, idx]).sum())

    def sensitive(self):
        return np.flatnonzero(self.states == 1)
