# SPDX-License-Identifier: GPL-3.0-only
"""Pure numerical distributions. The desktop and exported plots share this result."""

import math
import re
from dataclasses import dataclass, field

import numpy as np
from scipy.special import ndtr

from .data import Cut, Study, number

VIEWS = ("Histogram", "KDE", "CDF", "Tail", "Box", "Violin", "Bars")
RULES = ("Fixed", "Auto", "Freedman–Diaconis", "Scott", "Sturges", "Manual")
NORMS = ("Yield", "Fraction", "Density")
BANDS = ("Scott", "Silverman", "Fixed")
BARS = ("Count", "Yield", "Mean")
MAX_GROUPS = 6


def _setting_types(cls):
    """Materialize postponed annotations for the strict settings validators."""
    simple = {"str": str, "bool": bool}
    cls.__annotations__ = {k: simple[t] if isinstance(t, str) else t
                           for k, t in cls.__annotations__.items()}
    return cls


@dataclass(frozen=True)
@_setting_types
class Settings:
    x: str
    view: str = "Histogram"
    weight: str = ""
    split: str = ""
    threshold: str = ""
    category: str = ""
    metric: str = "Count"
    norm: str = "Yield"
    rule: str = "Fixed"
    bins: str = "30"
    edges: str = ""
    low: str = ""
    high: str = ""
    geo: bool = False
    closed: bool = True
    stack: bool = False
    errors: bool = True
    logx: bool = False
    logy: bool = False
    band: str = "Scott"
    bandwidth: str = "1"
    left: str = ""
    right: str = ""
    title: str = ""
    xlabel: str = ""


@dataclass
class Sample:
    name: str
    source: int
    ids: np.ndarray
    x: np.ndarray
    w: np.ndarray
    info: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    slot: object = None
    nonnegative: bool = True


@dataclass
class Result:
    cfg: Settings
    samples: list
    selected: int
    omitted: int
    edges: object = None
    categories: list = field(default_factory=list)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def default(s):
    cols = s.src.numeric.columns
    fields = s.src.raw.columns
    cat = next((k for k in fields if k not in cols), fields[0])
    return Settings(
        s.x or s.y or "", view="Histogram" if cols else "Bars", category=cat
    )


def snapshot(s):
    # The source object is immutable with respect to edits in the parent study.
    t = Study(s.src)
    t.cuts = list(s.cuts)
    t.x, t.y, t.color, t.logx, t.logy = s.x, s.y, s.color, s.logx, s.logy
    t.refresh()
    return t


def label_value(src, k, ids):
    check(k in src.raw.columns, f"Choose a category present in every source ({k}).")
    if k in src.integers:
        col = src.integers[k]
    elif k in src.labels:
        col = src.labels[k]
    elif k in src.numeric.columns:
        col = src.numeric[k]
    else:
        col = src.raw[k]

    def item(v):
        if (
            v is None
            or (isinstance(v, str) and not v.strip())
            or (isinstance(v, float) and not math.isfinite(v))
        ):
            return ("missing", "")
        if isinstance(v, float) and v == 0:
            v = 0.0
        kind = next_type
        return (kind, str(v))

    next_type = next((row[1] for row in src.profile if row[0] == k), "Float64")
    return [item(v) for v in col.gather(ids).to_list()]


def caption(pair):
    kind, v = pair
    if kind == "missing":
        return "∅ missing"
    return f"“{v}”" if kind == "Text" else v


