"""Apply the last official tariff cards again when a global build replaces the Italian or Swiss offers."""
import json
from stage_official_cards import CH, ID, IT, IT_ROW, POLICY, RENEWALS, footer, update
from stage_verified_uk_pcpr import encode, row, sha


def retain(root, previous, candidate, fetch):
    if not all(p in files for files in (previous, candidate) for p in (RENEWALS, IT, CH)):
        return {}
    root = root.resolve()

    def target(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("unsafe tariff card retention path")
        return dest

    def read(p, old):
        raw = fetch(p) if old else target(p).read_bytes()
        if sha(raw) != (previous if old else candidate).get(p):
            raise ValueError("tariff card retention digest differs")
        return raw

    prior = row(json.loads(read(RENEWALS, True)), IT_ROW).get("operatorReceipts", {}).get(ID)
    if not prior or prior.get("policy") != POLICY:
        return {}
    served = json.loads(read(IT, True))
    hpc = sorted(e for o in served["directOffers"] if o["provider"] == "Free To X" and o["metadata"].get("tariffClass") == "HPC" for e in o["evseIds"])
    files, counts = {}, {}
    for path in (IT, CH):
        raw = read(path, False)
        doc = json.loads(raw)
        counts.update(update(path, doc, prior["cards"], hpc))
        if json.loads(raw) != doc:
            files[path] = encode(doc)
    renewals = json.loads(read(RENEWALS, False))
    footer(renewals, {**prior, "offers": counts, "files": {p: sha(files[p]) if p in files else candidate[p] for p in (IT, CH)}})
    files[RENEWALS] = encode(renewals)
    files = {p: b for p, b in files.items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
