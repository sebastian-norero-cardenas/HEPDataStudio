# SPDX-License-Identifier: GPL-3.0-only
"""Bin descriptions and inspection statistics independent of the Qt presentation."""

from dataclasses import dataclass

import numpy as np

from .spectrum import MISSING

# Unit hints are taken from the column suffix. They never rescale measurements.
UNITS = {"us": "µs", "ns": "ns", "ms": "ms", "ps": "ps", "GeV": "GeV",
         "MeV": "MeV", "TeV": "TeV", "keV": "keV", "eV": "eV"}


def unit(field):
    suffix = field.rpartition("_")[2] if "_" in field else ""
    return " " + UNITS[suffix] if suffix in UNITS else ""


def widths(spec, index=None, *, study=None):
    edges = spec.edges
    suffix = unit(spec.field)
    if study is not None:
        # Use the explicit unit supplied in Observables, without changing the values.
        explicit = next((f.unit for f in study.src.formulas if f.name == spec.field), "")
        if explicit:
            suffix = " " + explicit
    if index is not None:
        return f"Width  {edges[index+1]-edges[index]:.8g}{suffix}"
    steps = np.diff(edges)
    low, high = steps.min(), steps.max()
    if np.isclose(low, high, atol=0, rtol=1e-12):
        return f"Width  {steps.mean(dtype=np.longdouble):.8g}{suffix}"
    return f"Widths  {low:.7g} – {high:.7g}{suffix}"


def fraction(count, total):
    return f"{count / total:.2%}" if total else "—"


def runs(keys):
    """Inclusive ranges of adjacent bin indices, in ascending order."""
    result = []
    for k in sorted(set(keys)):
        if result and k == result[-1][1] + 1:
            result[-1] = result[-1][0], k
        else:
            result.append((k, k))
    return result


@dataclass(frozen=True)
class Inspection:
    ids: np.ndarray
    caption: str
    share: str
    summary: str
    cuts: tuple


def inspect_bins(study, distribution, keys):
    """Inspect exact, unbinned values, preserving row identity and source order."""
    d = distribution
    keys = sorted(set(keys))
    if not keys or keys[0] < MISSING or keys[-1] > len(d.counts):
        raise ValueError("Choose a bin or a flow.")
    spec = d.spec
    is_flow = keys[0] < 0 or keys[-1] == len(d.counts)
    if is_flow and len(keys) != 1:
        raise ValueError("Inspect missing values and tails separately.")
    ids = study.ids[np.isin(d.slots, keys)]
    cuts = ()
    if is_flow:
        k = keys[0]
        name = d.bounds(k)
        share = fraction(len(ids), len(study.ids)) + " of selected"
        if k != MISSING:
            cuts = tuple(d.filters(k))
    else:
        spans = runs(keys)
        share = fraction(len(ids), d.n) + " in range"
        if len(keys) == 1:
            name = f"Bin {keys[0]+1}   ·   {d.bounds(keys[0])}"
        else:
            labels = ", ".join(str(i+1) if i == j else f"{i+1}–{j+1}" for i, j in spans)
            name = "Bins " + labels
        # Two inequalities can encode exactly one contiguous interval.
        if len(spans) == 1:
            cuts = (d.filters(keys[0])[0], d.filters(keys[-1])[1])
    summary = "No finite entries"
    if len(ids) and keys[0] != MISSING:
        a = study.src.values(spec.field)[ids].astype(np.longdouble)
        summary = "    ·    ".join(
            f"{label}  {value:.6g}" for label, value in (
                ("Mean", a.mean()), ("Median", np.median(a)),
                ("σ (N)", a.std(ddof=0)), ("Min", a.min()), ("Max", a.max()),
            )
        )
    return Inspection(ids, name, share, summary, cuts if len(ids) else ())
