# SPDX-License-Identifier: GPL-3.0-only
"""Read a table into a private candidate. The GUI commits a complete candidate only."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime
from itertools import chain
from pathlib import Path

import polars as pl

from .data import Source, parse_column

SEPARATORS = {
    "Auto": "auto",
    "Comma": ",",
    "Semicolon": ";",
    "Tab": "\t",
    "Pipe": "|",
    "Whitespace": " ",
}
ENCODINGS = ("utf-8-sig", "latin-1", "cp1252", "utf-16")
TYPES = ("Auto", "Text", "Int64", "UInt64", "Float64", "Boolean", "Date", "DateTime")
INTEGER = re.compile(r"[+-]?[0-9]+")
BOOL = {
    "true": "True",
    "false": "False",
    "1": "True",
    "0": "False",
    "yes": "True",
    "no": "False",
}
I64_MIN = -(2**63)
I64_MAX = 2**63 - 1
U64_MAX = 2**64 - 1


@dataclass(frozen=True)
class Options:
    sep: str = "auto"
    header: bool = True
    encoding: str = "utf-8-sig"
    decimal: str = "."
    comment: str = ""
    rename: bool = False
    missing: tuple[str, ...] = ()
    types: tuple[tuple[str, str], ...] = ()
    skip: int = 0

    @classmethod
    def restore(cls, doc):
        return cls(
            **{
                **doc,
                "types": tuple(tuple(x) for x in doc["types"]),
                "missing": tuple(doc["missing"]),
            }
        )

    def validate(self):
        if (
            self.sep not in SEPARATORS.values()
            or self.encoding not in ENCODINGS
            or self.decimal not in (".", ",")
            or type(self.header) is not bool
            or type(self.rename) is not bool
            or type(self.skip) is not int
            or self.skip < 0
            or len(self.comment) > 8
            or any(c in self.comment for c in "\r\n")
            or any(not isinstance(x, str) for x in self.missing)
            or len(dict(self.types)) != len(self.types)
            or any(not isinstance(k, str) or v not in TYPES for k, v in self.types)
        ):
            raise ValueError("Invalid import settings.")


def names(row, rename):
    out = []
    used = set()
    for j, v in enumerate(row, 1):
        if "\n" in v or "\r" in v:
            raise ValueError(f"Column {j} has a multiline name.")
        key = v.strip()
        if not key or key in used:
            if not rename:
                raise ValueError(
                    f"Empty or duplicate name in column {j}. Enable repair or edit the header."
                )
            stem = key or f"Column_{j}"
            key = stem
            i = 2
            while key in used:
                key = f"{stem}_{i}"
                i += 1
            v = key
        used.add(key)
        out.append(v)
    return out


def detect(line, decimal):
    # Count unquoted delimiters. A decimal comma is never an inferred separator.
    candidates = ["\t", ";", "|"] + ([","] if decimal == "." else [])

    def width(sep):
        return len(next(csv.reader([line], delimiter=sep)))

    sep = max(candidates, key=width)
    if width(sep) > 1:
        return sep
    return " " if len(re.split(r"\s+", line.strip())) > 1 else ","


def split_space(line):
    # Only whitespace outside quoted fields separates columns.
    out = []
    quote = False
    for c in line.strip():
        if c == '"':
            quote = not quote
        if c.isspace() and not quote:
            if out and out[-1] != " ":
                out.append(" ")
        else:
            out.append(c)
    if quote:
        raise ValueError("Unclosed quote in a whitespace record.")
    return next(csv.reader(["".join(out)], delimiter=" ", strict=True))


def records(raw, opt, check):
    stream = io.StringIO(raw, newline="")
    for _ in range(opt.skip):
        if not stream.readline():
            break
    sep = opt.sep
    counter = 0

    def lines():
        nonlocal counter
        for line in stream:
            counter += 1
            if counter % 1024 == 0:
                check()
            yield line

    it = lines()
    for line in it:
        if not line.strip() or (opt.comment and line.lstrip().startswith(opt.comment)):
            continue
        if sep == "auto":
            sep = detect(line, opt.decimal)
            # A single CSV field such as "mass [GeV]" contains a space.
            # Require a matching unit suffix AND one field on the first data
            # line. Explicit delimiters and real whitespace tables take priority.
            if (sep == " " and opt.header and re.fullmatch(
                    r"[^,;|\t]+?\s+(?:\[[^\[\]]+\]|\([^()]+\))", line.strip())):
                pos = stream.tell()
                try:
                    for candidate in stream:
                        if not candidate.strip() or (opt.comment and candidate.lstrip().startswith(opt.comment)):
                            continue
                        if len(split_space(candidate)) == 1:
                            sep = ","
                        break
                finally:
                    stream.seek(pos)

        try:
            row = (
                split_space(line)
                if sep == " "
                else next(csv.reader(chain((line,), it), delimiter=sep, strict=True))
            )
        except (csv.Error, ValueError) as e:
            raise ValueError(f"Line {counter + opt.skip:,}. {e}") from e
        yield sep, row, counter + opt.skip


def normalize_time(text):
    if not re.fullmatch(
        r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)?",
        text,
    ):
        raise ValueError
    dt = datetime.fromisoformat(text)
    # Store ISO labels on a single time basis. Mixed local and zoned times are rejected.
    return dt.astimezone(UTC).isoformat() if dt.tzinfo else dt.isoformat()


def integer_data(key, values, kind):
    valid = [v for v in values if v is not None]
    series = pl.Series(key, values, dtype=pl.UInt64 if kind == "UInt64" else pl.Int64)
    projection = pl.Series(
        key,
        [float(v) if v is not None and int(float(v)) == v else None for v in values],
        dtype=pl.Float64,
    )
    loss = projection.null_count() - series.null_count()
    note = f"{loss:,} exact only · excluded from real axes" if loss else "Exact integer"
    info = [
        key,
        kind,
        f"{len(valid):,}",
        f"{series.null_count():,}",
        "0",
        str(min(valid, default="—")),
        str(max(valid, default="—")),
        note,
    ]
    return series, projection, info


def typed(key, raw, kind, opt, check):
    values = []
    missing = set(opt.missing)
    for i, cell in enumerate(raw):
        if i % 8192 == 0:
            check()
        s = cell.strip()
        values.append("" if not s or s in missing else cell)
    present = [s.strip() for s in values if s]
    mode = kind
    note = ""
    if mode == "Auto" and present:
        if all(INTEGER.fullmatch(s) for s in present):
            largest = max(len(s.lstrip("+-0")) for s in present)
            if largest > 20 or any(len(s) > 1024 for s in present):
                mode = "Text"
                note = "Outside the 64-bit range or token too long"
            else:
                lo, hi = min(map(int, present)), max(map(int, present))
                mode = (
                    "Int64"
                    if I64_MIN <= lo and hi <= I64_MAX
                    else "UInt64"
                    if lo >= 0 and hi <= U64_MAX
                    else "Text"
                )
            if mode == "Text" and not note:
                note = "Outside a common 64-bit integer range"
        elif all(s.lower() in ("true", "false") for s in present):
            mode = "Boolean"
    if mode in ("Int64", "UInt64"):
        out = []
        for i, x in enumerate(values, 1):
            if not x:
                out.append(None)
                continue
            if (
                not INTEGER.fullmatch(x.strip())
                or len(x) > 1024
                or not (
                    (0 <= int(x) <= U64_MAX)
                    if mode == "UInt64"
                    else I64_MIN <= int(x) <= I64_MAX
                )
            ):
                raise ValueError(f"{key} · record {i:,} is not a valid {mode}.")
            out.append(int(x))
        ints, col, info = integer_data(key, out, mode)
        return col, info, ints, None
    if mode in ("Auto", "Float64"):
        nums = (
            [x.replace(",", ".") if "." not in x else "invalid decimal" for x in values]
            if opt.decimal == ","
            else values
        )
        col, info = parse_column(key, nums)
        if col is not None:
            return col, info, None, None
        if mode == "Float64":
            if present:
                raise ValueError(f"{key} · {info[-1]}. Expected Float64.")
            return (
                pl.Series(key, [None] * len(raw), dtype=pl.Float64),
                [key, "Float64", "0", str(len(raw)), "0", "—", "—", ""],
                None,
                None,
            )
        if not present:
            return None, info, None, pl.Series(key, [None] * len(raw), dtype=pl.String)
        mode = "Text"
        note = info[-1]
    out = []
    zones = set()
    for i, x in enumerate(values, 1):
        if not x:
            out.append(None)
            continue
        v = x.strip()
        try:
            if mode == "Boolean":
                x = BOOL[v.lower()]
            if mode == "Date":
                x = date.fromisoformat(v).isoformat()
                if x != v:
                    raise ValueError
            if mode == "DateTime":
                x = normalize_time(v)
                zones.add(x.endswith("+00:00"))
                if len(zones) > 1:
                    raise ValueError("Mixed time bases")
        except (ValueError, OverflowError, KeyError) as exc:
            raise ValueError(
                f"{key} · record {i:,} has an invalid {mode} or inconsistent time zone."
            ) from exc
        out.append(x)
    labels = pl.Series(key, out, dtype=pl.String)
    span = mode in ("Date", "DateTime")
    info = [
        key,
        mode,
        f"{len(present):,}",
        f"{len(raw) - len(present):,}",
        "—",
        labels.min() if span and present else "—",
        labels.max() if span and present else "—",
        "UTC" if True in zones else note,
    ]
    return None, info, None, labels


def parse(path, data, opt=Options(), check=lambda: None):
    opt.validate()
    check()
    text = data.decode(opt.encoding)
    if "\0" in text:
        raise ValueError("Unexpected binary data. Check the encoding.")
    it = records(text, opt, check)
    first = next(it, None)
    if not first:
        raise ValueError("No records. Check the skipped lines and comments.")
    sep, row, _ = first
    header = (
        names(row, opt.rename)
        if opt.header
        else [f"Column_{n + 1}" for n in range(len(row))]
    )
    if not header:
        raise ValueError("No columns.")
    columns = [[] for _ in header] if opt.header else [[x] for x in row]
    for _, row, ln in it:
        if len(row) != len(header):
            raise ValueError(
                f"Record {len(columns[0]) + 1:,} ends at line {ln:,} with {len(row)} fields. Expected {len(header)}."
            )
        for dst, val in zip(columns, row, strict=True):
            dst.append(val)
    if not columns[0]:
        raise ValueError("Only a header was found.")
    overrides = dict(opt.types)
    if set(overrides) - set(header):
        raise ValueError(
            "A declared column is absent. Clear types or review the header."
        )
    raw, nums, profile = [], [], []
    ints, labels = {}, {}
    for k, col in enumerate(columns):
        check()
        name = header[k]
        raw.append(pl.Series(name, col, dtype=pl.String))
        vals, info, exact, cat = typed(
            name, col, overrides.get(name, "Auto"), opt, check
        )
        if vals is not None:
            nums.append(vals)
        if exact is not None:
            ints[name] = exact
        if cat is not None:
            labels[name] = cat
        profile.append(info)
        columns[k] = None
    check()
    return Source(
        Path(path),
        hashlib.sha256(data).hexdigest(),
        sep,
        pl.DataFrame(raw),
        pl.DataFrame(nums),
        profile,
        data,
        recipe=asdict(replace(opt, sep=sep)),
        integers=ints,
        labels=labels,
    )


def load_table(path, opt=None, check=lambda: None):
    path = Path(path).resolve()
    if opt is None:
        opt = Options(comment="#" if path.suffix.lower() in (".dat", ".txt") else "")
    with path.open("rb") as f:
        buf = bytearray()
        while block := f.read(1024 * 1024):
            check()
            buf.extend(block)
    return parse(path, bytes(buf), opt, check)


def embedded(name, data, record):
    if "reader" in record:
        return parse(Path(name), data, Options.restore(record["reader"]))
    from .data import read_csv

    return read_csv(Path(name), data)
