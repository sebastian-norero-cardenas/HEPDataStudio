# SPDX-License-Identifier: GPL-3.0-only
"""Editable publication pages made from the shipped CSVs."""

from dataclasses import replace

from .composition import Composition, Page, Panel
from .curves import demo
from .data import Study
from .regions import example as region_study
from .spectrum import Spec, uniform
from .studio_data import prepare
from .studio_examples import example
from .studio_spec import PALETTES, default


def decays():
    first, d = example()
    src = first.source.src
    items = []
    qt = r"$q_{\mathrm{T}}$  [MeV/$c$]"
    ct = r"$\cos\theta^*$"
    a = r"$\alpha$"
    layers = tuple(replace(t, size=1.42, alpha=0.56) for t in d.layers)
    for title, x, y, xlab, ylab in [
        ("Armenteros–Podolanski", "alpha", "qT_MeV", a, qt),
        ("Longitudinal asymmetry", "cos_theta", "alpha", ct, a),
        ("Decay angle", "cos_theta", "qT_MeV", ct, qt),
    ]:
        s = Study(src)
        s.x, s.y, s.color = x, y, None
        s.refresh()
        chart = prepare(0, s, "parent")
        style = replace(
            d, title=title, xlabel=xlab, ylabel=ylab, layers=layers, anchor=None
        )
        items.append(Panel(chart, style))
    s = Study(src)
    s.hist = Spec("qT_MeV", uniform(0, 250, 100))
    s.page = 3
    c = prepare(3, s)
    h = default(c)
    style = replace(
        h,
        title="Transverse momentum",
        xlabel=qt,
        ylabel="Decays / (2.5 MeV/$c$)",
        paper=replace(h.paper, math=True),
        layers=(
            replace(h.layers[0], label="All channels", color="#4469bd", alpha=0.83),
        ),
    )
    items.append(Panel(c, style))
    return Composition(
        tuple(items),
        Page("2 × 2", "Landscape", r"Synthetic $V^0$ decays", "Shared", font=9),
    )


def singlet():
    panels = []
    for y, title, axis, mode in [
        ("omega_h2", "Relic density", r"$\Omega h^2$", "Ratio"),
        ("Xf", "Freeze-out", r"$X_{\mathrm{f}}$", "Residual"),
    ]:
        study, board = demo("five")
        study.y = y
        study.refresh()
        board.ylabel = axis
        board.xlabel = r"$m_S$  [GeV]"
        board.title = title
        board.logy = y == "omega_h2"
        for i, t in enumerate(board.series):
            t.y = y
            t.marker = ["Circle", "Square", "Triangle", "Diamond", "Down"][i]
            t.color = PALETTES["Meridian"][i]
            t.legend = r"$\lambda_{SH}=" + t.value + "$"
        board.paper = replace(board.paper, math=True)
        c = prepare(4, board)
        d = default(c)
        panels.append(
            Panel(
                c,
                replace(
                    d, layers=tuple(replace(x, size=4, weight=1.2) for x in d.layers)
                ),
                mode,
            )
        )
    return Composition(
        tuple(panels),
        Page(
            "1 × 2",
            "Landscape",
            r"SingletDM    /    Reference $\lambda_{SH}=0.01$",
            "Shared",
            share_x=True,
            font=9,
        ),
    )


def portal():
    items = []
    for y, title, axis, log in [
        ("omega_h2", "Relic density", r"$\Omega h^2$", True),
        ("Xf", "Freeze-out", r"$X_{\mathrm{f}}$", False),
        ("p_SI_pb", "Proton scattering", r"$\sigma_{p}^{\mathrm{SI}}$  [pb]", True),
        ("input.gZpDm", "Dark coupling", r"$g_{Z^\prime \chi}$", True),
        ("input.gZp", "Portal coupling", r"$g_{Z^\prime}$", True),
        ("SI_LZ5T_ratio", "Direct detection", r"SI ratio   /   LZ5T", True),
    ]:
        s = region_study("zp")
        s.regions = replace(s.regions, y=y, logy=log)
        s.y, s.logy = y, log
        s.refresh()
        c = prepare(8, s)
        d = default(c)
        t = replace(
            d,
            title=title,
            xlabel=r"$m_\chi$  [GeV]",
            ylabel=axis,
            paper=replace(d.paper, math=True),
            layers=tuple(replace(a, size=4.6) for a in d.layers),
        )
        items.append(Panel(c, t))
    return Composition(
        tuple(items),
        Page(
            "2 × 3",
            "Landscape",
            "ZpPortal    /    Joint selection",
            "Shared",
            share_x=True,
            font=9,
        ),
    )


def dimuons():
    c, d = example("dimuons")
    a = Panel(
        c, replace(d, title="Selected pairs", layers=(replace(d.layers[0], label=""),))
    )
    _, board = demo("spectrum")
    c = prepare(4, board)
    d = default(c)
    b = Panel(
        c,
        replace(
            d, title="Recoil split  /  low recoil as reference", ylabel="Events / GeV"
        ),
        "Ratio",
    )
    return Composition(
        (a, b),
        Page(
            "1 × 2",
            "Landscape",
            "Dimuon spectrum    /    Simulated events",
            "Shared",
            font=9,
        ),
    )


def fit_pair():
    from .statistics import example as study

    panels = []
    for case, color in (("gaussian", "#ce6025"), ("peak", "#7441c4")):
        c = prepare(11, study(case))
        r = c.statistics
        d = default(c)
        title = f"{r.spec.model}   ·   χ² / ndf = {r.chi2:.1f} / {r.dof}"
        d = replace(
            d, title=title, layers=(d.layers[0], replace(d.layers[1], color=color))
        )
        panels.append(Panel(c, d))
    return Composition(
        tuple(panels),
        Page(
            "1 × 2",
            "Landscape",
            "Simulated dimuons    /    Fit range 86–96 GeV",
            "Shared",
            share_x=True,
            share_y=True,
            font=9,
        ),
    )


def lineshapes():
    from .inference import BW_E, VOIGT_E
    from .statistics import example as study

    panels = []
    for model, color in ((BW_E, "#3463c8"), (VOIGT_E, "#8240bb")):
        s = study("resonance")
        s.fit = replace(s.fit, model=model, compare=())
        c = prepare(11, s)
        r = c.statistics
        d = default(c)
        title = f"{model.split(' +')[0]}   ·   D / ndf = {r.score:.2f} / {r.dof}"
        d = replace(
            d,
            title=title,
            layers=(
                d.layers[0],
                replace(d.layers[1], color=color, label=model.split(" +")[0]),
            ),
        )
        panels.append(Panel(c, d))
    return Composition(
        tuple(panels),
        Page(
            "1 × 2",
            "Landscape",
            "Simulated dimuons    /    Poisson fits with exponential background",
            "Shared",
            share_x=True,
            share_y=True,
            font=9,
        ),
    )


from .press_examples import composition as inference_page

EXAMPLES = {
    "Dimuon profiles": inference_page,
    "Resonance fits": lineshapes,
    "V⁰ decays": decays,
    "SingletDM": singlet,
    "ZpPortal": portal,
    "Dimuon spectrum": dimuons,
    "Dimuon fits": fit_pair,
}
