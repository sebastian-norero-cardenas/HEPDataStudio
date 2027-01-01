# SPDX-License-Identifier: GPL-3.0-only
"""Build the reviewable source assets from one Git commit, without using local inputs."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import argparse
import subprocess
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
STEM = "HEPDataStudio-1.0.0"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(dest):
    dest = dest.resolve()
    if dest.is_relative_to(ROOT):
        raise ValueError("Use a new output directory outside the checkout")
    commit = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Tracked files have local changes")
    files = {}
    for rec in git("ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if not rec:
            continue
        meta, name = rec.decode("utf-8").split("\t", 1)
        mode, kind, oid = meta.split()
        path = PurePosixPath(name)
        if (mode != "100644" or kind != "blob" or path.is_absolute() or
                ".." in path.parts or "\\" in name or str(path) != name):
            raise ValueError("Unexpected Git entry " + name)
        files[name] = git("cat-file", "blob", oid)
    dest.mkdir(mode=0o755, exist_ok=False)
    source = dest / (STEM + "-source.zip")
    manual = dest / (STEM + "-manual.html")
    prefix = STEM + "/"
    with ZipFile(source, "x") as z:
        z.comment = ("HEP Data Studio 1.0.0 | " + commit).encode("ascii")
        for name, content in sorted(files.items()):
            member = ZipInfo(prefix + name, (1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            z.writestr(member, content)
    with ZipFile(source) as z:
        if len(z.infolist()) != len(files) or z.testzip() is not None:
            raise ValueError("Invalid source archive")
        for name, data in files.items():
            if z.read(prefix + name) != data:
                raise ValueError("Archive mismatch " + name)
    manual.write_bytes(files["docs/Manual.html"])
    hashes = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                     for p in (source, manual))
    (dest / "SHA256SUMS").write_text(hashes, encoding="ascii")
    print(f"Verified {len(files)} tracked files at {commit}")
    print(hashes, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
