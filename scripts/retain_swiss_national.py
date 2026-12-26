"""Keep the Swiss register data when a global build brings its older pinned Swiss files back."""
import json
from stage_swiss_national import AVIA, OFFERS, POLICY, RENEWALS, ROW, STATIC, STATIC_INDEX, footer
from stage_verified_uk_pcpr import encode, family, row, sha


def retain(root, previous, candidate, fetch):
    if not all(p in files for files in (previous, candidate) for p in (RENEWALS, OFFERS, AVIA, STATIC_INDEX)):
        return {}
    root = root.resolve()

    def target(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("unsafe Swiss retention path")
        return dest

    def served(p):
        raw = fetch(p)
        if sha(raw) != previous.get(p):
            raise ValueError("Swiss retention digest differs")
        return raw

    state = row(json.loads(served(RENEWALS)), ROW).get("operatorReceipts", {}).get(ROW)
    if not state or family(state.get("policy")) != family(POLICY):
        return {}
    index = json.loads(served(STATIC_INDEX))
    # The offers go back as served, the operators' own tariff cards included.
    files = {p: served(p) for p in (OFFERS, AVIA, STATIC_INDEX, *(f"{STATIC}/{t['file']}" for t in index["tiles"]))}
    raw = target(RENEWALS).read_bytes()
    if sha(raw) != candidate[RENEWALS]:
        raise ValueError("Swiss retention digest differs")
    renewals = json.loads(raw)
    footer(renewals, state)
    files[RENEWALS] = encode(renewals)
    files = {p: b for p, b in files.items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).parent.mkdir(parents=True, exist_ok=True)
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
