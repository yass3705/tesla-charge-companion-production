"""Apply the last official tariff cards again when a global build replaces the offers they settle."""
import json
import go_electric_italy as go
import spain_official_cards as spain
from french_official_cards import ELSEWHERE
from offer_groups import single
from abroad_official_cards import COUNTRIES
from stage_official_cards import CH, FEEDS, FR, FR_STATIC, ID, IT, IT_ROW, IZIVIA, POLICY, RENEWALS, footer, settle
from stage_verified_uk_pcpr import encode, family, row, sha


def retain(root, previous, candidate, fetch, *, spanish_served=False):
    """`spanish_served`: the published Spanish stations and offers replace those of the build after this step, so they are the ones settled."""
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
    if not prior or family(prior.get("policy")) != family(POLICY):
        return {}
    served = json.loads(read(IT, True))
    hpc = sorted(e for o in served["directOffers"] if o["provider"] == "Free To X" and o["metadata"].get("tariffClass") == "HPC" for e in o["evseIds"])
    paths = (FR, IZIVIA, FR_STATIC)
    if any(k in FEEDS[p] for p in (FR, IZIVIA) for k in prior["cards"]) and not all(p in candidate for p in paths):
        raise ValueError("French offers missing from the new build")
    files, _, counts, held = settle(lambda p: read(p, p in ELSEWHERE or spanish_served and (p.startswith(spain.FOLDER) or p == COUNTRIES["ES"][1])), prior["cards"], hpc, (lambda doc, known: go.keep(doc, single(served))) if prior.get(go.ID) else None,
                                     # The served offers of the Spanish register come back after this step: they decide which points already have a price.
                                     (lambda p: read(p, True)) if spain.INDEX in previous else None,
                                     # Likewise for the prices of the Electra application.
                                     lambda p: read(p, True))
    renewals = json.loads(read(RENEWALS, False))
    footer(renewals, {**prior, "offers": counts, "held": held, "files": {p: sha(b) for p, b in files.items()}})
    files[RENEWALS] = encode(renewals)
    files = {p: b for p, b in files.items() if candidate.get(p) != sha(b)}
    for p, b in files.items():
        target(p).parent.mkdir(exist_ok=True)
        target(p).write_bytes(b)
    return {p: {"sha256": sha(b), "bytes": len(b)} for p, b in files.items()}
