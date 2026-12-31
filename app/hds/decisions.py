# SPDX-License-Identifier: GPL-3.0-only
"""Three-valued predicates on an existing study. Only explicit user logic combines them."""

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely

from .constraints import MODES, REASONS, Result, Test, factor
from .hepdata import Slice, extract, parse
from .project import require

NAMES = "ABCDEFGH"
STATES = ("Pass", "Fail", "Unknown")
COLOURS = ("#48dfbd", "#ff829e", "#f5c372")
PRINT = ("#007c70", "#b92555", "#9a6400")
KINDS = (
    "Upper limit",
    "Lower limit",
    "Inside band",
    "Outside band",
    "Inside polygon",
    "Outside polygon",
)
VIEWS = ("Parameter map", "Boundary", "Logic tree", "Records")
AND = np.array([[0, 1, 2], [1, 1, 1], [2, 1, 2]], dtype=np.uint8)
OR = np.array([[0, 0, 0], [0, 1, 2], [0, 2, 2]], dtype=np.uint8)
NOT = np.array([1, 0, 2], dtype=np.uint8)
WHY = (
    "Condition met",
    "Condition failed",
    "Missing coordinate",
    "Outside X domain",
    "Applicability flag is not 1",
    "Invalid density fraction",
    "Invalid SI input",
    "Numerical range",
    "Gap in reference",
    "On accepted boundary",
    "On rejected boundary",
    "Outside assessment window",
)
ALIASES = {
    "GEV": "GeV",
    "MEV": "MeV",
    "TEV": "TeV",
    "PB": "pb",
    "FB": "fb",
    "CM^2": "cm²",
    "CM2": "cm²",
    "CM²": "cm²",
    "EVENTS": "events",
    "MM": "mm",
    "CM": "cm",
    "M": "m",
    "S": "s",
    "1": "1",
    "EV": "eV",
    "KEV": "keV",
    "NB": "nb",
}


def unit(u):
    # Preserve prefix case. meV and MeV are different quantities.
    key = u.strip().replace(" ", "")
    if (
        key
        not in (
            "GeV",
            "MeV",
            "TeV",
            "eV",
            "keV",
            "mm",
            "m",
            "s",
            "cm",
            "cm²",
            "cm2",
            "cm^2",
            "pb",
            "fb",
            "nb",
            "events",
            "1",
        )
        and key != key.upper()
    ):
        return u.strip()
    return ALIASES.get(key.upper(), u.strip())


def count(a):
    return [int(v) for v in np.bincount(a, minlength=3)]


def conjunction(n):
    return " AND ".join(NAMES[:n])


@dataclass(frozen=True)
class Node:
    op: str
    children: tuple = ()

    @property
    def text(self):
        if self.op == "NOT":
            return "NOT " + self.children[0].text
        if self.children:
            return "(" + (" " + self.op + " ").join(n.text for n in self.children) + ")"
        return self.op

    def walk(self):
        for c in self.children:
            yield from c.walk()
        yield self


def compile_logic(source, n):
    require(
        type(source) is str and 0 < len(source) <= 512 and 1 <= n <= 8,
        "Add at least one rule and enter an expression.",
    )
    tokens = re.findall(r"[A-Za-z]+|[^\s]", source.upper())
    require(1 <= len(tokens) <= 80, "Use 1–80 tokens in the expression.")
    pos = 0

    def take(word):
        nonlocal pos
        if pos < len(tokens) and tokens[pos] == word:
            pos += 1
            return True
        return False

    def atom():
        nonlocal pos
        if take("NOT"):
            return Node("NOT", (atom(),))
        if take("("):
            a = either()
            require(take(")"), "Missing closing parenthesis.")
            return a
        require(pos < len(tokens), "Incomplete expression. Add a rule letter.")
        k = tokens[pos]
        require(len(k) == 1 and k in NAMES[:n], f"Expected a rule letter, found {k}.")
        pos += 1
        return Node(k)

    def both():
        a = atom()
        while take("AND"):
            a = Node("AND", (a, atom()))
        return a

    def either():
        a = both()
        while take("OR"):
            a = Node("OR", (a, both()))
        return a

    root = either()
    require(
        pos == len(tokens), "Use AND, OR, NOT and parentheses between rule letters."
    )
    return root


def evaluate(root, states):
    trace = {}
    for node in root.walk():
        k = node.op
        if k == "NOT":
            v = NOT[trace[node.children[0]]]
        elif k in ("AND", "OR"):
            a, b = node.children
            v = (AND if k == "AND" else OR)[trace[a], trace[b]]
        else:
            v = states[k]
        trace[node] = v
    return trace


