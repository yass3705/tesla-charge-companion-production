"""Re-qualify precisely the 10 already-present price rows without changing any tariff.
The persisted receipt is replayed only against the same current exact technical scope.
If a later candidate contradicts a single member, no hold is removed.
"""
import argparse,collections,json
from pathlib import Path
import stage_electra_scoped as core

DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"
KEY="nativeLocalHeldScopeRequalificationReceipt"
SHA="8d0e82a0046a68445e00369ab1b5692e77f31957dcb11dbf46dd9b807ba0ab2f"

def receipt(q):
    if core.sha(core.encode(q)+b"\n")!=SHA:raise ValueError("unverified requalification receipt")
    if q["mode"]!="review_only" or q["eligible"]!=10 or len(q["groups"])!=2 or q["sourceRunId"]!=51341324432 or q["sourceArtifactId"]!=17670985073:raise ValueError("scope lineage")
    ks=[key for g in q["groups"] for key in g["eligibleMembers"]]
    if len(ks)!=10 or len(set(ks))!=10:raise ValueError("target set")
    if set(q["nationalAccessProof"])!=set(ks) or not all(v["conditionAccés"]=="Accès libre" for v in q["nationalAccessProof"].values()):raise ValueError("unverified public access")
    if q["nationalArtifactId"]!=17752707080 or q["nationalRunId"]!=51549774498:raise ValueError("national lineage")
    if any(g["availabilityInferred"] is not False for g in q["groups"]):raise ValueError("inferred availability")
    return q

def stage(base,outer,q,*,initial=False):
    q=receipt(q); f=outer["files"]; before=f.copy()
    idx,tiles=core.tiles(base,f)
    if idx.get("nativeHeldScopeRequalificationReceipt",{}).get("eligible")!=13:raise ValueError("prior hold proof unavailable")
    if KEY in idx and idx[KEY]!=q:raise ValueError("competing hold qualification receipt")
    national,bys=core.national(core.read(base,f,core.STATIC))
    d=core.read(base,f,DYNAMIC)
    positive={core.norm(k) for k in d["enServicePdcIds"]}
    excluded={core.norm(x["id_pdc_itinerance"]) for x in d["records"]}
    if positive&excluded:raise ValueError("contradictory status")
    p=core.read(base,f,core.REVIEW); plat=p["platforms"]["electra"]
    if plat["manifestSha256"]!=f[core.INDEX]:raise ValueError("review binding changed")
    bykey=collections.defaultdict(list); byid=collections.defaultdict(list)
    for name,t in tiles.items():
        for o in t["emspOffers"]:
            byid[o["id"]].append((name,o))
            for k in o["evseIds"]:bykey[core.norm(k)].append((name,o))
    reviews=collections.defaultdict(list)
    for row in plat["review"]:reviews[row["offerId"]].append(row)
    removals=[]
    for g in q["groups"]:
        sid=g["stationId"]; members=g["members"]; keys=[r["pdc"] for r in members]; elig=set(g["eligibleMembers"])
        if len(keys)!=len(set(keys)) or len(keys)!=g["groupCount"] or set(keys)!=bys[sid] or not elig<=set(keys):raise ValueError("station membership changed")
        if not elig<=positive or elig&excluded:raise ValueError("current national status changed")
        rate=core.pure_energy(g["tariff"]); sfields=g["nationalStationFields"]
        for m in members:
            k=m["pdc"]
            if len(national[k])!=1 or core.norm(m["sourceEvseId"])!=k or (core.norm(m["physicalRef"]) not in ("",k) and (core.norm(m["physicalRef"]).startswith("FR") or core.norm(m["physicalRef"]) in national)):raise ValueError("physical identity changed")
            row,group,raw=national[k][0]
            if row[:8]!=sfields or core.profile(group)!=(g["connector"],g["powerKw"]) or core.norm(raw)!=k:raise ValueError("station or technical profile changed")
            if k not in elig:continue
            if not m["nationalActive"] or m["confirmedNonActive"] or len(bykey[k])!=1 or len(byid[m["offerId"]])!=1:raise ValueError("existing offer unavailable")
            name,o=bykey[k][0]
            if name!=m["tile"] or o["id"]!=m["offerId"] or o["metadata"]["electraLocationId"]!=g["locationId"] or o["pricing"]!=core.price(rate) or o["pricing"]!=m["pricing"] or core.sha(core.encode(o))!=m["offerCanonicalSha256"]:raise ValueError("previous price or source attribution changed")
            r=reviews[o["id"]]
            if r:
                if r!=[m["review"]]:raise ValueError("different current reason for hold")
                removals.append(o["id"])
    if initial and len(removals) not in (0,10):raise ValueError("incomplete exact initial review")
    if not removals and idx.get(KEY)==q:return {"released":0,"paths":[]}
    if not removals and initial:raise ValueError("missing exact scoped receipt")
    prior_reviews=plat["review"]
    next_reviews=[r for r in prior_reviews if r["offerId"] not in removals]
    if len(prior_reviews)-len(next_reviews)!=len(removals):raise ValueError("review scope count")
    idx[KEY]=q
    core.write(base,f,core.INDEX,idx)
    plat["manifestSha256"]=f[core.INDEX]
    plat["review"]=next_reviews
    plat["nativeLocalHoldRequalification"]={"policy":"exact_existing_current_homogeneous_local_label_v1","eligible":10,"released":len(removals),"proofSha256":SHA,"sourceRunId":q["sourceRunId"],"availabilityInferred":False}
    core.write(base,f,core.REVIEW,p)
    changed=sorted(k for k in f if f[k]!=before[k])
    if set(changed)!={core.INDEX,core.REVIEW} or f.keys()!=before.keys():raise ValueError("nonreview changes")
    return {"released":len(removals),"paths":changed}

def retain(target,source,old,manifest):
    if core.INDEX not in old["files"] or core.INDEX not in manifest["files"]:return None
    idx=core.read(target,old["files"],core.INDEX)
    if KEY not in idx:return None
    try:return stage(source,manifest,idx[KEY])
    except (ValueError,KeyError,TypeError) as e:
        # A contradicted held scope cannot block unrelated current source data.
        return {"released":0,"requalificationHeld":str(e),"paths":[]}

def main():
    a=argparse.ArgumentParser();a.add_argument("base",type=Path);a.add_argument("proof",type=Path);a.add_argument("--out",type=Path,required=True);v=a.parse_args()
    base=v.base; b=(base/core.DATA).read_bytes();pointer=json.loads((base/core.POINTER).read_bytes())
    if core.sha(b)!=pointer["manifestSha256"]:raise ValueError("unverified parent manifest")
    raw=v.proof.read_bytes()
    if core.sha(raw)!=SHA:raise ValueError("proof bytes")
    outer=json.loads(b);r=stage(base,outer,json.loads(raw),initial=True)
    if r["paths"]:(base/core.DATA).write_bytes(core.encode(outer)+b"\n")
    v.out.write_bytes(core.encode(r)+b"\n");print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
