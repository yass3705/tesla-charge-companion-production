"""Track current official station-dependent pricing evidence separately from
historically verified offers. This never renews a tariff or changes price bytes."""
import argparse,copy,json,re
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,verified_files,download,sha,utc
from stage_verified_uk_pcpr import encode,row,verified_file
REGISTRY="runtime/data/v9/source-registry.json"; RENEWALS="snapshot-inputs/source-renewals.json"; DATA="data-manifest.json"; POINTER="current.json"
ROUTES={"FR:etotem_official":("etotem","e-Totem",5),"FR:freshmile_official":("freshmile","Freshmile",7),"FR:qovoltis_official":("qovoltis","Qovoltis",3)}
COMPONENT="official-pricing-scope"
def paths(source):
 slug=ROUTES[source][0]
 return "france-"+slug+"-offers","runtime/data/v9/france-"+slug+"-offers.json"
def route_ok(registry,source):
 rid,path=paths(source);r=row(registry,rid)
 if r.get("countries")!=["FR"] or r.get("active") is not True or r.get("adapter")!="direct-offer-json" or r.get("path")!=path.removeprefix("runtime/"):raise ValueError("unexpected runtime route")
def contract(p,source):
 slug,operator,count=ROUTES[source]; ev=p.get("sourceEvidence",{}); src=ev.get("sources",[]); classifier=p.get("classification",{});direct=p.get("operatorDirect",{})
 if p.get("schemaVersion")!=("1.0.1" if slug=="freshmile" else "1.0.0") or p.get("dataset")!=slug+"-official-france" or p.get("operator")!=operator or p.get("country")!="FR" or p.get("publicationStatus")!="candidate_validated_source" or len(src)!=count or len({x.get("key") for x in src})!=count or not re.fullmatch(r"[a-f0-9]{64}",ev.get("relevantTariffFingerprintSha256","")):raise ValueError("wrong official source identity")
 if any(r.get("httpStatus")!=200 for r in src if slug!="etotem" or r.get("key")!="saintLouis"):raise ValueError("official source read incomplete")
 if slug=="etotem":
  if classifier.get("singleGuaranteedNationalCpoDirectTariff") is not False or classifier.get("stationOrNetworkLevelLookupRequiredForExactCpoDirect") is not True or direct.get("nationalLibertyOffer",{}).get("exactCurrentNationwideEurPerKwh") is not None or p["mobilityProviderLayer"]["classification"]!="eTotem_eMSP_and_partner_network_access":raise ValueError("unexpected e-Totem tariff scope")
 elif slug=="freshmile":
  if ev.get("officialOnly") is not True or classifier.get("singleGuaranteedNationalTariff") is not False or classifier.get("stationLevelPriceLookupRequiredForExactSimulation") is not True or classifier.get("freshmileActsAsCpoAndEmsp") is not True or direct.get("freshmileManagedStations",{}).get("nationalEurPerKwh") is not None or direct["freshmileManagedStations"].get("exactPriceLookupRequired") is not True or p["fees"]["connectionTime"].get("exactStationLookupRequired") is not True:raise ValueError("unexpected Freshmile tariff scope")
 else:
  if ev.get("officialOnly") is not True or classifier.get("singleGuaranteedNationalCpoDirectTariff") is not False or classifier.get("stationLevelPriceLookupRequiredForExactCpoDirect") is not True or direct.get("nomadOpen",{}).get("nationalEurPerKwh") is not None or direct.get("nomadGold",{}).get("monthlyFeeEur") is not None or p["roaming"].get("operatorDirect") is not False:raise ValueError("unexpected Qovoltis tariff scope")
 return {"decision":"current_official_scope_only_no_exact_tariff_reconfirmation","selectionPolicy":"station_or_network_specific","pricesUpdated":0,"tariffDateRenewed":False,"sourcePageCount":len(src),"sourcePagesSuccessful":sum(r.get("httpStatus")==200 for r in src),"unavailableSourcePages":[r["key"] for r in src if r.get("httpStatus")!=200],"sourceFingerprint":ev["relevantTariffFingerprintSha256"]}
