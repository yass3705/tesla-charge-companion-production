"""Qualify native Italy/Germany daily receipts against an exact TCC parent."""
import argparse, csv, gzip, hashlib, io, json, math, re, unicodedata, zipfile
from collections import Counter
from pathlib import Path
from datetime import datetime
from it_de_daily_additions import corrected,current_of,new_it,new_de

def sha(raw): return hashlib.sha256(raw).hexdigest()
def norm(s): return re.sub(r'\W+', '', unicodedata.normalize("NFKC", str(s or "")).casefold())
def read(p): return json.loads(p.read_bytes())
def timestamp(s): return datetime.fromisoformat(s.replace('Z','+00:00'))
def dump(p,x): p.write_text(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n')
def fl(v): return float(str(v).replace(',','.'))
def near(a,b):
    if not all(math.isfinite(x) for x in (*a,*b)): return False
    return math.hypot((a[0]-b[0])*111_195,(a[1]-b[1])*111_195*math.cos(math.radians(a[0]))) <= 20

def archive(p, meta, run, country, expected):
    blob=p.read_bytes()
    if meta['expired'] or meta['size_in_bytes']!=len(blob) or meta['digest']!='sha256:'+sha(blob):
        raise ValueError(f"{country}: archive hash")
    if meta['workflow_run']['id']!=run or meta['workflow_run']['head_branch']!='main':
        raise ValueError(f"{country}: archive lineage")
    if not meta['name'].startswith('daily-'+country+'-'):
        raise ValueError(f"{country}: unexpected artifact name")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=z.namelist()
        if len(set(names))!=len(names) or set(names)!=expected|{'receipt.json'} or sum(z.getinfo(n).file_size for n in names)>100_000_000:
            raise ValueError(f"{country}: archive entries")
        receipt=json.loads(z.read('receipt.json'))
        files={n:z.read(n) for n in expected}
    if (receipt['country']!=country or receipt['run']!=str(run) or receipt['code']!=meta['workflow_run']['head_sha']
            or receipt['publication'] is not False or receipt['tariffUpdates']!=0
            or receipt['files']!={k:sha(v) for k,v in files.items()} or timestamp(receipt['checkedAt'])>timestamp(meta['created_at'])):
        raise ValueError(f"{country}: receipt mismatch")
    return receipt,files

def it(receipt, files, incumbent):
    if receipt['removalsAllowed'] is not False or receipt['sourceSha']!=sha(files['national.json.gz']):
        raise ValueError("IT: receipt policy/hash")
    j=json.loads(gzip.decompress(files['national.json.gz']))
    active=json.loads(files['active.json'])
    missing=set(json.loads(files['missing.json']))
    raw={x['evseId']:x for x in j['evses']}
    if (len(raw)!=len(j['evses']) or (set(raw)&missing) or len(raw)!=receipt['total'] or len(missing)!=receipt['missing']
            or len(raw)+len(missing)!=receipt['expected'] or len(active)!=receipt['dispositions']['active']
            or receipt['mode']!=('partial' if missing else 'complete')):
        raise ValueError("IT: inconsistent inventory")
    for x,s in active.items():
        p=raw[x]
        if p['sourceStatus']!=s or s not in {'AVAILABLE','RESERVED','CHARGING'} or not p['publicationVisible']:
            raise ValueError("IT: incompatible status")
    adj={}
    unique=Counter(x for row in incumbent for c in row[8] for x in (c[6] or [c[0]]))
    for row in incumbent:
        for c in row[8]:
            for k in c[6] or [c[0]]:
                if k not in active or unique[k]!=1:continue
                e=raw[k]
                if row[0]!=e['stationId'] or not norm(e['operator']) or norm(e['operator'])!=norm(row[5]):continue
                if not e['coordinatesWithinItalyBounds'] or not near((row[3],row[4]),e['coordinates']):continue
                found={current_of(p) for p in e['connectors'] if p['standard'] in {'IEC_62196_T2','IEC_62196_T2_COMBO'}
                    and p['maxPowerKw']==c[3] and (p['standard']=='IEC_62196_T2_COMBO')==(current_of(p)=='DC')}
                kind=c[2] if c[2] in found else 'AC' if found=={'AC'} and corrected(c[2],c[3],'AC') else None
                if kind is None:continue
                adj[k]={'stationId':row[0],'kind':kind,'powerKw':c[3],'sourceStatus':active[k],'realtime':e['realTime'] is True,'sourceObservedAt':j['generatedAt']}
    return adj,{'raw':len(raw),'active':len(active),'missing':len(missing),'matched':len(adj)},new_it(j,active,incumbent)

def de(receipt, files, incumbent):
    if receipt['sourceSha']!=sha(files['register.csv']):raise ValueError("DE: raw hash")
    idx=json.loads(files['index.json'])
    allowed=set(idx['ids'])
    if len(allowed)!=receipt['facilities'] or len(set(idx['conflicts']))!=receipt['conflicts'] or (allowed&set(idx['conflicts'])):
        raise ValueError("DE: inconsistent index")
    lines=files['register.csv'].decode('utf-8-sig').splitlines(keepends=True)
    pos=next(i for i,s in enumerate(lines) if s.startswith('Ladeeinrichtungs-ID;Betreiber;') and 'Anzahl Ladepunkte' in s)
    records={}; different=set()
    for r in csv.DictReader(lines[pos:],delimiter=';'):
        k=r['Ladeeinrichtungs-ID']
        if k not in allowed:continue
        if k in records and r!=records[k]:different.add(k)
        records[k]=r
    if set(records)!=allowed or different or sum(int(r['Anzahl Ladepunkte']) for r in records.values())!=receipt['points']:
        raise ValueError("DE: register index mismatch")
    adj={}
    for s in incumbent['sites']:
        refs=s.get('sourceStationIds') or []
        ids=[r.removeprefix('bnetza:') for r in refs]
        if not ids or any(not ref.startswith('bnetza:') for ref in refs) or len(ids)!=len(set(ids)) or any(k not in records for k in ids):continue
        rows=[records[k] for k in ids]
        if any(norm(r['Betreiber'])!=norm(s['operator']) or not norm(s['operator']) for r in rows):continue
        if sum(int(r['Anzahl Ladepunkte']) for r in rows)!=s.get('declaredChargePoints'):continue
        try:
            co=s['coordinates']
            if not all(near((fl(co['latitude']),fl(co['longitude'])),(fl(r['Breitengrad']),fl(r['Längengrad']))) for r in rows):continue
        except (ValueError,TypeError,KeyError):continue
        adj[s['id']]={'equipmentIds':ids,'declaredPoints':s['declaredChargePoints'],'registerDate':receipt['registerDate']}
    return adj,{'facilities':len(records),'points':receipt['points'],'matched':len(adj),'conflicts':receipt['conflicts']},new_de(records,incumbent['sites'])

def main():
    a=argparse.ArgumentParser()
    for p in ['base','work','out']:a.add_argument(p,type=Path)
    a.add_argument('--it',type=int)
    a.add_argument('--de',type=int)
    args=a.parse_args(); work=args.work; base=args.base
    if not(args.it or args.de):a.error('at least one country required')
    pointer=read(base/'current.json');manifest_raw=(base/'data-manifest.json').read_bytes()
    if sha(manifest_raw)!=pointer['manifestSha256']:raise ValueError('parent manifest')
    manifest=json.loads(manifest_raw)
    args.out.mkdir(parents=True,exist_ok=True)
    result={'parent':pointer,'countries':{},'publication':False}
    for code,run,paths,name,func,source in (
       ('IT',args.it,{'quality.md','national.json.gz','active.json','missing.json','quality.json'},'runtime/data/v9/italy-static/all.json.gz',it,'italy-pun'),
       ('DE',args.de,{'register.csv','index.json'},'snapshot-inputs/DE/all.json.gz',de,'germany-production-snapshot')):
        if run is None:continue
        meta=read(work/(code+'.json'))
        receipt, files=archive(work/(code+'.zip'),meta,run,code,paths)
        blob=(base/name).read_bytes()
        if sha(blob)!=manifest['files'][name]:raise ValueError(code+' parent content')
        obs, summary, additions=func(receipt,files,json.loads(gzip.decompress(blob)))
        if not obs:raise ValueError(code+' no confirmed identities')
        p=args.out/(code+'.json')
        dump(p,{'sourceId':source,'parentRevision':pointer['revision'],'sourceSha':receipt['sourceSha'],
                'run':run,'artifactId':meta['id'],'checkedAt':receipt['checkedAt'],
                'registerDate':receipt.get('registerDate'),'mode':receipt.get('mode','complete'),
                'removed':0,'tariffUpdates':0,'observations':obs,'additions':additions})
        result['countries'][code]={'proofSha':sha(p.read_bytes()),'sourceId':source,'run':run,'artifactId':meta['id'],
                                   'sourceSha':receipt['sourceSha'],'checkedAt':receipt['checkedAt'],'counts':{**summary,'newStations':len(additions['newStations']),'existingStationsWithAdditionalEVSE':len(additions.get('addToStation',{})),'held':additions['held']}}
    dump(args.out/'receipt.json',result)
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
