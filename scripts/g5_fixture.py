"""Assemble a verified delta on the exact archived shell. Never publish."""
import json, gzip, shutil, os
from pathlib import Path
from qualify_v9_france_refresh import qualify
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
shutil.copytree(base,dest)
shutil.copyfile('live/candidate.gz',dest/'snapshot-inputs/FR/irve-source-review.json.gz')
assert [f for f in public['files'] if sha(dest/f)!=public['files'][f]]==['snapshot-inputs/FR/irve-source-review.json.gz']
print('BASE',pointer,public['reveOverlay'])
