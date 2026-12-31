# SPDX-License-Identifier: GPL-3.0-only
"""Local HEPData tables. Keep category identity, input order and error components."""

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .project import require

MAX_SIZE = 8 * 1024**2


def distinct(pairs):
    d = {}
    for k, v in pairs:
        require(
            isinstance(k, str) and k not in d, "Non-text or duplicate key in table."
        )
        d[k] = v
    return d


class DataLoader(yaml.SafeLoader):
    depth = 0
    count = 0

    def compose_node(self, parent, index):
        self.depth += 1
        self.count += 1
        require(
            self.depth <= 32 and self.count <= 350000, "Reduce table depth or size."
        )
        require(
            not self.check_event(yaml.AliasEvent), "Expand YAML aliases before import."
        )
        node = super().compose_node(parent, index)
        self.depth -= 1
        require(
            node.tag.split(":")[-1]
            in ("map", "seq", "int", "float", "null", "str", "bool"),
            "Use plain YAML data.",
        )
        return node

    def construct_mapping(self, node, deep=False):
        return distinct(self.construct_pairs(node, deep=deep))


# Treat bare identifiers such as 01, ON and 2026-01-01 as strings.
DataLoader.yaml_implicit_resolvers = {}
for tag, pattern, first in (
    ("null", r"^(?:~|null|Null|NULL|)$", "~nN\0"),
    ("int", r"^[-+]?(?:0|[1-9][0-9]*)$", "-+0123456789"),
    (
        "float",
        r"^[-+]?(?:(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?|[0-9]+[Ee][+-]?[0-9]+)$",
        "-+.0123456789",
    ),
):
    DataLoader.add_implicit_resolver(
        "tag:yaml.org,2002:" + tag,
        re.compile(pattern),
        list(first.replace("\0", "")) + ([""] if tag == "null" else []),
    )


def scalar(v):
    require(
        v is None
        or type(v) in (str, int, float)
        and (not isinstance(v, float) or math.isfinite(v)),
        "Expected a finite value, text or null.",
    )
    return v


