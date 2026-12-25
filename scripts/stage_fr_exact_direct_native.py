"""Read verified Zephyre and Ze-Watt direct archives, replay exact source compiler,
then admit current exact EVSE pricing without dropping missing old data."""
import argparse,copy,gzip,json,re,subprocess,tempfile
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,verified_files,download,sha,utc,daily_job
from stage_verified_uk_pcpr import encode,row,verified_file
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
DATA="data-manifest.json"
POINTER="current.json"
ROUTES={"FR:zephyre":"zephyre","FR:zewatt":"zewatt"}

def paths(source):
    slug=ROUTES[source]
    path="runtime/data/v9/france-"+slug+"-offers.json"
    return "france-"+slug+"-offers",path

def route_ok(registry,source):
    rid,path=paths(source)
    entry=row(registry,rid)
    if entry.get("countries")!=["FR"] or entry.get("active") is not True or entry.get("adapter")!="direct-offer-json" or entry.get("path")!=path.removeprefix("runtime/"):
        raise ValueError("active source route differs")

def compact(code):return re.sub(r"[^A-Z0-9]","",str(code).upper())
def exact(doc,source):
    slug=ROUTES[source]
    if doc.get("country")!="FR" or doc.get("mode")!="verified_"+slug+"_direct" or doc.get("subscriptionOffers")!=[]:
        raise ValueError("unexpected source mode")
    ids={}
    expected_provider="Zephyre direct" if slug=="zephyre" else "Ze-Watt direct"
    prefix="FRZP1" if slug=="zephyre" else "FRZWO"
    for o in doc["directOffers"]:
        if (o.get("provider")!=expected_provider or o.get("directOperatorOnly") is not True or o.get("verifiedScope")!="exact_evse" or
            o.get("countries")!=["FR"] or o.get("currency")!="EUR" or not o.get("pricing") or o.get("networkAliases") or o.get("stationIds")):
            raise ValueError("unapproved direct offer")
        if slug=="zewatt" and o.get("metadata",{}).get("visitorStripeRequired") is not True:
            raise ValueError("guest direct scope differs")
        for code in o.get("evseIds",[]):
            key=compact(code)
            if not key.startswith(prefix) or key in ids:raise ValueError("ambiguous/cross-operator native EVSE")
            ids[key]=(code,o)
    if not ids:raise ValueError("empty exact offer source")
    return ids

def replay_source(raw,summary,offers,source):
    slug=ROUTES[source]
    stations=raw.get("stations")
    if raw.get("schemaVersion")!=1 or raw.get("country")!="FR" or raw.get("summary")!=summary or not isinstance(stations,list):
        raise ValueError("raw source identity")
    if source=="FR:zephyre":
        if raw.get("partyId")!="FR*ZP1" or raw.get("network")!="Zephyre" or summary.get("liveDetailStations")!=len(stations) or summary.get("nearbyErrors") or summary.get("detailErrors") or (raw.get("errors") or {}).get("nearby") or (raw.get("errors") or {}).get("detail"):
            raise ValueError("Zephyre technical completeness")
        source_codes=[r["evseId"] for r in stations]
        eligible={compact(r["evseId"]) for r in stations if r.get("multitenantDirectPaymentAvailable") is True and any(type(p.get("price")) in (float,int) and p["price"]>0 for p in (r.get("tariff") or {}).get("priceComponents",[]))}
        explicitly_not_direct={compact(r["evseId"]) for r in stations if r.get("multitenantDirectPaymentAvailable") is False}
    else:
        if raw.get("network")!="Ze-Watt" or summary.get("uniqueSerials")!=len(stations) or summary.get("companyErrors") or any(r.get("ok") is not True for r in stations):
            raise ValueError("Ze-Watt technical completeness")
        source_codes=[r["serial"] for r in stations]
        eligible={compact(e["idPdcItinerance"]) for r in stations if r.get("visitorStripe") is True and r.get("hasPositivePrice") is True for e in (r.get("static") or {}).get("evses",[]) if e.get("idPdcItinerance")}
        explicitly_not_direct={compact(e["idPdcItinerance"]) for r in stations if r.get("visitorStripe") is False for e in (r.get("static") or {}).get("evses",[]) if e.get("idPdcItinerance")}
    if len(set(source_codes))!=len(source_codes) or any(not x for x in source_codes) or eligible&explicitly_not_direct:
        raise ValueError("raw identity conflict")
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);snapshot=root/"snapshot.json";snapshot.write_bytes(encode(raw))
        target=root/"compiled.json"
        compiler=Path(__file__).with_name("verified_source_compilers")/(slug+".mjs")
        subprocess.run(["node",str(compiler),"--snapshot",str(snapshot),"--out",str(target)],check=True,capture_output=True,timeout=60)
        derived=json.loads(target.read_bytes())
    # Compilers include wall-clock output generation time only; all business
    # bytes and exact scope must reproduce the archived native compiler.
    def business(x):return {k:v for k,v in x.items() if k!="generatedAt"}
    if business(derived)!=business(offers):raise ValueError("exact archived compiler replay differs")
    if set(exact(offers,source))!=eligible:
        raise ValueError("raw eligible identities and compiled rules disagree")
    return explicitly_not_direct

