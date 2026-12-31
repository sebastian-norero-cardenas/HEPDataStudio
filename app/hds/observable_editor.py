# SPDX-License-Identifier: GPL-3.0-only
"""Owned formula editor. Use the same validation and draft as the Observables panel."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QHBoxLayout, QHeaderView, QMenu, QSizePolicy,
    QTableView, QVBoxLayout,
)

from .dialogs import StudioDialog
from .style import LAV, MINT, MUTE, SUB, TEXT, btn, label, stack, symbol


# The templates match exact field names. A unit cannot be inferred from names alone.
TEMPLATES = (
    ("Pair invariant mass", "m_pair", "E1 E2 px1 px2 py1 py2 pz1 pz2",
     "sqrt((E1+E2)^2-(px1+px2)^2-(py1+py2)^2-(pz1+pz2)^2)"),
    ("Transverse momentum", "pT", "px py", "hypot(px,py)"),
    ("Momentum magnitude", "p_abs", "px py pz", "sqrt(px^2+py^2+pz^2)"),
    ("Azimuthal angle", "phi", "px py", "atan2(py,px)"),
    ("Transverse momentum 1", "pT1", "px1 py1", "hypot(px1,py1)"),
    ("Transverse momentum 2", "pT2", "px2 py2", "hypot(px2,py2)"),
    ("Total energy", "E_pair", "E1 E2", "E1+E2"),
)


def templates(fields):
    cols = set(fields)
    return [row for row in TEMPLATES if set(row[2].split()) <= cols]


def fluid(w):
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return w


class FormulaEditor(StudioDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.v = panel
        self.snapshot = None
        self.setWindowModality(Qt.WindowModal)
        self.resize(1000, 600)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 15)
        root.setSpacing(12)
        row, h = stack(False, 0, 9)
        h.addWidget(symbol("fx", MINT, 25))
        self.title = label("", 19, TEXT, True)
        h.addWidget(self.title)
        self.source = fluid(label("", 12, SUB))
        self.source.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.source, 1)
        root.addWidget(row)
        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)
        library, self.fields = stack(True, 13, 8, "toolControls")
        library.setMinimumWidth(191)
        library.setMaximumWidth(263)
        body.addWidget(library, 2)
        self.work = QVBoxLayout()
        self.work.setSpacing(10)
        body.addLayout(self.work, 6)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        root.addLayout(self.footer)

    def complete(self):
        v = self.v
        row, h = stack(False, 0, 6)
        h.addWidget(label("Insert", 12, MUTE, True))
        for text in ("+", "−", "×", "÷", "^", "(", ")", ","):
            op = {"−": "-", "×": "*", "÷": "/"}.get(text, text)
            b = btn(text, hint="Insert " + op, kind="tiny", size=29)
            b.setFixedWidth(31)
            b.clicked[bool].connect(lambda _, token=op: v.insert(token))
            h.addWidget(b)
        h.addStretch()
        self.recipes = btn(" Templates", "library", "Formulas matching the current columns", "action", 30, 14)
        self.menu = QMenu(self.recipes)
        self.recipes.setMenu(self.menu)
        h.addWidget(self.recipes)
        v.top.addWidget(row)
        preview, l = stack(True, (14, 10, 14, 10), 6, "card")
        row, h = stack(False, 0, 6)
        h.addWidget(symbol("table", LAV, 17))
        h.addWidget(label("Live preview", 14, TEXT, True))
        h.addStretch()
        h.addWidget(v.msg)
        l.addWidget(row)
        v.note.setWordWrap(True)
        v.note.setMinimumHeight(32)
        l.addWidget(v.note)
        self.table = QTableView()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setMinimumHeight(62)
        self.table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.horizontalHeader().setMinimumSectionSize(85)
        self.table.horizontalHeader().setFixedHeight(28)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        l.addWidget(self.table, 1)
        self.empty = label("Enter a name and an expression to see the result.", 13, SUB)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        l.addWidget(self.empty, 1)
        self.work.addWidget(preview, 1)
        self.keep = btn("Keep draft", hint="Resume later in this session", kind="border", size=35)
        self.keep.clicked.connect(self.reject)
        self.cancel = btn("Cancel", hint="Restore the state from before opening the editor", size=35)
        self.cancel.clicked.connect(self.cancel_edit)
        self.footer.addWidget(fluid(label("Check the units before applying.", 12, SUB)), 1)
        self.footer.addWidget(self.cancel)
        self.footer.addWidget(self.keep)
        v.apply.setFixedHeight(35)
        v.apply.setMinimumWidth(103)
        self.footer.addWidget(v.apply)

    def start(self, fresh=False, recipe=None, duplicate=False):
        v = self.v
        s = v.study
        if not s:
            return
        if self.isVisible():
            self.raise_()
            return
        if fresh and v.dirty():
            # Never overwrite a draft when the user returns to the editor.
            fresh = duplicate = False
            recipe = None
        self.cancel.setText("Discard draft" if v.dirty() else "Cancel")
        self.cancel.setToolTip("Discard changes and restore the applied column" if v.dirty()
                               else "Restore the state from before opening the editor")
        before = v.input()
        original = v.active
        if original is None and v.dirty() and s.src.formulas:
            original = s.src.formulas[-1].name
        self.snapshot = (s, original, s.preview_ref, s.preview_log,
                         v.search.text(), v.expr.cursorPosition())
        if fresh:
            v.switch(None)
            v.search.clear()
        mode = "Edit observable" if v.active else "New observable"
        self.setWindowTitle(mode + "   /   HEP Data Studio")
        self.title.setText(mode)
        self.source.setText(f"{s.src.path.name}    ·    {s.src.size:,} rows")
        self.menu.clear()
        for item in templates(s.src.numeric.columns):
            if v.active not in item[2].split():
                a = self.menu.addAction(item[0])
                a.setToolTip(item[3])
                a.triggered[bool].connect(lambda _, t=item: self.use_template(t))
        self.recipes.setEnabled(bool(self.menu.actions()))
        self.recipes.setToolTip("Formulas for these columns. Check units first." if self.menu.actions()
                                else "No matching kinematic fields. Use Insert column and Functions.")
        if duplicate:
            v.name.setText(self.unique(before.name + "_copy"))
            v.unit.setText(before.unit)
            v.expr.setText(before.expression)
        if recipe:
            self.use_template(recipe)
        v.preview()
        self.show()
        self.activateWindow()
        if fresh or not v.name.text():
            v.name.setFocus()
            v.name.selectAll()
        else:
            v.expr.setFocus()

    def unique(self, suggested):
        names = self.v.study.src.raw.columns
        name = suggested[:40]
        i = 1
        while name in names:
            i += 1
            name = suggested[:34] + "_" + str(i)
        return name

    def use_template(self, item):
        v = self.v
        if not v.name.text():
            v.name.setText(self.unique(item[1]))
        # Replace through the editor so Ctrl+Z restores a user's previous expression.
        v.expr.selectAll()
        v.expr.insert(item[3])
        v.expr.setFocus()

    def cancel_edit(self):
        v = self.v
        s, active, ref, log, search, pos = self.snapshot
        if v.study is s:
            s.formula_draft, s.preview_ref, s.preview_log = None, ref, log
            v.busy = True
            v.ref.setCurrentIndex(max(0, v.ref.findData(ref)))
            v.log.setChecked(log)
            v.busy = False
            v.switch(active, True)
            v.search.setText(search)
            v.expr.setCursorPosition(pos)
        self.accept()

    def reject(self):
        # Esc and the window close control keep unsaved work in this study.
        if self.v.dirty():
            self.v.preview()
        elif self.snapshot and self.v.active is None:
            self.cancel_edit()
            return
        super().reject()

    def done(self, code):
        self.snapshot = None
        super().done(code)
        # Wait for Qt to finish the modal close before restoring window shortcuts.
        QTimer.singleShot(0, self, self.restore_focus)

    def restore_focus(self):
        window = self.v.window()
        if self.isVisible() or not window.isVisible() or QApplication.activeModalWidget() is not None:
            return
        # The user may already have switched pages. Return shortcuts to the
        # owner while leaving the new page's selected control alone.
        if QApplication.activeWindow() is None:
            window.activateWindow()
        if self.v.isVisible():
            target = self.v.edit_button if self.v.edit_button.isVisible() else self.v.new
            target.setFocus(Qt.OtherFocusReason)
            if self.v.dirty():
                self.v.feedback.emit("Resume draft to continue editing   ·   Only applied columns are saved")

    def refresh(self, model):
        self.keep.setEnabled(self.v.dirty())
        self.table.setModel(model)
        self.empty.setVisible(model is None)
        self.table.setVisible(model is not None)
        if model is not None:
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.Stretch)
            # Keep the calculated value next to the row ID for many-input expressions.
            header.moveSection(header.visualIndex(model.columnCount()-2), 1)
            header.moveSection(header.visualIndex(model.columnCount()-1), 2)
            for index, width in ((0, 56), (model.columnCount()-2, 138), (model.columnCount()-1, 112)):
                header.setSectionResizeMode(index, QHeaderView.Fixed)
                header.resizeSection(index, width)
