# HEP Data Studio

**An interactive desktop application for high-energy physics analysis and teaching.**

Start with an event table, reconstruct an observable and follow a selection through to a statistical fit. Inspect the rows behind a histogram bin, compare residuals and save a study that you can reopen.

**Version 1.0.1** · Ubuntu 22.04 and 24.04 · x86-64 with AVX2

**[Download the Linux installer (.deb, 11.58 MB)](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/download/v1.0.1/hep-data-studio_1.0.1-1_amd64.deb)** · [SHA256SUMS](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/download/v1.0.1/SHA256SUMS) · [Installation and removal](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.1/README.md) · [Release notes](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.1)

HEP Data Studio 1.0.1 is free to use for everyone, including educational, scientific and commercial users. Its application source is private. See the [English and Spanish license](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.1/LICENSE) and [component notices](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.1/NOTICES.md). Share the official download link.

Download the DEB and SHA256SUMS to the same empty folder. Open a terminal there and run

```bash
sha256sum --check --strict SHA256SUMS && sudo apt install ./hep-data-studio_1.0.1-1_amd64.deb
```

You can also open the DEB in Ubuntu’s graphical package installer. Start **HEP Data Studio** from Applications. The first launch downloads 241 MB of verified dependencies per account. Allow 1.5 GB of free space plus any Ubuntu packages. You can then work offline. No compilation or separate Python installation is required.

**Looking for the historical edition?** This repository's main branch preserves the [1.0.0 source edition](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.0) under GPL-3.0-only and its [original Linux installer](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.0-linux.1). The automatic source archives on the 1.0.1 release page contain only the public distribution files.

[First analysis](#first-analysis) · [93 exercises](exercises/README.md) · [Field guide](docs/Manual.html) · [Historical source setup](#run-locally) · [Citation](#cite-hep-data-studio)

![HEP Data Studio fits a synthetic dimuon peak. The lower panel shows signed deviance residuals.](docs/fit.png)

*The fit uses 3,000 simulated dimuon events. The peak and background have known input distributions, so you can study how binning affects the result.*

## Run locally

To run the historical **1.0.0** from source, use a graphical Linux session with CPython 3.12, venv and [Qt system libraries](docs/ENVIRONMENT.md#ubuntu-2404-desktop-libraries). Extract the source archive or clone this repository. From its root directory run

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -IB app/run.py
```

The first installation downloads the pinned wheels. Later launches need only the last command. The application runs locally and keeps preferences and recovery copies in a separate profile. Save your studies outside the source folder.

## First analysis

**How much does a fitted peak move when you change the bin width?**

1. Choose **Welcome → All examples → Toy dimuon fit**. The input spans 60 to 120 GeV.
2. In **Statistics**, keep the Breit–Wigner signal, exponential background and Poisson likelihood. Click **Run fit**.
3. Read the centre, full width and signed deviance residuals. Change **Bins** from 40 to 60 and repeat the fit.

| Bins | Bin width | Fitted centre | Fitted full width | Deviance / ndf |
| ---: | ---: | ---: | ---: | ---: |
| 40 | 1.5 GeV | 91.2767 GeV | 2.5724 GeV | 33.813 / 35 |
| 60 | 1 GeV | 91.2516 GeV | 2.5669 GeV | 55.857 / 55 |

The fitted centre shifts by about 25 MeV. Both fits use the same events and their estimates are correlated. Some expected counts are small at 60 bins. Treat the displayed asymptotic p-value as approximate. The [example guide](docs/EXAMPLES.md) describes the simulation and its limits.

Choose **Save figure** to export the plot. Use **Ctrl+S** to save the study and **Ctrl+O** to reopen it.

## Particle physics lab book

[Browse the 93 exercises](exercises/README.md) · [Find a tool](exercises/COVERAGE.md) · [Download the interactive HTML](https://github.com/sebastian-norero-cardenas/HEPDataStudio/raw/refs/heads/main/exercises/HDS-Tool-Lab-01.html) · [Download the full ZIP](https://github.com/sebastian-norero-cardenas/HEPDataStudio/raw/refs/heads/main/exercises/HDS-Tool-Lab-01.zip)

In the installed app, press **Shift+F1 → Quick start → Lab book**. Type an exercise code and press **Enter**.

Start with [T011](exercises/lessons/02.md#t011) to reconstruct transverse momentum, or use [T041–T043](exercises/lessons/05.md#t041) to reproduce the fit above and study its binning dependence. Each exercise includes a question, a procedure, a hint and a worked answer or interpretation check.

**T001–T068** include the synthetic inputs needed for the public edition. **T069–T093** require the separate [reference collection](docs/ENVIRONMENT.md#optional-reference-inputs). You can also save the standalone HTML and open it locally in a browser alongside HDS.

## Explore your own data

| Question | Workspace |
| --- | --- |
| Which rows and fields did I import? | **Data Studio** and **Columns** |
| How do I construct a new observable or test a selection? | **Observables** and **Regions** |
| How do samples differ in shape, count or correlation? | **Histogram**, **Distributions** and **Scatter** |
| Does the model describe the data? | **Statistics** for fits, residuals, correlations and derived quantities |
| How do I prepare figures for a paper or class? | **Plot Studio** and **Composer** |

A portable study may contain the original input rows. Review its contents before sharing it.

![The Welcome workspace links to the dimuon, pion and decay examples.](docs/welcome.png)

## Teaching and reproducibility

- Try the three [self-contained examples](docs/EXAMPLES.md) with simulated or calculated inputs. They require no external data.
- Press **Shift+F1** or open the downloaded [offline field guide](docs/Manual.html) in a browser. It contains 23 guide sections and 11 worked exercises. Reproducing the numbered exercises requires their separate reference datasets. The three tutorial tables have different values.
- [Reference mode](docs/ENVIRONMENT.md#optional-reference-inputs) enables the original studies when you have compatible local inputs. The source archive excludes these data, the standalone installer and the Python runtime.
- Check 1.0.1 with `/usr/bin/hep-data-studio --self-test`. For the 1.0.0 source edition, run `.venv/bin/python -IB tests/check.py`. See the historical [verification scope](docs/VALIDATION.md), [distribution guide](docs/DISTRIBUTION.md), [release notes](CHANGELOG.md) and [contributing guidelines](CONTRIBUTING.md).

## Cite HEP Data Studio

**Native Linux application** · Norero Cárdenas, S. (2027). *HEP Data Studio* (Version 1.0.1, package 1.0.1-1) [Computer software]. [GitHub release](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.1) · [Citation file](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.1/CITATION.cff)

**Historical source edition** · Norero Cárdenas, S. *HEP Data Studio* (Version 1.0.0) [Computer software]. [GitHub repository](https://github.com/sebastian-norero-cardenas/HEPDataStudio).

Software author and scientific director · **Sebastián Norero Cárdenas**

Part of the HEP Software Suite.

For the historical source edition, use **Cite this repository** on GitHub or see the [citation guide](docs/CITING.md) and [CITATION.cff](CITATION.cff). Record the revision, input provenance and analysis settings alongside your result.

Native 1.0.1 application · [Free-use license](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.1/LICENSE)

Historical 1.0.0 code · [GPL-3.0-only](LICENSE)

Original manual and exercises · [CC BY 4.0](LICENSES/CC-BY-4.0.txt)

[Historical source licensing and attribution](LICENSING.md)
