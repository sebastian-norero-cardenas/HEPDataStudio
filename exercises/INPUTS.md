# Inputs and portable reconstructions

All public tables are synthetic. Open a fresh study per exercise.

### [tracks.csv](inputs/tracks.csv)

12 toy tracks, one per event. Momentum components in GeV with c = 1. Charge q in units of e, dimensionless relative isolation iso, region B or E for barrel or endcap, positive exposure weight w. Blank iso means missing.

### [trigger.csv](inputs/trigger.csv)

11 unordered event keys with a binary trigger decision and latency in ns. Designed for a one-to-one audit.

### [hits.csv](inputs/hits.csv)

Six hits from four tracks. The layer number distinguishes repeated event keys. Distances in mm.

### [pairs.csv](inputs/pairs.csv)

Eight massless two-track systems in the transverse plane. Momenta in GeV, charges in units of e, both longitudinal momenta zero.

### [weights.csv](inputs/weights.csv)

Eight toy simulation entries with signed contributions. pt in GeV. Weights in expected event units.

### [rates.csv](inputs/rates.csv)

Seven grid centres m in GeV. rate and alt are two predictions in fb per bin. stat is an absolute toy error. low and high are envelope endpoints in fb. left and right are bin edges in GeV.

### [shifted.csv](inputs/shifted.csv)

A second grid with m in GeV and alternative prediction alt in fb. Some masses have no matching prediction in rates.csv.

### [calibration.csv](inputs/calibration.csv)

Five beam energies and responses with absolute uncertainties. All columns in GeV. Use err on both sides.

### [portal.csv](inputs/portal.csv)

25 synthetic portal points with mass in GeV and dimensionless coupling g. R = (g/0.3)² × 200/mass. The prediction is 10R fb and is also supplied in pb. This is an algebraic example.

### [boundA.csv](inputs/boundA.csv)

Two knots defining a synthetic upper bound of 10 fb over 100–300 GeV. No experimental confidence level.

### [boundB.csv](inputs/boundB.csv)

Three toy upper limits in fb covering masses from 150 to 250 GeV. Linear interpolation, no extrapolation.

### [cap.json](inputs/cap.json)

The same three nodes as bound B in a local HEPData-compatible table. This file is synthetic and has no experimental DOI.

### [toy-decays.csv](inputs/toy-decays.csv)

HDS tutorial. 1,000 exponential decay times in microseconds. Generator mean 2.2 μs.

### [toy-pion.csv](inputs/toy-pion.csv)

HDS tutorial. 121 on-shell energies in MeV. Grid momenta in MeV/c and assigned mass 139.57 MeV/c².

### [toy-dimuons.csv](inputs/toy-dimuons.csv)

HDS tutorial. 3,000 generated masses in GeV, including 2,400 signal and 600 continuum entries in the fit window. No detector response.

### [tracks-pt.hds](starters/tracks-pt.hds)

Tracks with pt = hypot(px,py). No selection. Use for independent histogram and distribution exercises.

### [selection.hds](starters/selection.hds)

Two named muon regions on tracks with a transverse momentum column. Both use iso < 0.15. The thresholds are 20 and 30 GeV.

### [dimuon-pairs.hds](starters/dimuon-pairs.hds)

Pair table with pt1, pt2, mll and qq defined. Rebuild these in T016 if a newer version cannot load this study.

### [peak-fit.hds](starters/peak-fit.hds)

Unweighted m_mumu [GeV] fit, 40 equal bins from 60 to 120 GeV. Breit–Wigner + exponential, Poisson objective, local 68.27% intervals. Equivalent to Toy dimuon fit.

### [profile.hds](starters/profile.hds)

Same study as peak-fit with μ and Γ scan axes, grid 15 × 15 and span 4. No toys or auxiliary constraint initially.

### [decay-fit.hds](starters/decay-fit.hds)

Unweighted exponential fit to toy-decays, 48 equal bins from 0 to 24 μs. Poisson objective.

### [rate-band.hds](starters/rate-band.hds)

Relationships study of rate versus m with absolute low/high envelope bounds.

### [one-limit.hds](starters/one-limit.hds)

Portal grid with bound A configured and a sensitivity plan. Density variation zero, prediction 10%, limit 5%.

### [two-limits.hds](starters/two-limits.hds)

Portal grid and inclusive upper bounds A and B, with A AND B as the starting rule. Coordinates mass and g.

### [frontier.hds](starters/frontier.hds)

Portal grid, no constraints attached. Response threshold 1, linear axes mass and g. Boundary strategy with budget four.

### [plot-40.hds](starters/plot-40.hds)

Editable single Plot Studio density figure of toy dimuons, 40 bins from 60 to 120 GeV. Ready for Composer.

### [plot-60.hds](starters/plot-60.hds)

Same events and density convention with 60 bins. Ready for Composer.