def receipt(source,art):
 slug=ROUTES[source][0]; meta=api("/runs/"+str(art["workflow_run"]["id"]))
 if meta.get("event")!="schedule" or meta.get("run_attempt")!=1:raise ValueError("not first native source")
 prefix="reviewed-renewal ("+source+")" if slug=="etotem" else "direct-evidence ("+source+","
 jobs=api("/runs/"+str(meta["id"])+"/jobs?per_page=100")["jobs"]
 match=[j for j in jobs if j["name"].startswith(prefix) and j["conclusion"]=="success"]
 if len(match)!=1:raise ValueError("official source job not verified")
 manifest,files=verified_files(download(art["id"]),source,art)
 file=f"data/operator_direct/{slug}_official_france.json"
 if set(files)!={file,f"reports/{slug}/latest_summary.md"}:raise ValueError("unexpected official source members")
 p=json.loads(files[file]); proof=contract(p,source)
 if utc(p["generatedAt"])>utc(manifest["created_at"]):raise ValueError("evidence time exceeds collection")
 return {"source":source,"runId":meta["id"],"artifactId":art["id"],"jobId":match[0]["id"],"sourceCommit":meta["head_sha"],"sourceRetrievedAt":p["generatedAt"],"archiveSHA256":art["digest"].removeprefix("sha256:"),"evidenceFileSHA256":sha(files[file]),**proof}
def evaluate(base,source,engine,art,selected=None,apply=False):
 ptr=json.loads((base/POINTER).read_bytes()); raw=(base/DATA).read_bytes();mf=json.loads(raw)
 if sha(raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:raise ValueError("parent manifest or engine")
 route_ok(json.loads(verified_file(base,mf,REGISTRY)),source)
 rid,path=paths(source); renew=json.loads(verified_file(base,mf,RENEWALS)); rr=row(renew,rid)
 previous=rr.get("componentReceipts",{}).get(COMPONENT,{})
 if previous.get("artifactId")==art["id"]:return {"source":source,"decision":"unchanged_or_older","publication":False,"artifactId":art["id"]}
 proof=receipt(source,art)
 if selected is not None and selected["receipt"]!=proof:raise ValueError("selected evidence changed")
 if previous and utc(proof["sourceRetrievedAt"])<=utc(previous["sourceRetrievedAt"]):return {"source":source,"decision":"unchanged_or_older","publication":False,"receipt":proof}
 before=verified_file(base,mf,path); old=json.loads(before)
 prior_dates=sorted({x.get("metadata",{}).get("verificationDate") for x in old.get("directOffers",[])+old.get("subscriptionOffers",[]) if x.get("metadata",{}).get("verificationDate")})
 if (old.get("sourceEvidence") or {}).get("manualWebVerificationDate"):prior_dates.append(old["sourceEvidence"]["manualWebVerificationDate"])
 rr.setdefault("componentReceipts",{})[COMPONENT]={**proof,"offerFileAtAdmission":path,"offerFileSHAAtAdmission":sha(before),"historicalPricingEvidenceDates":sorted(set(prior_dates)),"priorOfferGeneratedAt":old.get("generatedAt"),"directOfferCountAtAdmission":len(old.get("directOffers",[])),"subscriptionOfferCountAtAdmission":len(old.get("subscriptionOffers",[]))}
 # Disposition/served tariff receipt and every pricing byte stay untouched.
 body=encode(renew)
 mf["files"][RENEWALS]=sha(body)
 if apply:
  (base/RENEWALS).write_bytes(body); (base/DATA).write_bytes(encode(mf))
 return {"source":source,"decision":"accepted","receipt":proof,"publication":False,"parentRevision":ptr["revision"],"pricingFileSHA256":sha(before),"priceDateRenewed":False,"changedPaths":[RENEWALS]}
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("source",choices=ROUTES);parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
 a=parser.parse_args()
 if a.mode=="paths":print(paths(a.source)[1]);return
 if a.mode=="select":
  art=next(latest_candidates(a.source),None)
  out=evaluate(a.base,a.source,a.engine,art) if art else {"source":a.source,"decision":"no_current_verified_archive","publication":False}
 else:
  selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
  if selected["source"]!=a.source or selected["decision"]!="accepted" or selected["publication"] is not False:raise ValueError("selection scope")
  art=next(candidates([api("/artifacts/"+str(int(p["artifactId"])))],a.source,lambda run:api("/runs/"+str(int(run)))))
  out=evaluate(a.base,a.source,a.engine,art,selected=selected,apply=True)
 print(json.dumps(out,sort_keys=True))
if __name__=="__main__":main()
