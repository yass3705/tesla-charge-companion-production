"""Read-only qualification of separately versioned station and price snapshots."""
import json, gzip, os, hashlib, zipfile
from pathlib import Path
from collections import Counter
from v9_evgo_refresh import runtime_coverage

root = Path(os.environ['RUNNER_TEMP'])
digest = lambda b: hashlib.sha256(b).hexdigest()
current = json.loads((root/'current.json').read_bytes())
manifest = (root/'data-manifest.json').read_bytes()
assert current['revision'] == os.environ['PARENT'] and current['manifestSha256'] == digest(manifest)
files = json.loads(manifest)['files']

def load(path):
    raw = (root/path).read_bytes()
    assert digest(raw) == files[path]
    return json.loads(gzip.decompress(raw) if path.endswith('.gz') else raw)

def gate(incumbent, candidate, receipt):
    if not receipt or not candidate:
        return incumbent, 'missing'
    if candidate.keys()!=incumbent.keys():
        return incumbent, 'identity'
    if any(v!=candidate[k] for k,v in incumbent.items()):
        return incumbent, 'content'
    return candidate, 'equal'

def exercise(key, incumbent):
    assert incumbent
    assert gate(incumbent, None, None)[0] is incumbent
    assert gate(incumbent, dict(incumbent), True)[1]=='equal'
    removed=dict(incumbent)
    k=next(iter(removed))
    del removed[k]
    assert gate(incumbent,removed,True)[0] is incumbent
    removed[k]=None
    assert gate(incumbent,removed,True)[1]=='content'
    print(key, len(incumbent),'hold missing, deletion and changed proof; equality passes')

ma='snapshot-inputs/MA/'
r=load(ma+'evgo-refresh-receipt.json')
data=load(ma+'sources/evgo-production.json')
assert files[ma+'sources/evgo-production.json']==r['dataSha256']
a=json.loads((root/'17418272855.json').read_bytes())
archive=root/'17418272855.zip'
assert a['workflow_run']['id']==r['runId'] and a['id']==r['artifactId']
assert digest(archive.read_bytes())==r['archiveSha256']==a['digest'][7:]
with zipfile.ZipFile(archive) as z:
    assert any(digest(z.read(k))==r['dataSha256'] for k in z.namelist())
inventory=runtime_coverage(data)
points=[p for s in data['stations'] for p in s['evses']]
def amount(p):
    if p.get('isFree') is True and p.get('tariffId') is None and p.get('priceMAD') in (None,0):
        return 0
    return None
assert amount({'isFree':False,'priceMAD':0}) is None
assert amount({'isFree':True,'tariffId':'2'}) is None
assert amount({'isFree':True})==0
print('MA',r['sourceRetrievedAt'],len(inventory),len(points),Counter(p['operational_class'] for p in points),
      Counter((p.get('isFree'),p.get('priceMAD')) for p in points), 'free',sum(amount(p)==0 for p in points))
de=load('snapshot-inputs/DE/all.json.gz')
meta=load('snapshot-inputs/DE/manifest.json')
sites={s['id']:s for s in de['sites']}
assert len(sites)==len(de['sites'])==meta['stationCount']
exercise('DE inventory',{k:(s['coordinates'],s['evseIds']) for k,s in sites.items()})
exercise('DE direct',{k:s['pricing']['directCpo'] for k,s in sites.items() if s['pricing']['directCpo']})
print('DE',de['generatedAt'],meta,Counter(x['afir']['matchStatus'] for x in sites.values()))
del de,sites
it=load('runtime/data/v9/italy-static/all.json.gz')
offers=load('runtime/data/v9/italy-offers.json')
ids=Counter(g[0] for s in it for g in s[8])
print('IT',offers['generatedAt'],len(it),sum(ids.values()),len(ids))
for channel in ('directOffers','subscriptionOffers','emspOffers'):
    rows=offers[channel]
    keyed={o['id']:o for o in rows}
    assert len(rows)==len(keyed)
    exercise('IT '+channel,keyed)
    print(channel,Counter('no_scope' if not o.get('evseIds') else 'unique' if all(ids[k]==1 for k in o['evseIds']) else 'unresolved' for o in rows))
