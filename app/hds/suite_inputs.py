# SPDX-License-Identifier: GPL-3.0-only
"""Input snapshots for Suite studies. Identity comes from the raw string fields."""

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

import numpy as np

from . import decision_io, distribution_io, suite_data
from .constraint_io import sha
from .data import EXAMPLES, Study, number, read_csv
from .project import require

FIELDS = ("event", "pt_min_GeV", "abs_eta_max", "mass_GeV", "recoil_GeV")
TITLES = ("Event ID", "Minimum muon pT", "Maximum |η|", "Dimuon mass", "Pair recoil")
SCALE = {"MeV": -3, "GeV": 0, "TeV": 3}
HDMS = ("analysis.json", "samples.csv", "limits.csv")
DEFAULT = list(zip(FIELDS, ("ID", "GeV", "1", "GeV", "GeV")))
ALIASES = (
    {"event", "eventid", "evt", "lheid", "id"},
    {"ptmin", "minpt", "muonptmin", "ptminmu"},
    {"absetamax", "etamax", "maxabseta", "maxetaabs"},
    {"mass", "mll", "mmumu", "mμμ", "dimuonmass", "mumu"},
    {"recoil", "qt", "ptll", "ptmumu", "ptpair"},
)
LIMIT = 32 * 1024 * 1024
MAX_ROWS = 250000


@dataclass
class Input:
    title: str
    base: Study
    files: dict
    mapping: list | None = None
    reference: bool = False

    @property
    def mode(self):
        return int(self.mapping is None)

    @property
    def names(self):
        if not self.mode:
            return ()
        return tuple(t.curve.name for t in self.base.constraints.tests)

    @property
    def default(self):
        return "ABC"[: len(self.names)] if self.mode else 20

    @property
    def weight_unit(self):
        return self.mapping[5][1] if self.mapping and len(self.mapping) == 6 else "sum"

    @property
    def ids(self):
        raw = self.base.src.raw
        if self.mode:
            return list(zip(raw["run_id"], raw["contact_run_id"], strict=True))
        return raw["event"].to_list()

    def run(self, setting):
        return (
            suite_data.dark(self.base, setting)
            if self.mode
            else suite_data.mass(self.base, setting)
        )


def read_limited(path):
    with Path(path).open("rb") as f:
        b = f.read(LIMIT + 1)
    require(len(b) <= LIMIT, "Suite studies accepts up to 32 MiB per file.")
    return b


def header(raw, sep=None):
    require(
        0 < len(raw) <= LIMIT and b"\0" not in raw,
        "Choose a nonempty UTF-8 table up to 32 MiB.",
    )
    text = raw.decode("utf-8-sig")
    first = text.split("\n", 1)[0]
    if sep is None:
        sep = max(
            (",", ";", "\t"),
            key=lambda d: len(next(csv.reader([first], delimiter=d), [])),
        )
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)
    cols = next(reader, [])
    require(
        cols
        and all(
            c.strip() and len(c) <= 256 and "\n" not in c and "\r" not in c
            for c in cols
        ),
        "Give each field a short header.",
    )
    require(len({c.strip() for c in cols}) == len(cols), "Duplicate column name.")

    def records():
        for i, row in enumerate(reader, 1):
            require(
                i <= MAX_ROWS, "Split the table into files of at most 250,000 records."
            )
            require(
                len(row) == len(cols), f"Record {i:,} has the wrong number of fields."
            )
            yield row

    return cols, records()


def declared(name):
    # Respect a unit explicitly written in the table. Never infer a scale from values.
    units = re.findall(r"(?i)(?:[kmgtep]?ev)(?![a-z])", name)
    if len(units) > 1:
        return "?"
    if not units:
        return ""
    return next((u for u in SCALE if units[0].lower() == u.lower()), "?")


def suggest(cols):
    result = []
    for i, aliases in enumerate(ALIASES):
        matches = [
            c
            for c in cols
            if re.sub(
                r"[^a-z0-9μ]",
                "",
                re.sub(r"(?i)(?:[kmgtep]?ev)(?![a-z])", "", c).lower(),
            )
            in aliases
        ]
        c = matches[0] if len(matches) == 1 else ""
        result.append((c, DEFAULT[i][1] if i in (0, 2) else declared(c)))
    return result


def validate_mapping(cols, mapping):
    require(
        len(mapping) in (5, 6)
        and len({c for c, _ in mapping}) == len(mapping)
        and all(c in cols for c, _ in mapping),
        "Choose a distinct column for every field.",
    )
    for i, (c, u) in enumerate(mapping):
        expected = declared(c)
        if i == 5:
            require(
                u in ("sum", "pb") and not c.lower().endswith("_pb_average"),
                "Use direct weights here. For average weights open Weighted events.",
            )
        elif i in (0, 2):
            require(
                u == DEFAULT[i][1] and not expected,
                f"{TITLES[i]} cannot carry an energy unit.",
            )
        else:
            require(
                u in SCALE and (not expected or u == expected),
                f"Check the input unit for {c}.",
            )
    return [cols.index(c) for c, _ in mapping]


def convert(text, unit):
    if unit in ("sum", "pb"):
        w = number(text)
        require(
            math.isfinite(w * w) and (w == 0 or w * w > 0), "Rescale this event weight."
        )
        return text.strip()
    if unit == "ID":
        require(
            text and text == text.strip() and text.isprintable() and len(text) <= 256,
            "Use a nonempty, unambiguous identifier.",
        )
        return text
    raw = text.strip()
    require(0 < len(raw) <= 80 and "_" not in raw, "Expected a finite number.")
    try:
        with localcontext() as ctx:
            ctx.prec = 85
            dec = Decimal(raw)
            require(
                dec.is_finite() and dec >= 0 and -350 <= dec.adjusted() <= 310,
                "Expected a finite, nonnegative value.",
            )
            value = str(dec.scaleb(SCALE.get(unit, 0)))
            number(value)
            return value
    except (InvalidOperation, OverflowError) as e:
        raise ValueError("Expected a finite, nonnegative number.") from e


