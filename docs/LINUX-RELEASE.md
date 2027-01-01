### Install HEP Data Studio on Ubuntu

Download **hep-data-studio_1.0.0-1_amd64.deb** and **SHA256SUMS** into the same folder. From that folder run

```bash
sha256sum -c SHA256SUMS
sudo apt install ./hep-data-studio_1.0.0-1_amd64.deb
```

Stop if verification fails. There is no detached publisher signature. Open **HEP Data Studio** from the Applications menu as your regular user. The first launch downloads 241 MB of prebuilt, hash-checked dependencies from Astral and PyPI. Allow 1.3 GB free plus any native Ubuntu dependencies. Later launches work offline. No source checkout or compilation is required.

For Ubuntu 22.04 and 24.04 on modern x86-64 hardware with AVX2. Linux package revision 1.0.0-1 retains HDS 1.0.0 and its project format. **Shift+F1 → Quick start → Lab book** opens 68 exercises with synthetic inputs and 25 optional exercises requiring separate data. Type T041 and press Enter to start a dimuon fit.

[Installation and removal](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.0-linux.1/docs/LINUX.md) · [Licenses and components](https://github.com/sebastian-norero-cardenas/HEPDataStudio/blob/v1.0.0-linux.1/linux/NOTICES.md) · [Original source release](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.0)
