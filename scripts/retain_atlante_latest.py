"""Preserve last admitted country-scoped Atlante overlays across same-engine rebuilds."""
import json
from stage_verified_uk_pcpr import sha,encode,row
from stage_atlante_native import ROUTES,REGISTRY,RENEWALS,route_ok

def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS)):
        return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe Atlante retention path")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("Atlante retention digest differs")
        return raw
    old_reg,new_reg=[json.loads(read(REGISTRY,x)) for x in (True,False)]
    old_rows,new_rows=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    out={}
    for country,(rid,path,party) in ROUTES.items():
        try:
            route_ok(old_reg,country);route_ok(new_reg,country)
            old=row(old_rows,rid);new=row(new_rows,rid)
        except (ValueError,KeyError):
            continue
        served=old.get("served",{})
        if served.get("derived",{}).get("policy")!="atlante_exact_country_retained_v1" or old.get("disposition") not in {"accepted","partial"} or type(served.get("artifactId")) is not int:
            continue
        value=read(path,True)
        if served.get("files",{}).get(path)!=sha(value):
            raise ValueError("Atlante old admitted bytes not attested")
        # Native exact country route is sole writer; a global recipe is not a
        # new validated Atlante source observation. Keep latest native receipt.
        if candidate.get(path)==sha(value) and old==new:
            continue
        out[path]=value
        new_rows["sources"][new_rows["sources"].index(new)]=old
    if not out:return {}
    out[RENEWALS]=encode(new_rows)
    for name,value in out.items():
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe retention destination")
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(value)
    return {name:{"sha256":sha(value),"bytes":len(value)} for name,value in out.items()}
