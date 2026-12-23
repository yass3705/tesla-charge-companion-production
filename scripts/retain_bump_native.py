"""Keep verified native Bump data on independent global refreshes."""
import json
from stage_bump_native import RID,PATH,route_ok,REGISTRY,RENEWALS,POLICY
from stage_verified_uk_pcpr import sha,encode,row
def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS)):return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe Bump retention")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("Bump retention digest")
        return raw
    old_reg,new_reg=[json.loads(read(REGISTRY,x)) for x in (True,False)]
    old_rows,new_rows=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    try:
        route_ok(old_reg);route_ok(new_reg);old=row(old_rows,RID);new=row(new_rows,RID)
    except (ValueError,KeyError):return {}
    proof=old.get("served",{})
    if proof.get("derived",{}).get("policy")!=POLICY or proof.get("state") not in {"accepted","partial"}:return {}
    b=read(PATH,True)
    if proof.get("files",{}).get(PATH)!=sha(b):raise ValueError("prior Bump digest not attested")
    if candidate.get(PATH)==sha(b) and old==new:return {}
    new_rows["sources"][new_rows["sources"].index(new)]=old
    out={PATH:b,RENEWALS:encode(new_rows)}
    for path,b in out.items():
        dest=root/path
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():raise ValueError("unsafe Bump retention")
        dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
    return {p:{"sha256":sha(b),"bytes":len(b)} for p,b in out.items()}
