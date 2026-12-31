# SPDX-License-Identifier: GPL-3.0-only
"""Scalar functions of a fit. Use the Observables grammar and forward derivatives."""

import re
from dataclasses import dataclass
from math import pi

import numpy as np
from scipy.constants import c, electron_volt, hbar

from .expressions import Formula, Parser
from .inference import zscore

HBAR = hbar / electron_volt / 1e9
CONSTANTS = {"hbar": HBAR, "hbarc": HBAR * c * 1e15, "c_light": float(c), "pi": pi}
ALIASES = {"Γ": "Gamma", "γ": "gamma", "μ": "mu", "σ": "sigma"}
MAX_ROWS = 32
FUNCTIONS = ("sqrt", "ln", "log10", "exp", "abs", "sin", "cos", "tan", "hypot")
TRANSLATE = str.maketrans(
    {**ALIASES, "ℏ": "hbar", "π": "pi", "−": "-", "×": "*", "µ": "mu"}
)

# HBAR and hbar*c use GeV. The factor converts their numerators to the
# fitted X unit, leaving the denominator a single parameter for inverse CIs.
ENERGY_FACTORS = {
    "GeV": "1", "MeV": "1000", "keV": "1e6", "eV": "1e9", "TeV": "0.001"
}
WIDTH_PRESETS = {
    "lifetime": ("Lifetime", "tau", "hbar", "s"),
    "proper_length": ("Proper decay length", "ctau", "hbarc", "fm"),
}


LEGACY_TEMPLATES = (
    Formula("tau", "hbar / Gamma", "s"),
    Formula("ctau", "hbarc / Gamma", "fm"),
)


class LegacyWidth(Formula):
    """UX-16 stored its two built-in recipes as plain three-field rows."""


@dataclass(frozen=True)
class WidthPreset(Formula):
    preset: str = ""
    input_unit: str = ""
    input_column: str = ""


def energy_unit(study, x):
    """Match a single explicit energy label. Reject compound or competing units."""
    label = study.label(x) if study is not None else x
    match = re.fullmatch(r"([^\[\]]*)\[([^\[\]]+)\]\s*", label)
    if match is None:
        match = re.fullmatch(r"([^()\[\]]*)\(([^()]+)\)\s*", label)
    if match:
        base, token = match.groups()
        token = token.strip()
    else:
        if any(char in label for char in "[]()") or "_" not in label:
            return None
        base, token = label.rstrip().rsplit("_", 1)
    competing = set(re.split(r"[_\s()]+", base)).intersection(ENERGY_FACTORS)
    if competing - {token}:
        return None
    return token if token in ENERGY_FACTORS else None


def width_recipe(preset, x, unit, name=None):
    _, default, symbol, output = WIDTH_PRESETS[preset]
    if unit != "GeV":
        symbol += " * " + ENERGY_FACTORS[unit]
    return WidthPreset(
        default if name is None else name, symbol + " / Gamma", output, preset, unit, x
    )


def preset_key(item):
    if isinstance(item, WidthPreset):
        return item.preset
    if isinstance(item, LegacyWidth):
        return "lifetime" if item.unit == "s" else "proper_length"
    return None


def resolved(item, study, r):
    """User-confirmed units are valid only for the X column they describe."""
    key = preset_key(item)
    if key is None:
        return item
    x = r.spec.x
    unit = energy_unit(study, x)
    if unit is None and isinstance(item, WidthPreset) and x == item.input_column:
        unit = item.input_unit
    if unit is None:
        title = WIDTH_PRESETS[key][0]
        raise ValueError(f"Confirm Γ unit in Presets → {title} for '{x}'.")
    return width_recipe(key, x, unit, item.name)


def names(r):
    return tuple(ALIASES.get(key, key) for key in r.names)


def compiled(recipe, r):
    recipe.check()
    if not recipe.expression.isprintable():
        raise ValueError("Use a single line of plain text.")
    parser = Parser(recipe.expression.translate(TRANSLATE))
    try:
        tree, inputs = parser.finish()
    except ValueError as exc:
        raise ValueError(
            str(exc)
            .replace("numeric column", "fit parameter")
            .replace("column or function", "parameter or function")
            .replace("Use the Functions menu.", "See the formula help.")
        ) from None
    keys = names(r)
    for key in inputs:
        if key not in keys and key not in CONSTANTS:
            raise ValueError(f"Unknown parameter '{key}'. Use " + ", ".join(keys) + ".")
    if not set(keys).intersection(inputs):
        raise ValueError("Include at least one fit parameter.")
    return tree


def formulas(study, r):
    # Preserve unchanged /3 rows in GeV. A new unit needs an explicit /4
    # binding so the saved expression includes its conversion.
    rows = study.fit_quantities.get(r.spec.model, ())
    unit = energy_unit(study, r.spec.x)
    if unit is None:
        return rows
    return tuple(
        width_recipe(preset_key(item), r.spec.x, unit, item.name)
        if preset_key(item) and not (unit == "GeV" and isinstance(item, LegacyWidth))
        else item
        for item in rows
    )


