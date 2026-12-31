# SPDX-License-Identifier: GPL-3.0-only
"""Desktop campaign timeline. The design stays frozen while receipts accumulate."""

from pathlib import Path

from .figure_view import StudioCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QWidget,
)

from . import campaign_io as files
from .adaptive_io import pack_seed
from .campaign import GOALS, VIEWS, Campaign, Seed
from .campaign_plot import draw, pct
from .center import Mark, Title, ViewTab
from .center import panel as metric_panel
from .constraint_ui import combo, free, small, wrap
from .inspector import Chapter, Inspector
from .style import LAV, MINT, SUB, TEXT, btn, font, label, line, stack, symbol


class CampaignPanel(QWidget):
    create = Signal(object)
    message = Signal(str)
    configure = Signal()

    def __init__(self, examples):
        super().__init__()
        self.busy = self.immersive = False
        self.c = None
        self.hits = []
        self.view = VIEWS[0]
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body, l = stack(True, (17, 14, 17, 12), 10)
        outer.addWidget(body, 1)
        top, t = stack(False, 0, 8)
        t.addWidget(Mark(16))
        t.addWidget(Title("Campaign Studio"))
        self.tag = free(label("", 12, SUB))
        t.addWidget(self.tag, 1)
        self.sources = combo()
        self.sources.setMaximumWidth(252)
        t.addWidget(self.sources, 2)
        self.big = btn("", "expand", "Focus plot   ·   F11")
        self.big.clicked.connect(self.focus_mode)
        t.addWidget(self.big)
        l.addWidget(top)
        self.cards = []
        self.metrics, m = stack(False, 0, 8)
        for title, tint in zip(
            ("ROUND", "ACCEPTED", "PENDING", "FAILED"),
            (LAV, MINT, "#ffc56c", "#ff8aa6"),
        ):
            box, q = metric_panel(tint, True, (12, 9, 10, 8), 5)
            q.addWidget(free(label(title, 10, tint, True, 0.7)))
            row, r = stack(False, 0, 4)
            value = free(label("", 23, tint, True))
            note = label("", 11, SUB)
            r.addWidget(value, 1)
            r.addWidget(note)
            q.addWidget(row)
            m.addWidget(box, 1)
            self.cards.append((value, note))
        l.addWidget(self.metrics)
        pane, p = stack(True, (12, 10, 12, 9), 3, "card")
        l.addWidget(pane, 1)
        top, t = stack(False, 0, 5)
        self.pages = QButtonGroup(self)
        for i, name in enumerate(VIEWS):
            button = ViewTab(name, 16, size=29)
            button.setCheckable(True)
            self.pages.addButton(button, i)
            t.addWidget(button)
        self.pages.idClicked.connect(lambda i: self.switch(VIEWS[i]))
        self.hint = free(label("", 11, SUB))
        self.hint.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        t.addWidget(self.hint, 1)
        p.addWidget(top)
        self.fig = Figure(facecolor="#111520")
        self.canvas = StudioCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.mpl_connect("button_press_event", self.click)
        p.addWidget(self.canvas, 1)
        p.addWidget(self.canvas.bar)
        self.empty = wrap()
        self.empty.setAlignment(Qt.AlignCenter)
        p.addWidget(self.empty, 1)
        self.note = free(label("", 12, SUB))
        p.addWidget(self.note)
        self.detail, q = stack(True, (12, 10, 12, 9), 7, "pill")
        top, t = stack(False, 0, 5)
        self.prev = btn("", "left", "Previous entry", size=27)
        self.next = btn("", "right", "Next entry", size=27)
        self.prev.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        t.addWidget(self.prev)
        t.addWidget(self.next)
        self.name = free(label("", 13, TEXT, True))
        t.addWidget(self.name, 1)
        self.jump = QLineEdit("1")
        self.jump.setFixedSize(55, 27)
        self.jump.setToolTip("Go to entry")
        self.jump.editingFinished.connect(self.go)
        t.addWidget(self.jump)
        self.denom = label("", 12, SUB)
        t.addWidget(self.denom)
        q.addWidget(top)
        self.desc = free(label("", 12, SUB))
        q.addWidget(self.desc)
        l.addWidget(self.detail)
        self.side = Inspector(16)
        scroll = self.side.scroller()
        self.side.set_panel_width(307)
        outer.addWidget(self.side)
        panel, g = stack(True, (14, 13, 14, 10), 8)
        scroll.setWidget(panel)
        row, r = stack(False, 0, 4)
        r.addWidget(small("STUDY"))
        r.addStretch()
        ex = btn(" Examples", "library", "Choose a study", size=28)
        from .discovery import bind_examples
        bind_examples(ex, examples)
        self.open = btn("", "folder", "Open project", size=28)
        self.save = btn("", "save", "Save campaign and receipts", size=28)
        for item in (ex, self.open, self.save):
            r.addWidget(item)
        g.addWidget(row)
        self.plan = btn(
            " Open Adaptive scan",
            "adaptive",
            "Edit the design for a separate campaign",
            "border",
        )
        self.plan.clicked.connect(lambda: self.configure.emit())
        g.addWidget(self.plan)
        self.fresh = btn(
            " New from current plan",
            "plus",
            "Keep this campaign and create a separate study",
            "border",
        )
        self.fresh.clicked.connect(self.restart)
        g.addWidget(self.fresh)
        g.addWidget(line())
        row, r = stack(False, 0, 7)
        r.addWidget(symbol("campaign", LAV))
        r.addWidget(label("Round history", 15, TEXT, True), 1)
        self.latest = btn(" Latest", "right", "Jump to the current round", size=27)
        self.latest.clicked.connect(
            lambda: self.rounds.setCurrentIndex(self.rounds.count() - 1)
        )
        r.addWidget(self.latest)
        g.addWidget(row)
        self.rounds = combo()
        self.rounds.currentIndexChanged.connect(self.reset_index)
        g.addWidget(self.rounds)
        self.scenario = combo()
        self.scenario.currentIndexChanged.connect(self.reset_index)
        g.addWidget(self.scenario)
        self.progress = wrap("", MINT)
        g.addWidget(self.progress)
        g.addWidget(line())
        g.addWidget(Chapter("Response files", "file", "#7adac1"))
        self.attach = btn(
            " Import responses",
            "folder",
            "Add complete or partial CSV receipts",
            "action",
        )
        self.attach.clicked.connect(self.receive)
        g.addWidget(self.attach)
        self.template = btn(
            " Pending CSV",
            "download",
            "Save a template for pending and failed jobs",
            "border",
        )
        self.template.clicked.connect(self.write_template)
        g.addWidget(self.template)
        self.run = btn(
            " Recount dimuons",
            "statistics",
            "Use the original simulated pairs for this batch",
            "border",
        )
        self.run.clicked.connect(lambda: self.act(lambda: files.recount(self.c)))
        g.addWidget(self.run)
        self.feedback = wrap()
        g.addWidget(self.feedback)
        g.addWidget(line())
        g.addWidget(Chapter("Next round", "campaign", "#eaa3f1"))
        row, r = stack(False, 0, 8)
        r.addWidget(label("Width target", 12, TEXT), 1)
        self.goal = combo([pct(v) for v in GOALS])
        self.goal.setFixedWidth(123)
        self.goal.currentIndexChanged.connect(self.settings)
        r.addWidget(self.goal)
        g.addWidget(row)
        row, r = stack(False, 0, 6)
        r.addWidget(label("Point budget", 12, TEXT), 1)
        self.budget = QLineEdit("8")
        self.budget.setFixedSize(70, 30)
        self.budget.editingFinished.connect(self.settings)
        r.addWidget(self.budget)
        g.addWidget(row)
        self.advance = btn(
            " Create next round",
            "right",
            "Refine original brackets still above target",
            "primary",
            35,
        )
        self.advance.clicked.connect(lambda: self.act(self.c.advance))
        g.addWidget(self.advance)
        self.reason = wrap()
        g.addWidget(self.reason)
        g.addStretch()
        self.setFocusPolicy(Qt.StrongFocus)

    def restart(self):
        try:
            from dataclasses import replace

            from .adaptive import initial

            s = Seed(
                pack_seed(
                    replace(
                        self.s,
                        adaptive=self.s.adaptive or initial(self.s),
                        campaign=None,
                    )
                )
            ).study()
            s.campaign = Campaign(s)
            s.page = 16
            self.create.emit(s)
        except Exception as e:  # noqa: BLE001 - preserve the source plan
            self.fail(e)

    def fail(self, e):
        self.feedback.setText(str(e))
        self.message.emit(str(e))

    def show_study(self, s, names, index):
        self.s = s
        self.busy = True
        self.sources.clear()
        self.sources.addItems(names)
        self.sources.setCurrentIndex(index)
        self.busy = False
        self.c = None
        try:
            if s.campaign is None:
                s.campaign = Campaign(s)
            self.c = s.campaign
        except Exception as err:  # noqa: BLE001 - reject invalid external input at the UI boundary
            self.empty.setText(
                str(err) + "\n\nChoose a plan in Adaptive scan or open an example."
            )
            self.fail(err)
        ok = self.c is not None
        self.empty.setVisible(not ok)
        self.canvas.setVisible(ok)
        self.metrics.setVisible(ok and not self.immersive)
        self.detail.setVisible(ok)
        self.tag.clear()
        self.note.clear()
        self.hint.clear()
        self.progress.clear()
        self.reason.clear()
        for item in (
            self.save,
            self.run,
            self.latest,
            self.rounds,
            self.scenario,
            self.attach,
            self.template,
            self.goal,
            self.budget,
            self.advance,
        ):
            item.setEnabled(ok)
        for button in self.pages.buttons():
            button.setEnabled(ok)
        if not ok:
            self.rounds.clear()
            self.scenario.clear()
            self.budget.clear()
            self.goal.setCurrentIndex(-1)
            self.hits = []
            return
        self.busy = True
        self.view = VIEWS[0] if self.c.now.after else "Ledger"
        self.scenario.clear()
        self.scenario.addItems(["All scenarios", *self.c.a.codes])
        self.scenario.setVisible(len(self.c.a.codes) > 1)
        self.busy = False
        self.feedback.setText(
            "The initial plan is frozen. A new campaign opens in a separate study."
        )
        self.sync()

    def sync(self):
        self.busy = True
        c = self.c
        self.rounds.clear()
        for k, b in enumerate(c.rounds, 1):
            self.rounds.addItem(
                f"Round {k:02d}     ·     {b.counts[0]:,} / {b.total:,} responses"
            )
        self.rounds.setCurrentIndex(len(c.rounds) - 1)
        self.goal.setCurrentIndex(GOALS.index(c.goal))
        self.budget.setText(str(c.budget))
        self.tag.setText("Dimuon cuts" if files.can_recount(c) else c.a.title)
        self.run.setVisible(files.can_recount(c))
        self.busy = False
        self.reset_index()

    def act(self, fn):
        try:
            n = fn()
            self.feedback.setText(
                f"{n:,} responses updated. Save the campaign with Ctrl+S."
                if n is not None
                else "New round created. Export the batch or load its responses."
            )
            self.sync()
        except Exception as err:  # noqa: BLE001 - reject invalid external input at the UI boundary
            self.fail(err)

    def receive(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Import measured responses", "", "CSV files (*.csv)"
        )
        if name:
            self.act(lambda: self.c.ingest(Path(name).read_bytes()))

    def write_template(self):
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Open jobs",
            f"round-{len(self.c.rounds):02d}-pending.csv",
            "CSV (*.csv)",
        )
        if name:
            try:
                Path(name).write_bytes(self.c.now.template())
                self.feedback.setText(
                    "Fill response or mark failed with a reason. Keep all identifiers."
                )
            except OSError as e:
                self.fail(e)

    def settings(self):
        if self.busy or not self.c:
            return
        try:
            n = int(self.budget.text())
            if not 1 <= n <= 256:
                raise ValueError
        except ValueError:
            self.budget.setText(str(self.c.budget))
            self.fail("Budget must be an integer from 1 to 256.")
            n = self.c.budget
        self.c.budget = n
        self.c.goal = GOALS[self.goal.currentIndex()]
        self.refresh()

    def switch(self, view):
        self.view = view
        self.reset_index()

    def reset_index(self):
        if self.busy or not self.c:
            return
        self.index = 0
        self.refresh()

    def refresh(self):
        c = self.c
        self.k = k = self.rounds.currentIndex()
        b = c.rounds[k]
        self.code = (
            self.scenario.currentText() if self.scenario.currentIndex() > 0 else None
        )
        live = b is c.now
        done, pending, bad = b.counts
        self.hint.setText(
            f"{len(b.tasks)} sites   ·   {len(c.a.codes)} "
            + ("scenario" if len(c.a.codes) == 1 else "scenarios")
        )
        for (v, n), num, tag in zip(
            self.cards,
            [f"{k + 1:02d}", f"{done:,}", f"{pending:,}", f"{bad:,}"],
            [f"of {len(c.rounds)}", f"/ {b.total:,}", "responses", "to retry"],
        ):
            v.setText(num)
            n.setText(tag)
        self.pages.button(VIEWS.index(self.view)).setChecked(True)
        self.history = list(c.history(self.code, k + 1))
        _, total, reached, med, worst = self.history[-1]
        self.progress.setText(
            f"{reached:,} / {total:,} brackets at target   ·   {pct(worst)} widest"
            if total
            else "No bracket in this selection."
        )
        self.note.setText(
            f"Median width   {pct(med)}      ·      Widest   {pct(worst)}      ·      Target   {pct(c.goal)}     /     original interval"
            if total
            else "Exploration only   ·   No frontier to refine"
        )
        self.latest.setEnabled(not live)
        for a in (self.attach, self.template, self.run):
            a.setEnabled(live and done < b.total)
        self.budget.setEnabled(live)
        self.goal.setEnabled(live)
        status = c.status
        self.advance.setEnabled(live and status == "Ready to refine")
        msg = {
            "Ready to refine": f"{len(c.planned())} new sites across all scenarios.",
            "Awaiting results": "Complete the open jobs before continuing.",
            "Retry failures": "Resubmit the failed jobs with a measured response.",
            "Target reached": "Every tracked interval meets the chosen width.",
        }
        self.reason.setText(
            status + "   ·   " + msg.get(status, "Review the initial plan.")
            if live
            else "History is read-only. Select Latest to continue."
        )
        self.paint_panel()

    def paint_panel(self):
        self.hits, self.count = draw(
            self.fig, self.c, self.k, self.view, self.code, self.index
        )
        self.canvas.draw_idle()
        self.jump.setText(str(self.index + 1 if self.count else 0))
        self.denom.setText("/ " + str(self.count))
        for w in (self.prev, self.next, self.jump):
            w.setEnabled(self.count > 1)
        b = self.c.rounds[self.k]
        c = self.c
        if not self.count:
            name, desc = "No matching records", "Select another scenario or view."
        elif self.view == "Frontiers":
            t = [v for v in b.after if not self.code or v.code == self.code][self.index]
            a = c.a
            src = a.sources(a.queue[t.rank - 1])
            name = f"#{t.rank}    ·    {t.code}     /     Rows {src[0]} and {src[1]}     ·     {pct(t.fraction)} remaining"
            if files.can_recount(c):
                desc = f"pT > {t.left[0]:g} GeV     ·     |η| cut   {t.left[1]:.8g} – {t.right[1]:.8g}     ·     {int(t.low):,}   /   {int(t.high):,} pairs     ·     Target > {a.p.target:,.0f}"
            else:
                desc = f"({t.left[0]:.9g}, {t.left[1]:.9g})  →  ({t.right[0]:.9g}, {t.right[1]:.9g})     ·     {t.low:.7g}  /  {t.high:.7g}    ·    Threshold {a.p.target:g}"
        elif self.view == "Progress":
            name = f"R{self.k + 1:02d}    /    {len(b.after)} original interval–scenario pairs"
            desc = "Widths are measured along each original edge in the chosen linear or log scales."
        elif self.view == "Ledger":
            j = [
                i
                for i, t in enumerate(b.tasks)
                if not self.code or self.code in t.codes
            ][self.index]
            task = b.tasks[j]
            code = self.code or next(
                (u for u in task.codes if b.state(j, u) == "failed"), task.codes[0]
            )
            val, why = b.results.get((j, code), (None, ""))
            name = f"#{j + 1}   /   {code}   ·   {b.state(j, code)}    {why or (val if val is not None else '')}"
            desc = f"{list(b.index)[j]}    ·    {task.point[0]}    /    {task.point[1]}"
        else:
            code = self.code or c.a.codes[self.index]
            _, n, target, median, widest = list(c.history(code, self.k + 1))[-1]
            name = f"{code}    /    {target} of {n} brackets at target"
            desc = f"Median   {pct(median)}    ·    Widest   {pct(widest)}     ·    Select this scenario in Round history to inspect its brackets."
        for w, t in [(self.name, name), (self.desc, desc)]:
            w.setText(t)
            w.setToolTip(t)

    def step(self, d):
        if self.count:
            self.index = (self.index + d) % self.count
            self.paint_panel()

    def go(self):
        if not self.c or not self.count:
            return
        try:
            self.index = max(0, min(self.count - 1, int(self.jump.text()) - 1))
        except ValueError:
            pass
        self.paint_panel()

    def click(self, event):
        if self.hits and event.ydata is not None:
            y, i = min(self.hits, key=lambda p: abs(p[0] - event.ydata))
            if abs(y - event.ydata) < 0.061:
                self.index = i
                self.paint_panel()

    def focus_mode(self):
        self.immersive = not self.immersive
        self.side.setVisible(not self.immersive)
        self.metrics.setVisible(not self.immersive and self.c is not None)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.side.set_panel_width(270 if self.width() < 1040 else 306)
        for v, n in self.cards:
            v.setFont(font(18 if self.height() < 650 else 23, True))
            n.setVisible(self.width() > 1050)
