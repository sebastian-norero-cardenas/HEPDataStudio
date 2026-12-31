# SPDX-License-Identifier: GPL-3.0-only
"""Region templates, explicit event identity and the supported HistFactory subset."""

import csv
import io
import json
import re
from copy import deepcopy

import numpy as np

from .project import require

ROLES = ("SR", "CR", "VR")
KINDS = ("normfactor", "normsys", "histosys", "staterror", "shapesys")
DEMOS = (
    "Two signals · three backgrounds",
    "Asimov · μ = 1.35",
    "No template errors",
    "Independent rates",
    "Validation drift",
    "Weighted events",
    "Minimal model",
    "Resonances · 18,200 MC",
)
HEADER = ["source", "event_id", "region", "role", "process", "kind", "bin", "weight"]


def identifier(x):
    require(
        isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,60}", x),
        "Use 1–61 letters, digits, underscores, dots or signs for identifiers.",
    )
    return x


def exact(obj, keys):
    require(
        isinstance(obj, dict) and set(obj) == set(keys.split()),
        "Unexpected or missing fields. Expected " + keys,
    )


def number(x, lo=0.0, hi=1.0e9):
    require(
        type(x) in (float, int) and lo <= x <= hi,
        f"Expected a number in [{lo:g}, {hi:g}].",
    )
    return x


def vector(a, n):
    require(isinstance(a, list) and len(a) == n, f"Expected {n} bin values.")
    for x in a:
        number(x)


def unique(items):
    require(
        isinstance(items, list)
        and all(isinstance(x, dict) and "name" in x for x in items),
        "Expected named objects.",
    )
    n = [identifier(x["name"]) for x in items]
    require(
        len(set(n)) == len(n),
        "Duplicate name within a region, sample or parameter list.",
    )
    return set(n)


def parse(raw):
    def obj(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate JSON key.")
        return dict(pairs)

    require(len(raw) <= 4 * 1024**2, "JSON exceeds 4 MiB.")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=obj)
    except RecursionError as ex:
        raise ValueError("JSON nesting too deep.") from ex


def validate(book):
    exact(book, "poi measurement regions parameters")
    poi = identifier(book["poi"])
    identifier(book["measurement"])
    reg = book["regions"]
    unique(reg)
    require(1 <= len(reg) <= 16, "Use 1–16 regions.")
    kinds, mc = {}, {}
    nbin = 0
    active = set()
    for r in reg:
        exact(r, "name role observed samples")
        require(r["role"] in ROLES, "Select SR, CR or VR.")
        y = r["observed"]
        require(
            isinstance(y, list) and 1 <= len(y) <= 120, "Use 1–120 bins per region."
        )
        n = len(y)
        nbin += n
        vector(y, n)
        unique(r["samples"])
        require(1 <= len(r["samples"]) <= 24, "Use 1–24 processes per region.")
        nominal = np.zeros(n)
        for s in r["samples"]:
            exact(s, "name data modifiers")
            vector(s["data"], n)
            nominal += s["data"]
            names = unique(s["modifiers"])
            require(len(names) <= 24, "Too many modifiers in one sample.")
            if r["role"] != "VR":
                active.update(names)
            has_errors = False
            for m in s["modifiers"]:
                exact(m, "name type data")
                k, t, v = m["name"], m["type"], m["data"]
                require(
                    t in KINDS and kinds.setdefault(k, t) == t,
                    "Unsupported modifier or conflicting types for " + k,
                )
                if t == "normfactor":
                    require(v is None, "normfactor data must be null.")
                elif t == "normsys":
                    exact(v, "lo hi")
                    for f in v.values():
                        number(f, 0.01, 10.0)
                elif t == "histosys":
                    exact(v, "lo_data hi_data")
                    for f in v.values():
                        vector(f, n)
                else:
                    vector(v, n)
                    require(
                        not has_errors, "Use a single statistical modifier per process."
                    )
                    has_errors = True
                    require(
                        all(x or not a for x, a in zip(s["data"], v)),
                        "Nonzero MC uncertainty on a zero bin.",
                    )
                    require(
                        k not in mc or (t == "staterror" and mc[k][0] == r["name"]),
                        "Use a unique shapesys name or share staterror only inside one region.",
                    )
                    mc[k] = (r["name"], n)
        require(
            np.all(nominal > 0), "Empty prediction. Merge empty bins before fitting."
        )
    require(
        nbin <= 360 and len(kinds) - len(mc) + sum(n for _, n in mc.values()) <= 180,
        "Limit of 360 bins and 180 parameter coordinates.",
    )
    require(
        any(r["role"] == "SR" for r in reg)
        and poi in active
        and kinds[poi] == "normfactor",
        "Include an SR and a fitted normfactor for the signal strength.",
    )
    require(
        any(
            r["role"] == "SR"
            and any(
                sum(s["data"]) > 0 and any(m["name"] == poi for m in s["modifiers"])
                for s in r["samples"]
            )
            for r in reg
        ),
        "An SR must contain nonzero signal.",
    )
    for k, t in kinds.items():
        require(
            t != "normfactor" or k in active,
            "A free scale cannot occur only in validation.",
        )
    unique(book["parameters"])
    for p in book["parameters"]:
        k = p["name"]
        require(
            set(p) <= {"name", "inits", "bounds", "fixed"}
            and kinds.get(k) == "normfactor",
            "Only normfactor bounds, fixed flags and initial values can be customized.",
        )
        bounds = p.get("bounds", [[0.0, 10.0]])
        ini = p.get("inits", [1.0])
        require(
            isinstance(bounds, list) and len(bounds) == 1, "Expected one scale range."
        )
        vector(bounds[0], 2)
        vector(ini, 1)
        a, b = bounds[0]
        require(
            a < b <= 1.0e4
            and a <= ini[0] <= b
            and type(p.get("fixed", False)) is bool
            and not (k == poi and p.get("fixed")),
            "Invalid scale range, starting value or fixed POI.",
        )
    return kinds