def source_archive(source,art):
    slug=ROUTES[source]
    meta=api("/runs/"+str(art["workflow_run"]["id"]))
    jobs=api("/runs/"+str(meta["id"])+"/jobs?per_page=100")["jobs"]
    if not daily_job(meta,jobs,slug):
        if meta["event"]!="schedule" or meta["run_attempt"]!=1:raise ValueError("not native first scheduled attempt")
        if sum(j["name"]=="reviewed-renewal ("+source+")" and j["conclusion"]=="success" for j in jobs)!=1:raise ValueError("source-specific native job not verified")
    manifest,files=verified_files(download(art["id"]),source,art)
    rawpath="data/"+slug+"/france/current/"+slug+".json.gz"
    sumpath="data/"+slug+"/france/current/summary.json"
    offerspath="v9-production-runtime/data/v9/france-"+slug+"-offers.json"
    archived_compiler="scripts/"+slug+"/compile_"+slug+"_v9_offers.mjs"
    archived_extractor="scripts/"+slug+"/extract_"+slug+"_france.mjs"
    if set(files)!={rawpath,sumpath,offerspath,archived_compiler,archived_extractor}:
        raise ValueError("unexpected native source payload members "+str(sorted(files)))
    # These are retained source provenance, not executable inputs. Re-run
    # only the locally approved pinned compiler on independently signed raw.
    pinned=(Path(__file__).with_name("verified_source_compilers")/(slug+".mjs")).read_bytes()
    archived_compiler_matches=(sha(pinned)==sha(files[archived_compiler]))
    raw=json.loads(gzip.decompress(files[rawpath]));summary=json.loads(files[sumpath]);offers=json.loads(files[offerspath])
    excluded=replay_source(raw,summary,offers,source)
    receipt={"source":source,"artifactId":art["id"],"runId":meta["id"],"sourceCommit":meta["head_sha"],"archiveSHA256":art["digest"].removeprefix("sha256:"),
      "sourceRetrievedAt":summary["generatedAt"],"archivedCompilerMatchesPinned":archived_compiler_matches,"pinnedCompilerSHA":sha(pinned),"sourceFiles":{p:sha(b) for p,b in files.items()}}
    return offers,excluded,receipt

