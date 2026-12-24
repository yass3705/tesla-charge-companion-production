"""Verify the independent GitHub-native Data Lab artifact before exact admission.
Caller obtains run, job, artifact and pinned executed code bytes via GitHub API.
This parser never publishes and never treats the 24 Dec local capture as a native run.
"""
import json
import hashlib
import pathlib
import zipfile
import io
import re
from de_mobidata_source_scope import utc, req
from de_mobidata_readonly_admission import sha

REPO="yass3705/tesla-charge-companion-data-lab"
REPO_ID=1339783323
WORKFLOW=".github/workflows/de-mobidata-wirelane-daily.yml"
ARTIFACT="mobidata-wirelane-native-1"
APPROVED_MERGE="46e8b067f9316de8870c6197e9e10765869e019b"
WORKFLOW_ID=466755670
# Hashes of the decoded, exact reviewed Data Lab code, not a mutable branch name.
APPROVED_CODE = {"scripts/de_mobidata_wirelane_collect.py":"fc09c7d81ddcaafe9670437ef3b7ab93bc925ccf651ac1fcc17aaf0d51bdc86e","scripts/de_mobidata_wirelane_guard.py":"039c613b40ed06b7d65cb7faf6bd30da6a1fae9a0387bc5cc3eb57258a80b535",".github/workflows/de-mobidata-wirelane-daily.yml":"60c4d83492ae19b369e96aa05eabed7cd30c6876b1c2d6c1b8975c5717821fd7"}
def verify_native(run, jobs, artifact, archive, sources, lineage):
    req(run["repository"]["id"]==REPO_ID and run["repository"]["full_name"]==REPO and
        run["head_repository"]["id"]==REPO_ID and run["path"]==WORKFLOW and run["workflow_id"]==WORKFLOW_ID and
        run["event"]=="schedule" and run["head_branch"]=="main" and
        run["status"]=="completed" and run["conclusion"]=="success" and run["run_attempt"]==1,
        "native_run_identity")
    req(re.fullmatch(r"[a-f0-9]{40}",run["head_sha"]) is not None,"native_sha")
    req(lineage["status"] in ("ahead","identical") and lineage["base_commit"]["sha"]==APPROVED_MERGE and
        lineage["merge_base_commit"]["sha"]==APPROVED_MERGE and
        lineage["behind_by"]==0 and lineage["url"]==f"https://api.github.com/repos/{REPO}/compare/{APPROVED_MERGE}...{run['head_sha']}", "native_merge_lineage")
    req(set(sources)==set(APPROVED_CODE) and all(sha(sources[p])==v for p,v in APPROVED_CODE.items()),"executed_code_not_reviewed")
    req(jobs["total_count"]==len(jobs["jobs"]), "job_list_partial")
    candidates=[j for j in jobs["jobs"] if j["name"]=="collect"]
    req(len(candidates)==1,"collector_job_count")
    job=candidates[0]
    req(job.get("run_id")==run["id"] and job.get("head_sha")==run["head_sha"] and
        job.get("run_attempt")==1 and job["conclusion"]=="success","collector_job_identity")
    completed={s["name"]:s["conclusion"] for s in job["steps"]}
    req(all(completed.get(name)=="success" for name in ("Verify native daily cooldown and prior refusals","Collect exact public source scope","Retain both complete and stopped attempts")),"collector_steps_not_success")
    req(artifact["name"]==ARTIFACT and not artifact["expired"] and
        artifact["workflow_run"]["id"]==run["id"] and artifact["workflow_run"]["repository_id"]==REPO_ID and
        artifact["workflow_run"]["head_sha"]==run["head_sha"] and artifact["workflow_run"]["head_repository_id"]==REPO_ID and artifact["workflow_run"]["head_branch"]=="main" and
        artifact.get("digest")=="sha256:"+sha(archive),"native_artifact_lineage")
    req(utc(job["started_at"])<=utc(artifact["created_at"])<=utc(run["updated_at"]),"artifact_time")
    req(len(archive)<=36*1024*1024,"artifact_budget")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        names=z.namelist()
        req(len(names)==len(set(names)) and len(names)<=14,"native_zip_integrity")
        req(all(n=="preflight.json" or re.fullmatch(r"raw/(receipt|sources|location-382083|tariff-associations-[1-3]|tariffs-[1-3])\.json",n) for n in names),"native_zip_members")
        req(all(not (i.external_attr>>16 & 0o170000)==0o120000 and i.file_size<=4*1024*1024+1 for i in z.infolist()),"native_zip_member_budget")
        req(z.testzip() is None,"native_zip_crc")
        preflight=json.loads(z.read("preflight.json"))
        req(preflight=={"runId":str(run["id"]),"state":"allowed"},"native_preflight")
        receipt=json.loads(z.read("raw/receipt.json"))
        origin=receipt["origin"]
        req(receipt["schema"]=="tcc/mobidata-wirelane-native-acquisition/v1" and receipt["complete"] is True and
            receipt["source"]=="datex2_wirelane" and receipt["locationId"]=="382083" and
            origin=={"GITHUB_REPOSITORY":REPO,"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"schedule",
                     "GITHUB_WORKFLOW_REF":REPO+"/"+WORKFLOW+"@refs/heads/main",
                     "GITHUB_RUN_ID":str(run["id"]),"GITHUB_RUN_ATTEMPT":"1","GITHUB_SHA":run["head_sha"]},"native_receipt_identity")
        req(utc(job["started_at"])<=utc(receipt["retrievalStartedAt"])<=utc(receipt["retrievalEndedAt"])<=utc(job["completed_at"]),"native_receipt_time")
        req(set(names)=={"preflight.json","raw/receipt.json",*{"raw/"+m["file"] for m in receipt["requests"]}},"native_member_set")
        raw={n.removeprefix("raw/"):z.read(n) for n in names if n.startswith("raw/")}
        req(all(m["status"]==200 and sha(raw[m["file"]])==m["sha256"] and len(raw[m["file"]])==m["bytes"] for m in receipt["requests"]),"native_raw_digest")
    return {"run":run["id"],"artifactId":artifact["id"],"artifactSha":sha(archive),
            "headSha":run["head_sha"],"rawReceiptSha":sha(raw["receipt.json"])},raw

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("run","jobs","artifact","archive","code_root","lineage","out"):
        parser.add_argument(name,type=pathlib.Path)
    args=parser.parse_args()
    p,raw=verify_native(json.loads(args.run.read_bytes()),json.loads(args.jobs.read_bytes()),
                        json.loads(args.artifact.read_bytes()),args.archive.read_bytes(),
                        {n:(args.code_root/n).read_bytes() for n in APPROVED_CODE},json.loads(args.lineage.read_bytes()))
    args.out.mkdir(parents=True,exist_ok=False)
    for name,value in raw.items(): (args.out/name).write_bytes(value)
    print(json.dumps(p,indent=2))