def specification(book):
    validate(book)
    selected = [r for r in book["regions"] if r["role"] != "VR"]
    return deepcopy(
        {
            "version": "1.0.0",
            "channels": [
                {"name": r["name"], "samples": r["samples"]} for r in selected
            ],
            "observations": [
                {"name": r["name"], "data": r["observed"]} for r in selected
            ],
            "measurements": [
                {
                    "name": book["measurement"],
                    "config": {"poi": book["poi"], "parameters": book["parameters"]},
                }
            ],
        }
    )


def from_json(raw):
    h = parse(raw)
    exact(h, "channels observations measurements version")
    require(
        h["version"] == "1.0.0"
        and isinstance(h["measurements"], list)
        and len(h["measurements"]) == 1,
        "Use one measurement and HistFactory schema 1.0.0.",
    )
    require(
        unique(h["channels"]) == unique(h["observations"]),
        "Channel and observation names differ.",
    )
    m = h["measurements"][0]
    exact(m, "name config")
    exact(m["config"], "poi parameters")
    obs = {}
    for o in h["observations"]:
        exact(o, "name data")
        obs[o["name"]] = o["data"]
    book = {"measurement": m["name"], **m["config"], "regions": []}
    for ch in h["channels"]:
        exact(ch, "name samples")
        k = ch["name"]
        role = "CR" if k.upper().startswith("CR") else "SR"
        book["regions"].append(dict(**ch, role=role, observed=obs[k]))
    # Every channel in a bare file participates. Never discard a channel named VR.
    if not any(
        r["role"] == "SR"
        and any(
            isinstance(s, dict)
            and isinstance(s.get("modifiers"), list)
            and any(
                isinstance(a, dict) and a.get("name") == book["poi"]
                for a in s["modifiers"]
            )
            for s in (r["samples"] if isinstance(r["samples"], list) else [])
        )
        for r in book["regions"]
    ):
        for r in book["regions"]:
            r["role"] = "SR"
    # Workspace.build writes explicit defaults even for constrained parameters.
    # Model the template-defined constraints first, before applying any overrides.
    declared = book["parameters"]
    unique(declared)
    book["parameters"] = []
    kinds = validate(book)
    constrained = []
    for entry in declared:
        key = entry["name"]
        require(key in kinds, "Unknown parameter " + key)
        if kinds[key] == "normfactor":
            book["parameters"].append(entry)
        else:
            constrained.append(entry)
    validate(book)
    if constrained:
        check_defaults(h, book, constrained)
    return book


