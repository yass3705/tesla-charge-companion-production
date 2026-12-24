"""Revalidate exact independent 236-member receipt against the latest signed public data.
No generic adapter or tariff engine change."""
import argparse,hashlib,json
from pathlib import Path
import stage_electra_scoped as core

DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"
RECEIPT_SHA="d5243c4738f82316f5470b191d9b35da75acd547b1e5112d569455f153351329"

def load_receipt(path):
    raw=Path(path).read_bytes()
    if core.sha(raw)!=RECEIPT_SHA:raise ValueError("unverified independent audit receipt")
    q=json.loads(raw)
    if q["mode"]!="review_only" or q["sourceRunId"]!=51341324432 or q["sourceArtifactId"]!=17670985073 or q["nationalRunId"]!=51549774498 or q["nationalArtifactId"]!=17752707080 or q["eligible"]!=236 or len(q["groups"])!=58:raise ValueError("receipt lineage")
    for group in q["groups"]:
        if not all(m.get("physicalCorrespondenceInferred") is False for m in group["memberProofs"]):raise ValueError("unverified local-label semantics")
    keys=[key for g in q["groups"] for key in g["eligibleMembers"]]
    if len(keys)!=236 or len(set(keys))!=236:raise ValueError("exact qualified targets")
    return q

def qualify(base,q):
    data=(base/core.DATA).read_bytes();pointer=json.loads((base/core.POINTER).read_bytes())
    if core.sha(data)!=pointer["manifestSha256"]:raise ValueError("unverified public parent")
    outer=json.loads(data);f=outer["files"]
    dynamic=core.read(base,f,DYNAMIC)
    positive={core.norm(k) for k in dynamic["enServicePdcIds"]}
    excluded={core.norm(x["id_pdc_itinerance"]) for x in dynamic["records"]}
    if positive&excluded:raise ValueError("contradictory status")
    candidate_keys={k for g in q["groups"] for k in g["eligibleMembers"]}
    if not candidate_keys<=positive or candidate_keys&excluded:raise ValueError("current national status changed")
    idx=core.read(base,f,core.INDEX)
    known={g["locationId"]:g for g in idx.get("nativeHomogeneousScopeReceipts",[])}
    if any(g["locationId"] in known and known[g["locationId"]]!=g for g in q["groups"]):raise ValueError("overlapping independently qualified scope")
    # Existing core revalidates exact station/power/member identity and preserves prior rows.
    old_hold=idx.get("nativeHeldScopeRequalificationReceipt")
    if not old_hold or old_hold.get("eligible")!=13:raise ValueError("lost prior 13 requalifications")
    old_scopes=dict(known)
    report=core.apply(base,outer,q["groups"])
    after=core.read(base,f,core.INDEX)
    if after.get("nativeHeldScopeRequalificationReceipt")!=old_hold or any(g not in after.get("nativeHomogeneousScopeReceipts",[]) for g in old_scopes.values()):raise ValueError("prior qualification scope lost")
    if report["added"] not in (0,236) or report["held"]:raise ValueError("scope changed during requalification")
    if report["paths"]:(base/core.DATA).write_bytes(core.encode(outer)+b"\n")
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument("base",type=Path);p.add_argument("receipt",type=Path);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    r=qualify(a.base,load_receipt(a.receipt));a.out.write_bytes(core.encode(r)+b"\n");print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
