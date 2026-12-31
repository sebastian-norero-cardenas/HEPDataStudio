# SPDX-License-Identifier: GPL-3.0-only
"""Event-level comparison, independent of any active count histogram."""

import csv
import io
import math
import re
from dataclasses import dataclass

import numpy as np

from .constraint_io import sha
from .data import EXAMPLES
from .project import require

LEVELS = ("hard", "bare", "reco")
PAIRS = ((0, 1), (1, 2), (0, 2))
TRANSITIONS = ("MadGraph → PYTHIA", "PYTHIA → Delphes", "MadGraph → Delphes")
REFERENCE = "f6e696f3eebf35c74430c185bfabef8166951c4d16732702854ee5c18038f101"


@dataclass
class Linked:
    raw: bytes
    digest: str
    ids: list
    mass: np.ndarray
    passed: np.ndarray
    labels: list

    def comparison(self, branch, link):
        a, b = PAIRS[link]
        x, y = self.mass[branch, [a, b]]
        both = np.isfinite(x) & np.isfinite(y)
        da, db = self.passed[branch, [a, b]]
        return x, y, both, da, db

    def summary(self, branch, link):
        x, y, both, da, db = self.comparison(branch, link)
        delta = y[both] - x[both]
        return (
            self.labels[branch],
            TRANSITIONS[link],
            len(x),
            int(both.sum()),
            int(da.sum()),
            int(db.sum()),
            int((da & db).sum()),
            int((da & ~db).sum()),
            int((db & ~da).sum()),
            float(np.median(delta)) if len(delta) else None,
            float(np.mean(delta)) if len(delta) else None,
        )

    @property
    def name(self):
        return (
            "DY01   ·   archived HCS"
            if sha(self.raw) == REFERENCE
            else "Imported HCS comparison"
        )


def read(raw=None):
    if raw is None:
        raw = (EXAMPLES / "DY01-levels.csv").read_bytes()
        require(sha(raw) == REFERENCE, "The reference comparison has changed.")
    require(len(raw) <= 8 * 2**20, "Comparison exceeds 8 MiB.")
    source = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    hdr = source.fieldnames or []
    cols = (
        "ma5_serial",
        "run",
        "mass_GeV",
        "selected",
        "lepton_qed",
        "pt_gt_GeV",
        "abs_eta_lt",
        "mass_ge_GeV",
        "mass_lt_GeV",
        "ma5_sha256",
        "view",
    )
    require(
        len(hdr) == len(set(hdr))
        and {
            "hard_lhe_sha256",
            "lhe_id",
            "level",
            *(p + "_" + k for p in "ab" for k in cols),
        }
        <= set(hdr),
        "Use the paired HCS CSV with shared LHE IDs, hard, bare and reco.",
    )
    vals = {}
    context = None
    for j, row in enumerate(source):
        require(
            j < 15000 and None not in row and None not in row.values(),
            "Incomplete row or more than 5,000 paired events.",
        )
        key = row["hard_lhe_sha256"]
        require(re.fullmatch("[0-9a-f]{64}", key), "Invalid LHE fingerprint.")
        eid = int(row["lhe_id"])
        level = row["level"]
        require(
            level in LEVELS and 0 < eid < 2**53 and (eid, level) not in vals,
            "Missing stage or duplicate LHE event.",
        )
        run = (key,) + tuple(
            row[p + "_" + k]
            for p in "ab"
            for k in cols
            if k not in ("ma5_serial", "mass_GeV", "selected")
        )
        if context is None:
            context = run
            labels = ["QED " + row[p + "_lepton_qed"].upper() for p in "ab"]
            require(
                set(labels) == {"QED ON", "QED OFF"}, "Supply a QED on/off comparison."
            )
        require(context == run, "Mixed run or LHE identity.")
        values = []
        for p in ("a_", "b_"):
            require(
                row[p + "run"]
                and row[p + "view"] == "native"
                and re.fullmatch("[0-9a-f]{64}", row[p + "ma5_sha256"]),
                "Use native HCS exports.",
            )
            require(int(row[p + "ma5_serial"]) == eid, "Event order mismatch.")
            require(
                [float(row[p + k]) for k in cols[5:9]] == [20.0, 2.4, 66.0, 116.0],
                "Expected cuts pT > 20, |η| < 2.4 and [66,116) GeV.",
            )
            t = row[p + "mass_GeV"]
            v = float(t) if t else None
            require(
                v is None or (math.isfinite(v) and 0 < v < 1e6), "Invalid pair mass."
            )
            flag = v is not None and 66 <= v < 116
            require(
                row[p + "selected"] == str(int(flag)),
                "Selection differs from the mass window.",
            )
            values.append((v, flag))
        require(
            level != "hard" or values[0] == values[1],
            "Inconsistent hard event across QED settings.",
        )
        vals[eid, level] = values
    ids = sorted({k[0] for k in vals})
    require(
        ids and len(vals) == len(ids) * 3,
        "Require all three stages for every LHE event. Leave missing masses blank.",
    )
    result = np.array([[vals[eid, lev] for eid in ids] for lev in LEVELS], float)
    return Linked(
        raw,
        context[0],
        ids,
        result[:, :, :, 0].transpose(2, 0, 1),
        result[:, :, :, 1].transpose(2, 0, 1).astype(bool),
        labels,
    )