def unpack(rows, r, study=None, *, legacy=True):
    if not r.fitted or not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("Invalid derived quantities.")
    seen = set()
    items = []
    unit = energy_unit(study, r.spec.x)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid quantity definition.")
        if set(row) == {"name", "expression", "unit"}:
            recipe = Formula(**row)
            if legacy and recipe in LEGACY_TEMPLATES:
                recipe = LegacyWidth(**row)
        elif set(row) == {
            "name", "expression", "unit", "preset", "input_unit", "input_column"
        }:
            recipe = WidthPreset(**row)
            if (
                not all(isinstance(value, str) for value in row.values())
                or recipe.preset not in WIDTH_PRESETS
                or recipe.input_unit not in ENERGY_FACTORS
                or (unit is not None and unit != recipe.input_unit)
                or recipe != width_recipe(
                    recipe.preset, r.spec.x, recipe.input_unit, recipe.name
                )
            ):
                raise ValueError("Confirm the width preset and Γ unit for this X column.")
            # A user-confirmed unit applies to the fitted Γ, not just one row.
            unit = recipe.input_unit
        else:
            raise ValueError("Invalid quantity definition.")
        compiled(recipe, r)
        if recipe.name in seen:
            raise ValueError("Duplicate derived quantity.")
        seen.add(recipe.name)
        items.append(recipe)
    return tuple(items)


@dataclass(frozen=True)
class Estimate:
    value: float
    error: float
    lower: float | None
    upper: float | None
    method: str


def evaluate(recipe, r, study=None):
    return _evaluate(resolved(recipe, study, r), r)


def _evaluate(recipe, r):
    """Each node returns its value, gradient and fit-parameter dependence."""
    tree = compiled(recipe, r)
    keys = names(r)
    eye = np.eye(len(keys))
    zero = np.zeros(len(keys))
    confidence = zscore(r.spec.confidence)
    reciprocal = None

    def walk(node):
        nonlocal reciprocal
        op = node[0]
        if op == "literal":
            return np.float64(node[1]), zero, False
        if op == "field":
            if node[1] in CONSTANTS:
                return np.float64(CONSTANTS[node[1]]), zero, False
            i = keys.index(node[1])
            return np.float64(r.parameters[i]), eye[i], True
        x, dx, dep = walk(node[1])
        if op == "pos":
            return x, dx, dep
        if op == "neg":
            return -x, -dx, dep
        if len(node) == 3:
            y, dy, other = walk(node[2])
            active = dep or other
            if op == "+":
                return x + y, dx + dy, active
            if op == "-":
                return x - y, dx - dy, active
            if op == "*":
                return x * y, dx * y + dy * x, active
            if op == "/":
                if y == 0:
                    raise ValueError("Division by zero at the fitted value.")
                if node is tree and not dep and node[2][0] == "field":
                    reciprocal = (x, keys.index(node[2][1]))
                return x / y, (dx - (x / y) * dy) / y, active
            if op == "hypot":
                v = np.hypot(x, y)
                return v, dx * (x / v) + dy * (y / v), active
            if op in ("**", "^"):
                if (x == 0 and y <= 0) or (x <= 0 and (other or y != np.floor(y))):
                    raise ValueError("The power needs a differentiable real value.")
                v = x**y
                if other:
                    return v, v * (dy * np.log(x) + y * dx / x), active
                return v, zero if y == 0 else (y * x ** (y - 1)) * dx, active
        if op == "sqrt" and x > 0:
            v = np.sqrt(x)
            return v, dx / (2 * v), dep
        if op == "abs" and x != 0:
            return abs(x), dx * np.sign(x), dep
        if op == "exp":
            v = np.exp(x)
            return v, dx * v, dep
        if op == "ln" and x > 0:
            return np.log(x), dx / x, dep
        if op == "log10" and x > 0:
            return np.log10(x), dx / x / np.log(10.0), dep
        if op == "sin":
            return np.sin(x), np.cos(x) * dx, dep
        if op == "cos":
            return np.cos(x), -np.sin(x) * dx, dep
        if op == "tan":
            return np.tan(x), dx / np.cos(x) ** 2, dep
        if op in FUNCTIONS:
            raise ValueError(f"{op} needs a differentiable value at this fit.")
        raise ValueError(
            f"Unsupported function '{op}'. Use " + ", ".join(FUNCTIONS) + "."
        )

    try:
        with np.errstate(all="raise"):
            value, g, _ = walk(tree)
            if not (np.isfinite(value) and np.isfinite(g).all()):
                raise ValueError("Non-finite value or derivative.")
            # Fixed parameters have zero rows and columns in the full covariance.
            variance = g @ r.covariance @ g
            if not np.isfinite(variance) or variance < 0:
                raise ValueError("Unreliable propagated variance.")
            err = np.sqrt(variance)
            low, high = value - confidence * err, value + confidence * err
            method = "Local normal"
            if err == 0:
                method = (
                    "Fixed inputs"
                    if not np.any(g[r.free]) and np.any(g)
                    else "Zero gradient"
                )
                low = high = None
            elif reciprocal is not None:
                numerator, i = reciprocal
                a, b = (end[i] for end in r.ci)
                if a <= 0 <= b:
                    low = high = None
                    method = "CI crosses zero"
                else:
                    low, high = sorted((numerator / a, numerator / b))
                    method = "Inverted limits"
            return Estimate(
                float(value),
                float(err),
                None if low is None else float(low),
                None if high is None else float(high),
                method,
            )
    except (ArithmeticError, FloatingPointError):
        raise ValueError(
            "Out of range or undefined derivative. Check units and denominators."
        ) from None


def records(study, r):
    """A refit may invalidate an expression. Never show the old numerical answer."""
    for item in formulas(study, r):
        try:
            item = resolved(item, study, r)
            result = _evaluate(item, r)
        except ValueError as exc:
            yield item, None, str(exc)
        else:
            yield item, result, ""
