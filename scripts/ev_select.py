"""Offline, additive replacement of strictly identical scope. No live writer."""
from pathlib import Path
import re,gzip,hashlib,json,collections,datetime,copy
live=Path('live')
prefix='snapshot-inputs/FR/platforms/electroverse/'
def sha(b):return hashlib.sha256(b).hexdigest()
def get(path):
    b=path.read_bytes()
    if path.is_relative_to(live):assert sha(b)==catalogue['files'][str(path.relative_to(live))]
    return json.loads(gzip.decompress(b) if path.suffix=='.gz' else b)
pointer=json.loads((live/'current.json').read_bytes())
blob=(live/'data-manifest.json').read_bytes()
assert sha(blob)==pointer['manifestSha256']
catalogue=json.loads(blob)
def offers(folder):
    for t in get(folder/'manifest.json')['tiles']:
        p=folder/t['file']
        assert sha(p.read_bytes())==t['sha256']
        yield from get(p)['emspOffers']
def stamp(v):return datetime.datetime.fromisoformat(v.replace('Z','+00:00'))
def terms(o):
    p=copy.deepcopy(o['pricing'])
    for r in p.get('rules',[]):
        kwh=r.pop('pricePerKwh',None)
        if type(kwh) not in (int,float) or not 0<kwh<float('inf'):return None
    return p if p.get('rules') else None
def scope(o):
    m=o['metadata']
    return [o['evseIds'],o['provider'],o['countries'],o['currency'],o['verifiedScope'],m.get('physicalReference'),m.get('electroverseLocationPk'),m.get('electroverseEvsePk'),m.get('connectorPks')]
groups=get(Path('groups.json'))
source=collections.defaultdict(list)
for r in offers(Path('compiled')):source[r['id']].append(r)
base=list(offers(live/prefix))
freq=collections.Counter(o['id'] for o in base)
def norm(s):return re.sub(r'[ *-]','',s.upper()) if isinstance(s,str) and re.fullmatch(r'[A-Za-z0-9 *-]+',s) else ''
from ev_prep_guard import fresh, require
import shutil
if not __debug__: raise RuntimeError("optimized execution unsupported")
# SHA256 of normalized IRVE site and provider location, loss probe 50609485923.
denied=set(["363433fc98dfb7e1bdeb39e50c22d20222b6b01e421f65df6d8882aa3ba8c563","872a07f2562e045d6086612ba38e94cf09a7fc0c251ec118f93ed8ce9e0b8829","65440f2126cfe98a0652b9c2f12243a2eb8e3b3c55ef526c404eac3455d5cea5","bc756f66406f05967349b3396ef78676659b9f614fdb9760343f27d868cefd15","a2d0ec212358ada532f692ae7866a6bc5e615ffb41046a242a33a3fd86c406ea","1b295e0ed4aeb8c11aa385da4870d38c4457d319465b535e4feda780a1f4e7b3"])
now=datetime.datetime.now(datetime.timezone.utc)
checks=get(Path('state/pending/state/data/electroverse/tariff_cache/checked-at.json'))['checkedAt']
locations=collections.Counter(norm(k) for rows in source.values() for o in rows for k in o['evseIds'])
occupancy=collections.Counter(norm(k) for b in base for k in b['evseIds'])
import math
rawroot=Path('state/pending/state/data/electroverse')
linked={str(r['electroverseLocationPk']):r for r in get(rawroot/'irve_location_mapping.json')['mappings']}
raw={}
for path in (rawroot/'tariff_cache').glob('shard-*.json'):
    for k,v in get(path)['stations'].items():
        for e in v['tariff']['evses']:
            raw[(k,str(e.get('pk')))]=e
irve=collections.defaultdict(list)
for row in get(live/'runtime/data/v9/france-static/all.json.gz'):
    for g in row[8]:
        for k in g[6]:irve[norm(k)].append((row,g,k))
