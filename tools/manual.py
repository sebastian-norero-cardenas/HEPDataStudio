# SPDX-License-Identifier: GPL-3.0-only
# Original teaching prose is available separately under CC BY 4.0. See LICENSING.md.
"""Render the same guides and answers as the desktop client, entirely offline."""
from pathlib import Path
from html import escape as e
import csv,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "app"))
from hds.support import module_entries
from hds.handbook import LESSONS,QUICK
pages = module_entries()
assert len(pages)==23 and len(LESSONS)==11
def block(label,body):
 return '<h3>'+e(label)+'</h3><p>'+e(body).replace('\n','<br>')+'</p>'
quick=''.join(block(str(k)+'  ·  '+label,body) for k,(label,body) in enumerate(QUICK,1))
tools=''.join('<details class="tool"><summary>'+e(label)+'</summary>'+''.join(block(str(i)+'  '+item.title,item.text) for i,item in enumerate(steps,1))+'</details>' for label,steps in pages)
lessons=[]
for title,filename,instruction,result,*formula in LESSONS:

 lessons.append('<article><h3>'+e(title)+'</h3><code>'+e(filename)+'</code><p>'+e(instruction)+'</p>'+('' if not formula else '<pre>'+e(formula[0])+'</pre>')+'<details class="answer"><summary>Check your result</summary><p>'+e(result)+'</p></details></article>')
bars=[0]*60
with (Path(__file__).resolve().parents[1] / "app/tutorial/toy-dimuons.csv").open() as f:
 for row in csv.DictReader(f):
  m=float(row['m_mumu [GeV]'])
  assert 60<=m<=120
  bars[min(59,int(m)-60)]+=1
assert sum(bars)==3000
def hist():
 svg='<svg viewBox="0 0 636 175" role="img" aria-label="Synthetic dimuon spectrum with a peak near 91 GeV. 3,000 events.">'
 for i,n in enumerate(bars):
  h=128*n/max(bars)
  svg+=f'<rect x="{18+10*i}" y="{140-h:.3f}" width="9" height="{h:.3f}" fill="{"#aa9aff" if 26<=i<=35 else "#52dfcb"}"><title>{60+i}–{61+i} GeV · {n} events</title></rect>'
 for i in range(0,61,10):
  svg+=f'<text x="{18+10*i}" y="164" font-size="14" text-anchor="middle" fill="#c3d2ed">{i+60}</text>'
 return svg+'</svg>'