def identity(cell):
    """Identity of a slice includes the bin when coordinates are binned."""
    parts = {k: scalar(cell[k]) for k in ("value", "low", "high") if k in cell}
    require(parts, "A fixed coordinate is missing.")
    return json.dumps(
        parts.get("value") if len(parts) == 1 and "value" in parts else parts,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def number(v, missing=False):
    scalar(v)
    if missing and (
        v is None or str(v).strip() in ("", "-", "—", "–", "N/A", "NA", "null")
    ):
        return None
    try:
        f = float(v)
    except (ValueError, TypeError, OverflowError) as e:
        raise ValueError(
            f"Expected a numerical coordinate, got {str(v)[:64]!r}."
        ) from e
    require(
        math.isfinite(f),
        "Finite values are required. Restrict open-ended bins before use.",
    )
    return f


def label(err):
    return str(err.get("label") or "(unlabelled)")


def error_map(cell):
    errors = cell.get("errors") or []
    require(
        isinstance(errors, list) and all(isinstance(e, dict) for e in errors),
        "Malformed error list.",
    )
    return distinct((label(e), e) for e in errors)


def limits(y, err):
    if err is None or y is None:
        return None, None

    def delta(t):
        if t is None or not str(t).strip():
            return None
        p = str(t).strip()
        return abs(y) * (number(p[:-1]) / 100) if p.endswith("%") else number(t)

    require(("symerror" in err) != ("asymerror" in err), "Choose one error convention.")
    if "symerror" in err:
        d = delta(err["symerror"])
        require(d is not None and d >= 0, "A symmetric error must be non-negative.")
        a, b = -d, d
    else:
        m = err["asymerror"]
        require(
            isinstance(m, dict) and "minus" in m and "plus" in m,
            "Expected minus and plus.",
        )
        a, b = delta(m["minus"]), delta(m["plus"])
        require(
            (a is None or a <= 0) and (b is None or b >= 0),
            "A band requires signed minus ≤ 0 and plus ≥ 0.",
        )
    lo = None if a is None else y + a
    hi = None if b is None else y + b
    for v in (lo, hi):
        require(v is None or math.isfinite(v), "Error endpoint out of range.")
    return lo, hi


@dataclass(frozen=True)
class Variable:
    name: str
    units: str
    values: tuple
    qualifiers: tuple = ()

    @property
    def title(self):
        return self.name + (f" [{self.units}]" if self.units else "")

    @property
    def errors(self):
        return tuple(dict.fromkeys(k for cell in self.values for k in error_map(cell)))


@dataclass(frozen=True)
class Table:
    xs: tuple
    ys: tuple
    kind: str
    meta: dict

    def choices(self, i):
        return tuple(dict.fromkeys(identity(c) for c in self.xs[i].values))


def variable(v):
    h = v["header"]
    name = h["name"]
    units = h.get("units") or ""
    q = v.get("qualifiers") or []
    vals = v["values"]
    require(
        isinstance(name, str)
        and name.strip()
        and isinstance(units, str)
        and isinstance(q, list)
        and all(isinstance(a, dict) for a in q),
        "Check headers or qualifiers.",
    )
    require(
        isinstance(vals, list) and all(isinstance(a, dict) for a in vals),
        "Check variable values.",
    )
    return Variable(name, units, tuple(vals), tuple(q))


def downloaded(obj):
    """Row-oriented JSON. Preserve qualifier groups even if names repeat."""
    rows = obj["values"]
    nx = len(rows[0]["x"])
    ny = len(rows[0]["y"])
    heads = []
    for h in obj["headers"]:
        count = int(h.get("colspan", 1))
        require(1 <= count <= 64, "Invalid header colspan.")
        heads.extend([h] * count)
    require(
        len(heads) == nx + ny and nx > 0 and ny > 0,
        "Check downloaded headers and variable counts.",
    )
    values = [[] for _ in heads]
    for row in rows:
        require(
            len(row["x"]) == nx and len(row["y"]) == ny,
            "Rows have inconsistent widths.",
        )
        cells = row["y"]
        if any("group" in cell for cell in cells):
            groups = distinct((str(cell["group"]), cell) for cell in cells)
            require(
                set(groups) == {str(j) for j in range(ny)},
                "Missing or duplicate Y group.",
            )
            cells = [groups[str(j)] for j in range(ny)]
        for v, cell in zip(values, row["x"] + cells, strict=True):
            v.append(cell)

    def header(h):
        name = h["name"]
        m = re.fullmatch(r"(.*?)\s*\[([^\[\]]+)\]\s*", name)
        return {"name": m[1].strip(), "units": m[2]} if m and not h.get("units") else h

    cols = [
        {"header": header(h), "values": v} for h, v in zip(heads, values, strict=True)
    ]
    for key, entries in (obj.get("qualifiers") or {}).items():
        offset = 0
        for rec in entries:
            a = int(rec.get("group", offset))
            b = a + int(rec.get("colspan", 1))
            require(0 <= a < b <= ny, "Check qualifier group.")
            for j in range(a, b):
                cols[nx + j].setdefault("qualifiers", []).append({**rec, "name": key})
            offset = b
    return cols[:nx], cols[nx:]


@lru_cache(maxsize=8)
def parse(name, raw):
    require(0 < len(raw) <= MAX_SIZE, "Select a local data table of at most 8 MiB.")
    text = raw.decode("utf-8-sig")
    ext = Path(name).suffix.lower()
    try:
        if ext in (".yaml", ".yml"):
            obj = yaml.load(text, Loader=DataLoader)
        elif ext == ".json":
            obj = json.loads(
                text,
                object_pairs_hook=distinct,
                parse_constant=lambda _: number("invalid JSON"),
            )
        else:
            raise ValueError("Select a YAML or JSON data table.")
        require(
            isinstance(obj, dict),
            "Select one data table instead of a submission manifest.",
        )
        if "headers" in obj:
            xx, yy = downloaded(obj)
            kind = "HEPData · row JSON"
        else:
            require(
                "independent_variables" in obj and "dependent_variables" in obj,
                "Choose a table with independent_variables and dependent_variables.",
            )
            xx, yy = obj["independent_variables"], obj["dependent_variables"]
            kind = "HEPData · " + ("JSON" if ext == ".json" else "YAML")
        require(
            xx and yy and len(xx) + len(yy) <= 64,
            "Choose 1–64 variables, including X and Y.",
        )
        xs, ys = tuple(map(variable, xx)), tuple(map(variable, yy))
        n = len(xs[0].values)
        require(
            1 <= n <= 50000 and all(len(c.values) == n for c in xs + ys),
            "Use equal column lengths, 1–50,000 rows.",
        )
        meta = {
            k: obj[k]
            for k in (
                "doi",
                "name",
                "table_doi",
                "location",
                "description",
                "qualifiers",
            )
            if k in obj
        }
        json.dumps([meta, [c.qualifiers for c in ys]], allow_nan=False)
        return Table(xs, ys, kind, meta)
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        yaml.YAMLError,
        RecursionError,
        OverflowError,
    ) as e:
        raise ValueError(f"Cannot map this data table. {str(e)[:240]}") from e


