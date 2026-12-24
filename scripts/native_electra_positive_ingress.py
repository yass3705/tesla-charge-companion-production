"""Recompute the official native weekly exact review against the signed current
public parent. Stage only in a disposable local clone; no remote write.
"""
import argparse,gzip,hashlib,json,subprocess,zipfile
from pathlib import Path
import native_electra_homogeneous_review as n
import native_electra_review_scheduled as sch
import stage_electra_native_positive as stage
from stage_electra_scoped import encode,read,sha,DATA

def qualify_meta(run,review_job,source_job,receipt):
    sch.require(sch.run_identity(run) and run["status"]=="completed","not a completed scheduled main run")
    sch.require(review_job["conclusion"]=="success" and review_job["name"]=="electra-homogeneous-native-review","review job")
    sch.require(source_job["name"]=="reviewed-renewal (FR:electra_platform)" and source_job["conclusion"] in {"success","failure"},"source job")
    sch.require(receipt["sourceRunId"]==run["id"] and receipt["sourceJobId"]==source_job["id"] and receipt["publication"] is False and receipt["mode"]=="review_only","source lineage")
    for j in (review_job,source_job):
        sch.require(j["run_id"]==run["id"] and j["head_sha"]==run["head_sha"] and j["status"]=="completed","job lineage")

def source_archive(run,j,receipt,work):
    src=work/"source.zip";partial=None
    if j["conclusion"]=="success":
        a=sch.artifact(run,"tcc-v9-collection-FR_electra_platform");d=sch.download(a,src);sch.validate_canonical(src,"FR:electra_platform")
        member="source-locations.json.gz"
    else:
        a=sch.artifact(run,"tcc-v9-failure-FR_electra_platform");diag=work/"diagnostic.zip";sch.download(a,diag)
        with zipfile.ZipFile(diag) as z:
            p=[x for x in z.namelist() if x.endswith("/diagnostic.json")];sch.require(len(p)==1,"diagnostic identity");q=json.loads(z.read(p[0]))
        a=sch.artifact(run,"tcc-v9-electra-partial-review");d=sch.download(a,src);member="partial-source-locations.json.gz"
        rr=n.archive_file(src,d,member);sch.require(sch.typed_partial(q,sha(rr)),"typed terminal drift missing");partial="electra_identity_drift_partial"
    sch.require(a["id"]==receipt["sourceArtifactId"] and d==receipt["sourceArchiveSha256"],"source receipt mismatch")
    raw=n.archive_file(src,d,member);doc=json.loads(gzip.decompress(raw));return doc,sha(raw),n.coverage(doc,partial)

def current_national(base,outer,work):
    f=outer["files"];ledger=read(base,f,"snapshot-inputs/source-renewals.json")
    rows=[s["served"] for s in ledger["sources"] if s["id"]=="france-national"];sch.require(len(rows)==1,"national receipt")
    q=rows[0];r=sch.api("actions/runs/"+str(q["runId"]))
    sch.require(sch.run_identity(r) and r["status"]=="completed","national run")
    j=sch.job(r,lambda s:s.startswith("restored-national-direct (") and "FR:irve_national" in s and "FR_irve_national" in s)
    sch.require(j["conclusion"]=="success","national job")
    a=sch.checked_artifact(r,sch.api("actions/artifacts/"+str(q["artifactId"])))
    sch.require(a["name"]=="tcc-v9-collection-FR_irve_national","national archive")
    p=work/"national.zip";d=sch.download(a,p);sch.validate_canonical(p,"FR:irve_national")
    for suffix,target in [("france-irve-static-v9/all.json.gz",n.core.STATIC),("france-irve-dynamic-status-v9.json.gz",stage.DYNAMIC)]:
        sch.require(sha(n.archive_file(p,d,suffix))==f[target],"current national bytes")
    return n.access_rows(n.archive_file(p,d,"static.csv")),{"runId":r["id"],"artifactId":a["id"],"sha256":d}

def main():
    p=argparse.ArgumentParser();p.add_argument("--run",type=int,required=True);p.add_argument("--base",type=Path,required=True);p.add_argument("--work",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.work.mkdir();run=sch.api("actions/runs/"+str(a.run))
    sch.require(sch.run_identity(run) and run["status"]=="completed","scheduled main run")
    j=sch.job(run,lambda s:s=="reviewed-renewal (FR:electra_platform)")
    k=sch.job(run,lambda s:s=="electra-homogeneous-native-review")
    sch.require(k["conclusion"]=="success","review job")
    arc=sch.artifact(run,"tcc-v9-electra-homogeneous-native-review");rp=a.work/"review.zip";rd=sch.download(arc,rp)
    with zipfile.ZipFile(rp) as z:
        sch.require(set(z.namelist())=={"receipt.json","review.json"},"review entries")
        receipt=json.loads(z.read("receipt.json"));raw=z.read("review.json");original=json.loads(raw)
    qualify_meta(run,k,j,receipt)
    sch.require(sha(raw)==receipt["reviewSha256"],"original review digest")
    doc,gzipsha,coverage=source_archive(run,j,receipt,a.work)
    sch.require(coverage==original["coverage"] and gzipsha==original["sourceGzipSha"],"source review binding")
    # The current pointer binds exact content; publication wrapper still needs
    # to assert checkout HEAD, ancestor and CAS. This executable never pushes.
    pointer=json.loads((a.base/"current.json").read_bytes());b=(a.base/DATA).read_bytes()
    sch.require(sha(b)==pointer["manifestSha256"],"signed public base")
    outer=json.loads(b);access,current=current_national(a.base,outer,a.work)
    recomputed=n.audit(a.base,doc,access,outer)
    receipt={**receipt,"reviewArtifactId":arc["id"],"reviewArchiveSha256":rd,"currentNational":current,"currentPublicRevision":pointer["revision"],"currentPublicManifestSha256":pointer["manifestSha256"],"currentNationalStaticSha256":outer["files"][n.core.STATIC],"currentNationalStatusSha256":outer["files"][stage.DYNAMIC]}
    result=stage.stage(a.base,outer,doc,access,original,receipt,recomputed)
    if result["paths"]:(a.base/DATA).write_bytes(encode(outer)+b"\n")
    result.update(sourceRunId=run["id"],reviewArtifactId=arc["id"],reviewArchiveSha256=rd,currentNational=current,parentRevision=pointer["revision"],parentManifestSha256=pointer["manifestSha256"],publication=False)
    a.out.write_bytes(encode(result)+b"\n");print(json.dumps({k:len(result[k]) for k in ("added","released","repriced","withheld","paths")}))
if __name__=="__main__":main()
