# SPDX-License-Identifier: GPL-3.0-only
"""Export, replay and transfer of event-level selections. All replay inputs are embedded."""

import json
from dataclasses import asdict
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import cutflow as cf
from . import ratio_inputs, ratio_io, replica_io, scale_io
from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .suite_inputs import LIMIT
from .weight_io import table

FORMAT = "hds.cutflow/1"
QUANTITIES = ("yield", "step", "cumulative")


def clean(x):
    return float(x) if np.isfinite(x) else ""


def stages(r):
    header = [
        "strategy",
        "stage",
        "field",
        "op",
        "value",
        "enabled",
        "events",
        "rejected",
        "negative",
        "sumw_raw",
        "unit",
        "sumw2",
    ]
    for name, s in zip(QUANTITIES, r.series, strict=True):
        header.extend(f"{name}_{key}" for key in s.row(0))
        header.extend([name + "_invalid_pdf", name + "_invalid_scales"])

    def rows():
        for j, (k, i) in enumerate(r.stages):
            c = r.cfg.chains[k][i - 1] if i else None
            row = [
                "AB"[k],
                i,
                c.field if c else "",
                c.op if c else "",
                c.value if c else "",
                int(c.enabled) if c else "",
                r.count[j],
                r.lost[j],
                r.negative[j],
                r.raw[j],
                r.unit,
                r.yield_.mc[j, j],
            ]
            for s in r.series:
                row.extend(s.row(j).values())
                row.extend([s.bad_pdf[j], s.bad_scale[j]])
            yield row

    return table(header, rows())


def events(r):
    # A reversible prefix protects textual event IDs in spreadsheets, including leading zeros.
    def rows():
        for i, (key, a, b, w) in enumerate(
            zip(r.s.keys, *r.depth, r.s.nominal, strict=True), 1
        ):
            left, right = a == len(r.cfg.a), b == len(r.cfg.b)
            group = ("neither", "B", "A", "both")[2 * int(left) + int(right)]
            yield [i, "id:" + key, a, b, group, w, w / r.div]

    return table(
        [
            "row",
            "event_key",
            "last_passed_a",
            "last_passed_b",
            "final",
            "raw_weight",
            "yield",
        ],
        rows(),
    )


def variations(r):
    return table(
        ["stage", "variation", "weight_id", *QUANTITIES],
        (
            [tag, name, weight, *[clean(s.y[k, i]) for s in r.series]]
            for i, tag in enumerate(r.tags)
            for k, (name, weight) in enumerate(r.labels)
        ),
    )


def covariance(r):
    return table(
        ["quantity", "stage_i", "stage_j", "mc", "pdf"],
        (
            [key, r.tags[i], r.tags[j], clean(x), clean(s.pdf[i, j])]
            for key, s in zip(QUANTITIES, r.series, strict=True)
            for (i, j), x in np.ndenumerate(s.mc)
        ),
    )


def comparison(r):
    return table(
        ["quantity", "A", "B", "both", "A_only", "B_only", *r.difference.row(0)],
        (
            [
                key,
                clean(s.central[r.ends[0]]),
                clean(s.central[r.ends[1]]),
                r.shared,
                *r.only,
                *d.row(0).values(),
            ]
            for key, s, d in [
                ("yield_B_minus_A", r.yield_, r.difference),
                ("efficiency_B_minus_A", r.cumulative, r.delta_eff),
            ]
        ),
    )


LATEX = {
    "leading_pt_GeV": r"p_{T}^{\max}",
    "max_abs_eta": r"\max |\eta|",
    "mass_GeV": r"m",
    "delta_eta": r"|\Delta\eta|",
    "HT_GeV": "H_T",
    "pt_GeV": "p_T",
}
SYMBOL = {">=": r"\geq", "<=": r"\leq", "==": "=", "!=": r"\ne"}


