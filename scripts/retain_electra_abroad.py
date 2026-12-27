"""Keep the latest Electra prices abroad when a global build, which does not make them, is published."""
import json
from stage_electra_abroad import ID, POLICY, REGISTRY, RENEWALS, ROOT, connect, encode, served_receipts
from stage_verified_uk_pcpr import family, sha


def retain(target, source, old, manifest):
    before, files = old["files"], manifest["files"]
    if RENEWALS not in before or RENEWALS not in files:
        return None
    def served(p):
        raw = (target / p).read_bytes()
        if sha(raw) != before[p] or ".." in p:
            raise ValueError("Electra abroad retention: unverified " + p)
        return raw
    receipts, policy = served_receipts(json.loads(served(RENEWALS)))
    if not receipts or family(policy) != family(POLICY):
        return None
    for p in [p for p in files if p.startswith(ROOT) and p not in before]:
        del files[p]
    kept = [p for p in before if p.startswith(ROOT)]
    for p in kept:
        raw = served(p)
        (source / p).parent.mkdir(parents=True, exist_ok=True)
        (source / p).write_bytes(raw)
        files[p] = before[p]
    docs = {}
    for p in (REGISTRY, RENEWALS):
        raw = (source / p).read_bytes()
        if sha(raw) != files[p]:
            raise ValueError("Electra abroad retention: unverified " + p)
        docs[p] = json.loads(raw)
    connect(docs[REGISTRY], docs[RENEWALS], receipts)
    for p, doc in docs.items():
        (source / p).write_bytes(encode(doc))
        files[p] = sha(encode(doc))
    return {"id": ID, "keptFiles": len(kept), "countries": sorted(receipts)}
