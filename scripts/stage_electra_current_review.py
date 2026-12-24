"""Revalidate exact independent 66-member receipt against the latest signed public data.
No generic adapter or tariff engine change."""
import argparse,hashlib,json
from pathlib import Path
import stage_electra_scoped as core

DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"
RECEIPT_SHA="79129530963103db05773c343770809d927e38251da329e1f3dd502829555e64"

def load_receipt(path):
    raw=Path(path).read_bytes()
    if core.sha(raw)!=RECEIPT_SHA:raise ValueError("unverified independent audit receipt")
    q=json.loads(raw)
    if q["mode"]!="review_only" or q["sourceRunId"]!=51341324432 or q["sourceArtifactId"]!=17670985073 or q["nationalRunId"]!=51549774498 or q["nationalArtifactId"]!=17752707080 or q["eligible"]!=66 or len(q["groups"])!=19:raise ValueError("receipt lineage")
    keys=[key for g in q["groups"] for key in g["eligibleMembers"]]
    if len(keys)!=66 or len(set(keys))!=66:raise ValueError("exact qualified targets")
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
    report=core.apply(base,outer,q["groups"])
    if report["added"] not in (0,66) or report["held"]:raise ValueError("scope changed during requalification")
    if report["paths"]:(base/core.DATA).write_bytes(core.encode(outer)+b"\n")
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument("base",type=Path);p.add_argument("receipt",type=Path);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    r=qualify(a.base,load_receipt(a.receipt));a.out.write_bytes(core.encode(r)+b"\n");print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
