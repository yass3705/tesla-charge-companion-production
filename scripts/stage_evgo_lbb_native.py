"""Native independent EVGO and La Borne Bleue admission. No supplier requests."""
import argparse,copy,gzip,json,tempfile,subprocess
from collections import Counter
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,download,materialize,sha,utc,LBB,LBB_REL
from stage_verified_uk_pcpr import encode,row,verified_file
from v9_evgo_refresh import qualify,coverage,runtime_coverage,evgo_status,REL
from qualify_v9_france_lbb import left_join
from assemble_v9_live_fr_preview import direct_rules
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
DATA="data-manifest.json"
POINTER="current.json"
NATIONAL="runtime/data/v9/france-static/all.json.gz"
MA="MA:evgo"
ROUTES={MA:("morocco-evgo-native","snapshot-inputs/MA/sources/evgo-production.json","snapshot-inputs/MA/evgo-refresh-receipt.json"),
LBB:("france-labornebleue-live","snapshot-inputs/FR/direct/labornebleue-direct.json","snapshot-inputs/FR/labornebleue-renewal.json")}
MA_MANIFEST="snapshot-inputs/MA/manifest.json"
POLICY="native_evgo_lbb_retention_v1"
def paths(source):
    _,p,r=ROUTES[source]
    return (p,r,MA_MANIFEST if source==MA else NATIONAL)
def route_ok(registry,source):
    rid,p,_=ROUTES[source]; r=row(registry,rid)
    if (r.get("countries")!=[source[:2]] or r.get("active") is not True or r.get("path")!="../"+p or
            r.get("adapter")!=("morocco-public-v1" if source==MA else "direct-offer-json") or
            (source==MA and r.get("profile")!="evgo-production-local")):raise ValueError("unexpected source route")
def evgo_merge(old,new):
    before=coverage(old);after=runtime_coverage(new)
    old_owner={k:s for s,ks in before.items() for k in ks};new_owner={k:s for s,ks in after.items() for k in ks}
    if any(old_owner[k]!=new_owner[k] for k in old_owner.keys()&new_owner.keys()):raise ValueError("EVGO moved EVSE")
    # Inventory disappearance is not established by one snapshot. Hold absent
    # identities; mark their status unknown, never pretend a fresh observation.
    def key(v):return str(v).strip()
    out=copy.deepcopy(new); by={key(s["locationId"]):s for s in out["stations"]}; held=0; changed=0
    for s in old["stations"]:
        sid=key(s["locationId"])
        for e in s["evses"]:
            k=key(e["id"])
            if k in new_owner:
                fresh=next(v for v in by[sid]["evses"] if key(v["id"])==k)
                changed+=evgo_status(e)!=evgo_status(fresh)
                if e.get("priceMAD") is not None and e.get("tariffId") is not None and fresh.get("priceMAD") is None:
                    # No price admitted here: retain raw price only if the
                    # tariff identifier is unchanged, and do not rank it.
                    if e.get("tariffId")==fresh.get("tariffId"):fresh["previousUnverifiedPriceMAD"]=e["priceMAD"]
                continue
            if sid not in by:
                by[sid]={**copy.deepcopy(s),"evses":[]};out["stations"].append(by[sid])
            missing={**copy.deepcopy(e),"status":None,"isAvailable":False,"isLongTermUnavailable":False,"isTemporarilyUnavailable":False,
                     "operational_class":"unknown","retainedPreviousObservation":True}
            by[sid]["evses"].append(missing);held+=1
    pts=[e for s in out["stations"] for e in s["evses"]]
    if held:
        out["summary"].update(station_count=len(out["stations"]),evse_count=len(pts),
            native_status_counts=dict(Counter(str(e.get("status") or "unresolved") for e in pts)),
            operational_class_counts=dict(Counter(evgo_status(e) for e in pts)),
            charge_point_model_counts=dict(Counter(e.get("chargePointModel") or "unknown" for e in pts)),
            evse_count_with_model_encoded_power_candidate=sum(e.get("powerCandidateKW") is not None for e in pts),
            station_count_with_model_encoded_power_candidate=sum(any(e.get("powerCandidateKW") is not None for e in s["evses"]) for s in out["stations"]),
            station_count_with_native_geo=len(out["stations"]))
    if set().union(*runtime_coverage(out).values())!=old_owner.keys()|new_owner.keys():raise ValueError("EVGO inventory lost")
    return out,{"freshStations":len(after),"freshEVSEs":len(new_owner),"heldEVSEs":held,
                "newEVSEs":len(new_owner.keys()-old_owner.keys()),"statusChanges":changed,"pricesUpdated":0,"tariffDateRenewed":False}
