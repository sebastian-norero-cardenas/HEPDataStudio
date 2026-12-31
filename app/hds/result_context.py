# SPDX-License-Identifier: GPL-3.0-only
"""Scientific context for the visible editor and its applied configuration."""

from dataclasses import asdict

from .results import NAMES, source


def sampling(r):
    c = r.cfg
    return {
        "type": "quota per group" if c.sample and c.view == "Scatter" else "all valid",
        "limit": int(c.limit) if c.sample and c.view == "Scatter" else None,
        "seed": int(c.seed) if c.sample and c.view == "Scatter" else None,
        "displayed": int(r.count),
        "context": len(r.context),
        "groups": [
            {"name": g.name, "valid": len(g.rows), "shown": len(g.shown)}
            for g in r.groups
        ],
    }


def chart_sources(c):
    return sources(c.page, c.source)


def sources(i, s):
    if i == 7:
        return [
            {**row, "selected": s.a.size if n == 0 else len(s.scope)}
            for n, row in enumerate(s.metadata()["sources"])
        ]
    if i == 4:
        return [source(v) for v in {id(k.study): k.study for k in s.series}.values()]
    if i == 17:
        return [source(t) for t in (s, *s.comparisons)]
    return [source(s)]


def describe(w):
    s = w.s
    i = w.main.currentIndex()
    d = {
        "module": NAMES[i],
        "page": i,
        "view": NAMES[i],
        "state": "applied",
        "sampling": {"type": "per module, see applied recipe and row tables"},
    }
    if i == 10:
        charts = [p.chart for p in w.composer.doc.panels]
        d["sources"] = [
            dict(row, panel=n)
            for n, c in enumerate(charts, 1)
            for row in chart_sources(c)
        ]
        d["sampling"] = [
            sampling(c.analysis)
            if c.page == 18
            else {"view": c.kind, "plotted": [len(a.x) for a in c.layers]}
            for c in charts
        ]
        d["view"] = f"{len(charts)} panels"
        return d
    if i == 9:
        c = w.studio.chart
        d["sources"] = chart_sources(c)
        d["view"] = c.kind
        d["sampling"] = (
            sampling(c.analysis)
            if c.page == 18
            else {"view": c.kind, "plotted": [len(a.x) for a in c.layers]}
        )
        return d
    if i == 16:
        s = w.campaign.c.a.s
    if i == 4:
        s = w.curves.board
    if i == 7:
        s = w.match.m
    d["sources"] = sources(i, s)
    if i == 18:
        d["sampling"] = sampling(w.relations.r)
        d["view"] = s.relationship.view
    elif i == 17:
        r = w.distributions.r
        d["sampling"] = {
            "type": "all selected",
            "selected": int(r.selected),
            "omitted": int(r.omitted),
        }
        d["view"] = s.distribution.view
    elif i == 19:
        a = w.decisions.a
        d["view"] = a.cfg.view
        d["sampling"] = {
            "type": "all selected",
            "expression": a.root.text,
            "counts": a.audit()["counts"],
        }
    elif i in (0, 1, 2, 3):
        if s.histogram_active:
            from .spectrum import measure

            d["sampling"] = {
                "type": "histogram",
                "in_range": int(measure(s).n),
                "spec": asdict(s.hist),
            }
        else:
            d["sampling"] = {"type": "valid coordinates", "displayed": len(s.drawn)}
    elif i == 4:
        d["sampling"] = {
            "type": "visible series",
            "plotted": [len(a.order) for a in w.curves.traces],
        }
    elif i == 7:
        d["sampling"] = {"type": "matched records", "output": len(s.output)}
    return d


def pending(w):
    i = w.main.currentIndex()
    if w.s is None:
        return "Open a study first."
    if i == 19 and (
        w.decisions.a is None or w.decisions.expr.text() != w.s.decisions.expression
    ):
        return "Apply a valid expression in Decisions."
    if i in (17, 18):
        v = w.main.currentWidget()
        v.flush()
        if v.r is None:
            return "Correct the settings in " + NAMES[i] + "."
    if i in (9, 10, 11, 12) and not w.main.currentWidget().ready():
        return "Return to " + NAMES[i] + " to finish or reset the current edit."
    if i == 6 and (w.obs.dirty() or not w.s.active_formula):
        return "Apply an observable first."
    if i == 4 and not any(len(t.order) for t in w.curves.traces):
        return "Show a curve with a drawable sample."
    if i == 7 and not w.match.m:
        return "Select two compatible sources."
    if (
        (i == 13 and not (w.constraints.a and w.constraints.a.results))
        or (i == 14 and not w.robust.e)
        or (i == 15 and not w.adaptive.a)
        or (i == 16 and not w.campaign.c)
    ):
        return "Complete this analysis before publishing."
    return ""


def draft_fields(v, names):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit

    obj = {}
    for name in names.split():
        w = getattr(v, name)
        if isinstance(w, QLineEdit):
            obj[name] = w.text()
        elif isinstance(w, QComboBox):
            obj[name] = w.currentIndex()
        elif isinstance(w, QAbstractButton):
            obj[name] = w.isChecked()
        else:
            obj[name] = w
    return obj


def restore_fields(v, doc):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit

    v.quiet = True
    try:
        for name, value in doc.items():
            w = getattr(v, name)
            if isinstance(w, QLineEdit):
                w.setText(value)
            elif isinstance(w, QComboBox):
                w.setCurrentIndex(value)
            elif isinstance(w, QAbstractButton):
                w.setChecked(value)
            else:
                setattr(v, name, value)
    finally:
        v.quiet = False


def preview_figure(w, paper, standard=False):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from .studio_data import prepare
    from .studio_render import render
    from .studio_spec import default

    m = w.main.currentIndex()
    if paper and m == 18:
        chart = prepare(m, w.s)
        fig, *_ = render(chart, default(chart))
    else:
        fig = Figure(
            figsize=((8.7, 5.3) if m == 19 else (10, 6)) if paper else (11.3, 6),
            layout="constrained",
            facecolor="white" if paper else "#111520",
            dpi=110,
        )
        FigureCanvasAgg(fig)
        if m == 18:
            from .relationship_plot import paint

            paint(fig, fig.add_subplot(), w.relations.r)
        elif m == 17:
            from .distribution_plot import draw

            draw(fig, w.distributions.r, paper, standard=standard)
        elif m == 19:
            from .decision_plot import draw

            a = w.decisions.a
            draw(
                fig,
                a,
                a.cfg.view if a.cfg.view != "Records" else "Parameter map",
                not paper,
                None if paper else w.decisions.j,
            )
    return fig
