"""Admit an Atlante country projection of a verified native FR/IT collection."""
import argparse,gzip,json,subprocess
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,verified_files,download,sha,utc
from stage_verified_uk_pcpr import encode,verified_file,row
from audit_atlante_native import SOURCE,NATIVE,ROUTES,decomp,project,merge_projection,national_proof
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
DATA="data-manifest.json"
POINTER="current.json"
NATIONAL={"FR":"runtime/data/v9/france-static/all.json.gz","IT":"runtime/data/v9/italy-static/all.json.gz"}
ADAPTERS={"FR":"direct-station-gzip","IT":"atlante-italy-exact-v1"}

def route_ok(registry,country):
    rid,path,_=ROUTES[country]
    target=row(registry,rid)
    if target.get("countries")!=[country] or target.get("active") is not True or target.get("adapter")!=ADAPTERS[country] or target.get("path")!="../"+path:
        raise ValueError("Exact Atlante runtime registration changed")

def qualified_archive(art):
    meta=api("/runs/"+str(art["workflow_run"]["id"]))
    if meta["event"]!="schedule" or meta["run_attempt"]!=1:raise ValueError("not native first scheduled attempt")
    jobs=api("/runs/"+str(meta["id"])+"/jobs?per_page=100")["jobs"]
    if sum(j["name"]=="atlante-unified-renewal" and j["conclusion"]=="success" for j in jobs)!=1:raise ValueError("source job not verified")
    manifest,files=verified_files(download(art["id"]),SOURCE,art)
    if set(files)!={NATIVE}:raise ValueError("archive expected one country-paired input")
    doc=decomp(files[NATIVE])
    if doc.get("dataset")!="atlante-direct-fr-it" or doc.get("countries")!=["FR","IT"] or doc.get("currency")!="EUR" or doc.get("channel")!="cpo_direct_myatlante_without_subscription" or set(doc["countryReports"])!={"FR","IT"} or set(l.get("countryCode") for l in doc["locations"])!={"FR","IT"}:
        raise ValueError("unified scope")
    # Validate both complete country source contracts even if writing one.
    inputs={country:project(doc,country)[0] for country in ROUTES}
    receipt={"source":SOURCE,"runId":meta["id"],"artifactId":art["id"],"archiveSHA256":art["digest"].removeprefix("sha256:"),
             "sourceCommit":meta["head_sha"],"unifiedSourceSHA":sha(files[NATIVE])}
    return doc,inputs,receipt

def evaluate(base,country,engine,art,*,prior_selection=None,apply=False):
    rid,path,_=ROUTES[country]
    mf_raw=(base/DATA).read_bytes()
    mf=json.loads(mf_raw)
    ptr=json.loads((base/POINTER).read_bytes())
    if sha(mf_raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:
        raise ValueError("actual parent/engine differs")
    registry=json.loads(verified_file(base,mf,REGISTRY))
    route_ok(registry,country)
    renewal=json.loads(verified_file(base,mf,RENEWALS))
    current=row(renewal,rid)
    if current.get("countries")!=[country]:raise ValueError("wrong renewal country")
    current_served=current.get("served") or {}
    if art["id"]==current_served.get("artifactId"):
        return {"source":country,"decision":"unchanged_or_older","publication":False,"artifactId":art["id"]}
    incumbent=verified_file(base,mf,path)
    doc,inputs,receipt=qualified_archive(art)
    receipt.update(sourceRetrievedAt=doc["countryReports"][country]["completedAt"],country=country,runtimeSource=rid)
    if prior_selection is not None and receipt!=prior_selection.get("receipt"):
        raise ValueError("admitted exact source archive changed")
    if current_served.get("runId") is not None and (receipt["runId"]<=current_served["runId"] or utc(receipt["sourceRetrievedAt"])<=utc(current_served["sourceRetrievedAt"])):
        return {"source":country,"decision":"unchanged_or_older","publication":False,"receipt":receipt}
    old=decomp(incumbent)
    national_bytes=verified_file(base,mf,NATIONAL[country])
    national=decomp(national_bytes)
    bound,contradiction,national_receipt=national_proof(national,inputs[country]["locations"],country)
    merged,admitted,proof=merge_projection(old,inputs[country],country,hold_keys=contradiction)
    proof["nationalProof"]={**national_receipt,"nationalSHA":sha(national_bytes),"admittedCurrentNationalProfiles":len(set(admitted)&set(bound)),"admittedSample":next((bound[k] for k in admitted if k in bound),None)}
    witness={"country":country,"sourceId":rid,"before":old,"data":merged,"admitted":[[list(k),v] for k,v in admitted.items()]}
    result=subprocess.run(["node","scripts/verify_atlante_native.cjs"],input=json.dumps(witness),text=True,capture_output=True,check=True)
    proof["runtime"]=json.loads(result.stdout)
    report={"source":country,"decision":"accepted" if admitted else "hold_insufficient_scope","receipt":receipt,"parentRevision":ptr["revision"],
            "publication":False,"mergeProof":proof}
    if not admitted:return report
    # The source file remains in its exact historical country format, with
    # new source receipt independent of retained old observations.
    body=gzip.compress(encode(merged),mtime=0)
    state="partial" if proof["previousNotReobserved"] or proof["heldStrictCandidates"] else "accepted"
    served={**receipt,"state":state,"files":{path:sha(body)},"derived":{"policy":"atlante_exact_country_retained_v1","priorDataSHA":sha(incumbent),
            "priorReceipt":{k:current_served.get(k) for k in ("artifactId","runId","sourceRetrievedAt")},**proof}}
    current.update(disposition=state,served=served,selection={
      "collection":SOURCE,"runtimeSource":rid,"disposition":"staged","artifactId":receipt["artifactId"],"runId":receipt["runId"],"sourceRetrievedAt":receipt["sourceRetrievedAt"]})
    files={path:body,RENEWALS:encode(renewal)}
    mf["files"].update({p:sha(raw) for p,raw in files.items()})
    if apply:
        for p,raw in files.items():(base/p).write_bytes(raw)
        (base/DATA).write_bytes(encode(mf))
    return {**report,"changedPaths":sorted(files),"disposition":state}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","apply","paths"))
    parser.add_argument("country",choices=ROUTES)
    parser.add_argument("--base",type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":
        print(ROUTES[a.country][1]+"\n"+NATIONAL[a.country]);return
    if a.mode=="select":
        artifact=next(latest_candidates(SOURCE),None)
        r=evaluate(a.base,a.country,a.engine,artifact) if artifact else {"source":a.country,"decision":"no_current_verified_archive","publication":False}
    else:
        selected=json.loads(a.selection.read_bytes())
        if selected["source"]!=a.country or selected["decision"]!="accepted" or selected["publication"] is not False:
            raise ValueError("selection scope")
        ident=selected["receipt"]["artifactId"]
        metadata=api("/artifacts/"+str(int(ident)))
        if metadata["id"]!=ident:raise ValueError("artifact identity")
        art=next(candidates([metadata],SOURCE,lambda run:api("/runs/"+str(int(run)))))
        r=evaluate(a.base,a.country,a.engine,art,prior_selection=selected,apply=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
