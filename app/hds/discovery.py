# SPDX-License-Identifier: GPL-3.0-only
"""Shared example actions and destinations for the keyboard finder."""
import re
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QPushButton, QScrollArea
from .style import icon, MINT, LAV


class ExampleActions(QMenu):
    """Retain the native actions for integrations, never show a cascading menu."""
    browse = Signal()

    def begin(self, goal):
        self.goal = goal

    def addAction(self, *args):
        action = super().addAction(*args)
        action.setProperty("goal", self.goal)
        return action


def bind_examples(button, actions):
    if isinstance(actions, ExampleActions):
        button.clicked.connect(actions.browse.emit)
        button.setToolTip("Browse examples by goal or physics topic")
        button.setAccessibleName("Browse examples")
    else:
        button.setMenu(actions)


class ExamplesButton(QPushButton):
    def __init__(self, text):
        super().__init__(text)
        self.catalog = ExampleActions(self)
        bind_examples(self, self.catalog)

    def menu(self):
        return self.catalog


TOPICS = {
    "Dark matter": r"zpportal|singlet|dark matter|relic|hdms|xenon|\bxe\b|direct detection|higgs portal",
    "Neutrinos": r"neutrino|pmns",
    "Muons": r"muon|voigt|exercise (?:0[34]|1[01])|drell",
    "Hadron physics": r"pion|armenteros|v[0⁰]|kaon|lambda",
    "Collider physics": r"hcs|recoil|mass spectrum|resonance",
    "Particle models": r"model coefficients",
}


def examples(window, Tool):
    for a in window.samples.menu().actions():
        if a.isSeparator():
            continue
        name = " ".join(a.text().replace("&&", "&").split())
        goal = a.property("goal")
        topic = next((k for k, pattern in TOPICS.items() if re.search(pattern, name, re.I)),
                     "General methods")
        detail = goal + "   ·   " + topic
        match = re.match(r"Exercise (\d+)", name)
        alias = "examples ejemplo"
        if match:
            i = int(match.group(1))
            alias += f" exercise {i} hds ex{i:02} ejercicio {i} ejercicio {i:02}"
            if i >= 10:
                alias += " fit dimuon resonance statistics boson z"
        if a.icon().isNull():
            a.setIcon(icon("library", MINT))
        yield Tool(a, name, detail, "Example", "", alias, goal, topic)


