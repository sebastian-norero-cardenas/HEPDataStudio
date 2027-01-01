# SPDX-License-Identifier: GPL-3.0-only
"""Acquire the exact upstream wheels. Publish a local environment only after validation."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

base, stage = (Path(x).resolve() for x in sys.argv[1:3])
offline = Path(sys.argv[3]) if sys.argv[3] else None
wheels = stage / 'wheels'
wheels.mkdir()
entries = json.loads((base/'linux/wheels.json').read_text())
locked = {row.split('sha256:')[1].strip() for row in (base/'requirements.txt').read_text().splitlines() if 'sha256:' in row}
if len(entries) != 29 or len(locked) != 29 or locked != {r['sha256'] for r in entries}:
    raise ValueError('Dependency manifest mismatch')

def get(row):
    name = row['filename']
    if Path(name).name != name or not name.endswith('.whl') or not row['url'].startswith('https://files.pythonhosted.org/'):
        raise ValueError('Unexpected package source')
    target = wheels / name
    if offline:
        shutil.copyfile(offline/'wheels'/name, target)
    else:
        subprocess.run(['curl','-q','-fsSL','--proto','=https','--proto-redir','=https','--retry','3',
                        '--connect-timeout','20','--max-time','900',row['url'],'-o',str(target)],check=True)
    with target.open('rb') as file:
        if target.stat().st_size != row['size'] or hashlib.file_digest(file,'sha256').hexdigest() != row['sha256']:
            raise ValueError('Download verification failed for '+name)
    return row['size']

def progress(value, text):
    print(str(value)+'\n# '+text, flush=True)

total = sum(r['size'] for r in entries)
count = 0
progress(14, 'Preparing the analysis libraries')
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    for job in concurrent.futures.as_completed([pool.submit(get, r) for r in entries]):
        count += job.result()
        progress(14 + int(66*count/total), f'Verified {count/1e6:.1f} of {total/1e6:.1f} MB')
progress(81,'Installing verified binary packages')
env = dict(os.environ, PIP_CONFIG_FILE=os.devnull)
pip = [sys.executable,'-IB','-m','pip','--isolated','--disable-pip-version-check']
subprocess.run(pip+['install','--no-index','--no-cache-dir','--no-compile','--only-binary=:all:',
                    '--require-hashes','--find-links',str(wheels),'-r',str(base/'requirements.txt')],
               env=env,check=True,stdout=sys.stderr)
progress(94,'Checking dependencies')
subprocess.run(pip+['check'],env=env,check=True,stdout=sys.stderr)
shutil.rmtree(wheels)
# Entry point scripts contain temporary absolute paths. HDS runs modules with the interpreter.
for p in (stage/'python/bin').iterdir():
    if p.name not in ('python','python3','python3.12'):
        p.unlink()
subprocess.run([sys.executable,'-IB','-c',
    'import numpy,scipy,matplotlib,polars,shapely,pyhf;from PySide6.QtWidgets import QApplication'],
    env=dict(os.environ, MPLCONFIGDIR=str(stage/'mpl-test'),QT_QPA_PLATFORM='offscreen'),check=True)
shutil.rmtree(stage/'mpl-test',ignore_errors=True)
progress(99,'Finishing setup')