def tex(r):
    def num(x, exact=False):
        if not np.isfinite(x):
            return r"\mathrm{n/a}"
        text = str(x).removesuffix(".0") if exact else f"{x:.5g}"
        if "e" in text:
            base, p = text.split("e")
            return base + r"\times10^{" + str(int(p)) + "}"
        return text

    def condition(c):
        if c is None:
            return "All events"
        field = LATEX.get(
            c.field, "x_{" + str(1 + list(r.s.fields).index(c.field)) + "}"
        )
        suffix = r"\,\mathrm{GeV}" if c.field.endswith("_GeV") else ""
        return (
            "$"
            + field
            + " "
            + SYMBOL.get(c.op, c.op)
            + " "
            + num(c.value, True)
            + suffix
            + "$"
            + ("" if c.enabled else " (off)")
        )

    unit = (
        r"\mu\mathrm{b}"
        if r.factor == 1e6
        else r"\mathrm{pb}"
        if r.unit == "pb"
        else r"\sum w"
    )
    lines = [
        "% HEP Data Studio. Standalone fragment for use inside a LaTeX document.",
        "% The last column gives the PDF standard deviation in percentage points.",
        "% For generic fields x_i refers to numeric observable i in input order.",
    ]
    for k, chain in enumerate(r.cfg.chains):
        for first in range(0, len(chain) + 1, 15):
            lines.extend(
                [
                    r"\par\medskip\noindent\begingroup\scriptsize\setlength{\tabcolsep}{3pt}",
                    r"\begin{tabular}{llrrrrr}\hline",
                    r"Stage & Selection & $N$ & Yield $\pm$ MC $("
                    + unit
                    + r")$ & Step (\%) & Total (\%) & PDF (pp) \\ \hline",
                ]
            )
            for i in range(first, min(first + 15, len(chain) + 1)):
                j = i + (r.ends[0] + 1 if k else 0)
                row = [
                    r.tags[j],
                    condition(chain[i - 1] if i else None),
                    str(r.count[j]),
                    "$"
                    + num(r.yield_.central[j] / r.factor)
                    + r"\pm "
                    + num(r.yield_.stat[j] / r.factor)
                    + "$",
                    *[
                        "$" + num(100 * v) + "$"
                        for v in [
                            r.step.central[j],
                            r.cumulative.central[j],
                            r.cumulative.sd[j],
                        ]
                    ],
                ]
                lines.append(" & ".join(row) + r" \\")
            lines.extend([r"\hline\end{tabular}\endgroup\par", ""])
    return ("\n".join(lines) + "\n").encode("ascii")


def payload(r):
    s = r.s
    path = (
        ("input.lhe.gz" if s.raw.startswith(b"\x1f\x8b") else "input.lhe")
        if s.kind == "lhe"
        else "input.csv"
    )
    files = {
        path: s.raw,
        "cutflow.csv": stages(r),
        "cutflow.tex": tex(r),
        "events.csv": events(r),
        "comparison.csv": comparison(r),
        "variations.csv": variations(r),
        "covariance.csv": covariance(r),
    }
    meta = {
        "schema": FORMAT,
        "name": s.name,
        "mode": s.mode,
        "origin": s.origin,
        "observables": list(s.fields),
        "plan": asdict(r.cfg),
        "summary": r.summary,
        "model": "Prefix AND. Stage 0 is inclusive. Disabled cuts keep their stage. Step and cumulative efficiencies are fractions. Events use an id: prefix. MC covariance includes shared events. PDF sample covariance excludes central. Scale extrema use matched weights.",
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    files["cutflow.json"] = encode(meta)
    require(
        sum(map(len, files.values())) <= MAX_BYTES, "Cutflow archive exceeds 256 MiB."
    )
    return files


def save(path, r):
    write_payload(path, payload(r))


def transfer(r):
    c = r.cfg
    s = ratio_inputs.parse(r.s.name, r.s.raw)
    baseline = getattr(c, "reference", None)
    ref = (cf.Cut(c.cut, ">", baseline),) if baseline is not None else ()
    chain = ref + ((cf.Cut(c.cut, ">", c.threshold),) if c.cut else ())
    return cf.run(s, cf.Plan(chain, ref, c.points, c.generated))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.namelist())
                and sum(e.file_size for e in z.infolist()) <= MAX_BYTES,
                "Invalid size or duplicate entries.",
            )
            if "cutflow.json" not in names:
                for key, reader in [
                    ("ratios", ratio_io),
                    ("replicas", replica_io),
                    ("scales", scale_io),
                ]:
                    if key + ".json" in names:
                        return transfer(reader.reopen(path))
                raise ValueError(
                    "Choose a Cutflow, Ratios, PDF replicas or Systematics study."
                )
            sources = names & {"input.lhe", "input.lhe.gz", "input.csv"}
            require(
                len(sources) == 1
                and len(names) == 8
                and z.getinfo("cutflow.json").file_size <= 2 * 1024 * 1024,
                "Malformed cutflow archive.",
            )
            key = sources.pop()
            require(z.getinfo(key).file_size <= LIMIT, "Input too large.")
            m = json.loads(z.read("cutflow.json"))
            require(
                m["schema"] == FORMAT and isinstance(m["name"], str),
                "Unknown cutflow format.",
            )
            p = m["plan"]

            def chain(k):
                require(
                    isinstance(p[k], list) and len(p[k]) <= cf.MAX_CUTS,
                    "Invalid cut list.",
                )
                return tuple(cf.Cut(**e) for e in p[k])

            cfg = cf.Plan(chain("a"), chain("b"), p["points"], p["generated"])
            r = cf.run(ratio_inputs.parse(m["name"], z.read(key)), cfg)
            files = payload(r)
            require(
                names == set(files) and all(z.read(k) == v for k, v in files.items()),
                "Reconstructed cutflow differs from saved outputs.",
            )
            return r
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        RuntimeError,
        BadZipFile,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ValueError("Invalid cutflow study.") from exc
