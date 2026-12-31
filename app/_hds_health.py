# SPDX-License-Identifier: GPL-3.0-only
"""Read-only desktop diagnostics. Never start D-Bus services or record a bus address."""
import os, subprocess, shutil
from pathlib import Path
def portal(timeout=2):
    if not os.environ.get('DBUS_SESSION_BUS_ADDRESS') and not (Path(os.environ.get('XDG_RUNTIME_DIR','/run/user/'+str(os.getuid())))/'bus').is_socket():
        return 'no session bus detected'
    path=shutil.which('gdbus')
    if not path: return 'not checked (gdbus unavailable)'
    try:
        for method,state in [('ListNames','running'),('ListActivatableNames','available on demand')]:
            output=subprocess.run([path,'call','--session','--dest','org.freedesktop.DBus','--object-path','/org/freedesktop/DBus','--method','org.freedesktop.DBus.'+method],timeout=timeout,capture_output=True,text=True,check=True).stdout
            if "'org.freedesktop.portal.Desktop'" in output:return state
        return 'not registered'
    except (OSError,subprocess.SubprocessError):return 'session bus check inconclusive'

def summary():
    return {"portal": portal()}


def use_qt_dialogs(state):
    return state in ("not registered","no session bus detected")


def dialog_mode(state):
    return "Built-in Qt dialogs" if use_qt_dialogs(state) else "Desktop defaults"


def configure_dialogs():
    from PySide6.QtCore import Qt, QCoreApplication
    state = portal(timeout=0.35)
    if use_qt_dialogs(state):
        QCoreApplication.setAttribute(Qt.AA_DontUseNativeDialogs, True)
    return state
