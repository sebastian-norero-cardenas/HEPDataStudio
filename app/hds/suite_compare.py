# SPDX-License-Identifier: GPL-3.0-only
"""Paired changes. A missing operation, an unknown decision and a failure differ."""

import csv
import io
import json
from collections import Counter
from itertools import combinations
from zipfile import BadZipFile, ZipFile

from .constraint_io import encode, sha
from .project import MAX_BYTES, require, write_payload
from .suite_data import THRESHOLDS
from .suite_inputs import FIELDS, HDMS, LIMIT, collider, hdms_tables, reference

STATES = ("Pass", "Fail", "Review")
KINDS = ("Enter", "Leave", "Review", "Only A", "Only B", "Same")
FORMAT = "hds.suite-comparison/1"


def choices(source):
    if source.mode:
        return [
            ("".join(group), " + ".join(source.names["ABC".index(k)] for k in group))
            for n in range(len(source.names), 0, -1)
            for group in combinations(source.default, n)
        ]
    return [(n, f"min pT > {n} GeV") for n in THRESHOLDS]


def requires_confirmation(a, b):
    return not a.mode and (a.files != b.files or a.mapping[0] != b.mapping[0])


def category(a, b):
    if not a:
        return "Only B"
    if not b:
        return "Only A"
    if "Review" in (a, b):
        return "Review"
    if a == b:
        return "Same"
    return "Enter" if b == "Pass" else "Leave"


class Snapshot:
    def __init__(self, source, setting):
        require(setting in dict(choices(source)), "Select a hypothesis for this study.")
        self.source, self.setting = source, setting
        s, r = source.run(setting)
        self.keys = source.ids
        self.names = source.names
        raw = s.src.raw
        self.mass = raw["mass_GeV"].to_list()
        if source.mode:
            self.states = [STATES[i] for i in r.joint]
            self.fields = [s.decisions.py, "fraction", "SI_mean_pb", "SI_note"]
            self.values = [raw[k].to_list() for k in self.fields]
            for test in r.results.values():
                self.fields.append(test.rule.curve.name)
                self.values.append([STATES[i] for i in test.state])
        else:
            self.states = ["Fail"] * len(self.keys)
            for i in s.ids:
                self.states[i] = "Pass"
            self.fields = [FIELDS[i] for i in (1, 2, 4)]
            if "weight" in raw.columns:
                self.fields.append("weight")
            self.values = [raw[k].to_list() for k in self.fields]
        self.passed = self.states.count("Pass")
        self.review = self.states.count("Review")

    def details(self, i):
        if i is None:
            return [""] * (len(self.fields) + 1)
        return [self.mass[i], *(v[i] for v in self.values)]

    def spec(self):
        return {
            "name": self.source.title,
            "mapping": self.source.mapping,
            "reference": self.source.reference,
            "setting": self.setting,
            "hypothesis": dict(choices(self.source))[self.setting],
            "rows": len(self.keys),
            "passed": self.passed,
            "review": self.review,
        }


class Comparison:
    def __init__(self, a, first, b, second, confirmed=False):
        require(a.mode == b.mode, "Use studies of the same kind.")
        self.mode = a.mode
        self.confirmed = requires_confirmation(a, b)
        require(
            not self.confirmed or confirmed is True,
            "Confirm that these two files use the same event IDs.",
        )
        self.left = Snapshot(a, first)
        self.right = Snapshot(b, second)
        self.rows = []
        self.counts = Counter()
        lookup = {key: j for j, key in enumerate(self.right.keys)}
        for i, key in enumerate(self.left.keys):
            self.add(key, i, lookup.pop(key, None))
        for key, j in lookup.items():
            self.add(key, None, j)
        self.matched = len(self.rows) - self.counts["Only A"] - self.counts["Only B"]

    def add(self, key, i, j):
        a = self.left.states[i] if i is not None else ""
        b = self.right.states[j] if j is not None else ""
        change = category(a, b)
        self.rows.append((change, a, b, key, i, j))
        self.counts[change] += 1

    def csv(self):
        out = io.StringIO(newline="")
        w = csv.writer(out)
        w.writerow(
            [
                "change",
                "state_A",
                "state_B",
                *(["run_id", "contact_run_id"] if self.mode else ["event"]),
                "record_A",
                "record_B",
                *[
                    f"{key}_{side}"
                    for side, s in (("A", self.left), ("B", self.right))
                    for key in ("mass_GeV", *s.fields)
                ],
            ]
        )
        for change, a, b, key, i, j in self.rows:
            w.writerow(
                [
                    change,
                    a,
                    b,
                    *(key if self.mode else [key]),
                    i + 1 if i is not None else "",
                    j + 1 if j is not None else "",
                    *self.left.details(i),
                    *self.right.details(j),
                ]
            )
        return out.getvalue().encode()

    def payload(self):
        files = {"changes.csv": self.csv()}
        for tag, side in (("A", self.left), ("B", self.right)):
            files.update({tag + "/" + k: v for k, v in side.source.files.items()})
        spec = {
            "format": FORMAT,
            "channel": "HDMS" if self.mode else "HCS",
            "A": self.left.spec(),
            "B": self.right.spec(),
            "shared_ids_confirmed": self.confirmed,
            "matched": self.matched,
            "counts": {k: self.counts[k] for k in KINDS},
            "sha256": {k: sha(x) for k, x in files.items()},
        }
        files["comparison.json"] = encode(spec)
        require(
            sum(map(len, files.values())) <= MAX_BYTES, "Comparison exceeds 256 MiB."
        )
        return files

    def save(self, path):
        write_payload(path, self.payload())


def reopen(path):
    """No extraction. Replay both policies and verify the complete table and manifest."""
    try:
        with ZipFile(path) as z:
            names = z.namelist()
            require(
                len(names) == len(set(names))
                and len(names) in (4, 8)
                and sum(m.file_size for m in z.infolist()) <= MAX_BYTES
                and z.getinfo("comparison.json").file_size <= 65536,
                "Invalid comparison archive.",
            )
            spec = json.loads(z.read("comparison.json"))
            require(
                spec["format"] == FORMAT and spec["channel"] in ("HCS", "HDMS"),
                "Unsupported comparison format.",
            )
            mode = int(spec["channel"] == "HDMS")
            sources = []
            for tag in ("A", "B"):
                cfg = spec[tag]
                keys = HDMS if mode else ("pairs.csv",)
                require(all(z.getinfo(tag + "/" + k).file_size <= LIMIT for k in keys))
                files = {k: z.read(tag + "/" + k) for k in keys}
                require(
                    all(
                        sha(v) == spec["sha256"][tag + "/" + k]
                        for k, v in files.items()
                    ),
                    "Input checksum mismatch.",
                )
                if cfg["reference"] is True:
                    src = reference(mode)
                    require(
                        src.files == files,
                        "The packaged reference differs from this installation.",
                    )
                else:
                    require(
                        isinstance(cfg["name"], str)
                        and 0 < len(cfg["name"]) <= 512
                        and cfg["name"].isprintable()
                    )
                    if mode:
                        src = hdms_tables(files)
                        src.title = cfg["name"]
                    else:
                        src = collider(
                            cfg["name"],
                            files["pairs.csv"],
                            [tuple(row) for row in cfg["mapping"]],
                        )
                sources.extend([src, cfg["setting"]])
            result = Comparison(*sources, spec["shared_ids_confirmed"])
            payload = result.payload()
            require(
                set(names) == set(payload)
                and all(z.read(k) == blob for k, blob in payload.items()),
                "Replay differs from the saved comparison.",
            )
            return result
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
        raise ValueError("Invalid comparison package.") from exc
