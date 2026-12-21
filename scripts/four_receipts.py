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

country=os.environ['COUNTRY']
result={'base':os.environ['PIN'],'country':country,'publish':False,'removed':[]}
def exercise(label,rows):
    assert rows
    print(label,len(rows))

if country=='MA':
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

    assert all(p.get('isFree') is False and p.get('priceMAD') is None for p in points)
    print('MA',r['sourceRetrievedAt'],len(inventory),len(points),Counter(p['operational_class'] for p in points),
          'tariff references',Counter(str(p.get('tariffId')) for p in points))
    result.update(receipt=r['dataSha256'],location='7',rule=rule,source='owner app observation, date unknown',
                  otherPrices='unknown',freeOffers=[],confirmedExceptions=[])

if country=='IT':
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

    def classify(old,new):
        updates={}
        held=Counter()
        for key,profiles in old.items():
            other=new.get(key,[])
            if not other: held['absent']+=1
            elif len(other)!=1 or len(profiles)!=1: held['ambiguous']+=1
            elif profiles[0][0]!=other[0][0]: held['station']+=1
            elif profiles[0][1:]!=other[0][1:]: held['connector_or_power']+=1
            else: updates[key]=other[0]
        return updates,held

    def profiles(rows):
        out={}
        for s in rows:
            for g in s[8]:
                out.setdefault(g[0],[]).append((s[0],g[2],g[3]))
        return out
    base=profiles(it)
    stored=profiles(json.loads(gzip.decompress(lab(bundle+'italy-static/all.json.gz'))))
    matched,held=classify(base,stored)
    assert len(matched)==len(base) and not held
    # Adversarial fixture only. Absent and changed keys do not remove the others.
    sample={k:[('A','AC',22)] for k in 'abcd'}
    probe=dict(sample,b=[('B','AC',22)],c=[('A','AC',11)],e=[('A','AC',22)])
    del probe['d']
    ok,reasons=classify(sample,probe)
    assert set(ok)=={'a'} and reasons=={'absent':1,'station':1,'connector_or_power':1}
    result.update(mode='preserved only',source=source,offersDigest=proof['sourceOffersSha256'],
                  verifiedExisting=len(matched),newObservations=[],newPunReceipt=None)

if country=='DE':
    de=load('snapshot-inputs/DE/all.json.gz')
    meta=load('snapshot-inputs/DE/manifest.json')
    sites={s['id']:s for s in de['sites']}
    assert len(sites)==len(de['sites'])==meta['stationCount']
    exercise('DE inventory',{k:(s['coordinates'],s['evseIds']) for k,s in sites.items()})
    exercise('DE direct',{k:s['pricing']['directCpo'] for k,s in sites.items() if s['pricing']['directCpo']})
    print('DE',de['generatedAt'],meta,Counter(x['afir']['matchStatus'] for x in sites.values()))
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

    def plan(before,after):
        accepted={}
        for k,v in after.items():
            site,c=v
            price=c.get('pricePerKwhEur')
            if not isinstance(price,(float,int)) or isinstance(price,bool) or not 0<price<float('inf'):
                continue
            if not all(k) or not c.get('physicalReference') or c.get('powerKw',0)<=0:
                continue
            if k in before:
                prior=before[k]
                if prior==v or prior[0]!=site or dict(prior[1],pricePerKwhEur=price)!=c:continue
            else:
                peers=[x for i,x in before.items() if i[0]==k[0]]
                if not peers or any(x[0]!=site or x[1]['physicalReference']==c['physicalReference'] or
                                    x[1]['number']==c['number'] for x in peers): continue
                if any(i[1]==k[1] for i in before):continue
                if c['type']!='CCS' or c['kind']!='DC':continue
            if sum(i[1]==k[1] for i in after)!=1:continue
            if sum(i[0]==k[0] and (x[1]['physicalReference']==c['physicalReference'] or
                   x[1]['number']==c['number']) for i,x in after.items())!=1:continue
            accepted[k]=v
        return accepted
    assert new['generatedAt']>old['generatedAt']
    patch=plan(o,n)
    out={**o,**patch}
    assert not o.keys()-out.keys() and not plan(out,n)
    assert set(patch)==delta|(n.keys()-o.keys())
    assert all(out[k]==o[k] for k in o.keys()-patch.keys())
    # Removing an unrelated site cannot suppress proven changes or delete a prior offer.
    unchanged=next(iter(o.keys()-patch.keys()))
    subset=dict(n)
    del subset[unchanged]
    assert plan(o,subset)==patch
    for k,(site,c) in patch.items():
        assert not plan(o,{k:(site,dict(c,pricePerKwhEur=0))})
        assert not plan(o,{k:(dict(site,address='contradiction'),c)})
    result.update(source=source,observed=new['generatedAt'],prior=len(o),after=len(out),
                  changes=[dict(location=k[0],connector=k[1],station=v[0],details=v[1],
                            previous=o[k][1]['pricePerKwhEur'] if k in o else None) for k,v in patch.items()])
    print('DE delta',len(o),len(out),len(patch),cost)

if country!='CH':
    (root/(country+'.json')).write_text(json.dumps(result,default=str,sort_keys=True))
