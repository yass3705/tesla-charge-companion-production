"""Keep the newest French operator prices when a global build replaces the public data."""
import json
from stage_fr_latest_direct import ID, LM_PATH, PATH, POLICY, RECEIPT, REGISTRY, RENEWALS, ROUTE, add_route, footer
from stage_verified_uk_pcpr import encode, family, row, sha
from stage_v9_collection import utc


def retain(root, previous, candidate, fetch):
    if not all(p in files for files in (previous, candidate) for p in (REGISTRY, RENEWALS)) or PATH not in previous:
        return {}
    root = root.resolve()

    def target(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("unsafe French retention path")
        return dest

    def read(p, old):
        raw = fetch(p) if old else target(p).read_bytes()
        if sha(raw) != (previous if old else candidate).get(p):
            raise ValueError("French retention digest differs")
        return raw

    renewals = json.loads(read(RENEWALS, False))
    prior = row(json.loads(read(RENEWALS, True)), RECEIPT).get("operatorReceipts", {}).get(ID)
    if not prior or family(prior.get("policy")) != family(POLICY):
        return {}
    if row(json.loads(read(REGISTRY, True)), ID) != ROUTE:
        raise ValueError("French latest route changed")
    files = {PATH: read(PATH, True)}
    if prior.get("loadmotion"):
        served = read(LM_PATH, True)
        # The global build may carry a newer LoadMotion file of its own.
        fresh = json.loads(read(LM_PATH, False)) if LM_PATH in candidate else None
        if fresh and utc(fresh["generatedAt"]) > utc(json.loads(served)["generatedAt"]):
            prior = {**prior, "files": {PATH: prior["files"][PATH]}}
            del prior["loadmotion"]
        else:
            files[LM_PATH] = served
    if any(sha(files[p]) != prior["files"][p] for p in files):
        raise ValueError("French prior file proof unbound")
    row(renewals, RECEIPT).setdefault("operatorReceipts", {})[ID] = prior
    footer(renewals, prior)
    files.update({RENEWALS: encode(renewals), REGISTRY: encode(add_route(json.loads(read(REGISTRY, False)), prior["sources"]))})
    files = {p: b for p, b in files.items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).parent.mkdir(parents=True, exist_ok=True)
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
