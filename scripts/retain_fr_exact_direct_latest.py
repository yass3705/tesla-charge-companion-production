"""Preserve latest exact reviewed FR direct source updates on future global builds."""
from stage_fr_exact_direct_native import ROUTES,paths,route_ok,REGISTRY,RENEWALS
from stage_verified_uk_pcpr import sha,encode,row
import json

def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS)):return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe exact direct retention")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("direct source retention hash")
        return raw
    old_reg,new_reg=[json.loads(read(REGISTRY,x)) for x in (True,False)]
    old_rows,new_rows=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    out={}
    for source in ROUTES:
        rid,path=paths(source)
        try:
            route_ok(old_reg,source);route_ok(new_reg,source)
            old=row(old_rows,rid);new=row(new_rows,rid)
        except (ValueError,KeyError):continue
        proof=old.get("served",{})
        if proof.get("derived",{}).get("policy") not in {"fr_exact_direct_retained_v1","fr_exact_direct_retained_v2"} or proof.get("state") not in {"accepted","partial"}:continue
        b=read(path,True)
        if proof.get("files",{}).get(path)!=sha(b):raise ValueError("direct prior digest not attested")
        if candidate.get(path)==sha(b) and old==new:continue
        out[path]=b
        new_rows["sources"][new_rows["sources"].index(new)]=old
    if not out:return {}
    out[RENEWALS]=encode(new_rows)
    for p,b in out.items():
        dest=root/p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():raise ValueError("unsafe direct source retention")
        dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
    return {p:{"sha256":sha(b),"bytes":len(b)} for p,b in out.items()}