@dataclass(frozen=True)
class Mapping:
    name: str
    x: str
    y: str
    xu: str
    yu: str
    rx: str
    ry: str
    citation: str
    kind: str = "Upper limit"
    mode: str = "Linear"
    boundary: bool = True
    weight: str = ""
    gate: str = ""
    window: tuple = ()
    note: str = ""

    @property
    def band(self):
        return self.kind in KINDS[2:4]

    @property
    def polygon(self):
        return self.kind in KINDS[4:]


@dataclass(frozen=True)
class Reference:
    file: str
    raw: bytes
    selection: Slice
    mapping: Mapping

    @property
    def digest(self):
        return hashlib.sha256(self.raw).hexdigest()

    @property
    def table(self):
        return parse(self.file, self.raw)


def label(rule):
    return rule.curve.name if isinstance(rule, Test) else rule.mapping.name


def coord(rule):
    if isinstance(rule, Test):
        return rule.x, rule.y, rule.curve.xu, rule.curve.yu
    m = rule.mapping
    return m.x, m.y, m.rx, m.ry


def linked(rule):
    r = rule if isinstance(rule, Test) else rule.mapping
    return (*coord(rule), r.xu, r.yu, r.weight, r.gate)


def validate_units(given, expected):
    require(
        unit(given) == expected or not given.strip(),
        f"Reference unit '{given}' does not match {expected}. Choose its original unit.",
    )


@lru_cache(maxsize=12)
def geometry(rule):
    t = rule.table
    m = rule.mapping
    sel = rule.selection
    nodes = extract(t, sel)
    require(
        m.kind in KINDS and m.mode in MODES + ("Bins",) and type(m.boundary) is bool,
        "Invalid boundary or interpolation.",
    )
    require(
        all(
            isinstance(v, str) and len(v) <= 500 and v.isprintable()
            for v in (m.name, m.citation, m.note, rule.file)
        )
        and 0 < len(m.name.strip()) <= 65
        and m.citation.strip()
        and Path(rule.file).name == rule.file,
        "Give the rule a short name and a reference.",
    )
    require(
        not m.window
        or (
            m.polygon
            and len(m.window) == 4
            and all(type(v) in (float, int) and np.isfinite(v) for v in m.window)
            and m.window[0] < m.window[1]
            and m.window[2] < m.window[3]
        ),
        "Enter a valid X and Y assessment window.",
    )
    validate_units(t.xs[sel.x].units, m.rx)
    validate_units(t.ys[sel.y].units, m.ry)
    require(
        m.band == bool(sel.error or sel.second >= 0),
        "A band needs an uncertainty component or a second variable. Use central values for other geometries.",
    )
    require(
        not m.polygon or m.mode == "Linear",
        "Polygon edges are straight in physical coordinates.",
    )
    groups = []
    run = []
    prev = None
    for p in nodes:
        if m.mode == "Bins":
            require(
                p.left is not None and (prev is None or p.left >= prev.right),
                "Bins need both edges in ascending order without overlap.",
            )
        elif not m.polygon:
            require(
                prev is None or prev.x < p.x,
                "Use strictly increasing X for the selected slice.",
            )
        prev = p
        vals = (p.low, p.high) if m.band else (p.y,)
        if None in vals:
            if run:
                groups.append(tuple(run))
            run = []
            continue
        if m.mode in ("Log X", "Log-log"):
            require(p.x > 0, "Log X needs positive coordinates.")
        if m.mode in ("Log Y", "Log-log"):
            require(min(vals) > 0, "Log Y needs positive endpoints.")
        if m.mode == "Bins" and run and run[-1].right != p.left:
            groups.append(tuple(run))
            run = []
        run.append(p)
    if run:
        groups.append(tuple(run))
    require(groups, "No usable boundary in this slice.")
    shape = None
    if m.polygon:
        require(
            all(len(g) >= 3 for g in groups),
            "A polygon ring requires at least three vertices.",
        )
        rings = [[(p.x, p.y) for p in g] for g in groups]
        shape = shapely.Polygon(rings[0], rings[1:])
        require(
            shapely.is_valid(shape) and 0 < shape.area < np.inf,
            "Use a simple polygon with non-intersecting interior holes.",
        )
        shapely.prepare(shape)
    return nodes, groups, shape


