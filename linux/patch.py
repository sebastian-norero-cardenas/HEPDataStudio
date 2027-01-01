# SPDX-License-Identifier: GPL-3.0-only
"""Adapt the upstream launcher and help for the isolated Linux desktop package."""
from pathlib import Path
def edit(path, changes):
    s = path.read_text()
    for old,new in changes:
        if s.count(old)!=1:raise ValueError(f'Unexpected upstream text in {path.name}: {old}')
        s=s.replace(old,new)
    path.write_text(s)
def apply(base):
    edit(base/'app/run.py',[
        ('Linux source entry point. No installer, update check or network bootstrap.', 'Packaged Linux launcher. Local isolated profile and isolated CPython.'),
        ('Keep the source profile separate from the installed desktop settings.', 'Keep this Linux package separate from the source and private installations.'),
        ('base / "hds-source"', 'base / "hds-linux"'),
        ('app = QApplication([sys.argv[0]])','app = QApplication(["hep-data-studio-linux"])\n    app.setDesktopFileName("hep-data-studio-linux")'),
        ('1.0.0 (source)','1.0.0 (Linux desktop)'),
        ('Usage: python3 -IB app/run.py','Usage: hep-data-studio')])
    edit(base/'app/hds/support.py',[
        ('Source checkout   ·   Local Python environment','Linux desktop package   ·   Per-user Python'),
        ('Running from source','Linux package · isolated profile'),
        ('Dependencies are installed separately. See LICENSING.md in the repository.', 'Qt for Python and scientific libraries are installed per user. See NOTICES.md for third-party licenses and source links.'),
        ('See LICENSE in the source folder.','See LICENSE in the installation folder.'),
        ('self.buttons("Read exercises","Open file…")','block("Lab book · Integrated R2", "Choose Lab book, type T041 and press Enter for the dimuon fit. In reading mode, follow the T041 link.")\n            self.buttons("Read exercises","Open file…","Lab book")'),
        ('block("Practice data",','block("Particle physics lab book", "Open Lab book for 68 exercises with inputs and 25 optional reference labs. Type a code such as T041 and press Enter, or use the index in reading mode. The numbered guide below uses separate data.")\n            block("Practice data",'),
        ('"Hide answer" if self.show_answer else "Check result")','"Hide answer" if self.show_answer else "Check result", "Lab book")'),
        ('        w = self.host\n        if self.section=="Quick start":','''        w = self.host
        if k == 2 and self.section in ("Quick start", "Exercises"):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            book = Path(__file__).resolve().parents[2] / "exercises" / "HDS-Tool-Lab-01.html"
            if not book.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(book))):
                QMessageBox.information(self, "Lab book", "Open this file in a browser.\\n" + str(book))
            return
        if self.section=="Quick start":''')])
