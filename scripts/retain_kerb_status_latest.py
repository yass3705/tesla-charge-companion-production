"""Preserve the exact last native Kerb status projection during a global rebuild."""
import json
from stage_kerb_status_native import SOURCE,RID,PATH,POLICY,REGISTRY,RENEWALS,registry_ok,scope,scrub,sha,utc,row,encode


def retain(root, previous, candidate, fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS,PATH)):
        return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("Unsafe Kerb path")
        body=fetch(name) if old else p.read_bytes()
        if sha(body)!=(previous if old else candidate)[name]:raise ValueError("Kerb signed bytes differ")
        return body
    oldreg,newreg=[json.loads(read(REGISTRY,x)) for x in (True,False)]
    olddoc,newdoc=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    try:
        registry_ok(oldreg);registry_ok(newreg)
        prior=row(olddoc,RID);nxt=row(newdoc,RID)
    except (ValueError,KeyError):
        return {}
    receipt=prior.get("served",{})
    if (prior.get("disposition")!="partial" or receipt.get("source")!=SOURCE
            or receipt.get("derived",{}).get("policy")!=POLICY or type(receipt.get("artifactId")) is not int):
        return {}
    old=read(PATH,True);prior_doc=scope(old)
    if sha(old)!=receipt.get("files",{}).get(PATH):
        raise ValueError("Old Kerb native receipt differs from actual bytes")
    nextbody=read(PATH,False);nextreceipt=nxt.get("served",{})
    # The currently reviewed status-only route never changes guest pricing or
    # inventory. A future verified guest-price importer needs a separately
    # reviewed retention migration rather than a blanket global override.
    if (nxt.get("disposition")=="partial" and nextreceipt.get("source")==SOURCE
            and nextreceipt.get("derived",{}).get("policy")==POLICY
            and nextreceipt.get("files",{}).get(PATH)==sha(nextbody)
            and type(nextreceipt.get("runId")) is int and nextreceipt["runId"]>receipt["runId"]
            and utc(nextreceipt["sourceRetrievedAt"])>utc(receipt["sourceRetrievedAt"])
            and scrub(scope(nextbody))==scrub(prior_doc)):
        return {}
    if nextbody==old and nxt==prior:return {}
    newdoc["sources"][newdoc["sources"].index(nxt)]=prior
    out={PATH:old,RENEWALS:encode(newdoc)}
    for path,body in out.items():
        dest=root/path
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():raise ValueError("Unsafe Kerb retention")
        dest.write_bytes(body)
    return {p:{"sha256":sha(v),"bytes":len(v)} for p,v in out.items()}
