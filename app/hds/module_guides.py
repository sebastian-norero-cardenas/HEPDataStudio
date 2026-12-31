# SPDX-License-Identifier: GPL-3.0-only
# Original teaching prose is available separately under CC BY 4.0. See LICENSING.md.
"""Read-only walkthroughs. Each step points to an existing control without activating it."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtWidgets import QWidget


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    target: Callable[[QWidget], QWidget]


# Keys are the stable page IDs used by the main window and inspectors.
GUIDES = {
    21: (
        Step(
            "Choose a study",
            "Choose HCS for dimuons or HDMS for dark matter. Check the reference on the right.",
            lambda w: w.suite.pick,
        ),
        Step(
            "Inspect the sample",
            "Set the muon threshold or the detection limit. Select a bin or a point to see its details.",
            lambda w: w.suite.plot,
        ),
        Step(
            "Review the selection",
            "Check the selected sample and settings in Review & export before sharing the study.",
            lambda w: w.suite.review,
        ),
    ),
    20: (
        Step(
            "Check the source",
            "Select the study to publish. Confirm its name and the active selection in Overview.",
            lambda w: w.results.study,
        ),
        Step(
            "Review the contents",
            "Use Summary for descriptive statistics. Return to Overview to export the applied analysis.",
            lambda w: w.results.views.buttons()[1],
        ),
        Step(
            "Keep a portable copy",
            "Choose Portable ZIP to save a bundle. Use Open result to check it in another session.",
            lambda w: w.results.zip,
        ),
    ),
    1: (
        Step(
            "Check your sample",
            "Check the source and row count. Use All rows or Selected to set the table scope.",
            lambda w: w.desk.scope,
        ),
        Step(
            "Find an event",
            "Pick a field and a search rule. Enter a value to find matching rows in this table.",
            lambda w: w.desk.search,
        ),
        Step(
            "Check the selection",
            "Open Summary to check the sample. Use Add filter to restrict the analysis itself.",
            lambda w: w.desk.summary,
        ),
    ),
    2: (
        Step(
            "Find a field",
            "Search by column name. Clear the search to return to the full source schema.",
            lambda w: w.profile_filter,
        ),
        Step(
            "Check column types",
            "Filter by type to find numeric fields. Check the units and range before plotting.",
            lambda w: w.profile_kind,
        ),
        Step(
            "Review missing values",
            "Compare valid and missing counts in the source. Check suspect rows in Data Studio.",
            lambda w: w.tables[1],
        ),
    ),
    7: (
        Step(
            "Choose two sources",
            "Assign datasets A and B. Check that the identifiers use compatible types and units.",
            lambda w: w.match.boxes[0],
        ),
        Step(
            "Define the match",
            "Pair the key fields and set the expected cardinality. Check for duplicate keys.",
            lambda w: w.match.rule,
        ),
        Step(
            "Audit the pairs",
            "Inspect A only, B only and Issues. Choose the output rows before using Build study.",
            lambda w: w.match.build,
        ),
    ),
    6: (
        Step(
            "Name a quantity",
            "Click New to open the editor. Enter a unique column name and a unit label.",
            lambda w: w.obs.new,
        ),
        Step(
            "Build the expression",
            "Use a template or insert columns and functions. Check the live preview before Apply. Resume a draft with Edit.",
            lambda w: w.obs.edit_button if w.obs.edit_button.isVisible() else w.obs.new,
        ),
        Step(
            "Inspect invalid rows",
            "Check Issues for undefined values. Compare the new quantity with a reference field.",
            lambda w: w.obs.modes[2],
        ),
    ),
    8: (
        Step(
            "Choose a region",
            "Pick an existing region or choose New. Give separate selections distinct names.",
            lambda w: w.regions.choice,
        ),
        Step(
            "Define the cuts",
            "Use Add cut for each condition. Check operators, thresholds and units on the projection.",
            lambda w: w.regions.plus,
        ),
        Step(
            "Check accepted events",
            "Check Records and the surviving count before choosing Use selection.",
            lambda w: w.regions.use,
        ),
    ),
    11: (
        Step(
            "Define the sample",
            "Choose the observable and weights. Check the fit range, bin edges and error model.",
            lambda w: w.stats.x,
        ),
        Step(
            "Fit the model",
            "Under Fit model, change Data only to reveal the fit options. Choose the method and CI. "
            "Use Edit parameters… for starting values and bounds, then click Run fit.",
            lambda w: w.stats.model,
        ),
        Step(
            "Check the fit",
            "Inspect residuals and correlations. Open Derived quantities, choose Presets or enter a formula, then click Add.",
            lambda w: w.stats.derived if w.stats.derived.isVisible() else w.stats.model,
        ),
    ),
    12: (
        Step(
            "Choose parameters",
            "Start with a fitted model. Choose the parameters to scan and check any auxiliary inputs.",
            lambda w: w.inference.x,
        ),
        Step(
            "Set the scan",
            "Set the mesh and range. Record the seed if using toys, then choose Run scan.",
            lambda w: w.inference.run,
        ),
        Step(
            "Inspect the profile",
            "Check whether the confidence region reaches an edge. Widen the scan if needed.",
            lambda w: w.inference.canvas,
        ),
    ),
    13: (
        Step(
            "Choose a limit",
            "Select a library constraint or import a CSV. Check the observable, units and valid range.",
            lambda w: w.constraints.add,
        ),
        Step(
            "Compare with the limit",
            "Inspect Ratio to see where the prediction crosses the limit. Check the test direction.",
            lambda w: w.constraints.pages.buttons()[1],
        ),
        Step(
            "Check coverage",
            "Use Records to distinguish points outside the test range from points that pass.",
            lambda w: w.constraints.pages.buttons()[-1],
        ),
    ),
    5: (
        Step(
            "Choose variables",
            "Use Edit to select scan parameters. Check for nonpositive values before using log scales.",
            lambda w: w.scans.edit,
        ),
        Step(
            "Select a range",
            "Set bounds in the original units. Check how many points remain after each restriction.",
            lambda w: w.scans.add,
        ),
        Step(
            "Inspect a pair",
            "Compare the point cloud and density. Check individual parameter values in All rows.",
            lambda w: w.scans.table_btn,
        ),
    ),
    15: (
        Step(
            "Set the objective",
            "Choose a strategy and the scenario to refine. Inspect the frontier on the map.",
            lambda w: w.adaptive.strategy,
        ),
        Step(
            "Allocate the budget",
            "Adjust the proposed batch size. Check Budget and Coverage for gaps in the plan.",
            lambda w: w.adaptive.slider,
        ),
        Step(
            "Review the queue",
            "Check the candidate coordinates in Queue. Import responses only after evaluating them.",
            lambda w: w.adaptive.pages.buttons()[2],
        ),
    ),
    16: (
        Step(
            "Select a round",
            "Choose the campaign round. Confirm the input plan and inspect the pending count.",
            lambda w: w.campaign.rounds,
        ),
        Step(
            "Collect responses",
            "Use Pending CSV for outstanding points. Keep their identifiers when importing responses.",
            lambda w: w.campaign.attach,
        ),
        Step(
            "Decide whether to continue",
            "Inspect Progress against the goal. Check the Ledger before creating another round.",
            lambda w: w.campaign.pages.buttons()[1],
        ),
    ),
    14: (
        Step(
            "Check the baseline",
            "Confirm the constraints and select the uncertainty groups to vary together.",
            lambda w: w.robust.mode,
        ),
        Step(
            "Explore scenarios",
            "Set the size of each variation. Use Bands to see the resulting range of predictions.",
            lambda w: w.robust.pages.buttons()[1],
        ),
        Step(
            "Explain a change",
            "Inspect Drivers and Compare. Trace a changed classification back to its source row.",
            lambda w: w.robust.pages.buttons()[2],
        ),
    ),
    19: (
        Step(
            "Assemble the rules",
            "Start from Constraints or add a limit. Check which quantity each rule tests.",
            lambda w: w.decisions.sync,
        ),
        Step(
            "Combine tests",
            "Enter a logic expression using rule IDs. Check the parentheses, then choose Apply.",
            lambda w: w.decisions.expr,
        ),
        Step(
            "Audit the decision",
            "Inspect the Logic tree and Records. Separate missing evidence from failed tests.",
            lambda w: w.decisions.views.buttons()[2],
        ),
    ),
    0: (
        Step(
            "Map the axes",
            "Choose X and Y under Mapping. Use a third field for color if it helps reveal structure.",
            lambda w: w.combos[0],
        ),
        Step(
            "Isolate a region",
            "Use Add filter to restrict the sample. Check the fraction that survives.",
            lambda w: w.add,
        ),
        Step(
            "Inspect an event",
            "Click a point to inspect its source row. Check for omitted points when using log axes.",
            lambda w: w.canvas,
        ),
    ),
    3: (
        Step(
            "Choose an observable",
            "Select a numeric column. Check its units and the range of the current selection.",
            lambda w: w.hist_settings.field,
        ),
        Step(
            "Define the bins",
            "Open Histogram binning in Distribution. Check the width and range, then choose Apply bins.",
            lambda w: w.hist_settings.bins,
        ),
        Step(
            "Inspect the tails",
            "Click a bar to inspect rows. Ctrl + click combines bins. After a cut, use Show empty bins or change Excluded events.",
            lambda w: w.histogram.canvas,
        ),
    ),
    4: (
        Step(
            "Add a series",
            "Choose Add series and map X and Y. Repeat for each curve using compatible units.",
            lambda w: w.curves.add,
        ),
        Step(
            "Compare with a reference",
            "Enable Ratio and choose the reference series. Check the shared X range.",
            lambda w: w.curves.ratio,
        ),
        Step(
            "Review the curves",
            "Inspect values and gaps in the comparison. Save the project to retain the series.",
            lambda w: w.curves.save_btn,
        ),
    ),
    17: (
        Step(
            "Choose a variable",
            "Pick the observable and sample. Check the selection and any weights in use.",
            lambda w: w.distributions.obs,
        ),
        Step(
            "Compare samples",
            "Use Split by for groups in this file. Compare studies overlays another compatible file.",
            lambda w: w.distributions.controls["split"],
        ),
        Step(
            "Examine the tails",
            "Compare CDF and Tail at a threshold. Check how much weight lies beyond it.",
            lambda w: w.distributions.views.buttons()[3],
        ),
    ),
    18: (
        Step(
            "Map two quantities",
            "Select the input fields under Mapping. Check axis units and any log scales.",
            lambda w: w.relations.controls["x"],
        ),
        Step(
            "Choose the representation",
            "Use Scatter for points. For Errors or Band, check the uncertainty fields and bounds.",
            lambda w: w.relations.views.buttons()[2],
        ),
        Step(
            "Review the visible sample",
            "Compare Selected, Drawable and Displayed. Check omissions before opening Plot Studio.",
            lambda w: w.relations.design,
        ),
    ),
    9: (
        Step(
            "Set the output size",
            "Choose a preset under Style. Check the final dimensions and point size.",
            lambda w: w.studio.tabs[0],
        ),
        Step(
            "Label the figure",
            "Use Text to name the axes and units. Check the legend and any reference guides.",
            lambda w: w.studio.tabs[1],
        ),
        Step(
            "Inspect the layout",
            "Check the preview for overlap. Save the editable project before exporting the figure.",
            lambda w: w.studio.save,
        ),
    ),
    10: (
        Step(
            "Assemble a page",
            "Choose the page layout and add plots. Select a panel to adjust its title.",
            lambda w: w.composer.add,
        ),
        Step(
            "Align the panels",
            "Check that quantities and units match before sharing axes. Review the common legend.",
            lambda w: w.composer.share_x,
        ),
        Step(
            "Check the final page",
            "Review panel letters, titles and margins. Save the composition before exporting.",
            lambda w: w.composer.save,
        ),
    ),
}

WELCOME = (
    Step(
        "Choose a first view",
        "Choose a view on the right. Data Studio is a good starting point for an unfamiliar file.",
        lambda w: w.welcome.choices.button(1),
    ),
    Step(
        "Open your data",
        "Choose Open or drop a table, .hds project or .zip result here. Import options lets you check table types.",
        lambda w: w.welcome.drop,
    ),
    Step(
        "Explore with an example",
        "Try an example without a file. Use Guide or F1 inside each module for the next steps.",
        lambda w: w.welcome.examples[0],
    ),
)
