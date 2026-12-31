# SPDX-License-Identifier: GPL-3.0-only
"""Linux source entry point. No installer, update check or network bootstrap."""
import os
from pathlib import Path
import sys


def create(reference_dir=None):
    # Keep the source profile separate from the installed desktop settings.
    for key, fallback in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share")):
        base = Path(os.environ.get(key) or Path.home() / fallback)
        os.environ[key] = str(base / "hds-source")
    os.environ.setdefault("POLARS_MAX_THREADS", "4")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if reference_dir is not None:
        from hds import reference
        try:
            reference.prepare(reference_dir)
        except (OSError, ValueError) as err:
            raise SystemExit(f"Could not verify reference data. {err}") from err
    from _hds_health import configure_dialogs
    state = configure_dialogs()
    import matplotlib
    matplotlib.rcParams["text.usetex"] = False
    from PySide6.QtWidgets import QApplication
    from hds.style import setup
    from hds.window import Window
    app = QApplication([sys.argv[0]])
    app.setProperty("hdsPortal", state)
    app.setApplicationName("HEP Data Studio")
    app.setApplicationVersion("1.0.0")
    setup(app)
    window = Window()
    window.show_welcome()
    return app, window


def main(args):
    if args == ["--version"]:
        print("HEP Data Studio 1.0.0 (source)")
        return 0
    ref = None
    if len(args) >= 2 and args[0] == "--reference-dir":
        ref, args = args[1], args[2:]
    if any(arg.startswith("-") for arg in args):
        print("Usage: python3 -IB app/run.py [--reference-dir APP_DIRECTORY] [table.csv | project.hds]", file=sys.stderr)
        return 2
    app, window = create(ref)
    window.show()
    window.open_arguments(args)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
