# SPDX-License-Identifier: GPL-3.0-only
"""A tree of regions, processes and modifiers. Commit only after a complete fit."""

from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
)

from . import workspace as ws
from .appearance import light
from .constraint_ui import field, small, wrap
from .project import require
from .search_task import SearchDialog
from .signal_ui import pick, strip
from .style import LAV, MINT, SUB, TEXT, btn, label, stack
from .suite_dialogs import AMBER, ERRORS, init, status
from .workspace_fit import Study


def vector(values):
    return ", ".join(str(x) for x in values)


def numbers(s):
    return [float(x) for x in s.replace(",", " ").split()]


class Editor(SearchDialog):
    def __init__(self, parent, study=None):
        super().__init__(parent)
        self.initial = study
        self.result_study = None
        book = deepcopy(study.book) if study else ws.example(6)[0]
        self.busy = True
        col, h = init(self, "Workspace editor", "curves", (1140, 755))
        h.addStretch()
        h.addWidget(small("SIGNAL STRENGTH"))
        self.poi = field(book["poi"])
        self.poi.setFixedWidth(130)
        h.addWidget(self.poi)
        self.measure = book["measurement"]
        self.overrides = book["parameters"]
        body, row = stack(False, 0, 12)
        col.addWidget(body, 1)
        left, l = stack(True, 12, 8, "card")
        row.addWidget(left, 5)
        l.addWidget(small("MODEL   /   REGIONS AND PROCESSES"))
        self.tree = QTreeWidget()
        t = self.tree
        t.setColumnCount(2)
        t.setHeaderLabels(["Component", "Type"])
        t.setColumnWidth(0, 235)
        t.setIndentation(18)
        t.setStyleSheet(
            "QTreeWidget::item {height:27px;} QTreeWidget::item:selected {background:"
            + ("#d5e6fc" if light() else "#293854")
            + ";}"
        )
        l.addWidget(t, 1)
        strip(
            l,
            self.button("+ Region", self.add_region),
            self.button("+ Process", self.add_process),
            self.button("+ Modifier", self.add_modifier),
        )
        strip(
            l,
            self.button("Duplicate", self.duplicate),
            self.button("Remove", self.remove),
        )
        right, r = stack(True, 15, 9, "card")
        row.addWidget(right, 6)
        self.selected = label("", 16, MINT, True)
        r.addWidget(self.selected)
        r.addWidget(small("NAME"))
        self.name = field("")
        r.addWidget(self.name)
        self.name.textChanged.connect(self.rename)
        self.pages = QStackedWidget()
        self.pages.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        r.addWidget(self.pages, 1)

        def page():
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QScrollArea.NoFrame)
            box, lay = stack(True, (0, 5, 8, 3), 9)
            sc.setWidget(box)
            self.pages.addWidget(sc)
            return lay

        def vec():
            a = QPlainTextEdit()
            a.setMinimumHeight(55)
            a.setMaximumHeight(102)
            a.setStyleSheet(
                "QPlainTextEdit{border:1px solid "
                + ("#abc1dd" if light() else "#37425a")
                + ";border-radius:6px;padding:6px;}"
            )
            return a

        l = page()
        self.role = pick(list(ws.ROLES))
        l.addWidget(small("REGION ROLE"))
        l.addWidget(self.role)
        self.role.currentTextChanged.connect(self.relabel)
        self.obs = vec()
        l.addWidget(small("OBSERVED COUNTS   /   ONE PER BIN"))
        l.addWidget(self.obs)
        l.addWidget(
            wrap(
                "SR and CR enter the likelihood. VR is reserved for prediction. Use disjoint observations. Separate bin values by spaces or commas.",
                MINT,
            )
        )
        l.addStretch()
        l = page()
        self.template = vec()
        l.addWidget(small("NOMINAL YIELDS   /   ONE PER BIN"))
        l.addWidget(self.template)
        self.signal = QCheckBox("Scale this process with the signal strength")
        l.addWidget(self.signal)
        l.addWidget(
            wrap(
                "This switch adds or removes the signal normfactor. A process can also carry shared rate, shape and statistical modifiers."
            )
        )
        l.addWidget(self.button("Add template errors", self.add_mc))
        l.addWidget(
            wrap(
                "Provide absolute MC errors per bin. For positive weighted events, use the square root of the sum of squared weights.",
                MINT,
            )
        )
        l.addStretch()
        l = page()
        self.kind = pick(list(ws.KINDS))
        l.addWidget(small("MODIFIER TYPE"))
        l.addWidget(self.kind)
        self.kind.currentTextChanged.connect(self.relabel)
        self.lab1 = small("DOWN")
        self.lab2 = small("UP")
        self.down = vec()
        self.up = vec()
        self.freeze = QCheckBox("Fix this rate at the initial value")
        self.guide = wrap("", MINT)
        for w in (self.lab1, self.down, self.lab2, self.up, self.freeze, self.guide):
            l.addWidget(w)
        self.share = self.button("Copy to this process in other regions", self.shared)
        l.addWidget(self.share)
        l.addStretch()
        self.note = wrap("Changes stay in this draft until the fit succeeds.", SUB)
        r.addWidget(self.note)
        self.detach = QCheckBox(
            "Detach event IDs if process yields or identifiers change"
        )
        self.detach.setVisible(study is not None and study.raw is not None)
        col.addWidget(self.detach)
        self.message = wrap(
            "Match a modifier name to share a parameter across samples. Use a distinct name for each independent effect.",
            MINT,
        )
        col.addWidget(self.message)
        bar, g = stack(False, 0, 8)
        col.addWidget(bar)
        g.addStretch()
        g.addWidget(self.button("Cancel", self.reject))
        self.apply = btn(
            " Fit and verify", "check", "Validate and compare with pyhf", "primary"
        )
        self.apply.clicked.connect(self.commit)
        g.addWidget(self.apply)
        for reg in book["regions"]:
            root = self.node(t, 0, reg["name"], reg["role"], vector(reg["observed"]))
            for s in reg["samples"]:
                process = self.node(root, 1, s["name"], "process", vector(s["data"]))
                for m in s["modifiers"]:
                    self.modifier(process, m)
            root.setExpanded(True)
        t.currentItemChanged.connect(self.choose)
        self.busy = False
        t.setCurrentItem(t.topLevelItem(0))

    def button(self, name, fn):
        w = btn(name, kind="border")
        w.clicked.connect(lambda: fn())
        return w

    def node(self, parent, level, name, kind, a="", b="", fixed=False):
        x = QTreeWidgetItem(parent, [name, kind])
        x.level = level
        x.a = a
        x.b = b
        x.fixed = fixed
        x.setForeground(0, QColor((MINT, TEXT, LAV)[level]))
        x.setForeground(1, QColor((AMBER, SUB, SUB)[level]))
        return x

    def modifier(self, parent, m):
        d = m["data"]
        k = m["type"]
        a = b = ""
        fixed = False
        if k == "normsys":
            a, b = str(d["lo"]), str(d["hi"])
        elif k == "histosys":
            a, b = vector(d["lo_data"]), vector(d["hi_data"])
        elif k == "normfactor":
            p = next((v for v in self.overrides if v["name"] == m["name"]), {})
            a = str(p.get("inits", [1])[0])
            b = vector(p.get("bounds", [[0, 10]])[0])
            fixed = p.get("fixed", False)
        else:
            a = vector(d)
        return self.node(parent, 2, m["name"], k, a, b, fixed)

    def children(self, root):
        return [root.child(i) for i in range(root.childCount())]

    def ancestor(self, level):
        x = self.tree.currentItem()
        while x is not None and x.level > level:
            x = x.parent()
        if x is None or x.level != level:
            status(
                self.message,
                ("Choose a region." if level == 0 else "Choose a process first."),
                True,
            )
            return None
        return x

    def rename(self, name):
        if not self.busy and self.tree.currentItem():
            self.tree.currentItem().setText(0, name.strip())

    def relabel(self, v):
        if not self.busy:
            self.tree.currentItem().setText(1, v)
        k = self.kind.currentText()
        a, b, ex = {
            "normfactor": (
                "INITIAL VALUE",
                "LOWER, UPPER",
                "A free scale. Its initial value and bounds apply to every use of this name.",
            ),
            "normsys": (
                "LOW FACTOR",
                "HIGH FACTOR",
                "Positive factors at −1σ and +1σ. For example 0.95 and 1.05.",
            ),
            "histosys": (
                "LOW TEMPLATE",
                "HIGH TEMPLATE",
                "Absolute yields at −1σ and +1σ, one entry per nominal bin.",
            ),
            "staterror": (
                "ABSOLUTE σ PER BIN",
                "",
                "Gaussian MC errors. Use a single name for participating processes within this region.",
            ),
            "shapesys": (
                "ABSOLUTE σ PER BIN",
                "",
                "Poisson MC constraints. This name must be unique to the process and region.",
            ),
        }[k]
        self.lab1.setText(a)
        self.lab2.setText(b)
        self.up.setVisible(bool(b))
        self.lab2.setVisible(bool(b))
        self.freeze.setVisible(k == "normfactor")
        self.share.setEnabled(k in ("normsys", "normfactor"))
        self.guide.setText(ex)

    def flush(self, item=None):
        x = item or self.tree.currentItem()
        if x is None:
            return
        if x.level == 0:
            x.a = self.obs.toPlainText()
        elif x.level == 1:
            x.a = self.template.toPlainText()
            key = self.poi.text().strip()
            a = next(
                (
                    v
                    for v in self.children(x)
                    if v.text(1) == "normfactor" and v.text(0) == key
                ),
                None,
            )
            if self.signal.isChecked() and a is None:
                self.modifier(x, ws.mod(key, "normfactor"))
            if not self.signal.isChecked() and a is not None:
                x.removeChild(a)
        else:
            x.a = self.down.toPlainText()
            x.b = self.up.toPlainText()
            x.fixed = self.freeze.isChecked()
            if x.text(1) == "normfactor":
                for other in self.tree.findItems(
                    x.text(0), Qt.MatchExactly | Qt.MatchRecursive, 0
                ):
                    if other.text(1) == "normfactor":
                        other.a, other.b, other.fixed = x.a, x.b, x.fixed

    def choose(self, x, old):
        if self.busy:
            return
        self.busy = True
        if old is not None:
            self.flush(old)
        if x is not None:
            self.name.setText(x.text(0))
            self.selected.setText(("Region", "Process", "Modifier")[x.level])
            self.pages.setCurrentIndex(x.level)
            if x.level == 0:
                self.role.setCurrentText(x.text(1))
                self.obs.setPlainText(x.a)
            elif x.level == 1:
                self.template.setPlainText(x.a)
                self.signal.setChecked(
                    any(
                        v.text(1) == "normfactor"
                        and v.text(0) == self.poi.text().strip()
                        for v in self.children(x)
                    )
                )
            else:
                self.kind.setCurrentText(x.text(1))
                self.relabel("")
                self.down.setPlainText(x.a)
                self.up.setPlainText(x.b)
                self.freeze.setChecked(x.fixed)
        self.busy = False

    def focus(self, x):
        if x.parent():
            x.parent().setExpanded(True)
        self.tree.setCurrentItem(x)
        self.name.setFocus()
        self.name.selectAll()

    def add_region(self):
        self.focus(
            self.node(
                self.tree,
                0,
                "Region" + str(self.tree.topLevelItemCount() + 1),
                "CR",
                "0",
            )
        )

    def add_process(self):
        x = self.ancestor(0)
        if x is not None:
            self.flush()
            self.focus(
                self.node(
                    x,
                    1,
                    "Process" + str(x.childCount() + 1),
                    "process",
                    vector([1] * len(x.a.replace(",", " ").split())),
                )
            )

    def add_modifier(self):
        x = self.ancestor(1)
        if x is not None:
            self.focus(
                self.node(
                    x, 2, "rate" + str(x.childCount() + 1), "normsys", "0.95", "1.05"
                )
            )

    def add_mc(self):
        x = self.ancestor(1)
        if x is not None:
            self.flush()
            self.focus(
                self.node(
                    x,
                    2,
                    "mc_" + x.parent().text(0),
                    "staterror",
                    vector([0] * len(x.a.replace(",", " ").split())),
                )
            )

    def shared(self):
        self.flush()
        x = self.tree.currentItem()
        n = 0
        for p in self.tree.findItems(
            x.parent().text(0), Qt.MatchExactly | Qt.MatchRecursive, 0
        ):
            if (
                p.level == 1
                and p is not x.parent()
                and not any(y.text(0) == x.text(0) for y in self.children(p))
            ):
                self.node(p, 2, x.text(0), x.text(1), x.a, x.b, x.fixed)
                n += 1
        status(self.message, f"Added {n} links. Existing modifiers kept.")

    def duplicate(self):
        x = self.tree.currentItem()
        if not x:
            return
        self.flush()

        def clone(x, p, root=False):
            k = self.node(
                p,
                x.level,
                x.text(0) + ("_copy" if root else ""),
                x.text(1),
                x.a,
                x.b,
                x.fixed,
            )
            for c in self.children(x):
                clone(c, k)
            return k

        self.focus(clone(x, x.parent() or self.tree, True))

    def remove(self):
        x = self.tree.currentItem()
        if not x:
            return
        if not x.parent() and self.tree.topLevelItemCount() == 1:
            status(self.message, "Keep at least one region.", True)
            return
        parent = x.parent()
        self.tree.setCurrentItem(
            parent
            or self.tree.topLevelItem(1 if self.tree.indexOfTopLevelItem(x) == 0 else 0)
        )
        if parent:
            parent.removeChild(x)
        else:
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(x))

    def build(self):
        self.flush()
        regs = []
        settings = {}
        for r in self.children(self.tree.invisibleRootItem()):
            procs = []
            for s in self.children(r):
                mods = []
                for x in self.children(s):
                    t, k = x.text(1), x.text(0)
                    if t == "normfactor":
                        d = None
                        p = {
                            "name": k,
                            "inits": [float(x.a)],
                            "bounds": [numbers(x.b)],
                            "fixed": x.fixed,
                        }
                        require(
                            settings.setdefault(k, p) == p,
                            "Conflicting bounds for " + k,
                        )
                    elif t == "histosys":
                        d = {"lo_data": numbers(x.a), "hi_data": numbers(x.b)}
                    elif t == "normsys":
                        d = {"lo": float(x.a), "hi": float(x.b)}
                    else:
                        d = numbers(x.a)
                    mods.append(ws.mod(k, t, d))
                procs.append(ws.process(s.text(0), numbers(s.a), mods))
            regs.append(
                {
                    "name": r.text(0),
                    "role": r.text(1),
                    "observed": numbers(r.a),
                    "samples": procs,
                }
            )
        book = {
            "poi": self.poi.text().strip(),
            "measurement": self.measure,
            "parameters": list(settings.values()),
            "regions": regs,
        }
        ws.validate(book)
        return book

    def commit(self):
        try:
            b = self.build()
            raw = self.initial.raw if self.initial else None
            if raw and ws.identity(b) != ws.identity(self.initial.book):
                require(
                    self.detach.isChecked(),
                    "Yields or identities changed. Confirm detaching event IDs or undo these edits.",
                )
                raw = None
            self.result_study = self.run_task(lambda step: Study(b, raw, step))
            self.accept()
        except ERRORS as ex:
            status(self.message, ex, True)
