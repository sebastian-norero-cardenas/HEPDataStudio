# SPDX-License-Identifier: GPL-3.0-only
# Original teaching prose is available separately under CC BY 4.0. See LICENSING.md.
"""Local help, teaching material, verified recovery copies and build information."""
from html import escape
from pathlib import Path
from importlib.metadata import version, PackageNotFoundError
import os
import sys
from PySide6.QtCore import Qt, qVersion
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QHBoxLayout, QVBoxLayout, QMessageBox,
    QTextBrowser, QSizePolicy,
)
from . import appearance, recovery, study_io
from . import reference
from .style import btn, label, line, pix, Combo, MINT, SUB
from .inspector import PAGES
from .module_guides import GUIDES, WELCOME
from .handbook import LESSONS, QUICK

SECTIONS = ("Quick start", "Manual", "Exercises", "Recovery", "About")


def module_entries():
    return [("Welcome" if i == 22 else PAGES[i][0], steps) for i, steps in
            [(22, WELCOME)] + sorted(GUIDES.items(), key=lambda row: PAGES[row[0]][0])]


def credit():
    return ("HEP Data Studio 1.0.0, Field guide and exercises. "
            "Scientific direction: Sebastián Norero Cárdenas. "
            "CC BY 4.0 · https://creativecommons.org/licenses/by/4.0/")

def build_text():
    return ("HEP Data Studio   /   1.0.0   /   HDS-1.0.0\n"
            f"Linux x86-64   ·   Python {sys.version.split()[0]}   ·   Qt {qVersion()}\n"
            "Source checkout   ·   Local Python environment")


