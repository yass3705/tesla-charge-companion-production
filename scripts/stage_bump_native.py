"""Exact Bump direct tariff ingress, retaining unobserved historical rules and
validating station-ID migrations from unique PDC, physical operator and
same source site. No provider collection or station replacement."""
import argparse,copy,gzip,json,math,re,tempfile,subprocess,unicodedata
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,verified_files,download,sha,utc,daily_job
from stage_verified_uk_pcpr import encode,row,verified_file
SOURCE="FR:bump_tariffs"; RID="france-bump-offers"; PATH="runtime/data/v9/france-bump-offers.json"
NAT="runtime/data/v9/france-static/all.json.gz"; REGISTRY="runtime/data/v9/source-registry.json"; RENEWALS="snapshot-inputs/source-renewals.json"; DATA="data-manifest.json"; POINTER="current.json"; POLICY="bump_exact_native_retained_v1"
SRC="data/national/bump_direct_tariffs_tcc_france.json.gz"; GRAPH="data/national/bump_direct_tariffs_graphql_france.json.gz"
SUMMARY="reports/bump/national_tariff_harvest_latest.json"; REPORT="reports/bump/tcc_ready_france_latest.json"
def compact(x):return re.sub(r"[^A-Z0-9]","",str(x).upper())
def normalized(x):return re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",str(x)).encode("ascii","ignore").decode().casefold()).strip()
def same_address(a,b):
 a,b=normalized(a),normalized(b)
 return bool(a and b and (a==b or (len(a)>=12 and b.startswith(a+" ")) or (len(b)>=12 and a.startswith(b+" "))))
def route_ok(registry):
 r=row(registry,RID)
 if r.get("countries")!=["FR"] or r.get("active") is not True or r.get("adapter")!="direct-offer-json" or r.get("path")!=PATH.removeprefix("runtime/"):raise ValueError("unexpected Bump direct runtime route")
def by_evse(doc):
 if doc.get("country")!="FR" or doc.get("mode") not in {"operator-direct-exact-evse","exact_pdc_direct_tariffs"} or doc.get("subscriptionOffers") not in (None,[]):raise ValueError("wrong Bump tariff source")
 result={}
 for o in doc["directOffers"]:
  if o.get("provider")!="Bump direct" or o.get("countries")!=["FR"] or o.get("currency")!="EUR" or o.get("directOperatorOnly") is not True or o.get("verifiedScope")!="exact_evse" or o.get("pricing",{}).get("type")!="rules":raise ValueError("wrong Bump exact offer")
  for code in o["evseIds"]:
   key=compact(code)
   if not key.startswith("FRBMP") or key in result:raise ValueError("ambiguous Bump PDC")
   result[key]=(code,o)
 return result
def raw_points(raw):
 out={}
 for s in raw["stations"]:
  for p in s["points"]:
   if not p.get("idPdcItinerance"):raise ValueError("missing Bump PDC")
   k=compact(p["idPdcItinerance"])
   if k in out:raise ValueError("duplicate Bump PDC")
   out[k]=(s,p)
 return out
