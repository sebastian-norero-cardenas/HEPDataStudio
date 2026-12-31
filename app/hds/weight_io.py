# SPDX-License-Identifier: GPL-3.0-only
"""Lossless event inputs and portable weighted comparisons with numerical replay."""

import csv
import io
import json
from dataclasses import asdict, dataclass
from zipfile import ZIP_STORED, BadZipFile, ZipFile

import numpy as np

from .constraint_io import encode, sha
from .data import EXAMPLES, number
from .project import MAX_BYTES, require, write_payload
from .suite_compare import reopen as reopen_pair
from .suite_inputs import LIMIT, convert, header
from .weighted import Recipe, Result, Side

ROOT = EXAMPLES / "weights"
FORMAT = "hds.weighted/1"
EXAMPLES_CFG = {
    "WJ01": Recipe(
        "event",
        "jet_pt_GeV",
        "",
        "XWGTUP_pb_average",
        "XWGTUP_pb_average",
        "jet_pt_GeV",
        None,
        50,
        30,
        180,
        30,
        "average",
        10000,
    ),
    "TTH01": Recipe(
        "lhe_ordinal",
        "m_tt_GeV",
        "",
        "nominal_weight_pb_average",
        "nominal_weight_pb_average",
        "h_pt_GeV",
        None,
        100,
        340,
        890,
        22,
        "average",
        1000,
    ),
    "Signed": Recipe(
        "event",
        "mass_GeV",
        "shift_GeV",
        "nominal",
        "variation",
        "pt_GeV",
        20,
        30,
        70,
        110,
        4,
    ),
    "DY01": Recipe(
        "event",
        "mass_GeV",
        "",
        "weight_pb",
        "weight_pb",
        "pt_min_GeV",
        None,
        30,
        40,
        200,
        32,
        "pb",
    ),
}


@dataclass
class Source:
    name: str
    columns: list
    raw: bytes | None = None
    parent: object = None

    @classmethod
    def csv(cls, name, raw):
        cols, rows = header(raw)
        require(next(rows, None) is not None, "Empty table.")
        return cls(name, cols, raw)

    @classmethod
    def paired(cls, comparison):
        require(not comparison.mode, "Choose dimuons in Compare.")
        require(
            comparison.matched == len(comparison.rows),
            "Weighted pairing requires the same set of event IDs. Missing records are not zero weights.",
        )
        require(
            comparison.left.source.weight_unit == comparison.right.source.weight_unit,
            "The weight units differ. Choose a common convention.",
        )
        return cls(
            "Dimuons · "
            + comparison.left.source.title
            + " / "
            + comparison.right.source.title,
            ["event", "mass_GeV", "pt_min_GeV", "weight"],
            parent=comparison,
        )

    def default(self):
        if self.parent:
            a, b = self.parent.left, self.parent.right
            return Recipe(
                "event",
                "mass_GeV",
                "",
                "weight" if len(a.source.mapping) == 6 else "",
                "weight" if len(b.source.mapping) == 6 else "",
                "pt_min_GeV",
                a.setting,
                b.setting,
                66,
                116,
                50,
                a.source.weight_unit,
            )
        cols = self.columns
        guess = next(
            (
                k
                for k in cols
                if k.lower() in ("event", "id", "event_id", "lhe_id", "lhe_ordinal")
            ),
            cols[0],
        )
        x = next(
            (k for k in cols if k.lower().endswith("_gev") and k != guess),
            next((k for k in cols if k != guess), ""),
        )
        return Recipe(guess, x, "", "", "", "", None, None, 0, 100, 20)

    def pair_data(self, c):
        cfg = self.default()
        require(
            all(
                getattr(c, k) == getattr(cfg, k)
                for k in (
                    "identifier",
                    "observable",
                    "alternate",
                    "weight_a",
                    "weight_b",
                    "cut",
                    "mode",
                )
            ),
            "Dimuon fields are fixed by the parent comparison.",
        )

        def side(snapshot, order):
            src = snapshot.source.base.src

            def field(k):
                return src.values(k)[order].astype(float)

            x = field(c.observable)
            mask = (field("abs_eta_max") < 2.4) & (x > 66) & (x < 116)
            return (
                x,
                field("weight") if "weight" in src.numeric.columns else np.ones(len(x)),
                field(c.cut),
                mask,
            )

        p = self.parent
        return (
            p.left.keys,
            side(p.left, slice(None)),
            side(p.right, [r[5] for r in p.rows]),
        )

    def csv_data(self, c):
        columns, rows = header(self.raw)
        if any(k.lower().endswith("_pb_average") for k in (c.weight_a, c.weight_b)):
            require(
                c.mode == "average",
                "This column declares average weights. Choose Average pb and confirm N generated.",
            )
        names = list(
            dict.fromkeys(
                k
                for k in (c.observable, c.alternate, c.weight_a, c.weight_b, c.cut)
                if k
            )
        )
        require(
            c.identifier in columns and set(names) <= set(columns),
            "Choose fields in this event table.",
        )
        idx = columns.index(c.identifier)
        keys = []
        positions = {k: columns.index(k) for k in names}
        data = {k: [] for k in names}
        for i, row in enumerate(rows, 1):
            try:
                name = c.identifier
                keys.append(convert(row[idx], "ID"))
                for name, j in positions.items():
                    data[name].append(number(row[j]))
            except (ValueError, ArithmeticError) as exc:
                raise ValueError(f"Record {i:,} · {name} · {exc}") from exc
        values = {k: np.array(v) for k, v in data.items()}
        values[""] = np.ones(len(keys))

        def side(x, w):
            return values[x], values[w], values[c.cut], np.ones(len(keys), bool)

        return (
            keys,
            side(c.observable, c.weight_a),
            side(c.alternate or c.observable, c.weight_b),
        )

    def run(self, c):
        c.check(1)
        try:
            keys, first, second = self.pair_data(c) if self.parent else self.csv_data(c)

            def ensure(values, v):
                x, w, cut, valid = values
                return Side(x, w, valid if v is None else valid & (cut > v))

            with np.errstate(
                over="raise", invalid="raise", under="ignore", divide="raise"
            ):
                return Result(c, keys, ensure(first, c.a), ensure(second, c.b))
        except ArithmeticError as exc:
            raise ValueError(
                "Numerical range exceeded. Rescale weights or observables."
            ) from exc


