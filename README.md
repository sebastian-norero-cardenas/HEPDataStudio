# HEP Data Studio 1.0.1 for Windows

Explore high-energy physics data, fit particle spectra and save an editable study. HEP Data Studio is free for personal, classroom, research, institutional and commercial use.

**[Download the Windows 11 x64 installer](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/download/v1.0.1-windows.1/HEP-Data-Studio-1.0.1-Windows-x64.msi)** · [SHA-256](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/download/v1.0.1-windows.1/SHA256SUMS-Windows.txt) · [License in English and Spanish](LICENSE) · [Third-party notices](NOTICES.md) · [Ubuntu installer](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.1)

## Install

Use Windows 11 x64 on an Intel or AMD processor with AVX2. Allow 1.6 GB of free space. This release targets x64. Windows on ARM is untested.

1. Save the **.msi** file and the checksum from the official release page. Use the MSI to install HDS. The automatic GitHub source downloads contain only the public distribution files.
2. Double-click the MSI and follow the wizard. Installation is for your Windows account. Open **HEP Data Studio** from the Start menu.
3. Choose **Download** to prepare the analysis environment. The first launch downloads about 224 MB of prebuilt Python, Qt and scientific libraries directly from Astral and PyPI. HDS verifies each archive before installing it. No separate installation of Python, Qt or a compiler is required. You can work offline after setup.

The installer does not have an Authenticode signature. Windows may display an unknown publisher notice. Follow your organization’s installation policy. Keep Windows security protections enabled. To compare the file with the release checksum, open PowerShell in the download folder and run

```powershell
$file = '.\HEP-Data-Studio-1.0.1-Windows-x64.msi'
$expected = ((Get-Content .\SHA256SUMS-Windows.txt -First 1) -split '\s+')[0]
if ((Get-FileHash $file -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch. Stop installation.' }
'Checksum matches'
```

A checksum verifies file consistency. It does not authenticate the publisher.

## First measurement

Press **Shift+F1 → Quick start → Lab book**, type **T041** and press Enter. Download **peak-fit.hds**, close Help, open the study with **Ctrl+O** and select **Run fit**. The 3,000 simulated dimuon events in 40 bins give a peak near 91.277 GeV and a full width near 2.572 GeV. You can also open **Welcome → All examples → Toy dimuon fit**.

The integrated R2 lab book retains the teaching edition 01 credit. It includes data for 68 exercises and 25 optional reference labs requiring separate inputs.

## Repair and remove

If a download fails, close HDS, confirm your connection and free space, and reopen the application. The local log is `%LOCALAPPDATA%\HEP Data Studio\startup.log`. If the program files are damaged, run the same MSI again and choose Repair.

Close HDS and choose **Settings → Apps → Installed apps → HEP Data Studio → Uninstall** to remove the application. Your documents, preferences, recovery copies and downloaded libraries remain in your account. To reclaim space after uninstalling, remove only the unused library folder under `%LOCALAPPDATA%\HEP Data Studio\Runtime`. Keep your Data and Settings folders.

## Status and licensing

The target desktop is Windows 11 x64. Automated validation was performed on Windows Server, including a graphical launch, scientific checks, repair, removal and reinstallation. A physical Windows 11 desktop has not been tested for this release.

The application source is private. The [license](LICENSE) permits free use and internal deployment. Please share the official download link. The [historical 1.0.0 edition](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.0), educational materials and third-party components retain their own terms.

Suggested citation · Sebastián Norero Cárdenas. *HEP Data Studio*, version 1.0.1, Windows x64, package 1 (2027). [Software release](https://github.com/sebastian-norero-cardenas/HEPDataStudio/releases/tag/v1.0.1-windows.1).
