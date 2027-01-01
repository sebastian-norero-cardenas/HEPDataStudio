# Particle physics lab book

**HEP Data Studio 1.0.0 · Teaching edition 01 · Integrated R2 · 93 exercises**

Reconstruct transverse momentum from detector tracks, fit a dimuon resonance or test whether a simulated model survives a cross-section limit. Pick a question below or [look up a tool](COVERAGE.md). Each exercise comes with a hint and a separate answer you can reveal after trying it.

[Download the interactive HTML](https://github.com/sebastian-norero-cardenas/HEPDataStudio/raw/refs/heads/main/exercises/HDS-Tool-Lab-01.html) · [Download the full ZIP](https://github.com/sebastian-norero-cardenas/HEPDataStudio/raw/refs/heads/main/exercises/HDS-Tool-Lab-01.zip) · [SHA-256 checksums](SHA256SUMS)

In the Linux package, choose **Shift+F1 → Quick start → Lab book**. Type **T041** or **41** and press Enter. The search, the selected exercise and its download remain visible. Use **Reset** to restore the list. In reading mode use the index or Ctrl+F.

## Get started

1. [Set up HEP Data Studio](../README.md#run-locally). The workbook is a companion to the desktop application.
2. Open a chapter on GitHub, or save the HTML and open it locally in a browser. If your browser displays the source, use **Save link as** on the HTML link and keep the .html extension. The HTML includes all 27 public inputs, search, printable exercises and local progress. Export your notes before switching browsers.
3. Open the input for your chosen exercise in HDS. For a file viewed on GitHub, choose **Download raw file**. You can also extract all inputs and editable projects from the ZIP.
4. Record the input, selection, settings, result with units and one limitation. Expand **Hint** or **Check your work** as needed. In HDS 1.0.0 use **Ctrl+K** to find a tool by name and **F1** to open its guide.

| If you want to… | Try these exercises |
| --- | --- |
| Follow muon candidates through a trigger | [T005 · Isolation](lessons/01.md#t005), [T011 · Transverse momentum](lessons/02.md#t011), [T019 · Histogram edges](lessons/02.md#t019) |
| Fit a peak and infer a lifetime | [T041 · Dimuon peak](lessons/05.md#t041), [T043 · Binning](lessons/05.md#t043), [T047 · Lifetime](lessons/05.md#t047) |
| Test a portal model | [T053 · Scan](lessons/06.md#t053), [T055 · Upper bound](lessons/06.md#t055), [T061 · Adaptive sampling](lessons/06.md#t061) |

## Core exercises

All 68 exercises below include their own starting inputs. The tables are synthetic. The HEPData example illustrates a file format and carries no experimental result.

[01 · Reading a detector table](lessons/01.md) · T001–T010<br>
Find the event, check its provenance and make a defensible selection.

[02 · From tracks to dimuons](lessons/02.md) · T011–T020<br>
Build observables from measured components and check their physical domains.

[03 · Shapes, yields and tails](lessons/03.md) · T021–T030<br>
Choose a normalisation and explain exactly what an integral means.

[04 · Build a figure that survives review](lessons/04.md) · T031–T040<br>
Compare models, display uncertainties and prepare editable figures.

[05 · Fit a peak and test a claim](lessons/05.md) · T041–T052<br>
Estimate parameters, diagnose misspecification and distinguish different kinds of interval.

[06 · Map a toy portal model](lessons/06.md) · T053–T064<br>
Audit boundaries, incomplete coverage and the next simulation points.

[07 · Hand the analysis to someone else](lessons/07.md) · T065–T068<br>
Preserve settings, selected rows and the meaning of a result.

## Optional reference exercises

These 25 labs require the [separate 74-file reference collection](../docs/ENVIRONMENT.md#optional-reference-inputs). Without it, Suite studies is disabled. The first two labs use HCS and HDMS respectively. The remaining 23 use HCS. Keep blinded regions closed. The questions were checked against the tool descriptions and code. The reference exercises have not been run with those separate inputs for this edition.

[08 · Reference studies and weighted events](lessons/08.md) · T069–T076<br>
Optional lab. Requires the verified reference collection. Use HCS for the specialist tools.

[09 · Sensitivity and limits](lessons/09.md) · T077–T083<br>
Optional HCS lab. Keep data access and blinding unchanged.

[10 · Resonances and detector response](lessons/10.md) · T084–T093<br>
Optional HCS lab. Separate what the detector measures from what a model predicts.

## Data and reproducibility

[Input dictionary](INPUTS.md) · [Tool index](COVERAGE.md) · [Exercise catalog](catalog.csv) · [Input tables](inputs/) · [Starter projects](starters/)

The ZIP includes editable sources, licenses, validation scripts and a check record. See VALIDATION.md inside the extracted package. The ten studies and two figures were opened in HDS 1.0.0. The numerical replay passed 60 checks. The checks cover selected results and file handling. They do not evaluate every learner action.

**Scientific direction by Sebastián Norero Cárdenas** · [Teaching content under CC BY 4.0](../LICENSES/CC-BY-4.0.txt) · [Code under GPL-3.0-only](../LICENSE) · [Attribution](../LICENSING.md)
