"""Retain the newest served independently-qualified Electra direct scopes.

Global packaging may carry the October snapshot; it must not resurrect its
station-wide fallback over native exact PDC offers or discard the review ledger.
"""
import json
from stage_electra_direct_energy import OFFERS,REGISTRY,RENEWALS,SOURCE_ID,SCOPE_MARKER,route_ok,dump
from stage_v9_collection import sha

def row(obj):
    matches=[r for r in obj.get("sources",[]) if r.get("id")==SOURCE_ID]
    if len(matches)!=1:raise ValueError("ambiguous Electra direct receipt")
    return matches[0]

def retain(root,previous,candidate,fetch):
    if RENEWALS not in previous:return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe Electra direct retention")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("Electra direct retention signed bytes")
        return raw
    old_ledger=json.loads(read(RENEWALS,True))
    found=[r for r in old_ledger.get("sources",[]) if r.get("id")==SOURCE_ID]
    if not found:return {}
    if len(found)!=1:raise ValueError("ambiguous historical Electra receipt")
    prior=found[0];served=prior.get("served") or {}
    if (served.get("derived") or {}).get("policy")!=SCOPE_MARKER:return {}
    if served.get("state")!="partial" or served.get("derived",{}).get("pricingCoverage")!="energy_only_congestion_unverified":
        raise ValueError("invalid native Electra proof")
    route_ok(json.loads(read(REGISTRY,True)));route_ok(json.loads(read(REGISTRY,False)))
    incoming=json.loads(read(RENEWALS,False));replace=row(incoming)
    b=read(OFFERS,True)
    if served.get("files",{}).get(OFFERS)!=sha(b):raise ValueError("unattested previous Electra price scope")
    decoded=json.loads(b)
    if decoded.get("offers")!=decoded.get("directOffers") or not any(o.get("metadata",{}).get("electraDirectCongestionUnverified") is True for o in decoded["offers"]):
        raise ValueError("prior exact Electra scopes absent")
    if candidate.get(OFFERS)==sha(b) and prior==replace:return {}
    incoming["sources"][incoming["sources"].index(replace)]=prior
    result={OFFERS:b,RENEWALS:dump(incoming)}
    for path,body in result.items():
        dest=root/path
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():raise ValueError("unsafe Electra direct path")
        dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(body)
    return {path:{"sha256":sha(body),"bytes":len(body)} for path,body in result.items()}
