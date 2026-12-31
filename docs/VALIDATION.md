# Verification

Run `python -IB tests/check.py` in the environment described in the README. The test creates an isolated profile and uses Qt offscreen. It checks the examples, invariant mass relation, bin counts and densities, statistical fit, low-count warning, lifetime uncertainty, cut selection, PDF output at two window widths, project reopening, recovery, a user CSV, example discovery and help panels.

[Optional reference mode](ENVIRONMENT.md#optional-reference-inputs) additionally loads both Suite reference studies, checks tool registration, and reproduces the exercise 10 and 11 fits. An intentionally incomplete detector model in exercise 11 gives a large deviance. Adding a Gaussian resolution term through the Voigt profile improves the description. The stored results illustrate a model comparison on simulated data.

| Reference | Events | Model | Deviance / ndf |
| --- | ---: | --- | ---: |
| Exercise 10, 60 bins | 5,000 | Breit–Wigner + exponential | 55.2402 / 55 |
| Exercise 10, 30 bins | 5,000 | Breit–Wigner + exponential | 27.4693 / 25 |
| Exercise 11, 60 bins | 20,000 | Breit–Wigner + exponential | 228.4353 / 55 |
| Exercise 11, 60 bins | 20,000 | Voigt + exponential | 64.60 / 54 |

The checks are regression tests for these inputs. They do not establish calibration or coverage for an arbitrary analysis. Validate the physical model, units, detector response, binning, treatment of background and numerical tolerances for your use.

On Linux, the GitHub workflow also opens the desktop on a virtual X11 display with Qt xcb and loads 3,000 synthetic dimuon events from Welcome. This complements the offscreen tests.

The HTML manual can be rebuilt with `python -IB tools/manual.py`. The optional `--screens OUTPUT_DIRECTORY` flag on the test runner generates two demonstration images from toy data. Keep private work out of that folder.
