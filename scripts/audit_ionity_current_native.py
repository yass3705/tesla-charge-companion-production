import json,sys,gzip,re,math
from collections import Counter
from pathlib import Path
from stage_v9_collection import api,candidates,verified_files,download,sha
from stage_verified_uk_pcpr import verified_file
p=Path(sys.argv[1]); mf=json.loads((p/"data-manifest.json").read_bytes());ptr=json.loads((p/"current.json").read_bytes());assert ptr["manifestSha256"]==sha((p/"data-manifest.json").read_bytes())
a=next(candidates([api("/artifacts/17432445809")],"FR:ionity_direct_family",lambda r:api("/runs/"+str(r))))
m,files=verified_files(download(a["id"]),"FR:ionity_direct_family",a)
def compact(v):return re.sub(r"[^A-Z0-9]","",str(v or "").upper())
def read(path):
 raw=verified_file(p,mf,path)
 return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)
def close(a,b):
 return math.hypot((a["latitude"]-b[0])*111000,(a["longitude"]-b[1])*111000*math.cos(math.radians(a["latitude"])))<=20
def kind(t):
 s=str(t).upper()
 return "AC" if "TYPE 2" in s or "TYPE2" in s or s=="AC" else "DC" if "CCS" in s or "CHADEMO" in s or s=="DC" else "UNKNOWN"
def locraw(doc,country):
 locs=doc["locations"]; rows=[(l,c) for l in locs for c in l["connectors"]]
 assert doc["operator"]=="IONITY" and doc["country"]==country and doc["scope"]["requiredCpoIdentifier"]=="IONITY_CPO"
 assert len({c["uuid"] for l,c in rows})==len(rows)
 return rows
def rawold(cc):
 if cc=="FR":
  d=read("snapshot-inputs/FR/direct/ionity_exact_france.json")
  return d["generatedAt"],{c["connectorUuid"]:(l["locationUuid"],c.get("sourceEvseId"),kind(c["type"]),c["maxPowerW"]/1000,float(c["adhocPrice"]["amount"]),c.get("blockingFee")) for l in d["stations"] for c in l["connectors"] if c.get("adhocPrice")}
 if cc=="IT":
  d=read("snapshot-inputs/IT/direct/ionity_italy_exact_reconciliation_20260923.json")
  return d["generatedAt"],{c["connectorUuid"]:(l["ionityLocationUuid"],c["evseId"],kind(c["type"]),c["powerKw"],c["pricePerKwhEur"],"not retained") for l in d["matches"] for c in l["resolvedEvses"]}
 source="snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz" if cc=="DE" else "snapshot-inputs/UK/sources/ionity_direct_stations_uk.json.gz"
 d=read(source);return d.get("generatedAt"),{c["uuid"]:(l["uuid"],c["sourceEvseId"],c["kind"],c["powerKw"],c["pricePerKwhEur" if cc=="DE" else "pricePerKwhGbp"],"not retained") for l,c in locraw(d,cc)}
