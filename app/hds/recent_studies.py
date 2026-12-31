# SPDX-License-Identifier: GPL-3.0-only
"""Local file history. Test sessions use the temporary preference store."""
import json
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu
from .appearance import settings
from .data import ROOT, EXAMPLES
from .style import btn

KEY = 'welcome/recentStudiesR1'
LIMIT = 8
TABLES = '*.csv *.CSV *.tsv *.TSV *.txt *.TXT *.dat *.DAT'
PROJECTS = '*.hds *.HDS *.zip *.ZIP result.json'
FILTERS = (f'Data, projects and results ({TABLES} {PROJECTS});;'
           f'Data tables ({TABLES});;HDS projects and results ({PROJECTS});;All files (*)')


def recent():
    try:
        entries = json.loads(settings().value(KEY, '[]'))
        if not isinstance(entries, list):
            return []
        return list(dict.fromkeys(x for x in entries if isinstance(x, str) and
                                  x.startswith('/') and chr(0) not in x))[:LIMIT]
    except (ValueError, TypeError, OSError):
        return []


def store(entries):
    prefs = settings()
    if entries:
        prefs.setValue(KEY, json.dumps(entries[:LIMIT]))
    else:
        prefs.remove(KEY)
    prefs.sync()


def remember(path):
    path = Path(path).absolute()
    if ROOT in path.parents or EXAMPLES.parent in path.parents or path.name == 'result.json' or path.suffix.lower() == '.zip':
        return
    if path.is_file():
        store([str(path)] + [item for item in recent() if item != str(path)])


class RecentStudies:
    def __init__(self, w, home):
        self.window = w
        self.home = home
        self.button = btn(" Recent studies", "folder",
                          "Reopen recent data files or projects", "border", 35)
        self.menu = QMenu(self.button)
        self.menu.setToolTipsVisible(True)
        self.menu.aboutToShow.connect(self.populate)
        self.button.setMenu(self.menu)

    def populate(self):
        self.menu.clear()
        files = recent()
        if not files:
            self.menu.addAction("No recent studies yet").setEnabled(False)
            return
        fm = self.menu.fontMetrics()
        for item in files:
            path = Path(item)
            kind = 'Project' if path.suffix.lower() == '.hds' else 'Data'
            caption = fm.elidedText(path.name, Qt.ElideMiddle, 230)
            folder = fm.elidedText(str(path.parent), Qt.ElideLeft, 165)
            action = self.menu.addAction(f'{caption}    ·    {kind}    /    {folder}'.replace('&', '&&'))
            action.setToolTip(item)
            action.triggered.connect(lambda checked=False, name=item: self.open(name))
        self.menu.addSeparator()
        self.menu.addAction("Clear recent studies").triggered.connect(self.clear)

    def open(self, item):
        path = Path(item)
        if not path.is_file():
            store([p for p in recent() if p != item])
            self.window.state.setText('File no longer available. Removed from recent studies.')
            return
        self.window.enqueue([item])

    def clear(self):
        store([])
        self.window.state.setText('Recent studies cleared. Your files are unchanged.')
