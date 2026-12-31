# SPDX-License-Identifier: GPL-3.0-only
"""Common publication and replay of scientific results. No Qt window dependencies."""

import hashlib
import json
import os
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image

from .project import read_project, require

FORMAT = "hds.results/1"
INDEX = "result.json"
SEAL = "SHA256SUMS"
MAX_BYTES = 1024**3
MAX_FILES = 1024
NAMES = (
    "Scatter",
    "Data Studio",
    "Columns",
    "Histogram",
    "Curves",
    "Scans",
    "Observables",
    "Match",
    "Regions",
    "Plot Studio",
    "Composer",
    "Statistics",
    "Inference",
    "Constraints",
    "Robustness",
    "Adaptive scan",
    "Campaigns",
    "Distributions",
    "Relationships",
    "Decisions",
)


def encode(doc):
    return (
        json.dumps(doc, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)
        + "\n"
    ).encode()


def digest(file):
    with file.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def source(s):
    return {
        "name": s.src.path.name,
        "sha256": s.src.digest,
        "revision": s.src.revision,
        "rows": s.src.size,
        "selected": len(s.ids),
        "selected_sha256": hashlib.sha256(
            (s.ids + 1).astype("<u8").tobytes()
        ).hexdigest(),
    }


def identity(s):
    from .project import record

    return hashlib.sha256(encode([record(s), source(s)])).hexdigest()


def new_file(path, writer):
    """Install a complete file without replacing any previously published path."""
    path = Path(path)
    with tempfile.TemporaryDirectory(prefix=".hds-write-", dir=path.parent) as td:
        tmp = Path(td) / path.name
        writer(tmp)
        try:
            os.link(tmp, path)
        except FileExistsError as exc:
            raise ValueError(
                "Name already in use. Choose a new file. The original is unchanged."
            ) from exc


def safe(name):
    p = PurePosixPath(name)
    require(
        bool(p.parts)
        and not p.is_absolute()
        and p.as_posix() == name
        and ".." not in p.parts
        and not any(s in name for s in ("\\", ":", "\n", "\r", "\0")),
        "Invalid result path.",
    )
    return name


def files(root):
    data = {}
    for p in sorted(root.rglob("*")):
        require(not p.is_symlink(), "Results cannot contain links.")
        if not p.is_dir():
            require(p.is_file(), "Unexpected member type.")
            data[safe(p.relative_to(root).as_posix())] = p
    require(
        len(data) <= MAX_FILES
        and sum(p.stat().st_size for p in data.values()) <= MAX_BYTES,
        "Result exceeds 1 GiB or 1,024 files.",
    )
    return data


def picture(p):
    with Image.open(p) as im:
        require(im.format == "PNG", "Invalid image format.")
        dpi = im.info.get("dpi")
        result = {"pixels": list(im.size)}
        if dpi and min(dpi) > 0:
            result["dpi"] = [round(x, 2) for x in dpi]
            result["mm"] = [
                round(25.4 * n / v, 2) for n, v in zip(im.size, dpi, strict=True)
            ]
        im.verify()
    return result


def describe(folder, project, summary):
    parts = files(folder)
    require(project in parts and INDEX not in parts and SEAL not in parts)
    with ZipFile(parts[project]) as z:
        recipe = json.loads(z.read("comparison.json"))
    manifest = {
        "format": FORMAT,
        "application": "HEP Data Studio / HDS-1.0.0",
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        **summary,
        "project": project,
        "recipe": recipe,
        "indexing": "CSV data records start at 1. Selection hash uses one-based little-endian unsigned 64-bit row numbers in selection order.",
        "files": {},
    }
    for name, p in parts.items():
        item = {"bytes": p.stat().st_size, "sha256": digest(p)}
        if p.suffix.lower() == ".png":
            item.update(picture(p))
        manifest["files"][name] = item
    (folder / INDEX).write_bytes(encode(manifest))
    checks = {k: v["sha256"] for k, v in manifest["files"].items()}
    checks[INDEX] = digest(folder / INDEX)
    (folder / SEAL).write_text(
        "".join(f"{v}  {k}\n" for k, v in checks.items()), encoding="utf8"
    )
    return manifest


def verify(folder):
    folder = Path(folder)
    parts = files(folder)
    require(
        {INDEX, SEAL} <= set(parts), "Choose a complete result folder or result ZIP."
    )
    require(
        parts[INDEX].stat().st_size <= 16 * 1024**2
        and parts[SEAL].stat().st_size <= 2 * 1024**2,
        "Result index too large.",
    )
    d = json.loads(parts[INDEX].read_bytes())
    require(
        d.get("format") == FORMAT
        and d.get("project") in d["files"]
        and d["project"].endswith(".hds"),
        "Unknown result format.",
    )
    require(
        set(parts) == set(d["files"]) | {INDEX, SEAL}
        and not {INDEX, SEAL} & set(d["files"]),
        "Missing or unexpected files.",
    )
    hashes = {k: digest(p) for k, p in parts.items() if k != SEAL}
    expected = {f"{v}  {k}" for k, v in hashes.items()}
    lines = parts[SEAL].read_text(encoding="utf8").splitlines()
    require(
        len(lines) == len(expected) and set(lines) == expected,
        "A file changed or the checksum list is incomplete.",
    )
    for k, v in d["files"].items():
        require(
            v["sha256"] == hashes[k] and parts[k].stat().st_size == v["bytes"],
            f"Changed file {k}.",
        )
        if k.lower().endswith(".png"):
            require(
                all(v.get(key) == val for key, val in picture(parts[k]).items()),
                "Changed raster metadata.",
            )
    with ZipFile(parts[d["project"]]) as z:
        require(z.getinfo("comparison.json").file_size <= 4 * 1024**2)
        require(
            json.loads(z.read("comparison.json")) == d["recipe"],
            "The project and applied settings do not match.",
        )
    return d


