"""Native data-only admission for the exact official Bélib charging/reservation grid."""
import argparse,io,json,re,stat,subprocess,zipfile
from pathlib import Path
from stage_v9_collection import api,download,sha,utc
from stage_verified_uk_pcpr import encode,row,verified_file
from stage_belib_tariff_grid import project,verify_grid,SOURCE,BOOKING
import belib_pdf_cells_native as cells
RID="france-belib-offers"
PATH="runtime/data/v9/france-belib-offers.json"
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
DATA="data-manifest.json"
POINTER="current.json"
ORIGINAL_RUN=51356411496;ORIGINAL_JOB=158665047498;ORIGINAL_HEAD="5802182b8df10112380b525b5c4dd5ee94e69ac4"
ORIGINAL_ART=17672074006;ORIGINAL_SHA="ea8e556d1998a89a87bf536aa22254f9e6a6cdbac19c90b2856fe370887072d7"
QUAL_RUN=51357372017;QUAL_JOB=158668329031;QUAL_HEAD="83edbbcc96a82586e76018c7cbb56dcad7e42e2c"
QUAL_ART=17672399260;QUAL_SHA="3967a2df742eeebc872204a6fde5b9c69b14c03e08cddcdd513b667c971f9a39"

def extract(art,expectedSHA,expectedSize,run,head,branch,name,repo_id):
    a=api("/artifacts/"+str(art));ref=a["workflow_run"]
    if (a["id"],a["name"],a["digest"],a["size_in_bytes"],a["expired"],ref["id"],ref["head_sha"],ref["head_branch"],ref["repository_id"],ref["head_repository_id"])!=(art,name,"sha256:"+expectedSHA,expectedSize,False,run,head,branch,repo_id,repo_id):
        raise ValueError("archive metadata binding")
    raw=download(art)
    if sha(raw)!=expectedSHA or len(raw)!=expectedSize:raise ValueError("archive digest")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if set(z.namelist())!={"receipt.json","charging.bbox.xml","booking.bbox.xml"} or len(z.namelist())!=3 or z.testzip() is not None or any(stat.S_ISLNK(i.external_attr>>16) for i in z.infolist()) or sum(i.file_size for i in z.infolist())>7*1024**2:
            raise ValueError("unexpected proof layout")
        return json.loads(z.read("receipt.json")),{k:z.read(k+".bbox.xml") for k in ("charging","booking")}

def native_proof():
    original=api("/runs/"+str(ORIGINAL_RUN));qualified=api("/runs/"+str(QUAL_RUN))
    if (original["workflow_id"],original["path"],original["head_sha"],original["head_branch"],original["run_attempt"],original["event"],original["status"],original["conclusion"])!=(465557457,".github/workflows/belib-pdf-reviewed-correction-20261223.yml",ORIGINAL_HEAD,"main",1,"workflow_dispatch","completed","failure"):
        raise ValueError("original native source run identity")
    if (qualified["path"],qualified["head_sha"],qualified["head_branch"],qualified["run_attempt"],qualified["event"],qualified["status"],qualified["conclusion"])!=(".github/workflows/test-belib-pdf-scope.yml",QUAL_HEAD,"fix/belib-dynamic-pdf-cells",1,"push","completed","success") or qualified["repository"]["id"]!=original["repository"]["id"]:
        raise ValueError("exact qualified replay identity")
    oj=api("/runs/"+str(ORIGINAL_RUN)+"/jobs?per_page=100")["jobs"]
    if len(oj)!=1 or (oj[0]["id"],oj[0]["name"],oj[0]["conclusion"])!=(ORIGINAL_JOB,"collect-belib-pdf","failure"):
        raise ValueError("native source job")
    for step in ("Verify the scoped receipt and public table evidence","Retain scoped PDF evidence even if cells require review"):
        if sum(s["name"]==step and s["conclusion"]=="success" for s in oj[0]["steps"])!=1:raise ValueError("original evidence not retained")
    qj=api("/runs/"+str(QUAL_RUN)+"/jobs?per_page=100")["jobs"]
    if len(qj)!=1 or (qj[0]["id"],qj[0]["name"],qj[0]["conclusion"])!=(QUAL_JOB,"verify","success"):
        raise ValueError("offline qualification job")
    repo_id=original["repository"]["id"]
    held,old=extract(ORIGINAL_ART,ORIGINAL_SHA,14422,ORIGINAL_RUN,ORIGINAL_HEAD,"main","tcc-v9-belib-pdf-scoped-proof",repo_id)
    receipt,new=extract(QUAL_ART,QUAL_SHA,14913,QUAL_RUN,QUAL_HEAD,"fix/belib-dynamic-pdf-cells","tcc-v9-belib-pdf-offline-qualified",repo_id)
    if new!=old or held.get("status")!="held" or held.get("reason")!="pdf_header_count" or held.get("stage")!="table" or receipt.get("status")!="verified_public_pdf_tariffs":
        raise ValueError("original PDF data and qualified layout differ")
    base={k:v for k,v in held.items() if k not in ("status","reason","stage")}
    if base!={k:v for k,v in receipt.items() if k not in ("status","charging","booking","qualifiedBy")}:
        raise ValueError("qualified metadata differs from actual source")
    if (receipt.get("runId")!=ORIGINAL_RUN or receipt.get("runHead")!=ORIGINAL_HEAD or receipt.get("providerCalls")!=2 or receipt.get("publication") is not False or
        receipt.get("scope")!={"country":"FR","city":"Paris","operator":"Belib'","parkingIncluded":False,"htmlAndInventoryRefreshed":False} or
        receipt.get("qualifiedBy")!={"method":"offline_exact_retained_bbox_replay","sourceRunId":ORIGINAL_RUN,"sourceJobId":ORIGINAL_JOB,"sourceArtifactId":ORIGINAL_ART,"sourceZipSha256":ORIGINAL_SHA,"providerCalls":0}):
        raise ValueError("source scope")
    for k,url in (("charging",SOURCE),("booking",BOOKING)):
        p=receipt["pdfs"][k]
        if p["sourceUrl"]!=url or p["bboxSize"]!=len(new[k]) or p["bboxSha256"]!=sha(new[k]) or not re.fullmatch(r"[a-f0-9]{64}",p["pdfSha256"]):
            raise ValueError("exact source geometry binding")
    charging=cells.parse_charging(new["charging"]);booking=cells.parse_booking(new["booking"])
    if receipt["charging"]!=charging or receipt["booking"]!=booking:
        raise ValueError("independently replayed exact table differs")
    verify_grid(charging,booking,receipt["observedAt"])
    return {"source":"FR:belib_pdf_scoped","runId":ORIGINAL_RUN,"artifactId":ORIGINAL_ART,"sourceCommit":ORIGINAL_HEAD,
        "archiveSha256":ORIGINAL_SHA,"qualificationRunId":QUAL_RUN,"qualificationArtifactId":QUAL_ART,"qualificationArchiveSha256":QUAL_SHA,
        "sourceRetrievedAt":receipt["observedAt"],"charging":charging,"booking":booking,"pdfs":receipt["pdfs"],"sourceScope":receipt["scope"]}

