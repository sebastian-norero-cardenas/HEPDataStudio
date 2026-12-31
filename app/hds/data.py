# SPDX-License-Identifier: GPL-3.0-only
"""A study holds a fixed source and small, independent view settings."""

from __future__ import annotations

import csv
import hashlib
import io
import math
import operator
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .expressions import Formula, Result
    from .regions import Book
    from .scans import Scan
    from .spectrum import Spec
    from .statistics import FitSpec
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import polars as pl

from . import reference

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = reference.root() / "examples"
EXAMPLE_INFO = {
    "V0_decays.csv": (
        "Armenteros–Podolanski",
        "Synthetic demo",
        "alpha",
        "qT_MeV",
        "cos_theta",
    ),
    "MW.csv": ("Relic density", "TwoScalarZ2 · MW 77.6", "lam12", "omega_h2", None),
    "CW_pares.csv": (
        "Dimuon events",
        "Simulated sample · MG-A12",
        "mass_GeV",
        "pt_min_GeV",
        "abs_eta_max",
    ),
    "PMW_nominal.csv": ("Model coefficients", "Draft · FR-D39", None, "native", None),
}
OPS = {
    "≤": operator.le,
    "<": operator.lt,
    "≥": operator.ge,
    ">": operator.gt,
    "=": operator.eq,
    "≠": operator.ne,
}
NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
SPECIAL = {
    "nan",
    "+nan",
    "-nan",
    "inf",
    "+inf",
    "-inf",
    "infinity",
    "+infinity",
    "-infinity",
}


def number(s):
    s = s.strip()
    if not NUMBER.fullmatch(s):
        raise ValueError("Enter a finite number, e.g. 2.6e-5.")
    f = float(s)
    if not math.isfinite(f) or (
        f == 0.0 and any(c in "123456789" for c in s.lower().split("e")[0])
    ):
        raise ValueError("Outside the finite, nonzero binary64 range.")
    if abs(f) >= 2**53:
        from decimal import Decimal

        d = Decimal(s)
        if d == d.to_integral_value() and d != f:
            raise ValueError("This integer loses precision in binary64.")
    return f


@dataclass(frozen=True)
class Cut:
    name: str
    op: str
    text: str
    row: int | None = None  # 1-based provenance, not part of the predicate

    @property
    def value(self):
        token = self.text.strip()
        if NUMBER.fullmatch(token) and len(token) <= 128:
            from decimal import Decimal

            val = Decimal(token)
            if 15 <= val.adjusted() <= 300:
                return int(val) if val == val.to_integral_value() else float(val)
        return number(self.text)


@dataclass
class Source:
    path: Path
    digest: str
    sep: str
    raw: pl.DataFrame
    numeric: pl.DataFrame
    profile: list
    original: bytes = field(repr=False, default=b"")

    lineage: dict | None = field(default=None, repr=False)
    formulas: tuple[Formula, ...] = ()
    results: dict[str, Result] = field(default_factory=dict, repr=False)

    recipe: dict | None = None
    integers: dict = field(default_factory=dict, repr=False)
    labels: dict = field(default_factory=dict, repr=False)
    revision: int = 1
    history: tuple = ()

    def settings(self):
        return {
            **({"reader": self.recipe} if self.recipe else {}),
            **(
                {"revision": self.revision, "history": self.history}
                if self.revision > 1
                else {}
            ),
        }

    def threshold(self, cut):
        if cut.name in self.integers:
            from decimal import Decimal, InvalidOperation

            token = cut.text.strip()
            if len(token) > 128 or not NUMBER.fullmatch(token):
                raise ValueError("Enter an integer or a finite decimal threshold.")
            try:
                limit = Decimal(token)
                if abs(limit.adjusted()) > 300:
                    raise ValueError("Exponent beyond supported range.")
            except InvalidOperation as e:
                raise ValueError("Invalid threshold.") from e
            return limit
        return number(cut.text)

    def check_cut(self, cut):
        value = self.threshold(cut)
        if cut.name not in self.integers:
            col = self.numeric[cut.name]
            return OPS[cut.op](col, value).zip_with(
                col.is_finite().fill_null(False), pl.Series([None], dtype=pl.Boolean)
            )
        col = self.integers[cut.name]
        # Round the threshold in the direction dictated by the inequality. No float cast.
        op = cut.op
        if value != int(value):
            if op in ("=", "≠"):
                return col.is_not_null().replace_strict(
                    {True: op == "≠", False: None}, return_dtype=pl.Boolean
                )
            if op in ("<", "≤"):
                value = math.floor(value)
                op = "≤"
            else:
                value = math.ceil(value)
                op = "≥"
        value = int(value)
        floor, ceiling = (
            (0, 2**64 - 1) if col.dtype == pl.UInt64 else (-(2**63), 2**63 - 1)
        )
        if not floor <= value <= ceiling:
            return col.is_not_null().replace_strict(
                {True: OPS[op](0, value), False: None}, return_dtype=pl.Boolean
            )
        return OPS[op](col, pl.Series([value], dtype=col.dtype))

    @property
    def size(self):
        return self.raw.height

    @property
    def example(self):
        if self.path.parent == EXAMPLES:
            return EXAMPLE_INFO.get(self.path.name)

    def values(self, name):
        if name is None:
            return np.arange(1, self.size + 1, dtype=np.float64)
        return self.numeric[name].to_numpy()

    def select(self, cuts):
        if not cuts:
            return np.arange(self.size, dtype=np.int64)
        keep = None
        for cut in cuts:
            passes = self.check_cut(cut)
            keep = passes if keep is None else keep & passes
        return np.flatnonzero(keep.fill_null(False).to_numpy())


