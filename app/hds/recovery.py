# SPDX-License-Identifier: GPL-3.0-only
"""User-requested, independent study copies. No scan of arbitrary documents."""
import os
from pathlib import Path
import re
import uuid
from datetime import datetime

from . import study_io, project

PATTERN = re.compile(r"^([0-9]{8}-[0-9]{6})-([a-f0-9]{12})-(.{1,60})[.]hds$")


def folder():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
    return Path(os.environ.get("HDS_RECOVERY_HOME") or data/"HEP-Data-Studio"/"recovery")


def directory():
    path = folder()
    if not path.is_absolute() or path.is_symlink() or (path.exists() and not path.is_dir()):
        raise OSError("Choose a local recovery directory without a symbolic link.")
    return path


def checked(path):
    if (path.parent != directory() or not PATTERN.fullmatch(path.name)
            or path.is_symlink() or not path.is_file()):
        raise ValueError("This copy is missing or is not a regular recovery file.")
    return path


def list_copies():
    root = directory()
    if not root.is_dir():
        return []
    items=[]
    for p in root.iterdir():
        if PATTERN.fullmatch(p.name) and not p.is_symlink() and p.is_file():
            try:
                items.append((p.stat().st_mtime_ns,p))
            except FileNotFoundError:
                continue
    return [p for _,p in sorted(items,reverse=True)]


def display(path):
    name = PATTERN.fullmatch(path.name).group(3)
    try:
        stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d   %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        stamp = "Unavailable"
    return stamp + "   ·   " + PATTERN.fullmatch(path.name).group(2)[:6] + "   ·   " + name


def create(host):
    if host.s is None or host.loading is not None or host.main.currentIndex() not in study_io.PAGES:
        raise ValueError("Switch to Data Studio with an open study first.")
    if host.desk.timer.isActive():
        host.desk.changed()
    if host.distributions.timer.isActive():
        host.distributions.flush()
    study = host.s
    title = Path(study.project_name or study.src.path.name).stem
    clean = re.sub(r"[^\w .-]", "_", title)[:50].strip(" .") or "Study"
    dest = directory()
    dest.mkdir(parents=True, mode=0o700, exist_ok=True)
    if dest.stat().st_uid != os.getuid() or dest.stat().st_mode & 0o077:
        raise OSError("Recovery must be a private folder owned by your account.")
    name = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12] + "-" + clean + ".hds"
    target = dest/name
    # study_io uses a verified temporary archive and an atomic replace.
    study_io.save(study, target, keep=study_io.has_draft(study))
    return target


def restore(host, path):
    if host.loading is not None:
        raise ValueError("Wait for the current import to finish.")
    (study,), board = project.read_project(checked(path))
    if board is not None:
        raise ValueError("Expected a single study.")
    # Never give a recovered study ownership of the original file.
    study.project_path = None
    study.project_name = ""
    study.source_title = "Recovered · " + study.src.path.name
    host.leave_results()
    host.add_study(study)
    study.saved_state = {"recovered": True}
    host.directory = str(Path.home())
    host.update_study_badge()
    host.state.setText("Recovered as a separate study. Choose Save study to keep a new .hds file.")
    return study
