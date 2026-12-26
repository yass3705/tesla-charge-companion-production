"""Keep the German ad hoc prices when a global build brings its older pinned registry back.

The stations themselves are kept by the existing retention of the national inventory (nativeDailyReceipts)."""
import json
from stage_germany_national import ALL, OFFERS, POLICY, REGISTRY, RENEWALS, ROW, add_route, footer
from stage_verified_uk_pcpr import encode, family, sha


def retain(root, previous, candidate, fetch):
    if not all(p in previous for p in (RENEWALS, OFFERS, ALL)) or not all(p in candidate for p in (RENEWALS, REGISTRY)):
        return {}
    root = root.resolve()

    def target(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("unsafe German retention path")
        return dest

    def served(p):
        raw = fetch(p)
        if sha(raw) != previous.get(p):
            raise ValueError("German retention digest differs")
        return raw

    def built(p):
        raw = target(p).read_bytes()
        if sha(raw) != candidate[p]:
            raise ValueError("German retention digest differs")
        return json.loads(raw)

    state = next((r for r in json.loads(served(RENEWALS))["sources"] if r["id"] == ROW), {}).get("operatorReceipts", {}).get(ROW)
    if not state or family(state.get("policy")) != family(POLICY):
        return {}
    # A price is only useful with the charging points it names.
    if candidate.get(ALL) != previous[ALL]:
        raise ValueError("German stations were not kept")
    renewals = built(RENEWALS)
    footer(renewals, state)
    files = {OFFERS: served(OFFERS), REGISTRY: encode(add_route(built(REGISTRY))), RENEWALS: encode(renewals)}
    files = {p: b for p, b in files.items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).parent.mkdir(parents=True, exist_ok=True)
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
