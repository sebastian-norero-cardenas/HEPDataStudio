# SPDX-License-Identifier: GPL-3.0-only
"""Print examples. All data come from the existing HDS studies."""

from dataclasses import replace

from .data import EXAMPLES, Study, load
from .figure_spec import Guide
from .spectrum import dimuon
from .studio_data import prepare
from .studio_spec import default


def example(name="v0"):
    if name in ("atlas", "spectra", "exclusion"):
        from .press_examples import example as publication

        return publication(name)
    if name == "v0":
        s = Study(load(EXAMPLES / "V0_decays.csv"))
        s.color = None
        s.refresh()
        c = prepare(0, s, "parent")
        d = default(c)
        labels = {
            "K⁰S": r"$K^{0}_{S}\to\pi^+\pi^-$",
            "Λ": r"$\Lambda\to p\,\pi^-$",
            "anti-Λ": r"$\overline{\Lambda}\to\overline{p}\,\pi^+$",
        }
        inks = {"K⁰S": "#087f88", "Λ": "#7848cf", "anti-Λ": "#e26326"}
        t = tuple(
            replace(
                layer,
                label=labels[layer.label],
                size=1.85,
                alpha=0.62,
                color=inks[layer.label],
            )
            for layer in d.layers
        )
        return c, replace(
            d,
            title=r"Armenteros–Podolanski   /   Synthetic $V^0$ decays",
            xlabel=r"Longitudinal asymmetry   $\alpha$",
            ylabel=r"Transverse momentum   $q_{\rm T}$  [MeV/$c$]",
            layers=t,
            paper=replace(d.paper, math=True),
            anchor=(0.456, 0.235),
        )
    s = dimuon("mass")
    s.x, s.y, s.color = "mass_GeV", "pt_min_GeV", None
    s.page = 0
    s.refresh()
    c = prepare(0, s)
    d = default(c)
    return c, replace(
        d,
        title=r"Dimuon selection   /   Simulated events",
        xlabel=r"$m_{\mu\mu}$  [GeV]",
        ylabel=r"Minimum $p_{\rm T}$  [GeV]",
        paper=replace(d.paper, math=True),
        layers=(replace(d.layers[0], label="Selected pairs", size=1.3, alpha=0.14),),
        guides=(Guide("X region", 86, 96, "86–96 GeV", "Iris"),),
        contours=True,
        bins=40,
        levels="12, 40, 180",
        tone="#51249c",
    )
