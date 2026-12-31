# SPDX-License-Identifier: GPL-3.0-only
"""Equal-weight Monte Carlo PDF ensembles. Member zero is metadata and a distinct prediction."""

import re
from dataclasses import dataclass
from xml.etree import ElementTree as ET

import numpy as np

from . import scale_inputs as si
from .data import EXAMPLES, number
from .project import require
from .scales import ObservableRanges, Sample
from .suite_inputs import header

ROOT = EXAMPLES / "replicas"
MAX_MEMBERS = 500


@dataclass
class Ensemble(ObservableRanges):
    name: str
    raw: bytes
    kind: str
    keys: list
    fields: dict
    mode: str
    group: str
    ids: list
    weights: np.ndarray
    scales: Sample | None = None
    pdf: int | None = None
    origin: dict | None = None

    def __post_init__(self):
        n = len(self.keys)
        require(
            self.name.isprintable()
            and 0 < len(self.name) <= 512
            and self.group.isprintable()
            and 0 < len(self.group) <= 200,
            "Invalid sample or PDF name.",
        )
        require(
            n
            and len(set(self.keys)) == n
            and self.fields
            and len(set(self.ids)) == len(self.ids),
            "Expected unique event and weight IDs and numeric observables.",
        )
        require(
            2 <= len(self.ids) - 1 <= MAX_MEMBERS
            and self.weights.shape == (len(self.ids), n)
            and np.isfinite(self.weights).all(),
            "Missing or nonfinite member weights.",
        )
        for a in self.fields.values():
            require(a.shape == (n,) and np.isfinite(a).all(), "Invalid observable.")
        if self.scales is not None:
            require(
                np.array_equal(self.weights[0], self.scales.weights[si.CENTRAL]),
                "Scale and PDF central weights differ.",
            )

    def run(self, cfg):
        from .replicas import Prediction

        try:
            with np.errstate(
                over="raise", invalid="raise", divide="raise", under="ignore"
            ):
                return Prediction(self, cfg)
        except ArithmeticError as exc:
            raise ValueError(
                "Numerical range exceeded. Rescale weights or observables."
            ) from exc


def family(head):
    require(
        head.count("<initrwgt>") == head.count("</initrwgt>") == 1,
        "Missing initrwgt. Supply a complete replica group.",
    )
    root = ET.fromstring(
        head[head.index("<initrwgt>") : head.index("</initrwgt>") + len("</initrwgt>")]
    )
    definitions = list(root.iter("weight"))
    require(
        len({x.attrib["id"] for x in definitions}) == len(definitions),
        "Repeated generator weight ID.",
    )
    groups = [
        g
        for g in root.findall("weightgroup")
        if g.get("combine", "").lower() == "replicas"
    ]
    require(
        len(groups) == 1,
        "Require one explicit replicas group. Hessian and mixed ensembles are unsupported.",
    )
    g = groups[0]
    label = g.get("name", "")
    declared = re.findall(r"\bmem\s*=\s*1\s*-\s*(\d+)\b", g.text or "", re.IGNORECASE)
    require(
        len(declared) == 1,
        "Require an explicit mem=1-N replica count, or import a PDF CSV.",
    )
    n = int(declared[0])
    require(2 <= n <= MAX_MEMBERS, "Use 2 to 500 equal-weight replicas.")
    ids = {}
    bases = set()
    for item in g.findall("weight"):
        a = item.attrib
        require(
            set(a) == {"id", "MUR", "MUF", "PDF"}
            and number(a["MUR"]) == number(a["MUF"]) == 1,
            "Replica scales must be nominal without extra variations.",
        )
        si.validate_id(a["id"])
        text = (item.text or "").strip()
        pdf_id = int(a["PDF"])
        member = 0
        if text:
            m = re.fullmatch(
                r"PDF\s*=\s*(\d+)\s+MemberID\s*=\s*(\d+)", text, re.IGNORECASE
            )
            require(m is not None, "Ambiguous replica definition.")
            base, member = map(int, m.groups())
            require(pdf_id == base + member, "PDF number and member disagree.")
        bases.add(pdf_id - member)
        require(
            member not in ids and 0 <= member <= n,
            "Duplicate or unexpected replica member.",
        )
        ids[member] = a["id"]
    require(len(bases) == 1, "Do not mix PDF families.")
    missing = sorted(set(range(n + 1)) - set(ids))
    require(not missing, "Missing PDF members " + str(missing[:10]) + ".")
    pdf = str(next(iter(bases)))
    # Keep scale and PDF coordinates disjoint. Only the nominal-scale PDF group
    # contributes to the ensemble. One optional scale group is retained separately.
    if any(
        "scale" in x.get("name", "").lower()
        and x.get("combine", "").lower() == "envelope"
        for x in root.findall("weightgroup")
    ):
        other, scale_pdf, scale_name, _ = si.coordinates(head)
        require(
            scale_pdf == pdf, "PDF group and scale group have different central PDFs."
        )
        ids.update(other)
    else:
        scale_name = None
    return ids, pdf, (label, scale_name), len(definitions)


