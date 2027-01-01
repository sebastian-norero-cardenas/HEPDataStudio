# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild HDS for amd64 with dpkg-deb. Only Inter is bundled from upstream."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

spec = Path(__file__).resolve().parent
root = spec.parent
sys.path.insert(0, str(spec))
from patch import apply

name = 'hep-data-studio'
version = '1.0.0-1'
inter_url = 'https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip'
inter_hash = '9883fdd4a49d4fb66bd8177ba6625ef9a64aa45899767dde3d36aa425756b11e'

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')

def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)

def build(stage, out, inter):
    base = stage/'opt'/name
    if not inter:
        inter = stage.parent/'inter.zip'
        subprocess.run(['curl','-q','-fsSL','--proto','=https','--proto-redir','=https','--retry','3',
                        '--connect-timeout','20','--max-time','240',inter_url,'-o',str(inter)],check=True)
    if digest(inter) != inter_hash:
        raise ValueError('Wrong Inter archive')
    for item in ['LICENSE','LICENSING.md','requirements.txt','docs/Manual.html','docs/dependencies.csv',
                 'tests/check.py','tools/manual.py','docs/ENVIRONMENT.md','docs/LINUX.md']:
        copy(root/item,base/item)
    for directory in ('app','exercises','LICENSES','linux'):
        source=root/directory
        for file in sorted(source.rglob('*')):
            rel=file.relative_to(root)
            if file.is_symlink():
                raise ValueError('Unexpected symlink '+str(rel))
            if file.is_file() and '__pycache__' not in rel.parts and file.suffix!='.pyc':
                copy(file,base/rel)
    approved = json.loads((spec/'inventory.json').read_text())
    found = {p.relative_to(base).as_posix():digest(p) for p in sorted(base.rglob('*')) if p.is_file() and p!=base/'linux/inventory.json'}
    if found != approved:
        raise ValueError('Review changes to the Linux input inventory')
    excluded = {line[:64] for line in (base/'app/hds/reference.sha256').read_text().splitlines()}
    if excluded.intersection(found.values()):
        raise ValueError('Private input detected')
    if any(Path(k).suffix in {'.whl','.so','.key','.pem','.deb','.pyc'} for k in found):
        raise ValueError('Unexpected binary or local input')
    with zipfile.ZipFile(inter) as z:
        (base/'LICENSES/Inter-OFL.txt').write_bytes(z.read('LICENSE.txt'))
        fonts=base/'app/fonts'
        fonts.mkdir()
        for font in ['Regular','Medium','SemiBold','Bold','Italic','BoldItalic']:
            n='Inter-'+font+'.ttf'
            (fonts/n).write_bytes(z.read('extras/ttf/'+n))
    # Keep the offline Markdown edition consistent with the self-contained archive.
    with zipfile.ZipFile(base/'exercises/HDS-Tool-Lab-01.zip') as z:
        for item in ('README.md','NOTICES.md','VALIDATION.md','validation/record.txt',
                     'LICENSES/CC-BY-4.0.txt','LICENSES/GPL-3.0-only.txt'):
            dest=base/'exercises'/item
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(z.read('HDS-Tool-Lab-01/'+item))
    apply(base)
    copy(spec/'NOTICES.md',base/'NOTICES.md')
    copy(spec/'launch',base/'launch')
    write(base/'PACKAGE',version+'\n')
    key=hashlib.sha256(b''.join((spec/f).read_bytes() for f in
        ['python.sha256','wheels.json','setup.sh','environment.py'])).hexdigest()[:20]
    write(base/'RUNTIME_ID',key+'\n')
    bin_dir=stage/'usr/bin'
    bin_dir.mkdir(parents=True)
    (bin_dir/name).symlink_to('../../opt/hep-data-studio/launch')
    share=stage/'usr/share'
    desk=share/'applications/hep-data-studio-linux.desktop'
    copy(spec/desk.name,desk)
    copy(spec/'hep-data-studio.xml',share/'mime/packages/hep-data-studio.xml')
    write(share/'doc'/name/'copyright',(spec/'NOTICES.md').read_text()+'\n'+(base/'LICENSES/Inter-OFL.txt').read_text())
    code=(base/'app/hds/style.py').read_text()
    fn=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef) and n.name=='_brand')
    symbols={}
    exec(ast.get_source_segment(code,fn),symbols)
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="128" height="128" fill="none" stroke-linecap="round">'+symbols['_brand'](64)+'</svg>\n'
    write(share/'icons/hicolor/scalable/apps/hep-data-studio-linux.svg',svg)
    subprocess.run(['desktop-file-validate',str(desk)],check=True)
    files=sorted(p for p in base.rglob('*') if p.is_file())
    write(base/'FILES.sha256',''.join(digest(p)+'  '+p.relative_to(base).as_posix()+'\n' for p in files))
    regular=sorted(p for p in stage.rglob('*') if p.is_file() and not p.is_symlink())
    size=sum((p.stat().st_size+1023)//1024 for p in regular)+sum(p.is_dir() or p.is_symlink() for p in stage.rglob('*'))
    control=f"""Package: {name}
Version: {version}
Section: science
Priority: optional
Architecture: amd64
Maintainer: Sebastián Norero Cárdenas <93096674+sebastian-norero-cardenas@users.noreply.github.com>
Installed-Size: {size}
Depends: {(spec/'depends').read_text().strip()}
Recommends: zenity
Homepage: https://github.com/sebastian-norero-cardenas/HEPDataStudio
Description: Desktop particle physics analysis and teaching environment
 Explore event tables, fit spectra and follow 93 guided lab exercises.
 First launch downloads 241 MB of verified Python and Qt dependencies
 to your account. Allow 1.3 GB free. Requires a modern AVX2 machine.
 The local manual and lab book are included. No compilation required.
"""
    write(stage/'DEBIAN/control',control)
    write(stage/'DEBIAN/md5sums',''.join(hashlib.md5(p.read_bytes(),usedforsecurity=False).hexdigest()+'  '+p.relative_to(stage).as_posix()+'\n' for p in regular))
    for p in [stage,*stage.rglob('*')]:
        if not p.is_symlink():
            p.chmod(0o755 if p.is_dir() or p==base/'launch' else 0o644)
    out.mkdir(exist_ok=True,parents=True)
    dest=out/f'{name}_{version}_amd64.deb'
    env=dict(os.environ,SOURCE_DATE_EPOCH='1798761600',TZ='UTC',LC_ALL='C')
    subprocess.run(['dpkg-deb','--root-owner-group','-Zxz','-z6','--threads-max=1','--build',str(stage),str(dest)],env=env,check=True)
    line=digest(dest)+'  '+dest.name+'\n'
    write(out/'SHA256SUMS',line)
    print(line,end='')
if __name__=='__main__':
    if len(sys.argv) not in (2,3):
        sys.exit('Usage: python3 -IB linux/build.py OUTPUT [Inter-4.1.zip]')
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp)/'stage',Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve() if len(sys.argv)==3 else None)
