"""Carry exact latest British PCPR source bytes across an older global rebuild."""
import json
from pathlib import Path
from stage_v9_collection import sha
from stage_verified_uk_pcpr import ROUTES, paths, row, registry_ok, newer, keys, encode, REGISTRY, RENEWALS
from qualify_v9_ocpi_collection import inputs


def retain(root, previous, candidate, fetch):
    if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS)):
        return {}
    root=root.resolve()
    def read(name,old):
        p=root/name
        if not p.resolve().is_relative_to(root) or p.is_symlink():
            raise ValueError("Unsafe British source path")
        raw=fetch(name) if old else p.read_bytes()
        if sha(raw)!=(previous if old else candidate).get(name):
            raise ValueError("British source checksum differs")
        return raw
    old_registry,new_registry=[json.loads(read(REGISTRY,x)) for x in (True,False)]
    old_doc,new_doc=[json.loads(read(RENEWALS,x)) for x in (True,False)]
    out={}
    for source,(rid,_) in ROUTES.items():
        try:
            registry_ok(old_registry,source)
            registry_ok(new_registry,source)
            prior=row(old_doc,rid)
            nextrow=row(new_doc,rid)
        except (ValueError,KeyError):
            # A different registry/adapter is not an implicit authorization to
            # reactivate an old route.
            continue
        served=prior.get("served",{})
        if prior.get("disposition")!="accepted" or served.get("source")!=source or type(served.get("artifactId")) is not int:
            continue
        runtime,audit=paths(source)
        data_key,audit_key=inputs(source)
        old={p:read(p,True) for p in (runtime,audit)}
        expected=served.get("files",{})
        if sha(old[runtime])!=expected.get(data_key) or sha(old[audit])!=expected.get(audit_key):
            raise ValueError("Old British source receipt differs from actual bytes")
        latest=nextrow.get("served",{})
        if (nextrow.get("disposition")=="accepted" and latest.get("source")==source and
                type(latest.get("artifactId")) is int and newer(served,latest) and
                runtime in candidate and audit in candidate):
            try:
                fresh=read(runtime,False)
                recent_audit=read(audit,False)
                before,before_priced=keys(old[runtime])
                after,after_priced=keys(fresh)
                if (sha(fresh)==latest.get("files",{}).get(data_key) and
                    sha(recent_audit)==latest.get("files",{}).get(audit_key) and
                    before<=after and before_priced<=after_priced):
                    continue
            except (ValueError,KeyError,TypeError):
                # New source is inadmissible; retain the exact last good while
                # allowing other sources to publish.
                pass
        if (all(candidate.get(k)==sha(v) for k,v in old.items()) and nextrow==prior):
            continue
        out.update(old)
        new_doc["sources"][new_doc["sources"].index(nextrow)]=prior
    if not out:
        return {}
    out[RENEWALS]=encode(new_doc)
    for path,raw in out.items():
        p=root/path
        if not p.resolve().is_relative_to(root) or p.is_symlink():
            raise ValueError("Unsafe British retention destination")
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(raw)
    return {path:{"sha256":sha(raw),"bytes":len(raw)} for path,raw in out.items()}
