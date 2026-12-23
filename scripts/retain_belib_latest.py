"""Preserve latest qualified Bélib scoped grid against a legacy global rebuild."""
import json
from stage_verified_uk_pcpr import sha,encode,row
from stage_belib_native import RID,PATH,REGISTRY,RENEWALS,route_ok
from stage_belib_tariff_grid import project

def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (PATH,REGISTRY,RENEWALS)):
        return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe Bélib retention")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("Bélib retention integrity")
        return raw
    old_renew,new_renew=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    try:
        for x in (True,False):route_ok(json.loads(read(REGISTRY,x)))
        old=row(old_renew,RID);new=row(new_renew,RID)
    except (ValueError,KeyError):return {}
    proof=old.get("served",{})
    if proof.get("derived",{}).get("policy")!="belib_exact_tariff_grid_v1" or proof.get("state")!="accepted":
        return {}
    incumbent=read(PATH,True)
    if proof.get("files",{}).get(PATH)!=sha(incumbent):raise ValueError("Bélib previous proof hash")
    candidate_proof=new.get("served",{})
    if candidate_proof.get("runId",0)>proof["runId"] and candidate_proof.get("derived",{}).get("policy")=="belib_exact_tariff_grid_v1" and candidate_proof.get("state")=="accepted":
        if candidate_proof.get("files",{}).get(PATH)==sha(read(PATH,False)):
            return {}
    # Keep exact known old scopes unchanged across the legacy global builder,
    # whose compiled grid is stale. National inventory remains independent.
    out={PATH:incumbent}
    new_renew["sources"][new_renew["sources"].index(new)]=old
    out[RENEWALS]=encode(new_renew)
    if all(candidate.get(p)==sha(b) for p,b in out.items()):return {}
    for p,b in out.items():(root/p).write_bytes(b)
    return {p:{"sha256":sha(b),"bytes":len(b)} for p,b in out.items()}
