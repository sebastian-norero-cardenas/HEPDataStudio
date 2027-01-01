# HEP Data Studio 1.0.0 · Linux desktop notices

Scientific direction and original software by Sebastián Norero Cárdenas. The desktop package includes the editable HDS program, the packaging scripts, documentation, a synthetic tutorial, the exercise archive and six Inter fonts. The application and original installer code are GPL-3.0-only, without warranty. See LICENSE. Original instructional text and illustrations are CC BY 4.0. See LICENSING.md and LICENSES. The R2 reader keeps the selected code and card visible on Enter, adds reading mode and updates navigation and opening instructions.

## Third-party material included in the DEB

Inter 4.1 · Copyright (c) 2016 The Inter Project Authors (https://github.com/rsms/inter). Six unmodified TTF files, Regular, Medium, SemiBold, Bold, Italic and BoldItalic, are distributed under the SIL Open Font License 1.1. The full copyright notice and license accompany the installed fonts in LICENSES/Inter-OFL.txt and the system copyright file. The [original font archive](https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip) is checked by linux/build.py. The fonts are loaded for this application only.

## Separately installed components

APT resolves the libraries named in linux/depends. On Ubuntu their copyright notices are under /usr/share/doc. On first setup this program obtains unmodified, prebuilt CPython and wheel archives directly from Astral and PyPI, or from an explicitly supplied local directory. The DEB contains neither a Python distribution nor any wheel or shared library. Its manual and reader work before setup. Later launches use local files. No package repository, signing key, background service or telemetry is installed.

- [CPython](https://www.python.org/downloads/release/python-31216/) 3.12.16 uses the Python Software Foundation license and historical terms. [Astral's standalone build](https://github.com/astral-sh/python-build-standalone/releases/tag/20261211) includes additional libraries with their own terms. Its pinned archive is identified by linux/python.url and linux/python.sha256. The interpreter license is under python/lib/python3.12/LICENSE.txt in the local environment.
- The [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) distributions PySide6 Essentials and Shiboken6 6.10.1 offer the license alternatives recorded in the inventory. The Qt libraries and plugins are loaded dynamically. Modules and included third-party works can have separate terms. See [Qt sources](https://download.qt.io/archive/qt/6.10/6.10.1/), [Qt for Python sources](https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.10.1), [LGPLv3](https://www.gnu.org/licenses/lgpl-3.0.html) and [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html).
- [Shapely](https://pypi.org/project/shapely/2.1.2/) includes [GEOS](https://libgeos.org/) 3.13.1 under the LGPL. See [GEOS sources](https://download.osgeo.org/geos/geos-3.13.1.tar.bz2) and the wheel's LICENSE_GEOS. NumPy and SciPy include OpenBLAS, LAPACK, libgfortran with a GCC runtime exception and libquadmath under the LGPL. Consult their full license files and the [GCC project](https://gcc.gnu.org/).
- Matplotlib, fontTools and Pillow include or use further components such as fonts and codecs. tqdm has a joint MIT and MPL-2.0 notice. The wheel records and license files govern those components. See [MPL-2.0](https://www.mozilla.org/MPL/2.0/).

The file linux/components.csv lists the primary terms and the installed notice locations for all 29 wheels. Version, binary URL, digest and available source links appear in linux/wheels.json. The list identifies direct distribution artifacts. It is not an exhaustive license declaration for every internal component of every upstream binary. Review those separately before redistributing any downloaded environment.

## Replacing a library

A user can install another compatible environment, including a modified Qt or PySide6, and run HDS with an absolute interpreter path. For example, after preparing the replacement, run

```sh
HDS_PYTHON="$HOME/my-env/bin/python3" /usr/bin/hep-data-studio
```

The launcher uses that interpreter and skips automatic setup. The package integrity command is optional and does not prevent execution of modified components. HDS imposes no additional restriction on debugging modifications to these libraries. Its licenses do not change ownership of user data, projects or analysis results.