def check_defaults(document, book, constrained):
    """Accept only redundant declarations of pyhf's own nuisance defaults."""
    import pyhf

    try:
        pyhf.Workspace(document)  # Validate original types before numeric comparisons.
        config = pyhf.Workspace(specification(book)).model().config
    except (pyhf.exceptions.InvalidSpecification, pyhf.exceptions.InvalidModel) as ex:
        raise ValueError("Invalid HistFactory parameter declaration.") from ex
    for entry in constrained:
        key = entry["name"]
        param = config.param_set(key)
        initial = param.suggested_init
        bounds = [list(pair) for pair in param.suggested_bounds]
        require(
            set(entry) <= {"name", "inits", "bounds", "fixed"}
            and entry.get("inits", initial) == initial
            and entry.get("bounds", bounds) == bounds
            and (
                "fixed" not in entry
                or [entry["fixed"]] * len(initial) == param.suggested_fixed
            ),
            "Custom nuisance settings are outside the supported subset for " + key,
        )


def mod(name, t, data=None):
    return {"name": name, "type": t, "data": data}


def process(name, data, mods):
    return {"name": name, "data": list(map(float, data)), "modifiers": mods}


def project(regions):
    return {
        "poi": "mu",
        "measurement": "Measurement",
        "regions": regions,
        "parameters": [],
    }


def ingest(raw):
    require(0 < len(raw) <= 32 * 1024**2, "Event table must be at most 32 MiB.")
    seen, parts, names = {}, {}, {}
    stream = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(
        next(stream, None) == HEADER,
        "Use source,event_id,region,role,process,kind,bin,weight.",
    )
    for line, row in enumerate(stream, 2):
        require(
            len(row) == 8 and line <= 250001,
            "Expected eight columns and at most 250,000 events.",
        )
        source, eid, reg, role, proc, kind, i, w = row
        identifier(source)
        identifier(reg)
        identifier(proc)
        require(
            eid.strip() == eid and 0 < len(eid) <= 100 and eid.isprintable(),
            "Invalid event ID.",
        )
        key = source, eid
        if key in seen:
            a, n = seen[key]
            raise ValueError(
                f"Overlap or duplicate {source}/{eid} in {a} and {reg} at lines {n} and {line}."
            )
        seen[key] = reg, line
        i, w = int(i), float(w)
        require(
            1 <= i <= 120
            and 0 < w <= 1.0e7
            and role in ROLES
            and kind in ("signal", "background", "data")
            and (kind != "data" or w == 1),
            "Check role, kind, positive weight, unit data weight and 1-based bin.",
        )
        require(names.setdefault(proc, kind) == kind, "A process changes kind.")
        data = parts.setdefault(reg, {"role": role, "values": {}, "n": 0})
        require(
            data["role"] == role and len(parts) <= 16 and len(names) <= 128,
            "Conflicting roles or too many regions/processes.",
        )
        data["n"] = max(data["n"], i)
        a = data["values"].setdefault(proc, np.zeros((2, 120)))
        a[:, i - 1] += [w, w * w]
    regions = []
    for k, d in parts.items():
        n = d["n"]
        y = np.zeros(n)
        samples = []
        require(
            any(names[x] == "data" for x in d["values"]),
            "Each region needs observations.",
        )
        for proc, a in d["values"].items():
            if names[proc] == "data":
                y += a[0, :n]
                continue
            mods = [mod("mu", "normfactor")] if names[proc] == "signal" else []
            mods.append(
                mod(f"mc_{len(regions) + 1}", "staterror", np.sqrt(a[1, :n]).tolist())
            )
            samples.append(process(proc, a[0, :n], mods))
        regions.append(
            {"name": k, "role": d["role"], "observed": y.tolist(), "samples": samples}
        )
    book = project(regions)
    validate(book)
    return book, len(seen)


def identity(book):
    return {
        r["name"]: (r["observed"], {s["name"]: s["data"] for s in r["samples"]})
        for r in book["regions"]
    }


def events():
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    for j, role in enumerate(ROLES):
        for i in range(1, 6):
            b = (40 + 6 * i) * (1, 3, 2)[j]
            s = [1, 5, 14, 6, 1][i - 1] * (1.0, 0.15, 0.06)[j]
            for proc, kind, n, weight in [
                ("Data", "data", round(b + 1.4 * s), 1.0),
                ("X", "signal", 20, s / 20),
                ("DY", "background", 180, 0.8 * b / 180),
                ("Top", "background", 90, 0.2 * b / 90),
            ]:
                for t in range(n):
                    w.writerow(
                        [proc, f"{j}-{i}-{t}", role, role, proc, kind, i, weight]
                    )
    return buf.getvalue().encode()