@dataclass(frozen=True)
class Point:
    row: int
    x: float
    left: float | None
    right: float | None
    y: float | None
    low: float | None
    high: float | None


@dataclass(frozen=True)
class Slice:
    x: int = 0
    y: int = 0
    fixed: tuple = ()
    error: str = ""
    second: int = -1


def extract(table, sel):
    require(
        type(sel.x) is int
        and 0 <= sel.x < len(table.xs)
        and type(sel.y) is int
        and 0 <= sel.y < len(table.ys),
        "Check variable indices.",
    )
    require(
        type(sel.second) is int
        and -1 <= sel.second < len(table.ys)
        and sel.second != sel.y,
        "Choose a separate upper variable.",
    )
    x, y = table.xs[sel.x], table.ys[sel.y]
    require(
        not sel.error or sel.error in y.errors and sel.second < 0,
        "Choose one available uncertainty component.",
    )
    if sel.second >= 0:
        require(
            y.units == table.ys[sel.second].units,
            "The two bounds require identical units.",
        )
    require(
        len(sel.fixed) == len(table.xs) - 1
        and {i for i, k in sel.fixed} == set(range(len(table.xs))) - {sel.x},
        "Choose one fixed value for every remaining axis.",
    )
    nodes = []
    for j, a in enumerate(x.values):
        if not all(identity(table.xs[i].values[j]) == key for i, key in sel.fixed):
            continue
        require(("low" in a) == ("high" in a), "A bin needs both edges.")
        left = right = None
        if "low" in a:
            left, right = number(a["low"]), number(a["high"])
            require(left < right, "Bin edges must increase.")
        u = number(a.get("value"), True)
        if u is None:
            require(left is not None, "Missing X coordinate.")
            u = 0.5 * left + 0.5 * right
        if left is not None:
            require(left <= u <= right, "X lies outside its bin.")
        b = y.values[j]
        v = number(b.get("value"), True)
        if sel.second >= 0:
            lo, hi = v, number(table.ys[sel.second].values[j].get("value"), True)
            require(
                lo is None or hi is None or lo <= hi,
                "Inverted lower and upper variables.",
            )
            v = None
        else:
            lo, hi = (
                limits(v, error_map(b).get(sel.error)) if sel.error else (None, None)
            )
        nodes.append(Point(j + 1, u, left, right, v, lo, hi))
    require(nodes, "No data at the selected coordinates.")
    return tuple(nodes)


def read_file(path):
    f = Path(path)
    with f.open("rb") as fp:
        b = fp.read(MAX_SIZE + 1)
    return f.name, b, parse(f.name, b)


def as_csv(points):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(("source_row", "x", "left", "right", "y", "lower", "upper"))
    for p in points:
        w.writerow(vars(p).values())
    return out.getvalue().encode()
