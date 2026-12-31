# SPDX-License-Identifier: GPL-3.0-only
"""Project-based print examples. The spectra and the likelihood maps use simulated dimuons."""

import json
from dataclasses import replace

from .data import EXAMPLES, Cut, Study, load
from .press import Art, Comparison, Frame, Note, Overlay, Scale
from .profile import Plan
from .profile import example as study
from .spectrum import dimuon, measure
from .studio_data import prepare
from .studio_spec import default


def atlas():
    s = study()

    def frame(tag):
        return Frame.decode(
            json.loads((EXAMPLES / (tag + "-profile.json")).read_bytes())
        )

    s.plate = frame("dimuons")
    s.profile = Plan(**s.plate.meta["plan"])
    s.page = 1
    c = prepare(12, s)
    d = default(c)
    comparison = Comparison(
        frame("auxiliary"), "With mock calibration", "#7541C4", "Dashed"
    )
    notes = (
        Note("SIMULATED DIMUONS", 0.035, 0.935, "#16365A", 10),
        Note(
            r"$17\,402$ events   /   $86 \leq m_{\mu\mu} < 96$ GeV",
            0.035,
            0.866,
            "#395871",
            9,
        ),
        Note(
            r"$\sigma_\mathrm{aux} = 0.400 \pm 0.060$ GeV",
            0.035,
            0.155,
            "#7541C4",
            10,
            "Left",
            owner=comparison.frame.seal,
        ),
        Note("[[levels]]   ·   Joint regions", 0.035, 0.085, "#455a76", 9, "Left"),
    )
    art = replace(
        d.art, window=(1.80, 2.88, 0.0, 0.76), maps=(comparison,), notes=notes
    )
    return c, replace(
        d,
        title="Intrinsic width and detector resolution",
        xlabel=r"Intrinsic width  $\Gamma$  [GeV]",
        ylabel=r"Resolution  $\sigma$  [GeV]",
        art=art,
        layers=(replace(d.layers[0], label="Spectrum only", weight=1.75, size=10),),
        paper=replace(d.paper, width=190, height=119, size=10),
        grid=True,
    )


def spectrum():
    s = dimuon("mass")
    s.hist = replace(s.hist, edges=tuple(76 + i * 0.5 for i in range(61)))
    c = prepare(3, s)
    d = default(c)
    layers = []
    for pt, color, dash in [(30, "#563AB7", "Solid"), (40, "#D76524", "Dashed")]:
        subsample = replace(s, cuts=[Cut("pt_min_GeV", ">", str(pt)), *s.cuts[1:]])
        subsample.refresh()
        hist = measure(subsample)
        layers.append(
            Overlay(
                "Histogram",
                rf"$p_{{\rm T}}^{{\rm min}} > {pt}$ GeV",
                color,
                s.hist.edges,
                tuple(map(float, hist.counts)),
                style=dash,
                source=f"Selected dimuons, pt_min_GeV > {pt}",
                checksum=s.src.digest,
                columns=(s.hist.field,),
            )
        )
    return c, replace(
        d,
        title="Dimuon spectrum   /   Simulated events",
        xlabel=r"$m_{\mu\mu}$   [GeV]",
        ylabel="Events / 0.5 GeV",
        layers=(
            replace(
                d.layers[0],
                label=r"$p_{\rm T}^{\rm min} > 20$ GeV",
                color="#138C94",
                alpha=0.56,
            ),
        ),
        paper=replace(d.paper, math=True, size=10),
        art=Art(
            layers=tuple(layers), notes=(Note(r"$|\eta_\mu| < 2.4$", 0.045, 0.91),)
        ),
    )


def exclusion():
    s = Study(load(EXAMPLES / "ZpPortal_77.14.csv"))
    s.x, s.y, s.color = "mass_GeV", "SI_LZ5T_ratio", "omega_h2"
    s.logx, s.logy = False, True
    s.refresh()
    c = prepare(0, s)
    d = default(c)
    x = (430.0, 535.0)
    overlay = Overlay(
        "Excluded above",
        "Above ratio 1",
        "#C04952",
        x,
        (1.0, 1.0),
        style="Dashed",
        alpha=0.106,
        source="ZpPortal SI_LZ5T_ratio > 1",
    )
    art = Art(
        layers=(overlay,),
        notes=(
            Note("SI ratio > 1", 0.965, 0.92, "#A8374A", 9, "Right", True),
            Note("SI ratio ≤ 1", 0.965, 0.08, "#007f81", 9, "Right", True),
        ),
        window=(430.0, 535.0, 0.001, 1000.0),
        scale=Scale("Log", 0.001, 1000.0, "Right", False, 7),
    )
    return c, replace(
        d,
        title="ZpPortal   /   SI constraint on simulated points",
        xlabel=r"$m_\chi$  [GeV]",
        ylabel="SI ratio to LZ5T",
        colorlabel=r"Relic density   $\Omega h^2$",
        layers=(replace(d.layers[0], label="", size=6.6, alpha=0.98),),
        cmap="viridis",
        art=art,
        paper=replace(d.paper, math=True, legend="Hidden", size=10),
    )


def example(name):
    return {"atlas": atlas, "exclusion": exclusion, "spectra": spectrum}[name]()


def composition():
    from .composition import Composition, Page, Panel

    c, d = atlas()
    p = replace(d.paper, legend="Upper right")
    settings = replace(d.art, notes=(), window=())
    panels = [
        Panel(
            c,
            replace(
                d,
                title="Joint contours  ·  [[levels]]",
                xlabel=r"$\Gamma$  [GeV]",
                ylabel=r"$\sigma$  [GeV]",
                paper=p,
                art=replace(settings, window=d.art.window),
            ),
        )
    ]
    c2, d2 = spectrum()
    panels.append(
        Panel(
            c2, replace(d2, title="Momentum selection", art=replace(d2.art, notes=()))
        )
    )
    for mode, k, title in [
        ("X profile", r"$\Gamma$", "Intrinsic width"),
        ("Y profile", r"$\sigma$", "Detector resolution"),
    ]:
        panels.append(
            Panel(
                c,
                replace(
                    d,
                    title=title,
                    xlabel=k + "  [GeV]",
                    ylabel="−2 Δln L",
                    paper=replace(p, legend="Hidden"),
                    art=replace(settings, mode=mode),
                ),
            )
        )
    return Composition(
        tuple(panels),
        Page(
            "2 × 2",
            "Landscape",
            "Simulated dimuons    /    Profile likelihood and selection",
            "Per panel",
            font=8,
        ),
    )
