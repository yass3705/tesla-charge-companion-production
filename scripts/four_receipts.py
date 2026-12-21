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

# Evidence supplied by the owner from the start-session screen. No date or
# rounding policy shown. Scope is location 7, physical number 1, Type 2 only.
from decimal import Decimal
def ain_sebaa(stations):
    found=[]
    for s in stations:
        if str(s['locationId'])!='7' or s['name']!='Marjane Ain Sebaa':
            continue
        for p in s['evses']:
            if str(p['identifier'])=='1':
                found.append(p)
    if len(found)!=1:
        return None
    p=found[0]
    if (str(p['id']),str(p['tariffId']),p.get('isFree'),p.get('priceMAD'))!=('15','2',False,None):
        return None
    if [(str(c['id']),c['name']) for c in p['connectors']]!=[('15','Type 2')]:
        return None
    return {'connector':'15','currency':'MAD','durationPerMinute':Decimal('0.50'),
            'idlePerMinute':Decimal('0.50'),'combinedTotal':None,'rankable':False}

def components(rule,charge_minutes,connected_idle_minutes):
    if any(type(n)!=int or n<0 for n in (charge_minutes,connected_idle_minutes)):
        raise ValueError('only whole minutes supported for this rehearsal')
    return (charge_minutes*rule['durationPerMinute'],connected_idle_minutes*rule['idlePerMinute'])

rule=ain_sebaa(data['stations'])
assert rule and rule['combinedTotal'] is None and not rule['rankable']
assert components(rule,30,0)==(15,0) and components(rule,30,10)==(15,5)
assert sum(ain_sebaa([dict(s,evses=[p])]) is not None for s in data['stations'] for p in s['evses'])==1
assert ain_sebaa(data['stations']*2) is None
print('MA evidence: location 7 / EVSE 15 / Type 2 only, 44 excluded, duration and idle tested separately')

# Compare the precise GitHub objects, separately from any claim of recency.
import subprocess
source='3de014393324c15ed3a97826ebb25fd89197de07'
def fetch(repo,ref,path):
    url='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-'+repo+'/'+ref+'/'+path
    return subprocess.check_output(['curl','--retry','2','-fsS',url])
def lab(path):
    return fetch('data-lab',source,'data/'+path)
def live(path):
    b=fetch('production',os.environ['PIN'],path)
    assert digest(b)==files[path]
    return b
bundle='italy/validated_runtime/'
proof=json.loads(lab(bundle+'bundle.json'))
assert proof['mode']=='preserved_validated_v9_runtime'
for name in ['italy-static/all.json.gz','italy-static/manifest.json','italy-offers.json']:
    b=lab(bundle+name+('.gz' if name.endswith('offers.json') else ''))
    if name.endswith('offers.json'):
        assert digest(b)==proof['compressedOffersSha256']
        b=gzip.decompress(b)
    assert digest(b)==files['runtime/data/v9/'+name]
    print('IT preserved file exact',name,digest(b))
assert digest(lab('national/germany_non_tesla_catalog_staging_direct_cpo.json.gz'))==files['snapshot-inputs/DE/all.json.gz']
def index(d):
    result={}
    for s in d['locations']:
        assert s['country']=='DE' and s['cpoIdentifier']=='IONITY_CPO'
        for c in s['connectors']:
            key=s['uuid'],c['uuid']
            assert key not in result
            result[key]=({k:s[k] for k in ('locationId','address','latitude','longitude','cpoIdentifier')},c)
    return result
name='ionity_direct_stations_germany.json.gz'
old,new=[json.loads(gzip.decompress(b)) for b in (live('snapshot-inputs/DE/direct/'+name),lab('national/'+name))]
o,n=index(old),index(new)
delta={k for k in o.keys()&n.keys() if o[k]!=n[k]}
cost=Counter((o[k][1]['pricePerKwhEur'],n[k][1]['pricePerKwhEur']) for k in delta)
assert not o.keys()-n.keys() and len(n.keys()-o.keys())==1
assert gate(o,n,True)[0] is o
print('DE IONITY',old['generatedAt'],new['generatedAt'],len(o),len(n),'changed',len(delta),'prices',cost,'held',len(o))
