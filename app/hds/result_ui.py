# SPDX-License-Identifier: GPL-3.0-only
"""Review the existing editor without remounting it. Archive only committed data."""

import json
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from .dialogs import StudioDialog
from .figure_view import STYLES, as_image, save_as, save_button
from . import appearance, results
from .center import Mark, Title, ViewTab
from .readouts import count_panel
from .constraint_ui import combo, free, wrap
from .descriptive import Summary
from .inspector import Chapter, Inspector, disclosure
from .result_context import describe, pending
from .style import LAV, MINT, SUB, TEXT, btn, font, label, line, stack, symbol


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.pm = QPixmap()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def paintEvent(self, event):
        if self.pm.isNull():
            return
        qp = QPainter(self)
        qp.setRenderHint(QPainter.SmoothPixmapTransform)
        scaled = self.pm.size().scaled(self.size(), Qt.KeepAspectRatio)
        dst = self.rect()
        dst.setSize(scaled)
        dst.moveCenter(self.rect().center())
        qp.drawPixmap(dst, self.pm)
        qp.end()


def table(cols):
    w = QTableWidget(0, len(cols))
    w.setHorizontalHeaderLabels(cols)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    w.setShowGrid(False)
    w.setAlternatingRowColors(True)
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    w.setWordWrap(False)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(37)
    w.horizontalHeader().setMinimumSectionSize(62)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    return w


def fill(w, rows):
    w.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            item = QTableWidgetItem(str(val))
            item.setToolTip(str(val))
            w.setItem(i, j, item)
    if rows:
        w.selectRow(0)


def history():
    try:
        rows = json.loads(appearance.settings().value("results", "[]"))
        return [
            d
            for d in rows
            if all(
                isinstance(d.get(k), str) for k in ("path", "module", "time", "name")
            )
        ][:60]
    except (ValueError, TypeError, AttributeError):
        return []


class ResultsPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(350)
        self.refresh_timer.timeout.connect(self.await_inference)
        self.book = history()
        self.drafts = []
        self.summary = None
        self.reason = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        main, l = stack(True, (18, 14, 18, 13), 11)
        row.addWidget(main, 1)
        head, b = stack(False, 0, 10)
        b.addWidget(Mark(20))
        b.addWidget(Title("Results Studio"))
        self.sub = free(label("", 13, SUB))
        b.addWidget(self.sub, 1)
        self.back = btn(
            " Editor", "left", "Return to editor    ·    Esc", "border", 31, 14
        )
        self.back.clicked.connect(window.leave_results)
        b.addWidget(self.back)
        l.addWidget(head)
        tabs, b = stack(False, 0, 6)
        self.views = QButtonGroup(self)
        for i, name in enumerate(["Overview", "Summary", "History", "Drafts"]):
            item = ViewTab(name, 20, size=33)
            item.setFont(font(13, True))
            item.setCheckable(True)
            b.addWidget(item, 1)
            self.views.addButton(item, i)
        self.views.idClicked.connect(self.switch)
        l.addWidget(tabs)
        self.pages = QStackedWidget()
        l.addWidget(self.pages, 1)

        overview, o = stack(True, 0, 11)
        self.pages.addWidget(overview)
        self.cards = []
        bar, b = stack(False, 0, 8)
        for tint, key in [(MINT, "table"), ("#76cdff", "scatter"), (LAV, "filter")]:
            tile, k, v = count_panel(tint, symbol(key, tint, 16))
            self.cards.append((k, v))
            b.addWidget(tile, 1)
        o.addWidget(bar)
        box, plot = stack(True, (14, 11, 14, 10), 7, "card")
        title, b = stack(False, 0, 8)
        self.title = free(label("", 16, TEXT, True, -0.3))
        self.mark = label("", 12, MINT, True)
        b.addWidget(self.title, 1)
        self.paper = btn(
            " Print", "page", "Preview the applied publication style", "tiny", 28, 14
        )
        self.paper.setCheckable(True)
        self.paper.clicked.connect(self.capture)
        b.addWidget(self.mark)
        b.addWidget(self.paper)
        self.figure = None
        self.plot_style = combo(STYLES)
        self.plot_style.setFixedSize(191, 28)
        self.plot_style.setAccessibleName("Preview style")
        self.plot_style.currentIndexChanged.connect(lambda _: self.capture())
        self.save_figure = save_button(self.save_view, compact=True)
        b.addWidget(self.plot_style)
        b.addWidget(self.save_figure)
        plot.addWidget(title)
        self.art = Preview()
        plot.addWidget(self.art, 1)
        self.caption = free(label("", 12, SUB))
        plot.addWidget(self.caption)
        o.addWidget(box, 1)
        recipe, b = stack(False, (14, 9, 12, 9), 8, "card")
        b.addWidget(symbol("adjust", LAV, 17))
        text, t = stack(True, 0, 3)
        self.method = free(label("", 13, TEXT, True))
        self.detail = free(label("", 12, SUB))
        t.addWidget(self.method)
        t.addWidget(self.detail)
        b.addWidget(text, 1)
        self.detail_btn = btn(" Details", "info", "Applied settings", size=30)
        self.detail_btn.clicked.connect(self.details)
        b.addWidget(self.detail_btn)
        o.addWidget(recipe)
        host, self.summaries = stack(True, 0, 0, "card")
        self.pages.addWidget(host)

        archive, h = stack(True, (14, 12, 14, 12), 9, "card")
        self.pages.addWidget(archive)
        head, a = stack(False, 0, 5)
        a.addWidget(free(label("Recent results", 16, TEXT, True)), 1)
        self.clear = btn(" Clear list", "trash", "Keep all files on disk", size=28)
        self.clear.clicked.connect(self.forget)
        a.addWidget(self.clear)
        h.addWidget(head)
        self.list = table(["UTC", "Module", "Study", "Destination"])
        self.list.itemSelectionChanged.connect(self.select_entry)
        self.list.doubleClicked.connect(self.reopen)
        h.addWidget(self.list, 2)
        self.location = free(label("", 12, SUB))
        h.addWidget(self.location)
        self.assets = table(["Artifact", "Size", "Resolution", "SHA-256"])
        h.addWidget(self.assets, 2)
        self.receipt = free(
            label("Select a result and verify the saved files.", 12, MINT)
        )
        h.addWidget(self.receipt)
        actions, a = stack(False, 0, 6)
        self.verify = btn(" Verify", "check", "Check source and outputs", "border", 31)
        self.verify.clicked.connect(self.verify_entry)
        self.copy = btn(" Copy ZIP", "copy", "Save a portable copy", "border", 31)
        self.copy.clicked.connect(self.zip_entry)
        self.restore = btn(
            " Reopen", "folder", "Verify and return to the saved editor", "primary", 31
        )
        self.restore.clicked.connect(self.reopen)
        for item in (self.verify, self.copy, self.restore):
            a.addWidget(item, 1)
        h.addWidget(actions)
        drafts, g = stack(True, (14, 13, 14, 13), 10, "card")
        self.pages.addWidget(drafts)
        g.addWidget(label("Pending work", 16, TEXT, True))
        g.addWidget(
            wrap(
                "Edits stay in the open session. Return to the editor to apply or reset them before publishing."
            )
        )
        self.edits = table(["Study", "Editor", "Status"])
        self.edits.doubleClicked.connect(self.resume)
        g.addWidget(self.edits, 1)
        self.resume_btn = btn(" Resume edit", "right", "Return to draft", "border", 33)
        self.resume_btn.clicked.connect(self.resume)
        g.addWidget(self.resume_btn)
        self.notice = wrap("", MINT)
        self.notice.setMinimumHeight(18)
        l.addWidget(self.notice)

        self.side = Inspector(20)
        scroll = self.side.scroller()
        self.side.set_panel_width(290)
        row.addWidget(self.side)
        right, p = stack(True, (15, 15, 15, 12), 9)
        scroll.setWidget(right)
        p.addWidget(Chapter("Active study", "data", "#83caff"))
        self.study = combo()
        self.study.currentIndexChanged.connect(self.change_study)
        p.addWidget(self.study)
        self.src = free(label("", 13, TEXT, True))
        self.hash = free(label("", 12, SUB))
        p.addWidget(self.src)
        p.addWidget(self.hash)
        p.addSpacing(4)
        p.addWidget(Chapter("Publish", "download", "#5ee5ca"))
        self.folder = btn(" New folder", "folder", "Export   ·   Ctrl+E", "primary", 36)
        self.folder.clicked.connect(lambda: self.publish(False))
        self.zip = btn(
            " Portable ZIP", "download", "Export ZIP   ·   Ctrl+Shift+S", "border", 34
        )
        self.zip.clicked.connect(self.save_zip)
        p.addWidget(self.folder)
        p.addWidget(self.zip)
        self.contents = wrap()
        p.addWidget(self.contents)
        p.addSpacing(4)
        p.addWidget(line())
        self.open = btn(
            " Open result",
            "results",
            "Open ZIP, result.json or .hds    ·    Ctrl+Shift+O",
            "border",
            32,
        )
        self.open.clicked.connect(window.open_comparison)
        p.addWidget(self.open)
        p.addSpacing(4)
        self.preferences, config = disclosure(
            p,
            "Workspace",
            "adjust",
            "#bca1ff",
            opened=True,
            gap=10,
            pad=(8, 6, 8, 8),
        )
        theme = QButtonGroup(self)
        self.theme = theme
        r, b = stack(False, 0, 6)
        for i, name in enumerate(appearance.MODES):
            bt = btn(name, kind="tiny", size=31)
            bt.setCheckable(True)
            theme.addButton(bt, i)
            b.addWidget(bt, 1)
        theme.idClicked.connect(self.restyle)
        config.addWidget(r)
        r, b = stack(False, 0, 6)
        b.addWidget(symbol("hue", size=17))
        b.addWidget(label("Accent", 13, SUB))
        self.accent = combo(appearance.ACCENTS)
        b.addWidget(self.accent, 1)
        config.addWidget(r)
        self.accent.currentIndexChanged.connect(self.restyle)
        appearance.on_change(self.sync_theme)
        self.sync_theme()
        self.shortcuts = btn(" Keyboard shortcuts", "info", size=31)
        self.shortcuts.clicked.connect(self.keys)
        config.addWidget(self.shortcuts)
        p.addStretch()

    def set_note(self, text, bad=False):
        self.notice.setStyleSheet(
            "background:transparent;color:" + ("#f5ba78" if bad else MINT)
        )
        self.notice.setText(str(text)[:210])
        self.notice.setToolTip(str(text))

    def keys(self):
        self.w.message(
            "Results Studio",
            "Ctrl+Shift+B    Suite studies\nCtrl+Shift+U    Toggle Results\nEsc    Return to the editor\nCtrl+E    Export to a new folder\nCtrl+Shift+S    Portable ZIP\nCtrl+Shift+O    Open a project or result\nCtrl+B    Toggle navigation labels\nCtrl+J    Toggle the right inspector\nCtrl+Shift+M    Switch light / dark theme\nCtrl+K    Find a tool\nF1    Show the current guide\nAlt+Left / Alt+Right    Previous / next guide step\nF10    Center view or restore panels\nCtrl+S    Project in an editor, ZIP in Results\n\nHover over a module to see its shortcut.",
        )

    def change_study(self, i):
        w = self.w
        if i < 0 or i == w.sources.currentIndex() or not w.in_results():
            return
        w.sources.setCurrentIndex(i)
        if not w.in_results():
            w.page(20)

    def sync_theme(self):
        mode, accent = appearance.current()
        self.theme.button(appearance.MODES.index(mode)).setChecked(True)
        with QSignalBlocker(self.accent):
            self.accent.setCurrentText(accent)
        if self.paper.isVisible() and self.paper.isChecked() != appearance.light():
            self.paper.setChecked(appearance.light())
            self.capture()

    def restyle(self, *_):
        try:
            appearance.apply(
                appearance.MODES[self.theme.checkedId()], self.accent.currentText()
            )
            self.set_note(
                "Workspace updated. Scientific styles and exported colours are unchanged."
            )
        except OSError as e:
            self.set_note(e, True)

    def details(self):
        from PySide6.QtWidgets import QPlainTextEdit, QVBoxLayout

        dlg = StudioDialog(self)
        dlg.setWindowTitle("Applied settings and source records")
        dlg.resize(min(690, self.width() - 25), min(570, self.height() - 38))
        box = QVBoxLayout(dlg)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(json.dumps(self.info, ensure_ascii=False, indent=2))
        box.addWidget(text)
        close = btn("Back", kind="border")
        close.clicked.connect(dlg.accept)
        box.addWidget(close)
        dlg.exec()
        dlg.deleteLater()

    def refresh_history(self):
        self.book = history()
        fill(
            self.list,
            [
                (
                    a["time"].replace("T", " ")[:16],
                    a["module"],
                    a["name"],
                    Path(a["path"]).name,
                )
                for a in self.book
            ],
        )
        self.views.button(2).setText(f"History  ·  {len(self.book)}")
        self.select_entry()

    def remember(self, path, d):
        row = {
            "path": str(Path(path).absolute()),
            "name": d["sources"][0]["name"] if d["sources"] else "Multiple inputs",
            "module": d["module"],
            "time": d["created_utc"],
        }
        self.book = (
            [row] + [entry for entry in history() if entry["path"] != row["path"]]
        )[:60]
        appearance.settings().setValue("results", json.dumps(self.book))
        self.refresh_history()

    def forget(self):
        appearance.settings().remove("results")
        self.refresh_history()
        self.set_note("List cleared. Saved results stay on disk.")

    def select_entry(self):
        self.assets.setRowCount(0)
        i = self.list.currentRow()
        ok = 0 <= i < len(self.book)
        for bt in (self.restore, self.verify, self.copy):
            bt.setEnabled(ok)
        path = self.book[i]["path"] if ok else "Your next publication will appear here."
        self.location.setText(path)
        self.location.setToolTip(path)
        self.receipt.setText(
            "Verify the selected result to inspect its files."
            if ok
            else "Open an existing result or publish a new one."
        )

    def current_path(self):
        i = self.list.currentRow()
        if i < 0 or i >= len(self.book):
            raise ValueError("Select an entry.")
        return Path(self.book[i]["path"])

    def verify_entry(self):
        self.assets.setRowCount(0)
        try:
            with results.unpack(self.current_path()) as (_, d):
                items = sorted(
                    d["files"].items(), key=lambda a: (not a[0].endswith(".png"), a[0])
                )
                fill(
                    self.assets,
                    [
                        (
                            n,
                            f"{v['bytes']:,} B",
                            (
                                " × ".join(map(str, v["pixels"]))
                                + "  ·  "
                                + str(round(v["dpi"][0]))
                                + " dpi"
                            )
                            if "dpi" in v
                            else "—",
                            v["sha256"],
                        )
                        for n, v in items
                    ],
                )
                self.receipt.setText(
                    f"Verified   ·   {len(items)} artifacts    /    {d['view']}    /    {d['project']}"
                )
                self.set_note(
                    "All listed files match their recorded sizes and SHA-256 checksums."
                )
                return True
        except Exception as exc:  # noqa: BLE001
            self.receipt.setText("Verification failed. Check the selected location.")
            self.set_note(exc, True)
            return False

    def zip_entry(self):
        path = self.current_path()
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Save a portable copy",
            str(path.parent / (path.stem + "-copy.zip")),
            "ZIP (*.zip)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not name:
            self.set_note("Copy cancelled. Previous results retained.")
            return
        try:
            with results.unpack(path) as (folder, d):
                results.archive(folder, Path(name))
            self.remember(name, d)
            self.verify_entry()
        except Exception as exc:  # noqa: BLE001
            self.set_note(exc, True)

    def reopen(self, *_):
        if self.list.currentRow() >= 0 and self.verify_entry():
            self.w.load_comparison(self.current_path())

    def resume(self, *_):
        i = self.edits.currentRow()
        if i < 0 or i >= len(self.drafts):
            return
        j, page = self.drafts[i]
        w = self.w
        w.leave_results()
        if j != w.sources.currentIndex():
            w.sources.setCurrentIndex(j)
        if page != w.main.currentIndex():
            w.page(page)

    def inspect_drafts(self):
        self.drafts = []
        entries = []
        w = self.w
        for j, s in enumerate(w.studies):
            pages = set(s.pending_edits)
            if s.formula_draft:
                pages.add(6)
            if s is w.s and self.reason:
                pages.add(w.main.currentIndex())
            for page in sorted(pages):
                self.drafts.append((j, page))
                entries.append(
                    (
                        w.sources.itemText(j),
                        results.NAMES[page],
                        "Review settings"
                        if page not in s.pending_edits and page != 6
                        else "Unapplied",
                    )
                )
        fill(self.edits, entries)
        self.resume_btn.setEnabled(bool(entries))
        self.views.button(3).setText(f"Drafts  ·  {len(entries)}")

    def await_inference(self):
        if not self.w.in_results() or self.w.main.currentIndex() != 12:
            self.refresh_timer.stop()
        elif self.w.inference.job is None and self.pages.currentIndex() == 0:
            self.refresh_timer.stop()
            self.enter()

    def enter(self, *, resume=False):
        w = self.w
        previous = self.pages.currentIndex() if resume else 0
        same = (resume and getattr(self, "last_study", None) is w.s
                and self.summary_ticket == results.identity(w.s))
        self.last_study = w.s
        m = w.main.currentIndex()
        self.study.blockSignals(True)
        self.study.clear()
        self.study.addItems([w.sources.itemText(j) for j in range(w.sources.count())])
        self.study.setCurrentIndex(w.sources.currentIndex())
        self.study.blockSignals(False)
        self.refresh_timer.stop()
        self.reason = pending(w)
        if m == 12 and w.inference.job is not None:
            self.refresh_timer.start()
            self.reason = "Inference is running. Overview will refresh once the calculation finishes."
        self.summary_ticket = results.identity(w.s)
        self.ticket = w.export_ticket()
        self.sub.setText("  /   " + results.NAMES[m])
        self.src.setText(
            f"r{w.s.src.revision}    ·    {len(w.s.ids):,} of {w.s.src.size:,} selected"
        )
        self.hash.setText("SHA-256   " + w.s.src.digest[:19] + "…")
        self.hash.setToolTip(w.s.src.digest)
        if self.summary and not same:
            self.summaries.removeWidget(self.summary)
            self.summary.hide()
            self.summary.deleteLater()
            self.summary = None
        self.info = {} if self.reason else describe(w)
        self.mark.setText("●   Review" if self.reason else "●   Applied")
        self.mark.setStyleSheet(
            "background:transparent;color:" + ("#f5ba78" if self.reason else MINT)
        )
        self.detail_btn.setEnabled(not self.reason)
        self.inspect_drafts()
        self.refresh_history()
        self.overview()
        self.switch(previous if same else 0)

    def overview(self):
        w = self.w
        m = w.main.currentIndex()
        info = self.info
        s = w.s
        name = info.get("view", results.NAMES[m])
        meta = info.get("sampling", {})
        sources = info.get("sources", [])
        total = sum(v["rows"] for v in sources)
        selected = sum(v["selected"] for v in sources)
        last = ("Inputs", len(sources))
        one = len(sources) == 1
        stats = [
            ("Source" if one else "Input rows", total),
            ("Selected", selected),
            last,
        ]
        self.method.setText("Applied analysis   ·   " + name)
        self.detail.setText(
            "The portable project contains the source data and analysis settings."
        )
        self.caption.setText(
            "Editor preview    ·    Published figures use the print settings of the active module."
        )
        if self.reason:
            stats = [
                ("Source", s.src.size),
                ("Selected", len(s.ids)),
                ("Pending", len(self.drafts)),
            ]
            self.method.setText("Publication paused")
            self.detail.setText(self.reason)
            self.caption.setText(
                "Editor snapshot    ·    This draft is not an exported result."
            )
        elif m == 18:
            c = s.relationship
            name = c.title or c.view
            stats[-1] = ("Drawn", meta["displayed"])
            self.method.setText(
                (
                    f"Up to {c.limit} per group    ·    Seed {c.seed}"
                    if meta["limit"]
                    else "Full sample"
                )
                + "    ·    "
                + c.view
                + "    ·    300 dpi"
            )
            self.detail.setText(
                f"{len(meta['groups'])} groups    ·    {meta['context']:,} context rows    ·    CSV keeps the full selection"
            )
            self.caption.setText(
                "    /    ".join(
                    f"{g['name']}    {g['shown']:,} of {g['valid']:,}"
                    for g in meta["groups"]
                )
            )
        elif m == 19:
            name = "Decision map   ·   " + w.decisions.a.root.text
            stats[-1] = ("Pass", meta["counts"]["Pass"])
            self.method.setText("Individual rules, row decisions and expression trace")
            self.detail.setText(
                "Three publication figures    ·    Map, active boundary and logic tree"
            )
        elif m == 17:
            name = s.distribution.title or name
            stats[-1] = ("Omitted", meta["omitted"])
            self.method.setText("Full selection   ·   " + info["view"])
        elif m in (0, 1, 2, 3):
            stats[-1] = (
                ("In range", meta["in_range"])
                if s.histogram_active
                else ("Drawn", len(s.drawn))
            )
        elif m == 10:
            self.detail.setText(
                "Counts include all panel inputs. A shared study can appear more than once."
            )
        self.title.setText(name)
        for (a, b), (key, n) in zip(self.cards, stats, strict=True):
            a.setText(key)
            b.setText(f"{n:,}")
            b.setToolTip(b.text())
        for v in (self.title, self.method, self.detail, self.caption):
            v.setToolTip(v.text())
        self.paper.setVisible(not self.reason and m in (17, 18, 19))
        self.paper.setChecked(appearance.light())
        self.art.pm = QPixmap()
        self.figure = None
        self.save_figure.setEnabled(False)
        QTimer.singleShot(0, self.capture)

    def save_view(self):
        if self.figure is not None:
            return save_as(self, self.figure, standard=self.plot_style.currentIndex() == 1, name="preview")
        if not self.art.pm.isNull():
            return save_as(self, widget=self.art.pm, name="preview")

    def show_figure(self, fig):
        self.art.pm = QPixmap.fromImage(as_image(fig, self.plot_style.currentIndex() == 1))
        self.figure = fig
        self.plot_style.show()
        self.art.update()

    def capture(self):
        w = self.w
        if not w.in_results():
            return
        self.figure = None
        self.save_figure.setEnabled(True)
        self.plot_style.hide()
        if not self.reason and w.main.currentIndex() in (17, 18, 19):
            from .result_context import preview_figure

            try:
                self.show_figure(preview_figure(w, self.paper.isChecked(), self.plot_style.currentIndex() == 1))
                return
            except Exception as e:  # noqa: BLE001
                self.set_note("Preview unavailable. " + str(e), True)
        v = w.main.currentWidget()
        widget = next(
            (
                q
                for q in (
                    getattr(v, "canvas", None),
                    getattr(v, "sheet", None),
                    w.canvas if w.main.currentIndex() == 0 else None,
                )
                if isinstance(q, QWidget) and not q.isHidden()
            ),
            v,
        )
        if w.main.currentIndex() == 19 and w.decisions.table.isVisibleTo(v):
            widget = w.decisions.table
        if self.reason:
            widget = v
        fig = getattr(getattr(widget, "presentation", widget), "figure", None)
        if fig is not None and (fig.axes or fig.texts):
            from copy import deepcopy
            from matplotlib.backends.backend_agg import FigureCanvasAgg

            try:
                snap = deepcopy(fig)
                FigureCanvasAgg(snap)
                self.show_figure(snap)
                return
            except Exception as exc:
                self.set_note("Using the editor image. " + str(exc), True)
        self.art.pm = widget.grab()
        self.art.update()

    def show_summary(self, mode=0, ddof=1):
        self.switch(1)
        self.summary.mode.setCurrentIndex(mode)
        self.summary.den.setCurrentIndex(1 - ddof)

    def switch(self, i):
        self.views.button(i).setChecked(True)
        self.pages.setCurrentIndex(i)
        if i == 1 and self.summary is None:
            self.summary = Summary(self.w.s, self, True)
            self.summaries.addWidget(self.summary)
            self.summary.show()
        ok = i == 1 or not self.reason
        self.folder.setEnabled(ok)
        self.zip.setEnabled(ok)
        self.contents.setText(
            "Current summary, source rows, project and checksums. Export CSV saves only the displayed table."
            if i == 1
            else "Original inputs, applied settings, scientific tables, available figures and checksums."
        )
        if i in (2, 3):
            self.folder.setEnabled(False)
            self.zip.setEnabled(False)
            self.contents.setText(
                "Go to Overview or Summary to publish. Use the controls in History for an existing result."
            )
        if i == 2:
            self.set_note(
                "Local history   ·   Up to 60 locations. Clearing this list keeps all published files."
            )
        elif i == 3:
            self.set_note(
                "Open edits are retained for this session only. Save applied projects before closing."
            )
        else:
            self.set_note(
                (
                    "Summary uses the active study and its cuts, including rows outside the preview."
                    if i == 1
                    else self.reason
                    or "Ready to publish   ·   New files only. Existing results are preserved."
                ),
                i != 1 and bool(self.reason),
            )

    def save_zip(self):
        if not self.w.in_results():
            self.w.page(20)
        if self.w.in_results():
            self.publish(True)

    def publish(self, zip_output):
        w = self.w
        if self.pages.currentIndex() in (2, 3):
            self.switch(0)
            self.set_note(
                "Check the active result. Use Export again to choose a new destination."
            )
            return
        stats = self.pages.currentIndex() == 1
        try:
            if stats:
                self.summary.current()
                self.summary_ticket = self.summary.origin
            elif self.reason:
                raise ValueError(self.reason)
            if zip_output:
                dest, _ = QFileDialog.getSaveFileName(
                    self,
                    "Publish portable ZIP",
                    str(
                        Path(w.directory)
                        / (
                            "HDS-"
                            + (
                                "Summary"
                                if stats
                                else self.info["module"].replace(" ", "-")
                            )
                            + ".zip"
                        )
                    ),
                    "ZIP (*.zip)",
                    options=QFileDialog.DontConfirmOverwrite,
                )
            else:
                dest = QFileDialog.getExistingDirectory(
                    self, "Choose a parent folder", w.directory
                )
            if not dest:
                self.set_note(
                    "Cancelled. The selection and previous publications are unchanged."
                )
                return
            if (stats and self.summary_ticket != results.identity(w.s)) or (
                not stats and self.ticket != w.export_ticket()
            ):
                raise ValueError(
                    "The study changed. Return to the editor, then review again."
                )
            if stats:
                self.summary.current()
                path, d = results.publish_statistics(
                    w.s, **self.summary.spec(), path=dest, compressed=zip_output
                )
                self.remember(path, d)
                w.directory = str(path.parent)
            else:
                path = w.publish(dest, zip_output, self.ticket)
            self.switch(2)
            if self.verify_entry():
                self.set_note("Saved and verified   ·   " + path.name)
                w.state.setText(str(path))
        except Exception as exc:  # noqa: BLE001
            self.set_note(str(exc) + "  Retry with a new destination.", True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.side.set_panel_width(247 if self.width() < 1000 else 290)
