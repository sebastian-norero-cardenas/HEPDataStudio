# SPDX-License-Identifier: GPL-3.0-only
"""Local study library, comparisons and entry points into the suite editors."""


from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QSpinBox,
    QWidget,
)

from . import suite_data as data
from . import suite_inputs as inputs
from .center import Legend, Mark, Metric, Title, ViewTab
from .constraint_ui import free, small, wrap
from .inspector import Inspector, ToolRow, disclosure
from .style import LAV, MINT, SUB, TEXT, btn, font, label, line, stack, symbol
from .suite_chart import Chart
from .suite_dialogs import ERRORS, CompareDialog, MapDialog, combo, status


class SuitePanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.bases = [None, None]
        self.library = [[], []]
        self.settings = [[], []]
        self.focus_ids = [[], []]
        self.active = [0, 0]
        self.mode = 0
        self.study = None
        self.selected = [25, 52]
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        main, self.col = stack(True, 18, 13)
        row.addWidget(main, 1)
        col = self.col
        head, h = stack(False, 0, 10)
        h.addWidget(Mark(21))
        names, labels = stack(True, 0, 1)
        self.title = Title("Suite studies")
        self.subtitle = free(label("", 12, SUB))
        labels.addWidget(self.title)
        labels.addWidget(self.subtitle)
        h.addWidget(names, 1)
        self.back = btn(
            " Back", "left", "Resume the previous editor   ·   Esc", "border", 31, 14
        )
        self.back.clicked.connect(window.exit_focus)
        self.compare = btn(
            " Compare", "match", "Compare hypotheses and inspect rows", "action", 32, 17
        )
        self.compare.clicked.connect(self.compare_studies)
        h.addWidget(self.compare)
        h.addWidget(self.back)
        col.addWidget(head)
        tabs, h = stack(False, 3, 4, "viewStrip")
        self.cases = QButtonGroup(self)
        for i, (name, key, tint) in enumerate(
            [
                ("HCS   /   Dimuons", "distribution", "#5ee5ca"),
                ("HDMS   /   Dark matter", "decision", "#c0a5ff"),
            ]
        ):
            b = ViewTab(name, 21, size=34, key=key, tint=tint)
            self.cases.addButton(b, i)
            h.addWidget(b, 1)
        self.cases.idClicked.connect(self.switch)
        col.addWidget(tabs)
        cards, h = stack(False, 0, 9)
        self.summary = [Metric() for _ in range(3)]
        for card in self.summary:
            h.addWidget(card, 1)
        col.addWidget(cards)
        panel, p = stack(True, (15, 10, 15, 7), 4, "card")
        head, h = stack(False, 0, 6)
        self.heading = free(label("", 16, TEXT, True, -0.25))
        h.addWidget(self.heading, 1)
        self.plot = Chart()
        self.grid = btn("", "grid", "Toggle grid lines", "tiny", 29, 16)
        self.grid.setCheckable(True)
        self.grid.setChecked(True)
        self.grid.toggled.connect(self.plot.set_grid)
        self.guide = btn(
            "", "target", "Highlight the selected bin or scan point", "tiny", 29, 16
        )
        self.guide.setCheckable(True)
        self.guide.setChecked(True)
        self.guide.toggled.connect(self.plot.set_guide)
        h.addWidget(self.grid)
        h.addWidget(self.guide)
        p.addWidget(head)
        self.legend = Legend()
        p.addWidget(self.legend)
        self.plot.inspected.connect(self.inspect)
        p.addWidget(self.plot, 1)
        p.addWidget(self.plot.bar)
        p.addWidget(line())
        controls, h = stack(False, (0, 5, 0, 3), 6)
        self.prev = btn("", "left", "Previous record", "border", 29, 14)
        self.next = btn("", "right", "Next record", "border", 29, 14)
        self.prev.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        self.index_label = label("Bin", 12, SUB, True)
        self.seek = QSpinBox()
        self.seek.setObjectName("recordNumber")
        self.seek.setAccessibleName("Selected bin or row")
        self.seek.setToolTip("Enter the one-based bin or row number")
        self.seek.setKeyboardTracking(False)
        self.seek.setButtonSymbols(QSpinBox.NoButtons)
        self.seek.setAlignment(Qt.AlignCenter)
        self.seek.setFixedSize(49, 29)
        self.seek.valueChanged.connect(lambda n: self.inspect(n - 1))
        self.index_total = label("", 12, SUB)
        h.addWidget(symbol("target", MINT, 18))
        text, t = stack(True, 0, 3)
        self.compact_readout = False
        self.focus = free(label("", 13, TEXT, True))
        self.extra = free(label("", 12, SUB))
        t.addWidget(self.focus)
        t.addWidget(self.extra)
        h.addWidget(text, 1)
        for item in (
            self.prev,
            self.index_label,
            self.seek,
            self.index_total,
            self.next,
        ):
            h.addWidget(item)
        p.addWidget(controls)
        col.addWidget(panel, 1)
        self.hint = free(label("", 12, SUB))
        col.addWidget(self.hint)
        self.side = Inspector(21)
        self.side.set_panel_width(302)
        row.addWidget(self.side)
        scroll = self.side.scroller()
        right, r = stack(True, (13, 9, 12, 9), 6)
        scroll.setWidget(right)
        bar, h = stack(False, 0, 6)
        self.kind = small("REFERENCE")
        h.addWidget(self.kind)
        h.addStretch()
        self.import_btn = btn(" Import", "plus", "Import a new study", "border", 29, 16)
        self.import_btn.clicked.connect(self.import_study)
        h.addWidget(self.import_btn)
        r.addWidget(bar)
        self.pick = combo()
        self.pick.activated.connect(self.choose)
        r.addWidget(self.pick)
        self.warning = wrap()
        self.warning.hide()
        r.addWidget(self.warning)
        r.addSpacing(1)
        controls, c = stack(True, (10, 6, 10, 9), 5, "card")
        row, h = stack(False, 0, 2)
        self.cut_name = free(label("", 13, TEXT, True))
        h.addWidget(self.cut_name, 1)
        self.reset = btn("", "reset", "Reset selection", size=27, isize=16)
        self.reset.clicked.connect(self.defaults)
        h.addWidget(self.reset)
        c.addWidget(row)
        self.pt = QButtonGroup(self)
        self.hcs, h = stack(False, 0, 4)
        for value in data.THRESHOLDS:
            b = btn(str(value), kind="tiny")
            b.setAccessibleName(f"Minimum muon pT above {value} GeV")
            b.setToolTip(f"Both muons must have pT > {value} GeV")
            b.setCheckable(True)
            b.setStyleSheet("padding:0")
            self.pt.addButton(b, value)
            h.addWidget(b, 1)
        self.pt.button(20).setChecked(True)
        self.pt.idClicked.connect(self.refresh)
        c.addWidget(self.hcs)
        self.hdms, limits = stack(True, 0, 6)
        self.rules = []
        for letter, name in zip("ABC", data.RULES, strict=True):
            b = btn(f"{letter}    {name}", kind="tiny")
            b.setCheckable(True)
            b.setChecked(True)
            b.setStyleSheet("text-align:left;padding:0 12px")
            b.clicked.connect(self.refresh)
            self.rules.append(b)
            limits.addWidget(b)
        self.expr = label("", 13, LAV, True)
        limits.addWidget(self.expr)
        limits.addWidget(
            wrap("All active limits must pass. Unequal SI amplitudes require review.")
        )
        c.addWidget(self.hdms)
        r.addWidget(controls)
        self.details, info = disclosure(
            r, "Study details", "info", "#81c8ff", pad=(8, 6, 8, 8)
        )
        self.file = wrap("", TEXT)
        self.file.setFont(self.heading.font())
        self.note = wrap()
        info.addWidget(self.file)
        info.addWidget(self.note)
        self.stages, flow = stack(True, 0, 6)
        flow.addWidget(
            wrap("Both muons must pass the threshold. Cumulative counts after each cut")
        )
        self.flow = []
        for j in range(4):
            slot, h = stack(False, 0, 3)
            k = free(label("", 12, SUB))
            v = label("", 13, TEXT, True)
            h.addWidget(k, 1)
            h.addWidget(v)
            self.flow.append((k, v))
            flow.addWidget(slot)
        info.addWidget(self.stages)
        self.run = btn(" Run local checks", "guide", kind="border", size=33)
        self.run.setEnabled(False)
        self.run.setToolTip("For source checks see the repository test instructions.")
        info.addWidget(self.run)
        self.info = wrap(
            "Run both studies in separate sessions. Save reports and captures locally."
        )
        info.addWidget(self.info)
        r.addWidget(line())
        row, h = stack(False, (6, 0, 4, 0), 4)
        h.addWidget(small("ANALYSIS TOOLS"))
        h.addStretch()
        self.search = btn("", "zoom", "Find a tool   ·   Ctrl+K", size=26, isize=16)
        self.search.clicked.connect(window.find_tool)
        h.addWidget(self.search)
        r.addWidget(row)
        self.make_tools(r)
        r.addStretch()
        footer, f = stack(True, (13, 0, 13, 11), 7)
        f.addWidget(line())
        self.open = btn(
            " Open analysis", "right", "Create a new editable study", "primary", 38
        )
        self.open.clicked.connect(self.mount)
        f.addWidget(self.open)
        self.review = btn(
            " Review && export",
            "results",
            "Open the applied study in Results Studio",
            "border",
            35,
        )
        self.review.clicked.connect(lambda: self.mount() and window.page(20))
        f.addWidget(self.review)
        self.side.form.addWidget(footer)

    def make_tools(self, layout):
        self.weighted = ToolRow(
            " Weighted events",
            "statistics",
            "Compare signed weights, spectra and uncertainties",
            tint="#66ddca",
        )
        self.weighted.clicked.connect(self.show_weights)
        self.scales = ToolRow(
            " Systematics",
            "heat",
            "Scale variations and statistical errors",
            tint="#70decb",
        )
        self.scales.clicked.connect(self.show_scales)
        self.replicas = ToolRow(
            " PDF replicas",
            "statistics",
            "Replica ensembles, correlations and scale overlays",
            tint="#71baff",
        )
        self.replicas.clicked.connect(self.show_replicas)
        self.ratios = ToolRow(
            " Efficiencies && ratios",
            "curves",
            "Cut scan, differential spectra and shared-event ratios",
            tint="#ffc478",
        )
        self.ratios.clicked.connect(self.show_ratios)
        self.cutflow = ToolRow(
            " Cutflow Studio",
            "filter",
            "Build and compare ordered event selections",
            tint="#fe90ad",
        )
        self.cutflow.clicked.connect(self.show_cutflow)
        self.diagnostics = ToolRow(
            " Cut Diagnostics",
            "bars",
            "N−1, cut correlations and exclusive failures",
            tint="#75e0c4",
        )
        self.diagnostics.clicked.connect(self.show_diagnostics)
        self.signals = ToolRow(
            " Signal && Background",
            "curves",
            "Compare independent samples and alternative signals",
            tint="#ffc174",
        )
        self.signals.clicked.connect(self.show_signals)
        self.reach = ToolRow(
            " Systematic Sensitivity",
            "curves",
            "Profile Gaussian rate uncertainties",
            tint="#64e6cb",
        )
        self.reach.clicked.connect(self.show_reach)
        self.binned = ToolRow(
            " Binned Likelihood",
            "bars",
            "Fit correlated shape and rate responses",
            tint="#c4a5ff",
        )
        self.binned.clicked.connect(self.show_binned)
        self.mc = ToolRow(
            " Monte Carlo Statistics",
            "bars",
            "Profile finite background MC",
            tint="#64e6cb",
        )
        self.mc.clicked.connect(self.show_mc)
        self.limits = ToolRow(
            " Exclusion && Limits",
            "curves",
            "Expected signal and cross-section limits",
            tint="#ffc174",
        )
        self.limits.clicked.connect(self.show_limits)
        self.observed = ToolRow(
            " Observed Limits && Blinding",
            "bars",
            "Region assignments and observed inference",
            tint="#c4a5ff",
        )
        self.observed.clicked.connect(self.show_observed)
        self.lee = ToolRow(
            " Global Significance",
            "curves",
            "Correlated look-elsewhere correction",
            tint="#ff94b2",
        )
        self.lee.clicked.connect(self.show_lee)
        self.resonance = ToolRow(
            " Resonance Search",
            "curves",
            "Fit a mass spectrum and scan mass and width",
            tint="#61e2cd",
        )
        self.resonance.clicked.connect(self.show_resonance)
        self.continuum = ToolRow(
            " Background && Signal",
            "bars",
            "Compare continua and extract a resonance",
            tint="#ffbe75",
        )
        self.continuum.clicked.connect(self.show_continuum)
        self.lineshape = ToolRow(
            " Line Shape && Response",
            "curves",
            "Fold radiation and detector response",
            tint="#8bc4ff",
        )
        self.lineshape.clicked.connect(self.show_lineshape)
        self.unfold = ToolRow(
            " Calibration && Unfolding",
            "distribution",
            "Inspect linked events and unfold measured spectra",
            tint="#f093bd",
        )
        self.unfold.clicked.connect(self.show_unfold)
        self.systematics = ToolRow(
            " Nuisance Fit && Unfolding",
            "bars",
            "Calibrate nuisance parameters and propagate them through the unfolding",
            tint="#71d9e9",
        )
        self.systematics.clicked.connect(self.show_systematics)
        self.joint = ToolRow(
            " Simultaneous Fits",
            "curves",
            "Joint signal and control fit with a held-out validation region",
            tint="#faac75",
        )
        self.joint.clicked.connect(self.show_joint)
        self.builder = ToolRow(
            " Statistical Workspace",
            "regions",
            "Build, fit and export a pyhf workspace",
            tint="#89e4bf",
        )
        self.builder.clicked.connect(self.show_builder)
        self.inference_studio = ToolRow(
            " Statistical Inference",
            "bounds",
            "Asymptotic and toy checks on a multi-channel model",
            tint="#c6a4ff",
        )
        self.inference_studio.clicked.connect(self.show_inference)
        self.mass_studio = ToolRow(
            " Mass Scan && Global Inference",
            "statistics",
            "Brazil bands and correlated discovery trials",
            tint="#74dcd0",
        )
        self.mass_studio.clicked.connect(self.show_mass)
        self.morph_studio = ToolRow(
            " Signal Morphing",
            "curves",
            "Validate signal templates and refine a mass grid",
            tint="#ffb785",
        )
        self.morph_studio.clicked.connect(self.show_morph)
        common = (self.mass_studio, self.morph_studio)
        entries = (
            (
                "Events & cuts",
                "filter",
                "#5ee5ca",
                (
                    self.weighted,
                    self.scales,
                    self.replicas,
                    self.ratios,
                    self.cutflow,
                    self.diagnostics,
                ),
            ),
            (
                "Sensitivity & limits",
                "bounds",
                "#ffb873",
                (
                    self.signals,
                    self.reach,
                    self.binned,
                    self.mc,
                    self.limits,
                    self.observed,
                    self.lee,
                ),
            ),
            (
                "Resonance models",
                "distribution",
                "#ff94ae",
                (self.resonance, self.continuum, self.lineshape, self.unfold),
            ),
            (
                "Fits & inference",
                "statistics",
                "#b5a2ff",
                (self.systematics, self.joint, self.builder, self.inference_studio),
            ),
            ("Mass scans", "curves", "#76c9ff", common),
        )
        self.members = tuple(row[-1] for row in entries)
        self.tools = tuple(button for group in self.members for button in group)
        self.shared_group = self.members.index(common)
        self.tool_groups = []
        self.group_for = {}
        self.last_group = [0, self.shared_group]
        container, sections = stack(True, 0, 2)
        layout.addWidget(container)
        for idx, (title, key, tint, buttons) in enumerate(entries):
            head, group = disclosure(
                sections, title, key, tint, len(buttons), gap=0, pad=(6, 2, 6, 4)
            )
            self.tool_groups.append(head)
            head.clicked[bool].connect(
                lambda on, j=idx: self.select_group(j if on else None, True)
            )
            for button in buttons:
                self.group_for[button] = idx
                group.addWidget(button)

    def select_group(self, idx, reveal=False):
        self.last_group[self.mode] = idx
        for j, head in enumerate(self.tool_groups):
            head.setChecked(j == idx)
        if reveal and idx is not None:
            # Wait for Qt to lay out the newly visible rows before scrolling.
            QTimer.singleShot(0, self, lambda: self.reveal_group(idx))

    def reveal_group(self, idx):
        if self.last_group[self.mode] != idx:
            return
        scroll = self.side.area
        row = self.tool_groups[idx]
        pos = row.mapTo(scroll.widget(), row.rect().topLeft()).y()
        last = self.members[idx][-1]
        bottom = last.mapTo(scroll.widget(), last.rect().bottomLeft()).y() + 6
        bar = scroll.verticalScrollBar()
        bar.setValue(min(pos, max(bar.value(), bottom - scroll.viewport().height())))

    def reveal_tool(self, target):
        idx = self.group_for[target]
        if self.mode and idx != self.shared_group:
            self.switch(0)
        self.side.header.setChecked(False)
        self.select_group(idx)
        self.side.area.ensureWidgetVisible(target, 0, 12)
        QTimer.singleShot(
            0, self, lambda: self.side.area.ensureWidgetVisible(target, 0, 12)
        )

    @staticmethod
    def display(source, idx):
        return (
            "Reference   ·   " if source.reference else f"{idx:02d}   ·   "
        ) + source.title

    @staticmethod
    def index_for(pool, source):
        return next(
            (
                j
                for j, item in enumerate(pool)
                if source is item
                or (
                    item.reference == source.reference
                    and item.title == source.title
                    and item.mapping == source.mapping
                    and item.files == source.files
                )
            ),
            len(pool),
        )

    def register(self, source, setting=None):
        m = source.mode
        index = self.index_for(self.library[m], source)
        if index == len(self.library[m]):
            self.library[m].append(source)
            self.settings[m].append(source.default)
            self.focus_ids[m].append(52 if m and source.reference else 0 if m else 25)
        if setting is not None:
            self.settings[m][index] = setting
        return index

    def import_study(self):
        m = self.mode
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import HDMS analysis.json" if m else "Import dimuon events",
            "",
            "HDMS (analysis.json)"
            if m
            else "Tables (*.csv *.tsv *.txt);;All files (*)",
        )
        if not path:
            return
        try:
            if m:
                source = inputs.dark_input(path)
            else:
                dialog = MapDialog(self, path)
                try:
                    if not dialog.exec():
                        return
                    source = dialog.source
                finally:
                    dialog.deleteLater()
            source.run(source.default)
            self.choose(self.register(source))
        except ERRORS as exc:
            status(self.warning, "Import cancelled. " + str(exc), True)
            self.warning.show()
            self.side.area.verticalScrollBar().setValue(0)

    def show_morph(self):
        from .morph_ui import launch

        launch(self, self.hint)

    def show_mass(self):
        from .mass_ui import launch

        launch(self, self.hint)

    def show_inference(self):
        from .hypothesis_ui import launch

        launch(self, self.hint)

    def show_builder(self):
        from .workspace_ui import launch

        launch(self, self.hint)

    def show_joint(self):
        from .joint_ui import launch

        launch(self, self.hint)

    def show_systematics(self):
        from .systematic_ui import launch

        launch(self, self.hint)

    def show_unfold(self):
        from .unfold_ui import launch

        launch(self, self.hint)

    def show_lineshape(self):
        from .line_ui import launch

        launch(self, self.hint)

    def show_continuum(self):
        from .continuum_ui import launch

        launch(self, self.hint)

    def show_resonance(self):
        from .resonance_ui import launch

        launch(self, self.hint)

    def show_lee(self):
        from .lee_ui import launch

        launch(self, self.hint)

    def show_observed(self):
        from .observed_ui import launch

        launch(self, self.hint)

    def show_limits(self):
        from .limit_ui import launch

        launch(self, self.hint)

    def show_mc(self):
        from .mc_ui import launch

        launch(self, self.hint)

    def show_binned(self):
        from .binned_ui import launch

        launch(self, self.hint)

    def show_reach(self):
        from .reach_ui import launch

        launch(self, self.hint)

    def show_signals(self):
        from .signal_ui import launch

        launch(self, self.hint)

    def show_diagnostics(self):
        from .diagnostics_ui import launch

        launch(self, self.hint)

    def show_cutflow(self):
        from .cutflow_ui import launch

        launch(self, self.hint)

    def show_ratios(self):
        from .ratio_ui import launch

        launch(self, self.hint)

    def show_replicas(self):
        from .replica_ui import launch

        launch(self, self.hint)

    def show_scales(self):
        from .scale_ui import launch

        launch(self, self.hint)

    def show_weights(self):
        from .suite_compare import Comparison
        from .weight_ui import launch

        source = self.library[0][self.active[0]]
        pt = self.settings[0][self.active[0]]
        pair = Comparison(source, 20, source, pt if pt != 20 else 30)
        launch(self, pair, self.hint, initial=0 if len(source.mapping) == 6 else 1)

    def compare_studies(self):
        d = CompareDialog(self)
        try:
            if d.exec() and d.target:
                for item in d.pool:
                    self.register(item)
                index = self.register(d.target.source, d.target.setting)
                if d.target_index is not None:
                    self.focus_ids[self.mode][index] = d.target_index
                self.choose(index)
        finally:
            d.deleteLater()

    def defaults(self):
        m = self.mode
        a = self.active[m]
        source = self.library[m][a]
        self.settings[m][a] = source.default
        self.focus_ids[m][a] = 52 if m and source.reference else 0 if m else 25
        self.choose(a)

    def switch(self, mode):
        self.mode = mode
        self.cases.button(mode).setChecked(True)
        self.hcs.setVisible(mode == 0)
        self.hdms.setVisible(mode == 1)
        self.stages.setVisible(mode == 0)
        self.cut_name.setText(
            "Direct detection  ·  SI" if mode else "Muon pT cut  ·  GeV"
        )
        self.side.header.describe(
            21, "Dark matter" if mode else "Dimuons"
        )
        for i, head in enumerate(self.tool_groups):
            head.setVisible(mode == 0 or i == self.shared_group)
        self.select_group(self.last_group[mode])
        if not self.library[mode] or self.bases[mode] is None:
            source = inputs.reference(mode)
            if not self.library[mode]:
                self.register(source)
            else:
                self.library[mode][0] = source
        self.choose(self.active[mode])

    def choose(self, index):
        m = self.mode
        self.active[m] = index
        source = self.library[m][index]
        self.bases[m] = source.base
        self.warning.hide()
        self.kind.setText("REFERENCE" if source.reference else "IMPORTED")
        self.pick.clear()
        self.pick.addItems(
            [
                src.title if src.reference else self.display(src, j)
                for j, src in enumerate(self.library[m])
            ]
        )
        self.pick.setCurrentIndex(index)
        self.selected[m] = self.focus_ids[m][index]
        value = self.settings[m][index]
        if m:
            for j, button in enumerate(self.rules):
                active = j < len(source.names)
                button.setVisible(active)
                if active:
                    button.setText("ABC"[j] + "    " + source.names[j])
                    button.setAccessibleName(button.text())
                    button.setToolTip(source.names[j])
                button.setChecked(active and "ABC"[j] in value)
        else:
            self.pt.button(value).setChecked(True)
        self.side.area.verticalScrollBar().setValue(0)
        self.refresh()

    def refresh(self, *_):
        m = self.mode
        self.open.setEnabled(False)
        self.review.setEnabled(False)
        self.study = None
        self.details.count = ""
        self.details.update()
        try:
            key = "".join(
                k for k, b in zip("ABC", self.rules, strict=True) if b.isChecked()
            )
            if m and not key:
                self.sender().setChecked(True)
                self.refresh()
                self.hint.setText("Keep at least one limit active.")
                return
            pt = self.pt.checkedId()
            src = self.library[m][self.active[m]]
            value = key if m else pt
            s, r = src.run(value)
            self.settings[m][self.active[m]] = value
        except (OSError, KeyError, ValueError, TypeError) as exc:
            self.hint.setText(str(exc))
            self.hint.setToolTip(str(exc))
            return
        self.study, self.r = s, r
        self.details.setText("Study details" if m else "Selection")
        self.details.setAccessibleName(self.details.text())
        self.details.count = (
            f"{len(s.ids) / s.src.size:.1%}" if not m and s.src.size else ""
        )
        self.details.setToolTip(
            "Share of all pairs passing the selection. Open for cut counts and local checks."
            if not m
            else "Source, selection and local checks"
        )
        self.details.update()
        self.open.setEnabled(bool(len(s.ids)))
        self.review.setEnabled(bool(len(s.ids)))
        if not m:
            self.subtitle.setText("HEP Collider Studio   ·   " + src.title)
            weighted = bool(s.distribution.weight)
            self.file.setText("Dimuon spectrum")
            self.note.setText(
                (
                    f"{s.src.size:,} pairs   ·   Direct weights\nΣw = {sum(a.info['sumw'] for a in r.samples):.7g}"
                    + (" pb" if src.weight_unit == "pb" else "")
                )
                if weighted
                else f"{s.src.size:,} pairs   ·   Unweighted\n1 GeV bins   ·   66 < mμμ < 116 GeV"
            )
            self.heading.setText(
                "Dimuon mass   ·   Event counts"
                if weighted
                else "Dimuon invariant mass"
            )
            self.legend.assign(
                (
                    ("■", "Low recoil < 20 GeV", "#4cdac6"),
                    ("■", "High recoil ≥ 20 GeV", "#ad94ff"),
                )
            )
            self.open.setText(" Open in Distributions")
            self.hint.setText("Select a mass interval to inspect both recoil groups.")
            if weighted:
                self.hint.setText(
                    "Counts shown here. Open Weighted events for signed yields and errors."
                )
            self.bins = data.recoil_counts(r)
            if not len(s.ids):
                self.hint.setText(
                    "No events pass. Compare selections or lower the threshold."
                )
            cards = [
                ("Selected", len(s.ids)),
                ("Low recoil", int(self.bins[0].sum())),
                ("High recoil", int(self.bins[1].sum())),
            ]
            colors = ("#81bffd", "#4cdac6", "#ad94ff")
            for i, (text, (k, v)) in enumerate(
                zip(
                    (
                        f"pT min > {pt} GeV",
                        "max |η| < 2.4",
                        "mμμ > 66 GeV",
                        "mμμ < 116 GeV",
                    ),
                    self.flow,
                    strict=True,
                )
            ):
                k.setText(text)
                v.setText(f"{len(s.src.select(s.cuts[: i + 1])):,}")
        else:
            self.subtitle.setText("HEP Dark Matter Studio   ·   " + src.title)
            self.file.setText(
                "ZpPortal  ·  SI limits" if src.reference else "Direct detection  ·  SI"
            )
            self.axis = "gZp" if s.decisions.py == "input.gZp" else "Ωh²"
            self.note.setText(
                f"{s.src.size:,} rows   ·   {len(src.names)} SI limits only\nThermal cap   ·   Ωh² reference 0.12"
            )
            self.heading.setText(
                "ZpPortal   ·   Direct detection"
                if src.reference
                else f"Direct detection   /   Mass vs {self.axis}"
            )
            self.legend.assign(
                (
                    ("●", "Pass", "#4cdac6"),
                    ("✕", "Fail", "#ff779c"),
                    ("◇", "Review", "#f8bf72"),
                )
            )
            self.open.setText(" Open in Decisions")
            self.expr.setText(s.decisions.expression)
            self.hint.setText("Select a scan point to inspect each individual limit.")
            cards = list(zip(("Pass", "Fail", "Review"), r.summary, strict=True))
            colors = ("#4cdac6", "#ff779c", "#f8bf72")
        keys = ("check", "close", "robust") if m else ("filter", "hist", "hist")
        for j, (tile, (title, n), tint) in enumerate(
            zip(self.summary, cards, colors, strict=True)
        ):
            source = m or not j
            tile.assign(
                title,
                n,
                s.src.size if source else len(s.ids),
                "source" if source else "selected",
                keys[j],
                tint,
            )
        self.subtitle.setToolTip(self.subtitle.text())
        self.index_label.setText("Row" if m else "Bin")
        self.seek.blockSignals(True)
        self.seek.setRange(1, s.src.size if m else 50)
        self.seek.blockSignals(False)
        self.index_total.setText(f"/ {self.seek.maximum():,}")
        self.seek.setFixedWidth(max(43, 24 + 8 * len(str(self.seek.maximum()))))
        self.plot.assign(m, r, self.selected[m])
        self.inspect(self.selected[m])

    def step(self, k):
        if self.study:
            self.inspect(
                (self.selected[self.mode] + k)
                % (self.study.src.size if self.mode else 50)
            )

    def inspect(self, i):
        if not self.study:
            return
        r = self.r
        self.selected[self.mode] = self.plot.index = i
        self.focus_ids[self.mode][self.active[self.mode]] = i
        self.seek.blockSignals(True)
        self.seek.setValue(i + 1)
        self.seek.blockSignals(False)
        self.plot.update()
        if self.mode:
            names = ("Pass", "Fail", "Review")
            sep = "  ·  " if self.compact_readout else "    ·    "
            coords = [
                f"{r.x[i]:.9g} GeV",
                f"{self.axis} = {r.y[i]:.6g}",
                names[r.joint[i]],
            ]
            if not self.compact_readout:
                coords.insert(0, f"Row {i + 1}")
            self.focus.setText(sep.join(coords))
            self.extra.setText(
                ("  /  " if self.compact_readout else "     /     ").join(
                    f"{k}   {names[v.state[i]]}"
                    + ("  (off)" if k not in r.used else "")
                    for k, v in r.results.items()
                )
            )
        else:
            a, b = self.bins[:, i]
            self.focus.setText(f"{i + 66} ≤ mμμ < {i + 67} GeV    ·    {a + b:,} pairs")
            self.extra.setText(f"Low recoil   {a:,}      /      High recoil   {b:,}")
        self.focus.setToolTip(self.focus.text())
        self.extra.setToolTip(self.extra.text())

    def mount(self):
        if self.study is None or not len(self.study.ids):
            return False
        self.w.leave_results()
        self.w.add_study(self.study)
        if self.mode:
            self.w.decisions.select(self.selected[1])
        self.study = None
        return True

    def resizeEvent(self, event):
        self.side.set_panel_width(259 if self.width() < 1000 else 302)
        compact = self.width() < 1000
        if compact != self.compact_readout:
            self.compact_readout = compact
            self.focus.setFont(font(12 if compact else 13, True))
            self.extra.setFont(font(11 if compact else 12))
            self.inspect(self.selected[self.mode])
        pad = 11 if self.height() < 710 else 18
        self.col.setContentsMargins(pad, pad, pad, pad)
        self.col.setSpacing(6 if self.height() < 710 else 10)
        for tile in self.summary:
            tile.setFixedHeight(59 if self.height() < 710 else 81)