def route_ok(registry):
    r=row(registry,RID)
    if r.get("countries")!=["FR"] or r.get("active") is not True or r.get("adapter")!="direct-offer-json" or r.get("path")!="data/v9/france-belib-offers.json":
        raise ValueError("active exact Bélib route")

def parent(base,engine):
    ptr=json.loads((base/POINTER).read_bytes());raw=(base/DATA).read_bytes();mf=json.loads(raw)
    if sha(raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:raise ValueError("actual parent manifest")
    route_ok(json.loads(verified_file(base,mf,REGISTRY)))
    renew=json.loads(verified_file(base,mf,RENEWALS));rr=row(renew,RID)
    if rr.get("countries")!=["FR"]:raise ValueError("France renewal")
    incumbent=verified_file(base,mf,PATH)
    return ptr,mf,renew,rr,incumbent

def evaluate(base,engine,proof,*,apply=False):
    ptr,mf,renew,rr,incumbent=parent(base,engine)
    prior=rr.get("served",{})
    if prior and (proof["runId"]<=prior["runId"] or utc(proof["sourceRetrievedAt"])<=utc(prior["sourceRetrievedAt"])):
        return {"source":"FR","decision":"unchanged_or_older","publication":False,"receipt":proof}
    old=json.loads(incumbent)
    merged,scope=project(old,proof)
    r=subprocess.run(["node","scripts/verify_belib_native.cjs"],input=json.dumps({"before":old,"after":merged}),text=True,capture_output=True,check=True)
    scope["runtime"]=json.loads(r.stdout)
    body=encode(merged)
    rr.update(disposition="accepted",served={**proof,"state":"accepted","files":{PATH:sha(body)},"derived":{"policy":"belib_exact_tariff_grid_v1","priorDataSHA":sha(incumbent),**scope}},
        selection={"collection":proof["source"],"runtimeSource":RID,"disposition":"staged","artifactId":proof["artifactId"],"runId":proof["runId"],"sourceRetrievedAt":proof["sourceRetrievedAt"]})
    files={PATH:body,RENEWALS:encode(renew)}
    mf["files"].update({p:sha(b) for p,b in files.items()})
    if apply:
        for p,b in files.items():(base/p).write_bytes(b)
        (base/DATA).write_bytes(encode(mf))
    return {"source":"FR","decision":"accepted","publication":False,"parentRevision":ptr["revision"],"receipt":proof,"scopeProof":scope,"changedPaths":sorted(files)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("country",choices=("FR",))
    parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":print(PATH);return
    if a.mode=="select":
        prior=parent(a.base,a.engine)[3].get("served",{})
        if prior.get("runId",0)>=ORIGINAL_RUN:
            r={"source":"FR","decision":"unchanged_or_older","publication":False}
        else:r=evaluate(a.base,a.engine,native_proof())
    else:
        selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
        if selected["source"]!="FR" or selected["decision"]!="accepted" or selected["publication"] is not False:
            raise ValueError("selection scope")
        actual=native_proof()
        if actual!=p:raise ValueError("qualified proof changed between admission and writer")
        r=evaluate(a.base,a.engine,actual,apply=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
