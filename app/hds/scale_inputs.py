# SPDX-License-Identifier: GPL-3.0-only
"""A constrained MadGraph LHE profile and explicit per-event weight tables."""

import gzip
import io
import math
import re
import zlib
from xml.etree import ElementTree as ET

import numpy as np

from .data import EXAMPLES, number
from .project import require
from .scales import GRID, Sample
from .suite_inputs import LIMIT, MAX_ROWS, header
from .weight_io import table

ROOT = EXAMPLES / "scales"
CENTRAL = (1.0, 1.0)
MODES = {"nominal": "sum", "nominal_pb": "pb", "nominal_pb_average": "average"}
EXPANDED = 96 * 1024 * 1024


def parse(name, raw, *, family=None, factory=Sample):
    require(0 < len(raw) <= LIMIT, "Choose a nonempty table or LHE up to 32 MiB.")
    try:
        if name.lower().endswith((".lhe", ".lhe.gz")):
            return lhe(name, raw, family or coordinates, factory)
        require(family is None, "Choose a MadGraph LHE.")
        return csv_sample(name, raw)
    except (
        IndexError,
        KeyError,
        ET.ParseError,
        EOFError,
        zlib.error,
        gzip.BadGzipFile,
        ArithmeticError,
        TypeError,
    ) as exc:
        raise ValueError(
            "Malformed event or scale metadata. Check the original input."
        ) from exc


def validate_id(key):
    require(
        bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key)) and key != "nominal",
        f"Invalid weight ID {key[:64]}.",
    )


def csv_sample(name, raw, factory=Sample):
    cols, rows = header(raw)
    central = [k for k in cols if k in MODES]
    require(
        len(cols) <= 64 and "event" in cols and len(central) == 1,
        "Use event, numeric observables, nominal or nominal_pb or nominal_pb_average, then w:ID:muR:muF.",
    )
    mode = MODES[central[0]]
    fields = {}
    ids = {CENTRAL: "nominal"}
    columns = {CENTRAL: central[0]}
    for col in cols:
        if col in ("event", central[0]):
            continue
        if col.startswith("w:"):
            tags = col.split(":")
            require(len(tags) == 4, "Use w:ID:muR:muF for absolute weights.")
            k = number(tags[2]), number(tags[3])
            validate_id(tags[1])
            require(
                k in GRID and k not in ids, "Unknown or repeated scale coordinates."
            )
            ids[k] = tags[1]
            columns[k] = col
        else:
            require(
                col.isprintable() and col == col.strip() and col[0] not in "=+-@",
                "Invalid observable name.",
            )
            fields[col] = []
    keys = []
    data = {k: [] for k in cols if k != "event"}
    for i, row in enumerate(rows, 1):
        record = dict(zip(cols, row))
        key = record["event"]
        require(
            key and len(key) <= 256 and key.strip() == key and key.isprintable(),
            f"Record {i} needs a unique ID.",
        )
        keys.append(key)
        for col, arr in data.items():
            try:
                arr.append(number(record[col]))
            except ValueError as e:
                raise ValueError(
                    f"Record {i} · {col} · missing or invalid value."
                ) from e
    return factory(
        name,
        raw,
        "csv",
        keys,
        {k: np.array(data[k]) for k in fields},
        {k: np.array(data[col]) for k, col in columns.items()},
        ids,
        mode,
        {"weights": "absolute", "group": "CSV scale family"},
    )


def coordinates(head):
    require(
        head.count("<initrwgt>") == 1 and head.count("</initrwgt>") == 1,
        "Missing initrwgt. Supply a MadGraph LHE with scale weights.",
    )
    init = ET.fromstring(
        head[head.index("<initrwgt>") : head.index("</initrwgt>") + len("</initrwgt>")]
    )
    groups = [
        g
        for g in init.findall("weightgroup")
        if "scale" in g.get("name", "").lower()
        and g.get("combine", "").lower() == "envelope"
    ]
    require(
        len(groups) == 1,
        "Expected one scale envelope group with MUR and MUF attributes.",
    )
    group = groups[0]
    all_ids = [item.attrib["id"] for item in init.iter("weight")]
    require(len(all_ids) == len(set(all_ids)), "Duplicate generator weight ID.")
    ids = {}
    pdf = set()
    for item in group.findall("weight"):
        a = item.attrib
        if a.get("DYN_SCALE", "-1") != "-1":
            continue
        require(
            {"MUR", "MUF", "PDF", "id"} <= a.keys(),
            "Incomplete MUR / MUF / PDF metadata.",
        )
        require(
            not set(a) - {"MUR", "MUF", "PDF", "id", "DYN_SCALE"},
            "Extra scale dimensions require an explicit CSV family.",
        )
        k = (number(a["MUR"]), number(a["MUF"]))
        if k not in GRID:
            continue
        pdf.add(a["PDF"])
        validate_id(a["id"])
        require(k not in ids, "Repeated scale point. Check PDF and scale definition.")
        ids[k] = a["id"]
    require(len(pdf) == 1, "Select one fixed PDF family.")
    return ids, next(iter(pdf)), group.get("name"), len(all_ids)


def kinematics(lines):
    out = []
    for row in lines:
        fields = row.split()
        require(len(fields) == 13, "Invalid particle record.")
        if int(fields[1]) == 1:
            out.append((int(fields[0]), *[number(v) for v in fields[6:10]]))
    require(out, "No final-state particles.")
    pt = [math.hypot(p[1], p[2]) for p in out]
    px, py, pz, E = [math.fsum(p[i] for p in out) for i in range(1, 5)]
    m2 = E * E - px * px - py * py - pz * pz
    require(m2 >= -1e-8 * E * E, "Invalid final-state four-momentum.")
    v = [math.sqrt(max(0.0, m2)), max(pt), math.fsum(pt)]
    if (
        len(out) == 2
        and min(pt) > 0
        and all(abs(p[0]) in (1, 2, 3, 4, 5, 21) for p in out)
    ):
        u, t = [math.asinh(p[3] / q) for p, q in zip(out, pt, strict=True)]
        v += [abs(u - t), max(abs(u), abs(t))]
    return v