def interp(p, v, w, mode):
    """Piecewise interpolation with exact stored node values, never extrapolated."""
    u = np.asarray(v, float)
    y = np.asarray(w, float)
    xx = mode in ("Log X", "Log-log")
    yy = mode in ("Log Y", "Log-log")
    q = np.log(u) if xx else u
    require(
        np.all(np.diff(q) > 0),
        "Two adjacent nodes collapse at this interpolation scale.",
    )
    a = np.interp(np.log(p) if xx else p, q, np.log(y) if yy else y)
    if yy:
        a = np.exp(a)
    j = np.searchsorted(u, p).clip(max=len(u) - 1)
    return np.where(u[j] == p, y[j], a)


def sampled(rule, x):
    nodes, groups, _ = geometry(rule)
    m = rule.mapping
    lo = np.full(len(x), np.nan)
    hi = lo.copy()
    segment = np.zeros(len(x), int)
    if m.mode == "Bins":
        left = np.array([p.left for p in nodes])
        right = np.array([p.right for p in nodes])
        ids = np.maximum(0, np.searchsorted(left, x, side="right") - 1)
        usable = (left[ids] <= x) & (
            (x < right[ids]) | ((ids == len(nodes) - 1) & (x == right[-1]))
        )
        runs = {p.row: i for i, g in enumerate(groups, 1) for p in g}
        ix = np.flatnonzero(usable)
        seg = np.array([runs.get(p.row, 0) for p in nodes])[ids[ix]]
        segment[ix] = seg
        ix = ix[seg > 0]
        a = np.asarray([p.low if m.band else p.y for p in nodes], float)[ids[ix]]
        b = np.asarray([p.high for p in nodes], float)[ids[ix]] if m.band else a
        lo[ix], hi[ix] = a, b
        span = (left[0], right[-1])
    else:
        order = np.argsort(x)
        ordered = x[order]
        for n, g in enumerate(groups, 1):
            ix = order[
                np.searchsorted(ordered, g[0].x) : np.searchsorted(
                    ordered, g[-1].x, side="right"
                )
            ]
            if not len(ix):
                continue
            v = [p.x for p in g]
            lo[ix] = interp(x[ix], v, [p.low if m.band else p.y for p in g], m.mode)
            hi[ix] = interp(x[ix], v, [p.high for p in g], m.mode) if m.band else lo[ix]
            segment[ix] = n
        span = (nodes[0].x, nodes[-1].x)
    return lo, hi, segment, span


@dataclass
class Evaluation:
    rule: object
    x: np.ndarray
    y: np.ndarray
    low: np.ndarray
    high: np.ndarray
    state: np.ndarray
    reason: np.ndarray
    segment: np.ndarray
    edge: np.ndarray
    notes: tuple = ()

    def why(self, j):
        if self.reason[j] == 4 and self.notes and self.notes[j]:
            return str(self.notes[j]) + " · check applicability"
        return (REASONS if isinstance(self.rule, Test) else WHY)[self.reason[j]]


