# HEP Data Studio

Explore event tables, reconstruct observables and fit particle spectra in a desktop application. Follow a selection from its source rows to a plot, inspect the residuals and save an editable study.

**1.0.0 · Source edition**　 |　 Linux x86-64　 |　 Python 3.12　 |　 Qt 6

![A fit to 3,000 synthetic dimuon events with residuals, parameter estimates and correlations](docs/fit.png)

## Run locally

Use a graphical Linux session with CPython 3.12, venv and the [system libraries for Qt](docs/ENVIRONMENT.md#ubuntu-2404-desktop-libraries). Start in the repository root. The first installation downloads wheels.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -IB app/run.py
```

The source edition runs directly from this folder. It keeps a separate preferences and recovery profile. Keep your work outside the source tree. See [environment and dependencies](docs/ENVIRONMENT.md).

## Fit a peak in two minutes

1. Open **Welcome → All examples → Toy dimuon fit**. The input contains 3,000 generated masses between 60 and 120 GeV.
2. In **Statistics**, inspect the Breit–Wigner peak, exponential background and signed deviance residuals. Select **Run fit**. The 40-bin fit gives a centre near 91.28 GeV and a width near 2.57 GeV.
3. Try 60 bins. Look at the warning about small expected counts and the approximate p-value. The events are unchanged.
4. Choose **Save figure** for a PDF. Use **Ctrl+S** to keep a study with data and settings. Open it again with **Ctrl+O**.

The toy numbers illustrate the workflow. They are simulated and have no experimental significance. The [walkthrough](docs/EXAMPLES.md) gives input formulas and regression values.

## Work with your own data

- **Data Studio** opens delimited tables. Inspect types and missing data before applying cuts.
- **Observables** and **Regions** build derived columns and selections. Compare populations by a category in **Distributions**.
- **Statistics** fits models, displays residuals and correlations, and propagates uncertainties to derived quantities.
- **Plot Studio** and **Composer** prepare individual plots and multi-panel figures.
- **Shift+F1** opens the field guide, exercises, recovery tools and version information.

![Welcome and the three generated examples in the source edition](docs/welcome.png)

## Examples, guide and scope

The three [generated tables](app/tutorial/) and four example actions work in the source tree. The [offline manual](docs/Manual.html) contains 23 guide sections and 11 worked exercises. Open the downloaded HTML in a browser. Exercise answers refer to a separate set of reference data.

The optional **Suite studies** workspace and original practice files require a compatible local reference collection. See [reference mode](docs/ENVIRONMENT.md#optional-reference-inputs). This distribution contains no detector input archives, historical projects, installer or bundled Python runtime.

An HDS project may embed complete inputs and analysis settings. Inspect the contents before sharing a project, archive or screenshot.

## Verify and cite

```bash
.venv/bin/python -IB tests/check.py
```

Read [verification notes](docs/VALIDATION.md), [release notes](CHANGELOG.md), [contribution guidelines](CONTRIBUTING.md) and [citation metadata](CITATION.cff).

Scientific direction by **Sebastián Norero Cárdenas**. Original software under [GPL-3.0-only](LICENSE). Original manual and exercises under [CC BY 4.0](LICENSES/CC-BY-4.0.txt). See [scope and attribution](LICENSING.md).
