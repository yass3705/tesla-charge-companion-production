import argparse,collections,gzip,json,math,zipfile,hashlib
from pathlib import Path
import stage_electra_scoped as c,native_electra_homogeneous_review as n
pa=argparse.ArgumentParser();pa.add_argument('--candidate',type=Path,required=True);pa.add_argument('--irve',type=Path,required=True);pa.add_argument('--base',type=Path,required=True);pa.add_argument('--manifest-sha',required=True);pa.add_argument('--out',type=Path,required=True);args=pa.parse_args();p=args.candidate
assert c.sha(p.read_bytes())=='5e981e41c130bca91bf37cf7553049c302eec3c89db9a246589b457f23ac8bc9'
with zipfile.ZipFile(p) as z:
 assert z.testzip() is None
 proof=json.loads(z.read('manifest.json'));assert proof['publication'] is False
 for k,v in proof['files'].items():assert c.sha(z.read(k))==v['sha256']
 data=json.loads(gzip.decompress(z.read(next(k for k in z.namelist() if k.endswith('national_capture_2026_10_06.json.gz')))))
raw=data['stations'];assert len(raw)==663 and len({r['stationId'] for r in raw})==663
by_map=collections.Counter(r['mapId'] for r in raw);by_sid=collections.defaultdict(list)
base=args.base;mr=(base/c.DATA).read_bytes();assert c.sha(mr)==args.manifest_sha;f=json.loads(mr)['files'];rows=c.read(base,f,c.STATIC)
for r in rows:by_sid[r[0]].append(r)
national,bys=c.national(rows);d=c.read(base,f,'runtime/data/v9/france-irve-dynamic-status.json.gz');positive={c.norm(k) for k in d['enServicePdcIds']};excluded={c.norm(x['id_pdc_itinerance']) for x in d['records']}
assert c.sha(args.irve.read_bytes())=='d5dad3b70f0845dbc61cc456791219fd0aaf3d0d7e13895c7e01bf633f1f2160'
for suffix,target in [('france-irve-static-v9/all.json.gz',c.STATIC),('france-irve-dynamic-status-v9.json.gz','runtime/data/v9/france-irve-dynamic-status.json.gz')]:assert c.sha(n.archive_file(args.irve,'d5dad3b70f0845dbc61cc456791219fd0aaf3d0d7e13895c7e01bf633f1f2160',suffix))==f[target]
with zipfile.ZipFile(args.irve) as z:access=n.access_rows(z.read(next(k for k in z.namelist() if k.endswith('static.csv'))))
old=c.read(base,f,'snapshot-inputs/FR/direct/izivia_fast_direct_offers.json');offers=collections.defaultdict(list)
for o in old['directOffers']:
 for k in o['evseIds']:offers[c.norm(k)].append(o)
rates=collections.Counter();results=[];stats=collections.Counter()
for r in raw:
 if r['pricingStatus']!=200 or r['status']!='direct_price_published' or r['candidateCount']!=1 or by_map[r['mapId']]!=1 or len(r['directRawPricing'])!=1 or by_sid[r['stationId']]==[]:stats['hold_scope']+=1;continue
 if len(by_sid[r['stationId']])!=1:stats['hold_current_station_ambiguous']+=1;continue
 s=by_sid[r['stationId']][0];sid=s[0];detail=r['mapDetail']
 if s[5]!='IZIVIA' or n.label(s[1])!=n.label(r['name']) or n.label(r['name'])!=n.label(detail['name']) or not c.norm(detail['legacyId']).startswith('FRSODPFAST'): # legacy underscores intentionally canonicalized below
  if s[5]!='IZIVIA' or n.label(s[1])!=n.label(r['name']) or n.label(r['name'])!=n.label(detail['name']):stats['hold_station_name']+=1;continue
 legacy=''.join(x for x in detail['legacyId'].upper() if x.isalnum())
 if legacy!='FRSODPFAST'+sid.removeprefix('FRIZFPFAST'):stats['hold_legacy_id']+=1;continue
 lon,lat=detail['coordinates'];metres=111320*math.hypot(s[3]-lat,(s[4]-lon)*math.cos(math.radians(lat)))
 if metres>10 or detail['address'].get('country')!='France' or 'paynow' not in detail.get('capabilityTypes',[]):stats['hold_site_or_access']+=1;continue
 items=r['pricingItems'];rtext=r['directRawPricing'][0]
 if len(items)!=1 or items[0]['itemType']!='charging_location' or items[0]['rawPricingInfos']!=[rtext]:stats['hold_tariff_item']+=1;continue
 captured={c.norm(v) for v in r['pdcIds']};rates[rtext]+=1
 for k in bys[sid]&captured:
  if len(national[k])!=1 or k not in positive or k in excluded or k not in access or len(offers[k])>1:stats['hold_current_pdc']+=1;continue
  row,g,raw_code=national[k][0];pf=c.profile(g)
  if not pf:stats['hold_incompatible']+=1;continue
  typ={'type2':'t2','combo-ccs-eu':'combo_t2'}[pf[0]]
  matching=[z for z in detail['chargingConnectorsStats'] if z['standard']==typ and abs(z['maxPowerInW']-pf[1]*1000)<0.1]
  if len(matching)!=1:stats['hold_power_profile']+=1;continue
  old=offers[k][0] if offers[k] else None
  if old and (old['stationIds']!=[sid] or old['evseIds']!=[raw_code] or old['connectorKinds']!=[g[2]] or old['minPowerKw']!=g[3] or old['maxPowerKw']!=g[3]):stats['hold_old_identity']+=1;continue
  state='existing_generic' if old and old['pricing']['type']=='rules' else 'existing_fecamp_special' if old else 'missing_current'
  stats[state]+=1
  current_count=sum(len(p[6]) for p in s[8] if p[2]==g[2] and p[3]==g[3]);map_count=matching[0]['totalConnectorCount'];agreement=type(map_count) is int and map_count==current_count
  stats[state+'_count_agrees' if agreement else state+'_count_review']+=1
  results.append({'pdc':k,'stationId':sid,'name':r['name'],'mapId':r['mapId'],'lat':s[3],'lon':s[4],'kind':g[2],'powerKw':g[3],'state':state,'sourceTariffSHA256':c.sha(rtext.encode()),'oldOfferSHA256':c.sha(c.encode(old)) if old else None,'mapConnectorCount':map_count,'nationalGroupCount':current_count,'profileCountAgreement':agreement,'physicalCorrespondenceInferred':False,'publicAccess':access[k]})
print('exact scope',stats,'stations',len({r['stationId'] for r in results}),'raw identical grids',[(n,c.sha(k.encode())) for k,n in rates.items()])
report={'mode':'review_only','publication':False,'sourceArchiveSHA256':c.sha(p.read_bytes()),'sourceRunId':51290671627,'sourceArtifactId':17645905263,'nationalArchiveSHA256':c.sha(args.irve.read_bytes()),'manifestSHA256':args.manifest_sha,'stats':dict(stats),'rawTariffFamilies':[{'text':k,'sha256':c.sha(k.encode()),'count':v} for k,v in rates.items()],'results':results};args.out.write_bytes(c.encode(report)+b'\n')
