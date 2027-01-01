# HEP Data Studio 1.0.1 • Native Linux edition

Scientific direction by Sebastián Norero Cárdenas. The original native application is free to use under LicenseRef-HDS-Free-Use. See LICENSE. The original 1.0.0 rights remain unchanged.

## Components in this package

- The HDS application is compiled as a CPython 3.12 extension with Nuitka 4.5.2. Its runtime exception applies to the generated target. See LICENSES/Nuitka for the copyright, license and exception. The compiler itself is not shipped.
- Inter 4.1 by The Inter Project Authors is used under SIL OFL 1.1. See LICENSES/Inter-OFL.txt. Six original font files are included.
- The two shell scripts for launch and installation are distributed in readable form under GPL-3.0-only. They were adapted on 1 January 2027 for the native edition. The guide and offline lab reader use GPL-3.0-only for their script code. See LICENSES/GPL-3.0-only.txt. The R2 lab reader is unchanged. Its editable teaching project is available separately with the 1.0.0 Linux edition.
- The original teaching text, figures, worked answers and exercises by Sebastián Norero Cárdenas are CC BY 4.0. Cite the work, author, exercise and version, link https://creativecommons.org/licenses/by/4.0/ and identify modifications. See LICENSES/CC-BY-4.0.txt. The setup and attribution sections of the field guide are adapted for this edition. Only synthetic teaching inputs are included.

## External components

The first setup retrieves a pinned CPython archive from Astral and 29 binary distributions directly from PyPI. Ubuntu manages the system libraries. This DEB contains no such interpreter, wheels or Qt libraries. See linux/components.csv, linux/wheels.json, linux/python.url and linux/python.sha256. System notices live under /usr/share/doc and Python licenses are retained in the runtime. Upstream archives can contain additional components subject to their own terms.

Qt, PySide6 and Shiboken6, copyright The Qt Company Ltd. and contributors, are dynamically loaded. This program uses Qt Core, GUI, Widgets, SVG and the self-test module Qt Test under the LGPLv3 option. See LICENSES/LGPL-3.0.txt and LICENSES/GPL-3.0-only.txt. Qt notices and source information are available at
https://doc.qt.io/qtforpython-6/licenses.html
https://download.qt.io/archive/qt/6.10/6.10.1/
https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.10.1

Other upstream components include GEOS in Shapely (LGPL 2.1), OpenBLAS and Fortran runtimes in numerical wheels, and third-party fonts and image libraries. See the respective installed notices, including LICENSE_GEOS. Source for GEOS is available at https://download.osgeo.org/geos/. Python is provided under PSF and included terms. Its license is in the interpreter tree.

## Library replacement

You may modify, replace, relink and debug compatible libraries including for the purpose of debugging modifications through reverse engineering. Use an absolute path to any compatible CPython 3.12 environment with the runtime dependencies, including replacement versions of Qt or PySide6.

    HDS_PYTHON=/absolute/path/to/venv/bin/python3.12 /usr/bin/hep-data-studio

That mode skips setup. Runtime checking during installation verifies the selected download only. No signature check restricts modified libraries on launch. Preserve third-party rights if you distribute components independently.
