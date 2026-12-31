# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path

from . import tutorial, reference
from .readouts import ReadoutLabel, StatusLabel

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
)

from . import (
    adaptive_io,
    campaign_io,
    constraint_io,
    decision_io,
    distribution_io,
    profile,
    profile_io,
    relationship_io,
    robust_io,
)
from . import results as publications
from .adaptive_ui import Adaptive
from .campaign_ui import CampaignPanel
from .center import Mark, Title
from .composer_examples import EXAMPLES as COMPOSITIONS
from .composer_io import detach, export_composition, save_composition, snapshot
from .composer_ui import Composer
from .composition import Composition
from .constraint_ui import Constraints
from .curve_plot import save_curves
from .curve_ui import Curves
from .curves import demo
from .recent_studies import remember, FILTERS, PROJECTS
from .data import EXAMPLE_INFO, EXAMPLES, Study, load
from .decision_ui import Panel as DecisionPanel
from .descriptive import Summary
from .distribution_ui import DistributionPanel
from .export import export
from .expressions import dimuon_example
from .expressions import example as observables_example
from .figure_tools import FigureTools
from .hist_ui import Histogram, Mapping
from .import_ui import Review
from .ingest import load_table
from .inspector import Inspector, disclosure
from .match_io import export_match, save_match
from .match_ui import MatchView
from .matching import Recipe
from .matching import demo as match_example
from .navigation import Navigation
from .observable_plot import export_observables
from .observable_ui import Observables
from .plot import Canvas
from .profile_ui import Inference
from .project import read_project, save_project, save_scan
from .region_io import export_regions, save_regions
from .region_ui import RegionView
from .regions import example as region_example
from .relationship_ui import RelationshipPanel
from .result_context import describe, pending
from .result_ui import ResultsPanel
from .robust_ui import Robustness
from .scan_io import export_scan
from .scan_ui import ScanView
from .scans import example as scan_example
from .spectrum import default_spec, dimuon, measure
from .stat_io import QuantityError, save_statistics, validate_quantities
from .stat_ui import Statistics
from .statistics import example as stat_example
from .studio_data import prepare
from .studio_examples import example as print_example
from .studio_io import OpenFigure, export_studio, save_studio
from .studio_spec import default as plot_defaults
from .studio_ui import Studio
from .style import (
    LAV,
    MINT,
    MUTE,
    SUB,
    TEXT,
    Combo,
    btn,
    font,
    icon,
    label,
    line,
    stack,
    symbol,
)
from .table_data import save_table
from .table_ui import Desk
from .widgets import FilterDialog, Legend, Records, excluded_rows


class Reader(QThread):
    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path
        self.result = self.error = None

    def run(self):
        try:

            def check():
                if self.isInterruptionRequested():
                    raise InterruptedError

            self.result = Study(
                load_table(self.path, check=check)
                if EXAMPLES not in self.path.resolve().parents
                else load(self.path)
            )
        except Exception as exc:  # noqa: BLE001 - relay read errors to the GUI
            self.error = str(exc)


from .study_actions import StudyActions, signature
from . import study_io


