"""Admit complete native E55C Scan Pay generations without replacing unrelated or
unobserved prices. Source timestamps belong to exact current observations only."""
import argparse,copy,gzip,json,math,re,subprocess
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,verified_files,download,sha,utc
from stage_verified_uk_pcpr import encode,row,verified_file
SOURCE="FR:electric55_chain"
RID="france-e55c-exact"
PATH="snapshot-inputs/FR/direct/e55c-exact-france.json"
NAT="runtime/data/v9/france-static/all.json.gz"
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
DATA="data-manifest.json"
POINTER="current.json"
BASE="data/national/electric55_static_france.json"
FINAL="data/national/electric55_stations_france.json"
PRIOR="input/electric55_last_good.json"
PROV="reports/electric55/v9-chain-provenance.json"
POLICY="e55c_native_exact_retained_v1"
def compact(x):return re.sub(r"[^A-Z0-9]","",str(x).upper())
def route_ok(registry):
    rr=row(registry,RID)
    if rr.get("countries")!=["FR"] or rr.get("active") is not True or rr.get("adapter")!="e55c-exact-v1" or rr.get("path")!="../"+PATH:raise ValueError("unexpected E55C source route")
def point_map(x):
    if x.get("dataset")!="electric55-operated-stations-france" or x.get("country")!="FR" or x.get("operator")!="Electric 55 Charging (E55C)":raise ValueError("wrong source")
    out={}; seen=set()
    for s in x["stations"]:
        sid=compact(s["stationId"])
        if not sid or sid in seen:raise ValueError("duplicate source station")
        seen.add(sid)
        for p in s["chargePoints"]:
            key=compact(p.get("localEvseId") or p["evseId"])
            if not key.startswith("FR55C") or key in out:raise ValueError("source EVSE identity")
            out[key]=(s,p)
    return out
def runtime(doc):
    return json.loads(subprocess.run(["node","scripts/verify_e55c_native.cjs"],input=json.dumps({"mode":"normalize","doc":doc}),text=True,capture_output=True,check=True).stdout)
def source_archive(art):
    meta=api("/runs/"+str(art["workflow_run"]["id"]))
    if meta.get("event")!="schedule" or meta.get("run_attempt")!=1:raise ValueError("not first native generation")
    jobs=api("/runs/"+str(meta["id"])+"/jobs?per_page=100")["jobs"]
    source_jobs=[j for j in jobs if j["name"]=="electric55-renewal" and j["conclusion"]=="success"]
    if len(source_jobs)!=1 or not any(s["name"]=="Confirm exact parent lineage before retaining collection" and s["conclusion"]=="success" for s in source_jobs[0]["steps"]):raise ValueError("native source parent lineage not verified")
    manifest,files=verified_files(download(art["id"]),SOURCE,art)
    if set(files)!={BASE,FINAL,PRIOR,PROV,"reports/electric55/station_base_summary.md"}:raise ValueError("unexpected archive members")
    new,base,prior,prov=[json.loads(files[x]) for x in (FINAL,BASE,PRIOR,PROV)]
    if not all(prov.get(field)==sha(files[path]) for field,path in (("baseSha256",BASE),("finalSha256",FINAL),("previousSha256",PRIOR))):raise ValueError("source lineage")
    a,b=point_map(new),point_map(base)
    if set(a)!=set(b) or any(compact(a[k][0]["stationId"])!=compact(b[k][0]["stationId"]) or a[k][1].get("localEvseId")!=b[k][1].get("localEvseId") for k in a):raise ValueError("native static scope changed")
    source=new["source"]["directTariff"]
    stats=new["stats"]
    if not (source.get("fullRefresh") is True and source.get("checkedAt")==source.get("lastFullRefreshAt") and source.get("nationalOwnEmspOnlyVerified") is True and source.get("observedApplicableMethods")==["ROAMING_EMPS"] and source.get("dynamicStatusRequested") is False and new["tccIntegration"].get("ownEmspSoleSourcePromotedToDirect") is True and stats["directTariffFetchFailureCount"]==0 and stats["directTariffEndpointNotFoundCount"]==0 and len(a)==stats["chargePointCount"] and len(new["stations"])==stats["stationCount"] and stats["chargePointCountWithDirectPaymentLink"]==stats["chargePointCountWithVerifiedDirectPayment"]==stats["e55cMapLinksMatchedToStaticInventory"]==sum(p.get("directAccess",{}).get("available") is True for s,p in a.values())):raise ValueError("native complete sole-source tariff evidence unavailable")
    if utc(source["checkedAt"])>utc(manifest["created_at"]):raise ValueError("source time exceeds manifest")
    receipt={"source":SOURCE,"runId":meta["id"],"artifactId":art["id"],"jobId":source_jobs[0]["id"],"sourceCommit":meta["head_sha"],"sourceRetrievedAt":source["checkedAt"],"sourceInventoryGeneratedAt":new["generatedAt"],"archiveSHA256":art["digest"].removeprefix("sha256:"),"sourceFiles":{k:sha(v) for k,v in files.items()},"sourceLineage":prov}
    return new,receipt
