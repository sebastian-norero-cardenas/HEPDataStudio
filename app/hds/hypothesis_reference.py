# SPDX-License-Identifier: GPL-3.0-only
"""External asymptotic reference, evaluated on the exported HistFactory likelihood."""

from copy import deepcopy

import numpy as np

from .workspace import specification


def document(d):
    book = deepcopy(d.book)
    if not d.open:
        for r in book["regions"]:
            r["observed"] = d.asimov.y[d.e.spans[r["name"]]].tolist()
    return specification(book)


def verify(d, step):
    import pyhf
    from pyhf.exceptions import FailedMinimization

    w = pyhf.Workspace(document(d))
    model = w.model()
    data = w.data(model)
    rows = []
    xs = [d.c.probe, d.median]
    if d.upper is not None:
        xs.append(d.upper)
    for i, x in enumerate(dict.fromkeys(xs)):
        s = next(t for t in d.scan if t[0] == x)
        step(54 + i * 4, 100)
        try:
            observed, bands = pyhf.infer.hypotest(
                x, data, model, test_stat="qtilde", return_expected_set=True
            )
            for label, native, reference in zip(
                ["−2σ", "−1σ", "Median", "+1σ", "+2σ"], s[6:], bands, strict=True
            ):
                rows.append([float(x), label, native, float(reference)])
            if d.open:
                rows.append([float(x), "Observed", s[5], float(observed)])
        except (FailedMinimization, ArithmeticError, ValueError):
            rows.append([float(x), "Unresolved", None, None])
    if d.open:
        try:
            p = pyhf.infer.hypotest(0.0, data, model, test_stat="q0")
            rows.append([0.0, "Local p0", d.p0, float(p)])
        except (FailedMinimization, ArithmeticError, ValueError):
            rows.append([0.0, "Local p0", d.p0, None])
    for row in rows:
        if row[3] is not None and not np.isfinite(row[3]):
            row[3] = None
        row.append(None if row[3] is None else abs(row[3] - row[2]))
    largest = max((r[4] for r in rows if r[4] is not None), default=None)
    matched = all(r[4] is not None and r[4] < 5.0e-4 for r in rows)
    step(67, 100)
    return {
        "version": pyhf.__version__,
        "matched": matched,
        "maximum": largest,
        "rows": rows,
    }
