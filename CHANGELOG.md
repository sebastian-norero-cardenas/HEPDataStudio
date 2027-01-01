# Release notes

## HEP Data Studio 1.0.0 · Source edition

HEP Data Studio brings event tables, observable reconstruction, plots and statistical fits into one desktop application for high-energy physics research and teaching.

### Try the analysis

Open **Welcome → All examples → Toy dimuon fit**. Fit the 3,000 simulated masses using 40 bins, then repeat with 60 bins. Compare the fitted centre, full width and residuals. The same sample underlies both fits.

### Included in 1.0.0

- Import delimited tables, inspect fields, define observables and apply reversible selections.
- Trace histogram bins back to individual rows and compare samples using counts, normalized distributions and correlations.
- Fit spectra, inspect residuals and parameter correlations, and propagate uncertainties to derived quantities.
- Save editable studies and recovery copies. Export figures at fixed dimensions.
- Explore three self-contained examples covering dimuon mass, pion energy and decay times.
- Read the offline field guide with 23 sections and 11 worked exercises. The numbered exercises and Suite studies require separate reference inputs.

### Installation and scope

Use Linux x86-64 with CPython 3.12 and the Qt system libraries. Extract the source ZIP and follow the instructions in `README.md`. The first installation downloads the pinned dependencies. See `docs/ENVIRONMENT.md` for Ubuntu 24.04 setup and `docs/VALIDATION.md` for test coverage.

The source distribution excludes the standalone installer, bundled runtime and external reference collections. The example results come from synthetic data. Validate the model and detector treatment for your analysis.

### Credit

Software author and scientific director · **Sebastián Norero Cárdenas**. Cite *HEP Data Studio* version 1.0.0 and record the revision used. Original code is licensed under GPL-3.0-only. Original manual and exercises are licensed under CC BY 4.0. See `LICENSING.md` for scope.