def lbb_index(rows):
    index={}
    ids=set()
    for o in rows:
        if o["id"] in ids or o.get("currency")!="EUR" or o.get("verifiedScope")!="exact_evse" or len(o["stationIds"])!=1 or not o["evseIds"]:
            raise ValueError("invalid LBB offer identity")
        ids.add(o["id"])
        for k in o["evseIds"]:
            from audit_france_emsp_assignments import norm
            k=norm(k)
            if not k or k in index:raise ValueError("duplicate LBB EVSE scope")
            index[k]=o
    return index
def merge_lbb(old,fresh):
    from audit_france_emsp_assignments import norm
    out=copy.deepcopy(fresh);proof={}
    for channel in ("directOffers","subscriptionOffers"):
        a=lbb_index(old[channel]);b=lbb_index(fresh[channel]);held=set(a)-set(b)
        if any(a[k]["stationIds"]!=b[k]["stationIds"] or a[k]["connectorKinds"]!=b[k]["connectorKinds"] for k in set(a)&set(b)):
            raise ValueError("LBB physical scope conflict")
        residual=[]
        for o in old[channel]:
            keys=[v for v in o["evseIds"] if norm(v) in held]
            if keys:
                z=copy.deepcopy(o);z["evseIds"]=keys;z["metadata"]={**o.get("metadata",{}),"retainedHistorical":True}
                residual.append(z)
        retained_ids={x["id"] for x in residual}
        for o in out[channel]:
            if o["id"] in retained_ids:o["id"]+="-native-"+sha(encode({"ids":o["evseIds"],"pricing":o["pricing"]}))[:12]
        out[channel]+=residual
        if set(lbb_index(out[channel]))!=set(a)|set(b):raise ValueError("LBB coverage lost")
        proof[channel]={"freshEVSEs":len(b),"heldEVSEs":len(held),"newEVSEs":len(set(b)-set(a)),
                        "changedPrices":sum(a[k]["pricing"]!=b[k]["pricing"] for k in set(a)&set(b))}
    return out,proof
