# SPDX-License-Identifier: GPL-3.0-only
"""Optional data-only input. Never add the supplied directory to sys.path."""
import hashlib
from pathlib import Path
import tempfile

_cache = None


def prepare(directory):
    """Copy only recognized data into a temporary tree before importing hds.data."""
    global _cache
    if _cache is not None:
        raise RuntimeError("Reference inputs already configured.")
    base = Path(directory).resolve(strict=True)
    entries = Path(__file__).with_name("reference.sha256").read_text().splitlines()
    temp = tempfile.TemporaryDirectory(prefix="hds-refs-")
    try:
        for row in entries:
            digest, name = row.split("  ", 1)
            src = (base / name).resolve(strict=True)
            if (not src.is_relative_to(base) or not src.is_file()
                    or (Path(name).is_absolute() or ".." in Path(name).parts)):
                raise ValueError(f"Invalid reference path for {name}")
            data = src.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Unexpected reference data for {name}")
            copy = Path(temp.name) / name
            copy.parent.mkdir(exist_ok=True, parents=True)
            copy.write_bytes(data)
    except BaseException:
        temp.cleanup()
        raise
    _cache = temp


def enabled():
    return _cache is not None


def root():
    return Path(_cache.name) if enabled() else Path(__file__).resolve().parents[1]