NATIONAL="runtime/data/v9/france-static/all.json.gz"
def bind_national(rows,doc,excluded,source):
    slug=ROUTES[source]
    target=exact(doc,source)
    keys=set(target)|set(excluded)
    found={}
    source_rows={}
    qualified_aliases={}
    runtime_rows={}
    for s in rows:
        for g in s[8]:
            aliases=[g[0],*(g[6] or [])]
            for k in set(compact(x) for x in aliases)&keys:
                found.setdefault(k,{})[(str(s[0]),str(g[0]))]={"stationId":s[0],"name":s[1],"operator":str(s[5]),"kind":str(g[2]).upper(),"power":g[3]}
                source_rows.setdefault(k,{})[str(s[0])]=s
    accepted=set();withdrawn=set();sample=None;reasons={};shared_same_site=0
    for k in keys:
        match=list(found.get(k,{}).values())
        reason=None
        if not match:reason="absent_current_national_id"
        elif len({str(h["stationId"]) for h in match})!=1:reason="ambiguous_current_national_id"
        else:
            h=match[0]
            operators={compact(z["operator"]) for z in match}
            known={"ZEPHYRE","ZEPHYRESAS","ZEPHYREFRZP1","ZEPHYRESASFRZP1","FRZP1ZEPHYRE","FRZP1"} if slug=="zephyre" else {"ZEWATT","ZEWATTFRZWO","ZEWATTSAS","ZEWATTSASFRZWO","FRZWOZEWATT","FRZWO"}
            if not operators or not operators<=known:
                reason="national_operator_mismatch"
            elif k in target:
                kind=str(target[k][1].get("metadata",{}).get("currentType") or "").upper()
                # Exact EVSE repeated across configurations of the same
                # physical station is not a second station identity. Ze-Watt
                # publishes one complete guest price grid for that native
                # EVSE, not a separate price by connector configuration.
                if kind in {"AC","DC"} and any(kind!=z["kind"] for z in match):
                    reason="national_connector_type_mismatch"
            if reason is None and len(match)>1:shared_same_site+=1
        if reason:
            reasons[reason]=reasons.get(reason,0)+1;continue
        if k in target:
            accepted.add(k)
            qualified_aliases[k]={m["operator"] for m in match}
            runtime_rows[k]=source_rows[k][str(match[0]["stationId"])]
            if sample is None:
                sample={**match[0],"evse":target[k][0],"pricing":target[k][1]["pricing"]}
        elif k in excluded:withdrawn.add(k)
    result=copy.deepcopy(doc)
    result["directOffers"]=[]
    for o in doc["directOffers"]:
        ids=[code for code in o["evseIds"] if compact(code) in accepted]
        if ids:
            row=copy.deepcopy(o);row["evseIds"]=ids
            # The live engine requires the literal normalized national operator
            # and exact PDC simultaneously. Scope aliases only to accepted rows.
            row["operatorAliases"]=sorted(set(o.get("operatorAliases",[]))|set().union(*(qualified_aliases[compact(v)] for v in ids)))
            row["metadata"]={**o.get("metadata",{}),"exactEvseCount":len(ids),"nativeSourceEvseCount":len(o["evseIds"])}
            result["directOffers"].append(row)
    if not accepted:raise ValueError("no valid current national scope")
    return result,withdrawn,{"nativePriced":len(target),"currentNationalExact":len(accepted),"nativeNotAdmitted":len(target)-len(accepted),
        "withdrawnCurrentNational":len(withdrawn),"sharedSamePhysicalStation":shared_same_site,"reasons":reasons,"sample":sample,"_runtimeRows":runtime_rows}

def merge(old,new,source,excluded):
    before=exact(old,source);after=exact(new,source)
    out=copy.deepcopy(new)
    old_only=set(before)-set(after)
    withdrawn=old_only&excluded
    held_keys=old_only-withdrawn
    # Omission remains a coverage gap, not a deletion. When complete current
    # source explicitly denies anonymous direct payment on an exact EVSE,
    # do not rank its archived direct price; raw history is immutable.
    groups=[]
    for o in old["directOffers"]:
        held=[k for k in o["evseIds"] if compact(k) in held_keys]
        if not held:continue
        row=copy.deepcopy(o)
        row["evseIds"]=held;row["metadata"]={**o.get("metadata",{}),"exactEvseCount":len(held),
             "retainedHistorical":True,"retainedPreviousScope":True,
             "retainedOriginalProfile":o["id"]}
        groups.append(row)
    retained_ids={x["id"] for x in groups}
    fresh=[]
    for o in out["directOffers"]:
        if o["id"] in retained_ids:
            original=o["id"]
            original_sig=sha(encode({"source":source,"pricing":o["pricing"],"ids":o["evseIds"]}))[:12]
            o["id"]=original+"-native-"+original_sig;o["selectionId"]=o["id"]
            o.setdefault("metadata",{})["nativeOriginalProfileId"]=original
        fresh.append(o)
    out["directOffers"]=fresh+groups
    current=exact(out,source)
    if set(current)!=(set(before)|set(after))-withdrawn:
        raise ValueError("residual exact coverage changed")
    changed=sum(before[k][1]["pricing"]!=after[k][1]["pricing"] for k in set(before)&set(after))
    proof={"oldPricedEVSEs":len(before),"freshPricedEVSEs":len(after),"newEVSEs":len(set(after)-set(before)),
           "heldEVSEs":len(held_keys),"withdrawnExactNotDirectEVSEs":len(withdrawn),"changedExactPrices":changed,"totalPricedEVSEs":len(current)}
    out["sourceEvidence"]={**new["sourceEvidence"],"nativeExactEvseIds":new["sourceEvidence"].get("exactEvseIds"),
        "exactEvseIds":len(current),"priceProfiles":len(out["directOffers"]),"nativeRetainedCoverage":proof}
    return out,proof

