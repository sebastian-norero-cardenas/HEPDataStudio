# SPDX-License-Identifier: GPL-3.0-only
"""One ordered set of absolute event weights shared by spectra and cut scans."""

from dataclasses import asdict, replace

import numpy as np

from . import replica_inputs as pdf
from . import scale_inputs as scale
from .data import EXAMPLES
from .project import require
from .scales import GRID, ObservableRanges, Sample
from .suite_inputs import header


class Source(ObservableRanges):
    def __init__(self, s):
        self.name, self.raw, self.kind = s.name, s.raw, s.kind
        self.keys, self.fields, self.mode, self.origin = (
            s.keys,
            s.fields,
            s.mode,
            s.origin,
        )
        self.scales = s if isinstance(s, Sample) else s.scales
        self.pdf = s if isinstance(s, pdf.Ensemble) else None
        self.members = len(s.ids) - 1 if self.pdf else 0
        self.nominal = s.weights[0] if self.pdf else s.weights[scale.CENTRAL]

    def variations(self, points):
        if self.pdf:
            for i, key in enumerate(self.pdf.ids):
                yield ("central" if not i else f"R{i}", key), self.pdf.weights[i]
        else:
            yield (
                (
                    "central",
                    self.scales.ids[scale.CENTRAL] if self.scales else "nominal",
                ),
                self.nominal,
            )
        if self.scales:
            self.scales.check(points)
            for a, b in GRID[1:points]:
                k = a, b
                yield (f"scale_{a:g}_{b:g}", self.scales.ids[k]), self.scales.weights[k]

    def scan(self, field):
        if (
            self.kind == "lhe"
            and self.origin.get("dijet")
            and field == "leading_pt_GeV"
        ):
            return 20.0, 80.0
        x = self.fields[field]
        a, b = float(x.min()), float(x.max())
        return a, b if b > a else a + max(1, abs(a) * 0.05)

    def default(self, field=None):
        field = field or next(iter(self.fields))
        return self.from_settings(super().default(field))

    def from_settings(self, c):
        from .ratios import Config

        cut = c.cut or next(
            (k for k in ("leading_pt_GeV", "pt_GeV") if k in self.fields), c.observable
        )
        a, b = self.scan(cut)
        t = (
            c.threshold
            if c.cut
            else 30.0
            if self.kind == "lhe" and cut == "leading_pt_GeV"
            else (a + b) / 2
        )
        return Config(**asdict(replace(c, cut=cut, threshold=t)), start=a, stop=b)

    def run(self, c):
        from .ratios import Study

        try:
            with np.errstate(
                over="raise", invalid="raise", divide="raise", under="ignore"
            ):
                return Study(self, c)
        except ArithmeticError as exc:
            raise ValueError(
                "Numerical range exceeded. Rescale weights or observables."
            ) from exc


def family(head):
    from xml.etree import ElementTree as ET

    if "<initrwgt>" in head and "</initrwgt>" in head:
        block = head[
            head.index("<initrwgt>") : head.index("</initrwgt>") + len("</initrwgt>")
        ]
        groups = ET.fromstring(block).findall("weightgroup")
        if any(g.get("combine", "").lower() == "replicas" for g in groups):
            return pdf.family(head)
    return scale.coordinates(head)


def from_lhe(*args):
    factory = pdf.from_lhe if 0 in args[6] else Sample
    return Source(factory(*args))


def from_table(name, raw, kind, keys, fields, weights, ids, mode, origin):
    if len(weights) > 1:
        return Source(Sample(name, raw, kind, keys, fields, weights, ids, mode, origin))
    require(
        keys
        and fields
        and len(set(keys)) == len(keys)
        and name.isprintable()
        and len(name) <= 512,
        "Require distinct events and a numeric observable.",
    )
    from types import SimpleNamespace

    return Source(
        SimpleNamespace(
            name=name,
            raw=raw,
            kind=kind,
            keys=keys,
            fields=fields,
            mode=mode,
            origin={"weights": "absolute", "group": "Nominal"},
            scales=None,
            weights=weights,
        )
    )


def parse(name, raw):
    if name.lower().endswith((".lhe", ".lhe.gz")):
        return scale.parse(name, raw, family=family, factory=from_lhe)
    cols, _ = header(raw)
    if any(k.startswith("pdf:") for k in cols):
        return Source(pdf.parse(name, raw))
    return scale.csv_sample(name, raw, factory=from_table)


def example(i):
    if not i:
        s = Source(pdf.example(0)[0])
        return s, s.default("max_abs_eta")
    f = EXAMPLES / "ratios" / "Control.csv"
    s = parse(f.name, f.read_bytes())
    return s, replace(
        s.default(), low=70, high=130, bins=6, threshold=30, start=10, stop=50, steps=40
    )