def gate(b):
    key=norm(b['evseIds'][0])
    if len(irve[key])!=1 or locations[key]!=1:return 'collision'
    row,g,k=irve[key][0]
    m=b['metadata']
    loc=m['electroverseLocationPk']
    site=linked[loc]
    if norm(row[0])!=norm(site['irveStationId']):return 'station'
    op=site['irve'].get('operator')
    if not op or op.casefold() not in [str(x).casefold() for x in (row[5],row[10])] or not site['electroverse'].get('operatorId'):return 'operator'
    geo=site['electroverse']
    if not geo.get('lat') or not geo.get('lon') or math.hypot((geo['lat']-row[3])*111320,(geo['lon']-row[4])*111320*math.cos(math.radians(row[3])))>15:return 'distance'
    e=raw.get((loc,str(m['electroverseEvsePk'])))
    if not e or norm(e.get('physicalReference'))!=key or not e.get('connectors'):return 'physical'
    for c in e['connectors']:
        if c.get('pk') not in m['connectorPks'] or c.get('isChargingFree') is not False:return 'contract'
        t=(c.get('standard') or {}).get('name')
        if not ((t=='IEC_62196_T2' and g[2]=='AC' and 'Type 2' in g[1]) or (t=='IEC_62196_T2_COMBO' and g[2]=='DC' and 'CCS' in g[1])):return 'type'
        if not c.get('kilowatts') or c['kilowatts']!=g[3]:return 'power'
    return 'pass'
selected={}
sites=collections.defaultdict(set)
related={}
reserved=set()
samples=[]
completed={}
for group in groups['groups']:
    for loc in group['ids']:
        require(loc not in completed,'duplicate group member')
        completed[loc]=group['offset']
for b in base:
    m=b['metadata']
    loc=m.get('electroverseLocationPk')
    if loc not in completed or freq[b['id']]!=1 or len(source[b['id']])!=1:continue
    a=source[b['id']][0]
    n=a['metadata']
    if (scope(a)!=scope(b) or a['currency']!='EUR' or a['countries']!=['FR']
        or a['provider']!='Electroverse' or a['verifiedScope']!='exact_evse'
        or not n.get('connectorPks') or None in n['connectorPks'] or len(a['evseIds'])!=1
        or not m.get('verified') or m.get('incompletePricingReason')):continue
    key=norm(a['evseIds'][0])
    if not key.startswith('FR') or occupancy[key]!=1 or gate(a)!='pass':continue
    row,g,k=irve[key][0]
    sites[(row[3],row[4])].update(g[6])
    if denied.intersection((sha(norm(row[0]).encode()),sha(loc.encode()))):
        reserved.update(g[6])
        continue
    checked=checks.get(loc)
    if not fresh(checked,now) or not n.get('fetchedAt') or not m.get('fetchedAt'):continue
    if not stamp(m['fetchedAt'])<stamp(n['fetchedAt'])<=stamp(checked):continue
    if m.get('checkedAt') and stamp(m['checkedAt'])>=stamp(checked):continue
    if a['pricing']==b['pricing'] or not terms(a) or terms(a)!=terms(b):continue
    meta={**m,'tariffHash':n['tariffHash'],'checkedAt':checked,'fetchedAt':n['fetchedAt'],
          'sourceRun':groups['run'],'sourceArtifact':groups['artifact'],'groupOffset':completed[loc]}
    candidate={**b,'metadata':meta,'pricing':a['pricing']}
    related[k]=set(g[6])
    selected[b['id']]=k
    samples.append([b,candidate])
# A rendered power group can share evaluation across its PDCs. Do not
# change even one member when any sibling is outside the verified set.
original=set(selected.values())
complete={k for k in original if related[k]<=original}
held_sites={coords for coords,keys in sites.items() if keys & (original-complete)}
selected={i:k for i,k in selected.items() if k in complete}
samples=[(a,b) for a,b in samples if b['id'] in selected]
print('PARTIAL_GROUP_HOLD',len(original)-len(complete),len(held_sites))
require(samples and len(set(selected.values()))==len(samples),'empty or ambiguous delta')
allow={b['id']:b for _,b in samples}
Path('quotes.json').write_text(json.dumps(samples))
Path('controls.json').write_text(json.dumps([[*coords,sorted(keys)] for coords,keys in sites.items()
        if (coords in held_sites or keys & reserved) and not keys & complete]))
Path('sites.json').write_text(json.dumps([[*coords,sorted(keys)] for coords,keys in sites.items()]))
Path('allow.json').write_text(json.dumps(list(selected.values())))
ctrl=Path('qualified')/prefix
shutil.copytree(live/prefix,ctrl)
manifest=get(ctrl/'manifest.json')
for tile in manifest['tiles']:
    p=ctrl/tile['file']
    payload=get(p)
    if not any(o['id'] in allow for o in payload['emspOffers']):continue
    payload['emspOffers']=[allow.get(o['id'],o) for o in payload['emspOffers']]
    p.write_bytes(gzip.compress(json.dumps(payload).encode(),mtime=0))
    tile['sha256']=sha(p.read_bytes())
(ctrl/'manifest.json').write_text(json.dumps(manifest))

assert list(offers(ctrl))==[allow.get(b['id'],b) for b in base]
print('SCOPE',len(base),len(samples),len(sites))