@contextmanager
def unpack(path):
    path = Path(path)
    if path.is_dir() or path.name == INDEX:
        folder = path if path.is_dir() else path.parent
        yield folder, verify(folder)
        return
    with tempfile.TemporaryDirectory(prefix="hds-open-") as td:
        folder = Path(td)
        with ZipFile(path) as z:
            members = z.infolist()
            require(
                0 < len(members) <= MAX_FILES
                and sum(m.file_size for m in members) <= MAX_BYTES
                and len(set(z.namelist())) == len(members),
                "Invalid, duplicate or oversized archive members.",
            )
            for m in members:
                dest = folder / safe(m.filename)
                dest.parent.mkdir(exist_ok=True, parents=True)
                with z.open(m) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
        yield folder, verify(folder)


def archive(folder, path):
    def write(tmp):
        with ZipFile(tmp, "w", compression=ZIP_DEFLATED, compresslevel=5) as z:
            for name, p in files(folder).items():
                z.write(p, name)
        with unpack(tmp):
            pass

    require(Path(path).suffix.lower() == ".zip", "Use a new .zip file.")
    require(
        not Path(path).resolve().is_relative_to(folder.resolve()),
        "Save the archive outside the result folder.",
    )
    verify(folder)
    new_file(path, write)


def reopen(path):
    with unpack(path) as (folder, d):
        studies, board = read_project(folder / d["project"])
        if d.get("statistics"):
            require(
                len(studies) == 1 and source(studies[0]) == d["sources"][0],
                "Statistics population differs from the saved project.",
            )
            data = summary_bytes(studies[0], **d["statistics"])
            require(
                data == (folder / "summary.csv").read_bytes(),
                "Recalculated table differs from the saved statistics.",
            )
        return studies, board, d


def summary_bytes(s, mode, ddof):
    from .descriptive import CAT, NUM, PAIR, categories, csv_bytes, numeric, pairs

    require(type(mode) is int and 0 <= mode <= 2 and ddof in (0, 1))
    return csv_bytes(
        (NUM, CAT, PAIR)[mode], (numeric(s, ddof), categories(s), pairs(s))[mode]
    )


def statistics(s, mode, ddof, folder):
    import csv
    from dataclasses import replace

    from .descriptive import MODES
    from .table_data import save_table

    # A summary returns to Columns, independent of the origin editor.
    t = replace(s, page=2, last_hist=False, hist=None)
    t.refresh()
    require(source(t) == source(s), "Selection changed. Refresh the summary.")
    save_table(t, folder / "summary.hds")
    (folder / "summary.csv").write_bytes(summary_bytes(s, mode, ddof))
    with (folder / "rows.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["selected_row", "source_row"])
        w.writerows((n, int(k) + 1) for n, k in enumerate(s.ids, 1))
    return {
        "module": "Selection summary",
        "page": 2,
        "view": MODES[mode],
        "sources": [source(s)],
        "statistics": {"mode": mode, "ddof": ddof},
        "sampling": "All selected rows, finite values per statistic",
        "state": "applied",
    }


def publish(destination, build, zip_output=False):
    """Render and check everything in a private staging directory on the same volume."""
    dest = Path(destination)
    parent = dest.parent if zip_output else dest
    require(parent.is_dir(), "Choose an existing destination folder.")
    if zip_output:
        require(
            dest.suffix.lower() == ".zip" and not os.path.lexists(dest),
            "Choose an unused .zip name.",
        )
    with tempfile.TemporaryDirectory(dir=parent, prefix=".hds-stage-") as td:
        work = Path(td)
        folder, project, info = build(work)
        require(folder.parent == work and folder.is_dir())
        manifest = describe(folder, project, info)
        verify(folder)
        if zip_output:
            archive(folder, dest)
        else:
            # Allocate a unique sibling. Never merge two sets of products.
            dest = parent / (
                "HDS-"
                + info["module"].replace(" ", "-")
                + "-"
                + datetime.now(UTC).strftime("%Y%m%d-%H%M%S-")
                + uuid.uuid4().hex[:10]
            )
            require(not os.path.lexists(dest), "Destination already exists.")
            folder.rename(dest)
    return dest, manifest


def publish_statistics(s, mode, ddof, path, compressed=True):
    def build(work):
        folder = work / "summary"
        folder.mkdir()
        return folder, "summary.hds", statistics(s, mode, ddof, folder)

    return publish(path, build, compressed)
