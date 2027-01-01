"""Read-only same-run receipt binding for the weekly Electra qualification.
This never calls the supplier, modifies a checkpoint or publishes runtime data.
"""
import argparse,datetime,hashlib,io,json,os,subprocess,zipfile
from pathlib import Path
import native_electra_homogeneous_review as n
from stage_v9_collection import native_start
LAB="yass3705/tesla-charge-companion-data-lab"
PROD="https://github.com/yass3705/tesla-charge-companion-production.git"
RID=1339783323; WF=425938005
def require(ok,why):
    if not ok:raise ValueError(why)
def api(path,*,binary=False):
    b=subprocess.check_output(["gh","api","repos/"+LAB+"/"+path],timeout=90)
    return b if binary else json.loads(b)
def run_identity(r):
    return r["repository"]["id"]==RID and r["workflow_id"]==WF and r["head_branch"]=="main" and native_start(r)
def job(run,predicate):
    j=api(f"actions/runs/{run['id']}/jobs?per_page=100")
    require(j["total_count"]==len(j["jobs"]),"incomplete_job_listing")
    a=[x for x in j["jobs"] if predicate(x["name"])]
    require(len(a)==1 and a[0]["run_id"]==run["id"] and a[0]["head_sha"]==run["head_sha"] and a[0]["status"]=="completed","producer_job")
    return a[0]
def artifact(run,name):
    a=api(f"actions/runs/{run['id']}/artifacts?per_page=100")
    require(a["total_count"]==len(a["artifacts"]),"incomplete_artifact_listing")
    hits=[x for x in a["artifacts"] if x["name"]==name]
    require(len(hits)==1,"artifact_missing_or_ambiguous")
    return checked_artifact(run,hits[0])
def checked_artifact(run,a):
    o=a["workflow_run"]
    require(not a["expired"] and o["id"]==run["id"] and o["head_sha"]==run["head_sha"] and o["head_branch"]=="main" and o["repository_id"]==RID,"artifact_origin")
    return a
def download(a,p):
    b=api(f"actions/artifacts/{a['id']}/zip",binary=True);d=hashlib.sha256(b).hexdigest()
    require(a["digest"]=="sha256:"+d and len(b)==a["size_in_bytes"],"artifact_integrity")
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),"archive_crc")
    p.write_bytes(b);return d
def validate_canonical(p,source):
    with zipfile.ZipFile(p) as z:
        m=json.loads(z.read("manifest.json"));require(len(m["sources"])==1,"source_manifest")
        r=m["sources"][0];require(r["source"]==source and r["status"]=="ok","canonical_source_status")
        prefix="objects/"+source.replace(":","_")+"/"+r["artifact_set_sha256"]+"/"
        require(set(z.namelist())=={"manifest.json"}|{prefix+x["path"] for x in r["files"]},"canonical_entries")
        for x in r["files"]:
            raw=z.read(prefix+x["path"]);require(hashlib.sha256(raw).hexdigest()==x["sha256"],"canonical_file_digest")