def commands(window, owner, Tool):
    w = window
    s = w.s
    no_data = "Open data (Ctrl+O) or choose an example first." if s is None else ""
    numeric = no_data or ("Select a study with a numeric column." if not s.src.numeric.width else "")

    def add(title, detail, key, symbol, fn, aliases="", need=""):
        a = QAction(icon(symbol, LAV), title, owner)
        a.triggered.connect(lambda checked=False: fn())
        return Tool(a, title, detail, "Action", key, aliases, reason=need)

    def page(i):
        if w.centered is not None:
            w.restore_center()
        if w.main.currentIndex() != i or w.work.currentWidget() is not w.editor:
            w.navigate(i)
        w.exit_focus()

    def focus(panel, target):
        if panel.side.header.isChecked():
            panel.side.header.click()
        parent = target.parentWidget()
        while parent is not None and parent is not panel:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(target, 8, 12)
            parent = parent.parentWidget()
        target.setFocus(Qt.OtherFocusReason)

    def distribution():
        page(17)
        focus(w.distributions, w.distributions.controls["split"])

    def fitting(derived):
        page(11)
        view = w.stats
        if not derived:
            focus(view, view.model)
        elif view.derived.isEnabled() and view.c and view.c.statistics.fitted and not view.dirty:
            view.derived.click()
            view.derived.setFocus(Qt.OtherFocusReason)
        else:
            focus(view, view.apply if view.dirty else view.model)
            w.state.setText("Choose a model and run a successful fit to unlock Derived quantities.")

    def edit_bins():
        page(3)
        w.hist_settings.edit()

    def find_rows():
        page(1)
        w.desk.search.setFocus()
        w.desk.search.selectAll()

    def filters():
        if w.work.currentWidget() is not w.editor or w.main.currentIndex() in (4, 7, 9, 10):
            page(1)
        w.new_filter()

    def summary():
        page(1)
        w.summary_button.click()

    def guide():
        if not w.guide_btn.isChecked():
            w.guide_btn.click()
        w.guide.find.setFocus(Qt.OtherFocusReason)

    active = no_data or ("Resume the study or open Data Studio first." if w.in_welcome() else "")
    snapshot = active
    if not snapshot and (w.work.currentWidget() is not w.editor or w.main.currentIndex() not in (0, 1, 2, 3)):
        snapshot = "Open Data Studio, Scatter, Columns or Histogram first."
    yield add("Open data", "Open a table, .hds project or .zip result", "Ctrl+O", "folder", w.open_dialog, "abrir datos csv")
    yield add("Open project", "Open a saved study or result (.hds)", "Ctrl+Shift+O", "folder", w.open_comparison, "abrir proyecto result")
    yield add("Import data", "Choose columns, delimiter and types", "Ctrl+I", "table", lambda: w.staged("Import"), "importar")
    yield add("Find values", "Data Studio · Search rows", "Ctrl+F", "search", find_rows, "buscar filas datos", no_data)
    yield add("Save table snapshot", "Data Studio · Save the table without the fit", "Ctrl+Alt+S",
              "save", w.table_snapshot, "guardar tabla", snapshot)
    yield add("Toggle inspector", "Collapse or reveal the right panel", "Ctrl+J", "split",
              w.toggle_inspector, "panel derecho")
    yield add("Center workspace", "Show or hide both sidebars", "F10", "expand",
              w.toggle_center, "centrar")
    yield add("Save study", "Save the current study or analysis", "Ctrl+S", "save", w.save_shortcut, "guardar proyecto save project", active)
    yield add("Export", "Export the current analysis", "Ctrl+E", "download", w.save, "exportar", active)
    yield add("Selection summary", "Data Studio · Summarize selected rows", "", "table", summary, "resumen mean median promedio", no_data)
    yield add("Add filter", "Choose a column and a cut", "Ctrl+L", "filter", filters, "filters filtro filtros cut add cut", numeric)
    yield add("Histogram binning", "Histogram · Edit bin edges and range", "", "hist", edit_bins, "edit bins ancho intervalos", numeric)
    yield add("Split by", "Distributions · Compare groups in one file", "", "distribution", distribution, "group samples populations region agrupar", no_data)
    yield add("Fit model", "Statistics · Select the fit function", "", "statistics", lambda: fitting(False), "ajuste modelo poisson", numeric)
    yield add("Derived quantities", "Statistics · Requires a fitted model. Review or run the fit here.",
              "", "fx", lambda: fitting(True), "lifetime vida media cantidades derivadas tau", numeric)
    yield add("Guide", "Show the steps for this view", "F1", "help", guide, "locate ayuda guia")
    yield add("Change theme", "Switch light and dark mode", "Ctrl+Shift+M", "hue",
              lambda: w.current_inspector().header.theme.click(), "tema claro oscuro")
    yield add("Browse examples", "Filter all examples by goal or physics topic", "", "library", w.browse_examples, "ejemplos catalog")
    yield add("Manual", "Offline instructions for each tool", "Shift+F1", "library", lambda: w.support("Manual"), "ayuda help handbook instructions")
    yield add("Practice exercises", "Open the scientific workbook", "", "library", lambda: w.support("Exercises"), "learning lessons ejercicios")
    yield add("Recovery", "Create or open a separate local study copy", "", "folder", lambda: w.support("Recovery"), "recuperar respaldo backup restaurar")
    yield add("About HEP Data Studio", "Version, credits and bundled software", "", "help", lambda: w.support("About"), "acerca version credits")
