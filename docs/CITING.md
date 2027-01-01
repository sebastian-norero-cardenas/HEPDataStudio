# Citing HEP Data Studio

**Software author and scientific director** · Sebastián Norero Cárdenas

**Project** · HEP Data Studio, part of the HEP Software Suite

## Software citation

Use the version that produced your result. GitHub reads the author and version from [CITATION.cff](../CITATION.cff). The full surname is **Norero Cárdenas**. Preserve both parts when importing a reference into a bibliography manager.

> Norero Cárdenas, S. (n.d.). *HEP Data Studio* (Version 1.0.0) [Computer software]. GitHub. https://github.com/sebastian-norero-cardenas/HEPDataStudio

### BibLaTeX

```bibtex
@software{NoreroCardenas_HEPDataStudio_100,
  author  = {Norero Cárdenas, Sebastián},
  title   = {{HEP Data Studio}},
  version = {1.0.0},
  url     = {https://github.com/sebastian-norero-cardenas/HEPDataStudio},
  license = {GPL-3.0-only}
}
```

For a bibliography style that lacks a software entry, use `@misc` and include the version in the note. Use a release date or DOI only when verified for the version cited.

## What to record with a result

Record the exact Git commit or the source archive digest, platform and dependency versions. Give the input citation and selection, reconstruction formula and units. For fits, include the model, fit interval, bin edges, likelihood, weight convention and fixed parameters. Specify how you obtained uncertainties and which systematic effects you considered.

For example, a methods paragraph for the [synthetic dimuon exercise](EXAMPLES.md) could read

> We used HEP Data Studio 1.0.0 to fit 3,000 generated dimuon masses between 60 and 120 GeV. The binned Poisson likelihood used 40 equal bins, a Breit–Wigner signal and an exponential background. All five parameters were free. We repeated the fit with 60 bins on the same sample to assess sensitivity to binning.

Add the revision used for the calculation. The bundled examples demonstrate a procedure and provide no experimental measurement. Cite the original experiments, data releases, model papers and external methods used in your own analysis.

## Teaching materials

For the original manual or an exercise, credit the educational work separately. Include the exercise number and title when applicable.

> HEP Data Studio 1.0.0, *Field guide and exercises*. Scientific direction by Sebastián Norero Cárdenas. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Source](https://github.com/sebastian-norero-cardenas/HEPDataStudio).

Identify any changes you made. See [licensing scope](../LICENSING.md) for the distinction between software, educational material and data.
