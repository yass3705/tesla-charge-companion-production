"""Preserve only the last verified Lidl Plus component, not unrelated FR offers."""
import json
from stage_verified_uk_pcpr import sha,encode,row
from stage_lidl_plus_native import DATA,REGISTRY,RENEWALS,RID,COMPONENT,route_ok,exact_rules

def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (DATA,REGISTRY,RENEWALS)):
        return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe Lidl retention")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("Lidl retention integrity")
        return raw
    old_renew,new_renew=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    try:
        for x in (True,False):route_ok(json.loads(read(REGISTRY,x)))
        old=row(old_renew,RID);new=row(new_renew,RID)
    except (ValueError,KeyError):return {}
    proof=old.get("componentReceipts",{}).get(COMPONENT,{})
    if proof.get("state")!="accepted" or proof.get("priceChannel")!="Lidl Plus app":return {}
    old_data=json.loads(read(DATA,True));new_data=json.loads(read(DATA,False))
    prior=exact_rules(old_data)
    if new_data.get("country")!="FR" or not isinstance(new_data.get("directOffers"),list):raise ValueError("invalid candidate canonical France recipe")
    if sha(encode(prior))!=proof.get("rulesSha256"):raise ValueError("old Lidl exact scope digest mismatch")
    # Scope identity cannot be widened by copying old price across a new
    # recipe. The known route contract validates all class/business fields.
    for mode,o in prior.items():
        candidates=[q for q in new_data["directOffers"] if q.get("id")==o["id"]]
        if len(candidates)==1:
            new_data["directOffers"][new_data["directOffers"].index(candidates[0])]=o
        else:
            new_data["directOffers"]=[q for q in new_data["directOffers"] if q.get("id")!=o["id"]]+[o]
    new.setdefault("componentReceipts",{})[COMPONENT]=proof
    out={DATA:encode(new_data),RENEWALS:encode(new_renew)}
    if all(candidate.get(p)==sha(b) for p,b in out.items()):return {}
    for p,b in out.items():(root/p).write_bytes(b)
    return {p:{"sha256":sha(b),"bytes":len(b)} for p,b in out.items()}
