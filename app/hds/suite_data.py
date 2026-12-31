# SPDX-License-Identifier: GPL-3.0-only
"""Two short routes into the existing scientific editors, using the archived suite exports."""

from dataclasses import replace

import numpy as np

from . import decision_io, distribution_io
from .data import Cut, Study
from .decisions import Decisions, initial
from .distributions import Result, calculate

THRESHOLDS = (20, 25, 30, 35, 40)
RULES = ("LZ 2025", "XENON1T", "PandaX-4T")


def mass(source=None, pt=20):
    if pt not in THRESHOLDS:
        raise ValueError("Unknown dimuon threshold.")
    base = source if source is not None else distribution_io.example("mass")
    s = Study(base.src)
    s.cuts = [Cut("pt_min_GeV", ">", str(pt)), *base.cuts[1:]]
    s.distribution = replace(
        base.distribution, title=f"Dimuon mass by recoil   ·   min pT > {pt} GeV"
    )
    s.page = 17
    s.refresh()
    if not len(s.ids):
        return s, Result(s.distribution, [], 0, 0, edges=np.arange(66, 117))
    low = s.src.values("recoil_GeV")[s.ids] < 20
    if low.all() or not low.any():
        s.distribution = replace(s.distribution, stack=False)
    return s, calculate(s, s.distribution)


def recoil_counts(result):
    """Keep *both* colours stable even when one or both populations vanish."""
    bins = np.zeros((2, 50), dtype=np.int64)
    for a in result.samples:
        bins[int("≥" in a.name)] = a.data["n"][1:-1]
    return bins


def dark(source=None, keys="ABC"):
    if not keys or keys != "".join(k for k in "ABC" if k in keys):
        raise ValueError("Keep at least one limit.")
    base = source if source is not None else decision_io.from_hdms()
    s = Study(base.src, constraints=base.constraints, page=19)
    cfg = initial(s)
    if len(cfg.rules) > 3 or any(k not in "ABC"[: len(cfg.rules)] for k in keys):
        raise ValueError("Select available SI limits only.")
    s.decisions = replace(
        cfg, expression=" AND ".join(keys), focus="ABC".index(keys[0])
    )
    return s, Decisions(s, s.decisions)