def source_archive(art):
 meta=api("/runs/"+str(art["workflow_run"]["id"]))
 jobs=api("/runs/"+str(meta["id"])+"/jobs?per_page=100")["jobs"]
 daily=daily_job(meta,jobs,"bump")
 match=[daily] if daily else [j for j in jobs if j["name"]=="bump-tariff-renewal" and j["conclusion"]=="success"]
 if not daily and (meta.get("event")!="schedule" or meta.get("run_attempt")!=1):raise ValueError("not first native source")
 if not daily and (len(match)!=1 or not any(s["name"]=="Verify state and complete collection" and s["conclusion"]=="success" for s in match[0]["steps"])):raise ValueError("native source job not verified")
 manifest,files=verified_files(download(art["id"]),SOURCE,art)
 if set(files)!={SRC,GRAPH,SUMMARY,REPORT,"reports/bump/tcc_ready_france_latest.md","reports/bump_direct_tariffs_graphql_france.md"}:raise ValueError("unexpected native tariff members")
 raw=json.loads(gzip.decompress(files[SRC])); graph=json.loads(gzip.decompress(files[GRAPH])); summary=json.loads(files[SUMMARY]); report=json.loads(files[REPORT]); counts=raw["counts"];gc=graph["counts"]
 if raw.get("dataset")!="bump-direct-tariffs-tcc-france" or raw.get("country")!="FR" or raw.get("operator")!="Bump" or graph.get("dataset")!="bump-direct-public-graphql-tariffs-france" or graph.get("country")!="FR" or graph.get("operator")!="Bump" or graph["scope"].get("directCpoOnly") is not True or graph["scope"].get("roamingIncluded") is not False or graph["scope"].get("anonymousDriverTariff") is not True or graph["scope"].get("ambiguousMatchesPriced") is not False:raise ValueError("direct source identity")
 points=raw_points(raw)
 if summary.get("counts")!=gc or summary.get("failedMapTiles") or summary.get("failedTariffGroups") or report.get("counts")!=counts or raw.get("variableParseFailures") or len(points)!=counts["francePoints"] or len(raw["stations"])!=counts["franceStations"] or gc["officialStations"]!=len(graph["stations"]) or gc["officialPoints"]!=sum(len(s["points"]) for s in graph["stations"]) or len(graph["stations"])!=counts["franceStations"]+counts["excludedForeignStations"] or gc["uniqueTariffGroupsRequested"]!=gc["uniqueTariffGroupsWithTariff"]:raise ValueError("source generation incomplete")
 if raw["sourceGeneratedAt"]!=graph["generatedAt"] or utc(raw["sourceGeneratedAt"])>utc(manifest["created_at"]):raise ValueError("source time mismatch")
 compiler=Path(__file__).with_name("verified_source_compilers")/"bump_native.py"
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/SRC).parent.mkdir(parents=True);(p/SRC).write_bytes(files[SRC]);(p/"scripts").mkdir()
  (p/"scripts"/"bump.py").write_bytes(compiler.read_bytes())
  subprocess.run(["python",str(p/"scripts"/"bump.py")],text=True,capture_output=True,check=True)
  new=json.loads((p/"v9-production-runtime/data/v9/france-bump-offers.json").read_bytes())
 fresh=by_evse(new)
 if any(points[k][1].get("rankable") is not True for k in fresh):raise ValueError("compiled tariff lacks direct source scope")
 receipt={"source":SOURCE,"runId":meta["id"],"artifactId":art["id"],"jobId":match[0]["id"],"sourceCommit":meta["head_sha"],"sourceRetrievedAt":raw["sourceGeneratedAt"],"archiveSHA256":art["digest"].removeprefix("sha256:"),"compilerSourceCommit":"42ac6ce6bcfee4f02d4a939b933603bebc9cc565","compilerSHA256":sha(compiler.read_bytes()),"sourceFiles":{k:sha(v) for k,v in files.items()}}
 return raw,new,receipt
def scope(rows,raw,new):
 fresh=by_evse(new); points=raw_points(raw);wanted=set(fresh);national={}
 for s in rows:
  for g in s[8]:
   for k in set(compact(x) for x in [g[0],*(g[6] or [])])&wanted:
    national.setdefault(k,{})[(str(s[0]),str(g[0]))]=(s,g)
 reasons={}; accepted={}; aliases={};sample=None;runtime_rows={};source_points={}
 for k,o in fresh.items():
  st,p=points[k];found=list(national.get(k,{}).values()); why=None
  if not found:why="missing_exact_national"
  elif len({s[0] for s,g in found})!=1:why="ambiguous_current_national"
  elif any(compact(s[5])!="BUMP" for s,g in found):why="operator_mismatch"
  elif any(math.hypot((s[3]-float(st["latitude"]))*111000,(s[4]-float(st["longitude"]))*111000*math.cos(math.radians(s[3])))>20 for s,g in found):why="station_geometry_mismatch"
  elif any(abs(float(p.get("powerKw") or 0)-float(g[3] or 0))>0.5 for s,g in found):why="connector_power_diff"
  elif any(compact(s[0])!=compact(st["stationId"]) for s,g in found):
   s,g=found[0]
   if normalized(s[1])==normalized(st["name"]) and same_address(s[2],st["address"]):aliases[k]={"sourceStation":st["stationId"],"currentStation":s[0]}
   else:why="station_changed_name_or_address_unverified"
  if why:
   reasons[why]=reasons.get(why,0)+1;continue
  accepted[k]=o;runtime_rows[k]=found[0][0];source_points[k]=p
  if sample is None:
   s,g=found[0];sample={"evse":k,"stationId":s[0],"name":s[1],"latitude":s[3],"longitude":s[4],"power":g[3],"kind":g[2],"pricing":o[1]["pricing"]}
 if not accepted:raise ValueError("no scoped Bump direct tariffs")
 filtered=copy.deepcopy(new);filtered["directOffers"]=[]
 for o in new["directOffers"]:
  ids=[code for code in o["evseIds"] if compact(code) in accepted]
  if ids:
   item=copy.deepcopy(o);item["evseIds"]=ids
   item["metadata"]={**o.get("metadata",{}),"exactEvseCount":len(ids),"nativeSourceEvseCount":len(o["evseIds"])}
   filtered["directOffers"].append(item)
 return filtered,{"nativeCompiled":len(fresh),"currentExact":len(accepted),"heldCurrent":len(fresh)-len(accepted),"reasons":reasons,"verifiedStationAliases":len(aliases),"verifiedAliasDigest":sha(encode(aliases)),"aliasSamples":list(aliases.items())[:5],"sample":sample},runtime_rows,source_points
