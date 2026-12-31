# SPDX-License-Identifier: GPL-3.0-only
"""Two cut sequences on one immutable event order. A stage is a prefix of a sequence."""

import math
import operator
from dataclasses import dataclass

import numpy as np

from . import ratio_inputs
from .project import require
from .ratios import Groups, Series, divide, square_cov
from .weighted import finite_weights

OPS = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}
SYMBOL = {">=": "≥", "<=": "≤", "==": "=", "!=": "≠"}
NAMES = {
    "leading_pt_GeV": "Leading pT",
    "mass_GeV": "Mass",
    "max_abs_eta": "Max |η|",
    "delta_eta": "|Δη|",
    "HT_GeV": "HT",
    "pt_GeV": "pT",
}
MAX_CUTS = 32


@dataclass(frozen=True)
class Cut:
    field: str
    op: str
    value: float
    enabled: bool = True

    def label(self):
        name = NAMES.get(self.field, self.field)
        suffix = " GeV" if self.field in NAMES and self.field.endswith("_GeV") else ""
        return (
            f"{name} {SYMBOL.get(self.op, self.op)} {str(self.value).removesuffix('.0')}{suffix}"
            + ("" if self.enabled else "  [off]")
        )

    def apply(self, s):
        require(
            isinstance(self.field, str)
            and self.field in s.fields
            and isinstance(self.op, str)
            and self.op in OPS
            and type(self.value) in (int, float)
            and math.isfinite(self.value)
            and type(self.enabled) is bool,
            "Choose a valid observable, comparison and finite threshold.",
        )
        return OPS[self.op](s.fields[self.field], self.value) if self.enabled else True


@dataclass(frozen=True)
class Plan:
    a: tuple
    b: tuple
    points: int = 7
    generated: int = 0

    @property
    def chains(self):
        return self.a, self.b


def default(s):
    c = s.default()
    cut = Cut(c.cut, ">", c.threshold)
    return Plan((cut,), (), c.points, c.generated)


def example(i):
    s, c = ratio_inputs.example(i)
    cuts = (
        (Cut(c.cut, ">", 30), Cut("mass_GeV", "<", 110), Cut("mass_GeV", ">=", 80))
        if i
        else (
            Cut("leading_pt_GeV", ">", 30),
            Cut("max_abs_eta", "<", 2.5),
            Cut("mass_GeV", ">", 100),
        )
    )
    return run(s, Plan(cuts, cuts[::-1], generated=c.generated))


def depth(s, chain):
    require(
        isinstance(chain, tuple)
        and len(chain) <= MAX_CUTS
        and all(isinstance(c, Cut) for c in chain),
        f"Use up to {MAX_CUTS} cuts per strategy.",
    )
    passed = np.ones(len(s.keys), bool)
    remaining = np.zeros(len(s.keys), np.int16)
    for c in chain:
        passed &= c.apply(s)
        remaining += passed
    return remaining


def run(s, cfg):
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
            return Study(s, cfg)
    except ArithmeticError as exc:
        raise ValueError(
            "Numerical range exceeded. Check thresholds and weight units."
        ) from exc


