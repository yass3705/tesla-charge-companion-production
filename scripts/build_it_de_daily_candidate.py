"""Build a non-publishing candidate using reviewed, byte-bound native observations."""
import argparse, gzip, hashlib, json
from pathlib import Path

IT='runtime/data/v9/italy-static/'
DE='snapshot-inputs/DE/'
def digest(b):return hashlib.sha256(b).hexdigest()
def encode(x):return (json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n').encode()
def main():
 p=argparse.ArgumentParser()
 for k in ('base','proof','out'):p.add_argument(k,type=Path)
 a=p.parse_args()
 parent=json.loads((a.base/'current.json').read_bytes())
 raw=(a.base/'data-manifest.json').read_bytes()
 if digest(raw)!=parent['manifestSha256']:raise ValueError('parent')
 m=json.loads(raw);old=m['files'].copy()
 proof=json.loads((a.proof/'receipt.json').read_bytes())
 if proof['publication'] is not False or proof['parent']!=parent:raise ValueError('proof parent')
 def read(k):
  b=(a.base/k).read_bytes()
  if digest(b)!=old[k]:raise ValueError('parent byte mismatch '+k)
  return json.loads(gzip.decompress(b) if k.endswith('.gz') else b)
 def write(k,x):
  b=encode(x)
  if k.endswith('.gz'):b=gzip.compress(b,mtime=0)
  p=a.out/k;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);m['files'][k]=digest(b)
  return digest(b),len(b)
 result={}
 for c,root in [('IT',IT),('DE',DE)]:
  b=(a.proof/(c+'.json')).read_bytes()
  if digest(b)!=proof['countries'][c]['proofSha']:raise ValueError('proof bytes '+c)
  j=json.loads(b);obs=j['observations'];seen=set()
  for k in ('sourceId','run','artifactId','sourceSha','checkedAt'):
   if j[k]!=proof['countries'][c][k]:raise ValueError('proof origin '+c)
  if j['parentRevision']!=parent['revision'] or j['removed'] or j['tariffUpdates']:raise ValueError('proof scope '+c)
  source={k:j[k] for k in ('sourceId','run','artifactId','sourceSha','checkedAt','registerDate','mode')}
  def patch(rows, aggregate):
   modified=0
   for s in rows:
    if c=='IT':
     before=json.dumps(s,sort_keys=True)
     restore=[]
     for g in s[8]:
      keys=[k for k in (g[6] or [g[0]]) if k in obs]
      if not keys:continue
      if len(g)!=7 or any((obs[k]['stationId'],obs[k]['kind'],obs[k]['powerKw'])!=(s[0],g[2],g[3]) for k in keys):
       raise ValueError('uncertain EVSE binding')
      g.append({'origin':source,'evses':{k:obs[k] for k in keys}});restore.append(g)
      if aggregate:
       if seen.intersection(keys):raise ValueError('duplicate evidence')
       seen.update(keys)
      modified+=len(keys)
     for g in restore:g.pop()
     if json.dumps(s,sort_keys=True)!=before:raise ValueError('IT projection mutated')
     for g in restore:
      keys=[k for k in (g[6] or [g[0]]) if k in obs]
      g.append({'origin':source,'evses':{k:obs[k] for k in keys}})
    else:
     key=s['id']
     if key not in obs:continue
     if 'nationalObservation' in s or ['bnetza:'+x for x in obs[key]['equipmentIds']]!=s['sourceStationIds'] or obs[key]['declaredPoints']!=s['declaredChargePoints']:
      raise ValueError('uncertain DE binding')
     s['nationalObservation']={'origin':source,**obs[key]};modified+=1
     if aggregate:
      if key in seen:raise ValueError('duplicate planned evidence')
      seen.add(key)
   return modified
  mp=root+('manifest.json' if c=='IT' else 'tiles/manifest.json')
  tm=read(mp)
  all_path=root+(tm['allFile'] if c=='IT' else 'all.json.gz')
  all_data=read(all_path);n=patch(all_data if c=='IT' else all_data['sites'],True)
  if n!=len(obs) or seen!=set(obs):raise ValueError('candidate missing qualified keys')
  ds,_=write(all_path,all_data)
  if c=='IT':tm['allSha256']=ds
  changed=0
  for t in tm['tiles']:
   k=root+('' if c=='IT' else 'tiles/')+t['file']
   rows=read(k); n=patch(rows,False)
   if n:
    ds,size=write(k,rows);t['sha256']=ds
    if 'bytes' in t:t['bytes']=size
    changed+=1
  write(mp,tm)
  result[c]={'observationCount':len(obs),'modifiedTiles':changed,'source':source}
 changed={k for k in old if m['files'][k]!=old[k]}
 if not changed or any(not(k.startswith(IT) or k==DE+'all.json.gz' or k.startswith(DE+'tiles/')) for k in changed) or m['files'].keys()!=old.keys():
  raise ValueError('candidate leaked')
 p=a.out/'data-manifest.json';p.write_bytes(encode(m))
 (a.out/'current.json').write_bytes(encode({**parent,'manifestSha256':digest(p.read_bytes())}))
 (a.out/'candidate-proof.json').write_bytes(encode({'parent':parent,'observations':result,'changed':sorted(changed),'publication':False}))
 print(json.dumps(result,indent=2))
if __name__=='__main__':main()
