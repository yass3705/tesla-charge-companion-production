"""Assemble a verified delta on the exact archived shell. Never publish."""
import json, shutil, os, re
from pathlib import Path

from package_v9_public_data import sha, engine_fingerprint, package
def put(p,obj):
    Path(p).write_text(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n')
live,base,dest=map(Path,['live','baseline','candidate'])
pointer=json.load(open('pointer.json'))
assert sha(live/'data-manifest.json')==pointer['manifestSha256']
public=json.load(open(live/'data-manifest.json'))
m=json.load(open(base/'manifest.json'))
assert engine_fingerprint(m)==public['engine']
for item in m['files']:
    assert sha(base/item['path'])==item['sha256'],item['path']
for f,h in public['files'].items():
    assert sha(live/f)==h
    (base/f).parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(live/f,base/f)
print('Verified',len(public['files']),pointer)
put('proof/registry.json',json.load(open(live/'runtime/data/v9/source-registry.json')))
for f in sorted(public['files']):
    if any(k in f for k in ['receipt','freshness','provenance','review','status','summary','ledger']):print(f)
