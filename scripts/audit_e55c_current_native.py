import json,sys,gzip,subprocess,re
from pathlib import Path
from stage_v9_collection import api,candidates,verified_files,download,sha
from stage_verified_uk_pcpr import verified_file
BASE="data/national/electric55_static_france.json"
FINAL="data/national/electric55_stations_france.json"
PRIOR="input/electric55_last_good.json"
PROV="reports/electric55/v9-chain-provenance.json"
LIVE="snapshot-inputs/FR/direct/e55c-exact-france.json"
NAT="runtime/data/v9/france-static/all.json.gz"
p=Path(sys.argv[1])
mf=json.loads((p/"data-manifest.json").read_bytes()); pointer=json.loads((p/"current.json").read_bytes())
assert pointer["manifestSha256"]==sha((p/"data-manifest.json").read_bytes())
a=next(candidates([api("/artifacts/17569674464")],"FR:electric55_chain",lambda r:api("/runs/"+str(r))))
m,files=verified_files(download(a["id"]),"FR:electric55_chain",a)
r=json.loads(files[FINAL]); base=json.loads(files[BASE]); old=json.loads(verified_file(p,mf,LIVE)); prior=json.loads(files[PRIOR]); proof=json.loads(files[PROV])
assert proof["finalSha256"]==sha(files[FINAL]) and proof["baseSha256"]==sha(files[BASE]) and proof["previousSha256"]==sha(files[PRIOR])
def compact(x):return re.sub(r"[^A-Z0-9]","",str(x).upper())
def points(x):return {compact(k.get("localEvseId") or k["evseId"]):(s,k) for s in x["stations"] for k in s["chargePoints"]}
def brief(x):
 d=x.get("source",{}).get("directTariff",{})
 return {"generatedAt":x.get("generatedAt"),"source":{k:d.get(k) for k in ("checkedAt","lastFullRefreshAt","nationalOwnEmspOnlyVerified","fullRefresh","observedApplicableMethods")},"stats":x.get("stats"),"profiles":len(x.get("directTariffProfiles",[])),"access":{str(v):sum(k.get("directAccess",{}).get("available")==v for _,k in points(x).values()) for v in (True,False,None)}}
print(json.dumps({"archiveMembers":sorted(files),"prior":brief(prior),"fresh":brief(r),"live":brief(old),"parentProof":proof},ensure_ascii=False))
js="""const fs=require('fs');const adapter=require('./runtime-overrides/assets/v9/adapters/e55c-exact.js'); const x=JSON.parse(fs.readFileSync(0,'utf8'));let result={};for(const [k,v] of Object.entries(x))try{const r=adapter.normalizePayload(v);result[k]={count:r.offerRules.length,metadata:r.metadata,offers:r.offerRules}}catch(e){result[k]={error:e.message}};console.log(JSON.stringify(result));"""
react=json.loads(subprocess.run(["node","-e",js],input=json.dumps({"fresh":r,"previous":old}),text=True,capture_output=True,check=True).stdout)
for k,v in react.items():print(json.dumps({"adapterProbe":k,"summary":{n:x for n,x in v.items() if n!="offers"}},ensure_ascii=False))
if "offers" not in react["fresh"]:raise SystemExit(0)
oldoffers={compact(o["evseIds"][0]):o for o in react["previous"].get("offers",[])}
newoffers={compact(o["evseIds"][0]):o for o in react["fresh"]["offers"]}
newpts=points(r); oldpts=points(old)
national={}
for s in json.loads(gzip.decompress(verified_file(p,mf,NAT))):
 for g in s[8]:
  if not g[0]:continue
  for k in set(compact(x) for x in [g[0],*(g[6] or [])]):
   if k in newoffers:
    national.setdefault(k,{}).setdefault((str(s[0]),str(g[0])),(s,g))
reasons={};accepted={};sample=[]
for k,o in newoffers.items():
 st,pt=newpts[k]; found=list(national.get(k,{}).values()); why=None
 if pt.get("directAccess",{}).get("available") is not True:why="no_current_exact_direct_access"
 elif not found:why="missing_exact_national"
 elif len({s[0] for s,g in found})!=1:why="ambiguous_current_national"
 elif any(not ("ELECTRIC55" in compact(s[5]) or "E55C" in compact(s[5])) for s,g in found):why="operator_mismatch"
 elif any(pt.get("kind")!=g[2] or abs(float(pt.get("powerKw") or 0)-float(g[3] or 0))>0.5 for s,g in found):why="connector_profile_diff"
 else:
  accepted[k]=o
  if len(sample)<2:
   s,g=found[0];sample.append({"key":k,"station":s[:8],"group":g,"price":o["pricing"]})
 if why:reasons[why]=reasons.get(why,0)+1
print(json.dumps({"freshExactAdmitted":len(accepted),"new":len(set(accepted)-set(oldoffers)),"changed":sum(oldoffers[k]["pricing"]!=o["pricing"] for k,o in accepted.items() if k in oldoffers),"retained":len(set(oldoffers)-set(accepted)),"reasons":reasons,"samples":sample},ensure_ascii=False))
