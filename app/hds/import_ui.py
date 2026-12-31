# SPDX-License-Identifier: GPL-3.0-only
"""Modal import review. Settings, candidate and publication have separate lifetimes."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
)

from .dialogs import StudioDialog
from .ingest import ENCODINGS, SEPARATORS, TYPES, Options, load_table
from .style import LAV, MINT, SUB, TEXT, Combo, btn, label, line, stack
from .table_data import candidate
from .widgets import Records


class ImportTask(QThread):
    def __init__(self, path, options, parent):
        super().__init__(parent)
        self.path = path
        self.options = options
        self.result = None
        self.error = ""

    def check(self):
        if self.isInterruptionRequested():
            raise InterruptedError

    def run(self):
        try:
            self.result = load_table(self.path, self.options, self.check)
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)


class Review(StudioDialog):
    def __init__(self, host, path, mode):
        super().__init__(host)
        self.setWindowTitle(mode + " data   /   HEP Data Studio")
        self.setModal(True)
        self.resize(min(1200, host.width() - 38), min(772, host.height() - 34))
        self.path = Path(path)
        self.mode = mode
        self.old = host.s if mode != "Import" else None
        self.job = None
        self.stopping = False
        self.ready = None
        self.result_study = None
        self.types = {}
        settings = Options(
            comment="#" if self.path.suffix.lower() in (".dat", ".txt") else ""
        )
        if mode == "Reload" and self.old.src.recipe:
            settings = Options.restore(self.old.src.recipe)
        self.types = dict(settings.types)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        main = QVBoxLayout()
        main.setSpacing(10)
        layout.addLayout(main, 1)
        top, r = stack(False, 0, 8)
        r.addWidget(label(mode + " data", 21, TEXT, True, -0.5))
        r.addStretch()
        self.name = label(self.path.name, 13, LAV, True)
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.name.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.name.setToolTip(str(path))
        r.addWidget(self.name, 8)
        main.addWidget(top)
        self.note = label("", 12, MINT)
        self.note.setWordWrap(True)
        main.addWidget(self.note)
        self.table = Records()
        self.table.setSelectionBehavior(Records.SelectItems)
        main.addWidget(self.table, 3)
        sub, r = stack(False, 0, 6)
        r.addWidget(label("Column types", 14, TEXT, True))
        self.field = Combo()
        self.field.currentTextChanged.connect(self.pick)
        r.addWidget(self.field, 1)
        self.kind = Combo()
        self.kind.addItems(TYPES)
        self.kind.setFixedWidth(115)
        self.kind.currentTextChanged.connect(self.assign)
        r.addWidget(self.kind)
        self.clear = btn("Clear types", hint="Remove all explicit types", kind="border")
        r.addWidget(self.clear)
        self.clear.clicked.connect(self.reset)
        main.addWidget(sub)
        self.schema = Records(True)
        main.addWidget(self.schema, 2)
        self.warning = label("", 12, "#ffc581")
        self.warning.setWordWrap(True)
        main.addWidget(self.warning)
        pane, right = stack(True, (13, 13, 13, 13), 10, "side")
        pane.setFixedWidth(288)
        layout.addWidget(pane)
        right.addWidget(label("READER SETTINGS", 11, LAV, True, 1.2))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right.addWidget(scroll, 1)
        form, f = stack(True, (0, 0, 8, 0), 9)
        scroll.setWidget(form)

        def row(title, control):
            w, h = stack(False, 0, 8)
            h.addWidget(label(title, 12, SUB))
            h.addWidget(control, 1)
            control.setAccessibleName(title)
            f.addWidget(w)

        def combo(title, options, initial):
            box = Combo()
            box.addItems(options)
            box.setCurrentIndex(initial)
            box.currentIndexChanged.connect(self.invalidate)
            row(title, box)
            return box

        def edit(title, val, hint):
            ed = QLineEdit(val)
            ed.setFixedHeight(34)
            ed.setPlaceholderText(hint)
            ed.setToolTip(hint)
            ed.textChanged.connect(self.invalidate)
            row(title, ed)
            return ed

        self.sep = combo(
            "Separator", list(SEPARATORS), list(SEPARATORS.values()).index(settings.sep)
        )
        self.codec = combo(
            "Encoding",
            ["UTF-8 / BOM", "Latin-1", "Windows-1252", "UTF-16"],
            ENCODINGS.index(settings.encoding),
        )
        self.header = combo(
            "Header", ["First record", "Generate names"], int(not settings.header)
        )
        self.repair = combo(
            "Empty / duplicates", ["Reject", "Repair"], int(settings.rename)
        )
        self.decimal = combo("Decimal", ["Dot", "Comma"], int(settings.decimal == ","))
        self.skip = edit("Skip lines", str(settings.skip), "Physical lines")
        self.comment = edit("Comments", settings.comment, "Line prefix, e.g. #")
        self.missing = edit(
            "Missing", " ".join(settings.missing), "Tokens, e.g. NA null"
        )
        info = label(
            "Blank cells are missing. Dates use ISO 8601. Set a column type and refresh to validate all rows.",
            12,
            SUB,
        )
        info.setWordWrap(True)
        f.addWidget(info)
        self.retain = Combo()
        if self.old:
            f.addWidget(line())
            f.addWidget(label("NEW REVISION", 11, LAV, True, 1.1))
            self.retain.addItems(
                ["Reapply cuts and formulas", "Start with fresh settings"]
            )
            self.retain.setCurrentIndex(int(mode == "Replace"))
            f.addWidget(self.retain)
            k = sum(c.study is self.old for c in host.curves.board.series)
            self.warning.setText(
                f"On confirmation, revision {self.old.src.revision} will be replaced. Its derived analyses, drafts and {k} linked curve(s) will be cleared. Other studies and saved files stay intact."
            )
        else:
            self.warning.hide()
        f.addStretch()
        self.preview = btn(
            " Refresh preview",
            "reset",
            "Read and validate the full file",
            "action",
            36,
            color=LAV,
        )
        self.preview.clicked.connect(self.start)
        right.addWidget(self.preview)
        buttons, b = stack(False, 0, 7)
        cancel = btn("Cancel", kind="border", size=37)
        cancel.clicked.connect(self.reject)
        b.addWidget(cancel)
        self.commit = btn(
            mode, "check", "Apply only the reviewed candidate", "primary", 37
        )
        self.commit.clicked.connect(self.finish)
        b.addWidget(self.commit, 1)
        right.addWidget(buttons)
        self.commit.setEnabled(False)
        QTimer.singleShot(0, self.start)

    def pick(self, k):
        self.kind.blockSignals(True)
        self.kind.setCurrentText(self.types.get(k, "Auto"))
        self.kind.blockSignals(False)

    def assign(self, kind):
        k = self.field.currentText()
        if not k:
            return
        if kind == "Auto":
            self.types.pop(k, None)
        else:
            self.types[k] = kind
        self.invalidate()

    def reset(self):
        self.types.clear()
        self.pick(self.field.currentText())
        self.invalidate()

    def invalidate(self, *_):
        self.ready = None
        self.preview.setEnabled(self.job is None)
        self.commit.setEnabled(False)
        self.note.setText("Settings changed. Refresh to review the new interpretation.")
        self.table.setEnabled(False)
        self.schema.setEnabled(False)

    def options(self):
        if not self.skip.text().strip().isdecimal():
            raise ValueError("Skip lines must be a non-negative integer.")
        return Options(
            sep=SEPARATORS[self.sep.currentText()],
            header=not self.header.currentIndex(),
            decimal="," if self.decimal.currentIndex() else ".",
            encoding=ENCODINGS[self.codec.currentIndex()],
            comment=self.comment.text(),
            rename=bool(self.repair.currentIndex()),
            skip=int(self.skip.text()),
            missing=tuple(self.missing.text().split()),
            types=tuple(self.types.items()),
        )

    def start(self):
        if self.job or self.stopping or self.ready is not None:
            return
        self.invalidate()
        try:
            opt = self.options()
        except ValueError as e:
            self.note.setText(str(e))
            return
        self.job = ImportTask(self.path, opt, self)
        self.job.finished.connect(self.complete)
        self.preview.setEnabled(False)
        self.note.setText("Reading and validating the full source…")
        self.job.start()

    def complete(self):
        job = self.job
        self.job = None
        self.preview.setEnabled(True)
        job.deleteLater()
        if self.stopping:
            super().reject()
            return
        try:
            if job.options != self.options():
                return
            if job.result is None:
                raise ValueError(job.error)
            src = job.result
            s = candidate(None, src, False)
        except Exception as exc:  # noqa: BLE001
            self.note.setText("Check input   ·   " + str(exc)[:260])
            return
        field = self.field.currentText()
        self.ready = src
        self.table.populate(s)
        self.schema.populate(s)
        self.table.setEnabled(True)
        self.schema.setEnabled(True)
        self.table.selectionModel().currentChanged.connect(
            lambda i, _: (
                self.field.setCurrentIndex(i.column() - 1) if i.column() > 0 else None
            )
        )
        self.schema.selectionModel().currentChanged.connect(
            lambda i, _: self.field.setCurrentIndex(i.row()) if i.isValid() else None
        )
        self.field.clear()
        self.field.addItems(src.raw.columns)
        if field in src.raw.columns:
            self.field.setCurrentText(field)
        self.pick(self.field.currentText())
        sep = next(k for k, v in SEPARATORS.items() if v == src.sep)
        self.note.setText(
            f"Validated   ·   {src.size:,} rows   /   {src.raw.width:,} fields   /   {sep}   /   SHA-256  {src.digest[:12]}"
        )
        self.commit.setEnabled(True)
        self.preview.setEnabled(False)

    def finish(self):
        if self.job or self.ready is None:
            return
        try:
            self.result_study = candidate(
                self.old, self.ready, self.retain.currentIndex() == 0
            )
        except Exception as e:  # noqa: BLE001
            self.note.setText("Cannot reapply this study. " + str(e)[:180])
            return
        self.accept()

    def reject(self):
        self.stopping = True
        if self.job:
            self.job.requestInterruption()
            self.preview.setEnabled(False)
            self.note.setText("Cancelling…")
        else:
            super().reject()
