"""Retain validated direct-source bytes when the next extraction is inadmissible."""
import json

from ev_fr_preserve_native import STATIC, digest, encode

REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
# Each declared unit binds the served offer, its official input and its exact registry identity.
SOURCES = {
    "france-spie-metropolis-direct-exact": (
        "snapshot-inputs/FR/direct/metropolis_spie_direct_offers.json",
        "snapshot-inputs/FR/direct/metropolis_spie_official_france.json",
    ),
}


def retain(root, previous, candidate, fetch):
    if not all(p in tree for p in (REGISTRY, RENEWALS) for tree in (previous, candidate)):
        return {}
    root = root.resolve()

    def dest(p):
        a = root / p
        if not a.resolve().is_relative_to(root) or a.is_symlink():
            raise ValueError("Unsafe direct-source preservation path")
        return a

    def checked(p, old):
        raw = fetch(p) if old else dest(p).read_bytes()
        if digest(raw) != (previous if old else candidate).get(p):
            raise ValueError(f"Unverified last-good direct source bytes: {p}")
        return raw

    old_renewals, new_renewals = [json.loads(checked(RENEWALS, old)) for old in (True, False)]
    old_registry, new_registry = [json.loads(checked(REGISTRY, old)) for old in (True, False)]

    def find(doc, key):
        rows = [r for r in doc["sources"] if r["id"] == key]
        if len(rows) > 1:
            raise ValueError(f"Duplicate direct source identity: {key}")
        return rows[0] if rows else None

    writes = {}
    for key, paths in SOURCES.items():
        old_proof = find(old_renewals, key)
        if not old_proof or old_proof.get("disposition") not in ("accepted", "verified_last_good", "preserved_last_good"):
            continue
        served = old_proof.get("served", {})
        if type(served.get("runId")) is not int or type(served.get("artifactId")) is not int:
            continue
        new_proof = find(new_renewals, key)
        if (new_proof and new_proof.get("disposition") in ("accepted", "partial", "preserved_last_good", "verified_last_good")
                and all(p in candidate for p in paths)):
            continue
        if not previous.get(STATIC) or previous[STATIC] != candidate.get(STATIC):
            # Carry is not justified across a new identity scope; keep other sources advancing.
            print(f"Held {key}: French EVSE identity changed; no tariff carried")
            continue
        old_source = find(old_registry, key)
        if not old_source or old_source.get("adapter") != "direct-offer-json" or old_source.get("countries") != ["FR"] or \
                old_source.get("path") != "../" + paths[0] or old_source.get("active") is not True:
            raise ValueError(f"Unexpected last-good direct-source registration: {key}")
        for p in paths:
            raw = checked(p, True)
            if p==paths[0]:
                offers = json.loads(raw)
                if (offers.get("country")!="FR" or not offers.get("directOffers")
                    or any(o.get("sourceId") != key or o.get("verifiedScope") != "exact_evse" for o in offers["directOffers"])):
                    raise ValueError(f"Invalid previous direct offer scope: {key}")
            writes[p] = raw
        for document, old_row in ((new_registry, old_source), (new_renewals, old_proof)):
            match = find(document, key)
            if match:
                document["sources"][document["sources"].index(match)] = old_row
            else:
                document["sources"].append(old_row)

    if not writes:
        return {}
    writes.update({REGISTRY: encode(new_registry), RENEWALS: encode(new_renewals)})
    for p,raw in writes.items():
        target = dest(p)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return {p: {"sha256": digest(raw), "bytes": len(raw)} for p,raw in writes.items()}
