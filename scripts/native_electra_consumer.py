"""Read-only selection of the latest authentic weekly review, plus a bounded
local signed-data marker. Does not call the supplier or push anything."""
import argparse, json, re
from pathlib import Path
import native_electra_review_scheduled as sch
import stage_electra_scoped as core
import stage_electra_native_positive as native

MARK="nativeScheduledReviewReceipt"
NAME="tcc-v9-electra-homogeneous-native-review"

def pick(artifacts,idx,files):
    sch.require(artifacts["total_count"]==len(artifacts["artifacts"]),"incomplete review archive listing")
    matches=[x for x in artifacts["artifacts"] if x["name"]==NAME]
    if not matches:return None
    ids=[x["workflow_run"]["id"] for x in matches]
    sch.require(all(type(i) is int and i>0 for i in ids) and len(ids)==len(set(ids)),"ambiguous review run")
    a=max(matches,key=lambda x:x["workflow_run"]["id"])
    sch.require(not a["expired"],"latest review archive expired")
    last=idx.get(MARK) or {}
    run=a["workflow_run"]["id"];old=last.get("sourceRunId",0)
    if old>run:return None
    if old==run and last.get("nationalStaticSha256")==files[core.STATIC] and last.get("nationalDynamicSha256")==files[native.DYNAMIC]:
        sch.require(last["reviewArtifactId"]==a["id"] and a["digest"]=="sha256:"+last["reviewArchiveSha256"],"review artifact identity changed")
        return None
    return run

def mark(base,report):
    mf=(base/core.DATA).read_bytes();outer=json.loads(mf);f=outer["files"]
    idx=core.read(base,f,core.INDEX);rev=core.read(base,f,core.REVIEW);plat=rev["platforms"]["electra"]
    sch.require(plat["manifestSha256"]==f[core.INDEX],"current review pointer")
    sch.require(report["publication"] is False and type(report["sourceRunId"]) is int and report["sourceRunId"]>0,"invalid reviewed result")
    sch.require(type(report["reviewArtifactId"]) is int and re.fullmatch(r"[a-f0-9]{64}",report["reviewArchiveSha256"]),"review lineage")
    now={"sourceRunId":report["sourceRunId"],"reviewArtifactId":report["reviewArtifactId"],"reviewArchiveSha256":report["reviewArchiveSha256"],"national":report["currentNational"],"nationalStaticSha256":f[core.STATIC],"nationalDynamicSha256":f[native.DYNAMIC],"added":len(report["added"]),"released":len(report["released"]),"repriced":len(report.get("repriced",[])),"withheld":len(report["withheld"]),"scope":"exact_review_not_full_tariff_refresh","availabilityInferred":False}
    prev=idx.get(MARK)
    if prev==now:return report
    sch.require(not prev or prev["sourceRunId"]<=now["sourceRunId"],"stale source review")
    if prev and prev["sourceRunId"]==now["sourceRunId"]:
        sch.require(prev["reviewArtifactId"]==now["reviewArtifactId"] and prev["reviewArchiveSha256"]==now["reviewArchiveSha256"],"same-run artifact mismatch")
    idx[MARK]=now
    core.write(base,f,core.INDEX,idx);plat["manifestSha256"]=f[core.INDEX]
    core.write(base,f,core.REVIEW,rev)
    report["paths"]=sorted(set(report["paths"])|{core.INDEX,core.REVIEW})
    (base/core.DATA).write_bytes(core.encode(outer)+b"\n")
    return report

def main():
    a=argparse.ArgumentParser();a.add_argument("mode",choices=["select","mark"]);a.add_argument("--base",type=Path,required=True);a.add_argument("--report",type=Path)
    p=a.parse_args();f=json.loads((p.base/core.DATA).read_bytes())["files"]
    if p.mode=="select":
        pointer=json.loads((p.base/core.POINTER).read_bytes());sch.require(core.sha((p.base/core.DATA).read_bytes())==pointer["manifestSha256"],"parent manifest")
        idx=core.read(p.base,f,core.INDEX)
        run=pick(sch.api("actions/artifacts?name="+NAME+"&per_page=100"),idx,f)
        if run is not None:print(run)
    else:
        if p.report is None:raise ValueError("report required")
        p.report.write_bytes(core.encode(mark(p.base,json.loads(p.report.read_bytes())))+b"\n")
if __name__=="__main__":main()