html="""<!DOCTYPE html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>HEP Data Studio · 1.0.0 | Field guide</title>
<style>
*{box-sizing:border-box}html{scroll-padding-top:20px}code{overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}body{margin:0;background:#f6f8fc;color:#172136;font:16px/1.6 system-ui,sans-serif}a{color:inherit;text-decoration:none}
nav{position:fixed;inset:0 auto 0 0;background:#101625;color:#d6e4fc;padding:44px 26px;width:249px;overflow:auto}nav b{display:block;font-size:20px;color:#fff;margin:0 0 6px}
nav a{display:block;padding:9px 10px;margin:0 -10px;border-radius:7px}nav a:hover,nav a:focus{background:#293650;color:#72ebda}
nav span,small{color:#63dfcb;letter-spacing:.13em;font-size:12px;font-weight:700}nav hr{border:0;border-top:1px solid #374059;margin:26px 0}
main{max-width:1090px;margin-left:249px;padding:44px clamp(24px,5vw,80px) 80px}
header{padding:34px 36px;color:#f7faff;background:linear-gradient(133deg,#17233b,#0c1423);border-radius:18px}svg{display:block;width:100%;margin-top:16px}
h1,h2,h3{line-height:1.2;letter-spacing:-.025em}h1{font-size:clamp(32px,4vw,50px);margin:15px 0}h2{margin:44px 0 14px;font-size:30px}
h3{font-size:19px;margin:22px 0 6px}p{margin:8px 0 16px}header p,footer{color:#becfe7}footer{font-size:13px;text-align:center}
article,details,aside{border:1px solid #d7dfee;background:white;border-radius:12px;padding:14px 22px;margin:10px 0}
details[open]{border-color:#659d9a}summary{cursor:pointer;font-weight:650;color:#283d63}article h3{margin:4px 0 10px}article{margin:18px 0;break-inside:avoid}
.answer,aside{background:#e8f6f5;border:0}aside{border-left:4px solid #27897c}.answer summary{color:#0c635c}
code,kbd,pre{font:14px/1.55 ui-monospace,monospace;color:#453f87;background:#eaeaf7;border-radius:5px;padding:3px 6px;overflow-wrap:anywhere}
pre{white-space:pre-wrap;padding:12px}input{font:inherit;border:1px solid #b1bfd8;border-radius:8px;padding:10px 14px;width:100%;background:#fff;color:#152239}
@media(max-width:820px){nav{position:static;width:100%;padding:22px}nav hr,nav p{display:none}nav a{display:inline-block;margin:0;padding:5px 8px}nav b{display:inline;margin-right:15px}main{margin:0 auto;padding:20px}header{padding:24px}}
@media print{nav,input{display:none}main{margin:0;padding:0}article,details{break-inside:avoid}header{print-color-adjust:exact}h2,h3{break-after:avoid}}
</style>
<nav aria-label="Contents"><b>HEP Data Studio</b><span>1.0.0  /  USER GUIDE</span><hr>
<a href="#start">01　Quick start</a><a href="#files">02　Files &amp; recovery</a><a href="#tools">03　Tool manual</a><a href="#practice">04　Exercises</a><a href="#setup">05　Run from source</a><a href="#license">06　Reuse and attribution</a>
<hr><p>Shift+F1　Help<br>F1　Current tool<br>Ctrl+K　Find a tool<br>Ctrl+Home　Welcome</p></nav>
<main><header><small>HEP SOFTWARE SUITE　/　DATA</small><h1>From events to a fit</h1>
<p>Explore a dataset, build a distribution and test a model. The three interactive examples use synthetic inputs. The 11 reference exercises have their own inputs, distributed separately when available.</p>"""+hist()+"""
<footer>Dimuon mass (GeV)　·　3,000 toy events　·　1 GeV per bin</footer></header>
<h2 id="start">01　Quick start</h2>"""+quick+"""
<h2 id="files">02　Files &amp; recovery</h2>
<p>Choose <b>Welcome → All examples → Toy dimuon fit</b>. The default fit uses 40 bins across 60–120 GeV. Look for a centre near 91.28 GeV and a fitted width near 2.57 GeV. Change to 60 bins to get the illustration above. Look for the warning about low expected counts. A goodness-of-fit approximation may be inaccurate in sparse bins.</p>
<h3>Choose the right file</h3>
<p>Use <code>app/tutorial/toy-dimuons.csv</code> to start with the rows. A PDF preserves a figure. Save an <code>.hds</code> study to revisit the data and analysis settings. These files can contain the input data, so review them before sharing.</p>
<h3>Protect the current study</h3>
<p>Choose <b>Shift+F1 → Recovery → Create copy</b> from a supported single-study view. The local snapshot contains the data and supported drafts. Save an assembled figure, a comparison or a suite result with its own controls. Save projects in your documents folder.</p>
<aside><b>Recovery is manual.</b> Create a copy before changing a model or a cut. Unsaved work since your last copy can be lost. Copies use disk space and include the data. Remove them individually when you no longer need them.</aside>
<h3>If a project fails to open</h3>
<p>Keep the damaged file for inspection. Open <b>Recovery</b>, select an earlier copy and choose <b>Open copy</b>. Verify the selected rows and model. Use <b>Save study</b> with a new filename. If there is no copy, reopen your last working project or import the source table again.</p>
<p>Default source recovery folder <code>~/.local/share/hds-source/HEP-Data-Studio/recovery</code>. XDG_DATA_HOME changes the base directory. HDS_RECOVERY_HOME overrides the recovery path.</p>
<h2 id="tools">03　Tool manual</h2><p>Welcome and the 22 workspace modules. Suite studies requires the optional local reference files. Press F1 inside a tool to locate controls on the screen.</p>
<input type="search" aria-label="Filter the tool manual" placeholder="Search by tool or topic" id="search"><p id="count" role="status"></p>"""+tools+"""
<h2 id="practice">04　Exercises</h2><p>Use the named reference input for each procedure. The toy inputs have different values. With the reference collection active, choose <b>Open exercise data</b> in the application. Otherwise read the instructions and expand the worked answers below.</p>"""+''.join(lessons)+"""
<h2 id="setup">05　Run from source</h2>
<p>On Linux x86-64 with CPython 3.12, open a terminal in the source directory. The first installation downloads dependencies. The application can then run offline.</p>
<pre>python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.venv/bin/python -IB app/run.py</pre>
<p>The source profile keeps preferences and recovery copies separately. For optional existing inputs see the README. Use the same environment to verify the source.</p>
<pre>.venv/bin/python -IB tests/check.py</pre>









<h2 id="license">06　Reuse and attribution</h2>
<aside><b>Manual and exercises · Creative Commons Attribution 4.0 International</b>
<p>Credit HEP Data Studio, identify the material, retain relevant notices, link the license and describe changes. The original teaching text, worked answers, original teaching illustrations and exercises are covered.</p>
<p><b>Suggested credit</b><br>HEP Data Studio 1.0.0, <i>Field guide and exercises</i>. Scientific direction by Sebastián Norero Cárdenas. <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.</p></aside>
<p>The original program code is available under <b>GNU GPL version 3 only</b> (GPL-3.0-only). See LICENSE, LICENSING.md and LICENSES/CC-BY-4.0.txt in the source folder. The respective notices apply to third-party material, data and fonts. Marks and datasets are excluded from these grants.</p>
<hr><p>HEP Data Studio　·　1.0.0　·　Source edition. Adapted setup, recovery and synthetic example for this edition.</p></main>
<script>
const rows=Array.from(document.querySelectorAll('.tool')), search=document.querySelector('#search');
search.oninput=()=>{let q=search.value.toLowerCase().trim(),n=0;for(const r of rows){r.hidden=!r.textContent.toLowerCase().includes(q);if(!r.hidden)n++}document.querySelector('#count').textContent=n+' of '+rows.length+' sections'};
let previous=[];window.onbeforeprint=()=>{previous=Array.from(document.querySelectorAll('details'),r=>[r,r.open,r.hidden]);for(let [r] of previous){r.hidden=false;r.open=true}};
window.onafterprint=()=>{for(let [r,o,h] of previous){r.open=o;r.hidden=h}};
</script></html>"""
(Path(__file__).resolve().parents[1] / "docs/Manual.html").write_text(html,encoding="utf8")
print('Manual:',len(pages),'sections,',len(LESSONS),'exercises,',sum(bars),'events')
