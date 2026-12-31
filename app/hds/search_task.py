# SPDX-License-Identifier: GPL-3.0-only
"""Background computation shared by the discrete search dialogs."""

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QProgressDialog


from .dialogs import StudioDialog

class Worker(QThread):
    progress = Signal(int)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn
        self.error = None

    def run(self):
        try:
            self.value = self.fn()
        except Exception as e:  # noqa: BLE001 - report worker failures across Qt event loop
            self.error = str(e) or "Computation failed."


class SearchDialog(StudioDialog):
    def run_task(self, fn):
        wait = QProgressDialog(
            "Calibrating the complete search…", "Stop", 0, 1001, self
        )
        wait.setWindowTitle(self.windowTitle())
        wait.setMinimumDuration(0)
        wait.setAutoClose(False)
        wait.setAutoReset(False)

        def progress(i, n):
            if worker.isInterruptionRequested():
                raise ValueError("Calculation stopped. The applied study is unchanged.")
            if n:
                worker.progress.emit(round(1000 * i / n))

        worker = Worker(lambda: fn(progress), self)
        worker.progress.connect(wait.setValue)
        wait.canceled.connect(worker.requestInterruption)
        worker.finished.connect(wait.accept)
        worker.start()
        result = wait.exec()
        if not result and worker.isRunning():
            worker.requestInterruption()
        worker.wait()
        wait.deleteLater()
        worker.deleteLater()
        if not result:
            raise ValueError("Stopped. The applied study is unchanged.")
        if worker.error:
            raise ValueError(worker.error)
        return worker.value
