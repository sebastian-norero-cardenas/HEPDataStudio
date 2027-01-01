# HEP Data Studio 1.0.0 for Ubuntu

Use the amd64 desktop package on a modern x86-64 CPU with AVX2. The tested Ubuntu versions are 22.04 and 24.04. APT resolves native libraries. Allow 1.3 GB free for the per-user environment, plus any packages required by Ubuntu. The installer uses a separate profile from a checkout of the source edition.

## Install

Download the DEB and SHA256SUMS from the same Linux distribution. In the download directory run

```bash
sha256sum --check SHA256SUMS
sudo apt install ./hep-data-studio_1.0.0-1_amd64.deb
```

Stop if verification fails. A digest checks the file against its reference. There is no detached publisher signature. You can also open the DEB in a desktop package installer that resolves APT dependencies.

Start **HEP Data Studio** from Applications as your regular user. Confirm the first-time setup. It downloads 241 MB of pinned binary archives from Astral and PyPI, checks SHA-256 before extracting or installing, and creates an environment for your account. No compilation or existing Python installation is required. After setup you can work offline. In a terminal use `/usr/bin/hep-data-studio` to distinguish it from a private installation with the same name.

The local lab book and manual are available immediately. Choose **Shift+F1 → Quick start → Lab book**, enter **T041** and press Enter. The code, selected exercise and download stay visible. Download **peak-fit.hds**, close Help, use **Ctrl+O** and run the fit. Expect 3,000 synthetic events, 40 bins and a peak near 91.277 GeV. The 25 optional reference labs require separate inputs.

## Check or retry setup

Run each command as your own account. The verification command covers files under /opt/hep-data-studio. The self-test uses the local runtime and checks the analysis environment.

```bash
/usr/bin/hep-data-studio --version
/usr/bin/hep-data-studio --verify
/usr/bin/hep-data-studio --setup
/usr/bin/hep-data-studio --self-test
/usr/bin/hep-data-studio --lab-book
/usr/bin/hep-data-studio --manual
```

If the network is unavailable, the launcher can use a local folder with the exact `py.tar.gz` identified in linux/python.sha256 and the 29 unmodified wheels listed in linux/wheels.json under `wheels/`. Use `/usr/bin/hep-data-studio --setup /absolute/path/to/folder`. Verification is the same in both modes. A failed download leaves the application installed and the environment uncommitted. Retry when connectivity returns.

## Updates and removal

APT can install a newer local package using the same command with the new filename. The profile uses hds-linux under your XDG configuration and data directories. The environment is versioned under `$XDG_DATA_HOME/hep-data-studio`, normally `~/.local/share/hep-data-studio`. See [third-party notices](../linux/NOTICES.md) for licenses and instructions for using a different Python or Qt installation.

To remove the system package use `sudo apt remove hep-data-studio`. Your studies, settings and per-user environments remain. To reclaim space, first close HDS and inspect that directory. Remove only the unused runtime folders you recognize. Avoid storing studies inside an installation or runtime directory.

## Rebuild the installer

From a clean checkout of this revision use Python 3.12 with dpkg-deb, curl and desktop-file-utils. The builder verifies its application and packaging inputs against linux/inventory.json. It downloads a fixed Inter release or accepts the identical Inter-4.1.zip as a second argument. Build from a new directory if a previous output still exists.

```sh
python3 -IB linux/build.py ../linux-dist
(cd ../linux-dist && sha256sum -c SHA256SUMS)
```

The original source release v1.0.0 and its assets are unchanged. The Debian package revision is 1.0.0-1.