def merge(old,new,receipt,withheld=()):
 before=by_evse(old);after=by_evse(new);withdrawn=set(withheld)&set(before)-set(after);held=set(before)-set(after)-withdrawn
 out=copy.deepcopy(new);out["tccDerivedAt"]=out.get("generatedAt");out["generatedAt"]=receipt["sourceRetrievedAt"];oldgroups=[];withheld_history=[]
 prior=(old.get("sourceEvidence") or {}).get("sourceGeneratedAt") or old.get("generatedAt")
 for o in old["directOffers"]:
  muted=[v for v in o["evseIds"] if compact(v) in withdrawn]
  if muted:
   historical=copy.deepcopy(o);historical["evseIds"]=muted;historical["metadata"]={**o.get("metadata",{}),"heldHistoricalReason":"confirmed_current_fee_not_equivalent_or_not_calculable","retainedSourceVerifiedAt":o.get("metadata",{}).get("retainedSourceVerifiedAt") or o.get("metadata",{}).get("nativeSourceRetrievedAt") or prior};withheld_history.append(historical)
  codes=[v for v in o["evseIds"] if compact(v) in held]
  if codes:
   b=copy.deepcopy(o);b["evseIds"]=codes;b["metadata"]={**o.get("metadata",{}),"exactEvseCount":len(codes),"retainedHistorical":True,"retainedSourceVerifiedAt":o.get("metadata",{}).get("retainedSourceVerifiedAt") or o.get("metadata",{}).get("nativeSourceRetrievedAt") or prior};oldgroups.append(b)
 used={o["id"] for o in oldgroups}
 for o in out["directOffers"]:
  o["metadata"]["nativeSourceRetrievedAt"]=receipt["sourceRetrievedAt"]
  if o["id"] in used:
   o["metadata"]["nativeOriginalProfileId"]=o["id"]
   o["id"]=o["id"]+"-native-"+sha(encode(o["evseIds"]))[:12];o["selectionId"]=o["id"]
 out["directOffers"]+=oldgroups
 actual=by_evse(out)
 if set(actual)!=(set(before)|set(after))-withdrawn:raise ValueError("unexpected Bump scope change")
 proof={"before":len(before),"after":len(actual),"new":len(set(after)-set(before)),"retained":len(held),"withheldContradictedOld":len(withdrawn),"rawRuleChanges":sum(before[k][1]["pricing"]!=after[k][1]["pricing"] for k in set(before)&set(after))}
 out["heldHistoricalDirectOffers"]=copy.deepcopy(old.get("heldHistoricalDirectOffers",[]))+withheld_history
 out["sourceEvidence"]={**new["sourceEvidence"],"nativeEffectivePrior":proof}
 return out,proof
