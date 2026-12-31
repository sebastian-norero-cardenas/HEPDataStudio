# SPDX-License-Identifier: GPL-3.0-only
"""Physical overlays and print snapshots. Pure data, no Qt or rendering state."""

import csv
import hashlib
import itertools
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from .figure_spec import number, text_ok
from .project import require

MODES = ("Joint", "X profile", "Y profile")
FILLS = ("Confidence", "Likelihood", "Lines only")
KINDS = (
    "Curve",
    "Band",
    "Excluded above",
    "Excluded below",
    "Allowed",
    "Excluded",
    "Histogram",
)
STYLES = ("Solid", "Dashed", "Dotted", "Dash-dot")
PRESETS = ("HEP paper", "Seminar", "Monochrome", "Wide journal")
LEVELS = (68, 95, 99)
SIDES = ("Right", "Bottom", "Hidden")


def digest(obj):
    data = json.dumps(
        obj, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()
    return hashlib.sha256(data).hexdigest()


def ink(t):
    return isinstance(t, str) and bool(re.fullmatch("#[a-fA-F0-9]{6}", t))


def finite(a):
    return all(number(z) and abs(z) < 1.0e280 for z in a)


def increasing(a):
    return finite(a) and all(i < j for i, j in itertools.pairwise(a))


def details(m):
    # The fit definition and selection travel with the snapshot, even for external overlays.
    return {
        k: m[k]
        for k in (
            "source",
            "fit",
            "plan",
            "model_parameters",
            "values",
            "pivot",
            "fitted_events",
            "bins",
            "deviance_with_auxiliary",
            "intervals",
        )
    }


@dataclass(frozen=True)
class Frame:
    metadata: str
    x: tuple
    y: tuple
    qx: tuple
    qy: tuple
    q: tuple
    seal: str

    @property
    def meta(self):
        return json.loads(self.metadata)

    @property
    def names(self):
        p = self.meta["plan"]
        return p["x"], p["y"]

    @property
    def identity(self):
        m = self.meta
        fit = m["fit"]
        return (
            self.names,
            fit["x"],
            fit["model"],
            m["pivot"] if "B" in self.names or "A" in self.names else None,
        )

    @property
    def best(self):
        m = self.meta
        return tuple(m["values"][m["model_parameters"].index(t)] for t in self.names)

    def check(self):
        m = self.meta
        p = m["plan"]
        n = p["grid"]
        require(
            type(n) is int
            and n in (15, 21, 31, 41, 61)
            and len(self.q) == n * n
            and all(len(t) == n for t in (self.x, self.y, self.qx, self.qy)),
            "Incomplete profile grid.",
        )
        require(
            self.names[0] != self.names[1]
            and increasing(self.x)
            and increasing(self.y),
            "Invalid profile axes.",
        )
        require(
            all(finite(t) and min(t) >= 0 for t in (self.qx, self.qy, self.q))
            and finite(self.best),
            "Invalid likelihood statistic.",
        )
        q = np.array(self.q).reshape(n, n)
        i, j = self.x.index(self.best[0]), self.y.index(self.best[1])
        require(
            max(self.qx[i], self.qy[j], q[j, i]) < 1.0e-5
            and np.all(q + 1.1e-5 >= self.qx)
            and np.all(q.T + 1.1e-5 >= self.qy),
            "Grid and profiles disagree at the optimum or elsewhere.",
        )
        from .profile import LEVEL1

        limits = m["intervals"]
        require(len(limits) == 6, "Six profile intervals are required.")
        for r, (key, level, lo, left, hi, right, threshold) in enumerate(limits):
            axis = (self.x, self.y)[r // 3]
            best = self.best[r // 3]
            require(
                key == self.names[r // 3]
                and level == LEVELS[r % 3] / 100
                and threshold == LEVEL1[r % 3]
                and axis[0] <= lo <= best <= hi <= axis[-1],
                "Profile endpoint outside its axis or inconsistent level.",
            )
            for value, status, end in [(lo, left, axis[0]), (hi, right, axis[-1])]:
                require(
                    status == "crossing"
                    or (status in ("bound", "scan limit") and value == end),
                    "Invalid endpoint status.",
                )
        require(
            self.seal
            == digest([self.metadata, self.x, self.y, self.qx, self.qy, self.q]),
            "The profile snapshot has changed.",
        )
        return self

    def profile_line(self, which):
        p, q = (self.y, self.qy) if which else (self.x, self.qx)
        points = dict(zip(p, q, strict=True))
        for key, _, lo, left, hi, right, threshold in self.meta["intervals"]:
            if key != self.names[which]:
                continue
            if left == "crossing":
                points[lo] = threshold
            if right == "crossing":
                points[hi] = threshold
        return tuple(zip(*sorted(points.items()), strict=True))

    @classmethod
    def make(cls, m, *a):
        t = json.dumps(details(m), ensure_ascii=False, allow_nan=False, sort_keys=True)
        arrays = [tuple(map(float, col)) for col in a]
        return cls(t, *arrays, digest([t, *arrays])).check()

    @classmethod
    def decode(cls, d):
        return cls(
            **{
                k: tuple(v) if k in ("x", "y", "q", "qx", "qy") else v
                for k, v in d.items()
            }
        ).check()


def capture(s, r):
    from .profile_io import limits, meta

    a, b = r.scans
    return Frame.make(
        dict(meta(s, r), intervals=[row[:7] for row in limits(r)]),
        a.values,
        b.values,
        a.q,
        b.q,
        r.grid.ravel(),
    )


def read_frame(path):
    """Read a native exported likelihood bundle. Never infer q from count contours."""
    from .profile import LEVEL1, LEVEL2

    path = Path(path)
    require(
        path.name == "inference.json" and path.stat().st_size < 4 * 1024**2,
        "Choose inference.json from an Inference export.",
    )
    m = json.loads(path.read_bytes())
    require(
        m["format"] == "hds.inference/1"
        and tuple(m["one_dimension"]) == LEVEL1
        and tuple(m["two_dimensions"]) == LEVEL2,
        "Unsupported likelihood definition.",
    )

    def read(name):
        p = path.with_name(name + ".csv")
        require(p.stat().st_size <= 8 * 1024**2, "Profile table too large.")
        with p.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    m["intervals"] = [
        [
            row["parameter"],
            float(row["level"]),
            float(row["lower"]),
            row["lower_status"],
            float(row["upper"]),
            row["upper_status"],
            float(row["threshold"]),
        ]
        for row in read("intervals")
    ]
    a, b, g = read("profile_x"), read("profile_y"), read("joint")
    x, y = ([float(t["position"]) for t in v] for v in (a, b))
    require(
        len(x) == len(y) == m["plan"]["grid"]
        and len(g) == len(x) * len(y)
        and all(
            float(t["x"]) == x[i % len(x)] and float(t["y"]) == y[i // len(x)]
            for i, t in enumerate(g)
        ),
        "Joint coordinates are inconsistent.",
    )
    return Frame.make(m, x, y, *([float(t["q"]) for t in v] for v in (a, b, g)))


@dataclass(frozen=True)
class Comparison:
    frame: Frame
    label: str
    color: str = "#7851C7"
    style: str = "Dashed"


@dataclass(frozen=True)
class Overlay:
    kind: str
    label: str
    color: str
    x: tuple
    y: tuple
    upper: tuple = ()
    style: str = "Solid"
    alpha: float = 0.16
    source: str = "Manual"
    checksum: str = ""
    columns: tuple = ()

    def check(self, c, math):
        text_ok(self.label, math)
        require(
            self.kind in KINDS
            and self.style in STYLES
            and ink(self.color)
            and number(self.alpha)
            and 0.01 <= self.alpha <= 1,
            "Check layer style and opacity.",
        )
        n = len(self.x)
        require(
            2 <= n <= 30000
            and finite(self.x)
            and finite(self.y)
            and finite(self.upper),
            "Use finite coordinates.",
        )
        require(
            isinstance(self.source, str)
            and len(self.source) <= 250
            and (not self.checksum or re.fullmatch("[a-f0-9]{64}", self.checksum)),
            "Invalid source.",
        )
        require(
            self.y
            and (not c.logx or min(self.x) > 0)
            and (not c.logy or min(self.y) > 0),
            "This layer needs positive coordinates on a log axis.",
        )
        require(
            len(self.y) == n - (self.kind == "Histogram"),
            "Mismatched coordinate lengths.",
        )
        if self.kind == "Band":
            require(
                len(self.upper) == n
                and all(j >= i for i, j in zip(self.y, self.upper, strict=True)),
                "Each upper edge must be at or above its lower edge.",
            )
        else:
            require(not self.upper, "Unexpected third coordinate.")
        if self.kind in ("Allowed", "Excluded"):
            require(
                len(set(zip(self.x, self.y, strict=True))) >= 3,
                "A polygon needs three different vertices.",
            )
        elif self.kind != "Curve":
            require(increasing(self.x), "X values must increase strictly.")
        if self.kind == "Histogram":
            require(
                c.page == 3 and tuple(c.layers[0].edges) == self.x,
                "Use the same bin edges as the active histogram.",
            )
            require(min(self.y) >= 0, "Histogram heights must be non-negative.")


@dataclass(frozen=True)
class Note:
    text: str
    x: float
    y: float
    color: str = "#223552"
    size: int = 10
    anchor: str = "Left"
    boxed: bool = False
    owner: str = ""


@dataclass(frozen=True)
class Scale:
    norm: str = "Linear"
    low: float | None = None
    high: float | None = None
    side: str = "Right"
    reverse: bool = False
    ticks: int = 5


@dataclass(frozen=True)
class Art:
    layers: tuple[Overlay, ...] = ()
    notes: tuple[Note, ...] = ()
    maps: tuple[Comparison, ...] = ()
    mode: str = "Joint"
    fill: str = "Confidence"
    levels: tuple = LEVELS
    scale: Scale = Scale()
    window: tuple = ()

    def check(self, c, d):
        require(
            len(self.layers) <= 16 and len(self.notes) <= 16 and len(self.maps) <= 3,
            "Maximum 16 layers, 16 annotations and four profiles.",
        )
        require(
            self.mode in MODES
            and self.fill in FILLS
            and self.levels
            and tuple(z for z in LEVELS if z in self.levels) == self.levels,
            "Select one or more confidence levels.",
        )
        if c.page == 12:
            c.frame.check()
            for a in self.maps:
                require(
                    a.frame.check().identity == c.frame.identity,
                    "Use the same model, observable and parameter order.",
                )
                text_ok(a.label, d.paper.math)
                require(ink(a.color) and a.style in STYLES, "Invalid comparison style.")
            require(
                len({m.seal for m in [c.frame, *[t.frame for t in self.maps]]})
                == len(self.maps) + 1,
                "This result is already on the page.",
            )
        else:
            require(
                not self.maps and self.mode == "Joint",
                "Profiles need an Inference figure.",
            )
        if self.window:
            require(
                len(self.window) == 4
                and increasing(self.window[:2])
                and increasing(self.window[2:])
                and (not c.logx or self.window[0] > 0)
                and (not c.logy or self.window[2] > 0),
                "Choose increasing, finite axis limits in physical units.",
            )
        for layer in self.layers:
            layer.check(c, d.paper.math)
        for a in self.notes:
            require(
                a.owner == "" or any(m.frame.seal == a.owner for m in self.maps),
                "Label refers to a missing fit.",
            )
            text_ok(a.text, d.paper.math)
            require(
                a.text.strip()
                and ink(a.color)
                and a.anchor in ("Left", "Center", "Right")
                and type(a.boxed) is bool
                and type(a.size) is int
                and 6 <= a.size <= 24
                and all(number(k) and 0 <= k <= 1 for k in (a.x, a.y)),
                "Use a label, 6–24 pt and axes positions from 0 to 1.",
            )
        s = self.scale
        require(
            s.norm in ("Linear", "Log")
            and s.side in SIDES
            and type(s.reverse) is bool
            and type(s.ticks) is int
            and 3 <= s.ticks <= 9,
            "Choose a valid colour scale.",
        )
        require(
            (s.low is None and s.high is None)
            or (
                number(s.low)
                and number(s.high)
                and s.high > s.low
                and (s.norm != "Log" or s.low > 0)
            ),
            "Set both colour limits in increasing order or clear both.",
        )
        if c.page == 12 and self.mode == "Joint" and self.fill == "Likelihood":
            require(
                s.norm == "Linear", "The best fit has q = 0. Use a linear colour scale."
            )
        return self


def unpack(obj):
    d = dict(obj)
    d["notes"] = tuple(Note(**a) for a in d["notes"])
    d["layers"] = tuple(
        Overlay(
            **{
                k: tuple(v) if k in ("x", "y", "upper", "columns") else v
                for k, v in a.items()
            }
        )
        for a in d["layers"]
    )
    d["maps"] = tuple(
        Comparison(**{**a, "frame": Frame.decode(a["frame"])}) for a in d["maps"]
    )
    d["scale"] = Scale(**d["scale"])
    d["levels"] = tuple(d["levels"])
    d["window"] = tuple(d["window"])
    return Art(**d)


def csv_input(path):
    path = Path(path)
    require(path.stat().st_size <= 8 * 1024**2, "CSV exceeds 8 MiB.")
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    require(text.strip(), "Choose a CSV containing coordinates.")
    sep = max((",", ";", "\t"), key=lambda s: text.splitlines()[0].count(s))
    source = csv.reader(text.splitlines(), delimiter=sep)
    keys = [k.strip() for k in next(source)]
    require(
        len(set(keys)) == len(keys) and 2 <= len(keys) and all(keys),
        "Use distinct CSV headers.",
    )
    records = []
    for i, rec in enumerate(source, 2):
        if not rec:
            continue
        require(
            len(rec) == len(keys) and i <= 30001,
            "Malformed CSV or more than 30,000 rows.",
        )
        records.append(rec)
    return keys, records, path.name, hashlib.sha256(raw).hexdigest()


def from_csv(dataset, kind, columns, name, color, style, alpha):
    from .data import number as parse

    keys, rows, source, sha = dataset
    require(
        len(set(columns)) == len(columns)
        and len(columns) == 2 + int(kind in ("Histogram", "Band")),
        "Choose distinct coordinate columns.",
    )

    def field(key):
        i = keys.index(key)
        return tuple(parse(row[i]) for row in rows)

    x, y = map(field, columns[:2])
    z = field(columns[2]) if len(columns) > 2 else ()
    if kind == "Histogram":
        require(
            z and y[:-1] == x[1:],
            "Bins must be contiguous. Choose low, high and height.",
        )
        x, y, z = (*x, y[-1]), z, ()
    return Overlay(
        kind, name, color, x, y, z, style, alpha, source, sha, tuple(columns)
    )


def chart(s):
    from .studio_data import Chart, Layer

    f = s.plate.check()
    require(
        f.meta["source"]["sha256"] == s.src.digest
        and f.meta["source"]["cuts"] == [asdict(a) for a in s.cuts]
        and digest(f.meta["fit"]) == digest(asdict(s.fit))
        and asdict(s.profile) == f.meta["plan"],
        "Re-run Inference for the current study.",
    )
    x, y = f.names
    unit = " [GeV]" if s.fit.x.endswith("_GeV") else ""

    def physical(k):
        return k + unit if k in ("Γ", "μ", "γ", "σ") else k

    return Chart(
        12,
        s,
        "Profile likelihood",
        physical(x),
        physical(y),
        [Layer("Spectrum", np.array(f.x), np.array(f.y), np.empty(0, int))],
        frame=f,
    )


def style(c, d):
    from .studio_spec import Paint

    return replace(
        d,
        layers=(Paint("Spectrum", "#007f81", "Star", 8, 0.95, "Solid", 1.65),),
        colorlabel="−2 Δln L",
        paper=replace(d.paper, math=True),
        cmap="Blues",
        art=Art(
            scale=Scale(low=0.0, high=12.0, reverse=True),
            notes=(Note("[[levels]]   ·   Joint", 0.035, 0.065, size=8, boxed=True),),
        ),
    )


def project_view(c, d, mode):
    if mode == d.art.mode:
        return d

    x, y = (
        (c.xlabel, c.ylabel)
        if mode == "Joint"
        else (c.xlabel if mode == "X profile" else c.ylabel, "−2 Δln L")
    )
    return replace(
        d,
        xlabel=x,
        ylabel=y,
        guides=(),
        art=replace(d.art, mode=mode, window=(), layers=(), notes=()),
    )


def preset(d, name):
    from .studio_spec import repaint

    w, h, n, font, pal, grid = {
        "HEP paper": (178, 116, 9, "STIX", "Meridian", False),
        "Wide journal": (205, 111, 9, "Serif", "Atlantic", True),
        "Seminar": (240, 135, 12, "Sans", "Okabe–Ito", True),
        "Monochrome": (170, 112, 9, "Serif", "Graphite", False),
    }[name]
    result = replace(
        repaint(d, pal),
        paper=replace(d.paper, width=w, height=h, size=n, font=font),
        grid=grid,
        anchor=None,
    )
    if name == "Monochrome":
        art = replace(
            d.art,
            maps=tuple(replace(o, color="#515659") for o in d.art.maps),
            layers=tuple(replace(o, color="#474c52") for o in d.art.layers),
            notes=tuple(replace(t, color="#30353c") for t in d.art.notes),
        )
        result = replace(result, art=art, cmap="Greys", tone="#282d31")
    return result


def origin(c):
    from .stat_io import definition, fit

    s = c.source
    require(s.plate == c.frame, "Reopen this profile before saving.")
    return {
        "format": "hds.profileplot/1",
        "study": definition(s, fit(s, s.fit)),
        "frame": asdict(c.frame),
    }


def reopen(z, src):
    from .profile import Plan
    from .stat_io import reopen as read

    (s,), _ = read(z, src["study"])
    s.plate = Frame.decode(src["frame"])
    s.profile = Plan(**s.plate.meta["plan"]).check(s.fit)
    require(
        set(src) == {"format", "study", "frame"}
        and src["format"] == "hds.profileplot/1"
    )
    s.page = 1
    return [s], None


def annotation(text, art):
    return text.replace("[[levels]]", ", ".join(f"{p}%" for p in art.levels))


def tables(c, d, dest, info):
    from .profile import LEVEL1, LEVEL2

    def write(name, cols, data):
        with (dest / name).open("w", encoding="utf8", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(data)

    if c.page == 12:
        info["unit"] = (
            "Stored profile-likelihood samples, no fits performed while drawing."
        )
        info["confidence"] = {
            "nominal_percent": LEVELS,
            "1D": LEVEL1,
            "2D": LEVEL2,
            "active": d.art.levels,
            "mode": d.art.mode,
            "source": "Observed profile snapshots. Grid cells are not event counts.",
        }
        for i, frame in enumerate([c.frame, *[m.frame for m in d.art.maps]], 1):
            write(
                f"joint-{i}.csv",
                ["x", "y", "q"],
                (
                    (x, y, frame.q[k * len(frame.x) + j])
                    for k, y in enumerate(frame.y)
                    for j, x in enumerate(frame.x)
                ),
            )
            write(
                f"intervals-{i}.csv",
                [
                    "parameter",
                    "level",
                    "lower",
                    "lower_status",
                    "upper",
                    "upper_status",
                    "threshold",
                ],
                frame.meta["intervals"],
            )
            for idx, name in enumerate(("x", "y")):
                p, q = frame.profile_line(idx)
                write(
                    f"profile-{name}-{i}.csv", ["position", "q"], zip(p, q, strict=True)
                )
            (dest / f"fit-{i}.json").write_text(
                json.dumps(frame.meta, ensure_ascii=False, indent=2), encoding="utf8"
            )
    for i, o in enumerate(d.art.layers, 1):
        fname = f"layer-{i}.csv"
        if o.kind == "Histogram":
            write(
                fname,
                ["low", "high", "height"],
                zip(o.x[:-1], o.x[1:], o.y, strict=True),
            )
        elif o.kind == "Band":
            write(fname, ["x", "low", "high"], zip(o.x, o.y, o.upper, strict=True))
        else:
            write(fname, ["x", "y"], zip(o.x, o.y, strict=True))
    if d.art.notes:
        write(
            "annotations.csv",
            ["label", "axes_x", "axes_y", "color", "pt", "anchor"],
            (
                (annotation(t.text, d.art), t.x, t.y, t.color, t.size, t.anchor)
                for t in d.art.notes
            ),
        )