def populations(s, c):
    bars = c.view == "Bars"
    use_x = not bars or c.metric == "Mean"
    use_w = bool(c.weight) and (not bars or c.metric != "Count")
    groups = []
    selected = 0
    names = set()
    for idx, t in enumerate((s, *s.comparisons)):
        ids = t.ids
        selected += len(ids)
        src = t.src

        def values(k, src=src, ids=ids):
            check(k in src.numeric.columns, f"Choose a shared numeric field ({k}).")
            return src.values(k)[ids].astype(float)

        x = values(c.x) if use_x else np.zeros(len(ids))
        w = values(c.weight) if use_w else np.ones(len(ids))
        valid = np.isfinite(w)
        if not bars:
            valid &= np.isfinite(x)
        if c.split and c.threshold.strip():
            check(c.split in src.numeric.columns, "Thresholds require a numeric field.")
            cut = Cut(c.split, "<", c.threshold)
            cond = src.check_cut(cut).gather(ids)
            valid &= cond.is_not_null().to_numpy()
            flag = cond.fill_null(False).to_numpy()
            parts = [
                (c.split + " " + op + " " + c.threshold, valid & match)
                for op, match in (("<", flag), ("≥", ~flag))
            ]
        elif c.split:
            labels = label_value(src, c.split, ids)
            keys = list(dict.fromkeys(a for a, b in zip(labels, valid) if b))
            check(
                len(keys) <= MAX_GROUPS,
                "More than six groups. Set a numeric split or choose another field.",
            )
            parts = [
                (caption(key), valid & np.array([a == key for a in labels]))
                for key in keys
            ]
        else:
            parts = [(src.path.stem if s.comparisons else "Selected", valid)]
        check(
            valid.any(),
            f"No usable rows in {src.path.name}. Check cuts and missing values.",
        )
        for name, mask in parts:
            if not mask.any():
                continue
            if s.comparisons:
                name = f"{idx + 1} · " + name
            tag = name
            j = 1
            while tag in names:
                j += 1
                tag = f"{name} ({j})"
            names.add(tag)
            a = Sample(tag, idx, ids[mask], x[mask], w[mask])
            total = math.fsum(a.w)
            q = math.fsum(a.w * a.w)
            check(
                math.isfinite(q) and not np.any((a.w != 0) & (a.w * a.w == 0)),
                "Weight square out of range. Rescale the weights.",
            )
            a.info = {"n": len(a.ids), "sumw": total, "sumw2": q}
            if q > 0 and np.min(a.w) >= 0:
                a.info["neff"] = (total / math.sqrt(q)) ** 2
            groups.append(a)
    check(0 < len(groups) <= MAX_GROUPS, "Use 1 to 6 populations across all studies.")
    return Result(c, groups, selected, selected - sum(len(a.ids) for a in groups))


def positive(a):
    check(
        np.min(a.w) >= 0 and a.info["sumw"] > 0,
        "Probabilities require non-negative weights and a positive sum in each group. Use Yield for signed events.",
    )


def limits(low, high, lo, hi):
    l = number(low) if low.strip() else float(lo)
    r = number(high) if high.strip() else float(hi)
    check(
        math.isfinite(l) and math.isfinite(r) and l < r and math.isfinite(r - l),
        "Use finite, increasing limits with a representable span.",
    )
    return l, r


def bin_edges(r):
    c = r.cfg
    if c.rule == "Manual":
        e = np.array([number(v) for v in re.split(r"[\s,;]+", c.edges.strip()) if v])
        check(len(e) > 1, "Enter at least two edges.")
    else:
        x = np.concatenate([a.x for a in r.samples])
        lo, hi = x.min(), x.max()
        if lo == hi:
            pad = abs(lo) * 0.05 or 0.5
            lo, hi = lo - pad, hi + pad
        l, u = limits(c.low, c.high, lo, hi)
        check(not c.geo or l > 0, "Geometric bins need positive limits.")
        if c.rule == "Fixed":
            n = int(c.bins)
        else:
            use = x[(x >= l) & ((x <= u) if c.closed else (x < u))]
            check(len(use) > 0, "No data in the automatic bin range.")
            if c.geo:
                use = np.log(use)
            span = math.log(u) - math.log(l) if c.geo else u - l
            n = len(use)
            st = math.ceil(math.log2(n)) + 1
            q1, q3 = np.quantile(use, [0.25, 0.75])
            fd = 2 * (q3 - q1) / np.cbrt(n)
            sc = np.cbrt(24 * math.sqrt(math.pi) / n) * np.std(use)

            def count(width):
                return max(1, math.ceil(span / width)) if width > 0 else st

            n = {
                "Auto": lambda: max(st, count(fd)),
                "Scott": lambda: count(sc),
                "Freedman–Diaconis": lambda: count(fd),
                "Sturges": lambda: st,
            }[c.rule]()
        check(1 <= n <= 2048, "Choose 1–2,048 bins. Try Sturges for a long tail.")
        e = (np.geomspace if c.geo else np.linspace)(l, u, n + 1)
        e[0], e[-1] = l, u
    check(
        len(e) <= 2049 and np.all(np.isfinite(np.diff(e)) & (np.diff(e) > 0)),
        "Use 1–2,048 distinct bins with finite positive widths.",
    )
    check(
        not c.logx or e[0] > 0, "Log X needs positive edges. Set the lower bound first."
    )
    return e


