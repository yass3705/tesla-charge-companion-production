"""Retain independently admitted EVGO/LBB data across global builds."""
import json
from stage_evgo_lbb_native import ROUTES,MA,MA_MANIFEST,REGISTRY,RENEWALS,POLICY,route_ok
from stage_verified_uk_pcpr import sha,encode,row
def retain(root,previous,candidate,fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS)):return {}
    root=root.resolve()
    def target(name):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe EVGO LBB retention path")
        return p
    def read(name,old):
        p=target(name);raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("native EVGO LBB retention hash")
        return raw
    old_reg,new_reg=[json.loads(read(REGISTRY,x)) for x in (True,False)]
    old_rows,new_rows=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    out={};reg_changed=False
    def replace(doc,record):
        matches=[r for r in doc["sources"] if r.get("id")==record["id"]]
        if len(matches)>1:raise ValueError("duplicate source route")
        if matches:doc["sources"][doc["sources"].index(matches[0])]=record
        else:doc["sources"].append(record)
    for source,(rid,path,receipt_path) in ROUTES.items():
        try:old=row(old_rows,rid);route_ok(old_reg,source)
        except (ValueError,KeyError):continue
        proof=old.get("served",{})
        if proof.get("derived",{}).get("policy")!=POLICY or proof.get("state") not in {"accepted","partial"}:continue
        new_candidates=[r for r in new_reg["sources"] if r.get("id")==rid]
        if new_candidates:
            route_ok(new_reg,source)
        else:
            replace(new_reg,row(old_reg,rid));reg_changed=True
        for p in (path,receipt_path):
            raw=read(p,True)
            if proof.get("files",{}).get(p)!=sha(raw):raise ValueError("native EVGO LBB prior digest unbound")
            if candidate.get(p)!=sha(raw):out[p]=raw
        # The aggregate MA manifest is shared: restore only EVGO's own count,
        # not outdated FastVolt/Kilowatt/TotalEnergies metadata.
        if source==MA:
            old_ma=json.loads(read(MA_MANIFEST,True)); new_ma=json.loads(read(MA_MANIFEST,False))
            data=json.loads(read(path,True));counts={"stations":len(data["stations"]),"evses":data["summary"]["evse_count"]}
            if old_ma["knownSourceCounts"]["EVGO"]!=counts:raise ValueError("native EVGO count mismatch")
            if new_ma["knownSourceCounts"].get("EVGO")!=counts:
                new_ma["knownSourceCounts"]["EVGO"]=counts;out[MA_MANIFEST]=encode(new_ma)
        try:new=row(new_rows,rid)
        except ValueError:new=None
        if new!=old:replace(new_rows,old)
    r=encode(new_rows)
    if json.loads(read(RENEWALS,False))!=new_rows:out[RENEWALS]=r
    if reg_changed:out[REGISTRY]=encode(new_reg)
    for p,b in out.items():
        dest=target(p);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
    return {p:{"sha256":sha(b),"bytes":len(b)} for p,b in out.items()}
