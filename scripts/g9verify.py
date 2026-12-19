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

# Served PUN v4 has the EVSE identifier in slot 0. A new format must
# independently prove identity and price parity before any switch.
import gzip
it=live/'runtime/data/v9'
inventory=json.loads(gzip.decompress((it/'italy-static/all.json.gz').read_bytes()))
ids=[g[0] for row in inventory for g in row[8]]
assert len(set(ids))==len(ids)==75025
known=set(ids)
prices=json.loads((it/'italy-offers.json').read_bytes())
for key,total in [('directOffers',54383),('subscriptionOffers',53134),('emspOffers',1678)]:
    rows=prices[key]
    assert len(rows)==total and all(o['evseIds'] and set(o['evseIds'])<=known for o in rows)
    print('PUN',key,total,len({e for o in rows for e in o['evseIds']}))
