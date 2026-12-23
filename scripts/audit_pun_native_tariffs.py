import json,gzip,io,zipfile,sys,collections
from stage_v9_collection import api,download,sha
A=17657427455; R=51321075774; H='f6809061af06b9c029895b6c3c6eaadef65382335b467cfd21c865179adff473'
a=api('/artifacts/'+str(A));r=api('/runs/'+str(R))
assert a['digest']=='sha256:'+H and a['workflow_run']['id']==R and a['expired'] is False
assert r['status']=='completed' and r['head_branch']=='main' and r['head_sha']=='4e8133a579cc57d456a344230723e9cca354a03d'
raw=download(A);assert sha(raw)==H
counts=collections.Counter(); shapes=collections.Counter(); vals=collections.Counter(); types=collections.Counter(); examples={}; rootkeys={}
def visit(v,path=''):
 if isinstance(v,dict):
  for k,val in v.items():
   if 'tariff' in k.lower() and 'pun' in k.lower():
    counts[k]+=1
    shapes[(k,type(val).__name__)]+=1
    if isinstance(val,dict):
     for kk,vv in val.items():
      types[(kk,type(vv).__name__)]+=1
      if isinstance(vv,(str,int,float,type(None),bool)) and (not isinstance(vv,str) or len(vv)<40):vals[(kk,str(vv))]+=1
     if val and len(examples)<10:
      sig=str(sorted(val))
      examples.setdefault(sig,{str(kk):vv for kk,vv in val.items() if isinstance(vv,(int,float,type(None),bool)) or isinstance(vv,str) and len(vv)<40})
    elif isinstance(val,list):
     for item in val:
      if isinstance(item,dict):
       for kk,vv in item.items():
        types[(kk,type(vv).__name__)]+=1
        if isinstance(vv,(str,int,float,type(None),bool)) and (not isinstance(vv,str) or len(vv)<40):vals[(kk,str(vv))]+=1
       if len(examples)<10:
        examples.setdefault(str(sorted(item)),{str(kk):vv for kk,vv in item.items() if isinstance(vv,(int,float,type(None),bool)) or isinstance(vv,str) and len(vv)<40})
   if isinstance(val,(dict,list)):visit(val,path+'/'+k)
 elif isinstance(v,list):
  for val in v:visit(val,path)
with zipfile.ZipFile(io.BytesIO(raw)) as z:
 assert z.testzip() is None
 for name in z.namelist():
  print('archive_member',name,z.getinfo(name).file_size)
  if not(name.endswith('.json') or name.endswith('.json.gz')):continue
  b=z.read(name)
  if name.endswith('.gz'):b=gzip.decompress(b)
  v=json.loads(b);print('root_keys',name,list(v)[:20] if isinstance(v,dict) else 'list',len(v))
  visit(v)
print(json.dumps({'tariffFields':list(counts.items()),'fieldShapes':list(shapes.items()),'componentTypes':list(types.items()),'mostCommonValues':vals.most_common(80),'examples':examples},ensure_ascii=False))

with zipfile.ZipFile(io.BytesIO(raw)) as z:
 d=json.loads(gzip.decompress(z.read('national.json.gz')))
 ev=d['evses'];ev=list(ev.values()) if isinstance(ev,dict) else ev
 print('COUNTS',json.dumps(d['counts']), 'POLICY',json.dumps(d['tariffPolicy']))
 print('EVSE_KEYS',list(ev[0]))
 nested=collections.Counter(); examples={}; block=0; numeric=0; sample_by_profile={}
 def leaves(v,p):
  if isinstance(v,dict):
   for k,x in v.items():leaves(x,p+'.'+k)
  elif isinstance(v,list):
   for x in v:leaves(x,p+'[]')
  else:
   nested[(p,type(v).__name__,str(v)[:70])]+=1
 for e in ev:
  t=e.get('rawPunTariffsDetails')
  if not t:continue
  block+=1
  if e.get('punTariffNumericValuePresent'):numeric+=1
  for k,v in t.items():
   leaves(v,k)
   if v:
    sig=(k,str(sorted(v)) if isinstance(v,dict) else str(type(v)))
    if str(sig) not in examples:
     examples[str(sig)]=v
  for k in ('operator','operatorName','kind','connectorType','powerKw','status','operationalState','publicationStatus'):
   if k in e:sample_by_profile[k]=e[k]
 print('EVSE_ONLY',len(ev),block,numeric,'EXAMPLES',json.dumps(examples,ensure_ascii=False)[:10000], 'PROFILES',json.dumps(sample_by_profile))
 print('LEAF_COUNTS',json.dumps(nested.most_common(100),ensure_ascii=False))

 stations=d['stations'];stations=list(stations.values()) if isinstance(stations,dict) else stations
 byid={str(s.get('stationId',s.get('id'))):s for s in stations}
 print('STATION_KEYS',list(stations[0]))
 samples={}
 active_counts=collections.Counter()
 for e in ev:
  if e.get('operationalState')!='operational' or not e.get('publicationVisible') or not e.get('coordinatesWithinItalyBounds'):continue
  t=e.get('rawPunTariffsDetails') or {}
  keys=[k for k,v in t.items() if isinstance(v,dict) and isinstance(v.get('energy'),(int,float))]
  for k in keys:
   v=t[k];active_counts[k]+=1
   cat=k+(' with other fee' if any(isinstance(v.get(x),(int,float)) and v[x]>0 for x in ('parking','time','activation')) else ' energy only')
   if cat in samples:continue
   st=byid.get(str(e.get('stationId')),{})
   samples[cat]={'station':{x:st.get(x) for x in ('stationId','id','name','address','city','municipality','coordinates','operator')},'evse':{x:e.get(x) for x in ('evseId','stationId','operator','coordinates','maxPowerKw','connectors','operationalState')},'tariff':v}
 print('ACTIVE_ENERGY_COUNTS',json.dumps(active_counts),'PUBLIC_EVSE_SAMPLES',json.dumps(samples,ensure_ascii=False)[:18000])

from stage_v9_collection import candidates
from stage_bump_native import source_archive,raw_points,by_evse
a=next(candidates([api('/artifacts/16342698483')],'FR:bump_tariffs',lambda r:api('/runs/'+str(r))))
bump,new,rec=source_archive(a)
p=raw_points(bump)
print('BUMP_ZERO_SOURCE',rec['sourceRetrievedAt'])
zero=collections.Counter(); examples={}
for k,(code,o) in by_evse(new).items():
 pr=o['pricing'];rr=pr.get('rules',[])
 if len(rr)==1 and set(rr[0])=={'currency','end','scope','sessionFeeEur','start'} and rr[0]['sessionFeeEur']==0:
  st,pt=p[k];zero[str(pt.get('tariffId',pt.get('tariffIds')))]+=1
  if len(examples)<5 or pt.get('tariffId')=='7aad8781-381c-dcab-6995-5ea3efc51ab4' or k in {'FRBMPEBMP0640','FRBMPEBMP0644','FRBMPEBMP9076'}:examples[k]={'station':{x:st.get(x) for x in ('stationId','name','address','latitude','longitude')},'rawPoint':pt}
print('BUMP_ZERO_COUNT',json.dumps(zero),'RAW_POINTS',json.dumps(examples,ensure_ascii=False)[:24000])
