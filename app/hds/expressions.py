# SPDX-License-Identifier: GPL-3.0-only
"""Small vector expression language. No Python expressions, reflection or implicit joins."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace

import numpy as np
import polars as pl

from .data import EXAMPLES, Cut, Source, Study, load, number

# First invalid operand, in written order, determines the reported reason.
REASONS = (
    "Valid",
    "Missing input",
    "Nonfinite input",
    "Zero divisor",
    "Domain",
    "Overflow",
    "Underflow",
    "Inexact real conversion",
)
UNARY = {
    "abs": np.abs,
    "sqrt": np.sqrt,
    "exp": np.exp,
    "ln": np.log,
    "log10": np.log10,
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "asin": np.arcsin,
    "acos": np.arccos,
    "atan": np.arctan,
    "sinh": np.sinh,
    "cosh": np.cosh,
    "tanh": np.tanh,
}
BINARY = {"min": np.minimum, "max": np.maximum, "hypot": np.hypot, "atan2": np.arctan2}
OPS = {
    "+": np.add,
    "-": np.subtract,
    "/": np.divide,
    "*": np.multiply,
    "^": np.power,
    "**": np.power,
}
PRECEDENCE = {"+": 10, "-": 10, "*": 20, "/": 20, "^": 40, "**": 40}
IDENT = r"[a-zA-Z_][a-zA-Z_0-9]*"
FIELD = IDENT + r"(?:\." + IDENT + r")*"
TOKEN = re.compile(
    r"(?P<num>(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?)"
    r"|(?P<id>" + FIELD + r")|(?P<key>\[(?:[^\]]|\]\])+\])"
    r"|(?P<op>\*\*|[-+*/^(),])|(?P<space>\s+)"
)
VERSION = "hds.numeric/1"


@dataclass(frozen=True)
class Formula:
    name: str
    expression: str
    unit: str = ""

    @property
    def label(self):
        return self.name + (f" [{self.unit}]" if self.unit else "")

    def check(self):
        if (
            not isinstance(self.name, str)
            or len(self.name) > 40
            or not re.fullmatch(IDENT, self.name)
        ):
            raise ValueError(
                "Use a column name of up to 40 letters, digits or underscores. Start with a letter or _."
            )
        if (
            not isinstance(self.unit, str)
            or len(self.unit) > 20
            or not self.unit.isprintable()
            or "$" in self.unit
        ):
            raise ValueError("Use a short, plain unit label, up to 20 characters.")
        if (
            not isinstance(self.expression, str)
            or not self.expression.strip()
            or len(self.expression) > 512
        ):
            raise ValueError("Enter an expression of 1–512 characters.")


def reference(key):
    return key if re.fullmatch(FIELD, key) else "[" + key.replace("]", "]]") + "]"


@dataclass(frozen=True)
class Result:
    values: np.ndarray
    status: np.ndarray
    inputs: tuple[str, ...] = ()

    exact: tuple | None = None
    unsigned: bool = False

    def stats(self):
        return dict(
            zip(
                REASONS,
                np.bincount(self.status, minlength=len(REASONS)).tolist(),
                strict=True,
            )
        )


class Parser:
    """Arithmetic grammar with right-associative powers and real-valued calls."""

    def __init__(self, text, typed=False):
        self.typed = typed
        self.tokens = []
        pos = 0
        while pos < len(text):
            token = TOKEN.match(text, pos)
            if token is None:
                raise ValueError(f"Unexpected character at position {pos + 1}.")
            if token.lastgroup != "space":
                self.tokens.append((token.lastgroup, token[0], pos + 1))
            if len(self.tokens) > 128:
                raise ValueError(
                    "Expression too long. Split it into intermediate observables."
                )
            pos = token.end()
        self.tokens.append(("end", "", pos + 1))
        self.i = 0
        self.inputs = []

    def take(self, expected):
        _, token, pos = self.tokens[self.i]
        if token != expected:
            raise ValueError(f"Expected '{expected}' at position {pos}.")
        self.i += 1

    def parse(self, threshold=0):
        kind, t, pos = self.tokens[self.i]
        self.i += 1
        if t in ("+", "-"):
            a = ("pos" if t == "+" else "neg", self.parse(30))
        elif t == "(":
            a = self.parse()
            self.take(")")
        elif kind == "num":
            # Explicit scientific notation (e.g. 1e36) denotes a real scale.
            # Integer literals keep the CSV reader's exactness requirement.
            if "e" in t.lower():
                value = float(t)
                if not np.isfinite(value) or (
                    value == 0
                    and any(c in "123456789" for c in t.lower().split("e")[0])
                ):
                    raise ValueError("Scientific literal outside binary64 range.")
            else:
                if self.typed and t.isdecimal():
                    value = int(t)
                    if value > 2**64 - 1:
                        raise ValueError("Integer literal outside 64-bit range.")
                else:
                    value = number(t)
            a = ("literal", value)
        elif kind == "id" and self.tokens[self.i][1] == "(":
            if t not in UNARY and t not in BINARY:
                raise ValueError(f"Unknown function '{t}'. Use the Functions menu.")
            self.take("(")
            a = (t, self.parse())
            if t in BINARY:
                self.take(",")
                a += (self.parse(),)
            self.take(")")
        elif kind in ("key", "id"):
            name = t if kind == "id" else t[1:-1].replace("]]", "]")
            if name not in self.inputs:
                self.inputs.append(name)
            a = ("field", name)
        else:
            raise ValueError(
                f"Expected a number, column or function at position {pos}."
            )
        while (op := self.tokens[self.i][1]) in PRECEDENCE and PRECEDENCE[
            op
        ] >= threshold:
            self.i += 1
            a = (op, a, self.parse(PRECEDENCE[op] + (op not in ("^", "**"))))
        return a

    def finish(self):
        tree = self.parse()
        if self.tokens[self.i][0] != "end":
            raise ValueError(
                f"Expected an operator at position {self.tokens[self.i][2]}."
            )
        if not self.inputs:
            raise ValueError("Include a numeric column in the expression.")
        return tree, tuple(self.inputs)


def integer_result(seq, status, unsigned=False):
    vals = tuple(seq)
    projection = np.array(
        [float(x) if x is not None and int(float(x)) == x else np.nan for x in vals]
    )
    return Result(projection, status, exact=vals, unsigned=unsigned)


def to_real(res):
    if res.exact is None:
        return res
    st = res.status.copy()
    st[(st == 0) & ~np.isfinite(res.values)] = 7
    return Result(res.values, st)


def integral(op, a, b=None):
    ops = {
        "+": lambda x, y: x + y,
        "-": lambda x, y: x - y,
        "*": lambda x, y: x * y,
        "neg": lambda x, y: -x,
        "abs": lambda x, y: abs(x),
        "min": min,
        "max": max,
    }
    fn = ops[op]
    st = a.status.copy() if b is None else np.where(a.status, a.status, b.status)
    vals = []
    unsigned = a.unsigned or (b is not None and b.unsigned)
    for i, x in enumerate(a.exact):
        v = None if st[i] else fn(x, b.exact[i] if b else None)
        if v is not None and not -(2**63) <= v <= (
            2**64 - 1 if unsigned else 2**63 - 1
        ):
            v = None
            st[i] = 5
        vals.append(v)
    # A result column has a single physical type. Prefer signed when possible.
    u = any(x is not None and x > 2**63 - 1 for x in vals)
    if u:
        for i, v in enumerate(vals):
            if v is not None and v < 0:
                st[i] = 5
                vals[i] = None
    return integer_result(vals, st, u)


def calculate(node, get, n):
    op = node[0]
    if op == "field":
        return get(node[1])
    if op == "literal":
        if type(node[1]) is int:
            return integer_result(
                (node[1],) * n, np.zeros(n, dtype=np.uint8), node[1] > 2**63 - 1
            )
        return Result(np.full(n, node[1], dtype=float), np.zeros(n, dtype=np.uint8))
    a = calculate(node[1], get, n)
    if op == "pos":
        return a
    if a.exact is not None and op in ("neg", "abs"):
        return integral(op, a)
    if op == "neg":
        return Result(-a.values, a.status)
    if len(node) == 3:
        b = calculate(node[2], get, n)
        if (
            op in ("+", "-", "*", "min", "max")
            and a.exact is not None
            and b.exact is not None
        ):
            return integral(op, a, b)
        b = to_real(b)
    a = to_real(a)
    x = a.values
    if len(node) == 3:
        y = b.values
        status = np.where(a.status, a.status, b.status)
        v = (OPS.get(op) or BINARY[op])(x, y)
        if op == "/":
            status[(status == 0) & (y == 0)] = 3
        if op in ("^", "**"):
            status[(status == 0) & (x == 0) & (y <= 0)] = 4
        if op == "atan2":
            status[(status == 0) & (x == 0) & (y == 0)] = 4
        if op in ("*", "/", "^", "**"):
            status[(status == 0) & (v == 0) & (x != 0) & (y != 0)] = 6
    else:
        status = a.status.copy()
        v = UNARY[op](x)
        if op in ("log10", "ln"):
            status[(status == 0) & (x <= 0)] = 4
        if op == "exp":
            status[(status == 0) & (v == 0)] = 6
    status[(status == 0) & np.isnan(v)] = 4
    status[(status == 0) & np.isinf(v)] = 5
    v[status != 0] = np.nan
    return Result(v, status)


def derive(src: Source, formulas):
    """Return a fresh augmented view. A failed edit cannot change the active study."""
    formulas = tuple(formulas)
    if len(formulas) > 24:
        raise ValueError("Up to 24 observables per study.")
    old = [f.name for f in src.formulas]
    raw = src.raw.drop(old) if old else src.raw
    numeric = src.numeric.drop(old) if old else src.numeric
    profile = src.profile[: raw.width]
    integers = {k: v for k, v in src.integers.items() if k not in old}
    trees = {}
    reserved = {k.strip() for k in raw.columns}
    for f in formulas:
        f.check()
        if f.name in reserved or f.name in trees:
            raise ValueError(f"Column '{f.name}' already exists. Enter a unique name.")
        trees[f.name] = Parser(f.expression, src.recipe is not None).finish()

    cache = {}
    pending = []

    def resolve(key):
        if key in cache:
            return cache[key]
        if key in pending:
            raise ValueError("Circular reference  ·  " + " → ".join(pending + [key]))
        if key in trees:
            pending.append(key)
            node, deps = trees[key]
            for dep in deps:
                resolve(dep)
            res = calculate(node, resolve, src.size)
            pending.pop()
            res = replace(res, inputs=deps)
        elif key in integers:
            col = integers[key]
            res = integer_result(
                col.to_list(),
                col.is_null().to_numpy().astype(np.uint8),
                col.dtype == pl.UInt64,
            )
        elif key in numeric.columns:
            values = numeric[key].to_numpy()
            st = np.zeros(src.size, dtype=np.uint8)
            st[~np.isfinite(values)] = 2
            st[numeric[key].is_null().to_numpy()] = 1
            if st.any():
                values = np.where(st, np.nan, values)
            res = Result(values, st)
        elif key in raw.columns:
            raise ValueError(f"Column '{key}' has no numeric profile. Check Columns.")
        else:
            raise ValueError(f"Unknown column '{key}'. Insert it from the list.")
        cache[key] = res
        return res

    results = {}
    with np.errstate(all="ignore"):
        for f in formulas:
            results[f.name] = resolve(f.name)
    texts = []
    nums = []
    for f in formulas:
        res = results[f.name]
        if res.exact is not None:
            from .ingest import integer_data

            series, real, info = integer_data(
                f.name, res.exact, "UInt64" if res.unsigned else "Int64"
            )
            integers[f.name] = series
            texts.append(series.cast(pl.String).fill_null(""))
            nums.append(real)
            info[-1] += f" · {f.expression}"
            profile.append(info)
            continue
        val = results[f.name].values
        good = val[np.isfinite(val)]
        # Polars' float serialization is round-trip. Missing cells remain blank.
        series = pl.Series(f.name, val, nan_to_null=True)
        texts.append(series.cast(pl.String).fill_null(""))
        nums.append(series)
        profile.append(
            [
                f.name,
                "Derived",
                f"{good.size:,}",
                f"{src.size - good.size:,}",
                "0",
                str(good.min()) if good.size else "—",
                str(good.max()) if good.size else "—",
                f.label + " = " + f.expression,
            ]
        )
    if formulas:
        raw = raw.hstack(texts)
        numeric = numeric.hstack(nums)
    return replace(
        src,
        raw=raw,
        numeric=numeric,
        profile=profile,
        formulas=formulas,
        results=results,
        integers=integers,
    )


def provenance(src):
    return {
        "engine": ("hds.numeric/2" if src.recipe else VERSION),
        "definitions": [asdict(f) for f in src.formulas],
        "counts": {
            k: {a: b for a, b in v.stats().items() if src.recipe or a != REASONS[-1]}
            for k, v in src.results.items()
        },
        "ordering": "Checked 64-bit integer +, −, *, min, max, abs. Real calls require lossless inputs. See per-row status."
        if src.recipe
        else "Source order. Blank output = undefined. Units are labels. Binary64, radians, real powers.",
    }


def restore(src, doc):
    if (
        not isinstance(doc, dict)
        or doc.get("engine") != ("hds.numeric/2" if src.recipe else VERSION)
        or not isinstance(doc.get("definitions"), list)
    ):
        raise ValueError("Unknown expression format.")
    if not 1 <= len(doc["definitions"]) <= 24:
        raise ValueError("Invalid observable count.")
    rebuilt = derive(src, [Formula(**r) for r in doc["definitions"]])
    if doc.get("counts") != provenance(rebuilt)["counts"]:
        raise ValueError("Calculated validity counts differ from the saved study.")
    return rebuilt


def example():
    from .scans import Scan

    study = Study(
        derive(
            load(EXAMPLES / "ZpPortal.csv"),
            [
                Formula("relic_ratio", "omega_h2 / 0.12"),
                Formula("xi", "min(1, relic_ratio)"),
                Formula("sigma_SI", "(p_SI_pb + anti_p_SI_pb) / 2", "pb"),
                Formula("sigma_eff", "xi * sigma_SI", "pb"),
            ],
        )
    )
    study.x, study.y = "mass_GeV", "sigma_eff"
    study.logy = True
    study.scan = Scan(
        ("mass_GeV", "omega_h2", "sigma_SI", "sigma_eff"),
        (False, True, True, True),
        x=0,
        y=3,
        projection="Points",
        bins=12,
    )
    study.cuts = [Cut("relic_ratio", "≤", "1")]
    study.active_formula = study.y
    study.preview_axis = study.x
    study.preview_log = True
    study.preview_ref = "sigma_SI"
    study.page = 6
    study.refresh()
    return study


def dimuon_example():
    from .scans import Scan
    from .scans import example as scan_example

    study = scan_example("events")
    study.src = derive(
        study.src,
        [
            Formula("mT_pair", "hypot(mass_GeV, recoil_GeV)", "GeV"),
            Formula("pT_over_mT", "recoil_GeV / mT_pair"),
            Formula("delta_mT", "recoil_GeV^2 / (mT_pair + mass_GeV)", "GeV"),
        ],
    )
    study.scan = Scan(
        ("mass_GeV", "recoil_GeV", "mT_pair", "delta_mT"),
        (False, True, False, True),
        x=1,
        y=2,
        bins=32,
    )
    study.cuts.append(Cut("mT_pair", "≥", "100"))
    study.x, study.y = "recoil_GeV", "mT_pair"
    study.active_formula = study.y
    study.preview_axis = study.x
    study.page = 6
    study.refresh()
    return study