def parse_column(name, raw):
    missing = nonfinite = 0
    result = []
    issue = ""
    for i, cell in enumerate(raw):
        s = cell.strip()
        if not s:
            missing += 1
            result.append(None)
        elif s.lower() in SPECIAL:
            nonfinite += 1
            result.append(float(s))
        elif not issue:
            try:
                result.append(number(s))
            except ValueError as exc:
                reason = str(exc) if NUMBER.fullmatch(s) else "Non-numeric text"
                issue = f"{reason} (row {i + 1:,})"
    if issue or missing == len(raw):
        return None, [
            name,
            "Text" if issue else "Empty",
            "—",
            f"{missing:,}",
            "—",
            "—",
            "—",
            issue,
        ]
    series = pl.Series(name, result, dtype=pl.Float64)
    good = series.filter(series.is_finite())
    return series, [
        name,
        "Float64",
        f"{len(good):,}",
        f"{missing:,}",
        f"{nonfinite:,}",
        str(good.min()) if len(good) else "—",
        str(good.max()) if len(good) else "—",
        "",
    ]


def load(path):
    path = Path(path).resolve()
    if path.parent != EXAMPLES and EXAMPLES not in path.parents:
        from .ingest import load_table

        return load_table(path)
    return read_csv(path, path.read_bytes())


def read_csv(path, data):
    raw = data.decode("utf-8-sig")
    if "\x00" in raw:
        raise ValueError("Unexpected binary data. Choose a UTF-8 CSV file.")
    first = raw.split("\n", 1)[0]

    def width(sep):
        return len(next(csv.reader([first], delimiter=sep)))

    sep = max([",", ";", "\t"], key=width)
    rows = csv.reader(io.StringIO(raw, newline=""), delimiter=sep, strict=True)
    header = next(rows, None)
    if not header or any(
        not name.strip() or "\n" in name or "\r" in name for name in header
    ):
        raise ValueError("The first line must contain a name for every column.")
    if len({name.strip() for name in header}) != len(header):
        raise ValueError("Duplicate column names. Please use unique headers.")
    columns = [[] for _ in header]
    for i, row in enumerate(rows, 1):
        if len(row) != len(header):
            raise ValueError(
                f"Record {i:,} contains {len(row)} fields. Expected {len(header)}."
            )
        for cells, val in zip(columns, row):
            cells.append(val)
    if not columns[0]:
        raise ValueError("This CSV has a header but no records.")
    strings, numbers, profile = [], [], []
    for j, name in enumerate(header):
        col = columns[j]
        strings.append(pl.Series(name, col, dtype=pl.String))
        series, info = parse_column(name, col)
        if series is not None:
            numbers.append(series)
        profile.append(info)
        columns[j] = None
    return Source(
        path,
        hashlib.sha256(data).hexdigest(),
        sep,
        pl.DataFrame(strings),
        pl.DataFrame(numbers),
        profile,
        data,
    )


