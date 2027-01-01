"""Build a non-publishing candidate using reviewed, byte-bound native observations."""
import argparse, gzip, hashlib, json, math
from pathlib import Path
from it_de_daily_additions import corrected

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
  if c not in proof['countries']:continue
  b=(a.proof/(c+'.json')).read_bytes()
  if digest(b)!=proof['countries'][c]['proofSha']:raise ValueError('proof bytes '+c)
  j=json.loads(b);obs=j['observations'];seen=set();full={}
  for k in ('sourceId','run','artifactId','sourceSha','checkedAt'):
   if j[k]!=proof['countries'][c][k]:raise ValueError('proof origin '+c)
  if j['parentRevision']!=parent['revision'] or j['removed'] or j['tariffUpdates']:raise ValueError('proof scope '+c)
  additions=j['additions']; extra=additions.get('addToStation',{}); new=additions['newStations']
  source={k:j[k] for k in ('sourceId','run','artifactId','sourceSha','checkedAt','registerDate','mode')}
  def patch(rows, aggregate):
   modified=0
   for s in rows:
    if c=='IT':
     for g in s[8]:
      keys=[k for k in (g[6] or [g[0]]) if k in obs]
      if not keys:continue
      kinds={obs[k]['kind'] for k in keys}
      if len(g) not in (7,8) or len(kinds)!=1 or any((obs[k]['stationId'],obs[k]['powerKw'])!=(s[0],g[3]) for k in keys):
       raise ValueError('uncertain EVSE binding')
      if g[2] not in kinds:
       # The group has one current: it only changes when every code of it was read.
       if not corrected(g[2],g[3],*kinds) or len(keys)!=len(g[6] or [g[0]]):raise ValueError('uncertain EVSE binding')
       g[2]='AC'
      restoration=g[7] if len(g)==8 else None
      if restoration is not None and restoration.get('origin',{}).get('sourceId')!='italy-pun':raise ValueError('unowned IT metadata')
      prior={} if restoration is None else restoration['evses']
      next_obs={'origin':source,'evses':{**prior,**{k:{**obs[k],'origin':source} for k in keys}}}
      if restoration is None:g.append(next_obs)
      else:g[7]=next_obs
      if aggregate:
       if seen.intersection(keys):raise ValueError('duplicate evidence')
       seen.update(keys)
      modified+=len(keys)
    else:
     key=s['id']
     if key not in obs:continue
     # The map tiles leave out the points without a price that their operator reports out of order (stage_germany_national.usable).
     # The full list, checked first, still holds them: a tile may only differ by exactly those absent points.
     declared,listed=s['declaredChargePoints'],set(s.get('evseIds') or [])
     if aggregate:full[key]=(declared,listed)
     elif listed!=full[key][1]:
      hidden=full[key][1]-listed
      if listed-full[key][1] or declared!=max(0,(full[key][0] or len(full[key][1]))-len(hidden)):raise ValueError('uncertain DE tile')
      declared=full[key][0]
     if (s.get('nationalObservation') and s['nationalObservation'].get('origin',{}).get('sourceId')!=source['sourceId']) or ['bnetza:'+x for x in obs[key]['equipmentIds']]!=s['sourceStationIds'] or obs[key]['declaredPoints']!=declared:
      raise ValueError('uncertain DE binding')
     s['nationalObservation']={'origin':source,**obs[key]};modified+=1
     if aggregate:
      if key in seen:raise ValueError('duplicate planned evidence')
      seen.add(key)
   return modified
  mp=root+('manifest.json' if c=='IT' else 'tiles/manifest.json')
  tm=read(mp)
  all_path=root+(tm['allFile'] if c=='IT' else 'all.json.gz')
  all_data=read(all_path)
  all_rows=all_data if c=='IT' else all_data['sites']
  n=patch(all_rows,True)
  members={row[0] if c=='IT' else row['id'] for row in all_rows}
  if len(members)!=len(all_rows) or not set(extra)<=members or any((row[0] if c=='IT' else row['id']) in members for row in new):
   raise ValueError('candidate identity collision')
  def annotate_new(g):
   if len(g)!=7:raise ValueError('unexpected new EVSE metadata')
   k=g[0]; p=additions['newObservations'][k]
   g.append({'origin':source,'evses':{k:{**p,'origin':source}}})
   return g
  def add_to_existing(rows):
   count=0
   if c=='IT':
    for row in rows:
     adds=extra.get(row[0],[])
     for g in adds:
      if len(g)!=7 or g[5] or any(g[0]==x[0] for x in row[8]):raise ValueError('candidate invalid addition')
     row[8].extend(annotate_new(list(g)) for g in adds);row[6]+=len(adds);count+=len(adds)
   return count
  added_existing=add_to_existing(all_rows)
  if c=='IT':
   for s in new:s[8]=[annotate_new(g) for g in s[8]]
  else:
   for s in new:s['nationalObservation']={'origin':source,'equipmentIds':[x.removeprefix('bnetza:') for x in s['sourceStationIds']],'declaredPoints':s['declaredChargePoints'],'registerDate':source['registerDate']}
  all_rows.extend(new)
  if c=='DE':
   all_data['stats']['siteCount']=len(all_rows)
  sizesize=float(tm['tileSizeDegrees']) if c=='DE' else 1.0
  extras={}
  for row in new:
   lat,lon=(row[3],row[4]) if c=='IT' else (row['coordinates']['latitude'],row['coordinates']['longitude'])
   y,x=math.floor(lat/sizesize),math.floor(lon/sizesize)
   name=('tile_' if c=='IT' else 't_')+str(y)+'_'+str(x)+'.json.gz'
   extras.setdefault(name,[]).append(row)
  if c=='IT':tm['stationCount']=len(all_rows)
  else:
   tm['stationCount']=len(all_rows);tm['tiledStationCount']+=len(new)
  if n!=len(obs) or seen!=set(obs):raise ValueError('candidate missing qualified keys')
  ds,_=write(all_path,all_data)
  if c=='IT':tm['allSha256']=ds
  changed=0
  for t in tm['tiles']:
   k=root+('' if c=='IT' else 'tiles/')+t['file']
   rows=read(k); n=patch(rows,False)+add_to_existing(rows)
   pending=extras.pop(t['file'],[]); rows.extend(pending)
   if n or pending:
    ds,size=write(k,rows);t['sha256']=ds
    if 'bytes' in t:t['bytes']=size
    t['count']=len(rows)
    if c=='IT' and pending:
     for prop,i,fn in [('minLat',3,min),('maxLat',3,max),('minLon',4,min),('maxLon',4,max)]:t[prop]=fn(r[i] for r in rows)
    changed+=1
  for file,rows in sorted(extras.items()):
   k=root+('' if c=='IT' else 'tiles/')+file
   if k in old:raise ValueError('unplanned existing tile')
   ds,size=write(k,rows)
   if c=='IT':
    t={'file':file,'count':len(rows),'sha256':ds}
    for prop,i,fn in [('minLat',3,min),('maxLat',3,max),('minLon',4,min),('maxLon',4,max)]:t[prop]=fn(r[i] for r in rows)
   else:
    stem=file.removesuffix('.json.gz')
    y,x=map(int,stem.split('_')[1:])
    t={'id':stem,'file':file,'count':len(rows),'sha256':ds,'bytes':size,
       'minLat':y*sizesize,'maxLat':(y+1)*sizesize,'minLon':x*sizesize,'maxLon':(x+1)*sizesize}
   tm['tiles'].append(t);changed+=1
  if c=='DE':tm['tileCount']=len(tm['tiles'])
  write(mp,tm)
  result[c]={'observationCount':len(obs),'modifiedTiles':changed,'source':source,'newStations':len(new),'addedExistingEVSE':added_existing,'held':additions['held']}
 changed={k for k in m['files'] if m['files'][k]!=old.get(k)}
 if not changed or any(not(k.startswith(IT) or k==DE+'all.json.gz' or k.startswith(DE+'tiles/')) for k in changed) or not old.keys()<=m['files'].keys():
  raise ValueError('candidate leaked')
 p=a.out/'data-manifest.json';p.write_bytes(encode(m))
 (a.out/'current.json').write_bytes(encode({**parent,'manifestSha256':digest(p.read_bytes())}))
 (a.out/'candidate-proof.json').write_bytes(encode({'parent':parent,'observations':result,'changed':sorted(changed),'publication':False}))
 print(json.dumps(result,indent=2))
if __name__=='__main__':main()
