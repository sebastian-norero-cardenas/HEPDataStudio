# SPDX-License-Identifier: GPL-3.0-only
"""Check tracked release contents, dependency closure and documentation."""
import csv
import hashlib
import json
from importlib import metadata
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
import yaml


def need(ok, info):
    if not ok:
        raise ValueError(info)


ROOT = Path(__file__).resolve().parents[1]
if (ROOT / ".git").exists():
    paths = [ROOT / n for n in subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0") if n]
else:
    paths = [p for p in ROOT.rglob("*") if p.is_file() and not
             set(p.relative_to(ROOT).parts).intersection({".venv", "__pycache__"})]
required = {"README.md", "LICENSE", "LICENSING.md", "CHANGELOG.md", "CONTRIBUTING.md",
            "LICENSES/CC-BY-4.0.txt", "LICENSES/GPL-3.0-only.txt", "CITATION.cff",
            "app/run.py", "app/_hds_health.py", "app/hds/reference.sha256", "requirements.txt",
            "app/tutorial/toy-dimuons.csv", "app/tutorial/toy-decays.csv", "app/tutorial/toy-pion.csv",
            "docs/Manual.html", "docs/EXAMPLES.md", "docs/ENVIRONMENT.md", "docs/VALIDATION.md",
            "docs/fit.png", "docs/welcome.png", "docs/dependencies.csv", ".gitignore",
            ".github/ISSUE_TEMPLATE/bug.md", ".github/pull_request_template.md",
            ".github/workflows/source.yml", "tests/check.py", "tests/tree.py", "tools/manual.py",
            "tools/package_source.py", "docs/CITING.md", "docs/DISTRIBUTION.md"}
# Packaging inputs are exact. Check the reviewed workbook, sources and wheel references.
required.update({".github/workflows/linux.yml", "docs/LINUX-SHA256SUMS", "docs/LINUX-RELEASE.md",
                 "docs/LINUX.md", "linux/NOTICES.md", "linux/build.py", "linux/components.csv",
                 "linux/depends", "linux/environment.py", "linux/hep-data-studio-linux.desktop",
                 "linux/hep-data-studio.xml", "linux/inventory.json", "linux/launch", "linux/patch.py",
                 "linux/python.sha256", "linux/python.url", "linux/setup.sh", "linux/wheels.json"})
inventory = json.loads((ROOT / "linux/inventory.json").read_text())
for name, digest in inventory.items():
    file = ROOT / name
    need(file.resolve().is_relative_to(ROOT) and file.is_file() and not file.is_symlink(), name)
    need(hashlib.sha256(file.read_bytes()).hexdigest() == digest, "Unreviewed Linux input " + name)
wheels = json.loads((ROOT / "linux/wheels.json").read_text())
need(len(wheels) == 29 and all(w["url"].startswith("https://files.pythonhosted.org/")
    for w in wheels) and {w["sha256"] for w in wheels} ==
    {row.split("sha256:")[1] for row in (ROOT / "requirements.txt").read_text().splitlines()
     if "sha256:" in row}, "Linux wheel pins")
print("PASS Linux input hashes and 29 wheel pins")
# The published lab book is a reviewed set of synthetic inputs. Only mirror
# the learning materials from this exact ZIP. Keep the editor inside the ZIP.
book = ROOT / "exercises"
stem = "HDS-Tool-Lab-01"
archive = book / (stem + ".zip")
required.update({"exercises/README.md", "exercises/SHA256SUMS", "exercises/" + archive.name})
need(hashlib.sha256(archive.read_bytes()).hexdigest() ==
     "3f1f069e0fc6045abdc4528d848550cabf56080270ab18eed1a78604711cb37e",
     "Unexpected lab book archive")
with ZipFile(archive) as z:
    for entry in z.namelist():
        rel = entry.removeprefix(stem + "/")
        if rel.startswith(("lessons/", "inputs/", "starters/")) or rel in {
                "COVERAGE.md", "INPUTS.md", "catalog.csv", stem + ".html"}:
            required.add("exercises/" + rel)
            need((book / rel).read_bytes() == z.read(entry), "Lab book mismatch " + rel)
downloads = [book / (stem + ".html"), archive]
need((book / "SHA256SUMS").read_text() == "".join(
    hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n" for p in downloads),
    "Lab book download checksums")
print("PASS lab book archive, chapters, public inputs and downloads")
present = {p.relative_to(ROOT).as_posix() for p in paths}
need(required <= present, "Missing files " + repr(required - present))
allowed = re.compile(r"app/hds/[a-z_][a-z0-9_]*\.py")
for p in paths:
    name = p.relative_to(ROOT).as_posix()
    need(name in required or allowed.fullmatch(name), "Unexpected file " + name)
    need(not p.is_symlink() and p.resolve().is_relative_to(ROOT), name)
    if p.suffix == ".py":
        compile(p.read_bytes(), name, "exec")
        need("GPL-3.0-only" in p.read_text()[:160], name)
    if p.suffix == ".md":
        for link in re.findall(r'\]\(([^)]*)\)', p.read_text()):
            if not link.startswith(("https://", "#")):
                target = (p.parent / link.partition("#")[0]).resolve()
                need(target.is_relative_to(ROOT) and target.exists(), name + " " + str(target))
need((ROOT/"LICENSE").read_bytes() == (ROOT/"LICENSES/GPL-3.0-only.txt").read_bytes(), "License")
print("PASS source inventory and document links", len(paths))
refs=(ROOT/"app/hds/reference.sha256").read_text().splitlines()
names=[row[66:] for row in refs]
need(len(set(names))==len(refs)==74, "Reference names")
for row in refs:
    need(re.fullmatch(r"[0-9a-f]{64}  (?:examples/|HDS-EX).+", row) and
         ".." not in Path(row[66:]).parts, "Reference name")
excluded={row[:64] for row in refs}
need(not any(hashlib.sha256(p.read_bytes()).hexdigest() in excluded for p in paths),
     "External reference input found")
print("PASS reference exclusion")
manual=(ROOT/"docs/Manual.html").read_text()
need(manual.count('<details class="tool">')==23 and manual.count('<details class="answer">')==11,
     "Guide counts")
need(set(re.findall(r'href="#([^"]+)"',manual))<=set(re.findall(r'id="([^"]+)"',manual)), "Anchors")
cite=yaml.safe_load((ROOT/"CITATION.cff").read_text())
need(cite["version"] == "1.0.0" and cite["license"] == "GPL-3.0-only"
     and cite["type"] == "software" and cite["cff-version"] == "1.2.0"
     and cite["title"] == "HEP Data Studio", "Citation")
need(cite["authors"] == [{"given-names": "Sebastián", "family-names": "Norero Cárdenas"}],
     "Preserve both surnames in the software citation")
need(cite["repository-code"] == "https://github.com/sebastian-norero-cardenas/HEPDataStudio",
     "Repository in CITATION.cff")
for name in ("README.md", "docs/CITING.md", "CHANGELOG.md", "LICENSING.md"):
    content = (ROOT / name).read_text()
    need("Sebastián Norero Cárdenas" in content and cite["version"] in content,
         "Author and version in " + name)
need("Norero Cárdenas, Sebastián" in (ROOT/"docs/CITING.md").read_text(), "BibLaTeX author")
print("PASS software citation and author credit")
wf=yaml.load((ROOT/".github/workflows/source.yml").read_text(), Loader=yaml.BaseLoader)
need(wf["permissions"]=={"contents":"read"}, "Workflow permissions")
jobs = wf["jobs"]
need(set(jobs) == {"linux", "private-draft"} and "permissions" not in jobs["linux"],
     "Test job must inherit read-only access")
draft = jobs["private-draft"]
need(draft["needs"] == "linux" and draft["permissions"] == {"contents": "write"}
     and all(key in draft["if"] for key in ("github.event_name == 'push'", "refs/heads/main",
            "github.event.repository.private == true", "github.actor == github.repository_owner",
            "[draft v1.0.0]")), "Private draft gate")
for job in jobs.values():
    for step in job["steps"]:
        if "uses" in step:
            need(re.fullmatch(r"actions/[a-z-]+@[0-9a-f]{40}", step["uses"]), "Action pin")
            if step["uses"].startswith("actions/checkout@"):
                need(step["with"]["persist-credentials"] == "false", "Checkout credentials")
linux_wf = yaml.load((ROOT/".github/workflows/linux.yml").read_text(), Loader=yaml.BaseLoader)
need(linux_wf["permissions"] == {"contents":"read"} and set(linux_wf["jobs"]) == {"verify", "draft"},
     "Linux workflow structure")
stage = linux_wf["jobs"]["draft"]
need("permissions" not in linux_wf["jobs"]["verify"] and stage["needs"] == "verify"
     and stage["permissions"] == {"contents":"write"}
     and all(term in stage["if"] for term in ("github.event_name == 'push'", "refs/heads/main",
          "github.actor == github.repository_owner", "[stage linux 1.0.0-1]")), "Linux draft checks")
for job in linux_wf["jobs"].values():
    for step in job["steps"]:
        if "uses" in step:
            need(re.fullmatch(r"actions/checkout@[0-9a-f]{40}", step["uses"]) and
                 step["with"]["persist-credentials"] == "false", "Linux checkout")
print("PASS private drafting conditions and read-only test permissions")
print("PASS guide sections, attribution and workflow pins")
pins={}
for row in (ROOT/"requirements.txt").read_text().splitlines():
    if not row or row.startswith("#"):
        continue
    match=re.fullmatch(r"([\w.-]+)==([\w.-]+) --hash=sha256:[a-f0-9]{64}", row)
    need(match, "Wheel pin")
    name=canonicalize_name(match[1])
    need(name not in pins and match[2]==metadata.version(name), "Expected installed " + name)
    pins[name]=match[2]
with (ROOT/"docs/dependencies.csv").open() as f:
    need(pins=={canonicalize_name(a):b for a,b,c in list(csv.reader(f))[1:]}, "Inventory")
for dist in pins:
    for text in metadata.requires(dist) or []:
        req=Requirement(text)
        if req.marker is None or req.marker.evaluate():
            need(pins.get(canonicalize_name(req.name)) is not None and
                 pins[canonicalize_name(req.name)] in req.specifier, str(req))
print("PASS installed versions and dependency closure",len(pins))