@dataclass
class Study:
    src: Source
    x: str | None = None
    y: str | None = None
    color: str | None = None
    logx: bool = False
    logy: bool = False
    cuts: list[Cut] = field(default_factory=list)
    focus: int | None = None  # zero-based source position
    view: tuple | None = None
    page: int = 0
    hist: Spec | None = None
    fit: FitSpec | None = None
    profile: object = None
    plate: object = None
    constraints: object = None
    robustness: object = None
    adaptive: object = None
    campaign: object = None
    distribution: object = None
    relationship: object = None
    decisions: object = None
    comparisons: tuple = ()
    xe: object = None
    last_hist: bool = False
    scan: Scan | None = None
    regions: Book | None = None
    formula_draft: Formula | None = field(default=None, repr=False)
    active_formula: str | None = None
    preview_axis: str | None = None
    preview_log: bool = False
    preview_ref: str | None = None
    table_view: dict = field(default_factory=dict, repr=False)
    pending_edits: dict = field(default_factory=dict, repr=False)
    project_name: str = field(default="", repr=False, compare=False)
    project_path: Path | None = field(default=None, repr=False, compare=False)
    source_title: str = field(default="", repr=False, compare=False)
    saved_state: dict | None = field(default=None, repr=False, compare=False)
    filter_undo: list = field(default_factory=list, repr=False, compare=False)
    scan_undo: list = field(default_factory=list, repr=False)

    @property
    def histogram_active(self):
        return self.page == 3 or (self.page in (1, 2) and self.last_hist)

    preview: bool = True
    grid: bool = True
    size: int = 3
    # Display only. A study export always describes the selected sample.
    excluded_style: str = field(default="Hidden", repr=False, compare=False)
    # Only enabled filters participate in selection, statistics and cut exports.
    # Keep paused rules and their positions separately so equal cuts stay distinct.
    paused_cuts: tuple[tuple[int, Cut], ...] = field(default=(), repr=False)
    fit_quantities: dict = field(default_factory=dict, repr=False)
    quantity_drafts: dict = field(default_factory=dict, repr=False, compare=False)
    fit_tab: str = field(default="", repr=False, compare=False)
    ids: np.ndarray = field(init=False)
    drawn: np.ndarray = field(init=False)

    def __post_init__(self):
        names = self.src.numeric.columns
        if self.src.example and all(
            n is None or n in names for n in self.src.example[2:]
        ):
            self.x, self.y, self.color = self.src.example[2:]
        elif len(names) >= 2:
            self.x, self.y = names[:2]
        elif names:
            self.y = names[0]
        else:
            self.page = 1
        self.refresh()

    def filter_rows(self):
        rows = list(enumerate(self.cuts))
        for pos, cut in self.paused_cuts:
            rows.insert(pos, (None, cut))
        return rows

    def set_filter_rows(self, rows):
        # Input pairs are (enabled, cut) in display order.
        active, paused = [], []
        for pos, (enabled, cut) in enumerate(rows):
            if enabled:
                active.append(cut)
            else:
                paused.append((pos, cut))
        self.cuts, self.paused_cuts = active, tuple(paused)

    def refresh(self):
        self.ids = self.src.select(self.cuts)
        self.view = None
        if self.focus is not None and self.focus not in self.ids:
            self.focus = None
        if self.y is None:
            self.drawn = self.ids[:0]
            return
        valid = np.ones(len(self.ids), dtype=bool)
        for key, log in [(self.x, self.logx), (self.y, self.logy)] + (
            [(self.color, False)] if self.color else []
        ):
            values = self.src.values(key)[self.ids]
            valid &= np.isfinite(values)
            if log:
                valid &= values > 0
        self.drawn = self.ids[valid]

    def label(self, key):
        if key is None:
            return "Source row"
        for f in self.src.formulas:
            if key == f.name:
                return f.label
        if self.src.example:
            return {
                "alpha": "α",
                "qT_MeV": "qT  [MeV/c]",
                "cos_theta": "cos θ*",
                "lam12": "λ₁₂",
                "omega_h2": "Ωh²",
                "mass_GeV": "Dimuon mass  [GeV]",
                "pt_min_GeV": "Minimum pT  [GeV]",
                "recoil_GeV": "Pair pT  [GeV]",
                "abs_eta_max": "max |η|",
            }.get(key, key)
        return key
