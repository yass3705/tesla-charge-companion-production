import json,sys,gzip,subprocess,re,tempfile,math
from pathlib import Path
from stage_v9_collection import api,candidates,verified_files,download,sha
from stage_verified_uk_pcpr import verified_file
SRC="data/national/bump_direct_tariffs_tcc_france.json.gz"
GRAPH="data/national/bump_direct_tariffs_graphql_france.json.gz"
LIVE="runtime/data/v9/france-bump-offers.json"
NAT="runtime/data/v9/france-static/all.json.gz"
p=Path(sys.argv[1])
mf=json.loads((p/"data-manifest.json").read_bytes()); pointer=json.loads((p/"current.json").read_bytes())
assert pointer["manifestSha256"]==sha((p/"data-manifest.json").read_bytes())
a=next(candidates([api("/artifacts/16342698483")],"FR:bump_tariffs",lambda r:api("/runs/"+str(r))))
m,files=verified_files(download(a["id"]),"FR:bump_tariffs",a)
raw=json.loads(gzip.decompress(files[SRC])); graph=json.loads(gzip.decompress(files[GRAPH]));old=json.loads(verified_file(p,mf,LIVE))
def compact(x):return re.sub(r"[^A-Z0-9]","",str(x).upper())
print(json.dumps({"archiveMembers":sorted(files),"source":{k:raw.get(k) for k in ("dataset","operator","country","sourceGeneratedAt","counts")},"graph":{k:graph.get(k) for k in ("dataset","scope","counts","generatedAt")},"old":{k:old.get(k) for k in ("generatedAt","mode","sourceEvidence")},"example":{"stationKeys":list(raw["stations"][0]),"pointKeys":list(raw["stations"][0]["points"][0]),"station":{k:v for k,v in raw["stations"][0].items() if k!="points"},"point":{k:v for k,v in raw["stations"][0]["points"][0].items() if k not in ("raw","debug")}}},ensure_ascii=False))
with tempfile.TemporaryDirectory() as td:
 path=Path(td);(path/SRC).parent.mkdir(parents=True);(path/SRC).write_bytes(files[SRC]);(path/"scripts").mkdir()
 compiler=Path(__file__).with_name("verified_source_compilers")/"bump_native.py";(path/"scripts"/"bump.py").write_bytes(compiler.read_bytes())
 r=subprocess.run(["python",str(path/"scripts"/"bump.py")],text=True,capture_output=True,check=True)
 print(r.stdout); new=json.loads((path/"v9-production-runtime/data/v9/france-bump-offers.json").read_bytes())
def offers(x):
 d={}
 for o in x["directOffers"]:
  for v in o["evseIds"]:
   k=compact(v);assert k not in d;d[k]=o
 return d
before=offers(old); fresh=offers(new)
source={compact(x["idPdcItinerance"]):(s,x) for s in raw["stations"] for x in s["points"] if x.get("idPdcItinerance")}
national={};wanted=set(fresh)
for s in json.loads(gzip.decompress(verified_file(p,mf,NAT))):
 for g in s[8]:
  for k in set(compact(x) for x in [g[0],*(g[6] or [])])&wanted:
   national.setdefault(k,{})[(str(s[0]),str(g[0]))]=(s,g)
reasons={};accepted={};sample=[]
for k,o in fresh.items():
 st,pt=source[k];found=list(national.get(k,{}).values());why=None
 if not found:why="missing_exact_national"
 elif len({s[0] for s,g in found})!=1:why="ambiguous_current_national"
 elif any(compact(s[5])!="BUMP" for s,g in found):why="operator_mismatch"
 elif any(compact(s[0])!=compact(st["stationId"]) for s,g in found):why="station_id_mismatch"
 elif any(math.hypot((s[3]-float(st["latitude"]))*111000,(s[4]-float(st["longitude"]))*111000*math.cos(math.radians(s[3])))>20 for s,g in found):why="station_geometry_mismatch"
 elif any(abs(float(pt.get("powerKw") or 0)-float(g[3] or 0))>0.5 for s,g in found):why="connector_power_diff"
 else:
  accepted[k]=o
  if len(sample)<2:
   s,g=found[0];sample.append({"key":k,"station":s[:8],"group":g,"price":o["pricing"]})
 if why:reasons[why]=reasons.get(why,0)+1
print(json.dumps({"currentCompiled":len(fresh),"old":len(before),"freshExactAdmitted":len(accepted),"new":len(set(accepted)-set(before)),"changed":sum(before[k]["pricing"]!=o["pricing"] for k,o in accepted.items() if k in before),"retained":len(set(before)-set(accepted)),"reasons":reasons,"samples":sample},ensure_ascii=False))
