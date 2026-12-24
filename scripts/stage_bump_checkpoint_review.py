"""Reconcile the exact retained 23/24 December checkpoint without a provider call.
Only current public/active national identities with complete simple prices.
The prior full-source ledger date and all prior offers are preserved.
"""
import argparse,collections,copy,decimal,gzip,json,math,re,subprocess,zipfile
from pathlib import Path
import stage_electra_scoped as c
import native_electra_homogeneous_review as n
PATH="runtime/data/v9/france-bump-offers.json"
LEDGER="snapshot-inputs/source-renewals.json"
DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"
REG="runtime/data/v9/source-registry.json"
ZIP_SHA="a08e748c3897fa7f061dc05e91d2b36a14037ebdd3ac8cef1b5bf628311159c5"
STATE_SHA="dcd015511b66cb954f2e46a39c203d963454714c9703e12ba2bf496b7c751c5b"
IRVE_SHA="d5dad3b70f0845dbc61cc456791219fd0aaf3d0d7e13895c7e01bf633f1f2160"
KEY="nativeRetainedCheckpointReview"
def req(ok,why):
 if not ok:raise ValueError(why)
def precise_tariff(v):
 if v.get("currency")!="EUR" or v.get("isTariffChangingInTime") is not False or any(v.get(k) is not None for k in ("timeEurPerHour","flatFeeEur","parkingText")):return None
 p=v.get("energyEurPerKwh");m=v.get("minPriceEur")
 if type(p) not in (int,float) or type(m) not in (int,float) or not math.isfinite(p) or not math.isfinite(m) or p<0 or m<0:return None
 match=re.fullmatch(r"Consumption: ([0-9]+,[0-9]+) € Inc\. VAT / kWh\n\nMinimum billing amount: ([0-9]+,[0-9]+) € Inc\. VAT / session",v.get("long") or "")
 if not match or v.get("quickPriceType")!="ENERGY":return None
 displayed,min_disp=(float(decimal.Decimal(z.replace(",","."))) for z in match.groups())
 if abs(displayed-p)>1e-6 or abs(min_disp-m)>1e-6 or abs(v.get("quickPriceEur",math.inf)-p)>1e-8:return None
 return displayed,min_disp
def saved(zip_path):
 req(c.sha(zip_path.read_bytes())==ZIP_SHA,"checkpoint zip digest")
 with zipfile.ZipFile(zip_path) as z:
  req(z.testzip() is None and set(z.namelist())=={"checkpoint/checkpoint.json","checkpoint/manifest.json","proof.json"},"checkpoint archive structure")
  raw=z.read("checkpoint/checkpoint.json");p=json.loads(z.read("proof.json"));manifest=z.read("checkpoint/manifest.json");m=json.loads(manifest)
  req(c.sha(raw)==STATE_SHA==p["checkpointSha256"]==m["file"]["sha256"] and c.sha(manifest)==p["checkpointManifestSha256"],"checkpoint lineage digest")
  req(p["runId"]==51610993207 and p["status"]=="checkpoint" and p["publication"] is False and p["failureKind"]=="checkpoint_binding_or_shape_review" and not p["httpStatuses"] and m["promotionAllowed"] is False,"not partial scope")
  q=json.loads(raw)
  req(q["binding"]==m["binding"] and q["notBefore"]==m["notBefore"]==0,"checkpoint binding")
 phases=q["phases"];maps=phases["map"]["successes"];tariffs=phases["tariff"]["successes"]
 req(len(maps)==139 and len(tariffs)==282 and m["successfulUnits"]=={"map":139,"tariff":282},"checkpoint count")
 for d in (maps,tariffs):
  req(all(c.sha(c.encode(v["value"]))==v["sha256"] for v in d.values()),"unit digest")
 locs=collections.defaultdict(list)
 for k,u in maps.items():
  v=u["value"];req(v["status"]==200 and v["errors"]==[] and v["key"]==k,"invalid map unit")
  for l in v["locations"]:locs[l["locationId"]].append(l)
 locs={k:v[0] for k,v in locs.items() if len({c.encode(l) for l in v})==1}
 return locs,tariffs,p