def evaluate(base,source,engine,art,prior_selection=None,apply=False):
    rid,path,receipt_path=ROUTES[source]
    pointer=json.loads((base/POINTER).read_bytes()); raw=(base/DATA).read_bytes();mf=json.loads(raw)
    if sha(raw)!=pointer["manifestSha256"] or mf["engine"]!=engine:raise ValueError("parent manifest or engine")
    route_ok(json.loads(verified_file(base,mf,REGISTRY)),source)
    renew=json.loads(verified_file(base,mf,RENEWALS)); rr=row(renew,rid); prior=rr.get("served",{})
    old_raw=verified_file(base,mf,path);old=json.loads(old_raw)
    verified_file(base,mf,receipt_path)
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/"source"
        receipt=materialize(download(art["id"]),source,art,target,evgo_baseline=old if source==MA else None)
        if prior_selection is not None and prior_selection.get("receipt")!=receipt:raise ValueError("source archive changed")
        if (prior.get("artifactId")==art["id"] or utc(receipt["sourceRetrievedAt"])<=utc(prior["sourceRetrievedAt"]) or
                receipt["runId"]<=prior["runId"]):
            return {"source":source,"decision":"unchanged_or_older","publication":False,"receipt":receipt}
        if source==MA:
            body=(target/REL).read_bytes();new=qualify(old,body,receipt);result,proof=evgo_merge(old,new)
            if proof["heldEVSEs"]==0: result_raw=body
            else:result_raw=encode(result)
            check=subprocess.run(["node","-e","const a=require('./runtime-owned/assets/v9/adapters/morocco-public.js');const fs=require('fs');const d=JSON.parse(fs.readFileSync(0,'utf8'));const s=a.normalizeEvgoDataset(d);if(s.length!==d.summary.station_count||s.reduce((n,x)=>n+x.evses.length,0)!==d.summary.evse_count||s.some(x=>x.offers.length))throw Error('EVGO runtime mismatch');console.log(JSON.stringify({stations:s.length,evses:d.summary.evse_count,rankableOffers:0}));"],input=json.dumps(result),text=True,capture_output=True,check=True)
            proof["runtime"]=json.loads(check.stdout)
            m=json.loads(verified_file(base,mf,MA_MANIFEST))
            m["knownSourceCounts"]["EVGO"]={"stations":len(result["stations"]),"evses":result["summary"]["evse_count"]}
            extra={MA_MANIFEST:encode(m)}
        else:
            national=verified_file(base,mf,NATIONAL)
            provider=json.loads(gzip.decompress((target/LBB_REL).read_bytes()))
            stations,held,total=left_join(provider,json.loads(gzip.decompress(national)))
            direct,subs,unsupported=direct_rules(stations,provider["scope"]["subscriptionAnnualFeeEur"])
            if not direct or len(direct)+len(subs)+sum(held.values())+unsupported!=total:raise ValueError("LBB qualification did not reconcile")
            result,proof=merge_lbb(old,{"country":"FR","generatedAt":receipt["sourceRetrievedAt"],"directOffers":direct,"subscriptionOffers":subs})
            proof.update(heldConfigurations=dict(held),unsupportedRules=unsupported,nationalSha256=sha(national))
            result_raw=encode(result);extra={}
    partial=bool(proof["heldEVSEs"] if source==MA else sum(proof[c]["heldEVSEs"] for c in ("directOffers","subscriptionOffers")) or proof["heldConfigurations"] or proof["unsupportedRules"])
    state="partial" if partial else "accepted"
    local_receipt={**receipt,"state":state,"nativeAdmission":proof}
    files={path:result_raw,receipt_path:encode(local_receipt),**extra}
    rr.update(disposition=state,served={**receipt,"state":state,"files":{p:sha(b) for p,b in files.items()},"derived":{"policy":POLICY,**proof}},
              selection={"collection":source,"runtimeSource":rid,"disposition":"staged","artifactId":receipt["artifactId"],"runId":receipt["runId"],"sourceRetrievedAt":receipt["sourceRetrievedAt"]})
    files[RENEWALS]=encode(renew)
    mf["files"].update({p:sha(b) for p,b in files.items()})
    if apply:
        for p,b in files.items():(base/p).write_bytes(b)
        (base/DATA).write_bytes(encode(mf))
    return {"source":source,"decision":"accepted","receipt":receipt,"publication":False,"scopeProof":proof,"parentRevision":pointer["revision"],"disposition":state,"changedPaths":sorted(files)}
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("source",choices=ROUTES)
    parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":
        print("\n".join(paths(a.source)));return
    if a.mode=="select":
        art=next(latest_candidates(a.source),None)
        r=evaluate(a.base,a.source,a.engine,art) if art else {"source":a.source,"decision":"no_current_verified_archive","publication":False}
    else:
        selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
        if selected["source"]!=a.source or selected["decision"]!="accepted" or selected["publication"] is not False:raise ValueError("selection scope")
        art=next(candidates([api("/artifacts/"+str(int(p["artifactId"])))],a.source,lambda run:api("/runs/"+str(int(run)))))
        r=evaluate(a.base,a.source,a.engine,art,prior_selection=selected,apply=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