def sums(index, w, n):
    # Sum signed weights per cell without losing small residuals on cancellation.
    count = np.bincount(index, minlength=n)
    sorted_w = w[np.argsort(index, kind="stable")]
    chunks = np.split(sorted_w, np.cumsum(count)[:-1])
    return (
        count,
        np.array([math.fsum(v) for v in chunks]),
        np.array([math.fsum(v * v) for v in chunks]),
    )


def histogram(r):
    c = r.cfg
    r.edges = e = bin_edges(r)
    if c.stack:
        check(
            c.norm == "Yield"
            and len(r.samples) > 1
            and all(a.source == 0 and min(a.w) >= 0 for a in r.samples),
            "Stack only non-negative yields from exclusive groups of one study.",
        )
        check(not c.logy, "Use linear Y for additive stacks.")
    for a in r.samples:
        idx = np.searchsorted(e, a.x, side="right")
        if c.closed:
            idx[a.x == e[-1]] -= 1
        a.slot = idx
        a.nonnegative = bool(np.all(a.w >= 0))
        n, v, q = sums(idx, a.w, len(e) + 1)
        y = v[1:-1].copy()
        err = np.sqrt(q[1:-1])
        den = math.fsum(y)
        if c.norm != "Yield":
            positive(a)
            check(den > 0, "Each group needs positive weight inside the edges.")
            f = y / den
            other = (
                np.r_[0.0, np.cumsum(q[1:-2])] + np.r_[np.cumsum(q[-2:1:-1])[::-1], 0.0]
            )
            # Delta-method variance, including dependence on the estimated total.
            err = np.hypot((1 - f) * err, f * np.sqrt(other)) / den
            y = f
            if c.norm == "Density":
                y = y / np.diff(e)
                err = err / np.diff(e)
        check(
            not c.logy or (np.all(y >= 0) and np.max(y) > 0),
            "Log Y requires non-negative bins with at least one positive value per group.",
        )
        a.data = {"n": n, "sumw": v, "sumw2": q, "y": y, "error": err}
        a.info.update(
            used=int(n[1:-1].sum()),
            inside_sumw=den,
            under=int(n[0]),
            over=int(n[-1]),
            bins=len(y),
        )


def empirical(a):
    positive(a)
    x, ix, n = np.unique(a.x, return_inverse=True, return_counts=True)
    v = np.bincount(ix, weights=a.w, minlength=len(x))
    total = a.info["sumw"]
    # Accumulate both directions directly so an extremely small tail survives.
    f = np.cumsum(v, dtype=np.longdouble)
    tail = np.r_[np.cumsum(v[:0:-1], dtype=np.longdouble)[::-1], 0.0]
    a.data = {
        "x": x,
        "n": n,
        "sumw": v,
        "cdf": np.clip((f / total).astype(float), 0, 1),
        "tail": np.clip((tail / total).astype(float), 0, 1),
    }
    a.data["cdf"][-1] = 1.0
    a.info.update(knots=len(x))


def quartiles(a):
    x = a.x
    q1, med, q3 = np.quantile(x, [0.25, 0.5, 0.75], method="linear")
    width = 1.5 * (q3 - q1)
    out = (x < q1 - width) | (x > q3 + width)
    v = x[~out]
    a.info.update(
        min=float(x.min()),
        max=float(x.max()),
        q1=float(q1),
        median=float(med),
        q3=float(q3),
        lower=float(v.min()),
        upper=float(v.max()),
        outliers=int(out.sum()),
    )
    a.data["outlier"] = out