def candidates(base,outer,zip_path,irve):
 f=outer["files"];rows=c.read(base,f,c.STATIC);d=c.read(base,f,DYNAMIC)
 for target,suffix in [(c.STATIC,"france-irve-static-v9/all.json.gz"),(DYNAMIC,"france-irve-dynamic-status-v9.json.gz")]:
  req(c.sha(n.archive_file(irve,IRVE_SHA,suffix))==f[target],"current signed national archive")
 access=n.access_rows(n.archive_file(irve,IRVE_SHA,"static.csv"))
 prior=c.read(base,f,PATH);ledger=c.read(base,f,LEDGER);registry=c.read(base,f,REG)
 routes=[r for r in registry.get("sources",[]) if r.get("id")=="france-bump-offers"]
 req(len(routes)==1 and routes[0].get("active") is True and routes[0].get("adapter")=="direct-offer-json","runtime route")
 bykey=collections.defaultdict(list)
 for o in prior["directOffers"]:
  req(o["provider"]=="Bump direct" and o["countries"]==["FR"] and o["verifiedScope"]=="exact_evse" and o["directOperatorOnly"] is True,"old offer scope")
  for k in o["evseIds"]:bykey[c.norm(k)].append(o)
 national,bys=c.national(rows);positive={c.norm(k) for k in d["enServicePdcIds"]};excluded={c.norm(r["id_pdc_itinerance"]) for r in d["records"]}
 req(not positive&excluded,"status contradiction")
 locs,tariffs,source=saved(zip_path)
 by_name=collections.defaultdict(list)
 for r in rows:
  if r[5].upper()=="BUMP":by_name[n.label(r[1])].append(r)
 matches={};rev=collections.defaultdict(list);source_units=collections.defaultdict(set)
 for l in locs.values():
  for e in l["evses"]:source_units[e["evseId"]].add(l["locationId"])
  v=[r for r in by_name[n.label(l["name"])] if 111320*math.hypot(l["latitude"]-r[3],(l["longitude"]-r[4])*math.cos(math.radians(r[3])))<=10]
  if len(v)==1:matches[l["locationId"]]=v[0];rev[v[0][0]].append(l["locationId"])
 results={};fresh=copy.deepcopy(prior);fresh["directOffers"]=[];national_rows={};source_points={}
 for lid,r in matches.items():
  if len(rev[r[0]])!=1:continue
  l=locs[lid];suffixes=collections.defaultdict(list)
  for e in l["evses"]:suffixes[str(e["suffix"])].append(e)
  for k in bys[r[0]]:
   if not k.startswith("FRBMPE") or len(national[k])!=1 or k not in access or k not in positive or k in excluded or len(bykey[k])>1:continue
   es=suffixes[k[6:]]
   if len(es)!=1 or str(es[0]["identifier"])!=k[6:] or len(source_units[es[0]["evseId"]])!=1:continue
   e=es[0];gid=str(e["tariffGroupId"])
   if gid not in tariffs:continue
   t=tariffs[gid]["value"]
   if t["status"]!=200 or t["errors"] or not t["tariff"]:continue
   v=t["tariff"];rate=precise_tariff(v)
   if not rate:continue
   nr,profile,raw=national[k][0];req(nr==r and c.norm(raw)==k,"national row mismatch")
   if c.profile(profile) is None:continue
   q={"id":"bump-checkpoint-"+k.lower(),"selectionId":"bump-checkpoint-"+k.lower(),"countries":["FR"],"currency":"EUR","provider":"Bump direct","priority":132,"defaultSelected":False,"directOperatorOnly":True,"operatorAliases":["Bump"],"verifiedScope":"exact_evse","source":"Bump direct verified retained checkpoint tariff","evseIds":[raw],"pricing":{"type":"rules","minimumTotalEur":rate[1],"rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","pricePerKwh":rate[0]}]},"metadata":{"exactEvseCount":1,"tariffIds":[v["tariffId"]],"sourceCheckpointRunId":source["runId"],"sourceCheckpointArtifactId":17778356505,"sourceGenerationStartedAt":source["generationStartedAt"],"sourceObservationWindowEnd":"2026-12-24T15:06:10Z","scope":"single exact retained tariff, not full source renewal"}}
   fresh["directOffers"].append(q);national_rows[k]=r;source_points[k]={"components":{"energyEurPerKwh":rate[0],"minPriceEur":rate[1],"timeEurPerHour":None,"flatFeeEur":None}}
   results[k]={"stationId":r[0],"locationId":lid,"appEvseId":e["evseId"],"tariffGroupId":gid,"tariffSHA":c.sha(c.encode(v)),"rawEnergyEurPerKwh":v["energyEurPerKwh"],"displayedEnergyEurPerKwh":rate[0],"pricing":q["pricing"],"oldOffer":c.sha(c.encode(bykey[k][0])) if bykey[k] else None,"publicAccess":access[k]}
 return prior,ledger,bykey,fresh,national_rows,source_points,results
