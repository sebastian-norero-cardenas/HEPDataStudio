# SPDX-License-Identifier: GPL-3.0-only
"""Run from any directory using python3 -IB tests/check.py."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))


def check(test, label):
    if not test:
        raise AssertionError(label)
    print("PASS", label, flush=True)


def callback_failure(kind, error, frame):
    # Qt slots do not pass exceptions back to the caller.
    sys.__excepthook__(kind, error, frame)
    os._exit(3)


def exercise(folder, args):
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "MPLCONFIGDIR", "XDG_CACHE_HOME"):
        os.environ[key] = str(folder / key.lower())
    os.environ["HDS_RECOVERY_HOME"] = str(folder / "recovery")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
    Path.home().mkdir()
    from run import create
    app, w = create(args.reference_dir)
    sys.excepthook = callback_failure
    from hds import project, quantities, recovery, reference, spectrum, statistics, study_io, tutorial
    from hds.figure_size import output_figure
    from hds.data import Cut
    from hds.tool_search import Finder
    from hds.support import Support
    import numpy as np
    w.resize(1500, 930)
    w.show()
    app.processEvents()
    check(w.in_welcome() and app.applicationVersion() == "1.0.0", "Qt startup and version")
    check(w.tabs.button(21).isEnabled() == bool(args.reference_dir), "Suite availability")
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
        check(w.grab().save(str(args.screens / "welcome.png")), "Welcome captured")
    for name, raw in zip(tutorial.FILES, tutorial.generate(), strict=True):
        check((tutorial.ROOT / name).read_bytes() == raw.encode("ascii"), "Regenerate " + name)
    for index, tile in enumerate(w.welcome.examples):
        tile.click()
        app.processEvents()
        check((w.main.currentIndex(), len(w.s.ids)) == ((3, 3000), (0, 121), (3, 1000))[index],
              "Welcome opens " + tutorial.FILES[index])
        if index == 1:
            x, y = (w.s.src.numeric[k].to_numpy() for k in (w.s.x, w.s.y))
            check(np.allclose(y*y - x*x, 139.57**2, atol=0.0001, rtol=0), "Mass shell")
        w.show_welcome()
        app.processEvents()
    next(a for a in w.samples.menu().actions() if a.text() == "Toy dimuon fit").trigger()
    app.processEvents()
    check(w.main.currentIndex() == 11 and len(w.s.ids) == 3000, "Statistics opens")
    s = w.s
    d = spectrum.measure(s)
    check(len(d.counts) == 40 and d.counts.sum() == 3000, "All events in the fit histogram")
    check(np.isclose(np.dot(d.density, np.diff(d.spec.edges)), 1), "Density integrates to one")
    r = statistics.fit(s, s.fit)
    check(r.dof == 35 and np.allclose([*r.parameters[1:3], r.score],
          [91.27673851, 2.57243226, 33.81319333], atol=0.0002, rtol=0), "Poisson fit regression")
    from dataclasses import replace
    finer = statistics.fit(s, replace(s.fit, edges=spectrum.uniform(60, 120, 60)))
    check(not r.alerts and any("Low expected" in alert for alert in finer.alerts)
          and abs(finer.score - 55.85732732) < 0.001, "60 bins and low-count warning")
    estimate = quantities.evaluate(quantities.width_recipe("lifetime", tutorial.MASS, "GeV"), r, s)
    g = r.parameters[2]
    check(abs(estimate.value * g / quantities.HBAR - 1) < 1e-9 and
          abs(estimate.error / estimate.value - np.sqrt(r.covariance[2,2]) / g) < 1e-9,
          "Lifetime and propagated uncertainty")
    if args.screens:
        check(w.grab().save(str(args.screens / "fit.png")), "Synthetic fit captured")
    for width in (1500, 960):
        w.resize(width, 930)
        app.processEvents()
        fig, dpi = output_figure(w.stats.canvas.figure, "pdf")
        target = BytesIO()
        fig.savefig(target, format="pdf", dpi=dpi)
        check(len(fig.axes) >= 2 and tuple(fig.get_size_inches()) == (8, 5)
              and target.getvalue().startswith(b"%PDF-") and len(target.getvalue()) > 5000,
              f"PDF with residuals at width {width}")
    local = folder / "test.hds"
    study_io.save(s, local)
    (reopened,), board = project.read_project(local)
    check(board is None and reopened.src.original == s.src.original and reopened.fit == s.fit,
          "Portable project round trip")
    copy = recovery.create(w)
    old = hashlib.sha256(copy.read_bytes()).digest()
    recovery.restore(w, copy)
    app.processEvents()
    check(w.s.project_path is None and w.s is not s and w.s.fit == s.fit
          and old == hashlib.sha256(copy.read_bytes()).digest(), "Independent recovery copy")
    t = tutorial.study(0)
    t.cuts = [Cut(tutorial.MASS, ">", "90")]
    t.refresh()
    check(0 < len(t.ids) < 3000 and spectrum.measure(t).counts.sum() == len(t.ids),
          "Filtered table and histogram agree")
    from PySide6.QtTest import QTest
    user_table = folder / "custom table.csv"
    user_table.write_bytes(b"u,v\n1,2\n3,4\n5,6\n")
    w.show_welcome()
    w.welcome.plan(1)
    w.open_arguments([str(user_table)])
    for _ in range(300):
        QTest.qWait(20)
        if w.loading is None and not w.queue:
            break
    check(w.s.src.original == user_table.read_bytes() and len(w.s.ids) == 3
          and w.main.currentIndex() == 1, "Open a user CSV through the window")
    w.open_arguments([str(local)])
    app.processEvents()
    check(w.s.fit == s.fit and len(w.s.ids) == 3000, "Open a saved fit through the window")
    if args.reference_dir:
        w.open_arguments([str(reference.root() / "HDS-EX11-detector.hds")])
        app.processEvents()
        check(w.s.project_path is None and Path(w.directory) == Path.home()
              and len(w.s.ids) == 20000, "Keep reference projects separate from user files")
        w.prepare_suite()
        for mode in (0, 1):
            w.page(21)
            w.suite.switch(mode)
            app.processEvents()
            check(w.suite.library[mode][0].reference, f"Suite {mode} reference")
        check(len(w.suite.tools) == 23, "Specialized tools registered")
        for name, score, dof in [
            ("HDS-EX10-60bins.hds", 55.240183, 55),
            ("HDS-EX10-30bins.hds", 27.469314, 25),
            ("HDS-EX11-detector.hds", 228.435335, 55),
        ]:
            (study,), _ = project.read_project(reference.root() / name)
            fit = statistics.fit(study, study.fit)
            check(abs(fit.score - score) < 0.001 and fit.dof == dof, name + " deviance")
        voigt = statistics.fit(study, replace(study.fit, model=statistics.VOIGT_E))
        check(voigt.dof == 54 and abs(voigt.score - 64.60) < 0.01, "Detector resolution and Voigt fit")
    else:
        try:
            reference.prepare(folder)
        except (FileNotFoundError, ValueError):
            check(not reference.enabled(), "Incomplete reference input rejected")
        else:
            raise AssertionError("Incomplete inputs accepted")
    finder = Finder(w, w.nav, w.suite.tools if args.reference_dir else (), examples=True)
    check(len(finder.examples) == (85 if args.reference_dir else 4), "Example discovery")
    finder.deleteLater()
    dialog = Support(w)
    for i in range(5):
        dialog.open_tab(i)
        for j in range(dialog.pick.count()):
            dialog.pick.setCurrentIndex(j)
        check(dialog.page.toPlainText().strip(), dialog.section)
    dialog.deleteLater()
    w.hide()
    app.processEvents()


if __name__ == "__main__":
    flags = argparse.ArgumentParser()
    flags.add_argument("--reference-dir", type=Path)
    flags.add_argument("--screens", type=Path, help="Write two local tutorial screenshots")
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), flags.parse_args())
