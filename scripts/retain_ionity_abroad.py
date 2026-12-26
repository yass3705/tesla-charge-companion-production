"""Keep the newest IONITY prices abroad when a global build brings its older files back."""
import json
from stage_ionity_abroad import ID, POLICY, RAW, RENEWALS, transform, unpack
from stage_v9_collection import utc
from stage_verified_uk_pcpr import family, sha


def retain(root, previous, candidate, fetch):
    root = root.resolve()

    def target(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("unsafe IONITY retention path")
        return dest

    def served(p):
        raw = fetch(p)
        if sha(raw) != previous.get(p):
            raise ValueError("IONITY retention digest differs")
        return raw

    def built(p):
        raw = target(p).read_bytes()
        if sha(raw) != candidate.get(p):
            raise ValueError("IONITY retention digest differs")
        return raw

    if RENEWALS not in previous or RENEWALS not in candidate:
        return {}
    state = next((r for r in json.loads(served(RENEWALS))["sources"] if r["id"] == ID), {}).get("operatorReceipts", {}).get(ID)
    if not state or family(state.get("policy")) != family(POLICY):
        return {}
    raws = {c: served(RAW[c]) for c in state["countries"]}
    for country in list(raws):
        fresh = RAW[country] in candidate and unpack(built(RAW[country]))
        if fresh and utc(fresh["generatedAt"]) > utc(unpack(raws[country])["generatedAt"]):
            del raws[country], state["countries"][country]
    if not raws:
        return {}
    files = {p: b for p, b in transform(built, raws, state).items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).parent.mkdir(parents=True, exist_ok=True)
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
