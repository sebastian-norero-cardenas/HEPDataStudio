# SPDX-License-Identifier: GPL-3.0-only
"""Shared study commands. Only explicit recovery copies contain unfinished fields."""
from copy import copy
from pathlib import Path
from zipfile import ZipFile
import json

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QMainWindow, QDialog, QFileDialog, QMessageBox

from . import study_io
from .data import EXAMPLES, ROOT
from .statistics import NONE
from .table_data import save_table


def signature(s):
    """Track input changes, not selection highlights, hover, scroll or fit caches."""
    c = s.campaign
    return {
        "source": (s.src.digest, s.src.revision, tuple(s.src.formulas)),
        "filters": (tuple(s.cuts), s.paused_cuts),
        "mapping": (s.x, s.y, s.color, s.logx, s.logy),
        "hist": s.hist if s.hist and s.hist.custom else None,
        "fit": s.fit if s.fit and s.fit.model != NONE else None,
        "quantities": tuple((k, tuple(v)) for k, v in s.fit_quantities.items() if v),
        "profile": s.profile,
        "scan": s.scan,
        "regions": s.regions,
        "constraints": id(s.constraints) if s.constraints and s.constraints.tests else None,
        "robustness": id(s.robustness) if s.robustness else None,
        "adaptive": id(s.adaptive) if s.adaptive else None,
        "campaign": (len(c.rounds), c.goal, c.budget, len(c.now.imports)) if c else None,
        "distribution": (s.distribution, tuple(id(t) for t in s.comparisons)),
        "relationship": s.relationship,
        "decisions": id(s.decisions) if s.decisions and s.decisions.rules else None,
    }


def dirty(s):
    return study_io.has_draft(s) or (s.saved_state is not None and signature(s) != s.saved_state)


def describe_study(s):
    pieces = ["Original data", f"{len(s.cuts)} active + {len(s.paused_cuts)} paused filters"]
    if s.src.formulas:
        pieces.append(f"{len(s.src.formulas)} observables")
    if s.fit:
        pieces.append(s.fit.model)
    n = sum(len(v) for v in s.fit_quantities.values())
    if n:
        pieces.append(f"{n} derived quantities")
    for key in ("profile", "regions", "scan", "distribution", "relationship", "decisions",
                "constraints", "robustness", "adaptive", "campaign"):
        if getattr(s, key) is not None:
            if key == "decisions" and not s.decisions.rules:
                continue
            if key == "constraints" and not s.constraints.tests:
                continue
            pieces.append(key.title())
    return "  ·  ".join(pieces)


def describe_target(path):
    try:
        with ZipFile(path) as z:
            if z.getinfo("comparison.json").file_size > 4 * 1024**2:
                return "Existing file"
            d = json.loads(z.read("comparison.json"))
        if d["format"] in ("hds.data/1", "hds.data/2"):
            return "Table snapshot"
        if d["format"] == study_io.FORMAT:
            items = list(d["parts"])
            if d["drafts"]:
                items.append("drafts")
            source = d["parts"].get("analysis", {}).get("recipe", {})
            return "Study  ·  " + ", ".join(items) + "  ·  " + source.get("spec", {}).get("model", "")
        return "Project  ·  " + d["format"] + "  ·  " + d.get("spec", {}).get("model", "")
    except Exception:
        return "Unrecognized file"


def choice(parent, title, heading, text, actions):
    box = QMessageBox(parent)
    box.setTextFormat(Qt.PlainText)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle(title)
    box.setText(heading)
    box.setInformativeText(text)
    buttons = {box.addButton(label, role): result for label, role, result in actions}
    cancel = box.addButton(QMessageBox.Cancel)
    for button, action in buttons.items():
        if action in ("save", "apply", "keep"):
            button.setObjectName("primary")
    for button in box.buttons():
        button.setMinimumHeight(max(32, button.fontMetrics().height() + 12))
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec()
    return buttons.get(box.clickedButton(), "cancel")


def draft_message(s):
    labels = {11: "Statistics", 12: "Inference", 17: "Distributions",
              18: "Relationships", 19: "Decisions"}
    items = [labels[k] for k in s.pending_edits if k in labels]
    if s.formula_draft:
        items.append("Observables")
    for m, row in study_io.previews(s).items():
        items.append(f"{row[1] or 'Unnamed quantity'} ({m})")
    return ", ".join(items)