def scope(rows,new,offers):
    new_pts=point_map(new);found={};wanted=set(offers)
    for s in rows:
        for g in s[8]:
            for k in set(compact(v) for v in [g[0],*(g[6] or [])])&wanted:
                found.setdefault(k,{})[(str(s[0]),str(g[0]))]=(s,g)
    accepted={};runtime_rows={};reasons={};sample=None
    for k,o in offers.items():
        st,p=new_pts[k];matches=list(found.get(k,{}).values());reason=None
        if p.get("directAccess",{}).get("available") is not True:reason="no_current_exact_direct_access"
        elif not matches:reason="missing_exact_national"
        elif len({s[0] for s,g in matches})!=1:reason="ambiguous_current_national"
        elif any(compact(s[5]) not in {"ELECTRIC55CHARGING","ELECTRIC55CHARGINGE55C","E55C"} for s,g in matches):reason="operator_mismatch"
        elif any(compact(s[0])!=compact(st["stationId"]) for s,g in matches):reason="station_identity_mismatch"
        elif any(math.hypot((s[3]-st["coordinates"]["latitude"])*111000,(s[4]-st["coordinates"]["longitude"])*111000*math.cos(math.radians(s[3])))>20 for s,g in matches):reason="station_coordinate_mismatch"
        elif any(p.get("kind")!=g[2] or abs(float(p.get("powerKw") or 0)-float(g[3] or 0))>0.5 for s,g in matches):reason="connector_profile_diff"
        if reason:reasons[reason]=reasons.get(reason,0)+1;continue
        accepted[k]=o;runtime_rows[k]=matches[0][0]
        if sample is None:
            s,g=matches[0];sample={"evse":k,"stationId":s[0],"name":s[1],"latitude":s[3],"longitude":s[4],"power":g[3],"kind":g[2],"pricing":o["pricing"]}
    if not accepted:raise ValueError("no exact national scope")
    # Prove actual engine operator and PDC matching with unmodified adapter.
    checked=subprocess.run(["node","scripts/verify_e55c_native.cjs"],input=json.dumps({"mode":"scope","doc":new,"keys":list(accepted),"nationalRows":runtime_rows}),text=True,capture_output=True)
    if checked.returncode:raise ValueError("actual E55C runtime scope/session verification: "+checked.stderr[-1200:])
    q=json.loads(checked.stdout)
    return accepted,{"reasons":reasons,"runtime":q,"sample":sample}
def merge(old,new,oldoffers,newoffers,accepted,receipt):
    candidate=copy.deepcopy(new)
    previous_pts=point_map(old)
    current_pts=point_map(candidate)
    old_profiles={p["profileId"]:p for p in old["directTariffProfiles"]}
    profiles={p["profileId"]:p for p in candidate["directTariffProfiles"]}
    if len(profiles)!=len(candidate["directTariffProfiles"]) or len(old_profiles)!=len(old["directTariffProfiles"]):raise ValueError("ambiguous profile ID")
    retained=set(oldoffers)-set(accepted)
    # Keep raw source archive immutable. In this derived tariff-only payload
    # rejected current pricing does not become an offer.
    for k in set(newoffers)-set(accepted):
        p=current_pts[k][1]
        p["tccHeldNativePricing"]=p["pricing"]
        p["pricing"]={"status":"not_admitted_current_national_scope"}
    source_time=old["source"]["directTariff"]["checkedAt"]
    stations={compact(s["stationId"]):s for s in candidate["stations"]}
    for k in retained:
        source,point=previous_pts[k]
        retained_point=copy.deepcopy(point)
        profile=copy.deepcopy(old_profiles[point["pricing"]["profileId"]])
        original=profile["profileId"]
        if original in profiles and profiles[original]!=profile:
            profile["profileId"]=original+"-retained-"+sha(encode(profile))[:12]
        if profile["profileId"] in profiles and profiles[profile["profileId"]]!=profile:raise ValueError("ambiguous retained profile")
        profiles[profile["profileId"]]=profile
        retained_point["pricing"]["profileId"]=profile["profileId"]
        retained_point["tccRetainedLegacy"]={"sourceVerifiedAt":point.get("tccRetainedLegacy",{}).get("sourceVerifiedAt") or source_time,"reason":"current_exact_scope_unconfirmed"}
        if k in current_pts:
            s,prior_point=current_pts[k]
            s["chargePoints"][s["chargePoints"].index(prior_point)]=retained_point
        else:
            sid=compact(source["stationId"])
            if sid not in stations:
                s=copy.deepcopy(source);s["chargePoints"]=[];s["offers"]=[];candidate["stations"].append(s);stations[sid]=s
            stations[sid]["chargePoints"].append(retained_point)
    candidate["directTariffProfiles"]=list(profiles.values())
    for s in candidate["stations"]:s["chargePointCount"]=len(s["chargePoints"])
    candidate["stats"]={**candidate["stats"],"nativeCurrentStationCount":new["stats"]["stationCount"],"nativeCurrentChargePointCount":new["stats"]["chargePointCount"],"nativeCurrentPricedPointCount":new["stats"]["chargePointCountWithMachineReadablePricing"],"stationCount":len(candidate["stations"]),"chargePointCount":len(point_map(candidate)),"chargePointCountWithMachineReadablePricing":len(accepted)+len(retained)}
    candidate["tccNativeReceipt"]={"sourceVerifiedAt":receipt["sourceRetrievedAt"],"actualArtifact":receipt["artifactId"],"currentExact":len(accepted),"retainedPrevious":len(retained),"rejectedCurrent":len(set(newoffers)-set(accepted))}
    out=runtime(candidate)
    exp={**oldoffers,**accepted}
    if set(out)!=set(exp) or any(out[k]["pricing"]!=o["pricing"] for k,o in exp.items()):raise ValueError("effective E55C scope changed")
    return candidate,{"before":len(oldoffers),"currentExact":len(accepted),"new":len(set(accepted)-set(oldoffers)),"changed":sum(oldoffers[k]["pricing"]!=o["pricing"] for k,o in accepted.items() if k in oldoffers),"retained":len(retained),"heldCurrent":len(set(newoffers)-set(accepted)),"after":len(out)}