def assess_rule(s, rule):
    gate = rule.gate if isinstance(rule, Test) else rule.mapping.gate
    notes = (
        tuple(s.src.raw["SI_note"].to_numpy()[s.ids])
        if gate == "SI_applicable"
        and {"HDMS_limits_sha256", "SI_note"} <= set(s.src.raw.columns)
        else ()
    )
    if isinstance(rule, Test):
        rule.check(s.src)
        r = Result(s, rule)
        empty = np.full(len(s.ids), np.nan)
        upper = rule.op in ("<", "≤")
        return Evaluation(
            rule,
            r.x,
            r.y,
            empty if upper else r.limit,
            r.limit if upper else empty,
            r.state,
            r.reason,
            (r.state != 2).astype(int),
            (r.limit == r.y) & (r.state != 2),
            notes,
        )
    _, _, shape = geometry(rule)
    m = rule.mapping

    def get(k):
        require(k in s.src.numeric.columns, f"Missing study field {k}.")
        return s.src.values(k)[s.ids].astype(float)

    rawx, rawy = get(m.x), get(m.y)
    w = get(m.weight) if m.weight else np.ones(len(s.ids))
    if "HDMS_limits_sha256" in s.src.raw.columns and m.y == "SI_mean_pb":
        require(
            m.gate == "SI_applicable" and m.yu == "pb",
            "Map SI_mean_pb with pb and SI_applicable.",
        )
    with np.errstate(all="ignore"):
        x = rawx * factor(m.xu, m.rx)
        y = rawy * w * factor(m.yu, m.ry)
        ok = (
            np.isfinite(x)
            & np.isfinite(y)
            & ~((x == 0) & (rawx != 0))
            & ~((y == 0) & (rawy != 0) & (w != 0))
        )
        if m.polygon:
            inside = shapely.contains_xy(shape, x, y)
            edge = shapely.intersects_xy(shape, x, y) & ~inside
            segment = np.zeros(len(x), int)
            lo = np.full(len(x), np.nan)
            hi = lo.copy()
        else:
            lo, hi, segment, span = sampled(rule, x)
            if m.band:
                inside = (y > lo) & (y < hi)
                edge = (y == lo) | (y == hi)
            else:
                edge = y == lo
                if m.kind == KINDS[0]:
                    inside = y < hi
                    lo[:] = np.nan
                else:
                    inside = y > lo
                    hi[:] = np.nan
        if m.kind.startswith("Outside"):
            inside = ~inside
        good = np.where(edge, m.boundary, inside)
        reason = np.where(good, 0, 1)
        reason[edge] = 9 if m.boundary else 10
        if not m.polygon:
            reason[segment == 0] = 8
            reason[(x < span[0]) | (x > span[1])] = 3
            bad = ~np.isfinite(lo if m.kind == KINDS[1] else hi)
            if m.band:
                bad |= ~np.isfinite(lo) | (lo > hi)
            reason[bad & (segment != 0)] = 7
        elif m.window:
            l, r, b, t = m.window
            reason[(x < l) | (x > r) | (y < b) | (y > t)] = 11
        reason[~ok] = 7
        reason[~np.isfinite(w) | (w < 0) | (w > 1)] = 5
        if m.gate:
            reason[get(m.gate) != 1] = 4
        reason[~np.isfinite(rawx) | ~np.isfinite(rawy)] = 2
        state = np.where(
            (reason >= 2) & (reason <= 8) | (reason == 11), 2, (~good).astype(int)
        )
    return Evaluation(
        rule, x, y, lo, hi, state, reason, segment, edge & (state != 2), notes
    )


@dataclass(frozen=True)
class Plan:
    rules: tuple
    expression: str
    px: str
    py: str
    logx: bool = False
    logy: bool = False
    focus: int = 0
    view: str = VIEWS[0]


def initial(s):
    cfg = s.constraints
    if cfg:
        rules = tuple(t for t in cfg.tests if t.enabled)
        return Plan(rules, conjunction(len(rules)), cfg.px, cfg.py, cfg.logx, cfg.logy)
    fields = s.src.numeric.columns
    return Plan((), "", s.x or fields[0], s.y or fields[-1])


class Decisions:
    def __init__(self, s, cfg):
        self.cfg = cfg
        self.rows = s.ids.copy()
        require(len(self.rows), "No rows pass the study cuts.")
        require(
            cfg.px in s.src.numeric.columns
            and cfg.py in s.src.numeric.columns
            and type(cfg.logx) is bool
            and type(cfg.logy) is bool
            and cfg.view in VIEWS,
            "Check the projection fields and scales.",
        )
        require(
            type(cfg.focus) is int and 0 <= cfg.focus < len(cfg.rules) <= 8,
            "Choose one to eight rules.",
        )
        self.root = compile_logic(cfg.expression, len(cfg.rules))
        self.keys = NAMES[: len(cfg.rules)]
        self.results = {
            k: assess_rule(s, t) for k, t in zip(self.keys, cfg.rules, strict=True)
        }
        self.trace = evaluate(self.root, {k: r.state for k, r in self.results.items()})
        self.used = {n.op for n in self.trace if not n.children}
        self.joint = self.trace[self.root]
        self.summary = count(self.joint)
        self.current = self.results[self.keys[cfg.focus]]
        self.unknown = np.zeros(len(self.rows), bool)
        for k in self.used:
            self.unknown |= self.results[k].state == 2
        self.partial = self.unknown & (self.joint != 2)
        self.x, self.y = [
            s.src.values(k)[s.ids].astype(float) for k in (cfg.px, cfg.py)
        ]

    def audit(self):
        h = hashlib.sha256(self.rows.astype("<i8").tobytes())
        for r in self.results.values():
            h.update(r.reason.astype("u1").tobytes())
            h.update(r.state.astype("u1").tobytes())
        for v in self.trace.values():
            h.update(v.astype("u1").tobytes())
        return {
            "counts": dict(zip(STATES, self.summary, strict=True)),
            "decisions_sha256": h.hexdigest(),
            "resolved_with_unknown": int(self.partial.sum()),
            "tree": self.root.text,
            "nodes": [
                {"expression": k.text, "counts": count(v)}
                for k, v in self.trace.items()
            ],
        }