def typed_partial(diag,raw_sha):
    p=diag.get("provisionalCheckpoint") or {}
    return (diag.get("failureCategory")=="electra_identity_drift_partial" and not diag.get("providerRefusal") and not diag.get("retryAfterSeconds")
            and p.get("smallIdentityDrift") is True and p.get("checkpointReason")=="identity_drift_partial" and p.get("sha256")==raw_sha)
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,required=True);a=a.parse_args()
    require(os.getenv("GITHUB_REPOSITORY")==LAB and os.getenv("GITHUB_REF")=="refs/heads/main" and os.getenv("GITHUB_EVENT_NAME")=="schedule" and os.getenv("SLOT")=="47 4 * * 1","weekly_scope")
    current=api("actions/runs/"+os.environ["GITHUB_RUN_ID"]);require(run_identity(current) and current["head_sha"]==os.getenv("GITHUB_SHA"),"run_context")
    j=job(current,lambda s:s=="reviewed-renewal (FR:electra_platform)")
    a.out.mkdir();src=a.out/"electra.zip"; reason=None
    if j["conclusion"]=="success":
        ea=artifact(current,"tcc-v9-collection-FR_electra_platform");es=download(ea,src);validate_canonical(src,"FR:electra_platform");member="source-locations.json.gz"
    elif j["conclusion"]=="failure":
        da=artifact(current,"tcc-v9-failure-FR_electra_platform");dp=a.out/"diagnostic.zip";ds=download(da,dp)
        with zipfile.ZipFile(dp) as z:
            paths=[x for x in z.namelist() if x.endswith("/diagnostic.json")];require(len(paths)==1,"diagnostic_identity");diag=json.loads(z.read(paths[0]))
        require(diag.get("failureCategory")=="electra_identity_drift_partial","not_typed_drift")
        ea=artifact(current,"tcc-v9-electra-partial-review");es=download(ea,src);member="partial-source-locations.json.gz"
        rr=n.archive_file(src,es,member)
        require(typed_partial(diag,hashlib.sha256(rr).hexdigest()),"unbound_partial_checkpoint")
        reason="electra_identity_drift_partial"
    else:raise ValueError("unapproved_source_result")
    base=a.out/"public"
    subprocess.run(["git","clone","-q","--filter=blob:none","--no-checkout","--single-branch","--depth=2","-b","v9-public-data",PROD,str(base)],check=True,timeout=120)
    subprocess.run(["git","-C",str(base),"sparse-checkout","set","--no-cone","/current.json","/data-manifest.json","/runtime/data/v9/france-static/all.json.gz","/runtime/data/v9/france-irve-dynamic-status.json.gz","/snapshot-inputs/source-renewals.json","/snapshot-inputs/FR/irve-source-review.json.gz","/snapshot-inputs/FR/platforms/electra/"],check=True,timeout=120)
    subprocess.run(["git","-C",str(base),"checkout","-q","v9-public-data"],check=True,timeout=120)
    pointer=json.loads((base/"current.json").read_bytes());mf=(base/"data-manifest.json").read_bytes();require(n.core.sha(mf)==pointer["manifestSha256"],"signed_parent")
    ledger=n.core.read(base,json.loads(mf)["files"],"snapshot-inputs/source-renewals.json")
    ir=[s["served"] for s in ledger["sources"] if s["id"]=="france-national"];require(len(ir)==1,"national_receipt")
    rec=ir[0];irun=api("actions/runs/"+str(rec["runId"]))
    require(run_identity(irun) and irun["status"]=="completed","national_run")
    ij=job(irun,lambda s:s.startswith("restored-national-direct (") and "FR:irve_national" in s and "FR_irve_national" in s)
    require(ij["conclusion"]=="success","national_job")
    ia=checked_artifact(irun,api("actions/artifacts/"+str(rec["artifactId"])))
    require(ia["name"]=="tcc-v9-collection-FR_irve_national","national_artifact_name")
    ip=a.out/"irve.zip";ids=download(ia,ip);validate_canonical(ip,"FR:irve_national")
    out=a.out/"review.json";cmd=["python3",str(Path(n.__file__)),"--base",str(base),"--manifest-sha",pointer["manifestSha256"],"--source",str(src),"--source-sha",es,"--source-member",member,"--irve",str(ip),"--irve-sha",ids,"--out",str(out)]
    if reason:cmd+=["--typed-partial",reason]
    env={k:v for k,v in os.environ.items() if not any(w in k.upper() for w in ("TOKEN","SECRET","PASSWORD","API_KEY"))}
    subprocess.run(cmd,check=True,env=env,timeout=180)
    report=json.loads(out.read_bytes());require(report["publication"] is False,"no_publication")
    receipt={"sourceRunId":current["id"],"sourceJobId":j["id"],"sourceArtifactId":ea["id"],"sourceArchiveSha256":es,"nationalRunId":irun["id"],"nationalArtifactId":ia["id"],"nationalArchiveSha256":ids,"publicRevision":pointer["revision"],"publicManifestSha256":pointer["manifestSha256"],"reviewSha256":n.core.sha(out.read_bytes()),"candidateCount":len(report["candidates"]),"mode":"review_only","publication":False}
    (a.out/"receipt.json").write_bytes(n.core.encode(receipt)+b"\n")
    print(json.dumps(receipt))
if __name__=="__main__":main()
