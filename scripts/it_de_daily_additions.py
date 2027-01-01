"""Conservative additive candidates for daily national inventories; no tariff transfer."""
from collections import Counter, defaultdict
from datetime import datetime
import math, re, unicodedata

def num(v):
 try:
  f=float(str(v).replace(',','.'))
  return f if math.isfinite(f) else None
 except (ValueError,TypeError):return None
SLOW=22.5
def current_of(c):
 """Current of one register plug. It calls many 22 kW Type 2 sockets "DC" (15 743 of 15 747 are AC for the roaming supplier):
 below this power a Type 2 socket, which is not a Combo, only gives alternating current."""
 current=str(c.get('powerType') or '');power=num(c.get('maxPowerKw'))
 if current=='DC':return 'AC' if c.get('standard')=='IEC_62196_T2' and power and 0<power<=SLOW else 'DC'
 return 'AC' if current.startswith('AC') else None
def corrected(kind,power,now):
 """The only change of current that a served point may have."""
 return kind=='DC' and now=='AC' and 0<power<=SLOW
def key(v):return re.sub(r'\W+','',unicodedata.normalize("NFKC",str(v or '')).casefold())
def nearby(a,b,m=35):
 return math.hypot((a[0]-b[0])*111195,(a[1]-b[1])*111195*math.cos(math.radians(a[0])))<=m
def cell(a):return tuple(math.floor(x*1000) for x in a)
def grid(coords):
 out=defaultdict(list)
 for a in coords:
  if len(a)==2 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in a):out[cell(a)].append(a)
 return out
def local(g,a):
 x,y=cell(a)
 return any(nearby(a,b) for i in range(-1,2) for j in range(-1,2) for b in g.get((x+i,y+j),()))

def new_it(raw,active,old):
 """Only additive physically resolved scope; separate from the exact observation update."""
 held=Counter();new=[];extra=defaultdict(list);counts=Counter();new_observations={}
 ids={s[0]:s for s in old}
 known={k for s in old for c in s[8] for k in (c[6] or [c[0]])}
 known_norm={key(k) for k in known}
 positions=grid((s[3:5] for s in old))
 fresh_positions=[]
 for s in raw['stations']:
  for e in s.get('evses') or []:
   if e['evseId'] in active and key(e['evseId']) not in known_norm:counts[key(e['evseId'])]+=1
 for s in raw['stations']:
  station_id=s['stationId']; incumbent=ids.get(station_id); rows=[]
  point=s.get('coordinates') or []
  if len(point)!=2 or not s['coordinatesWithinItalyBounds'] or not all(isinstance(p,(float,int)) and math.isfinite(p) for p in point):
   held['site_coordinates']+=1;continue
  if not key(s.get('operator')) or 'tesla' in key(s.get('operator')):
   held['site_operator']+=1;continue
  if incumbent and (key(incumbent[5])!=key(s['operator']) or not nearby(point,incumbent[3:5],20)):
   held['existing_site_conflict']+=1;continue
  if not incumbent and (local(positions,point) or not str(s.get('address') or '').strip() or not str(s.get('name') or '').strip()):
   held['new_site_near_or_address_unknown']+=1;continue
  for e in s.get('evses') or []:
   k=e['evseId']
   if k not in active or k in known:continue
   if key(k) in known_norm or counts[key(k)]!=1:
    held['identity_alias_or_duplicate']+=1;continue
   if e['stationId']!=station_id or key(e['operator'])!=key(s['operator']) or not e['coordinatesWithinItalyBounds'] or not nearby(point,e['coordinates'],20):
    held['point_disagrees_with_site']+=1;continue
   cs=e['connectors']
   if len(cs)!=1:
    held['multi_connector_scope']+=1;continue
   c=cs[0];power=num(c.get('maxPowerKw'));standard=c.get('standard');current=current_of(c)
   if not power or power<=0 or not ((standard=='IEC_62196_T2' and current=='AC') or (standard=='IEC_62196_T2_COMBO' and current=='DC')):
    held['unsupported_power_or_plug']+=1;continue
   kind=current
   new_observations[k]={'stationId':station_id,'kind':kind,'powerKw':power,'sourceStatus':active[k],'realtime':e['realTime'] is True,'sourceObservedAt':raw['generatedAt']}
   rows.append([k,s['operator']+' · '+k,kind,power,1,[],[k]])
  if not rows:continue
  if incumbent:extra[station_id]=rows
  else:
   fresh_positions.append(point)
   # No hours guessed, no tariff and no claim that a momentary connector is free now.
   new.append([station_id,s['name'],', '.join(z for z in [s.get('address'),s.get('city')] if z),
      *point,s['operator'],len(rows),[],rows,raw['generatedAt'],'OPERATIONAL',s['operator']])
 # Nearby new publications can be renamings/double listings, so hold both.
 fresh=grid(fresh_positions)
 accepted=[]
 for s in new:
  x,y=cell(s[3:5])
  n=sum(nearby(s[3:5],b) for i in range(-1,2) for j in range(-1,2) for b in fresh.get((x+i,y+j),()))
  if n!=1:
   held['new_sites_overlap']+=1;continue
  accepted.append(s)
 keys={c[0] for s in accepted for c in s[8]}|{c[0] for values in extra.values() for c in values}
 return {'newStations':accepted,'addToStation':dict(extra),'newObservations':{x:new_observations[x] for x in keys},'held':dict(held)}