def collider(name, raw, mapping):
    cols, rows = header(raw)
    indices = validate_mapping(cols, mapping)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow((*FIELDS, "weight") if len(mapping) == 6 else FIELDS)
    seen = set()
    for i, row in enumerate(rows, 1):
        cells = []
        for idx, (key, unit) in zip(indices, mapping, strict=True):
            try:
                cells.append(convert(row[idx], unit))
            except ValueError as e:
                raise ValueError(f"Record {i:,} · {key} · {e}") from e
        require(cells[0] not in seen, f"Duplicate event ID at record {i:,}.")
        seen.add(cells[0])
        writer.writerow(cells)
    require(seen, "The dimuon table is empty.")
    source = read_csv(Path("HCS_pairs.csv"), out.getvalue().encode())
    base = distribution_io.example("mass", source=source)
    if len(mapping) == 6:
        from dataclasses import replace

        from .weighted import finite_weights

        finite_weights(source.values("weight"))
        base.distribution = replace(base.distribution, weight="weight", stack=False)
    return Input(
        name,
        base,
        {"pairs.csv": raw},
        list(mapping),
    )


def hdms_tables(files):
    require(
        set(files) == set(HDMS),
        "Select analysis.json alongside samples.csv and limits.csv.",
    )
    try:
        meta = json.loads(files[HDMS[0]])
        require(meta["schema"] == "mw-xe-response/1", "Expected mw-xe-response/1.")
        curves = meta["policy"]["curves"]
        require(
            isinstance(curves, list)
            and len(set(curves)) == len(curves)
            and all(isinstance(k, str) for k in curves),
            "Check the declared curve IDs.",
        )
        declared_ids = [t["curve_id"] for t in meta["curves"]]
        require(
            len(set(declared_ids)) == len(declared_ids)
            and set(curves) <= set(declared_ids),
            "Check the curve revisions.",
        )
        expected = {}
        for name in HDMS[1:]:
            require(
                sha(files[name]) == meta["files"][name],
                f"{name} differs from its SHA-256 in analysis.json.",
            )
            cols, rows = header(files[name], ",")
            require(
                {"run_id", "contact_run_id"} <= set(cols),
                f"Missing operation IDs in {name}.",
            )
            count = 0
            for count, row in enumerate(rows, 1):
                t = dict(zip(cols, row, strict=True))
                pair = tuple(convert(t[k], "ID") for k in ("run_id", "contact_run_id"))
                if name == "limits.csv":
                    key = (*pair, t["curve_id"])
                    require(
                        key not in expected and key[2] in curves,
                        "Unknown or repeated limit record.",
                    )
                    expected[key] = t
            require(count, f"Empty {name}.")
        base = decision_io.from_hdms(payload=files)
        source = Input("HDMS", base, files)
        s, r = source.run(source.default)
        require(
            {c for c in curves if c.startswith("dd/SI/")}
            == {t.curve.native for t in s.decisions.rules},
            "A requested SI curve is unavailable in this catalogue.",
        )
        require(
            all(np.isfinite(a).all() and (a > 0).all() for a in (r.x, r.y)),
            "The mass and log-scale coordinates must be finite and positive.",
        )
        pairs = source.ids
        set_pairs = set(pairs)
        require(
            all((a, b) in set_pairs for a, b, _ in expected),
            "Unmatched HDMS operation.",
        )
        for k, test in zip(r.keys, s.decisions.rules, strict=True):
            for i, (pair, v) in enumerate(zip(pairs, r.results[k].state, strict=True)):
                row = expected[(*pair, test.curve.native)]
                require(
                    row["state"] == ("Within", "Outside", "Review")[v],
                    f"SI decision differs at record {i + 1} · {test.curve.name}.",
                )
                if int(v) != 2:
                    measured = r.results[k]
                    for field, actual in (
                        ("limit_cm2", measured.high[i]),
                        ("ratio", measured.y[i] / measured.high[i]),
                        ("xi_sigma_pb", measured.y[i] * 1e36),
                    ):
                        require(
                            math.isclose(number(row[field]), actual, rel_tol=1e-10),
                            f"Inconsistent {field} at record {i + 1}.",
                        )
                    for key, field in (("xi", "fraction"), ("sigma_pb", "SI_mean_pb")):
                        require(
                            math.isclose(
                                number(row[key]),
                                float(s.src.raw[field][i]),
                                rel_tol=1e-10,
                            ),
                            f"Inconsistent {key} at record {i + 1}.",
                        )
        return source
    except (
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise ValueError(
            f"Invalid HDMS export. Check schema, tables and SI metadata ({exc})."
        ) from exc


def dark_input(path):
    p = Path(path)
    require(p.name == "analysis.json", "Choose the HDMS analysis.json file.")
    source = hdms_tables({k: read_limited(p.parent / k) for k in HDMS})
    source.title = p.parent.name or "HDMS"
    return source


def reference(mode):
    if mode:
        source = dark_input(EXAMPLES / "HDMS" / "analysis.json")
        source.title = "MW77-20  /  Wide"
        source.reference = True
        return source
    base = distribution_io.example("mass")
    return Input(
        "MG-A12  /  Dimuons", base, {"pairs.csv": base.src.original}, DEFAULT, True
    )