for cc,slug in (("FR","france"),("IT","italy"),("DE","germany"),("GB","uk")):
 path="data/national/ionity_direct_stations_"+slug+".json.gz"; doc=json.loads(gzip.decompress(files[path])); rows=locraw(doc,cc); locs=doc["locations"]
 old_date,old=rawold(cc); field="pricePerKwhGbp" if cc=="GB" else "pricePerKwhEur"
 current={c["uuid"]:(l,c) for l,c in rows}
 same={k for k in set(old)&set(current) if old[k][0]==current[k][0]["uuid"] and compact(old[k][1])==compact(current[k][1].get("sourceEvseId")) and old[k][2]==current[k][1]["kind"] and abs(old[k][3]-current[k][1]["powerKw"])<=.5}
 changed=[k for k in same if old[k][4]!=current[k][1][field]]
 fee_fields={k for l,c in rows for k in c if "fee" in k.lower() or "urcharge" in k.lower() or "parking" in k.lower() or "tariff" in k.lower()}
 exact_national=[]; conflicts=Counter()
 if cc in {"FR","IT"}:
  n=read("runtime/data/v9/"+("france" if cc=="FR" else "italy")+"-static/all.json.gz")
  ids={}
  for s in n:
   for g in s[8]:
    for k in {compact(v) for v in [g[0],*(g[6] or [])]}:
     ids.setdefault(k,{})[(str(s[0]),str(g[0]))]=(s,g)
  for l,c in rows:
   k=compact(c.get("sourceEvseId")); found=list(ids.get(k,{}).values()) if k else []
   if not found:conflicts["no_exact_national_id"]+=1;continue
   if len({s[0] for s,g in found})!=1:conflicts["ambiguous_national_id"]+=1;continue
   if any("IONITY" not in compact(s[5]) for s,g in found):conflicts["operator"]+=1;continue
   if any(not close(l,(s[3],s[4])) for s,g in found):conflicts["geometry"]+=1;continue
   if any(g[2]!=c["kind"] or abs(float(g[3])-c["powerKw"])>.5 for s,g in found):conflicts["profile"]+=1;continue
   exact_national.append(c["uuid"])
 elif cc=="DE":
  n=read("snapshot-inputs/DE/all.json.gz")["sites"]; index={}
  for s in n:
   co=s["coordinates"];key=(round(co["latitude"],6),round(co["longitude"],6));index.setdefault(key,[]).append(s)
  for l in locs:
   match=index.get((round(l["latitude"],6),round(l["longitude"],6)),[])
   if len(match)!=1:conflicts["nonunique_exact_coordinate"]+=1;continue
   s=match[0]
   if "IONITY" not in compact(s.get("operator")):conflicts["operator"]+=1;continue
   c=l["connectors"]; ids=s.get("evseIds",[]); profiles=s.get("nativeConnectorProfiles",{})
   if l["unpricedConnectorCount"] or len(ids)!=len(c) or len({x[field] for x in c})!=1:conflicts["site_complete_uniform_count"]+=1;continue
   if len(profiles)!=len(ids) or sorted((v.get("kind"),round(v.get("powerKw",0),1)) for v in profiles.values())!=sorted((v["kind"],round(v["powerKw"],1)) for v in c):conflicts["site_profile_unknown_or_diff"]+=1;continue
   exact_national.extend(v["uuid"] for v in c)
 else:
  n=read("snapshot-inputs/UK/all.json.gz")
  src=[s for s in n.get("sources",[]) if "ionity" in str(s.get("id","")).lower() or "ionity" in str(s.get("name","")).lower()]
  print(json.dumps({"GBCurrentSourceRows":[{"id":s.get("id"),"name":s.get("name"),"locs":len(s.get("locations",[])),"tariffs":len(s.get("tariffs",[])),"firstLocation":s.get("locations",[{}])[0] if s.get("locations") else None} for s in src]},ensure_ascii=False)[:12000])
  ids={}
  for s in src:
   for l in s.get("locations",[]):
    for e in l.get("evses",[]):
     for key in [e.get("evse_id"),e.get("uid"),e.get("physical_reference")]:
      if key:ids.setdefault(compact(key),[]).append((l,e))
  for l,c in rows:
   found=ids.get(compact(c.get("sourceEvseId")),[])
   unique={str(l["id"])+":"+str(e.get("evse_id") or e.get("uid")):(l,e) for l,e in found}
   if len(unique)!=1:conflicts["no_unique_current_evse"]+=1;continue
   st,e=next(iter(unique.values()));co=st.get("coordinates",{})
   if not close(l,(float(co["latitude"]),float(co["longitude"]))):conflicts["geometry"]+=1;continue
   exact_national.append(c["uuid"])
 print(json.dumps({"country":cc,"sourceDate":doc.get("generatedAt"),"sourceScope":doc.get("scope"),"locations":len(locs),"connectors":len(rows),"unpriced":sum(l.get("unpricedConnectorCount",0) for l in locs),"connectorFields":sorted({k for l,c in rows for k in c}),"feeFields":sorted(fee_fields),"explicitBlockingFeeNull":sum("blockingFee" in c and c["blockingFee"] is None for l,c in rows),"oldDate":old_date,"oldExactOrRaw":len(old),"sameNativeConnectorIdentity":len(same),"energyAmountChanged":len(changed),"energyAmountUnchanged":len(same)-len(changed),"currentStrictNationalMatches":len(exact_national),"nationalConflicts":dict(conflicts),"changedSample":[{"connector":k,"old":old[k][4],"current":current[k][1][field]} for k in changed[:5]]},ensure_ascii=False))
