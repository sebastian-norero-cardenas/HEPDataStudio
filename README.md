# HEP Data Studio 1.0.1 for Linux

Explore particle physics data, fit distributions and save an editable study. The desktop application is free for everyone, including students, teachers, researchers and commercial users.

**[Download the Ubuntu installer](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/download/v1.0.1/hep-data-studio_1.0.1-1_amd64.deb)** · [SHA256SUMS](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/download/v1.0.1/SHA256SUMS) · [Release](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.1) · [License in English and Spanish](LICENSE) · [Component notices](NOTICES.md)

## Install or upgrade

Use Ubuntu Desktop 22.04 or 24.04 on an x86-64 processor with AVX2. Allow 1.5 GB of free space per account plus any Ubuntu dependencies. Save any open studies and close HDS. Download the DEB and SHA256SUMS into the same empty folder. Open a terminal in that folder and run

```bash
sha256sum --check --strict SHA256SUMS && sudo apt install ./hep-data-studio_1.0.1-1_amd64.deb
```

You can also open the DEB with Ubuntu’s graphical package installer. Choose **HEP Data Studio** from Applications and approve the first setup as your regular user. HDS downloads 241 MB of verified, prebuilt dependencies from Astral and PyPI. Later launches work offline. You do not need a compiler or an existing Python installation.

The package upgrades the 1.0.0-1 desktop package in place and reuses its Linux preferences. The first launch creates a separate runtime for this edition. The source edition has its own profile.

## Try a dimuon fit

1. Open **Shift+F1 → Quick start → Lab book**. Enter **T041** and press Enter. The lab book is teaching edition 01, Integrated R2. Its version credit refers to the original teaching material.
2. Download **peak-fit.hds**, close Help and open the file with **Ctrl+O**. You can also open **Welcome → All examples → Toy dimuon fit**.
3. Choose **Run fit** in Statistics. With 3,000 synthetic events and 40 bins over 60–120 GeV, the fitted centre is about 91.277 GeV and the full width is about 2.572 GeV.

The reader includes inputs for 68 exercises. Another 25 reference labs need separate data.

## Verify or remove

The SHA-256 digest verifies file consistency against the published checksum. No separate publisher signature is provided. Run the following commands as your regular user to inspect the installed application, retry setup or test the runtime.

```bash
/usr/bin/hep-data-studio --version
/usr/bin/hep-data-studio --verify
/usr/bin/hep-data-studio --setup
/usr/bin/hep-data-studio --self-test
```

To remove the system package, run `sudo apt remove hep-data-studio`. Your studies, preferences and per-user runtimes remain. Runtime folders usually live under `~/.local/share/hep-data-studio/`.

## Distribution and attribution

The native application is proprietary and free to use. Share the official download link. The [license](LICENSE) permits internal deployment. Your data and results remain yours. The launcher, setup scripts, reader, teaching materials and third-party components have [separate terms](NOTICES.md).

The automatically generated GitHub source archives contain the public distribution files. The application source for 1.0.1 is private. The [1.0.0 source release](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.0) and [1.0.0 Linux package](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.0-linux.1) remain available under their original terms.

Suggested citation · Sebastián Norero Cárdenas. *HEP Data Studio*, version 1.0.1, Linux amd64, package 1.0.1-1 (2027). [Software release](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.1).