def evaluate(base,engine,art,selected=None,apply=False):
    ptr=json.loads((base/POINTER).read_bytes()); raw=(base/DATA).read_bytes();mf=json.loads(raw)
    if sha(raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:raise ValueError("parent manifest or engine")
    route_ok(json.loads(verified_file(base,mf,REGISTRY)))
    renew=json.loads(verified_file(base,mf,RENEWALS)); rr=row(renew,RID); oldreceipt=rr.get("served",{})
    if oldreceipt.get("artifactId")==art["id"]:return {"source":SOURCE,"decision":"unchanged_or_older","publication":False,"artifactId":art["id"]}
    incumbent=verified_file(base,mf,PATH); old=json.loads(incumbent)
    new,receipt=source_archive(art)
    if selected and selected["receipt"]!=receipt:raise ValueError("selected archive changed")
    olddate=oldreceipt.get("sourceRetrievedAt") or old["source"]["directTariff"]["checkedAt"]
    if utc(receipt["sourceRetrievedAt"])<=utc(olddate) or (oldreceipt.get("runId") and receipt["runId"]<=oldreceipt["runId"]):return {"source":SOURCE,"decision":"unchanged_or_older","publication":False,"receipt":receipt}
    national=verified_file(base,mf,NAT);oldoffers=runtime(old);newoffers=runtime(new)
    accepted,proof=scope(json.loads(gzip.decompress(national)),new,newoffers)
    candidate,derived=merge(old,new,oldoffers,newoffers,accepted,receipt)
    derived.update({"policy":POLICY,"nationalProof":{**proof,"nationalSHA":sha(national)},"priorDataSHA":sha(incumbent)})
    body=encode(candidate);state="partial" if derived["retained"] or derived["heldCurrent"] else "accepted"
    rr.update(disposition=state,served={**receipt,"state":state,"files":{PATH:sha(body)},"derived":derived},
        selection={"collection":SOURCE,"runtimeSource":RID,"disposition":"staged","artifactId":receipt["artifactId"],"runId":receipt["runId"],"sourceRetrievedAt":receipt["sourceRetrievedAt"]})
    files={PATH:body,RENEWALS:encode(renew)}
    mf["files"].update({p:sha(b) for p,b in files.items()})
    if apply:
        for p,b in files.items():(base/p).write_bytes(b)
        (base/DATA).write_bytes(encode(mf))
    return {"source":SOURCE,"decision":"accepted","receipt":receipt,"publication":False,"scopeProof":derived,"parentRevision":ptr["revision"],"disposition":state,"changedPaths":sorted(files)}
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("source",choices=[SOURCE]);parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":print(PATH+"\n"+NAT);return
    if a.mode=="select":
        art=next(latest_candidates(SOURCE),None)
        r=evaluate(a.base,a.engine,art) if art else {"source":SOURCE,"decision":"no_current_verified_archive","publication":False}
    else:
        selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
        if selected["source"]!=SOURCE or selected["decision"]!="accepted" or selected["publication"] is not False:raise ValueError("selection scope")
        art=next(candidates([api("/artifacts/"+str(int(p["artifactId"])))],SOURCE,lambda run:api("/runs/"+str(int(run)))))
        r=evaluate(a.base,a.engine,art,selected=selected,apply=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