def example(j=0):
    require(type(j) is int and 0 <= j < len(DEMOS), "Unknown example.")
    if j == 7:
        return resonances()
    if j == 5:
        raw = events()
        return ingest(raw)[0], raw
    if j == 6:
        return project(
            [
                {
                    "name": "SR",
                    "role": "SR",
                    "observed": [52, 66, 34],
                    "samples": [
                        process("Signal", [3, 12, 4], [mod("mu", "normfactor")]),
                        process(
                            "Background",
                            [48, 50, 30],
                            [mod("template", "shapesys", [3.0, 4.0, 2.0])],
                        ),
                    ],
                }
            ]
        ), None
    regions = []
    for i, role in enumerate(ROLES):
        a = np.array([120, 106, 97, 84, 68, 61, 55, 43.0]) * (1, 3.5, 1.7)[i]
        b = np.array([8, 13, 19, 24, 31, 33, 36, 39.0]) * (1, 0.65, 1.15)[i]
        q = np.array([13, 11, 8, 7, 5, 5, 4, 4.0]) * (1, 1.3, 1.1)[i]
        s = np.array([0.5, 3, 15, 40, 28, 9, 1, 0.5]) * (1, 0.08, 0.035)[i]
        t = np.array([1, 1, 2, 4, 9, 11, 7, 2.0]) * (1, 0.1, 0.12)[i]
        mu = 1.35
        mean = mu * (s + t) + 1.08 * a + b + q
        if j == 4 and i == 2:
            mean += 0.28 * a
        data = mean if j == 1 else np.random.default_rng([46112, i]).poisson(mean)
        samples = []
        for name, x in zip(("X", "Y", "DY", "Top", "Other"), (s, t, a, b, q)):
            mods = []
            if name in ("X", "Y"):
                mods.append(mod("mu", "normfactor"))
            if name == "DY":
                mods.append(mod("beta", "normfactor"))
                tilt = np.linspace(-0.06, 0.06, len(a))
                mods.append(
                    mod(
                        "tilt",
                        "histosys",
                        {
                            "lo_data": np.round(a * (1 - tilt), 7).tolist(),
                            "hi_data": np.round(a * (1 + tilt), 7).tolist(),
                        },
                    )
                )
            else:
                mods.append(
                    mod(
                        "lumi" if j != 3 else "rate_" + name,
                        "normsys",
                        {"lo": 0.97, "hi": 1.032},
                    )
                )
            if name == "Top":
                mods.append(mod("topRate", "normsys", {"lo": 0.88, "hi": 1.14}))
            if j != 2:
                mods.append(mod("mc_" + role, "staterror", np.sqrt(x / 18.0).tolist()))
            samples.append(process(name, x, mods))
        regions.append(
            {"name": role, "role": role, "observed": data.tolist(), "samples": samples}
        )
    return project(regions), None


def resonances():
    """Partition the existing Resonances teaching events with disjoint pT intervals."""
    from .data import EXAMPLES

    stream = io.StringIO()
    out = csv.writer(stream, lineterminator="\n")
    out.writerow(HEADER)
    rates = np.zeros((3, 10))
    for name, pb in (
        ("X125", 0.009),
        ("X155", 0.007),
        ("Continuum", 0.32),
        ("Top", 0.165),
        ("Other", 0.055),
    ):
        with (EXAMPLES / "signals" / (name + ".csv")).open() as f:
            rows = list(csv.DictReader(f))
        norm = 10000.0 * pb / sum(float(r["nominal"]) for r in rows)
        sig = name.startswith("X")
        for r in rows:
            m, pt = float(r["mass_GeV"]), float(r["pt_GeV"])
            i = 0 if pt >= 60 else 1 if pt < 35 else 2
            b = max(0, min(9, int((m - 70) // 12)))
            w = norm * float(r["nominal"])
            rates[i, b] += w * (1.35 if sig else 1.0)
            out.writerow(
                [
                    name,
                    r["event"],
                    ROLES[i],
                    ROLES[i],
                    name,
                    "signal" if sig else "background",
                    b + 1,
                    w,
                ]
            )
    for i, y in enumerate(np.random.default_rng(46125).poisson(rates)):
        for b, n in enumerate(y):
            for t in range(n):
                out.writerow(
                    [
                        "Data",
                        f"{i}-{b}-{t}",
                        ROLES[i],
                        ROLES[i],
                        "Data",
                        "data",
                        b + 1,
                        1,
                    ]
                )
    raw = stream.getvalue().encode()
    return ingest(raw)[0], raw
