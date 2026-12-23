"""Retain only qualified Plenitude rules across global builds."""
import json
from stage_plenitude_native import IDS,PATH,REGISTRY,RENEWALS,RID,POLICY,route_ok,old_rows
from stage_verified_uk_pcpr import sha,encode,row
def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS,PATH)):return {}
    root=root.resolve()
    def target(p):
        dest=root/p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():raise ValueError("unsafe Plenitude retention path")
        return dest
    def read(p,old):
        z=target(p);raw=fetch(p) if old else z.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(p):raise ValueError("Plenitude retention digest differs")
        return raw
    old_renewals,new_renewals=[json.loads(read(RENEWALS,k)) for k in (True,False)]
    prior=row(old_renewals,RID).get("operatorReceipts",{}).get("plenitude")
    if not prior or prior.get("policy")!=POLICY:return {}
    for flag in (True,False):route_ok(json.loads(read(REGISTRY,flag)))
    old=json.loads(read(PATH,True));fresh=json.loads(read(PATH,False))
    verified=old_rows(old)
    if sha(encode(verified))!=prior.get("rulesSha256"):raise ValueError("Plenitude prior rule proof unbound")
    if any(not x.get("evseIds") or x.get("operatorAliases")!=["PLENITUDE ON THE ROAD"] or x.get("directOperatorOnly") is not True for x in verified):raise ValueError("Plenitude retained scope invalid")
    new_renewal=row(new_renewals,RID)
    if [x for x in fresh["directOffers"] if x.get("id") in IDS]==verified and new_renewal.get("operatorReceipts",{}).get("plenitude")==prior:return {}
    fresh["directOffers"]=[x for x in fresh["directOffers"] if x.get("id") not in IDS]+verified
    new_renewal.setdefault("operatorReceipts",{})["plenitude"]=prior
    files={PATH:encode(fresh),RENEWALS:encode(new_renewals)}
    for p,b in files.items():target(p).write_bytes(b)
    return {p:{"sha256":sha(b),"bytes":len(b)} for p,b in files.items()}