def evaluate(base,engine,art,selected=None,apply=False):
 ptr=json.loads((base/POINTER).read_bytes()); raw=(base/DATA).read_bytes();mf=json.loads(raw)
 if sha(raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:raise ValueError("parent manifest or engine")
 route_ok(json.loads(verified_file(base,mf,REGISTRY)))
 renew=json.loads(verified_file(base,mf,RENEWALS)); rr=row(renew,RID); oldreceipt=rr.get("served",{})
 if oldreceipt.get("artifactId")==art["id"]:return {"source":SOURCE,"decision":"unchanged_or_older","publication":False,"artifactId":art["id"]}
 incumbent=verified_file(base,mf,PATH); old=json.loads(incumbent)
 raw,new,receipt=source_archive(art)
 if selected and selected["receipt"]!=receipt:raise ValueError("selected archive changed")
 olddate=oldreceipt.get("sourceRetrievedAt") or (old.get("sourceEvidence") or {}).get("sourceGeneratedAt") or old["generatedAt"]
 if utc(receipt["sourceRetrievedAt"])<=utc(olddate) or (oldreceipt.get("runId") and receipt["runId"]<=oldreceipt["runId"]):return {"source":SOURCE,"decision":"unchanged_or_older","publication":False,"receipt":receipt}
 national=verified_file(base,mf,NAT);filtered,natproof,runtime_rows,source_points=scope(json.loads(gzip.decompress(national)),raw,new)
 classified=subprocess.run(["node","scripts/verify_bump_native.cjs"],input=json.dumps({"mode":"qualify","before":old,"fresh":filtered,"nationalRows":runtime_rows,"sourcePoints":source_points}),text=True,capture_output=True)
 if classified.returncode:raise ValueError("Bump actual runtime identity verification: "+classified.stderr[-1800:])
 category=json.loads(classified.stdout)
 positive=set(category.pop("acceptedKeys"));runtime_held=set(category.pop("heldKeys"));withheld=category.pop("withheldOld")
 if not positive or positive&runtime_held or positive|runtime_held!=set(runtime_rows):raise ValueError("runtime fee qualification coverage")
 qualified=copy.deepcopy(filtered);qualified["directOffers"]=[]
 for o in filtered["directOffers"]:
  ids=[code for code in o["evseIds"] if compact(code) in positive]
  if ids:
   item=copy.deepcopy(o);item["evseIds"]=ids;item["metadata"]["exactEvseCount"]=len(ids);qualified["directOffers"].append(item)
 natproof["identityExact"]=natproof["currentExact"];natproof["currentExact"]=len(positive);natproof["heldCurrent"]+=len(runtime_held)
 runtime_rows={k:v for k,v in runtime_rows.items() if k in positive};source_points={k:v for k,v in source_points.items() if k in positive}
 if natproof["sample"]["evse"] not in positive:
  k=sorted(positive)[0];s=runtime_rows[k];g=next(g for g in s[8] if k in {compact(v) for v in [g[0],*(g[6] or [])]})
  natproof["sample"]={"evse":k,"stationId":s[0],"name":s[1],"latitude":s[3],"longitude":s[4],"power":g[3],"kind":g[2],"pricing":by_evse(qualified)[k][1]["pricing"]}
 merged,proof=merge(old,qualified,receipt,withheld)
 c=subprocess.run(["node","scripts/verify_bump_native.cjs"],input=json.dumps({"before":old,"fresh":qualified,"merged":merged,"nationalRows":runtime_rows,"sourcePoints":source_points,"withheldOld":withheld}),text=True,capture_output=True)
 if c.returncode:raise ValueError("Bump actual runtime full-fee oracle: "+c.stderr[-1800:])
 proof["runtime"]=json.loads(c.stdout);proof["feeQualification"]={**category,"runtimeHeld":len(runtime_held),"withheldOld":len(withheld)}
 proof.update({"policy":POLICY,"nationalProof":{**natproof,"nationalSHA":sha(national)},"priorDataSHA":sha(incumbent)})
 body=encode(merged);state="partial" if proof["retained"] or natproof["heldCurrent"] else "accepted"
 rr.update(disposition=state,served={**receipt,"state":state,"files":{PATH:sha(body)},"derived":proof},selection={"collection":SOURCE,"runtimeSource":RID,"disposition":"staged","artifactId":receipt["artifactId"],"runId":receipt["runId"],"sourceRetrievedAt":receipt["sourceRetrievedAt"]})
 files={PATH:body,RENEWALS:encode(renew)};mf["files"].update({p:sha(b) for p,b in files.items()})
 if apply:
  for p,b in files.items():(base/p).write_bytes(b)
  (base/DATA).write_bytes(encode(mf))
 return {"source":SOURCE,"decision":"accepted","receipt":receipt,"publication":False,"scopeProof":proof,"parentRevision":ptr["revision"],"disposition":state,"changedPaths":sorted(files)}
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("source",choices=[SOURCE]);parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
 a=parser.parse_args()
 if a.mode=="paths":print(PATH+"\n"+NAT);return
 if a.mode=="select":
  art=next(latest_candidates(SOURCE),None)
  out=evaluate(a.base,a.engine,art) if art else {"source":SOURCE,"decision":"no_current_verified_archive","publication":False}
 else:
  selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
  if selected["source"]!=SOURCE or selected["decision"]!="accepted" or selected["publication"] is not False:raise ValueError("selection scope")
  art=next(candidates([api("/artifacts/"+str(int(p["artifactId"])))],SOURCE,lambda run:api("/runs/"+str(int(run)))))
  out=evaluate(a.base,a.engine,art,selected=selected,apply=True)
 print(json.dumps(out,sort_keys=True))
if __name__=="__main__":main()
