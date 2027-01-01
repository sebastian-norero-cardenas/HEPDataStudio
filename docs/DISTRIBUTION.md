# Distribution and verification

## Files for version 1.0.0

| File | Purpose |
| --- | --- |
| `HEPDataStudio-1.0.0-source.zip` | Tracked sources, documentation, examples and tests under one directory |
| `HEPDataStudio-1.0.0-manual.html` | Copy of the offline guide in the same revision |
| `SHA256SUMS` | SHA-256 digests of the two files above |

The versioned source ZIP includes its Git commit in the archive comment. GitHub can generate other archives with a different layout. Use the named assets for the checks below.

### Check a download

Place all three files in an empty directory and run

```bash
sha256sum -c SHA256SUMS
```

Both lines should end in `OK`. If either comparison fails, stop and check the download against the release record. A checksum identifies file contents. Authentication also requires a trusted source for the checksum or a verified signature.

### Rebuild from an exact checkout

Start with a clean checkout of the chosen revision and the environment from the [installation instructions](../README.md#run-locally). Use an unused output directory outside the repository.

```bash
git rev-parse HEAD
.venv/bin/python -IB tests/tree.py
.venv/bin/python -IB tests/check.py
.venv/bin/python -IB tools/manual.py
git diff --exit-code -- docs/Manual.html
.venv/bin/python -IB tools/package_source.py ../hds-dist
(cd ../hds-dist && sha256sum -c SHA256SUMS)
```

Packaging reads tracked files from the commit. It uses sorted paths, a fixed ZIP timestamp, regular file permissions and uncompressed entries. The release workflow compares two builds, checks the extracted tree and tests the extracted application.

## Maintainer procedure

1. Check the author, version, changelog, release target and licenses. Review the list of inputs. The source archive contains only the generated teaching tables and the reference inventory.
2. Review the successful Linux run for the exact commit. The private staging job creates an unpublished draft only after the source checks pass. The draft must point at the reviewed commit. Publishing and creating a signed tag are separate maintainer actions.
3. Before public distribution, the maintainer verifies the release identity and signing key through an independent channel. Keep the private key outside the repository and CI. Use an annotated, signed tag named `v1.0.0` on the approved commit. Check that the tag is unused before creating it. Verify the signature with `git tag -v v1.0.0` and compare `git rev-parse 'v1.0.0^{commit}'` to the approved revision. Never move an existing release tag.
4. For detached OpenPGP signatures, sign the reviewed checksum file locally. Supply the detached file as `SHA256SUMS.asc` and publish the verified key fingerprint separately. Recipients with the trusted public key can check `gpg --verify SHA256SUMS.asc SHA256SUMS` before checking file hashes. A draft that lacks this file carries no detached signature.
5. Confirm the publication decision, verify the release assets and test the public download after launch. Changes to a candidate require a new verification run and an updated draft.

## Linux installer policy

Version 1.0.0 uses the source distribution above. A future standalone Linux installer requires an independent clean-install test, upgrade and rollback checks, a component inventory, third-party notices and redistribution review. The release maintainer should include the final installer hash in a signed checksum file and test the downloaded artifact. Keep machine-specific updates and private reference data outside the public assets.