def from_lhe(name, raw, kind, keys, fields, w, ids, mode, origin):
    group, scale_name = origin["group"]
    cols = sorted(k for k in ids if isinstance(k, int))
    require(
        np.array_equal(w[0], w[si.CENTRAL]),
        "PDF member 0 must match XWGTUP for this MadGraph profile.",
    )
    scales = None
    if scale_name:
        scales = Sample(
            name,
            raw,
            kind,
            keys,
            fields,
            {k: v for k, v in w.items() if isinstance(k, tuple)},
            {k: v for k, v in ids.items() if isinstance(k, tuple)},
            mode,
            {**origin, "group": scale_name},
        )
    return Ensemble(
        name,
        raw,
        kind,
        keys,
        fields,
        mode,
        group,
        [ids[k] for k in cols],
        np.stack([w[k] for k in cols]),
        scales,
        int(origin["pdf"]),
        {**origin, "group": group, "scale_group": scale_name},
    )


def parse(name, raw):
    if name.lower().endswith((".lhe", ".lhe.gz")):
        return si.parse(name, raw, family=family, factory=from_lhe)
    cols, rows = header(raw)
    nominal = [k for k in cols if k in si.MODES]
    require(
        "event" in cols and len(nominal) == 1 and len(cols) <= MAX_MEMBERS + 40,
        "Use event, numeric fields, one nominal column and pdf:member:count:ID columns.",
    )
    blocks = {}
    fields = {}
    ids = {}
    counts = set()
    for c in cols:
        if c in ("event", nominal[0]):
            continue
        if c.startswith("pdf:"):
            m = re.fullmatch(r"pdf:(\d+):(\d+):([^:]+)", c)
            require(m is not None, "Use pdf:member:count:ID.")
            member, count = map(int, m.groups()[:2])
            require(
                1 <= member <= count <= MAX_MEMBERS and member not in blocks,
                "Invalid or duplicate replica number.",
            )
            si.validate_id(m[3])
            counts.add(count)
            blocks[member] = c
            ids[member] = m[3]
        else:
            require(
                c.isprintable()
                and c.strip() == c
                and c[0] not in "=+-@"
                and not c.startswith("w:"),
                "Expected a numeric observable. Import one PDF family at a time.",
            )
            fields[c] = []
    require(
        len(counts) == 1 and len(blocks) == next(iter(counts)) and len(blocks) >= 2,
        "Incomplete PDF family. Declare every member from 1 through N.",
    )
    keys = []
    order = [nominal[0]] + [blocks[k] for k in range(1, len(blocks) + 1)]
    weights = [[] for _ in order]
    for i, row in enumerate(rows, 1):
        rec = dict(zip(cols, row, strict=True))
        key = rec["event"]
        require(
            0 < len(key) <= 256 and key.strip() == key and key.isprintable(),
            f"Invalid ID at record {i}.",
        )
        keys.append(key)
        for col, arr in [*fields.items(), *zip(order, weights, strict=True)]:
            try:
                arr.append(number(rec[col]))
            except ValueError as exc:
                raise ValueError(
                    f"Record {i} · {col} · missing or invalid number."
                ) from exc
    return Ensemble(
        name,
        raw,
        "csv",
        keys,
        {k: np.array(v) for k, v in fields.items()},
        si.MODES[nominal[0]],
        "CSV replicas",
        ["nominal"] + [ids[k] for k in range(1, len(blocks) + 1)],
        np.array(weights),
    )


def example(i):
    from dataclasses import replace

    p = si.ROOT / "JJ01.lhe.gz" if i == 0 else ROOT / "Control.csv"
    s = parse(p.name, p.read_bytes())
    c = s.default()
    return s, replace(c, low=70, high=130, bins=6) if i else c