def example(name):
    path = ROOT / (name + ".csv")
    return Source.csv(path.name, path.read_bytes()), EXAMPLES_CFG[name]


def table(header, rows):
    f = io.StringIO(newline="")
    w = csv.writer(f, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return f.getvalue().encode()


def bins(r):
    a, b = r.left, r.right
    return table(
        [
            "slot",
            "low_inclusive",
            "high_exclusive",
            "N_A",
            "sumw_A",
            "sumw2_A",
            "sigma_A",
            "N_B",
            "sumw_B",
            "sumw2_B",
            "sigma_B",
            "shared_same_bin",
            "cov_AB",
            "delta_B_minus_A",
            "variance_delta",
            "sigma_delta",
            "sigma_if_independent",
        ],
        (
            (
                i,
                r.edges[i - 1] if i else "",
                r.edges[i] if i < len(r.edges) else "",
                a.n[i],
                a.y[i],
                a.q[i],
                a.error[i],
                b.n[i],
                b.y[i],
                b.q[i],
                b.error[i],
                r.overlap[i],
                r.cross[i, i],
                r.delta[i],
                r.var[i],
                r.error[i],
                r.independent[i],
            )
            for i in range(len(r.var))
        ),
    )


def events(r):
    a, b = r.left, r.right
    return table(
        [
            "id",
            "x_A",
            "raw_A",
            "w_A",
            "pass_A",
            "slot_A",
            "x_B",
            "raw_B",
            "w_B",
            "pass_B",
            "slot_B",
            "contribution_B_minus_A",
        ],
        (
            (
                key,
                a.x[i],
                a.raw[i],
                a.w[i],
                int(a.mask[i]),
                a.slot[i],
                b.x[i],
                b.raw[i],
                b.w[i],
                int(b.mask[i]),
                b.slot[i],
                r.diff[i],
            )
            for i, key in enumerate(r.keys)
        ),
    )


def covariance(r):
    return table(
        ["slot_i", "slot_j", "cov_Ai_Bj", "cov_delta_i_j"],
        (
            (i, j, r.cross[i, j], r.cov[i, j])
            for i in range(len(r.var))
            for j in range(len(r.var))
        ),
    )


def payload(source, r):
    files = {
        "bins.csv": bins(r),
        "events.csv": events(r),
        "covariance.csv": covariance(r),
    }
    if source.parent:
        files.update({"pair/" + k: v for k, v in source.parent.payload().items()})
    else:
        files["source.csv"] = source.raw
    meta = {
        "schema": FORMAT,
        "name": source.name,
        "recipe": asdict(r.cfg),
        "summary": r.summary,
        "kind": "dimuon" if source.parent else "table",
        "rows": len(r.keys),
        "model": "paired independent events / Poisson sumw2; fixed normalization; totals include flows",
        "slots": "-1 rejected, 0 below, 1..bins left inclusive / right exclusive, bins+1 above or equal to high",
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    files["weights.json"] = encode(meta)
    require(
        sum(map(len, files.values())) <= MAX_BYTES,
        "Archive exceeds 256 MiB. Use fewer rows.",
    )
    return files


def save(path, source, r):
    write_payload(path, payload(source, r))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.namelist())
                and len(names) in (5, 8)
                and sum(f.file_size for f in z.infolist()) <= MAX_BYTES
                and z.getinfo("weights.json").file_size <= 65536
            )
            meta = json.loads(z.read("weights.json"))
            require(meta["schema"] == FORMAT, "Choose a Weighted events ZIP.")
            require(
                all(
                    sha(z.read(k)) == meta["sha256"][k]
                    for k in names - {"weights.json"}
                ),
                "Checksum mismatch.",
            )
            if meta["kind"] == "dimuon":
                data = io.BytesIO()
                with ZipFile(data, "w", ZIP_STORED) as inner:
                    for k in names:
                        if k.startswith("pair/"):
                            inner.writestr(k[5:], z.read(k))
                source = Source.paired(reopen_pair(data))
            else:
                require(
                    z.getinfo("source.csv").file_size <= LIMIT
                    and isinstance(meta["name"], str)
                    and 0 < len(meta["name"]) <= 512
                    and meta["name"].isprintable()
                )
                source = Source.csv(meta["name"], z.read("source.csv"))
            r = source.run(Recipe(**meta["recipe"]))
            expected = payload(source, r)
            require(
                set(expected) == names
                and all(z.read(k) == blob for k, blob in expected.items()),
                "Weighted replay differs from saved outputs.",
            )
            return source, r
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        BadZipFile,
        RecursionError,
        RuntimeError,
        OverflowError,
    ) as exc:
        raise ValueError("Invalid weighted comparison archive.") from exc
