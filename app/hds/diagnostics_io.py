# SPDX-License-Identifier: GPL-3.0-only
"""Versioned cut diagnostics. Recompute from the same cutflow and input weights."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import cutflow_io
from . import diagnostics as dg
from .constraint_io import encode, sha
from .cutflow_io import clean
from .project import MAX_BYTES, require, write_payload
from .weight_io import table

SCHEMA = "hds.cut-diagnostics/1"


def ranking(d):
    header = [
        "stage",
        "field",
        "op",
        "value",
        "unit",
        "rank_exclusive",
        "rank_abs_gain",
        "all_failures",
        "first_rejected",
        "exclusive",
        "n_minus_one_events",
        "negative_recovered",
    ]
    for k, v in zip(dg.QUANTITIES, d.series, strict=True):
        header.extend(k + "_" + f for f in v.row(0))
        header.extend((k + "_invalid_pdf", k + "_invalid_scales"))

    def rows():
        for i in d.order():
            c = d.cuts[i]
            row = [
                d.tags[i],
                c.field,
                c.op,
                c.value,
                d.r.unit,
                d.order().index(i) + 1,
                d.order(1).index(i) + 1,
                d.total[i],
                d.first[i],
                d.exclusive[i],
                d.kept + d.exclusive[i],
                int((d.only[i] & (d.weights < 0)).sum()),
            ]
            for v in d.series:
                row.extend([*v.row(i).values(), v.bad_pdf[i], v.bad_scale[i]])
            yield row

    return table(header, rows())


def events(d):
    def rows():
        for j, (key, w, first) in enumerate(
            zip(d.s.keys, d.weights, d.first_index, strict=True)
        ):
            tags = [d.tags[i] for i in np.flatnonzero(d.fail[:, j])]
            yield [
                j + 1,
                "id:" + key,
                w,
                int(first < 0),
                "" if first < 0 else d.tags[first],
                len(tags),
                " ".join(tags),
                tags[0] if len(tags) == 1 else "",
            ]

    return table(
        [
            "row",
            "event_key",
            "yield",
            "selected",
            "first_rejected",
            "failures",
            "failed_stages",
            "exclusive",
        ],
        rows(),
    )


def pairs(d):
    def rows():
        for i, a in enumerate(d.tags):
            for j, b in enumerate(d.tags):
                both = d.shared[i, j]
                either = d.total[i] + d.total[j] - both
                gain = d.exclusive[i] + (d.exclusive[j] + d.pair[i, j] if i != j else 0)
                yield [
                    a,
                    b,
                    clean(d.phi[i, j]),
                    both,
                    d.total[i] - both,
                    d.total[j] - both,
                    d.size - either,
                    d.pair[i, j] if i != j else "",
                    gain,
                    d.kept + gain,
                ]

    return table(
        [
            "i",
            "j",
            "phi",
            "both_fail",
            "fail_i_pass_j",
            "pass_i_fail_j",
            "both_pass",
            "exactly_pair",
            "recovered",
            "selected_without",
        ],
        rows(),
    )


def spectra(d):
    def rows():
        for i, tag in enumerate(d.tags):
            edges, counts = d.histogram(i)
            for key, (n, w, mc) in zip(
                ("n_minus_one", "selected", "recovered"), counts, strict=True
            ):
                for j in range(d.bins):
                    yield [
                        tag,
                        d.cuts[i].field,
                        key,
                        j + 1,
                        edges[j],
                        edges[j + 1],
                        int(j == d.bins - 1),
                        n[j],
                        w[j],
                        mc[j],
                    ]

    return table(
        [
            "stage",
            "field",
            "sample",
            "bin",
            "left",
            "right",
            "right_closed",
            "events",
            "yield",
            "mc",
        ],
        rows(),
    )


def tex(d):
    def num(v):
        if not np.isfinite(v):
            return r"\mathrm{n/a}"
        t = f"{v:.5g}"
        if "e" not in t:
            return t
        a, b = t.split("e")
        return a + r"\times 10^{" + str(int(b)) + "}"

    unit = (
        r"\mu\mathrm{b}"
        if d.r.factor == 1e6
        else r"\mathrm{pb}"
        if d.r.unit == "pb"
        else r"\sum w"
    )
    out = [
        "% Stage labels refer to the accompanying cutflow. Gain = yield without the cut minus selected yield."
    ]
    for j in range(0, d.n, 14):
        out.extend(
            [
                r"\par\medskip\noindent\begingroup\scriptsize\setlength{\tabcolsep}{3pt}",
                r"\begin{tabular}{lrrrrrrr}\hline",
                r"Cut & Fail & First & Only & $N_{-i}$ & Gain $\pm$ MC $("
                + unit
                + r")$ & PDF $\sigma$ & Retain (\%) \\ \hline",
            ]
        )
        for i in d.order()[j : j + 14]:
            w = [
                num(x[i] / d.r.factor) for x in (d.gain.central, d.gain.stat, d.gain.sd)
            ]
            row = [
                d.tags[i],
                str(d.total[i]),
                str(d.first[i]),
                str(d.exclusive[i]),
                str(d.kept + d.exclusive[i]),
                "$" + w[0] + r"\pm " + w[1] + "$",
                "$" + w[2] + "$",
                "$" + num(100 * d.retention.central[i]) + "$",
            ]
            out.append(" & ".join(row) + r" \\")
        out.append(r"\hline\end{tabular}\endgroup\par")
    return ("\n".join(out) + "\n").encode("ascii")


def payload(d):
    v = table(
        ["stage", "variation", "weight_id", *dg.QUANTITIES],
        (
            [tag, label, key, *[clean(x.y[u, i]) for x in d.series]]
            for i, tag in enumerate(d.tags)
            for u, (label, key) in enumerate(d.r.labels)
        ),
    )
    cov = table(
        ["quantity", "i", "j", "mc", "pdf"],
        (
            [key, d.tags[i], d.tags[j], clean(x), clean(s.pdf[i, j])]
            for key, s in zip(dg.QUANTITIES, d.series, strict=True)
            for (i, j), x in np.ndenumerate(s.mc)
        ),
    )
    data = {"flow/" + name: b for name, b in cutflow_io.payload(d.r).items()}
    data.update(
        {
            "ranking.csv": ranking(d),
            "ranking.tex": tex(d),
            "events.csv": events(d),
            "pairs.csv": pairs(d),
            "spectra.csv": spectra(d),
            "variations.csv": v,
            "covariance.csv": cov,
        }
    )
    data["diagnostics.json"] = encode(
        {
            "schema": SCHEMA,
            "side": d.k,
            "bins": d.bins,
            "summary": d.summary,
            "conventions": "First loss follows order. Exclusive losses fail exactly one active cut. Gain uses only recovered weights. Retention = full / N-1. Acceptance change = gain / inclusive. Phi is unweighted over all events. IDs use an id: prefix.",
            "sha256": {key: sha(value) for key, value in data.items()},
        }
    )
    require(
        sum(map(len, data.values())) <= MAX_BYTES,
        "Diagnostics archive exceeds 256 MiB.",
    )
    return data


def save(path, d):
    write_payload(path, payload(d))


def reopen(path):
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            require(
                len(names) == len(z.infolist())
                and sum(x.file_size for x in z.infolist()) <= MAX_BYTES,
                "Invalid size or duplicate entries.",
            )
            if "diagnostics.json" not in names:
                r = cutflow_io.reopen(path)
                k = 0 if any(c.enabled for c in r.cfg.a) else 1
                return dg.run(r, k)
            require(
                len(names) == 16
                and z.getinfo("diagnostics.json").file_size <= 2 * 1024 * 1024,
                "Malformed diagnostics archive.",
            )
            meta = json.loads(z.read("diagnostics.json"))
            require(meta["schema"] == SCHEMA, "Unknown diagnostics format.")
            with TemporaryDirectory() as tmp:
                p = Path(tmp) / "flow.zip"
                write_payload(
                    p, {k[5:]: z.read(k) for k in names if k.startswith("flow/")}
                )
                d = dg.run(cutflow_io.reopen(p), meta["side"], meta["bins"])
            expected = payload(d)
            require(
                set(expected) == names
                and all(z.read(k) == v for k, v in expected.items()),
                "Reconstructed diagnostics differ from saved outputs.",
            )
            return d
    except (
        BadZipFile,
        IndexError,
        AttributeError,
        KeyError,
        RuntimeError,
        RecursionError,
        TypeError,
        OverflowError,
    ) as exc:
        raise ValueError("Invalid diagnostic study.") from exc