def evaluate(base,source,engine,art,*,prior_selection=None,apply=False):
    rid,path=paths(source)
    ptr=json.loads((base/POINTER).read_bytes());raw=(base/DATA).read_bytes();mf=json.loads(raw)
    if sha(raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:raise ValueError("parent manifest or engine")
    route_ok(json.loads(verified_file(base,mf,REGISTRY)),source)
    renew=json.loads(verified_file(base,mf,RENEWALS));rr=row(renew,rid)
    oldreceipt=rr.get("served",{})
    same_reviewed=oldreceipt.get("artifactId")==art["id"] and oldreceipt.get("derived",{}).get("policy")=="fr_exact_direct_retained_v1"
    if oldreceipt.get("artifactId")==art["id"] and not same_reviewed:
        return {"source":source,"decision":"unchanged_or_older","publication":False,"artifactId":art["id"]}
    incumbent=verified_file(base,mf,path)
    old=json.loads(incumbent)
    new,excluded,receipt=source_archive(source,art)
    if prior_selection is not None and prior_selection.get("receipt")!=receipt:raise ValueError("source archive changed")
    old_date=oldreceipt.get("sourceRetrievedAt") or old.get("sourceEvidence",{}).get("summary",{}).get("generatedAt") or old.get("generatedAt")
    if not same_reviewed and (utc(receipt["sourceRetrievedAt"])<=utc(old_date) or (oldreceipt.get("runId") and receipt["runId"]<=oldreceipt["runId"])):
        return {"source":source,"decision":"unchanged_or_older","receipt":receipt,"publication":False}
    national_bytes=verified_file(base,mf,NATIONAL)
    filtered,confirmed_excluded,national_proof=bind_national(json.loads(gzip.decompress(national_bytes)),new,excluded,source)
    merged,proof=merge(old,filtered,source,confirmed_excluded)
    runtime_rows=national_proof.pop("_runtimeRows")
    proof["nationalProof"]={**national_proof,"nationalSHA":sha(national_bytes)}
    r=subprocess.run(["node","scripts/verify_fr_exact_direct_native.cjs"],input=json.dumps({"before":old,"fresh":filtered,"merged":merged,"withdrawn":sorted((set(exact(old,source))&confirmed_excluded)-set(exact(filtered,source))),"nationalRows":runtime_rows}),text=True,capture_output=True,check=True)
    proof["runtime"]=json.loads(r.stdout)
    body=encode(merged)
    state="partial" if proof["heldEVSEs"] else "accepted"
    rr.update(disposition=state,served={**receipt,"state":state,"files":{path:sha(body)},"derived":{"policy":"fr_exact_direct_retained_v2","priorDataSHA":sha(incumbent),**proof}},selection={
      "collection":source,"runtimeSource":rid,"disposition":"staged","artifactId":receipt["artifactId"],"runId":receipt["runId"],"sourceRetrievedAt":receipt["sourceRetrievedAt"]})
    files={path:body,RENEWALS:encode(renew)}
    mf["files"].update({p:sha(b) for p,b in files.items()})
    if apply:
        for p,b in files.items():(base/p).write_bytes(b)
        (base/DATA).write_bytes(encode(mf))
    return {"source":source,"decision":"accepted","receipt":receipt,"publication":False,"scopeProof":proof,"parentRevision":ptr["revision"],"disposition":state,"changedPaths":sorted(files)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("source",choices=ROUTES)
    parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":print(paths(a.source)[1]+"\n"+NATIONAL);return
    if a.mode=="select":
        art=next(latest_candidates(a.source),None)
        r=evaluate(a.base,a.source,a.engine,art) if art else {"source":a.source,"decision":"no_current_verified_archive","publication":False}
    else:
        selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
        if selected["source"]!=a.source or selected["decision"]!="accepted" or selected["publication"] is not False:
            raise ValueError("selection scope")
        metadata=api("/artifacts/"+str(int(p["artifactId"])))
        art=next(candidates([metadata],a.source,lambda run:api("/runs/"+str(int(run)))))
        r=evaluate(a.base,a.source,a.engine,art,prior_selection=selected,apply=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