def smooth(r):
    c = r.cfg
    violin = c.view == "Violin"
    lows, highs = [], []
    for a in r.samples:
        positive(a)
        p = a.w / a.info["sumw"]
        x = a.x[p > 0]
        lo, hi = min(x), max(x)
        if violin:
            quartiles(a)
        if c.band == "Fixed":
            h = number(c.bandwidth)
        else:
            ne = a.info["neff"]
            check(
                hi > lo and ne > 1,
                "For a constant or one-point sample, choose a fixed bandwidth.",
            )
            center = lo + math.fsum(p * (a.x - lo))
            sd = math.sqrt(math.fsum(p * (a.x - center) ** 2) / (1 - 1 / ne))
            h = sd * (ne * (0.75 if c.band == "Silverman" else 1)) ** (-0.2)
        check(
            h > 0 and math.isfinite(h),
            "Enter a positive finite bandwidth in observable units.",
        )
        a.info["bandwidth"] = float(h)
        lows.append(lo - 4 * h)
        highs.append(hi + 4 * h)
    for i, a in enumerate(r.samples):
        h = a.info["bandwidth"]
        if violin:
            l, u = limits("", "", lows[i], highs[i])
        else:
            l, u = limits(c.left, c.right, min(lows), max(highs))
            check(not c.logx or l > 0, "Set a positive lower domain limit for log X.")
        # At least eight grid intervals per bandwidth, including both limits.
        steps = max(600, math.ceil(8 * (u - l) / h))
        check(
            steps <= 4096,
            "The display grid would miss narrow peaks. Increase bandwidth or narrow the KDE domain.",
        )
        xx = np.linspace(l, u, steps + 1)
        check(
            np.all(np.diff(xx) > 0), "Rescale the observable before estimating density."
        )
        p = a.w / a.info["sumw"]
        y = np.zeros_like(xx)
        block = max(1, 524288 // len(xx))
        for j in range(0, len(p), block):
            z = (xx[:, None] - a.x[j : j + block]) / h
            np.square(z, out=z)
            z *= -0.5
            np.exp(z, out=z)
            y += np.einsum("ij,j->i", z, p[j : j + block])
        y /= h * math.sqrt(2 * math.pi)
        check(y.max() > 0, "The KDE is numerically zero on this domain.")
        lower = (l - a.x) / h
        upper = (u - a.x) / h
        mass = np.where(
            lower > 0, ndtr(-lower) - ndtr(-upper), ndtr(upper) - ndtr(lower)
        )
        a.info.update(
            domain_low=float(l), domain_high=float(u), domain_mass=math.fsum(p * mass)
        )
        a.data.update(x=xx, density=y)
        if violin:
            a.data["width"] = y / y.max()


def categories(s, r):
    c = r.cfg
    groups = []
    for a in r.samples:
        src = (s, *s.comparisons)[a.source].src
        groups.append(
            label_value(src, c.category, a.ids)
            if c.category
            else [("group", "All events")] * len(a.ids)
        )
    keys = list(dict.fromkeys(k for v in groups for k in v))
    check(
        0 < len(keys) <= 24,
        "Select a field with at most 24 distinct categories, including missing.",
    )
    r.categories = keys
    mapping = {k: j for j, k in enumerate(keys)}
    for a, labels in zip(r.samples, groups):
        a.slot = np.array([mapping[k] for k in labels])
        if c.metric == "Mean":
            check(min(a.w) >= 0, "Means require non-negative weights.")
        rows = []
        for j, key in enumerate(keys):
            pick = a.slot == j
            good = pick & np.isfinite(a.x)
            values = a.x[good]
            weights = a.w[good]
            den = math.fsum(weights)
            q = math.fsum(weights**2)
            if c.metric == "Mean":
                y = math.fsum(values * (weights / den)) if den > 0 else None
                err = None
            else:
                y = den
                err = math.sqrt(q)
            rows.append(
                {
                    "kind": key[0],
                    "category": key[1],
                    "n": int(pick.sum()),
                    "valid": len(values),
                    "sumw": den,
                    "sumw2": q,
                    "value": y,
                    "error": err,
                }
            )
        a.data["rows"] = rows
        a.info.update(
            valid=sum(t["valid"] for t in rows),
            categories=sum(t["n"] > 0 for t in rows),
        )
    check(
        any(v["value"] is not None for a in r.samples for v in a.data["rows"]),
        "No category has a defined mean.",
    )


def calculate(s, c):
    for key, v in vars(c).items():
        typ = Settings.__annotations__[key]
        check(
            type(v) is typ
            and (typ != str or len(v) <= (64000 if key == "edges" else 1024)),
            "Invalid setting.",
        )
    check(
        c.view in VIEWS
        and c.rule in RULES
        and c.norm in NORMS
        and c.band in BANDS
        and c.metric in BARS,
        "Unknown distribution settings.",
    )
    check(
        c.view not in ("Box", "Violin") or not c.weight,
        "Box and violin use unweighted observations. Choose unit weights.",
    )
    check(len(s.comparisons) < MAX_GROUPS, "Too many comparison studies.")
    try:
        with np.errstate(invalid="raise", divide="raise", over="raise", under="ignore"):
            r = populations(s, c)
            if c.view == "Histogram":
                histogram(r)
            elif c.view in ("KDE", "Violin"):
                smooth(r)
            elif c.view == "Bars":
                categories(s, r)
            else:
                for a in r.samples:
                    if c.view == "Box":
                        quartiles(a)
                    else:
                        check(
                            not c.logx or a.x.min() > 0,
                            "Log X requires positive observations.",
                        )
                        empirical(a)
            for a in r.samples:
                for v in a.data.values():
                    if isinstance(v, np.ndarray):
                        check(np.isfinite(v).all(), "Rescale to a finite range.")
            return r
    except (FloatingPointError, OverflowError) as exc:
        raise ValueError(
            "Rescale the observable or weights to a stable numeric range."
        ) from exc


def inspect_at(r, a, x):
    """Single readout shared by pointer and keyboard threshold queries."""
    c = r.cfg
    d = a.data
    if c.view == "Histogram":
        j = int(np.searchsorted(r.edges, x, side="right"))
        if c.closed and x == r.edges[-1]:
            j -= 1
        if j == 0 or j == len(r.edges):
            return f"{d['n'][j]:,} events outside"
        # A density is a height. The share is the bin weight divided by the
        # sample's in-range weight, also for nonuniform bins. Signed yields
        # are not probabilities.
        total = a.info["inside_sumw"]
        share = ""
        if total > 0 and a.nonnegative:
            share = f" ({d['sumw'][j] / total:.2%})"
        return (f"{d['n'][j]:,} events{share}   ·   "
                f"{d['y'][j - 1]:.5g} ± {d['error'][j - 1]:.3g}")
    if c.view in ("CDF", "Tail"):
        j = np.searchsorted(d["x"], x, side="right") - 1
        y = d["cdf"][j] if j >= 0 else 0.0
        tail = d["tail"][j] if j >= 0 else 1.0
        return f"≤  {y:.6g}     >  {tail:.6g}"
    if c.view == "KDE":
        if x < d["x"][0] or x > d["x"][-1]:
            return "Outside domain"
        h = a.info["bandwidth"]
        with np.errstate(over="ignore"):
            y = (
                math.fsum(a.w * np.exp(-0.5 * ((a.x - x) / h) ** 2))
                / a.info["sumw"]
                / h
                / math.sqrt(2 * math.pi)
            )
        return f"KDE  {y:.6g}"
    if c.view == "Bars":
        j = round(x)
        if not 0 <= j < len(d["rows"]):
            return ""
        row = d["rows"][j]
        val = row["value"]
        return (
            f"{caption(r.categories[j])}   ·   {val:.5g}   ·   n = {row['valid']}"
            if val is not None
            else "Undefined mean"
        )
    return f"Median  {a.info['median']:.5g}     IQR  {a.info['q3'] - a.info['q1']:.5g}"
