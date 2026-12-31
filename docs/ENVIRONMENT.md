# Environment and dependencies

The reference environment uses Linux x86-64, CPython 3.12.16 and Qt 6.10.1. Use the [installation commands](../README.md#run-locally) in a fresh virtual environment. The [lock file](../requirements.txt) records versions and wheel digests for that target. A different platform may require a different wheel. Keep the hash check enabled.

Qt needs a graphical session and system libraries for its display plugin. On Linux with X11, check for the xcb, xkbcommon and OpenGL libraries if the platform plugin fails to load. The test runner uses Qt offscreen. With no registered desktop portal the launcher can choose Qt's built-in file dialogs. See **Shift+F1 → About → System check**.

The source launcher keeps preferences under `$XDG_CONFIG_HOME/hds-source` and data under `$XDG_DATA_HOME/hds-source`. The usual base directories are `~/.config` and `~/.local/share`. If set, HDS_RECOVERY_HOME overrides the recovery directory. A recovery copy is manually requested.

## Optional reference inputs

The default source launch needs only the supplied tutorial tables. If you already have lawful access to a compatible 1.0.0 application data directory, pass its **app** folder to the launcher or test runner.

```bash
.venv/bin/python -IB app/run.py --reference-dir "$HDS_APP"
.venv/bin/python -IB tests/check.py --reference-dir "$HDS_APP"
```

Set HDS_APP to that absolute path first. This option checks the [74 expected file hashes](../app/hds/reference.sha256), stages the recognized inputs in a temporary directory and enables the exercise inputs, the additional example actions and Suite studies. Incomplete or changed inputs stop this mode. Start without the option to use the toy tables alone. Never commit the external directory. A saved study can embed its source rows.

## Software installed separately

PySide6 Essentials and shiboken6 provide the Qt bindings. Matplotlib and Pillow support figures. NumPy, SciPy, Polars, pyhf, PyYAML and Shapely support data and analysis. The [dependency inventory](dependencies.csv) records the reference versions and package metadata. Inspect the installed distributions for their full notices. Package metadata are informational. The source archive contains no Python interpreter, external wheels, Qt or GEOS shared libraries, or external font files.