def stage(base,zip_path,irve,apply=False):
 signed=(base/c.DATA).read_bytes();pointer=json.loads((base/c.POINTER).read_bytes())
 req(c.sha(signed)==pointer["manifestSha256"],"signed public parent")
 outer=json.loads(signed);f=outer["files"];p,ledger,old,fresh,rows,sources,proof=candidates(base,outer,zip_path,irve)
 if KEY in p.get("sourceEvidence",{}):
  req(p["sourceEvidence"][KEY]["checkpointSHA256"]==STATE_SHA,"different previous scope")
  return {"decision":"already_retained","publication":False,"changedPaths":[]}
 # Test the actual runtime on the new exact prices and complete source semantics.
 x={"mode":"qualify","before":p,"fresh":fresh,"nationalRows":rows,"sourcePoints":sources}
 run=subprocess.run(["node","scripts/verify_bump_native.cjs"],input=json.dumps(x),text=True,capture_output=True,check=True)
 evaluated=json.loads(run.stdout);accepted=set(evaluated["acceptedKeys"])
 print("oracle summary",json.dumps({k:v if k not in ("acceptedKeys","heldKeys") else len(v) for k,v in evaluated.items()}))
 req(not evaluated["heldKeys"] and not evaluated["withheldOld"] and not evaluated["economicallyChanged"] and not evaluated["oldUncomparable"],"unproved or different economics in review")
 req(accepted==set(proof),"runtime scope incomplete")
 additions=[o for o in fresh["directOffers"] if not old[c.norm(o["evseIds"][0])]]
 req(len(additions)==1 and c.norm(additions[0]["evseIds"][0])=="FRBMPE1892" and evaluated["economicallyEquivalent"]==len(proof)-1,"unexpected exact current scope")
 merged=copy.deepcopy(p);merged["directOffers"]+=additions
 psets={c.norm(v) for o in p["directOffers"] for v in o["evseIds"]};req(len(psets)==sum(len(o["evseIds"]) for o in p["directOffers"]),"old duplicates")
 req(all(c.norm(v) not in psets for o in additions for v in o["evseIds"]),"duplicate addition")
 # Ensure exact old offer objects and every other source untouched. Old tariff date is unchanged.
 receipt={"checkpointRunId":51610993207,"checkpointArtifactId":17778356505,"checkpointSHA256":STATE_SHA,"checkpointArchiveSHA256":ZIP_SHA,"nationalArchiveSHA256":IRVE_SHA,"nationalStaticSHA256":f[c.STATIC],"nationalDynamicSHA256":f[DYNAMIC],"sourceGenerationStartedAt":"2026-12-23T15:10:28Z","observationWindowEnd":"2026-12-24T15:06:10Z","notFullSourceRenewal":True,"verifiedExisting":evaluated["economicallyEquivalent"],"added":1,"proofs":proof}
 merged["sourceEvidence"][KEY]=receipt
 assert merged["directOffers"][:-1]==p["directOffers"]
 l=[s for s in ledger["sources"] if s["id"]=="france-bump-offers"];req(len(l)==1,"source ledger")
 served=l[0]["served"];req(served["derived"]["policy"]=="bump_exact_native_retained_v1" and served["files"][PATH]==f[PATH],"retention prior contract")
 body=c.encode(merged);served["files"][PATH]=c.sha(body);served[KEY]={"checkpointArtifactId":17778356505,"checkpointSHA256":STATE_SHA,"scopeProofSHA256":c.sha(c.encode(receipt)),"verifiedExisting":receipt["verifiedExisting"],"added":1,"notFullSourceRenewal":True}
 updated={PATH:body,LEDGER:c.encode(ledger)}
 f.update({k:c.sha(v) for k,v in updated.items()})
 if apply:
  for k,v in updated.items():(base/k).write_bytes(v)
  (base/c.DATA).write_bytes(c.encode(outer)+b"\n")
 return {"decision":"accepted","publication":False,"changedPaths":sorted(updated),"receipt":served[KEY],"parentRevision":pointer["revision"],"price":additions[0]["pricing"]}
if __name__=="__main__":
 a=argparse.ArgumentParser();a.add_argument("base",type=Path);a.add_argument("checkpoint",type=Path);a.add_argument("irve",type=Path);a.add_argument("--out",type=Path,required=True);a.add_argument("--apply",action="store_true");v=a.parse_args();r=stage(v.base,v.checkpoint,v.irve,v.apply);v.out.write_bytes(c.encode(r)+b"\n");print(json.dumps(r))