class StudyActions(QMainWindow):
    def study_caption(self, s):
        if not s.project_name:
            return s.source_title or s.src.path.name
        model = s.fit.model if s.fit and s.fit.model != NONE else ""
        return s.project_name + (f"  ·  {model}" if model else "")

    def update_study_badge(self):
        if not self.s or self.in_welcome() or self.in_suite() or self.in_results():
            self.study_badge.hide()
            self.undo_filters.hide()
            return
        s = self.s
        draft = study_io.has_draft(s)
        changed = dirty(s)
        title = " Draft…" if draft else " Unsaved…" if changed else " Save study…"
        if self.study_badge.text() != title:
            self.study_badge.setText(title)
            self.study_badge.setObjectName("action" if changed else "tiny")
            self.study_badge.style().unpolish(self.study_badge)
            self.study_badge.style().polish(self.study_badge)
        self.study_badge.setVisible(self.main.currentIndex() in study_io.PAGES)
        note = ("Keep draft separately   ·   " + draft_message(s) if draft else
                "Save study   ·   Ctrl+S\n" + describe_study(s))
        if self.study_badge.toolTip() != note:
            self.study_badge.setToolTip(note)
            self.study_badge.setAccessibleName(note)
        self.undo_filters.setVisible(bool(s.filter_undo) and self.main.currentIndex() in (0, 1, 2, 3, 6))
        origin = "Example   ·   " if not s.project_name and EXAMPLES in s.src.path.parents else ""
        self.setWindowTitle("HEP Data Studio   /   HDS-1.0.0   /   " + origin + self.study_caption(s)
                            + ("   ·   Draft" if draft else "   ·   Unsaved" if changed else ""))
        idx = self.sources.currentIndex()
        if idx < 0 or idx >= len(self.studies) or self.studies[idx] is not s:
            return
        caption = self.study_caption(s)
        if s.project_name:
            others = {self.sources.itemText(i) for i in range(len(self.studies)) if i != idx}
            base, n = caption, 1
            while caption in others:
                n += 1
                caption = f"{base} ({n})"
        else:
            caption = self.sources.itemText(idx)
        detail = (f"{origin}{caption}\n{s.src.path}   ·   {len(s.ids):,} / {s.src.size:,} rows"
                  f"   ·   r{s.src.revision}\nSHA-256  {s.src.digest}")
        for combo in (self.sources, getattr(self.stats, "sources", None)):
            if combo is None or combo.count() != len(self.studies) or combo.currentIndex() != idx:
                continue
            if combo.itemText(idx) != caption or combo.toolTip() != detail:
                with QSignalBlocker(combo):
                    combo.setItemText(idx, caption)
                    combo.setItemData(idx, detail, Qt.ToolTipRole)
                    combo.setToolTip(detail)

    def save_badge(self):
        if self.s:
            if study_io.has_draft(self.s):
                self.store_study(self.s, keep=True)
            else:
                self.save_source()

    def confirm_close(self, studies):
        focus = self.focusWidget()
        if self._check_close(studies):
            return True
        self.activateWindow()
        if focus is not None and focus.isVisibleTo(self):
            focus.setFocus(Qt.OtherFocusReason)
        return False

    def _check_close(self, studies):
        if self.desk.timer.isActive():
            self.desk.changed()
        if self.distributions.timer.isActive():
            self.distributions.flush()
        affected = [s for s in studies if dirty(s)]
        for i, s in enumerate(affected):
            draft = study_io.has_draft(s)
            heading = "Keep unfinished work?" if draft else "Save changes before closing?"
            info = self.study_caption(s) + "\n\n"
            if draft:
                info += "Pending edits  ·  " + draft_message(s) + "\n\nKeep a .hds copy with drafts separate from applied results. Reopen it with Open project."
            else:
                info += describe_study(s)
            suffix = f"   ·   {i + 1} of {len(affected)}" if len(affected) > 1 else ""
            result = choice(self, "Close study" + suffix, heading, info, [
                ("Keep draft…" if draft else "Save study…", QMessageBox.AcceptRole, "save"),
                ("Discard", QMessageBox.DestructiveRole, "discard"),
            ])
            if result == "cancel" or (result == "save" and not self.store_study(s, keep=draft)):
                return False
        return True

    def save_source(self):
        if not self.s:
            return False
        if self.desk.timer.isActive():
            self.desk.changed()
        if self.distributions.timer.isActive():
            self.distributions.flush()
        s = self.s
        if self.main.currentIndex() == 11 and not self.fit_output_ready():
            return False
        if s.pending_edits or s.formula_draft:
            self.state.setText("Finish the pending edits or choose Draft… to keep them separately.")
            return self.store_study(s, keep=True)
        return self.store_study(s)

    def table_snapshot(self):
        if (self.s is not None and not self.in_results() and not self.in_suite()
                and self.main.currentIndex() in (0, 1, 2, 3)):
            if self.desk.timer.isActive():
                self.desk.changed()
            return self.store_study(self.s, snapshot=True)

    def store_study(self, s, *, snapshot=False, keep=False):
        before = signature(s), study_io.encode(study_io.drafts(s))
        staged = s
        activate = False
        partial = False
        previews = study_io.previews(s)
        if not snapshot and not keep and previews:
            q = self.stats.quantities
            can_apply = (self.stats.s is s and self.stats.c is not None and not self.stats.dirty
                         and s.fit and len(previews) == 1 and s.fit.model in previews
                         and q.result is self.stats.c.statistics and q.add.isEnabled())
            options = []
            if can_apply:
                options.append((("Update" if q.editing is not None else "Add") + " && save",
                                QMessageBox.AcceptRole, "apply"))
            else:
                options.append(("Keep draft…", QMessageBox.AcceptRole, "keep"))
            options.append(("Save without draft", QMessageBox.ActionRole, "without"))
            action = choice(self, "Save study", "Derived quantity preview",
                            draft_message(s) + "\n\nOnly committed rows are results. Saving without the draft leaves the preview open.", options)
            if action == "cancel":
                return False
            keep, activate, partial = action == "keep", action == "apply", action == "without"
            if not keep:
                staged = copy(s)
                staged.quantity_drafts = {}
                if activate:
                    staged.fit_quantities = dict(s.fit_quantities)
                    staged.fit_quantities[s.fit.model] = q.proposed_rows()
        caption = ("Save table snapshot · Data, observables and filters only" if snapshot else
                   "Keep draft · Applied study and separate unfinished edits" if keep else
                   "Save study · " + describe_study(staged))
        start = Path(self.directory)
        if start.is_relative_to(EXAMPLES.parent) or start.is_relative_to(ROOT) or start.is_relative_to(ROOT.parent/"samples"):
            start = Path.home()
        dialog = QFileDialog(self, caption, str(start), "HDS project (*.hds)")
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setDefaultSuffix("hds")
        dialog.setOption(QFileDialog.DontConfirmOverwrite, True)
        name = Path(s.project_name or s.src.path.name).stem
        dialog.selectFile(name + ("-table" if snapshot else "-draft" if keep else "") + ".hds")
        accepted = dialog.exec() == QDialog.Accepted
        files = dialog.selectedFiles()
        dialog.deleteLater()
        if not accepted or not files:
            return False
        path = Path(files[0])
        if path.resolve().is_relative_to(EXAMPLES.parent) or path.resolve().is_relative_to(ROOT) or path.resolve().is_relative_to(ROOT.parent/"samples"):
            self.message("Protect bundled samples", "Save your work outside the HDS application and sample folders.", True)
            return False
        if path.suffix.lower() != ".hds":
            self.message("Choose the .hds extension", "The source data must stay separate.", True)
            return False
        try:
            if path.exists():
                previous = describe_target(path)
                heading = "Replace an analysis with a table?" if snapshot and previous != "Table snapshot" else "Replace this file?"
                contents = ("Data, observables and filters only. Any fit and derived quantities in the old file will be lost."
                            if snapshot else describe_study(staged) + ("  ·  Drafts" if keep else ""))
                if choice(self, "Confirm replacement", heading,
                          f"{path.name}\nExisting   ·   {previous}\nNew   ·   {contents}",
                          [("Replace", QMessageBox.DestructiveRole, "replace")]) != "replace":
                    return False
            if before != (signature(s), study_io.encode(study_io.drafts(s))) or not any(v is s for v in self.studies):
                raise ValueError("Study changed. Review your edits before saving.")
            if snapshot:
                save_table(s, path, verify=True)
            else:
                study_io.save(staged, path, keep=keep)
        except Exception as exc:
            self.message("Could not save study", str(exc), True)
            return False
        from .recent_studies import remember
        remember(path)
        self.directory = str(path.parent)
        for study in self.studies:
            if study.project_path == path.absolute() and (study is not s or snapshot):
                # The matching file no longer backs this open study.
                study.saved_state = {**signature(study), "file_replaced": True}
                study.project_path = None
        if not snapshot and not keep:
            if activate:
                q.commit()
            s.project_name = path.name
            s.project_path = path.absolute()
            s.saved_state = signature(s)
        detail = ("Table snapshot only" if snapshot else "Includes separate drafts" if keep else
                  "Preview excluded" if partial else describe_study(staged))
        self.state.setText(f"Saved {path.name}   ·   {detail}")
        self.update_study_badge()
        return True