class Study:
    def __init__(self, s, cfg):
        self.s, self.cfg = s, cfg
        n = len(s.keys)
        require(
            type(cfg.generated) is int
            and (
                (
                    s.mode == "average"
                    and n <= cfg.generated <= 2**53
                    and (s.kind != "lhe" or n == cfg.generated)
                )
                or (s.mode != "average" and cfg.generated == 0)
            ),
            "Check generated count before any selection.",
        )
        require(
            type(cfg.points) is int and cfg.points in (7, 9),
            "Choose 7 or 9 scale points.",
        )
        self.div = cfg.generated or 1
        self.depth = tuple(depth(s, c) for c in cfg.chains)
        self.stages = [
            (k, i) for k, chain in enumerate(cfg.chains) for i in range(len(chain) + 1)
        ]
        self.ends = (len(cfg.a), len(self.stages) - 1)
        self.tags = [f"{'AB'[k]}{i}" for k, i in self.stages]
        self.names = [
            "All events" if not i else cfg.chains[k][i - 1].label()
            for k, i in self.stages
        ]
        # Each event contributes to one pair of survival depths. This partition
        # supplies all within-strategy and cross-strategy shared MC fluctuations.
        pairs, which = np.unique(
            np.column_stack(self.depth), axis=0, return_inverse=True
        )
        membership = np.array([pairs[:, k] >= i for k, i in self.stages], float)
        groups = Groups(which.reshape(-1), len(pairs))
        self.count = (membership @ groups.n).astype(int)
        self.negative = (
            membership
            @ np.bincount(
                which.reshape(-1), weights=s.nominal < 0, minlength=len(pairs)
            )
        ).astype(int)
        self.shared = int(
            np.count_nonzero(
                (self.depth[0] == len(cfg.a)) & (self.depth[1] == len(cfg.b))
            )
        )
        self.only = tuple(int(self.count[j]) - self.shared for j in self.ends)
        self.identical = not any(self.only)
        self.signed = bool(np.any(s.nominal < 0))
        self.unit = "Σw" if s.mode == "sum" else "pb"
        masks = [self.depth[k] >= i for k, i in self.stages]
        self.labels = []
        values = []
        absolutes = []
        for label, raw in s.variations(cfg.points):
            w = raw / self.div
            require(not np.any((raw != 0) & (w == 0)), "Underflow after normalisation.")
            finite_weights(w)
            if not values:
                q = groups.total(w * w)
                self.raw = np.array([math.fsum(raw[m]) for m in masks])
            self.labels.append(label)
            # Direct reduction in event order preserves small signed residuals
            # and guarantees the same answer for identical sets in both chains.
            values.append([math.fsum(w[m]) for m in masks])
            absolutes.append(
                [math.fsum(abs(w[m])) for m in masks] if np.any(w < 0) else values[-1]
            )
        y = np.asarray(values)
        ab = np.asarray(absolutes)
        self.factor = 1e6 if self.unit == "pb" and np.max(abs(y)) >= 1e6 else 1.0
        self.display = "μb" if self.factor == 1e6 else self.unit
        self.yield_ = Series(y, square_cov(membership, q), s.members)
        self.previous = np.array(
            [j - 1 if i else j for j, (_, i) in enumerate(self.stages)]
        )
        self.lost = self.count[self.previous] - self.count

        def ratios(base):
            den = y[:, base]
            den_abs = ab[:, base]
            eff = divide(y, den, den_abs)
            grad = divide(
                membership - eff[0, :, None] * membership[base],
                den[0, :, None],
                den_abs[0, :, None],
            )
            return Series(eff, square_cov(grad, q), s.members), grad

        self.step, _ = ratios(self.previous)
        self.cumulative, g = ratios(np.zeros(len(self.stages), int))
        self.series = (self.yield_, self.step, self.cumulative)
        a, b = self.ends

        def delta(v, grad):
            diff = (v.y[:, b] - v.y[:, a])[:, None]
            return Series(diff, square_cov((grad[b] - grad[a])[None, :], q), s.members)

        self.difference = delta(self.yield_, membership)
        self.delta_eff = delta(self.cumulative, g)
        self.summary = {
            "rows": n,
            "shared": self.shared,
            "only_a": self.only[0],
            "only_b": self.only[1],
            "identical_ids": self.identical,
            "signed": self.signed,
            "unit": self.unit,
            "replicas": s.members,
            "scale_points": cfg.points if s.scales else 0,
            "difference_b_minus_a": self.difference.row(0),
            "efficiency_difference_b_minus_a": self.delta_eff.row(0),
        }
        for k, j in enumerate(self.ends):
            self.summary["AB"[k]] = {
                "survivors": int(self.count[j]),
                "yield": self.yield_.row(j),
                "cumulative": self.cumulative.row(j),
            }

    def mask(self, k, i):
        return self.depth[k] >= i

    def survivors(self, k):
        return [
            key
            for key, passed in zip(
                self.s.keys, self.mask(k, len(self.cfg.chains[k])), strict=True
            )
            if passed
        ]


def alternative():
    """JJ01 control: equal final counts, different event identities."""
    return (
        Cut("leading_pt_GeV", ">", 25),
        Cut("max_abs_eta", "<", 2.8),
        Cut("mass_GeV", ">", 130),
    )
