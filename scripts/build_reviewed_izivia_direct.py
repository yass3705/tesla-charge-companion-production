"""Rebind the independently verified IZIVIA offer to the current national EVSEs."""
import gzip
import json
from hashlib import sha256

SOURCE = "france-izivia-fast-direct-exact"
PROOF_FILE_SHA = "9c57b77669020daa792bed52106f0e9cd62e55ff351ac01595f50ea5653d3e5c"
TARIFF_SHA = "ff2ace1eeb4a33f54ea0e0f11c3f46863af70b078c9c9846576cf133cae9c420"


def compile_offers(proof_file, national_file):
    proof_bytes = proof_file.read_bytes()
    if sha256(proof_bytes).hexdigest() != PROOF_FILE_SHA:
        raise ValueError("Unrecognized reviewed IZIVIA evidence")
    proof = json.loads(proof_bytes)
    [site] = proof["stations"]
    station_id = site["sourceStationId"]
    evses = {point["id"]: point for point in proof["evses"]}
    connectors = {item["id"]: item for item in proof["connectors"]}
    official = {}
    for offer in proof["offers"]:
        point = evses[offer["scope"]["evseId"]]
        connector = connectors[offer["scope"]["connectorId"]]
        if (offer["channel"] != "Direct" or offer["rawOffer"]["proofSha256"] != TARIFF_SHA
                or point["stationId"] != site["id"] or connector["evseId"] != point["id"]
                or (connector["kind"], connector["powerKw"]) != ("DC", 150)
                or "CCS" not in connector["plugType"]):
            raise ValueError("Unsupported reviewed IZIVIA connector")
        official[point["officialEvseId"]] = offer
    with gzip.open(national_file, "rt") as stream:
        national = json.load(stream)
    matches = {identity: [] for identity in official}
    for row in national:
        for group in row[8] or []:
            for identity in group[6] or []:
                if identity in matches:
                    matches[identity].append((row, group))
    prices, held = [], []
    for identity, rows in matches.items():
        if len(rows) != 1:
            held.append(identity)
            continue
        row, group = rows[0]
        if (row[0] != station_id or str(row[5]).strip().upper() != "IZIVIA"
                or (group[2], float(group[3])) != ("DC", 150) or "CCS" not in group[1]):
            held.append(identity)
            continue
        prices.append({
            "id": f"izivia-fast-reviewed:{identity}",
            "provider": "IZIVIA FAST direct", "countries": ["FR"], "currency": "EUR",
            "source": proof["source"]["sourceUrl"], "sourceId": SOURCE,
            "stationIds": [station_id], "evseIds": [identity], "connectorKinds": ["DC"],
            "directOperatorOnly": True, "operatorIds": ["IZIVIA"],
            "verifiedScope": "exact_evse_power", "minPowerKw": 150, "maxPowerKw": 150,
            "pricing": {"type": "izivia_fast_fecamp_exact_20261205", "proofSha256": TARIFF_SHA},
            "metadata": {"verified": True, "sourceUpdatedAt": proof["source"]["generatedAt"],
                         "timeZone": "Europe/Paris", "verifiedStationId": station_id},
        })
    receipt = {"state": "verified_last_good" if prices else "unavailable",
               "source": proof["source"]["id"], "sourceRetrievedAt": proof["source"]["generatedAt"],
               "evidenceSha256": PROOF_FILE_SHA, "tariffProofSha256": TARIFF_SHA,
               "acceptedEvse": [offer["evseIds"][0] for offer in prices], "heldEvse": held}
    return {"country": "FR", "directOffers": prices}, receipt
