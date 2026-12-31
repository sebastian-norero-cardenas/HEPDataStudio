# SPDX-License-Identifier: GPL-3.0-only
"""Named, ordered selections over the full source. A missing measurement is not a veto."""

from dataclasses import dataclass, replace

import numpy as np

from .data import EXAMPLES, OPS, Cut, Study, load

LABELS = ("Pass", "Fail", "Review", "Fail + review")
STATES = ("pass", "fail", "review", "fail_review")
MAX_REGIONS, MAX_CUTS = 32, 64


@dataclass(frozen=True)
class Rule:
    name: str
    op: str
    text: str
    enabled: bool = True

    @property
    def cut(self):
        return Cut(self.name, self.op, self.text)

    @property
    def label(self):
        return f"{self.name} {self.op} {self.text}"


@dataclass(frozen=True)
class Region:
    name: str
    rules: tuple[Rule, ...] = ()

    def check(self, src):
        if (
            not isinstance(self.name, str)
            or not self.name.isprintable()
            or not self.name.strip()
            or len(self.name) > 60
        ):
            raise ValueError("Use a region name of 1–60 printable characters.")
        if len(self.rules) > MAX_CUTS:
            raise ValueError("At most 64 cuts per region.")
        for rule in self.rules:
            if not isinstance(rule.name, str) or rule.name not in src.numeric.columns:
                raise ValueError(f"Missing numeric column · {str(rule.name)[:80]}")
            if not (
                rule.op in OPS
                and type(rule.enabled) is bool
                and isinstance(rule.text, str)
                and len(rule.text) <= 128
                and rule.text.isprintable()
            ):
                raise ValueError("Invalid comparison.")
            src.threshold(rule.cut)
        return self


@dataclass(frozen=True)
class Book:
    items: tuple[Region, ...]
    active: int
    x: str | None
    y: str
    logx: bool = False
    logy: bool = False

    @property
    def region(self):
        return self.items[self.active]

    @property
    def fields(self):
        return {self.x, self.y} | {r.name for item in self.items for r in item.rules}

    def check(self, src):
        if not (
            1 <= len(self.items) <= MAX_REGIONS
            and type(self.active) is int
            and 0 <= self.active < len(self.items)
        ):
            raise ValueError("Choose 1–32 regions and a valid active region.")
        names = {item.check(src).name.strip().casefold() for item in self.items}
        if len(names) != len(self.items):
            raise ValueError("Use a distinct name for every region.")
        cols = src.numeric.columns
        if not (
            (self.x is None or self.x in cols)
            and self.y in cols
            and type(self.logx) is bool
            and type(self.logy) is bool
        ):
            raise ValueError("Choose numeric axes.")
        return self

    def edit(self, item):
        i = self.active
        return replace(self, items=(*self.items[:i], item, *self.items[i + 1 :]))

    def append(self, item):
        return replace(self, items=(*self.items, item), active=len(self.items))

    def remove(self):
        if len(self.items) == 1:
            raise ValueError("Keep at least one region.")
        i = self.active
        return replace(
            self, items=self.items[:i] + self.items[i + 1 :], active=max(0, i - 1)
        )

    def unique(self, name):
        taken = {k.name.strip().casefold() for k in self.items}
        new = name
        i = 1
        while new.strip().casefold() in taken:
            i += 1
            new = f"{name[:53]} ({i})"
        return new


def from_cuts(name, cuts):
    return Region(name, tuple(Rule(c.name, c.op, c.text) for c in cuts))


def initial(s):
    return Book(
        (from_cuts("Study filters" if s.cuts else "Region 1", s.cuts),),
        0,
        s.x,
        s.y,
        s.logx,
        s.logy,
    ).check(s.src)


def counts(code):
    return tuple(np.bincount(code, minlength=4).tolist())


def fraction(n, d):
    return n / d if d else None


class Flow:
    """Evaluate every enabled rule for every row, including earlier failures."""

    def __init__(self, src, reg):
        self.src = src
        self.region = reg.check(src)
        self.code = np.zeros(src.size, dtype=np.uint8)
        self.steps = []
        self.tests = []
        self.enabled = []
        before = src.size
        for j, r in enumerate(reg.rules):
            if not r.enabled:
                continue
            self.enabled.append(j)
            passed_rule = src.check_cut(r.cut)
            test = np.where(
                passed_rule.is_null().to_numpy(),
                2,
                ~passed_rule.fill_null(False).to_numpy(),
            ).astype(np.uint8)
            self.tests.append(test)
            _, veto, unknown, _ = counts(test[self.code == 0])
            self.code |= test
            passed, failed, review, both = counts(self.code)
            self.steps.append(
                {
                    "step": len(self.tests),
                    "rule": j + 1,
                    "field": r.name,
                    "op": r.op,
                    "value": r.text,
                    "before": before,
                    "new_fail": veto,
                    "new_review": unknown,
                    "passed": passed,
                    "failed": failed,
                    "review": review,
                    "both": both,
                    "efficiency": fraction(passed, before),
                    "acceptance": fraction(passed, src.size),
                }
            )
            before = passed
        self.totals = counts(self.code)
        self.ids = np.flatnonzero(self.code == 0)

    def audit(self):
        return {
            "name": self.region.name,
            "counts": list(self.totals),
            "steps": self.steps,
        }


def selected_study(s):
    """New, independent filters on the same immutable source, retaining all source row numbers."""
    b = s.regions.check(s.src)
    target = Study(s.src)
    target.x, target.y, target.logx, target.logy = b.x, b.y, b.logx, b.logy
    target.cuts = [r.cut for r in b.region.rules if r.enabled]
    target.page = 5 if s.src.numeric.width >= 2 else 1
    target.regions = b
    target.refresh()
    return target


def example(kind="zp"):
    if kind == "dimuon":
        s = Study(load(EXAMPLES / "CW_pares.csv"))
        cuts = (
            Rule("pt_min_GeV", ">", "20"),
            Rule("abs_eta_max", "<", "2.4"),
            Rule("mass_GeV", ">", "66"),
            Rule("mass_GeV", "<", "116"),
            Rule("recoil_GeV", "<", "350"),
        )
        s.regions = Book(
            (Region("Dimuon selection", cuts), Region("Fiducial", cuts[:2])),
            0,
            "mass_GeV",
            "pt_min_GeV",
        )
    else:
        s = Study(load(EXAMPLES / "ZpPortal_77.14.csv"))
        cuts = (
            Rule("omega_h2", "≤", "0.12"),
            Rule("SI_LZ5T_ratio", "≤", "1"),
            Rule("SI_XENON1T_ratio", "≤", "1"),
            Rule("SDn_LZ5T_ratio", "≤", "1"),
        )
        s.regions = Book(
            (
                Region("ZpPortal · Joint limits", cuts),
                Region("Relic density", cuts[:1]),
                Region("Direct detection", cuts[1:]),
            ),
            0,
            "mass_GeV",
            "omega_h2",
            False,
            True,
        )
    s.x, s.y, s.logx, s.logy = s.regions.x, s.regions.y, s.regions.logx, s.regions.logy
    s.color = None
    s.page = 8
    s.refresh()
    return s