class Window(StudyActions):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("HEP Data Studio   /   HDS-1.0.0")
        self.setMinimumSize(900, 600)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1480, area.width() - 32), min(920, area.height() - 70))
        self.setAcceptDrops(True)
        self.studies = []
        self.s = None
        self.loading = None
        self.queue = []
        self.syncing = False
        self.scatter_dirty = False
        self._bindings = {}
        self._scroll = {}
        self._inspected = {}
        self.immersive = False
        self.centered = None
        self.directory = str(Path.home())
        base, layout = stack()
        self.setCentralWidget(base)
        content, h = stack(False)
        layout.addWidget(content, 1)
        self.header(h)
        self.work = QStackedWidget()
        workspace, flow = stack()
        flow.addWidget(self.work, 1)
        h.addWidget(workspace, 1)
        self.editor, h = stack(False)
        self.work.addWidget(self.editor)
        self.main = QStackedWidget()
        from .welcome import NextSteps

        self.next_steps = NextSteps(self)
        center, column = stack()
        column.addWidget(self.next_steps)
        column.addWidget(self.main, 1)
        h.addWidget(center, 1)
        self.main.currentChanged.connect(self.next_steps.sync)
        self.build_side(h)
        self.main.currentChanged.connect(self.sync_inspector)
        self.build_figure()
        self.build_tables()
        self.histogram = Histogram()
        self.main.addWidget(self.histogram)
        self.histogram.edit_bins.connect(self.hist_settings.edit)
        self.histogram.controls = FigureTools(self.histogram.canvas, "hist", self.change_histogram)
        self.canvas.controls = FigureTools(self.canvas, "scatter", self.redraw)
        self.canvas.hds_kind = "scatter"
        self.histogram.canvas.hds_kind = "hist"
        self.mode.idClicked.connect(lambda _: self.canvas.controls.stop())
        for panel in (self.histogram.controls, self.canvas.controls):
            self.plot_forms.addWidget(panel)
            panel.hide()
        self.histogram.add_cuts.connect(self.apply_interval)
        self.histogram.expand.connect(self.focus_plot)
        self.histogram.open_record.connect(self.go_to_point)
        self.curves = Curves(self.samples.menu())
        self.curves.study_list = lambda: [
            (s, self.sources.itemText(i))
            for i, s in enumerate(self.studies)
            if s.y is not None
        ]
        self.curves.open_record.connect(self.locate_curve)
        self.curves.save_btn.clicked.connect(self.save_comparison)
        self.curves.load_btn.clicked.connect(self.open_comparison)
        self.main.addWidget(self.curves)
        self.scans = ScanView(self.samples.menu())
        self.main.addWidget(self.scans)
        self.scans.sources.currentIndexChanged.connect(self.switch_scan)
        self.scans.close_btn.clicked.connect(self.close_study)
        self.scans.cuts_changed.connect(self.scan_cuts)
        self.scans.inspect_row.connect(self.focus_row)
        self.scans.locate.connect(self.locate_scan)
        self.scans.edit_cut.connect(self.edit_filter)
        self.scans.open.clicked.connect(self.open_comparison)
        self.scans.save.clicked.connect(self.save_comparison)
        self.obs = Observables(self.samples.menu())
        self.main.addWidget(self.obs)
        self.obs.sources.currentIndexChanged.connect(self.switch_obs)
        self.obs.traces = lambda: self.curves.board.series
        self.obs.close_btn.clicked.connect(self.close_study)
        self.obs.save.clicked.connect(self.save_comparison)
        self.obs.open.clicked.connect(self.open_comparison)
        self.obs.changed.connect(self.update_observables)
        self.obs.filter.clicked.connect(self.observable_filters)
        self.obs.locate.connect(self.locate_scan)
        self.obs.use.connect(self.use_observable)
        self.match = MatchView(self.samples.menu())
        self.main.addWidget(self.match)
        self.match.create.connect(self.add_study)
        self.match.open_csv.connect(self.pick_match)
        self.match.open.clicked.connect(self.open_comparison)
        self.match.save.clicked.connect(self.save_comparison)
        self.regions = RegionView(self.samples.menu())
        self.main.addWidget(self.regions)
        self.regions.sources.currentIndexChanged.connect(self.switch_region)
        self.regions.create.connect(self.add_study)
        self.regions.close_btn.clicked.connect(self.close_study)
        self.regions.open.clicked.connect(self.open_comparison)
        self.regions.save.clicked.connect(self.save_comparison)
        self.studio = Studio(self.samples.menu())
        self.main.addWidget(self.studio)
        self.studio.back.connect(self.page)
        self.studio.open.clicked.connect(self.open_comparison)
        self.studio.save.clicked.connect(self.save_comparison)
        self.composer = Composer(self.samples.menu())
        self.main.addWidget(self.composer)
        self.composer.open.clicked.connect(self.open_comparison)
        self.composer.save.clicked.connect(self.save_comparison)
        self.compose_btn = btn(
            " Compose",
            "composer",
            "Send a copy to Figure Composer",
            "action",
            29,
            15,
            MINT,
        )
        self.studio.return_btn.parentWidget().layout().insertWidget(3, self.compose_btn)
        menu = QMenu(self.compose_btn)
        for name, op in [
            ("Add as new panel", "add"),
            ("Replace selected panel", "replace"),
            ("Start new page", "new"),
        ]:
            menu.addAction(name).triggered[bool].connect(lambda _, a=op: self.send_plot(a))
        self.compose_btn.setMenu(menu)
        self.stats = Statistics(self.samples.menu())
        self.main.addWidget(self.stats)
        self.stats.open.clicked.connect(self.open_comparison)
        self.stats.save.clicked.connect(self.save_comparison)
        self.stats.design.connect(self.open_studio)
        self.stats.reload_source.connect(self.switch_statistics)
        self.inference = Inference(self.samples.menu())
        self.main.addWidget(self.inference)
        self.inference.open.clicked.connect(self.open_comparison)
        self.inference.publish.clicked.connect(lambda: self.open_studio())
        self.inference.save.clicked.connect(self.save_comparison)
        self.inference.stats.connect(lambda: self.page(11))
        self.inference.changed_source.connect(self.switch_inference)
        self.main.currentChanged.connect(
            lambda i: self.inference.stop() if i != 12 else None
        )
        self.constraints = Constraints(self.samples.menu())
        self.main.addWidget(self.constraints)
        self.constraints.open.clicked.connect(self.open_comparison)
        self.constraints.save.clicked.connect(self.save_comparison)
        self.constraints.publish.connect(lambda: self.open_studio())
        self.constraints.locate.connect(self.locate_scan)
        self.constraints.create.connect(self.add_study)
        self.constraints.sources.currentIndexChanged.connect(self.switch_constraints)
        self.robust = Robustness(self.samples.menu())
        self.main.addWidget(self.robust)
        self.robust.open.clicked.connect(self.open_comparison)
        self.robust.save.clicked.connect(self.save_comparison)
        self.robust.configure.clicked.connect(lambda: self.page(13))
        self.robust.create.connect(self.add_study)
        self.robust.locate.connect(self.locate_scan)
        self.robust.sources.currentIndexChanged.connect(self.switch_robustness)
        self.adaptive = Adaptive(self.samples.menu())
        self.main.addWidget(self.adaptive)
        self.adaptive.open.clicked.connect(self.open_comparison)
        self.adaptive.save.clicked.connect(self.save_comparison)
        self.adaptive.configure.clicked.connect(lambda: self.page(14))
        self.adaptive.create.connect(self.add_study)
        self.adaptive.locate.connect(self.locate_scan)
        self.adaptive.sources.currentIndexChanged.connect(self.switch_adaptive)
        self.campaign = CampaignPanel(self.samples.menu())
        self.main.addWidget(self.campaign)
        self.campaign.open.clicked.connect(self.open_comparison)
        self.campaign.save.clicked.connect(self.save_comparison)
        self.campaign.configure.connect(lambda: self.page(15))
        self.campaign.create.connect(self.add_study)
        self.campaign.sources.currentIndexChanged.connect(self.switch_campaign)
        self.distributions = DistributionPanel(self.samples.menu())
        self.main.addWidget(self.distributions)
        self.distributions.switch.connect(self.switch_distribution)
        self.distributions.open.clicked.connect(self.open_comparison)
        self.distributions.save.clicked.connect(self.save_comparison)
        self.distributions.table.clicked.connect(lambda: self.page(1))
        self.distributions.cut.clicked.connect(self.new_filter)
        self.relations = RelationshipPanel(self.samples.menu())
        self.main.addWidget(self.relations)
        self.relations.switch.connect(self.switch_relationship)
        self.relations.open.clicked.connect(self.open_comparison)
        self.relations.save.clicked.connect(self.save_comparison)
        self.relations.table.clicked.connect(lambda: self.page(1))
        self.relations.cut.clicked.connect(self.new_filter)
        self.relations.design.clicked.connect(lambda: self.page(9))
        self.relations.locate.connect(self.locate_scan)
        self.decisions = DecisionPanel(self.samples.menu())
        self.main.addWidget(self.decisions)
        self.decisions.switch.connect(self.switch_decision)
        self.decisions.open.clicked.connect(self.open_comparison)
        self.decisions.save.clicked.connect(self.save_comparison)
        self.decisions.table_btn.clicked.connect(lambda: self.page(1))
        self.decisions.cut.clicked.connect(self.new_filter)
        self.decisions.create.connect(self.add_study)
        self.decisions.locate.connect(self.locate_scan)
        self.status(layout)
        self.results = ResultsPanel(self)
        self.work.addWidget(self.results)
        self.suite = None
        self.welcome = None
        from .module_help import ModuleGuide

        self.guide = ModuleGuide(self)
        flow.insertWidget(0, self.guide)
        self.nav.start.clicked.connect(self.show_welcome)
        self.work.currentChanged.connect(self.restore_center)
        self.main.currentChanged.connect(self.restore_center)
        self.main.currentChanged.connect(self.leave_results)
        self.main.currentChanged.connect(self.page_hint)
        self.decisions.message.connect(self.state.setText)
        self.relations.message.connect(self.state.setText)
        self.distributions.message.connect(self.state.setText)
        self.campaign.message.connect(self.state.setText)
        self.adaptive.message.connect(self.state.setText)
        self.robust.message.connect(self.state.setText)
        self.constraints.message.connect(self.state.setText)
        self.inference.message.connect(self.state.setText)
        self.stats.message.connect(self.state.setText)
        self.composer.message.connect(self.state.setText)
        self.studio.message.connect(self.state.setText)
        self.regions.message.connect(self.state.setText)
        self.match.message.connect(self.state.setText)
        self.obs.feedback.connect(self.state.setText)
        self.scans.error.connect(self.state.setText)
        self.scans.hover.connect(self.xy.setText)
        self.curves.info.connect(self.state.setText)
        self.histogram.hover.connect(self.xy.setText)
        for key, action in [
            ("Ctrl+Home", self.show_welcome),
            ("Ctrl+Shift+B", lambda: self.navigate(21)),
            ("Ctrl+Shift+U", lambda: self.navigate(20)),
            ("Ctrl+Shift+S", lambda: self.results.save_zip()),
            ("Ctrl+B", self.nav.pin.click),
            ("Ctrl+J", self.toggle_inspector),
            ("Ctrl+Shift+M", lambda: self.current_inspector().header.theme.click()),
            ("Ctrl+K", self.find_tool),
            ("Ctrl+O", self.open_dialog),
            ("Ctrl+I", lambda: self.staged("Import")),
            ("Ctrl+F", self.find_data),
            ("Ctrl+E", self.save),
            ("Ctrl+S", self.save_shortcut),
            ("Ctrl+Alt+S", self.table_snapshot),
            ("Ctrl+Shift+O", self.open_comparison),
            (
                "Ctrl+D",
                lambda: (
                    self.curves.design.click()
                    if self.main.currentIndex() == 4
                    else None
                ),
            ),
            ("Ctrl+W", self.close_study),
            ("Ctrl+1", lambda: self.navigate(0)),
            ("Ctrl+2", lambda: self.navigate(1)),
            ("Ctrl+3", lambda: self.navigate(2)),
            ("Ctrl+4", lambda: self.navigate(3)),
            ("Ctrl+5", lambda: self.navigate(4)),
            ("Ctrl+6", lambda: self.navigate(5)),
            ("Ctrl+7", lambda: self.navigate(6)),
            ("Ctrl+8", lambda: self.navigate(7)),
            ("Ctrl+9", lambda: self.navigate(8)),
            ("Ctrl+Shift+E", lambda: self.navigate(19)),
            ("Ctrl+Shift+L", lambda: self.navigate(18)),
            ("Ctrl+Shift+D", lambda: self.navigate(17)),
            ("Ctrl+Shift+G", lambda: self.navigate(16)),
            ("Ctrl+Shift+A", lambda: self.navigate(15)),
            ("Ctrl+Shift+R", lambda: self.navigate(14)),
            ("Ctrl+Shift+C", lambda: self.navigate(13)),
            ("Ctrl+Shift+I", lambda: self.navigate(12)),
            ("Ctrl+Shift+T", lambda: self.navigate(11)),
            ("Ctrl+Shift+F", lambda: self.navigate(10)),
            ("Ctrl+0", lambda: self.navigate(9)),
            (
                "Ctrl+Z",
                lambda: (
                    self.scans.undo_cuts()
                    if self.main.currentIndex() == 5
                    else self.studio.undo()
                    if self.main.currentIndex() == 9
                    else self.composer.undo()
                    if self.main.currentIndex() == 10
                    else self.undo_filter_change()
                ),
            ),
            ("Ctrl+L", self.new_filter),
            ("Home", self.home),
            ("Escape", self.exit_focus),
            ("F1", self.guide_btn.click),
            ("Shift+F1", self.support),
            ("F10", self.toggle_center),
            ("F11", self.focus_plot),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda k=key, fn=action: self.dispatch(k, fn))

    def dispatch(self, key, action):
        if key == "Ctrl+Z" and isinstance(QApplication.focusWidget(), QLineEdit):
            # Editors with no undo stack must not undo an unrelated data operation.
            return
        if key in ("F1", "Shift+F1", "Ctrl+Shift+M"):
            action()
            return
        if key == "Escape" and self.guide_btn.isChecked() and self.centered is None:
            self.guide.close_guide()
            return
        if self.centered is not None and key in ("Escape", "Ctrl+B", "Ctrl+J", "F11"):
            self.restore_center()
            if key == "Escape":
                return
        if self.in_welcome():
            if key == "Escape":
                if self.welcome.resume.isVisible():
                    self.leave_welcome()
                return
            if (
                key
                not in (
                    "Ctrl+Home",
                    "Ctrl+K",
                    "Ctrl+O",
                    "Ctrl+Shift+O",
                    "Ctrl+I",
                    "Ctrl+B",
                    "Ctrl+J",
                    "F10",
                    "Ctrl+Shift+B",
                    "Ctrl+Shift+U",
                )
                and key not in self.welcome_keys
            ):
                return
        if self.in_suite():
            if key in ("Ctrl+W", "Ctrl+Z", "Home"):
                return
            if key in ("Ctrl+L", "F11", "Ctrl+F"):
                if self.s is not None:
                    self.leave_results()
                elif not self.suite.mount():
                    return
        action()

    def header(self, layout):
        from .navigation import KEYS

        self.welcome_keys = set(KEYS)
        self.nav = Navigation()
        layout.addWidget(self.nav)
        self.nav.search.clicked.connect(self.find_tool)
        self.tabs = self.nav.tabs
        self.tabs.idClicked.connect(self.navigate)
        if not reference.enabled():
            self.tabs.button(21).setEnabled(False)
            self.tabs.button(21).setToolTip("Requires separate HCS and HDMS reference files")
        self.open_button = self.nav.files
        self.export_button = self.nav.export
        self.open_button.clicked.connect(self.open_dialog)
        self.export_button.clicked.connect(self.save)
        self.nav.pin.clicked.connect(
            lambda: self.nav.adapt(self.width(), self.height())
        )

    def status(self, layout):
        foot, h = stack(False, (21, 0, 22, 0), 10)
        foot.setFixedHeight(30)
        foot.setObjectName("workspaceStatus")
        layout.addWidget(foot)
        h.addWidget(label("●", 11, MINT))
        self.state = StatusLabel(11, SUB)
        self.state.setText("Ready")
        self.state.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        h.addWidget(self.state, 1)
        self.undo_filters = btn(" Undo", "reset", "Undo last filter change   ·   Ctrl+Z", "tiny", 24, 14)
        self.undo_filters.clicked.connect(self.undo_filter_change)
        self.undo_filters.hide()
        h.addWidget(self.undo_filters)
        self.study_badge = btn(" Save study…", "save", "Save study", "tiny", 24, 14)
        self.study_badge.clicked.connect(self.save_badge)
        self.study_badge.hide()
        h.addWidget(self.study_badge)
        self.study_timer = QTimer(self)
        self.study_timer.timeout.connect(self.update_study_badge)
        self.study_timer.start(350)
        self.stop_reader = btn(
            " Cancel import", "close", "Cancel this batch", size=26, isize=14, color=LAV
        )
        self.stop_reader.clicked.connect(self.cancel_import)
        self.stop_reader.hide()
        h.addWidget(self.stop_reader)
        self.xy = label("", 11, SUB)
        h.addWidget(self.xy)
        self.guide_btn = btn(" Guide   F1", "help", "Guide   ·   F1", "tiny", 24, 15)
        self.guide_btn.setCheckable(True)
        h.addWidget(self.guide_btn)
        self.center_btn = btn(
            "Center   F10", "expand", "Hide both sidebars   ·   F10", "tiny", 24, 14
        )
        self.center_btn.setCheckable(True)
        self.center_btn.clicked.connect(self.toggle_center)
        h.addWidget(self.center_btn)
        h.addSpacing(3)
        self.about_btn = btn("About  ·  1.0.0", None, "About HEP Data Studio and help", "tiny", 24)
        self.about_btn.clicked.connect(lambda: self.support("About"))
        h.addWidget(self.about_btn)

    def support(self, tab="Quick start"):
        from .support import Support
        panel = Support(self, tab)
        panel.exec()
        panel.deleteLater()

    def page_hint(self, page):
        from .inspector import PAGES
        if page in PAGES:
            self.state.setText(PAGES[page][0] + "   ·   F1 for the guide   ·   Ctrl+K to find a tool")

    def sync_inspector(self, page):
        if 0 <= page <= 3:
            self.side.context(page)

    def current_inspector(self):
        if self.work.currentWidget() is not self.editor:
            side = self.work.currentWidget().side
        else:
            side = (
                self.side
                if self.main.currentIndex() < 4
                else self.main.currentWidget().side
            )
        return side

    def toggle_center(self):
        if self.centered is not None:
            self.restore_center()
            return
        self.centered = self.current_inspector()
        self.next_steps.sync()
        self.centered.suspend(True)
        self.nav.hide()
        self.center_btn.setChecked(True)
        self.center_btn.setText("Restore   F10")
        self.center_btn.setToolTip("Restore both sidebars   ·   F10 or Esc")
        self.center_btn.setAccessibleName("Restore both sidebars")
        self.center_btn.setIcon(icon("collapse", LAV, 14))

    def restore_center(self, *_):
        if self.centered is None:
            return
        previous, self.centered = self.centered, None
        previous.suspend(False)
        self.next_steps.sync()
        self.nav.show()
        self.nav.adapt(self.width(), self.height())
        self.center_btn.setChecked(False)
        self.center_btn.setText("Center   F10")
        self.center_btn.setToolTip("Hide both sidebars   ·   F10")
        self.center_btn.setAccessibleName("Hide both sidebars")
        self.center_btn.setIcon(icon("expand", SUB, 14))

    def toggle_inspector(self):
        side = self.current_inspector()
        if side.isVisible():
            side.header.click()
            side.header.setFocus(Qt.ShortcutFocusReason)

    def build_side(self, h):
        self.side = Inspector(0)
        outer = self.side.form
        self.side.set_panel_width(288)
        h.addWidget(self.side)
        scroll = QScrollArea()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        inner, l = stack(True, (20, 18, 20, 14), 10)
        scroll.setWidget(inner)
        self.side_content = l
        self.side_scroll = scroll
        row, r = stack(False, 0, 4)
        r.addWidget(label("STUDY", 11, MUTE, True, 1.4))
        r.addStretch()
        from .discovery import ExamplesButton
        self.samples = btn(
            " Examples", "library", "Browse examples by task or physics topic", "quiet", 28, 15,
            factory=ExamplesButton,
        )
        menu = self.samples.catalog
        menu.browse.connect(self.browse_examples)
        menu.begin("Generated examples")
        for index, (title, detail, _, _) in enumerate(tutorial.OPTIONS):
            action = menu.addAction(icon("table", MINT), title + "   ·   " + detail)
            action.triggered[bool].connect(lambda _, i=index: self.add_study(tutorial.study(i)))
        menu.addAction(icon("statistics", MINT), "Toy dimuon fit").triggered.connect(
            lambda: self.add_study(tutorial.study(0, 11))
        )
        if reference.enabled():
            self.reference_menu(menu)
        r.addWidget(self.samples)
        l.addWidget(row)
        row, r = stack(False, 0, 5)
        self.sources = Combo()
        self.sources.setFixedHeight(40)
        self.sources.currentIndexChanged.connect(self.choose)
        r.addWidget(self.sources, 1)
        self.close_button = btn(
            "", "close", "Close this study   ·   Ctrl+W", size=26, isize=16
        )
        self.close_button.clicked.connect(self.close_study)
        r.addWidget(self.close_button)
        l.addWidget(row)
        self.details = label("", 12, SUB)
        l.addWidget(self.details)
        self.revision_tools, rr = stack(False, 0, 6)
        for mode, pic in (("Reload", "reset"), ("Replace", "swap")):
            b = btn(
                " " + mode,
                pic,
                mode + " this source after reviewing the new data",
                "border",
                32,
                14,
            )
            b.clicked[bool].connect(lambda _, k=mode: self.staged(k))
            rr.addWidget(b, 1)
        l.addWidget(self.revision_tools)
        l.addWidget(line())
        self.scatter_settings, fields = stack(True, 0, 4)
        self.swap = btn("", "swap", "Swap X and Y", size=27, isize=16)
        self.swap.clicked.connect(self.swap_axes)
        self.map_header, mapping = disclosure(
            fields, "Mapping", "axes", "#75d7ff", opened=True, gap=9, action=self.swap
        )
        self.hist_settings = Mapping()
        self.hist_settings.changed.connect(self.change_histogram)
        self.hist_settings.hide()
        l.addWidget(self.scatter_settings)
        l.addWidget(self.hist_settings)

        self.combos = []
        self.logs = []
        for j, key in enumerate(["X", "Y", "Color"]):
            box, r = stack(False, 0, 9)
            if j < 2:
                tag = label(key, 14, LAV if j == 0 else MINT, True)
                tag.setAlignment(Qt.AlignCenter)
                tag.setFixedWidth(19)
            else:
                tag = symbol("hue", size=19)
            r.addWidget(tag)
            c = Combo()
            c.setAccessibleName(key)
            c.currentIndexChanged.connect(self.mapping)
            self.combos.append(c)
            r.addWidget(c, 1)
            if j < 2:
                b = btn(
                    "Log", hint="Logarithmic " + key + " axis", kind="tiny", size=35
                )
                b.setCheckable(True)
                b.setFixedWidth(45)
                b.clicked.connect(self.mapping)
                self.logs.append(b)
                r.addWidget(b)
            mapping.addWidget(box)
        row, r = stack(False, (1, 5, 0, 2), 12)
        r.addWidget(label("Point size", 12, SUB))
        self.dots = QSlider(Qt.Horizontal)
        self.dots.setAccessibleName("Scatter point size")
        self.dots.setRange(1, 7)
        self.dots.setValue(3)
        self.dots.setToolTip("Marker size")
        self.dots.valueChanged.connect(self.update_size)
        r.addWidget(self.dots, 1)
        self.size_label = label("3", 12, TEXT, True)
        r.addWidget(self.size_label)
        mapping.addWidget(row)
        self.filter_header, filters = disclosure(
            l, "Filters", "filter", "#d8a0fb", opened=True
        )
        self.clear = btn("Clear all", hint="Remove all filters", size=27)
        self.clear.clicked.connect(self.clear_filters)

        block, self.filters = stack(True, 0, 7)
        self.filter_box = block
        self.add = btn(
            " Add filter",
            "plus",
            "Add a numeric filter   ·   Ctrl+L",
            "action",
            36,
            16,
            LAV,
        )
        self.add.clicked.connect(self.new_filter)
        actions, buttons = stack(False, 0, 5)
        buttons.addWidget(self.add, 1)
        buttons.addWidget(self.clear)
        filters.addWidget(actions)
        filters.addWidget(block)
        self.row_style, display = stack(False, 0, 6)
        display.addWidget(label("Excluded rows", 12, SUB))
        self.row_choice = excluded_rows()
        display.addWidget(self.row_choice, 1)
        self.row_style.hide()
        filters.addWidget(self.row_style)
        self.plot_slot, self.plot_forms = stack(True, 0, 0)
        self.plot_slot.hide()
        l.addWidget(self.plot_slot)
        self.inspector, inspect = stack(True, (12, 8, 10, 12), 8, "pill")
        r = QHBoxLayout()
        self.point_id = label("", 12, TEXT, True)
        r.addWidget(symbol("target", LAV, 16))
        r.addWidget(self.point_id)
        r.addStretch()
        close = btn("", "close", "Clear inspected row", size=24, isize=15)
        close.clicked.connect(self.unfocus)
        r.addWidget(close)
        inspect.addLayout(r)
        self.point_values = []
        for j, key in enumerate(("X", "Y", "C")):
            wrapper, h2 = stack(False, 0, 8)
            h2.addWidget(label(key, 12, [LAV, MINT, "#ffc884"][j], True))
            value = label("", 12, TEXT)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            h2.addWidget(value, 1)
            inspect.addWidget(wrapper)
            self.point_values.append((wrapper, value))
        inspect.addWidget(line())
        self.cut_point = btn(
            " Filter from this row",
            "filter",
            kind="action",
            size=29,
            isize=14,
            color=LAV,
        )
        self.cut_point.clicked.connect(lambda: self.edit_filter(None, True))
        inspect.addWidget(self.cut_point)
        l.addWidget(self.inspector)
        l.addStretch()
        footer, fl = stack(True, (20, 0, 20, 19), 9)
        outer.addWidget(footer)
        fl.addWidget(line())
        fl.addSpacing(7)
        r = QHBoxLayout()
        r.addWidget(label("SELECTION", 11, MUTE, True, 1.3))
        r.addStretch()
        self.pct = label("100%", 12, MINT, True)
        r.addWidget(self.pct)
        fl.addLayout(r)
        r = QHBoxLayout()
        r.setAlignment(Qt.AlignLeft | Qt.AlignBaseline)
        self.selected = label("", 24, TEXT, True, -0.75)
        self.total = label("", 13, SUB)
        r.addWidget(self.selected, 0, Qt.AlignBaseline)
        r.addWidget(self.total, 0, Qt.AlignBaseline)
        fl.addLayout(r)
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setRange(0, 10000)
        self.meter.setFixedHeight(5)
        fl.addWidget(self.meter)

    def build_figure(self):
        root, self.body = stack(True, (20, 18, 20, 0), 12)
        self.main.addWidget(root)
        card, l = stack(True, (15, 13, 15, 10), 6, "card")
        self.body.addWidget(card, 1)
        row, r = stack(False, (6, 0, 0, 0), 13)
        l.addWidget(row)
        r.addWidget(Mark(0))
        box, t = stack(True, 0, 2)
        self.title = Title("")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        t.addWidget(self.title)
        self.subtitle = ReadoutLabel(12, SUB)
        self.subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        t.addWidget(self.subtitle)
        r.addWidget(box, 1)
        self.legend = Legend()
        r.addWidget(self.legend)
        r.addSpacing(7)
        tool, bar = stack(False, 4, 3, "tool")
        self.tools = {}
        for key, pic, tip in [
            (
                "pick",
                "pointer",
                "Inspect a point. Click again to cycle over coincidences.",
            ),
            ("pan", "pan", "Pan by dragging. Scroll to zoom in either mode."),
            ("reset", "reset", "Fit axes   ·   Home"),
            ("grid", "grid", "Show or hide the grid"),
            ("expand", "expand", "Focus on the plot   ·   F11"),
        ]:
            if key in ("reset", "expand"):
                sep = line(True)
                sep.setFixedHeight(18)
                bar.addWidget(sep)
            b = btn("", pic, tip, size=30, isize=16)
            self.tools[key] = b
            b.setCheckable(key in ("pick", "pan", "grid"))
            bar.addWidget(b)
        self.mode = QButtonGroup(self)
        self.mode.addButton(self.tools["pick"], 0)
        self.mode.addButton(self.tools["pan"], 1)
        self.tools["pick"].setChecked(True)
        r.addWidget(tool)
        self.canvas = Canvas()
        self.canvas.picked.connect(self.focus_row)
        self.canvas.moved.connect(lambda text: self.xy.setText(text))
        self.canvas.set_mode("pick")
        self.mode.idClicked.connect(
            lambda i: self.canvas.set_mode("pan" if i else "pick")
        )
        self.tools["reset"].clicked.connect(self.canvas.home)
        self.tools["grid"].clicked.connect(self.toggle_grid)
        self.tools["expand"].clicked.connect(self.focus_plot)
        l.addSpacing(6)
        from .figure_view import save_as, save_button
        self.save_figure = save_button(lambda: save_as(self.canvas, self.canvas.figure), compact=True)
        bar.addWidget(self.save_figure)
        l.addWidget(self.canvas, 1)
        self.tray, tl = stack(True, (9, 0, 9, 7), 0, "card")
        self.body.addWidget(self.tray)
        row, r = stack(False, (9, 0, 3, 0), 9)
        row.setFixedHeight(43)
        r.addWidget(symbol("table", SUB, 16))
        r.addWidget(label("Data preview", 13, TEXT, True))
        self.row_label = label("", 12, LAV)
        r.addWidget(self.row_label)
        r.addStretch()
        full = btn(
            "Full table", "arrow", "Open the full table   ·   Ctrl+2", size=28, isize=15
        )
        full.clicked.connect(lambda: self.page(1))
        r.addWidget(full)
        self.collapse = btn("", "down", "Toggle preview", size=28, isize=17)
        self.collapse.clicked.connect(self.toggle_preview)
        r.addWidget(self.collapse)
        tl.addWidget(row)
        self.preview = Records()
        self.preview.focused.connect(self.focus_row)
        tl.addWidget(self.preview, 1)

    def build_tables(self):
        self.desk = Desk(self)
        # Both controls edit the same table preference. Qt ignores unchanged indices.
        self.row_choice.currentIndexChanged.connect(self.desk.scope.setCurrentIndex)
        self.desk.scope.currentIndexChanged.connect(self.row_choice.setCurrentIndex)
        self.main.addWidget(self.desk)
        pane, pl = stack(True, (20, 18, 20, 0), 0)
        card, l = stack(True, (10, 12, 10, 9), 12, "card")
        pl.addWidget(card)
        self.main.addWidget(pane)
        row, r = stack(False, (9, 2, 6, 0), 12)
        r.addWidget(Mark(2))
        title, t = stack(True, 0, 2)
        t.addWidget(Title("Column profile"))
        note = ReadoutLabel(12, SUB)
        t.addWidget(note)
        r.addWidget(title, 1)
        self.summary_button = btn(
            " Summary",
            "statistics",
            "Statistics on the current selection",
            "action",
            34,
        )
        self.summary_button.clicked.connect(lambda: Summary(self.s, self).exec())
        r.addWidget(self.summary_button)
        back = btn(" Table", "table", "View records   ·   Ctrl+2", "border", 34)
        back.clicked.connect(lambda: self.page(1))
        r.addWidget(back)
        l.addWidget(row)
        row, buttons = stack(False, (5, 0, 6, 0), 7)
        self.profile_filter = QLineEdit()
        self.profile_filter.setPlaceholderText("Find columns…")
        self.profile_filter.setAccessibleName("Find columns by name")
        self.profile_filter.setClearButtonEnabled(True)
        self.profile_filter.setFixedHeight(34)
        self.profile_filter.textChanged.connect(self.filter_profile)
        buttons.addWidget(self.profile_filter, 1)
        self.profile_kind = Combo()
        self.profile_kind.setAccessibleName("Column type")
        self.profile_kind.addItems(["All types", "Numeric", "Other", "Derived"])
        self.profile_kind.setFixedWidth(128)
        self.profile_kind.currentIndexChanged.connect(self.filter_profile)
        buttons.addWidget(self.profile_kind)
        self.profile_count = label("", 12, MINT, True)
        buttons.addWidget(self.profile_count)
        l.addWidget(row)
        table = Records(True)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setDefaultSectionSize(36)
        l.addWidget(table, 1)
        self.tables = [self.desk.grid, table]
        self.table_notes = [self.desk.note, note]

    def filter_profile(self, *_):
        if not self.s:
            return
        fields = set(self.s.src.numeric.columns)
        kind = self.profile_kind.currentIndex()
        query = self.profile_filter.text().strip().casefold()
        shown = 0
        for row, entry in enumerate(self.s.src.profile):
            name = entry[0]
            keep = (
                query in name.casefold()
                and (True, name in fields, name not in fields, entry[1] == "Derived")[
                    kind
                ]
            )
            shown += int(keep)
            self.tables[1].setRowHidden(row, not keep)
        self.profile_count.setText(f"{shown:,} / {len(self.s.src.profile):,} fields")

    def find_data(self):
        if self.s and not self.in_results() and self.main.currentIndex() == 2:
            self.profile_filter.setFocus()
            self.profile_filter.selectAll()
        elif self.s:
            self.page(1)
            self.desk.search.setFocus()
            self.desk.search.selectAll()

    def reference_menu(self, menu):
        menu.begin("Guided exercises")
        for title, project in (
            ("Exercise 11  ·  Detector resolution", "HDS-EX11-detector.hds"),
            ("Exercise 10  ·  60 bins", "HDS-EX10-60bins.hds"),
            ("Exercise 10  ·  30 bins", "HDS-EX10-30bins.hds"),
        ):
            example_file = EXAMPLES.parent / project
            if example_file.is_file():
                menu.addAction(icon("statistics", "#ff94ae", 16), title).triggered[bool].connect(
                    lambda _, path=example_file: self.enqueue([path])
                )
        menu.begin("Decide")
        for key, title in decision_io.MENU:
            menu.addAction(
                icon("decision", "#b6e77c", 16), "Decisions   ·   " + title
            ).triggered[bool].connect(lambda _, k=key: self.start_decision(k))
        menu.begin("Explore relationships")
        for key, title in relationship_io.EXAMPLES_MENU:
            menu.addAction(
                icon("relation", "#f3a4d8", 16), "Relationships   ·   " + title
            ).triggered[bool].connect(lambda _, k=key: self.start_relationship(k))
        menu.begin("Compare samples")
        for key, title in distribution_io.EXAMPLES_MENU:
            menu.addAction(
                icon("distribution", "#55dafa", 16), "Distributions   ·   " + title
            ).triggered[bool].connect(lambda _, k=key: self.start_distribution(k))
        menu.begin("Plan a campaign")
        for name, title in [
            ("hcs", "Dimuon cuts"),
            ("xe", "Xenon response"),
            ("split", "Two Xe intervals"),
            ("si", "ZpPortal SI"),
        ]:
            menu.addAction(
                icon("campaign", "#c8a3ff", 16), "Campaign   ·   " + title
            ).triggered[bool].connect(lambda _, k=name: self.start_campaign(k))
        menu.begin("Plan a scan")
        for name, title in [
            ("xe", "Xenon response"),
            ("si", "ZpPortal SI"),
            ("hcs", "Dimuon cuts"),
        ]:
            menu.addAction(
                icon("adaptive", "#7bebcd", 16), "Adaptive   ·   " + title
            ).triggered[bool].connect(lambda _, k=name: self.start_adaptive(k))
        menu.begin("Check robustness")
        for xe, tag in [(False, "ZpPortal SI"), (True, "Xenon response")]:
            menu.addAction(
                icon("robust", "#f5c171", 16), "Robustness   ·   " + tag
            ).triggered[bool].connect(lambda _, k=xe: self.start_robustness(k))
        menu.begin("Test constraints")
        for k, title in [
            (0, "HDMS · ZpPortal SI"),
            (5, "HCS · Track pair above 5 GeV"),
            (10, "HCS · Track pair above 10 GeV"),
        ]:
            menu.addAction(
                icon("bounds", "#75e0ff", 16), "Constraints   ·   " + title
            ).triggered[bool].connect(lambda _, v=k: self.start_constraints(v))
        menu.begin("Design a figure")
        for key, title in [
            ("atlas", "Dimuons · Confidence contours"),
            ("exclusion", "ZpPortal · SI threshold"),
            ("spectra", "Dimuons · Distributions"),
        ]:
            action = menu.addAction(
                icon("studio", "#f6b068", 16), "Plot Studio   ·   " + title
            )
            action.triggered[bool].connect(lambda _, k=key: self.start_studio(k))
        menu.begin("Infer parameters")
        for key, title in (
            ("resonance", "Dimuons · Width and resolution"),
            ("calibrated", "Dimuons · Mock auxiliary σ"),
            ("control", "Voigt · Fixed resolution"),
            ("sparse", "Sparse Poisson counts"),
        ):
            action = menu.addAction(
                icon("profile", "#86ceff", 16), "Inference   ·   " + title
            )
            action.triggered[bool].connect(lambda _, k=key: self.start_inference(k))
        menu.begin("Fit a model")
        for key, title in [
            ("resonance", "Dimuons · Model comparison"),
            ("control", "Voigt · Fixed resolution"),
            ("sparse", "Sparse Poisson counts"),
            ("peak", "Dimuons · Lorentzian + constant"),
            ("gaussian", "Dimuons · Gaussian"),
            ("weighted", "Signed event weights"),
            ("calibration", "Asymmetric errors"),
        ]:
            action = menu.addAction(
                icon("statistics", "#ff94ae", 16), "Statistics   ·   " + title
            )
            action.triggered[bool].connect(lambda _, k=key: self.start_statistics(k))
        menu.begin("Compose figures")
        for name in COMPOSITIONS:
            a = menu.addAction(icon("composer", MINT, 16), "Composer   ·   " + name)
            a.triggered[bool].connect(lambda _, k=name: self.start_composer(k))
        menu.begin("Design a figure")
        for kind, title in [
            ("v0", "Plot Studio   ·   Armenteros–Podolanski"),
            ("dimuons", "Plot Studio   ·   Dimuon contours"),
        ]:
            a = menu.addAction(icon("studio", "#f6b068", 16), title)
            a.triggered[bool].connect(lambda _, k=kind: self.start_studio(k))
        menu.begin("Apply cuts")
        for kind, title in [
            ("zp", "ZpPortal   ·   Joint limits"),
            ("dimuon", "Dimuon events   ·   Cutflow"),
        ]:
            a = menu.addAction(icon("regions", MINT, 16), title)
            a.triggered[bool].connect(lambda _, k=kind: self.start_regions(k))
        menu.begin("Build a histogram")
        for preset, title in [
            ("mass", "Dimuon mass   ·   100 bins"),
            ("recoil", "Dimuon recoil   ·   19 bins"),
        ]:
            example = menu.addAction(icon("hist", MINT, 16), title)
            example.triggered[bool].connect(
                lambda _, k=preset: self.enqueue([EXAMPLES / "CW_pares.csv"], k)
            )
        menu.begin("Match datasets")
        for mode, title in [
            ("thermal", "ZpPortal   ·   Match samples and limits"),
            ("refinement", "ZpPortal   ·   Identify new runs"),
        ]:
            action = menu.addAction(icon("match", MINT, 16), title)
            action.triggered[bool].connect(lambda _, k=mode: self.start_match(k))
        menu.begin("Derive observables")
        a = menu.addAction(icon("fx", MINT, 16), "ZpPortal   ·   Thermal rescaling")
        a.triggered.connect(lambda: self.add_study(observables_example()))
        a = menu.addAction(icon("fx", MINT, 16), "Dimuon events   ·   Transverse mass")
        a.triggered.connect(lambda: self.add_study(dimuon_example()))
        menu.begin("Explore scatter")
        for file, meta in EXAMPLE_INFO.items():
            action = menu.addAction(meta[0] + "    ·    " + meta[1])
            action.triggered[bool].connect(
                lambda _, p=EXAMPLES / file: self.enqueue([p], "scatter")
            )
        menu.begin("Plan a scan")
        for name, desc in [
            ("joint", "SingletDM   ·   Joint scan"),
            ("refined", "SingletDM   ·   Refined scan"),
            ("events", "Dimuon events   ·   4D scan"),
        ]:
            a = menu.addAction(icon("matrix", MINT, 16), desc)
            a.triggered[bool].connect(lambda _, k=name: self.add_study(scan_example(k)))
        menu.begin("Compare curves")
        for kind, title in [
            ("spectrum", "Dimuon spectrum   ·   Figure designer"),
            ("five", "SingletDM   ·   Five mass scans"),
            ("coupling", "SingletDM   ·   Three coupling scans"),
        ]:
            example = menu.addAction(icon("curves", LAV, 16), title)
            example.triggered[bool].connect(lambda _, k=kind: self.show_demo(k))
        menu.insertAction(
            menu.actions()[0],
            menu.addAction(
                icon("table", MINT), "Data Studio   ·   Neutrino scan", self.start_data
            ),
        )
        menu.actions()[0].setProperty("goal", "Inspect data")
        from .welcome import FirstView
        menu.begin("Guided exercises")
        for n, title, file, page in (
            (1, "Muon decays", "EX01-muon-decays", 1),
            (2, "Muon lifetime", "EX02-muon-lifetime", 1),
            (3, "First histogram", "EX02-muon-lifetime", 3),
            (4, "Apply a filter", "EX02-muon-lifetime", 3),
            (5, "Pion energy", "EX05-pion-energy", 0),
            (6, "Muon tracks", "EX06-muon-tracks", 6),
            (7, "Compare muon samples", "EX07-muon-samples", 17),
            (8, "Muon regions", "EX08-muon-regions", 17),
            (9, "Dimuon mass", "EX09-dimuons", 6),
        ):
            file = EXAMPLES.parent / f"HDS-{file}.csv"
            if file.is_file():
                entry = menu.addAction(icon("table", MINT), f"Exercise {n:02}  ·  {title}")
                preset = FirstView(page, "decay_time_us" if page == 3 else "")
                entry.triggered[bool].connect(lambda _, p=file, view=preset: self.enqueue([p], view))

    def start_data(self):
        if not reference.enabled():
            self.add_study(tutorial.study(0, 1))
            return
        from .data import Cut

        s = Study(load_table(EXAMPLES / "Neutrino_scan.csv"))
        s.x, s.y, s.color = "Sigma [eV]", "m_ee [eV]", "M [GeV]"
        s.logx = s.logy = True
        s.cuts = [Cut("M [GeV]", "≤", "1000")]
        s.page = 1
        s.table_view = {"sort": "M [GeV]"}
        s.refresh()
        self.add_study(s)
        self.state.setText(
            "Neutrino scan   ·   Click headers to sort   ·   Ctrl+F to search   ·   Ctrl+I for import settings"
        )

    def staged(self, mode, path=None):
        if self.loading:
            self.state.setText("Wait for the current reader or cancel it.")
            return
        if mode != "Import" and (
            self.s is None or self.main.currentIndex() not in (1, 2)
        ):
            return
        if mode == "Reload":
            path = self.s.src.path
            if not path.is_absolute() or not path.is_file():
                self.state.setText(
                    "No linked file. Use Replace to choose a local copy."
                )
                return
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self,
                mode + " table",
                self.directory,
                "Data (*.csv *.CSV *.tsv *.dat *.txt *.DAT *.TXT);;All files (*)",
            )
            if not path:
                return
        dlg = Review(self, path, mode)
        if dlg.exec() == QDialog.Accepted:
            if mode == "Import":
                if self.in_welcome():
                    self.first_study(dlg.result_study, self.welcome.destination)
                else:
                    self.add_study(dlg.result_study)
            else:
                self.publish_revision(dlg.old, dlg.result_study)
            self.directory = str(Path(path).parent)
            remember(path)
        else:
            self.state.setText("Import cancelled. Current study unchanged.")
        dlg.deleteLater()

    def publish_revision(self, old, new):
        if old is not self.s or self.studies[self.sources.currentIndex()] is not old:
            raise ValueError("This source is no longer open.")
        i = self.sources.currentIndex()
        board = self.curves.board
        if any(c.study is old for c in board.series):
            board.detach(old)
        if any(v is old for v in self.match.active):
            self.match.active = (None, None)
            self.match.m = None
        new.saved_state = old.saved_state
        self.studies[i] = new
        self.sources.blockSignals(True)
        name = f"{new.src.path.name}  ·  r{new.src.revision}"
        taken = {self.sources.itemText(j) for j in range(len(self.studies)) if j != i}
        while name in taken:
            name += " ·"
        self.sources.setItemText(i, name)
        self.sources.setItemData(i, str(new.src.path), Qt.ToolTipRole)
        self.sources.blockSignals(False)
        self.choose(i)
        self.state.setText(
            f"Revision {new.src.revision}   ·   {new.src.size:,} rows   ·   Previous SHA-256  {old.src.digest[:12]}   →   {new.src.digest[:12]}"
        )

    def start_decision(self, key="si"):
        self.add_study(decision_io.example(key))

    def switch_decision(self, i):
        if i >= 0 and self.main.currentIndex() == 19:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 19:
                self.page(19)

    def start_relationship(self, key="v0"):
        self.add_study(relationship_io.example(key))

    def switch_relationship(self, i):
        if i >= 0 and self.main.currentIndex() == 18:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 18:
                self.page(18)

    def start_distribution(self, key="pt"):
        self.add_study(distribution_io.example(key))

    def switch_distribution(self, i):
        if i >= 0 and self.main.currentIndex() == 17:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 17:
                self.page(17)

    def start_campaign(self, kind="hcs"):
        self.add_study(campaign_io.example(kind))

    def switch_campaign(self, i):
        if i >= 0 and self.main.currentIndex() == 16 and not self.campaign.busy:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 16 and self.s.src.numeric.width >= 2:
                self.page(16)

    def start_adaptive(self, kind="xe"):
        self.add_study(adaptive_io.example(kind))

    def switch_adaptive(self, i):
        if i >= 0 and self.main.currentIndex() == 15:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 15 and self.s.src.numeric.width:
                self.page(15)

    def start_robustness(self, xe=False):
        self.add_study(robust_io.xenon() if xe else robust_io.example())

    def switch_robustness(self, i):
        if i >= 0 and self.main.currentIndex() == 14:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 14 and self.s.src.numeric.width:
                self.page(14)

    def start_constraints(self, cut=0):
        self.add_study(
            constraint_io.hcs(threshold=cut) if cut else constraint_io.hdms()
        )

    def switch_constraints(self, i):
        if i >= 0 and self.main.currentIndex() == 13:
            self.sources.setCurrentIndex(i)
            if self.main.currentIndex() != 13 and self.s.src.numeric.width:
                self.page(13)

    def start_inference(self, name="resonance"):
        self.add_study(profile.example(name))

    def switch_inference(self, i):
        if i < 0 or self.main.currentIndex() != 12:
            return
        self.sources.setCurrentIndex(i)
        if self.main.currentIndex() != 12 and self.s.src.numeric.width:
            self.page(12)

    def start_statistics(self, name="peak"):
        self.add_study(stat_example(name))

    def switch_statistics(self, i):
        if i < 0 or self.main.currentIndex() != 11:
            return
        self.sources.setCurrentIndex(i)
        if self.main.currentIndex() != 11 and self.s.src.numeric.width:
            self.page(11)

    def start_composer(self, name="V⁰ decays"):
        self.open_page(COMPOSITIONS[name]())

    def open_page(self, doc=None):
        v = self.composer
        if doc is not None and not v.try_load(doc):
            self.message("Could not open page", v.info.text(), True)
            return False
        if self.s is None:
            chart = v.current.chart
            src = (
                chart.source.visible()[0].study.src
                if chart.page == 4
                else chart.source.a
                if chart.page == 7
                else chart.source.src
            )
            self.add_study(Study(src))
        self.exit_focus()
        self.side.hide()
        self.main.setCurrentIndex(10)
        self.tabs.button(10).setChecked(True)
        self.tabs.button(10).setFocus(Qt.OtherFocusReason)
        self.export_button.setToolTip(
            "Export composition, original coordinates and lower plots   ·   Ctrl+E"
        )
        self.state.setText(
            "Figure Composer    ·    Ctrl+S saves all panels and data    ·    Ctrl+E exports"
        )
        self.xy.clear()
        return True

    def send_plot(self, operation="add"):
        v = self.composer
        try:
            if not self.studio.ready():
                self.tabs.button(9).setChecked(True)
                return
            item = snapshot(self.studio.chart, self.studio.design)
            if v.insert(item, operation):
                self.open_page()
            else:
                self.tabs.button(9).setChecked(True)
                self.message("Could not place this panel", v.info.text(), True)
        except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
            self.tabs.button(9).setChecked(True)
            self.message("Could not add plot", str(exc), True)

    def start_studio(self, name="v0"):
        c, d = print_example(name)
        self.add_study(c.source)
        self.open_studio(c, d)

    def open_studio(self, chart=None, design=None):
        page = self.main.currentIndex()
        if chart is None and page == 19:
            self.tabs.button(19).setChecked(True)
            self.state.setText(
                "Ctrl+E exports the map, active boundary and logic tree. Open passing rows to design a separate plot."
            )
            return
        if chart is None and page in (17, 18):
            panel = self.relations if page == 18 else self.distributions
            if not panel.ready():
                self.tabs.button(page).setChecked(True)
                return
        if chart is None and page == 12:
            if not self.inference.ready():
                self.tabs.button(12).setChecked(True)
                return
            from .press import capture

            self.s.plate = capture(self.s, self.inference.r)
        if chart is None and page == 11 and not self.stats.ready():
            self.tabs.button(11).setChecked(True)
            return
        if chart is None and page == 10:
            self.tabs.button(10).setChecked(True)
            if self.composer.ready():
                try:
                    studies, info, _ = detach(
                        self.composer.current.chart, self.composer.current.design
                    )
                    self.mount_plot(studies, info)
                except Exception as exc:  # noqa: BLE001 - keep the last valid page on a rendering or file error
                    self.message("Could not copy selected panel", str(exc), True)
            return
        if chart is None and page == 9:
            return
        self.exit_focus()
        try:
            if chart is None and page == 13:
                if (
                    self.constraints.a.cfg.view in ("Atlas", "Records")
                    or not self.constraints.a.current
                ):
                    raise ValueError(
                        "Choose Limits, Ratio or Projection with an active test for Plot Studio."
                    )
                from .constraint_plot import publish

                chart, design = publish(self.s, self.constraints.a)
            if chart is None:
                if page in (1, 2):
                    page = 3 if self.s.histogram_active else 0
                if page == 6 and not self.observable_ready():
                    raise ValueError(
                        "Apply or discard the draft observable before designing the figure."
                    )
                obj = (
                    self.curves.board
                    if page == 4
                    else self.match.m
                    if page == 7
                    else self.s
                )
                chart, design = self.studio.return_to(page, obj)
            # Keep the current inspector tab and undo history for the same chart.
            prior = self.studio.chart
            if not (prior is not None and prior.source is chart.source
                    and prior.page == chart.page and prior.fingerprint == chart.fingerprint
                    and self.studio.design == design):
                self.studio.load(chart, design)
        except Exception as exc:  # noqa: BLE001 - leave the source visible on layout errors
            self.tabs.button(self.main.currentIndex()).setChecked(True)
            self.state.setText("Plot Studio   ·   " + str(exc))
            return
        self.side.hide()
        self.main.setCurrentIndex(9)
        self.tabs.button(9).setChecked(True)
        self.tabs.button(9).setFocus(Qt.OtherFocusReason)
        self.export_button.setToolTip(
            "Export print page, plotted coordinates, settings and template   ·   Ctrl+E"
        )
        self.xy.clear()

    def start_regions(self, kind="zp"):
        self.add_study(region_example(kind))

    def switch_region(self, i):
        if i < 0 or self.main.currentIndex() != 8:
            return
        self.sources.setCurrentIndex(i)
        if self.main.currentIndex() != 8 and self.s.src.numeric.width:
            self.page(8)

    def start_match(self, kind="thermal"):
        a, b, cfg = match_example(kind)
        self.mount_match([Study(a), Study(b)], cfg)

    def mount_match(self, studies, cfg):
        indices = (len(self.studies), len(self.studies) + 1)
        for s in studies:
            s.page = 1
            self.add_study(s)
        self.enter_match(indices, cfg)

    def enter_match(self, selected=None, recipe=None, *, resume=False):
        self.exit_focus()
        self.side.hide()
        self.main.setCurrentIndex(7)
        self.tabs.button(7).setChecked(True)
        self.tabs.button(7).setFocus(Qt.OtherFocusReason)
        self.export_button.setToolTip(
            "Export audit, matched records and comparison   ·   Ctrl+E"
        )
        self.xy.setText("")
        choices = [(s, self.sources.itemText(i)) for i, s in enumerate(self.studies)]
        key = tuple((id(s), id(s.src), name) for s, name in choices)
        if not resume or self._bindings.get(self.match) != key:
            self.match.show_sources(choices, selected, recipe)
            self._bindings[self.match] = key
        self.state.setText(
            "Exact text keys   ·   Full CSVs   ·   Double-click for original rows   ·   Build study to work with the result"
        )

    def pick_match(self, slot):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open CSV as " + ("A" if slot == 0 else "B"),
            self.directory,
            "Delimited files (*.csv *.CSV *.tsv *.TSV *.txt *.dat *.TXT *.DAT);;All files (*)",
        )
        if path:
            self.enqueue([path], "match" + str(slot))

    def switch_obs(self, i):
        if i < 0 or self.main.currentIndex() != 6:
            return
        self.sources.setCurrentIndex(i)
        if self.main.currentIndex() != 6 and self.s.src.numeric.width:
            self.page(6)

    def update_observables(self):
        if any(c.study is self.s for c in self.curves.board.series):
            self.curves.board.view = None
        self.choose(self.sources.currentIndex())
        self.state.setText(
            "Observables updated   ·   All dependent values and selections recomputed"
        )

    def use_observable(self, k):
        self.sync()
        self.refresh(switching=True)
        self.page(k)
        if k == 1:
            table = self.tables[0]
            j = self.s.src.raw.columns.index(self.s.active_formula) + 1
            table.scrollTo(table.model().index(0, j))

    def observable_filters(self):
        menu = QMenu(self)
        menu.addAction(icon("plus", LAV), "Add filter").triggered.connect(
            self.new_filter
        )
        rows = self.s.filter_rows()
        for pos, (i, c) in enumerate(rows):
            title = f"{c.name} {c.op} {c.text}"
            if i is not None:
                menu.addAction("Edit   ·   " + title).triggered[bool].connect(
                    lambda _, k=i: self.edit_filter(k)
                )
            action = "Enable" if i is None else "Pause"
            menu.addAction(action + "   ·   " + title).triggered[bool].connect(
                lambda _, k=pos: self.change_filter(k)
            )
            menu.addAction("Remove   ·   " + title).triggered[bool].connect(
                lambda _, k=pos: self.change_filter(k, remove=True)
            )
        if rows:
            menu.addSeparator()
            menu.addAction("Clear all filters").triggered.connect(self.clear_filters)
        menu.exec(self.obs.filter.mapToGlobal(self.obs.filter.rect().bottomLeft()))
        menu.deleteLater()

    def observable_ready(self):
        if self.obs.dirty():
            self.obs.tell(
                "Apply or reset before exporting. Use Draft… to keep unfinished work.", "#ffc583"
            )
            return False
        return True

    def switch_scan(self, i):
        if i < 0 or self.main.currentIndex() != 5:
            return
        self.sources.setCurrentIndex(i)
        if self.main.currentIndex() != 5 and self.tabs.button(5).isEnabled():
            self.page(5)

    def scan_cuts(self, cuts):
        self.s.cuts = cuts
        self.s.refresh()
        self.refresh()

    def locate_scan(self, row):
        self.page(1)
        if row >= 0:
            self.focus_row(row)

    def review_fit_row(self, issue):
        """Take the user to the row without overwriting another formula draft."""
        self.exit_focus()
        self.stats.table("derived")
        q = self.stats.quantities
        q.table.selectRow(issue.index)
        q.table.scrollToItem(q.table.item(issue.index, 0))
        q.table.setFocus()
        self.state.setText(str(issue))

    def fit_output_ready(self):
        if not self.stats.ready():
            return False
        try:
            validate_quantities(self.s, self.stats.c.statistics)
        except QuantityError as issue:
            box = QMessageBox(self)
            box.setWindowTitle("Statistics")
            box.setTextFormat(Qt.PlainText)
            box.setIcon(QMessageBox.Warning)
            box.setText(f"Check derived quantity ‘{issue.item.name}’")
            box.setInformativeText(
                f"{issue.reason}\n\n"
                "Review the highlighted row and choose Edit or Remove. "
                "Your project has not been changed on disk."
            )
            review = box.addButton("Review formula…", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(review)
            box.exec()
            if box.clickedButton() == review:
                self.review_fit_row(issue)
            return False
        except ValueError as exc:
            self.state.setText(str(exc))
            return False
        return True

    def save_shortcut(self):
        if not self.in_results() and not self.in_suite() and self.main.currentIndex() in study_io.PAGES:
            if self.main.currentIndex() == 11 and self.s and 11 in self.s.pending_edits:
                # A recovery copy is available even when result export is blocked.
                return self.store_study(self.s, keep=True)
            return self.save_source()
        return self.save_comparison()

    def save_comparison(self):
        if self.in_suite() and not self.suite.mount():
            return
        if self.in_results():
            self.results.save_zip()
            return
        page = self.main.currentIndex()
        if page in study_io.PAGES:
            if page == 6 and not self.observable_ready():
                return
            return self.save_source()
        # These editors own a separate document spanning one or more studies.
        if page == 4 and self.curves.board.series:
            caption, name = "Save comparison with all source rows, filters and hidden series", "comparison.hds"
        elif page == 7:
            if self.match.m is None:
                self.state.setText("Choose two sources and distinct keys before saving.")
                return
            caption, name = "Save Match with both full CSVs and the active recipe", "match.hds"
        elif page == 9:
            if not self.studio.ready():
                return
            caption, name = "Save editable print figure with source data", "figure.hds"
        elif page == 10:
            if not self.composer.ready():
                return
            caption, name = "Save composition with all panels and full sources", "composition.hds"
        else:
            self.state.setText("Open a study or a comparison before saving.")
            return
        dialog = QFileDialog(
            self,
            caption,
            self.directory,
            "HDS project (*.hds)",
        )
        dialog.setAttribute(Qt.WA_DeleteOnClose, False)
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setDefaultSuffix("hds")
        dialog.selectFile(name)
        accepted = dialog.exec() == QDialog.Accepted
        selected = dialog.selectedFiles()
        dialog.deleteLater()
        if not accepted or not selected:
            return
        path = Path(selected[0])
        if path.suffix.lower() != ".hds":
            self.message(
                "Choose the .hds extension",
                "Save as an .hds file to keep the source data separate.",
                True,
            )
            return
        try:
            self.write_project(path)
        except Exception as e:  # noqa: BLE001 - emit a user-facing error
            self.message("Could not save project", str(e), True)
            return
        self.directory = str(Path.home() if EXAMPLES.parent in path.parents else path.parent)
        remember(path)
        self.state.setText(
            f"Saved {path.name}   ·   Includes full source data and filters"
        )

    def write_project(self, path):
        i = self.main.currentIndex()
        if i in (0, 1, 2, 3):
            save_table(self.s, path)
        elif i == 4:
            save_project(self.curves.board, path)
        elif i in (5, 6):
            save_scan(self.s, path)
        elif i == 7:
            save_match(self.match.m, path)
        elif i == 8:
            save_regions(self.s, path)
        elif i == 9:
            save_studio(self.studio.chart, self.studio.design, path)
        elif i == 10:
            save_composition(self.composer.doc, path)
        elif i == 11:
            if self.stats.s is not self.s or not self.stats.ready():
                raise ValueError("Run or reset the fit before saving this study.")
            save_statistics(self.s, path)
        elif i == 16:
            campaign_io.save(self.campaign.c, path)
        else:
            {
                12: profile_io,
                13: constraint_io,
                14: robust_io,
                15: adaptive_io,
                17: distribution_io,
                18: relationship_io,
                19: decision_io,
            }[i].save(self.s, path)

    def open_comparison(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open project or result",
            self.directory,
            f"HDS projects and results ({PROJECTS})",
        )
        if path:
            self.load_comparison(Path(path))

    def mount_plot(self, studies, board):
        current = self.curves.board
        if board.page == 4:
            if (
                current.series
                and not current.demo
                and QMessageBox.question(
                    self, "Open figure", "Replace the active curve comparison?"
                )
                != QMessageBox.Yes
            ):
                return False
            for study in studies:
                self.add_study(study)
            self.curves.board = board.board
            self.page(4)
            obj = board.board
        elif board.page == 7:
            self.mount_match(studies, board.board)
            obj = self.match.m
        else:
            obj = studies[0]
            self.add_study(obj)
        self.open_studio(prepare(board.page, obj, board.split), board.design)
        return self.main.currentIndex() == 9

    def review_polynomial(self, reason):
        box = QMessageBox(self)
        box.setTextFormat(Qt.PlainText)
        box.setWindowTitle("Statistics · Project recovery")
        box.setIcon(QMessageBox.Warning)
        box.setText("A formula uses a higher polynomial degree")
        box.setInformativeText(
            f"{reason}\n\n"
            "The source data and fit passed verification. Open for review to "
            "edit the formula or restore the degree, then save a new copy. "
            "The original file will stay unchanged."
        )
        review = box.addButton("Open for review", QMessageBox.AcceptRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() == review

    def load_comparison(self, path):
        current = self.curves.board
        doc = None
        try:
            if (
                path.suffix.lower() == ".zip"
                or path.name == "result.json"
                or path.is_dir()
            ):
                studies, board, doc = publications.reopen(path)
            else:
                opened = read_project(path, review_polynomial=self.review_polynomial)
                if opened is None:
                    return
                studies, board = opened
        except Exception as e:  # noqa: BLE001 - preserve the active comparison on a failed import
            self.message("Could not open project or result",
                         (str(e) or "Unreadable file.")[:420] +
                         "\n\nThe active study was kept. Check the file type or use Shift+F1 → Recovery to open an earlier copy.", True)
            return
        self.leave_results()
        if doc is not None:
            self.results.remember(
                path.parent if path.name == "result.json" else path, doc
            )
        if isinstance(board, Composition):
            if self.open_page(board):
                self.directory = str(Path.home() if EXAMPLES.parent in path.parents else path.parent)
                remember(path)
                self.state.setText(
                    f"Opened {path.name}    ·    {len(board.panels)} panels with original data"
                )
            return
        if isinstance(board, OpenFigure):
            if not self.mount_plot(studies, board):
                return
            self.directory = str(Path.home() if EXAMPLES.parent in path.parents else path.parent)
            remember(path)
            self.state.setText(
                f"Opened {path.name}    ·    Restored the figure and its source"
            )
            return
        if isinstance(board, Recipe):
            self.mount_match(studies, board)
            self.directory = str(Path.home() if EXAMPLES.parent in path.parents else path.parent)
            remember(path)
            self.state.setText(
                f"Opened {path.name}    ·    Rebuilt from both original CSVs"
            )
            return
        if board is None:
            if path.suffix.lower() == ".hds":
                studies[0].project_name = path.name
                studies[0].project_path = None if EXAMPLES.parent in path.parents else path.absolute()
            self.add_study(studies[0])
            if doc and doc.get("statistics"):
                self.page(20)
                self.results.show_summary(**doc["statistics"])
            self.directory = str(Path.home() if EXAMPLES.parent in path.parents else path.parent)
            remember(path)
            self.state.setText(
                f"Opened {path.name}   ·   Embedded source data and settings"
            )
            if study_io.has_draft(self.s):
                self.state.setText(f"Recovered {path.name}   ·   Draft kept separate from applied results")
            if self.main.currentIndex() == 11 and not self.stats.dirty and self.stats.ready():
                try:
                    validate_quantities(self.s, self.stats.c.statistics)
                except QuantityError as issue:
                    self.review_fit_row(issue)
            return
        if (
            current.series
            and not current.demo
            and QMessageBox.question(
                self,
                "Open comparison",
                "Replace the current comparison? Its source studies will stay open.",
            )
            != QMessageBox.Yes
        ):
            return
        for source in studies:
            self.add_study(source)
        self.curves.board = board
        self.directory = str(Path.home() if EXAMPLES.parent in path.parents else path.parent)
        remember(path)
        self.page(4)
        self.state.setText(
            f"Opened {path.name}   ·   {len(studies)} embedded studies   ·   {len(board.series)} series"
        )

    def open_dialog(self):
        focus = self.focusWidget()
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Open data, project or result",
            self.directory,
            FILTERS,
        )
        if paths:
            self.enqueue(paths, "table" if self.in_results() else None)
        elif focus is not None and focus.isVisibleTo(self):
            self.activateWindow()
            focus.setFocus(Qt.OtherFocusReason)

    def dragLeaveEvent(self, e):
        if self.in_welcome():
            self.welcome.plan(self.welcome.destination)
        e.accept()

    def dragEnterEvent(self, e):
        if any(
            url.isLocalFile() and Path(url.toLocalFile()).is_file()
            for url in e.mimeData().urls()
        ):
            e.acceptProposedAction()
            if self.in_welcome():
                self.welcome.drop.describe("Release to open", "One project or result, or multiple tables")

    def dropEvent(self, e):
        if self.in_welcome():
            self.welcome.plan(self.welcome.destination)
        self.enqueue(
            [
                url.toLocalFile()
                for url in e.mimeData().urls()
                if url.isLocalFile() and Path(url.toLocalFile()).is_file()
            ]
        )
        e.acceptProposedAction()

    def show_demo(self, kind="five"):
        current = self.curves.board
        if (
            current.series
            and not current.demo
            and QMessageBox.question(
                self,
                "Open example",
                "Replace the comparison with this example? Source studies will remain open.",
            )
            != QMessageBox.Yes
        ):
            return
        s, b = demo(kind)
        self.add_study(s)
        self.curves.board = b
        self.page(4)

    def locate_curve(self, source, row):
        for i, s in enumerate(self.studies):
            if s is source:
                self.sources.setCurrentIndex(i)
                self.page(1)
                self.focus_row(row)
                return

    def home(self):
        self.leave_results()
        if self.main.currentIndex() == 4:
            self.curves.home()
        elif self.main.currentIndex() == 0:
            self.canvas.home()
        elif self.main.currentIndex() == 3:
            self.histogram.controls.toolbar.home()

    def open_arguments(self, paths):
        if not paths:
            return
        if len(paths) == 2 and all(Path(p).suffix.lower() in (".csv", ".txt", ".tsv", ".dat") for p in paths):
            # Wait for both real inputs. Never seed the slots with example data.
            batch = [None, None]
            for i, p in enumerate(paths):
                self.queue.append((Path(p), ["raw", batch, i, i == 1]))
            self.start_next()
        else:
            self.enqueue(paths)

    def enqueue(self, paths, preset=None):
        if any(
            Path(p).suffix.lower() in (".hds", ".zip") or Path(p).name == "result.json"
            for p in paths
        ):
            if len(paths) == 1:
                self.load_comparison(Path(paths[0]))
            else:
                self.message(
                    "Open one project or result at a time",
                    "Choose one .hds project or .zip result, or select a group of data tables.",
                    True,
                )
            return
        if self.in_welcome() and preset is None:
            from .welcome import FirstView

            preset = FirstView(self.welcome.destination)
        if (
            preset is None and self.main.currentIndex() == 7 and len(paths) in (1, 2)
        ) or preset in ("match0", "match1"):
            slots = list(self.match.active)
            for i, path in enumerate(paths):
                index = i if len(paths) == 2 else int(preset[-1]) if preset else 1
                self.queue.append(
                    (Path(path), ["raw", slots, index, i == len(paths) - 1])
                )
            self.start_next()
            return
        if preset is None and self.main.currentIndex() in (1, 2):
            preset = "table"
        if preset is None and self.main.currentIndex() == 8:
            preset = "regions"
        if preset is None and self.main.currentIndex() == 6:
            preset = "observables"
        if preset is None and self.main.currentIndex() == 5:
            preset = "scan"
        if preset is None and self.main.currentIndex() == 4:
            batch = []
            for i, path in enumerate(paths):
                self.queue.append((Path(path), ("overlay", batch, i == len(paths) - 1)))
        else:
            self.queue.extend((Path(p), preset) for p in paths)
        self.start_next()

    def cancel_import(self):
        if self.loading:
            self.queue.clear()
            self.loading.cancelled = True
            self.loading.requestInterruption()
            self.state.setText("Cancelling import…")

    def start_next(self):
        if self.loading is not None or not self.queue:
            return
        path, preset = self.queue.pop(0)
        self.state.setText(f"Opening {path.name}…")
        self.stop_reader.show()
        self.loading = Reader(path, self)
        self.loading.cancelled = False
        self.loading.preset = preset
        self.loading.finished.connect(self.loaded)
        self.loading.start()

    def loaded(self):
        task = self.loading
        self.stop_reader.hide()
        self.loading = None
        if task.cancelled:
            self.state.setText("Import cancelled. Last completed study kept.")
            task.deleteLater()
            self.start_next()
            return
        if isinstance(task.preset, list):
            _, slots, index, last = task.preset
            if task.result:
                slots[index] = task.result
                remember(task.path)
            else:
                slots.append(False)
                self.message(
                    "Could not open CSV", task.path.name + "\n\n" + task.error, True
                )
            if last and len(slots) == 2:
                for k, obj in enumerate(slots):
                    present = next(
                        (j for j, study in enumerate(self.studies) if obj is study),
                        None,
                    )
                    if present is not None:
                        slots[k] = present
                    else:
                        obj.page = 1
                        slots[k] = len(self.studies)
                        self.add_study(obj)
                self.enter_match(tuple(slots))
            task.deleteLater()
            self.start_next()
            return
        from .welcome import FirstView

        overlay = isinstance(task.preset, tuple)
        if task.result:
            remember(task.path)
            if task.preset in (None, "table") or isinstance(task.preset, FirstView):
                self.directory = str(Path.home() if EXAMPLES.parent in task.path.parents else task.path.parent)
            if task.preset == "table":
                task.result.page = 1
            if task.preset == "regions" and task.result.src.numeric.width:
                task.result.page = 8
            if task.preset == "observables" and task.result.src.numeric.width:
                task.result.page = 6
                task.result.preview_axis = task.result.x
            if task.preset == "scan" and task.result.src.numeric.width >= 2:
                task.result.page = 5
            if isinstance(task.preset, FirstView):
                field = task.preset.histogram_field
                if field and field in task.result.src.numeric.columns:
                    task.result.hist = default_spec(task.result, field)
                self.first_study(task.result, task.preset.page)
            elif overlay:
                task.preset[1].append(task.result)
            else:
                self.add_study(
                    dimuon(task.preset, task.result.src)
                    if task.preset in ("mass", "recoil")
                    else task.result
                )
        else:
            focus = self.focusWidget()
            self.state.setText("Import failed. Current study unchanged.")
            self.message(
                "Could not open the file",
                task.path.name
                + "\n\n"
                + task.error
                + "\n\nUse Ctrl+I to review the import settings.",
                True,
            )
            if focus is not None and focus.isVisibleTo(self):
                self.activateWindow()
                focus.setFocus(Qt.OtherFocusReason)
        if overlay and task.preset[2] and task.preset[1]:
            batch = task.preset[1]
            for study in batch:
                self.add_study(study)
            self.page(4)
            chosen = [s for s in batch if s.y is not None]
            if chosen:
                self.curves.add_series(chosen)
            else:
                self.page(1)
        task.deleteLater()
        self.start_next()

    def closeEvent(self, event):
        if not self.confirm_close(list(self.studies)):
            event.ignore()
            return
        self.inference.stop()
        if self.loading:
            self.cancel_import()
            self.loading.wait()
        event.accept()

    def add_study(self, s):
        self.studies.append(s)
        self.sources.blockSignals(True)
        name = s.src.path.name
        n = sum(v.src.path.name == name for v in self.studies[:-1])
        captions = {self.sources.itemText(i) for i in range(self.sources.count())}
        caption = self.study_caption(s)
        while caption in captions:
            n += 1
            caption = f"{self.study_caption(s)}  ({n})"
        if not s.project_name and s.hist and s.src.example:
            title = "Dimuon mass" if s.hist.field == "mass_GeV" else "Dimuon recoil"
            caption = title
            j = 1
            while caption in captions:
                j += 1
                caption = f"{title} ({j})"
        s.source_title = caption
        self.sources.addItem(icon("file", LAV, 16), caption)
        self.sources.setCurrentIndex(len(self.studies) - 1)
        self.sources.setItemData(len(self.studies) - 1, str(s.src.path), Qt.ToolTipRole)
        self.sources.blockSignals(False)
        self.choose(len(self.studies) - 1)
        s.saved_state = signature(s)
        self.update_study_badge()

    def close_study(self):
        if self.main.currentIndex() in (9, 10):
            self.state.setText("Switch to the source view to close its study.")
            return
        if self.main.currentIndex() == 7:
            self.state.setText("Open Table to choose and close a source study.")
            return
        if not self.studies:
            return
        i = self.sources.currentIndex()
        if not self.confirm_close([self.studies[i]]):
            return
        linked = sum(c.study is self.studies[i] for c in self.curves.board.series)
        if linked:
            if (
                QMessageBox.question(
                    self,
                    "Close study",
                    f"This study supplies {linked} series. Close and remove them from Curves?",
                )
                != QMessageBox.Yes
            ):
                return
            self.curves.board.detach(self.studies[i])
        self.leave_results()
        self.sources.blockSignals(True)
        removed = self.studies.pop(i)
        if any(t is removed for t in self.match.active):
            self.match.active = (None, None)
            self.match.m = None
        self.sources.removeItem(i)
        self.sources.blockSignals(False)
        if self.studies:
            self.choose(self.sources.currentIndex())
        else:
            self.s = None
            self._bindings.clear()
            self.show_welcome()
            self.setWindowTitle("HEP Data Studio   /   HDS-1.0.0")
        self.update_study_badge()

    def choose(self, i):
        self.leave_results()
        if i < 0:
            return
        self.exit_focus()
        if self.s is not self.studies[i]:
            self._bindings.clear()
            self._scroll.clear()
            self._inspected.clear()
        self.s = s = self.studies[i]
        self.next_steps.sync()
        self.tabs.button(19).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(18).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(16).setEnabled(s.src.numeric.width >= 2)
        self.tabs.button(15).setEnabled(s.src.numeric.width >= 2)
        self.tabs.button(14).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(13).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(12).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(11).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(8).setEnabled(s.y is not None)
        self.tabs.button(3).setEnabled(s.y is not None)
        self.tabs.button(6).setEnabled(s.src.numeric.width >= 1)
        self.tabs.button(5).setEnabled(s.src.numeric.width >= 2)
        self.close_button.setEnabled(bool(self.studies))
        self.side_scroll.verticalScrollBar().setValue(0)
        self.sources.setToolTip(str(s.src.path))
        self.details.setText(
            f"{s.src.size:,} rows    ·    {s.src.raw.width:,} columns    ·    r{s.src.revision}"
        )
        self.details.setToolTip(
            "SHA-256  "
            + s.src.digest
            + "".join(
                f"\nr{i}   {v['name']}   {v['sha256']}"
                for i, v in enumerate(s.src.history, 1)
            )
        )
        self.tables[1].populate(s)
        self.profile_filter.clear()
        self.profile_kind.setCurrentIndex(0)
        self.filter_profile()
        dimensions = f"{s.src.size:,} rows   ·   {len(s.src.numeric.columns)} numeric columns"
        self.table_notes[1].present("Entire source   ·   " + dimensions, dimensions,
                                    f"Source   ·   {s.src.size:,} rows", f"{s.src.size:,} rows")
        self.sync()
        self.refresh(switching=True)
        self.page(s.page)

    def sync(self):
        self.syncing = True
        s = self.s
        for j, (combo, key) in enumerate(zip(self.combos, [s.x, s.y, s.color])):
            combo.clear()
            if j == 0:
                combo.addItem("Source row", None)
            if j == 2:
                combo.addItem("Single color", None)
            for name in s.src.numeric.columns:
                combo.addItem(name, name)
            combo.setCurrentIndex(combo.findData(key) if key is not None else 0)
            combo.setEnabled(s.y is not None)
        for b, val in zip(self.logs, [s.logx, s.logy]):
            b.setChecked(val)
            b.setEnabled(s.y is not None)
        self.add.setEnabled(s.y is not None)
        self.swap.setEnabled(s.x is not None)
        self.dots.setValue(s.size)
        self.size_label.setText(str(s.size))
        self.tools["grid"].setChecked(s.grid)
        self.syncing = False

    def refresh(self, switching=False):
        s = self.s
        self.preview.populate(s)
        self.desk.show_study(s)
        self.selected.setText(f"{len(s.ids):,}")
        self.total.setText(f"/ {s.src.size:,} rows")
        fraction = len(s.ids) / s.src.size
        self.pct.setText("100%" if len(s.ids) == s.src.size else f"{fraction:.2%}")
        self.meter.setValue(round(fraction * 10000))
        self.rebuild_filters()
        if s.histogram_active:
            self.hist_settings.sync_context(s)
        self.scatter_dirty = s.histogram_active or s.page in (
            5,
            6,
            8,
            11,
            12,
            13,
            14,
            15,
            16,
            19,
            18,
            17,
        )
        if not self.scatter_dirty:
            self.redraw()
        self.focus_row(s.focus)
        self.preview_size()
        if s.page == 19 and not switching:
            self.page(19)
        if s.page == 18 and not switching:
            self.page(18)
        if s.page == 17 and not switching:
            self.page(17)
        if s.page == 16 and not switching:
            self.page(16)
        if s.page == 15 and not switching:
            self.page(15)
        if s.page == 14 and not switching:
            self.page(14)
        if s.page == 13 and not switching:
            self.page(13)
        if s.page == 12 and not switching:
            self.page(12)
        if s.page == 11 and not switching:
            self.page(11)
        if s.page == 6 and not switching:
            self.page(6)
        if s.page == 5 and not switching:
            self.scans.refresh()
        if s.page == 3 and not switching:
            self.change_histogram()

    def change_histogram(self):
        self.histogram.show_study(self.s)
        self._bindings[self.histogram] = self.s.excluded_style
        self.state.setText(
            "Ctrl + click to combine bins   ·   F8 for a Matplotlib copy   ·   Ctrl+L to filter"
        )

    def apply_interval(self, cuts):
        self.s.cuts.extend(cuts)
        self.s.refresh()
        self.refresh()
        if not self.histogram.d.n and len(self.s.ids):
            self.page(1)

    def go_to_point(self, row):
        self.page(0)
        self.focus_row(row)

    def redraw(self):
        s = self.s
        title, sub = (
            s.src.example[:2] if s.src.example else (s.src.path.stem, "CSV study")
        )
        if s.src.example and (s.x, s.y) != s.src.example[2:4]:
            title = f"{s.label(s.y)} vs {s.label(s.x)}"
        self.title.setText(title)
        self.title.setToolTip(title)
        omitted = len(s.ids) - len(s.drawn)
        note = f"{sub}   ·   {len(s.drawn):,} points" + (
            f"   ·   {omitted:,} omitted" if omitted else ""
        )
        self.subtitle.present(note, f"{len(s.drawn):,} points", f"{len(s.drawn):,}")
        self.subtitle.setToolTip(note)
        self.legend.fill(s)
        self.update_inspector()
        self.canvas.render_study(s)
        self.state.setText(
            f"{omitted:,} selected rows omitted from the plot. Check missing values, log scales and color."
            if omitted
            else "Click a point to inspect   ·   Scroll to zoom   ·   Double-click to fit"
        )

    def first_study(self, study, destination):
        study.page = 1
        self.add_study(study)
        if self.welcome is not None and self.welcome.guided.isChecked():
            self.next_steps.start()
        if destination == 1:
            return
        if not self.tabs.button(destination).isEnabled() or (
            destination not in (1, 2, 7, 20) and not study.src.numeric.width
        ):
            self.state.setText(
                "Opened in Data Studio   ·   Check the numeric columns needed by this view"
            )
            return
        self.page(destination)

    def in_welcome(self):
        return (
            getattr(self, "welcome", None) is not None
            and self.work.currentWidget() is self.welcome
        )

    def show_welcome(self):
        if self.welcome is None:
            from .welcome import Welcome

            self.welcome = Welcome(self)
            self.work.addWidget(self.welcome)
        self.nav.start.setChecked(True)
        if self.in_welcome():
            self.welcome.drop.setFocus()
            return
        self.restore_center()
        self.return_view = (
            self.work.currentWidget(),
            self.tabs.checkedId(),
            self.state.text(),
            self.export_button.isEnabled(),
            self.xy.text(),
        )
        self.welcome.resume.setVisible(self.s is not None or self.in_suite())
        if self.s is not None or self.in_suite():
            self.welcome.plan(1)
        self.work.setCurrentWidget(self.welcome)
        self.mark_home()
        self.export_button.setEnabled(False)
        self.state.setText(
            "Welcome   ·   Ctrl+O  Open files     /     Ctrl+K  Find a tool     /     Ctrl+Home  Welcome"
        )
        self.xy.clear()
        self.welcome.drop.setFocus(Qt.OtherFocusReason)

    def mark_home(self):
        current = self.tabs.checkedButton()
        if current:
            self.tabs.setExclusive(False)
            current.setChecked(False)
            self.tabs.setExclusive(True)
        self.nav.start.setChecked(True)
        self.nav.sync()
        self.nav.schedule()

    def leave_welcome(self):
        if not self.in_welcome():
            return
        self.restore_center()
        view, i, state, export, xy = self.return_view
        self.nav.start.setChecked(False)
        self.work.setCurrentWidget(view)
        self.tabs.button(i).setChecked(True)
        self.state.setText(state)
        self.xy.setText(xy)
        self.export_button.setEnabled(export)

    def in_suite(self):
        return (
            getattr(self, "suite", None) is not None
            and self.work.currentWidget() is self.suite
        )

    def prepare_suite(self):
        if self.suite is None:
            from .suite_ui import SuitePanel

            self.suite = SuitePanel(self)
            self.work.addWidget(self.suite)

    def browse_examples(self):
        self.find_tool(examples=True)

    def find_tool(self, *, examples=False):
        from .tool_search import Finder

        if reference.enabled():
            self.prepare_suite()
        tools = self.suite.tools if reference.enabled() else ()
        dialog = Finder(self, self.nav, tools, examples=examples)
        try:
            if not dialog.exec():
                return
            target = dialog.target
        finally:
            dialog.deleteLater()
            # Let Qt finish closing the finder before restoring keyboard navigation.
            QTimer.singleShot(0, self, self.restore_finder_focus)
        from PySide6.QtGui import QAction
        if isinstance(target, QAction):
            target.trigger()
            return
        if target is self.tabs.checkedButton():
            self.nav.changed(self.tabs.checkedId(), True)
            target.setFocus(Qt.OtherFocusReason)
            return
        if self.suite is not None and target in self.suite.tools:
            self.restore_center()
            if not self.in_suite():
                self.show_suite()
            self.suite.reveal_tool(target)
        if target.isEnabled():
            target.click()

    def restore_finder_focus(self):
        if (
            self.isVisible()
            and QApplication.activeWindow() is None
            and QApplication.activeModalWidget() is None
        ):
            self.activateWindow()

    def show_suite(self):
        if not reference.enabled():
            self.page(21)
            return
        if self.in_welcome():
            self.leave_welcome()
            if self.in_suite():
                return
        if self.in_suite():
            self.exit_focus()
            return
        self.leave_results()
        self.exit_focus()
        self.prepare_suite()
        self.prior_status = self.state.text()
        self.prior_tip = self.export_button.toolTip()
        self.suite.back.setVisible(self.s is not None)
        if self.suite.study is None:
            self.suite.switch(self.suite.mode)
        self.work.setCurrentWidget(self.suite)
        self.tabs.button(21).setChecked(True)
        self.export_button.setToolTip(
            "Export a new study with these settings   ·   Ctrl+E"
        )
        self.state.setText(
            "Suite studies    ·    Open a new study with the current settings    /    Ctrl+Shift+B   Suite"
        )
        self.xy.clear()

    def in_results(self):
        return self.work.currentIndex() == 1

    def leave_results(self, *_):
        self.leave_welcome()
        if self.in_results() or self.in_suite():
            self.work.setCurrentIndex(0)
            index = self.main.currentIndex()
            self.tabs.button(index).setChecked(True)
            self.export_button.setToolTip(self.prior_tip)
            self.state.setText(self.prior_status)

    def navigate(self, i):
        # The first four tools share one inspector. Preserve each scroll position.
        before = self.main.currentIndex()
        if before < 4 and self.work.currentWidget() is self.editor:
            self._scroll[before] = self.side_scroll.verticalScrollBar().value()
        # Constraints and robustness inspect their first available row on entry.
        # Keep those cursors independent of the row linked by Scatter and Table.
        if self.s is not None:
            group = before if before in (13, 14) else 0
            target = i if i in (13, 14) else 0
            self._inspected[group] = self.s.focus
            if target != group and target in self._inspected and i < 20:
                row = self._inspected[target]
                self.s.focus = row if row is not None and row in self.s.ids else None
        self.page(i, resume=True)
        if i < 4 and self.main.currentIndex() == i and i in self._scroll:
            self.side_scroll.verticalScrollBar().setValue(self._scroll[i])

    def bind_panel(self, panel, resume):
        """Keep live editors on sidebar navigation. Explicit data operations rebind."""
        s = self.s
        names = [self.sources.itemText(k) for k in range(self.sources.count())]
        current = self.sources.currentIndex()
        def inputs():
            # Studies own their source and presentation. Do not retain old dataframes.
            return (
                current, tuple(names),
                tuple((id(t), id(t.src), tuple(t.cuts), t.paused_cuts) for t in self.studies),
                s.fit if panel in (self.inference, self.stats) else None,
                id(s.constraints) if panel in (self.robust, self.adaptive, self.campaign) else None,
                id(s.robustness) if panel in (self.adaptive, self.campaign) else None,
                id(s.adaptive) if panel is self.campaign else None,
                s.focus if panel is self.scans else None,
            )

        if resume and self._bindings.get(panel) == inputs():
            return
        before = signature(s) if s.saved_state is not None else None
        if panel is self.distributions:
            panel.show_study(s, self.studies, names, current)
        else:
            panel.show_study(s, names, current)
        self._bindings[panel] = inputs()
        if before is not None:
            # A panel may lazily create its default configuration just by opening.
            for k, v in signature(s).items():
                if k not in ("source", "filters", "mapping", "quantities") and before[k] == s.saved_state[k]:
                    s.saved_state[k] = v

    def page(self, i, *, resume=False):
        if i == 21 and not reference.enabled():
            self.state.setText("Suite studies requires external reference files. Open tables with Ctrl+O.")
            return
        if self.in_welcome():
            if i != 21 and self.s is None:
                self.mark_home()
                self.welcome.plan(i)
                self.state.setText(
                    "Open a file or try an example to start "
                    + self.tabs.button(i).text()
                )
                self.welcome.drop.setFocus(Qt.OtherFocusReason)
                return
            self.leave_welcome()
            if (i == 20 and self.in_results()) or (i == 21 and self.in_suite()):
                return
        if i == 21:
            self.show_suite()
            return
        if self.in_suite():
            # Browsing Suite is not consent to replace an open study with its example.
            if self.s is not None:
                self.leave_results()
            elif not self.suite.mount():
                self.tabs.button(21).setChecked(True)
                return
            if i == self.main.currentIndex():
                return
        if i == 20:
            if self.in_results():
                self.leave_results()
                return
            if not self.s:
                self.tabs.button(self.main.currentIndex()).setChecked(True)
                return
            if self.main.currentIndex() == 1 and self.desk.timer.isActive():
                self.desk.changed()
            self.prior_status = self.state.text()
            self.prior_tip = self.export_button.toolTip()
            self.results.enter(resume=resume)
            self.tabs.button(20).setChecked(True)
            self.work.setCurrentIndex(1)
            self.export_button.setToolTip("Publish in a new folder   ·   Ctrl+E")
            self.state.setText(
                "Results   ·   Ctrl+E  New folder    /    Ctrl+Shift+S  Portable ZIP    /    Esc  Editor"
            )
            return
        if self.in_results():
            prior = self.main.currentIndex()
            self.leave_results()
            if i == prior:
                return
        if i == 19:
            if self.s is None or not self.s.src.numeric.width:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 19
            self.main.setCurrentIndex(19)
            self.tabs.button(19).setChecked(True)
            self.tabs.button(19).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export decision map, conditions, traces and study   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.decisions, resume)
            return
        if i == 18:
            if self.s is None or not self.s.src.numeric.width:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 18
            self.main.setCurrentIndex(18)
            self.tabs.button(18).setChecked(True)
            self.tabs.button(18).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export relationships, intervals, row map and figures   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.relations, resume)
            return
        if i == 17:
            if self.s is None:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 17
            self.main.setCurrentIndex(17)
            self.tabs.button(17).setChecked(True)
            self.tabs.button(17).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export distributions, weights, row map and figures   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.distributions, resume)
            return
        if i == 16:
            if self.s is None or self.s.src.numeric.width < 2:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 16
            self.main.setCurrentIndex(16)
            self.tabs.button(16).setChecked(True)
            self.tabs.button(16).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export campaign, all rounds and responses   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.campaign, resume)
            return
        if i == 15:
            if self.s is None or self.s.src.numeric.width < 2:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 15
            self.main.setCurrentIndex(15)
            self.tabs.button(15).setChecked(True)
            self.tabs.button(15).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export ranked batch, input coordinates and maps   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.adaptive, resume)
            return
        if i == 14:
            if self.s is None or not self.s.src.numeric.width:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 14
            self.main.setCurrentIndex(14)
            self.tabs.button(14).setChecked(True)
            self.tabs.button(14).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export scenarios, sensitivity and figures   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.robust, resume)
            return
        if i == 13:
            if self.s is None or not self.s.src.numeric.width:
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 13
            self.main.setCurrentIndex(13)
            self.tabs.button(13).setChecked(True)
            self.tabs.button(13).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export bounds, decisions, passing rows and plots   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.constraints, resume)
            return
        if i == 12:
            if self.s is None or not self.s.src.numeric.width:
                return
            if 11 in self.s.pending_edits:
                self.page(11)
                self.tabs.button(11).setChecked(True)
                self.state.setText("Run or reset the edited fit before inference.")
                return
            if (
                self.main.currentIndex() == 12
                and self.inference.s is self.s
                and self.inference.same_inputs()
            ):
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 12
            self.main.setCurrentIndex(12)
            self.tabs.button(12).setChecked(True)
            self.tabs.button(12).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export likelihood scans, hypothesis comparison and simulations   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.inference, resume)
            return
        if i == 11:
            if self.s is None or not self.s.src.numeric.width:
                return
            if (
                self.main.currentIndex() == 11
                and self.stats.s is self.s
                and self.stats.dirty
            ):
                return
            self.exit_focus()
            self.side.hide()
            self.s.page = 11
            self.main.setCurrentIndex(11)
            self.tabs.button(11).setChecked(True)
            self.tabs.button(11).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export fit, errors, tables, covariance and figure   ·   Ctrl+E"
            )
            self.xy.clear()
            self.bind_panel(self.stats, resume)
            return
        if i == 10:
            if self.composer.doc is not None:
                self.open_page()
            elif self.s is None:
                self.start_composer()
            else:
                self.open_studio()
                if self.main.currentIndex() == 9:
                    self.send_plot("new")
            return
        if i == 9 and self.s is not None:
            self.open_studio()
            return
        if self.main.currentIndex() == 9 and self.studio.timer.isActive():
            self.studio.flush()
        if self.s is None:
            return
        if i == 7:
            self.enter_match(resume=resume)
            return
        if i == 5 and self.s.src.numeric.width < 2:
            return
        if i == 3 and self.s.y is None:
            return
        self.exit_focus()
        if i == 8:
            if not self.s.src.numeric.width:
                return
            self.side.hide()
            self.s.page = 8
            self.main.setCurrentIndex(8)
            self.tabs.button(8).setChecked(True)
            self.tabs.button(8).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export cutflow, reusable rules, passing records, audit and figure   ·   Ctrl+E"
            )
            self.xy.clear()
            self.state.setText(
                "Full source   ·   Cuts evaluated together   ·   Use selection opens an independent study   ·   Ctrl+S saves all regions"
            )
            self.bind_panel(self.regions, resume)
            return
        if i == 6:
            if self.s.src.numeric.width < 1:
                return
            self.side.hide()
            self.s.page = 6
            self.main.setCurrentIndex(6)
            self.tabs.button(6).setChecked(True)
            self.tabs.button(6).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export selected data, full diagnostics and preview   ·   Ctrl+E"
            )
            self.xy.setText("")
            self.state.setText(
                "Resume draft to continue editing   ·   Only applied columns are saved"
                if self.s.formula_draft else
                "Click a point to inspect   ·   Double-click a selected row for Table   ·   Units are labels only"
                if self.s.active_formula else
                "New   ·   Build and preview an observable   ·   Units are labels only"
            )
            self.bind_panel(self.obs, resume)
            return
        if i == 5:
            self.side.hide()
            self.s.page = 5
            self.main.setCurrentIndex(5)
            self.tabs.button(5).setChecked(True)
            self.tabs.button(5).setFocus(Qt.OtherFocusReason)
            self.export_button.setToolTip(
                "Export scan matrix, projection, statistics and selected rows   ·   Ctrl+E"
            )
            self.xy.setText("")
            self.state.setText(
                "Drag to intersect constraints   ·   Click a row to highlight   ·   Double-click for source   ·   Ctrl+Z to undo"
            )
            self.bind_panel(self.scans, resume)
            return
        if i == 4:
            self.side.hide()
            self.main.setCurrentIndex(4)
            self.tabs.button(4).setChecked(True)
            self.tabs.button(4).setFocus(Qt.OtherFocusReason)
            self.xy.setText("")
            self.export_button.setToolTip(
                "Export visible curves and their data   ·   Ctrl+E"
            )
            if not resume or self.curves.binding != self.curves.inputs():
                self.curves.refresh()
            return
        self.side.show()
        self.revision_tools.setVisible(i in (1, 2))
        self.row_style.setVisible(i == 1 and bool(self.s.cuts or self.s.paused_cuts))
        if i == 1:
            self.desk.profiles()
        if i in (0, 3):
            self.s.last_hist = i == 3
        self.s.page = i
        hist = self.s.histogram_active
        if hist:
            if self.s.hist is None:
                self.s.hist = default_spec(self.s)
            self.hist_settings.sync(self.s)
            if i == 3:
                h = self.histogram
                if (not resume or h.s is not self.s or h.source_ids is not self.s.ids
                        or h.source_ref is not self.s.src or h.d is None
                        or h.d.spec != self.s.hist or self._bindings.get(h) != self.s.excluded_style):
                    self.change_histogram()
                else:
                    self.state.setText("Ctrl + click to combine bins   ·   F8 for a Matplotlib copy   ·   Ctrl+L to filter")
        elif self.scatter_dirty:
            self.scatter_dirty = False
            self.redraw()
        self.export_button.setToolTip(
            "Export histogram and selection   ·   Ctrl+E"
            if hist
            else "Export scatter and selection   ·   Ctrl+E"
        )
        self.plot_slot.setVisible(i in (0, 3))
        self.histogram.controls.setVisible(i == 3)
        self.canvas.controls.setVisible(i == 0)
        self.scatter_settings.setVisible(not hist)
        self.hist_settings.setVisible(hist)
        self.tabs.button(i).setChecked(True)
        self.tabs.button(i).setFocus(Qt.OtherFocusReason)
        self.main.setCurrentIndex(i)
        self.xy.setText("")
        if i == 0:
            self.preview_size()
            self.canvas.draw_idle()
            self.state.setText(
                self.subtitle.toolTip()
                if len(self.s.drawn) < len(self.s.ids)
                else "Click a point to inspect   ·   Scroll to zoom   ·   Double-click to fit"
            )
        elif i != 3:
            self.state.setText(
                "Click a header to sort   ·   Ctrl+F to search   ·   Ctrl+C copies original cells   ·   Ctrl+I to import"
                if i == 1
                else "Profiles describe all source records. Filters apply to both plots and the table."
            )
        self.focus_row(self.s.focus)

    def unfocus_excluded(self):
        self.preview.selectionModel().clear()
        self.focus_row(None)

    def unfocus(self):
        for table in [self.preview, self.tables[0]]:
            table.selectionModel().clear()
        self.focus_row(None)

    def update_inspector(self):
        s = self.s
        row = s.focus
        self.inspector.setVisible(
            row is not None and s.y is not None and not s.histogram_active
        )
        if row is None or s.y is None:
            return
        self.point_id.setText(
            f"Source row {row + 1:,}" + ("  ·  not plotted" if row not in s.drawn else "")
        )
        for j, key in enumerate([s.x, s.y, s.color]):
            wrapper, value = self.point_values[j]
            wrapper.setVisible(j != 2 or key is not None)
            if j == 2 and key is None:
                continue
            raw = str(row + 1) if key is None else s.src.raw.item(int(row), key)
            value.setText(raw or "Blank")
            value.setToolTip(f"{s.label(key)}   ·   {raw or 'Blank'}")

    def focus_row(self, row):
        if self.s is None:
            return
        if row is not None and row not in self.s.ids:
            return
        self.s.focus = row
        self.update_inspector()
        if not self.scatter_dirty:
            self.canvas.mark(row)
        self.row_label.setText(f"   /   Row {row + 1:,}" if row is not None else "")
        self.preview.highlight(row)
        self.tables[0].highlight(row)

    def mapping(self, *_):
        if self.syncing or self.s is None:
            return
        s = self.s
        s.x, s.y, s.color = [c.currentData() for c in self.combos]
        s.logx, s.logy = [b.isChecked() for b in self.logs]
        self.swap.setEnabled(s.x is not None)
        s.refresh()
        self.desk.profiles()
        self.desk.grid.viewport().update()
        self.redraw()

    def swap_axes(self):
        s = self.s
        if s.x is None:
            return
        s.x, s.y = s.y, s.x
        s.logx, s.logy = s.logy, s.logx
        s.refresh()
        self.sync()
        self.desk.profiles()
        self.desk.grid.viewport().update()
        self.redraw()

    def update_size(self, n):
        if self.s is None or self.syncing:
            return
        self.s.size = n
        self.size_label.setText(str(n))
        if self.canvas.artist is not None:
            self.redraw()

    def toggle_grid(self):
        self.s.grid = self.tools["grid"].isChecked()
        self.redraw()

    def toggle_preview(self):
        self.s.preview = not self.s.preview
        self.preview_size()

    def preview_size(self):
        if self.s is None:
            return
        opened = self.s.preview
        self.preview.setVisible(opened)
        self.collapse.setIcon(icon("down" if opened else "up"))
        count = max(2, min(6, (self.height() - 615) // 75 + 2))
        self.tray.setFixedHeight(84 + count * 31 if opened else 46)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "nav"):
            self.nav.adapt(self.width(), self.height())
        if hasattr(self, "tray"):
            self.preview_size()
            compact = self.height() < 690
            self.side_content.setSpacing(5 if compact else 10)
            self.scatter_settings.layout().setSpacing(4)
            self.side_content.setContentsMargins(
                18 if compact else 20,
                9 if compact else 18,
                18 if compact else 20,
                5 if compact else 14,
            )
            self.side.set_panel_width(258 if e.size().width() < 1140 else 288)
            self.body.setContentsMargins(
                14 if self.width() < 1200 else 20,
                13 if self.height() < 780 else 18,
                14 if self.width() < 1200 else 20,
                0,
            )

    def focus_plot(self):
        if self.in_results():
            self.leave_results()
        if self.main.currentIndex() == 19:
            self.decisions.focus_mode()
            return
        if self.main.currentIndex() == 18:
            self.relations.focus_mode()
            return
        if self.main.currentIndex() == 17:
            self.distributions.focus_mode()
            return
        if self.main.currentIndex() == 16:
            self.campaign.focus_mode()
            return
        if self.main.currentIndex() == 15:
            self.adaptive.focus_mode()
            return
        if self.main.currentIndex() == 14:
            self.robust.focus_mode()
            return
        if self.main.currentIndex() == 13:
            self.constraints.focus_mode()
            return
        if self.main.currentIndex() == 12:
            self.inference.focus_mode()
            return
        if self.main.currentIndex() == 11:
            self.stats.focus_mode()
            return
        if self.main.currentIndex() == 10:
            self.composer.focus_mode()
            return
        if self.main.currentIndex() == 9:
            self.studio.focus_mode()
            return
        if self.main.currentIndex() in (6, 7, 8):
            return
        if self.main.currentIndex() == 5:
            self.scans.focus_mode()
            return
        if self.main.currentIndex() == 4:
            self.curves.expand()
            return
        if self.s is None:
            return
        if self.s.page not in (0, 3):
            self.page(3 if self.s.last_hist else 0)
        self.immersive = not self.immersive
        self.tray.setVisible(not self.immersive)
        self.histogram.tray.setVisible(not self.immersive)
        self.side.setVisible(not self.immersive)
        for b in (self.tools["expand"], self.histogram.big):
            b.setIcon(icon("collapse" if self.immersive else "expand"))

    def exit_focus(self):
        if self.in_suite():
            if self.s is not None:
                self.leave_results()
            return
        if self.in_results():
            self.leave_results()
            return
        if hasattr(self, "decisions") and self.decisions.immersive:
            self.decisions.focus_mode()
        if hasattr(self, "relations") and self.relations.immersive:
            self.relations.focus_mode()
        if hasattr(self, "distributions") and self.distributions.immersive:
            self.distributions.focus_mode()
        if hasattr(self, "campaign") and self.campaign.immersive:
            self.campaign.focus_mode()
        if hasattr(self, "adaptive") and self.adaptive.immersive:
            self.adaptive.focus_mode()
        if hasattr(self, "robust") and self.robust.immersive:
            self.robust.focus_mode()
        if hasattr(self, "constraints") and self.constraints.immersive:
            self.constraints.focus_mode()
        if hasattr(self, "inference") and self.inference.immersive:
            self.inference.focus_mode()
        if hasattr(self, "stats") and self.stats.immersive:
            self.stats.focus_mode()
        if hasattr(self, "composer") and self.composer.immersive:
            self.composer.focus_mode()
        if hasattr(self, "studio") and self.studio.immersive:
            self.studio.focus_mode()
        if hasattr(self, "scans") and self.scans.immersive:
            self.scans.focus_mode()
        if hasattr(self, "curves") and self.curves.immersive:
            self.curves.expand()
        if self.immersive:
            self.focus_plot()

    def rebuild_filters(self):
        rows = self.s.filter_rows()
        self.filter_header.count = (
            f"{len(self.s.cuts)}/{len(rows)}" if self.s.paused_cuts else str(len(rows))
        )
        self.filter_header.status = (
            "" if self.s.cuts else "All filters paused" if rows else "No filters applied"
        )
        self.filter_header.setAccessibleDescription(self.filter_header.status)
        self.filter_header.update()
        while self.filters.count():
            w = self.filters.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.filter_box.setVisible(bool(rows))
        self.clear.setVisible(bool(rows))
        self.row_style.setVisible(self.s.page == 1 and bool(rows))
        for pos, (j, cut) in enumerate(rows):
            block, r = stack(False, (4, 3, 3, 3), 0, "pill")
            description = f"{cut.name} {cut.op} {cut.text.strip()}"
            edit = btn(
                "", "edit", "Edit filter    ·    " + description, size=27, isize=14
            )
            edit.setFixedWidth(27)
            text = btn(font_elide(description, 116), hint=description, size=27)
            text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            text.setStyleSheet("text-align:left;color:#e1def4;")
            remove = btn("", "close", "Remove filter", size=26, isize=15)
            on = j is not None
            hint = ("Pause filter" if on else "Enable filter") + "   ·   " + description
            toggle = btn("On" if on else "Off", hint=hint, kind="tiny", size=26)
            toggle.setFixedWidth(42)
            toggle.setCheckable(True)
            toggle.setChecked(on)
            toggle.setAccessibleName(hint)
            toggle.clicked[bool].connect(lambda _, k=pos: self.change_filter(k))
            if on:
                edit.clicked[bool].connect(lambda _, k=j: self.edit_filter(k))
                text.clicked[bool].connect(lambda _, k=j: self.edit_filter(k))
            else:
                for b in (edit, text):
                    b.setEnabled(False)
                    b.setToolTip("Enable to edit   ·   " + description)
                text.setStyleSheet("text-align:left;")
            remove.clicked[bool].connect(lambda _, k=pos: self.change_filter(k, remove=True))
            r.addWidget(edit)
            r.addWidget(text, 1)
            r.addWidget(toggle)
            r.addWidget(remove)
            self.filters.addWidget(block)

    def new_filter(self):
        self.leave_results()
        if self.main.currentIndex() in (9, 10):
            self.state.setText("Switch to the source view to edit filters.")
            return
        if self.main.currentIndex() == 8:
            self.regions.edit()
            return
        if self.main.currentIndex() == 7:
            self.state.setText(
                "Use Subset of B or build a study to apply numeric cuts."
            )
            return
        if self.main.currentIndex() == 4:
            self.page(1)
        self.edit_filter(None)

    def edit_filter(self, i, take=False):
        if self.main.currentIndex() == 11 and self.stats.dirty:
            self.state.setText(
                "Apply or reset Statistics settings before changing cuts."
            )
            return
        s = self.s
        if not s or not s.src.numeric.columns:
            return
        dialog = FilterDialog(s, self, i)
        if i is None and self.main.currentIndex() == 6 and s.active_formula:
            dialog.column.setCurrentText(s.active_formula)
        if i is None and s.histogram_active:
            dialog.column.setCurrentText(s.hist.field)
        if take:
            dialog.from_row()
        if dialog.exec() == QDialog.Accepted:
            self.record_filters()
            if dialog.row_display is not None:
                self.desk.scope.setCurrentIndex(dialog.row_display.currentIndex())
            if dialog.excluded is not None:
                s.excluded_style = dialog.excluded.currentText()
            if i is None:
                s.cuts.append(dialog.cut)
            else:
                s.cuts[i] = dialog.cut
            s.scan_undo.clear()
            s.refresh()
            if self.s is s:
                self.refresh()
        dialog.deleteLater()

    def record_filters(self):
        s = self.s
        s.filter_undo.append((signature(s)["source"], tuple(s.filter_rows()), s.focus))
        del s.filter_undo[:-30]

    def undo_filter_change(self):
        s = self.s
        if not s or not s.filter_undo or self.main.currentIndex() not in (0, 1, 2, 3, 6):
            return
        source, rows, focus = s.filter_undo.pop()
        if source != signature(s)["source"]:
            s.filter_undo.clear()
            return
        s.set_filter_rows((idx is not None, c) for idx, c in rows)
        s.focus = focus
        self.filters_changed()
        self.state.setText(f"Filters restored   ·   {len(s.cuts)} active   ·   {len(s.paused_cuts)} paused")
        self.update_study_badge()

    def change_filter(self, pos, remove=False):
        self.record_filters()
        rows = [(index is not None, cut) for index, cut in self.s.filter_rows()]
        if remove:
            rows.pop(pos)
        else:
            active, cut = rows[pos]
            rows[pos] = (not active, cut)
        self.s.set_filter_rows(rows)
        self.filters_changed()

    def remove_filter(self, i):
        pos = next(k for k, (index, _) in enumerate(self.s.filter_rows()) if index == i)
        self.change_filter(pos, remove=True)

    def clear_filters(self):
        if not self.s.filter_rows():
            return
        self.record_filters()
        self.s.set_filter_rows([])
        self.filters_changed()
        self.state.setText("Filters cleared   ·   Ctrl+Z to undo")
        self.update_study_badge()

    def filters_changed(self):
        self.s.scan_undo.clear()
        self.s.refresh()
        self.refresh()

    def message(self, title, txt, error=False):
        box = QMessageBox(self)
        box.setTextFormat(Qt.PlainText)
        box.setWindowTitle("HEP Data Studio")
        box.setText(title)
        box.setInformativeText(txt)
        box.setIcon(QMessageBox.Warning if error else QMessageBox.Information)
        box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.exec()

    def save(self):
        if self.in_suite() and not self.suite.mount():
            return
        if self.in_results():
            self.results.publish(False)
            return
        if self.main.currentIndex() == 1 and self.desk.timer.isActive():
            self.desk.changed()
        s = self.s
        if s is None:
            return
        decision = self.main.currentIndex() == 19
        if decision and not self.decisions.ready():
            return
        rel = self.main.currentIndex() == 18
        if rel and not self.relations.ready():
            return
        dist = self.main.currentIndex() == 17
        if dist and not self.distributions.ready():
            return
        campaign = self.main.currentIndex() == 16
        if campaign and self.campaign.c is None:
            self.state.setText("Set up an adaptive plan first.")
            return
        adaptive = self.main.currentIndex() == 15
        if adaptive and self.adaptive.a is None:
            self.state.setText("Check the adaptive scan settings first.")
            return
        robust = self.main.currentIndex() == 14
        if robust and self.robust.e is None:
            self.state.setText("Choose a valid study before saving or exporting.")
            return
        constraints = self.main.currentIndex() == 13
        if constraints and not self.constraints.a.results:
            self.state.setText("Add a constraint before saving or exporting.")
            return
        inference = self.main.currentIndex() == 12
        if inference and not self.inference.ready():
            return
        statistics = self.main.currentIndex() == 11
        if statistics and not self.fit_output_ready():
            return
        composition = self.main.currentIndex() == 10
        if composition and not self.composer.ready():
            return
        plot = self.main.currentIndex() == 9
        if plot and not self.studio.ready():
            return
        region = self.main.currentIndex() == 8
        match = self.main.currentIndex() == 7
        if match and self.match.m is None:
            self.state.setText("Choose two sources and distinct keys before exporting.")
            return
        scan = self.main.currentIndex() == 5
        expr = self.main.currentIndex() == 6
        if expr:
            if not self.observable_ready():
                return
            if not s.active_formula:
                self.obs.tell("Choose or apply a column before exporting.", "#ffc583")
                return
        comparison = self.main.currentIndex() == 4
        if comparison and not any(len(t.order) for t in self.curves.traces):
            self.message(
                "Nothing to export",
                "Show at least one series with a drawable sample.",
                True,
            )
            return
        original = self.export_ticket()
        dest = QFileDialog.getExistingDirectory(
            self, "Choose a parent folder for this export", self.directory
        )
        if not dest:
            self.state.setText("Export cancelled. Previous results are unchanged.")
            return
        try:
            target = self.publish(dest, False, original)
        except Exception as e:  # noqa: BLE001
            self.state.setText("Export failed. Choose another destination and retry.")
            self.message("Could not export the study", str(e), True)
            return
        self.state.setText(f"Saved in {target.name}")
        if decision:
            self.message(
                "Decisions exported",
                f"Figures, study, decisions and operands\n\n{target}",
            )
            return
        if rel:
            self.message(
                "Relationships exported",
                f"Figures, study, membership and coordinates\n\n{target}",
            )
            return
        if dist:
            self.message(
                "Distributions exported",
                f"Figures, project, values and row map\n\n{target}",
            )
            return
        if campaign:
            self.message(
                "Campaign exported", f"Project, all rounds and receipts\n\n{target}"
            )
            return
        if adaptive:
            self.message(
                "Adaptive scan exported", f"Plan, support and figures\n\n{target}"
            )
            return
        if robust:
            self.message(
                "Robustness exported",
                f"Figures, scenario grid and row decisions\n\n{target}",
            )
            return
        if constraints:
            self.message(
                "Constraints exported",
                f"Figures, decisions, selected rows and curve data\n\n{target}",
            )
            return
        if inference:
            self.message(
                "Inference exported",
                f"Figures, profiles, tables and simulation results\n\n{target}",
            )
            return
        if statistics:
            self.message(
                "Statistics exported",
                f"PDF, SVG, PNG, statistical results and CSV tables\n\n{target}",
            )
            return
        if composition:
            self.message(
                "Figure Composer exported",
                f"PDF, SVG, PNG, all panel tables and composition settings\n\n{target}",
            )
            return
        if plot:
            self.message(
                "Plot Studio exported",
                f"PDF, SVG, PNG, tabulated data and reusable style\n\n{target}",
            )
            return
        if region:
            self.message(
                "Regions exported",
                f"{len(self.regions.flow.ids):,} pass    ·    Cutflow, audit, rules and PDF\n\n{target}",
            )
            return
        if match:
            summary = (
                f"{len(self.match.m.output):,} rows   ·   Matched CSV and audit"
                if self.match.m.output
                else "Audit only   ·   No output table"
            )
            self.message("Match exported", f"{summary}\n\n{target}")
            return
        if expr:
            detail = (
                "CSV, JSON, PDF, SVG and PNG"
                if (target / "projection.pdf").exists()
                else "CSV and JSON   ·   No representable points"
            )
            self.message(
                "Observables exported",
                f"{len(s.ids):,} selected records   ·   Diagnostics include all source rows\n{detail}\n\n{target}",
            )
            return
        if scan:
            self.message(
                "Scan exported",
                f"{len(s.ids):,} selected rows   ·   Matrix, projection, CSV and JSON\n\n{target}",
            )
            return
        if comparison:
            traces = self.curves.traces
            self.message(
                "Comparison exported",
                f"{len(traces)} series   ·   {sum(len(t.order) for t in traces):,} plotted samples\nCSV, JSON, SVG, PDF and PNG\n\n{target}",
            )
            return
        count = measure(s).n if s.histogram_active else len(s.drawn)
        what = "in range" if s.histogram_active else "points"
        fig = "SVG, PDF and PNG" if count else "No figure. No drawable records."
        if s.histogram_active:
            fig += "   ·   bins.csv"
        self.message(
            "Export complete",
            f"{len(s.ids):,} selected records   ·   {count:,} {what}\n{fig}\nCSV tables and study metadata\n\n{target}",
        )

    def export_ticket(self):
        if self.main.currentIndex() == 1 and self.desk.timer.isActive():
            self.desk.changed()
        i = self.main.currentIndex()
        current = self.main.currentWidget()
        settings = {
            0: (self.s.view, self.s.grid, self.s.size),
            1: self.s.table_view,
            2: self.s.table_view,
            3: self.s.hist,
            5: self.s.scan,
            6: (
                self.s.active_formula,
                self.s.preview_axis,
                self.s.preview_log,
                self.s.preview_ref,
            ),
            8: self.s.regions,
            9: self.studio.design,
            11: (self.s.fit, self.s.fit_quantities),
            12: self.s.profile,
            13: self.s.constraints,
            14: self.s.robustness,
            15: self.s.adaptive,
            17: self.s.distribution,
            18: self.s.relationship,
            19: self.s.decisions,
        }
        control = {
            7: "m",
            9: "chart",
            10: "doc",
            11: "c",
            12: "r",
            16: "c",
            17: "r",
            18: "r",
            19: "a",
        }.get(i)
        token = id(getattr(current, control, None)) if control else 0
        return (
            id(self.s),
            i,
            publications.identity(self.s),
            token,
            repr(settings.get(i)) if i != 19 else self.s.decisions,
        )

    def publish(self, path, compressed=False, ticket=None):
        reason = pending(self)
        if reason:
            raise ValueError(reason)
        if ticket is not None and ticket != self.export_ticket():
            raise ValueError(
                "Study or selection changed. Review the current result and retry."
            )
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            target, doc = publications.publish(path, self.build_publication, compressed)
        finally:
            QApplication.restoreOverrideCursor()
        self.directory = str(target.parent)
        self.results.remember(target, doc)
        return target

    def build_publication(self, dest):
        s = self.s
        page = self.main.currentIndex()
        if page == 11 and (self.stats.s is not s or not self.stats.ready()):
            raise ValueError("Run or reset the fit before exporting.")
        info = describe(self)
        target = (
            decision_io.export(s, dest)
            if page == 19
            else relationship_io.export(s, dest)
            if page == 18
            else distribution_io.export(s, dest)
            if page == 17
            else campaign_io.export(self.campaign.c, dest)
            if page == 16
            else adaptive_io.export(s, dest)
            if page == 15
            else robust_io.export(s, dest)
            if page == 14
            else constraint_io.export(s, dest)
            if page == 13
            else profile_io.export(s, self.inference.r, dest)
            if page == 12
            else export_studio(self.stats.c, plot_defaults(self.stats.c), dest)
            if page == 11
            else export_composition(self.composer.doc, dest)
            if page == 10
            else export_studio(self.studio.chart, self.studio.design, dest)
            if page == 9
            else export_regions(s, dest)
            if page == 8
            else export_match(self.match.m, dest)
            if page == 7
            else export_observables(s, dest)
            if page == 6
            else export_scan(s, dest)
            if page == 5
            else save_curves(self.curves.board, dest)
            if page == 4
            else export(s, dest)
        )

        embedded = {
            16: "campaign.hds",
            17: "distribution.hds",
            18: "relationship.hds",
            19: "decisions.hds",
        }
        name = embedded.get(page, "study.hds")
        if page not in embedded:
            self.write_project(target / name)
        return target, name, info


def font_elide(text, width):
    from PySide6.QtGui import QFontMetrics

    return QFontMetrics(font(13)).elidedText(text, Qt.ElideRight, width)
