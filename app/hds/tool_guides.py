# SPDX-License-Identifier: GPL-3.0-only
"""Resolve controls on demand, after each specialist dialog has built its panels."""

from dataclasses import dataclass

from .module_guides import Step


@dataclass(frozen=True)
class Guide:
    section: int
    key: str
    steps: tuple[Step, Step, Step]


GUIDES = {
    "Weighted events": Guide(
        0,
        "statistics",
        (
            Step(
                "Check the weights",
                "Choose the weight for spectrum A. Check that both spectra use compatible units.",
                lambda v: v.fields["weight_a"],
            ),
            Step(
                "Set the cuts",
                "Set the lower threshold for A, then B. Apply the settings to compare the spectra.",
                lambda v: v.edits[0],
            ),
            Step(
                "Review shared events",
                "Open Covariance to check how shared events affect the uncertainty of the difference.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Systematics": Guide(
        0,
        "heat",
        (
            Step(
                "Choose the sample",
                "Select an event sample and identify its nominal weight and scale variations.",
                lambda v: v.choose,
            ),
            Step(
                "Define the scale set",
                "Choose which scale combinations enter the envelope, then apply the settings.",
                lambda v: v.policy,
            ),
            Step(
                "Inspect the envelope",
                "Compare the scale envelope with the nominal spectrum and Monte Carlo errors.",
                lambda v: v.views.button(0),
            ),
        ),
    ),
    "PDF replicas": Guide(
        0,
        "statistics",
        (
            Step(
                "Select replicas",
                "Choose a sample with PDF weights and check which members are available.",
                lambda v: v.choose,
            ),
            Step(
                "Define the histogram",
                "Choose the observable and binning, then apply the settings to build the PDF band.",
                lambda v: v.obs,
            ),
            Step(
                "Read correlations",
                "Open Correlation to see which bins move together across PDF replicas.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Efficiencies & ratios": Guide(
        0,
        "curves",
        (
            Step(
                "Set the denominator",
                "Choose the reference selection. Use all events for an inclusive denominator.",
                lambda v: v.reference,
            ),
            Step(
                "Set the threshold",
                "Enter the tighter threshold and check which events pass the selection.",
                lambda v: v.t,
            ),
            Step(
                "Inspect the ratio",
                "Check the Ratio view for bins with an unresolved denominator before comparing shapes.",
                lambda v: v.views.button(3),
            ),
        ),
    ),
    "Cutflow Studio": Guide(
        0,
        "filter",
        (
            Step(
                "Choose events",
                "Select a sample and check the initial event count and weighted yield.",
                lambda v: v.sample,
            ),
            Step(
                "Order the cuts",
                "Enter the cuts in the order you want to apply them, then run the selection.",
                lambda v: v.editor,
            ),
            Step(
                "Compare stages",
                "Open Table to compare surviving counts and efficiencies after each cut.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Cut Diagnostics": Guide(
        0,
        "bars",
        (
            Step(
                "Choose a cut",
                "Select a cut to investigate in the current selection.",
                lambda v: v.cut,
            ),
            Step(
                "Omit one cut",
                "Use N−1 to see which events return when you omit just this cut.",
                lambda v: v.views.button(3),
            ),
            Step(
                "Check overlap",
                "Open Matrix to see which pairs of cuts reject the same events.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Signal & Background": Guide(
        1,
        "curves",
        (
            Step(
                "Choose processes",
                "Select a sample and check which processes represent signal and background.",
                lambda v: v.sample,
            ),
            Step(
                "Define the selection",
                "Open Cuts to set the selection for the signal and background samples.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Compare yields",
                "Use Cutflow to compare signal and background yields at each stage.",
                lambda v: v.views.button(1),
            ),
        ),
    ),
    "Systematic Sensitivity": Guide(
        1,
        "profile",
        (
            Step(
                "Choose the signal",
                "Select the signal process whose sensitivity you want to study.",
                lambda v: v.focus,
            ),
            Step(
                "Check correlations",
                "Open Sharing to review which processes share each nuisance parameter.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Inspect the null fit",
                "Open Null fit to inspect the nuisance pulls under the background hypothesis.",
                lambda v: v.views.button(4),
            ),
        ),
    ),
    "Binned Likelihood": Guide(
        1,
        "bars",
        (
            Step(
                "Set the binning",
                "In Binning, choose the observable and the bins for the likelihood.",
                lambda v: v.tabs.button(0),
            ),
            Step(
                "Inspect variations",
                "Open Shapes to check which template variations enter the fit.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Review pulls",
                "Use Pulls to identify nuisance parameters that move furthest in the fit.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Monte Carlo Statistics": Guide(
        1,
        "matrix",
        (
            Step(
                "Select templates",
                "Choose the sample whose simulated event counts you want to test.",
                lambda v: v.sample,
            ),
            Step(
                "Set a precision goal",
                "Open Precision on the right to set the target and simulation budget.",
                lambda v: v.tabs.button(0),
            ),
            Step(
                "Compare methods",
                "Use Methods to compare treatments of finite Monte Carlo statistics.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Exclusion & Limits": Guide(
        1,
        "bounds",
        (
            Step(
                "Choose a signal model",
                "Select a sample and check the signal hypothesis before computing a limit.",
                lambda v: v.sample,
            ),
            Step(
                "Set the confidence level",
                "Choose the confidence level in Limits and check the exclusion method.",
                lambda v: v.level,
            ),
            Step(
                "Read the crossing",
                "In CL curves, find where the curve crosses the exclusion threshold.",
                lambda v: v.views.button(1),
            ),
        ),
    ),
    "Observed Limits & Blinding": Guide(
        1,
        "hidden",
        (
            Step(
                "Review blinding",
                "Open Regions on the right and check which regions are blinded.",
                lambda v: v.tabs.button(0),
            ),
            Step(
                "Read expected limits",
                "Inspect the expected bands in Brazil plot while keeping the signal region blind.",
                lambda v: v.views.button(1),
            ),
            Step(
                "Inspect the release policy",
                "Review the requirements in Release. Leave all confirmations unchanged.",
                lambda v: v.tabs.button(2),
            ),
        ),
    ),
    "Global Significance": Guide(
        1,
        "distribution",
        (
            Step(
                "Define the search",
                "Choose the sample and check the search range for the global test.",
                lambda v: v.sample,
            ),
            Step(
                "Set the trial count",
                "In Run, set the number of trials and check the random seed before running.",
                lambda v: v.trials,
            ),
            Step(
                "Compare significances",
                "Use Local vs global to see how the search range affects the significance.",
                lambda v: v.views.button(0),
            ),
        ),
    ),
    "Resonance Search": Guide(
        2,
        "distribution",
        (
            Step(
                "Choose the spectrum",
                "Select a sample and check the mass units and background model.",
                lambda v: v.sample,
            ),
            Step(
                "Define the scan",
                "Open Scan to set the mass range and the widths to test.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Inspect the fit",
                "Compare the fitted peak with the spectrum and check the residuals below it.",
                lambda v: v.views.button(0),
            ),
        ),
    ),
    "Background & Signal": Guide(
        2,
        "curves",
        (
            Step(
                "Define sidebands",
                "Open Window to check the signal window and the sideband ranges.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Compare backgrounds",
                "Use Models to compare candidate backgrounds in the sidebands.",
                lambda v: v.views.button(1),
            ),
            Step(
                "Inspect extraction",
                "Open Extraction to compare the inferred signal across background models.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Line Shape & Response": Guide(
        2,
        "relation",
        (
            Step(
                "Define the line shape",
                "Open Physics to review the resonance parameters before detector effects.",
                lambda v: v.tabs.button(0),
            ),
            Step(
                "Configure the detector",
                "Open Detector to check the resolution and response settings.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Review the folding",
                "In Folding, compare the original line shape with the detector prediction.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Calibration & Unfolding": Guide(
        2,
        "heat",
        (
            Step(
                "Choose a calibration sample",
                "Select a sample and check the reconstructed and truth observables.",
                lambda v: v.sample,
            ),
            Step(
                "Inspect migrations",
                "Open Response to inspect migrations between true and reconstructed bins.",
                lambda v: v.views.button(1),
            ),
            Step(
                "Check the refolded result",
                "Use Refold to compare the refolded estimate with the measured spectrum.",
                lambda v: v.views.button(3),
            ),
        ),
    ),
    "Systematic Uncertainties": Guide(
        3,
        "statistics",
        (
            Step(
                "Choose a measurement",
                "Select the sample and review the sources included in the fit.",
                lambda v: v.sample,
            ),
            Step(
                "Inspect the pulls",
                "Open Pulls to see how the fit shifts each nuisance parameter.",
                lambda v: v.views.button(3),
            ),
            Step(
                "Review uncertainties",
                "Use Errors to compare uncertainty contributions across bins.",
                lambda v: v.views.button(5),
            ),
        ),
    ),
    "Simultaneous Fits": Guide(
        3,
        "regions",
        (
            Step(
                "Choose regions",
                "Select a sample and identify the signal, control and validation regions.",
                lambda v: v.sample,
            ),
            Step(
                "Inspect shared sources",
                "In Sources, check how systematic variations link the regions.",
                lambda v: v.tabs.button(1),
            ),
            Step(
                "Validate the fit",
                "Open Validation to compare the prediction with the validation region data.",
                lambda v: v.views.button(2),
            ),
        ),
    ),
    "Statistical Workspace": Guide(
        3,
        "matrix",
        (
            Step(
                "Inspect the model",
                "Use Edit model to review the channels, samples and nuisance parameters.",
                lambda v: v.edit,
            ),
            Step(
                "Check yields",
                "Use Yields to inspect the contributions of individual samples by channel.",
                lambda v: v.views.button(1),
            ),
            Step(
                "Review the profile",
                "Open Profile to inspect how the likelihood changes with signal strength.",
                lambda v: v.views.button(4),
            ),
        ),
    ),
    "Statistical Inference": Guide(
        3,
        "bounds",
        (
            Step(
                "Choose the workspace",
                "Select a statistical model and check the data access status.",
                lambda v: v.sample,
            ),
            Step(
                "Choose a test point",
                "Set the signal strength to test without changing the blinding state.",
                lambda v: v.probe,
            ),
            Step(
                "Inspect limits",
                "Open Limits to review the expected median and uncertainty bands.",
                lambda v: v.views.button(1),
            ),
        ),
    ),
    "Mass Scan": Guide(
        4,
        "curves",
        (
            Step(
                "Choose a model",
                "Select a model and check the available mass grid.",
                lambda v: v.sample,
            ),
            Step(
                "Set the scan spacing",
                "Choose the stride through the mass grid, then check the range and trial count.",
                lambda v: v.stride,
            ),
            Step(
                "Check the search effect",
                "Compare the local and global results in Significance.",
                lambda v: v.views.button(1),
            ),
        ),
    ),
    "Signal Morphing": Guide(
        4,
        "adaptive",
        (
            Step(
                "Inspect the grid",
                "Open Grid to identify anchor templates and independent validation masses.",
                lambda v: v.views.button(5),
            ),
            Step(
                "Choose a mass",
                "Select a mass inside the anchor range to inspect the interpolated shape.",
                lambda v: v.mass,
            ),
            Step(
                "Validate the prediction",
                "Open Holdout to compare the prediction with the withheld template.",
                lambda v: v.views.button(3),
            ),
        ),
    ),
}
