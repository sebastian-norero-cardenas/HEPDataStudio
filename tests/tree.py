# SPDX-License-Identifier: GPL-3.0-only
"""Check tracked release contents, dependency closure and documentation."""
import csv
import hashlib
from importlib import metadata
from pathlib import Path
import re
import subprocess
import sys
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
            ".github/workflows/source.yml", "tests/check.py", "tests/tree.py", "tools/manual.py"}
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
need(cite["version"]=="1.0.0" and cite["license"]=="GPL-3.0-only" and cite["authors"], "Citation")
wf=yaml.load((ROOT/".github/workflows/source.yml").read_text(), Loader=yaml.BaseLoader)
need(wf["permissions"]=={"contents":"read"}, "Workflow permissions")
for step in wf["jobs"]["linux"]["steps"]:
    if "uses" in step:
        need(re.fullmatch(r"actions/[a-z-]+@[0-9a-f]{40}", step["uses"]), "Action pin")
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