def lhe(name, raw, family=coordinates, factory=Sample):
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            data = f.read(EXPANDED + 1)
        require(len(data) <= EXPANDED, "Expanded LHE limit is 96 MiB.")
    else:
        data = raw
    text = data.decode("utf-8-sig")
    require(
        "<!DOCTYPE" not in text and "<!ENTITY" not in text and "\x00" not in text,
        "Invalid LHE declaration.",
    )
    require(
        text.count("<LesHouchesEvents") == 1
        and text.count("</LesHouchesEvents>") == 1
        and text.rstrip().endswith("</LesHouchesEvents>")
        and text.count("</init>") == 1
        and "<eventgroup" not in text,
        "Use one complete, ungrouped MadGraph LHE.",
    )
    head, body = text.split("</init>")
    ids, pdf, group, nweights = family(head)
    init = head.split("<init>")[-1].strip().splitlines()
    beams = init[0].split()
    require(
        len(beams) == 10 and beams[6:8] == [pdf, pdf] and beams[-2:] == ["-4", "1"],
        "Expected one IDWTUP −4 process with both beam PDF IDs matching the scale family.",
    )
    norm = re.findall(
        r"^\s*(average|sum)\s*=\s*event_norm\b", head, re.MULTILINE | re.IGNORECASE
    )
    count = re.findall(r"Number of Events\s*:\s*(\d+)", head)
    require(
        len(norm) == len(count) == 1,
        "Need a declared event_norm and generated event count.",
    )
    mode = "average" if norm[0].lower() == "average" else "pb"
    require(
        body.count("<event>") == body.count("</event>") == int(count[0])
        and 0 < int(count[0]) <= MAX_ROWS,
        "Declared event count differs from complete LHE records.",
    )
    vals = {k: [] for k in set(ids) | {CENTRAL}}
    features = []
    used = {v: k for k, v in ids.items()}
    cursor = 0
    for i, m in enumerate(re.finditer(r"<event>(.*?)</event>", body, re.DOTALL), 1):
        require(not body[cursor : m.start()].strip(), "Unexpected data between events.")
        cursor = m.end()
        frame = m.group(1)
        lines = frame.strip().splitlines()
        first = lines[0].split()
        n = int(first[0])
        require(
            0 < n <= len(lines) - 1 and len(first) == 6,
            f"Event {i} has an invalid header.",
        )
        features.append(kinematics(lines[1 : n + 1]))
        central = number(first[2])
        vals[CENTRAL].append(central)
        require(
            frame.count("<rwgt>") == frame.count("</rwgt>") == 1,
            f"Event {i} requires one rwgt block.",
        )
        node = ET.fromstring(frame[frame.index("<rwgt>") : frame.index("</rwgt>") + 7])
        seen = set()
        for el in node:
            require(
                el.tag == "wgt" and not len(el),
                "Only explicit wgt entries are supported.",
            )
            key = el.get("id")
            require(
                key and key not in seen, f"Event {i} · repeated or missing weight ID."
            )
            seen.add(key)
            if key not in used:
                continue
            k = used[key]
            v = number(el.text or "")
            if k == CENTRAL:
                require(
                    math.isclose(v, central, rel_tol=1e-6),
                    f"Event {i} central scale differs from XWGTUP.",
                )
            else:
                vals[k].append(v)
        missing = set(used) - seen
        require(
            not missing,
            f"Event {i} · missing weight ID " + ", ".join(sorted(missing)) + ".",
        )
    require(
        len(features) == int(count[0])
        and body[cursor:].strip() == "</LesHouchesEvents>",
        "Incomplete event stream.",
    )
    dijet = all(len(v) == 5 for v in features)
    fields = {
        k: np.array(v)
        for k, v in zip(
            ("mass_GeV", "leading_pt_GeV", "HT_GeV", "delta_eta", "max_abs_eta"),
            zip(*features),
        )
    }
    if dijet:
        fields = {"max_abs_eta": fields["max_abs_eta"], **fields}
    central_check = ids.get(CENTRAL)
    ids[CENTRAL] = "XWGTUP"
    return factory(
        name,
        raw,
        "lhe",
        list(map(str, range(1, len(features) + 1))),
        fields,
        {k: np.array(v) for k, v in vals.items()},
        ids,
        mode,
        {
            "group": group,
            "pdf": pdf,
            "definitions": nweights,
            "dijet": dijet,
            "nominal_check_id": central_check,
            "init_pb": number(init[1].split()[0]),
            "event_norm": norm[0].lower(),
            "weights": "absolute",
        },
    )


def example(j):
    path = ROOT / ("JJ01.lhe.gz" if j == 0 else "Signed.csv")
    s = parse(path.name, path.read_bytes())
    cfg = s.default()
    if j == 1:
        from dataclasses import replace

        cfg = replace(cfg, low=70, high=120, bins=5)
    return s, cfg


def csv_export(s):
    points = [k for k in GRID[1:] if k in s.ids]
    base = next(k for k, v in MODES.items() if v == s.mode)
    names = [f"w:{s.ids[k]}:{k[0]:g}:{k[1]:g}" for k in points]
    return table(
        ["event", *s.fields, base, *names],
        zip(
            s.keys,
            *s.fields.values(),
            s.weights[CENTRAL],
            *[s.weights[k] for k in points],
            strict=True,
        ),
    )
