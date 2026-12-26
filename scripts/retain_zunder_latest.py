"""Keep the verified Zunder station prices when a global build replaces the public data."""
import json
from stage_zunder_native import (ES_PATH, ES_ROW, ES_SOURCE, FR_PATH, FR_ROW, POLICY, REGISTRY, RENEWALS, STATIONS, add_route, is_zunder, zunder_rows)
from stage_verified_uk_pcpr import encode, family, row, sha


def retain(root, previous, candidate, fetch):
    if not all(p in files for files in (previous, candidate) for p in (REGISTRY, RENEWALS, FR_PATH)):
        return {}
    root = root.resolve()

    def target(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("unsafe Zunder retention path")
        return dest

    def read(p, old):
        raw = fetch(p) if old else target(p).read_bytes()
        if sha(raw) != (previous if old else candidate).get(p):
            raise ValueError("Zunder retention digest differs")
        return raw

    old_renewals, renewals = (json.loads(read(RENEWALS, k)) for k in (True, False))
    prior = row(old_renewals, FR_ROW).get("operatorReceipts", {}).get("zunder")
    if not prior or family(prior.get("policy")) != family(POLICY):
        return {}
    served = zunder_rows(json.loads(read(FR_PATH, True)))
    if sha(encode(served)) != prior["rulesSha256"] or any(o.get("verifiedScope") != "exact_evse" or not o.get("evseIds") for rows in served.values() for o in rows):
        raise ValueError("Zunder prior rule proof unbound")
    if row(json.loads(read(REGISTRY, True)), ES_ROW) != ES_SOURCE:
        raise ValueError("Zunder prior route changed")
    files = {}
    for p in (ES_PATH, STATIONS):
        files[p] = read(p, True)
        if sha(files[p]) != prior["files"][p]:
            raise ValueError("Zunder prior file proof unbound")
    fresh = json.loads(read(FR_PATH, False))
    for name, rows in served.items():
        fresh[name] = [o for o in fresh[name] if not is_zunder(o)] + rows
    row(renewals, FR_ROW).setdefault("operatorReceipts", {})["zunder"] = prior
    files.update({FR_PATH: encode(fresh), RENEWALS: encode(renewals), REGISTRY: encode(add_route(json.loads(read(REGISTRY, False))))})
    files = {p: b for p, b in files.items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).parent.mkdir(parents=True, exist_ok=True)
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
