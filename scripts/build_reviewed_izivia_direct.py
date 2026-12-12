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


FAST_TERMS = '-- De 9h à 11h et de 15h00 à 17h00 : 0,30€/kWh; <br>-- En dehors de ces horaires : 0,35€/kWh. <br>-- Surcoût de 0,30€/min après 1h de charge, quelque soit l’horaire. <br>Toutes minutes et kWh entamées sont dues. <br>-L’horaire de branchement définit la tarification pour toute la session.'


def add_catalogue(payload, receipt, directory, national_path):
    """Match the latest station text and connector inventory to current IRVE sockets."""
    from collections import Counter
    catalogue = json.loads((directory / "izivia_station_tariffs_latest.json").read_bytes())
    stations = catalogue["networks"]["IZIVIA FAST"]
    with gzip.open(national_path, "rt") as stream:
        rows = json.load(stream)
    counts = Counter(i for r in rows for g in r[8] or [] for i in g[6] or [])
    by_site = {row[0]: row for row in rows}
    national_counts = Counter(row[0] for row in rows)
    codes = Counter(site.get("code") for site in stations)
    review = set()
    rules = [{"scope": "timeWindow", "start": start, "end": end,
              "billing": "kwh", "pricePerKwh": rate, "currency": "EUR",
              "energyRounding": "started_kwh", "connectedTimeFreeMinutes": 60,
              "connectedTimePerMinuteAfterFreeEur": .30, "connectedTimeAfterFreeStepSeconds": 60}
             for start, end, rate in [("00:00", "09:00", .35), ("09:00", "11:00", .30),
                                      ("11:00", "15:00", .35), ("15:00", "17:00", .30),
                                      ("17:00", "24:00", .35)]]
    for site in stations:
        code = str(site.get("code") or "")
        sid = "FRIZFPFAST" + code
        if sid in receipt["reservedSites"]:
            continue
        row = by_site.get(sid)
        address = site.get("address") or {}
        street = " ".join(str(address.get("street") or "").casefold().split())
        postal = str(address.get("postalCode") or "")
        if (not row or national_counts[sid] != 1 or codes[code] != 1 or not code.isdigit()
                or site.get("legacyId") != f"FR*SOD*P*FAST*{code}*_*_*_"
                or site.get("status") != "direct_price_published"
                or site.get("directRawPricing") != [FAST_TERMS]
                or str(row[5]).upper() != "IZIVIA" or "IZIVIA FAST" not in str(row[1]).upper()
                or not street or street not in " ".join(str(row[2]).casefold().split())
                or not postal or postal not in str(row[2])):
            review.add(sid)
            continue
        for group in row[8] or []:
            kind, power = group[2:4]
            standard = ("combo_t2" if kind == "DC" and "CCS" in group[1] else
                        "t2" if kind == "AC" and "Type 2" in group[1] else None)
            matches = [c for c in site.get("connectorStats") or [] if standard
                       and c.get("standard") == standard and c.get("maxPowerInW") == power * 1000]
            if (len(matches) != 1 or matches[0].get("totalConnectorCount") != group[4]
                    or group[4] != len(group[6] or [])
                    or sum(g[2:4] == group[2:4] for g in row[8]) != 1):
                review.add(sid)
                continue
            for identity in group[6]:
                if not identity or counts[identity] != 1:
                    review.add(sid)
                    continue
                payload["directOffers"].append({
                    "id": f"izivia-fast-catalogue:{identity}", "sourceId": SOURCE,
                    "provider": "IZIVIA FAST direct", "countries": ["FR"], "currency": "EUR",
                    "source": "https://izivia.com/carte-bornes-de-recharge-izivia",
                    "stationIds": [sid], "evseIds": [identity], "operatorIds": ["IZIVIA"],
                    "connectorKinds": [kind], "directOperatorOnly": True,
                    "minPowerKw": power, "maxPowerKw": power,
                    "metadata": {"verified": True, "timeZone": "Europe/Paris",
                                 "verifiedStationId": sid, "collectedAt": catalogue["capturedAt"]},
                    "pricing": {"type": "rules", "priceSelectionBasis": "session_start_local_time",
                                "rules": rules}})
                receipt["acceptedEvse"].append(identity)
    receipt.update(catalogueDate=catalogue["capturedAt"], reviewSites=sorted(review))