class Support(QDialog):
    def __init__(self, host, tab="Quick start"):
        super().__init__(host)
        self.host = host
        self.setWindowTitle("Help & recovery    /    HEP Data Studio")
        self.setMinimumSize(645, 442)
        self.resize(min(810, max(665, host.width()-50)), min(578, max(460, host.height()-62)))
        self.pages = module_entries()
        self.files = []
        self.last = ""
        self.diag = None
        self.show_answer = False
        v = QVBoxLayout(self)
        v.setContentsMargins(25,18,25,18)
        v.setSpacing(12)
        head = QHBoxLayout()
        logo = label("")
        logo.setPixmap(pix("brand",size=36))
        head.addWidget(logo)
        head.addSpacing(6)
        head.addWidget(label("HEP Data Studio",20, bold=True))
        head.addStretch()
        head.addWidget(label("1.0.0",11,MINT,True,0.8))
        v.addLayout(head)
        nav = QHBoxLayout()
        nav.setSpacing(5)
        self.tabs = QButtonGroup(self)
        for i, title in enumerate(SECTIONS):
            choice = btn(title,kind="border",size=35)
            choice.setCheckable(True)
            self.tabs.addButton(choice,i)
            nav.addWidget(choice,1)
        self.tabs.idClicked.connect(self.open_tab)
        v.addLayout(nav)
        self.pick = Combo()
        self.pick.setFixedHeight(35)
        self.pick.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.pick.currentIndexChanged.connect(self.reload)
        v.addWidget(self.pick)
        self.page = QTextBrowser()
        self.page.setAccessibleName("Section content")
        self.page.setOpenExternalLinks(False)
        self.page.setFrameShape(QTextBrowser.NoFrame)
        self.page.setStyleSheet("QTextBrowser {background:transparent; padding: 0; border: none}")
        self.page.document().setDocumentMargin(3)
        v.addWidget(self.page,1)
        v.addWidget(line())
        actions = QHBoxLayout()
        self.close_button = btn("Close",kind="quiet",size=34)
        self.close_button.clicked.connect(self.reject)
        actions.addWidget(self.close_button)
        actions.addStretch()
        self.extra = btn("Action",kind="border",size=34)
        self.more = btn("Action",kind="border",size=34)
        self.main = btn("Action",kind="primary",size=34)
        for i, b in enumerate([self.main,self.more,self.extra]):
            b.clicked.connect(lambda checked=False,k=i:self.action(k))
        actions.addWidget(self.extra)
        actions.addWidget(self.more)
        actions.addWidget(self.main)
        v.addLayout(actions)
        self.open_tab(SECTIONS.index(tab))

    def open_tab(self,i):
        self.tabs.button(i).setChecked(True)
        self.section = SECTIONS[i]
        self.last = ""
        self.show_answer = False
        names = []
        default = 0
        self.files = []
        if i == 1:
            names = [n for n,_ in self.pages]
            idx = 22 if self.host.in_welcome() else 20 if self.host.in_results() else 21 if self.host.in_suite() else self.host.main.currentIndex()
            name = PAGES.get(idx, ("Welcome",))[0]
            default = names.index(name) if name in names else 0
        if i == 2:
            names = [row[0] for row in LESSONS]
            default = getattr(self.host,"help_lesson",0)
        if i == 3:
            try:
                self.files = recovery.list_copies()
                names = [recovery.display(path) for path in self.files]
            except Exception as exc:
                self.files = []
                self.last = str(exc)
        if i == 4:
            names = ["Version & credits", "System check", "Runtime & notices", "Licenses"]
        self.pick.blockSignals(True)
        self.pick.clear()
        self.pick.addItems(names)
        self.pick.setVisible(bool(names))
        self.pick.setAccessibleName(self.section+" selection")
        self.pick.setToolTip("")
        if names:
            self.pick.setCurrentIndex(default)
        self.pick.blockSignals(False)
        self.render()

    def reload(self,index):
        self.show_answer = False
        self.last = ""
        if self.section=="Exercises" and index >= 0:
            self.host.help_lesson = index
        self.render()

    def buttons(self,*names):
        for index,button in enumerate((self.main,self.more,self.extra)):
            text = names[index] if index<len(names) else ""
            button.setVisible(bool(text))
            button.setEnabled(True)
            button.setText(text)
            button.setAccessibleName(text)
            if text:
                button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text)+32)

    def render(self):
        light = appearance.light()
        accent, muted, ink = ("#006b63","#465874","#14203a") if light else ("#63dfcb","#b4c2db","#f0f4ff")
        bits = []
        def heading(text):
            bits.append(f'<p style="color:{ink};font-size:19px;font-weight:bold;margin:4px 0 11px">{escape(text)}</p>')
        def block(name,text):
            bits.append(f'<p style="color:{muted};font-size:14px;margin:5px 0 13px"><b style="color:{accent}">{escape(name)}</b><br>{escape(text).replace(chr(10),"<br>")}</p>')
        i = self.pick.currentIndex()
        if self.section=="Quick start":
            heading("Your first analysis")
            for n,(title,body) in enumerate(QUICK,1):
                block(f"0{n}    {title}",body)
            self.buttons("Read exercises","Open file…")
        elif self.section=="Manual":
            name, steps = self.pages[i]
            heading(name)
            for n,step in enumerate(steps,1):
                block("0"+str(n)+"    "+step.title,step.text)
            block("Keyboard","F1 opens the guide in the current tool. Use Locate to highlight a control. Ctrl+Home returns to Welcome.")
            block("License","Manual text · CC BY 4.0  /  About → Licenses")
            self.buttons("Find a tool")
        elif self.section=="Exercises":
            row = LESSONS[i]
            heading(row[0][5:])
            present = reference.enabled() and (reference.root() / row[1]).is_file()
            block("Practice data", row[1] if present else row[1] + "  ·  Separate reference file. The toy tables use different inputs.")
            block("In the workspace",row[2])
            if len(row)>4:
                block("Expression",row[4])
            if self.show_answer:
                block("Check your result",row[3])
            else:
                block("Return here","Open Help again and choose Exercises. Your last exercise stays selected while HDS is open.")
            block("License","Exercise and solution text · CC BY 4.0  /  About → Licenses")
            self.buttons("Open exercise data" if present else "Browse toy examples", "Hide answer" if self.show_answer else "Check result")
        elif self.section=="Recovery":
            s = self.host.s
            allowed = s is not None and self.host.loading is None and self.host.work.currentWidget() is self.host.editor and self.host.main.currentIndex() in study_io.PAGES
            heading("Keep a separate copy")
            if self.last:
                block("Recovery status",self.last)
            if allowed:
                block("Current study",self.host.study_caption(s)+"   ·   "+str(s.src.size)+" rows")
            else:
                block("Create a copy","Open a study in Data Studio or Statistics first. Use the dedicated Save command for multi-study figures and comparisons.")
            block("What is kept","Create copy saves the embedded data, applied study and supported drafts on this computer. Copies are manual. Reopening adds a separate unsaved study.")
            if self.files:
                self.pick.setToolTip(self.pick.currentText())
                block("Selected copy",self.pick.currentText()+"\nRemove copy deletes only this snapshot.")
            else:
                block("Your copies","No recovery copies found in this profile.")
            block("Storage","Custom folder set by HDS_RECOVERY_HOME." if "HDS_RECOVERY_HOME" in os.environ else str(recovery.folder()))
            self.buttons("Create copy","Open copy" if self.files else "","Remove copy…" if self.files else "")
            self.main.setEnabled(allowed)
        elif i==1:
            import _hds_health as health
            if self.diag is None:
                self.diag = health.summary()
            info = self.diag
            app = QApplication.instance()
            fallback = app.testAttribute(Qt.AA_DontUseNativeDialogs)
            self.details = [
                ("Installation", "Running from source"),
                ("Data", "Local reference inputs and toy tables" if reference.enabled() else "Three synthetic tables"),
                ("Qt platform", app.platformName()),
                ("Desktop portal", info["portal"]),
                ("File dialogs", "Built-in Qt dialogs" if fallback else "Desktop defaults"),
            ]
            heading("System check")
            for key,value in self.details:
                block(key,value)
            if fallback:
                block("Open and save", "Qt handles file selection directly. Some desktop integration features may be unavailable.")
            block("What gets copied","Version and the five items above. Paths, study names and data are excluded.")
            self.buttons("Copy diagnostics","Refresh")
        elif i==2:
            heading("Runtime & notices")
            block("Local environment", "Dependencies are installed separately. See LICENSING.md in the repository.")
            for package in ("PySide6-Essentials", "shiboken6", "matplotlib", "numpy", "scipy", "polars", "pyhf", "shapely"):
                try:
                    block(package, version(package))
                except PackageNotFoundError:
                    block(package, "Unknown version")
            self.buttons("Copy version")
        elif i==3:
            heading("Licenses")
            block("HEP Data Studio source code · GPLv3 only","The original program code is licensed under the GNU General Public License, version 3 only (GPL-3.0-only). It is provided without warranty to the extent permitted by law. See LICENSE in the source folder.")
            block("Manual and exercises · CC BY 4.0","Credit HEP Data Studio, name the work and version, link the license and indicate changes. This includes original instructions, worked answers and the exercise 11 worksheet. See LICENSES/CC-BY-4.0.txt.")
            block("Attribution",credit())
            block("Separate rights","Data, embedded project inputs, marks and third-party material have separate terms. Your own data and analysis results are not automatically licensed by HDS.")
            self.buttons("Copy attribution")
        else:
            heading("HEP Data Studio")
            block("HEP Software Suite","Interactive data exploration, particle physics and statistical inference.")
            block("Build",build_text())
            block("Scientific direction","Sebastián Norero Cárdenas")
            block("Licenses","Code · GPLv3 only    /    Manual and exercises · CC BY 4.0")
            block("Acknowledgements","The desktop interface uses Qt for Python. NumPy, SciPy and Matplotlib support analysis and plotting. See Runtime & notices for the local package versions.")
            self.buttons("Copy version")
        self.page.setHtml("".join(bits))
        self.page.verticalScrollBar().setValue(0)

    def action(self,k):
        w = self.host
        if self.section=="Quick start":
            if k==0:self.open_tab(2)
            else:
                self.accept()
                w.open_dialog()
        elif self.section=="Manual":
            self.accept()
            w.find_tool()
        elif self.section=="Exercises":
            if k==1:
                self.show_answer = not self.show_answer
                self.render()
                return
            path = reference.root()/LESSONS[self.pick.currentIndex()][1]
            if not reference.enabled() or not path.is_file():
                self.accept()
                w.browse_examples()
                return
            self.accept()
            w.enqueue([str(path)],"table")
        elif self.section=="About":
            contents = credit() if self.pick.currentIndex()==3 else build_text()
            if self.pick.currentIndex()==1:
                if k==1:
                    self.diag = None
                    self.render()
                    return
                contents += "\n" + "\n".join(name+"   "+value for name,value in self.details)
            QApplication.clipboard().setText(contents)
            self.main.setText("Copied")
        else:
            try:
                if k==0:
                    dest = recovery.create(w)
                    self.open_tab(3)
                    self.pick.setCurrentIndex(self.files.index(dest))
                    self.last = "Verified copy created. Your original study is unchanged."
                elif k==1:
                    recovery.restore(w,self.files[self.pick.currentIndex()])
                    self.accept()
                    return
                else:
                    path = self.files[self.pick.currentIndex()]
                    question = QMessageBox(self)
                    question.setWindowTitle("Remove recovery copy?")
                    question.setTextFormat(Qt.PlainText)
                    question.setText("Remove this copy from this computer?")
                    question.setInformativeText(recovery.display(path)+"\nYour open study and original files will remain.")
                    question.setStandardButtons(QMessageBox.Cancel|QMessageBox.Yes)
                    question.button(QMessageBox.Yes).setText("Remove copy")
                    question.setDefaultButton(QMessageBox.Cancel)
                    if question.exec()!=QMessageBox.Yes:
                        return
                    recovery.checked(path).unlink()
                    self.open_tab(3)
                    self.last="Recovery copy removed."
            except Exception as error:
                self.last = "Operation stopped. "+(str(error) or "This copy is invalid.")[:250]
            self.render()