def new_de(records,old):
 held=Counter();new=[]
 old_eq={r.removeprefix('bnetza:') for s in old for r in s.get('sourceStationIds') or []}
 old_pdc={key(k) for s in old for k in s.get('evseIds') or []}
 positions=grid(([num(s['coordinates']['latitude']),num(s['coordinates']['longitude'])] for s in old))
 potentials=[]
 for ident,r in records.items():
  if ident in old_eq:continue
  op=r['Betreiber'];a=[num(r['Breitengrad']),num(r['Längengrad'])]
  if r['Status']!='In Betrieb' or not key(op) or 'tesla' in key(op) or any(v is None for v in a) or not (47<=a[0]<=56 and 5<=a[1]<=16) or not r['Straße'] or not r['Ort']:
   held['unqualified_site']+=1;continue
  if local(positions,a):
   held['near_existing_site']+=1;continue
  profiles={}
  for i in range(1,7):
   code=(r.get('EVSE-ID'+str(i)) or '').strip()
   typ=(r.get('Steckertypen'+str(i)) or '').casefold()
   kw=num(r.get('Nennleistung Stecker'+str(i)))
   kind='DC' if 'ccs' in typ and 'chademo' not in typ and 'typ 2' not in typ else 'AC' if 'typ 2' in typ and 'ccs' not in typ else None
   if code and re.fullmatch(r'DE[A-Z0-9]{3}E[A-Z0-9]+',key(code).upper()) and key(code) not in old_pdc and kind and kw and kw>0:
    if key(code) in [key(x) for x in profiles]:profiles.clear();break
    profiles[code]={'kind':kind,'powerKw':kw}
  if len(profiles)!=int(r['Anzahl Ladepunkte']):
   held['missing_or_ambiguous_point_identity_or_profile']+=1;continue
  if len(set((p['kind'],p['powerKw']) for p in profiles.values()))!=1:
   held['nonhomogeneous_profiles']+=1;continue
  potentials.append((ident,r,a,profiles))
 pkeys=Counter(key(k) for _,_,_,p in potentials for k in p)
 pg=grid(a for _,_,a,_ in potentials)
 for ident,r,a,p in potentials:
  if any(pkeys[key(k)]!=1 for k in p):
   held['shared_evse_id']+=1;continue
  x,y=cell(a)
  if sum(nearby(a,b) for i in range(-1,2) for j in range(-1,2) for b in pg.get((x+i,y+j),()))!=1:
   held['new_equipment_near_duplicate']+=1;continue
  new.append({'id':'bnetza:'+ident,'countryCode':'DE','operator':r['Betreiber'],
    'address':{'street':r['Straße'],'houseNumber':r['Hausnummer'],'postalCode':r['Postleitzahl'],'city':r['Ort'],'state':r['Bundesland'],'countryCode':'DE'},
    'coordinates':{'latitude':a[0],'longitude':a[1]},'name':r.get('Anzeigename (Karte)') or r['Betreiber'],
    'evseIds':sorted(p),'sourceStationIds':['bnetza:'+ident],'declaredChargePoints':len(p),
    'maxConnectionPowerKw':max(v['powerKw'] for v in p.values()),'nativeConnectorProfiles':p,
    'service':{'state':'unknown'},'pricing':{'rankable':False}})
 return {'newStations':new,'held':dict(held)}
