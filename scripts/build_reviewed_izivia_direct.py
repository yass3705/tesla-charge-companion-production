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
    receipt = {"reservedSites": [station_id], "state": "verified_last_good" if prices else "unavailable",
               "source": proof["source"]["id"], "sourceRetrievedAt": proof["source"]["generatedAt"],
               "evidenceSha256": PROOF_FILE_SHA, "tariffProofSha256": TARIFF_SHA,
               "acceptedEvse": [offer["evseIds"][0] for offer in prices], "heldEvse": held}
    return {"country": "FR", "directOffers": prices}, receipt


def add_catalogue(payload, receipt, directory, national_path):
    """Match published station/plug offers to unique, current national sockets."""
    from collections import Counter
    from math import dist
    offers = json.loads((directory / "izivia_fast_direct_france_2026_10_06.json").read_bytes())
    inventory = json.loads((directory / "izivia_fast_inventory_france_2026_10_06.json").read_bytes())
    policy = offers["policy"]
    if not (offers["country"] == inventory["country"] == "FR" and policy["exactStationIdsOnly"]
            and policy["networkDefault"] is False and policy["fastOnly"] and policy["expressExcluded"]):
        raise ValueError("Unverified FAST source scope")
    stations = {s["sourceStationId"]: s for s in inventory["stations"]}
    if len(stations) != len(inventory["stations"]):
        raise ValueError("Ambiguous station inventory")
    with gzip.open(national_path, "rt") as stream:
        rows = json.load(stream)
    counts = Counter(i for r in rows for g in r[8] or [] for i in g[6] or [])
    by_site = {row[0]: row for row in rows if row[0] in stations}
    site_counts = Counter(row[0] for row in rows)
    candidates, review = {}, set()
    for offer in offers["directOffers"]:
        power = offer["metadata"]["powerKw"]
        kind = offer["metadata"]["connectorKind"]
        prefix, plug = {"AC": ("izivia-map-t2-", "Type 2"), "DC": ("izivia-map-combo_t2-", "CCS")}[kind]
        pricing = offer["pricing"]
        if (offer["connectorKinds"] != [kind] or offer["currency"] != "EUR"
                or pricing["priceSelectionBasis"] != "session_start_local_time"
                or not pricing["rules"] or not all(rule["pricePerKwh"] > 0 and
                    rule["energyRounding"] == "started_kwh" for rule in pricing["rules"])):
            continue
        for sid in offer["stationIds"]:
            site, row = stations.get(sid), by_site.get(sid)
            if not site or not row or site_counts[sid] != 1 or sid in receipt["reservedSites"]:
                continue
            if (site["networkBrand"] != "IZIVIA FAST" or str(row[5]).upper() != "IZIVIA"
                    or "IZIVIA FAST" not in str(row[1]).upper()
                    or dist(row[3:5], [site["latitude"], site["longitude"]]) > .001):
                review.add(sid)
                continue
            stalls = sum(e["stalls"] for e in site["evses"] if e["id"].startswith(prefix)
                         and any(c["kind"] == kind and c["powerKw"] == power for c in e["connectors"]))
            groups = [g for g in row[8] if g[2] == kind and g[3] == power and plug in g[1]]
            if not stalls or len(groups) != 1 or stalls != groups[0][4] or stalls != len(groups[0][6]):
                review.add(sid)
                continue
            for identity in groups[0][6]:
                if not identity or counts[identity] != 1:
                    review.add(sid)
                    continue
                candidates.setdefault(identity, []).append({
                    **offer, "id": f"izivia-fast-catalogue:{identity}", "sourceId": SOURCE,
                    "stationIds": [sid], "evseIds": [identity], "operatorIds": ["IZIVIA"],
                    "minPowerKw": power, "maxPowerKw": power,
                    "metadata": {**offer["metadata"], "verified": True, "stationCount": 1,
                                 "verifiedStationId": sid, "collectedAt": offers["generatedAt"]},
                    "pricing": {**pricing, "rules": [{**r, "connectedTimeAfterFreeStepSeconds": 60}
                                                     for r in pricing["rules"]]}})
    for identity, options in candidates.items():
        if len(options) == 1:
            payload["directOffers"].append(options[0])
            receipt["acceptedEvse"].append(identity)
        else:
            receipt["heldEvse"].append(identity)
    receipt.update(catalogueDate=offers["generatedAt"], reviewSites=sorted(review))
