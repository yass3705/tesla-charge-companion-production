"""Publish the supported base component of exact, public DRIVECO EVSE rates."""
import gzip
import json
import math

from stage_v9_collection import sha, utc, verified_files

SOURCE = "FR:driveco_evse"
RUNTIME_SOURCE = "france-driveco-exact-direct"
DATA = "data/operator_direct/driveco_evse_tariffs.json"


def prepare(raw, artifact):
    archive, files = verified_files(raw, SOURCE, artifact)
    data = json.loads(files[DATA])
    policy = data["policy"]
    ids = [row["evseId"] for row in (*data["resolved"], *data["unresolved"])]
    summary = data["summary"]
    if (data["dataset"] != "driveco-evse-direct-tariffs" or not ids or not all(ids)
            or len(ids) != len(set(ids)) or len(ids) != summary["rowCount"]
            or len(data["resolved"]) != summary["resolvedEnergyPriceRows"]
            or len(data["unresolved"]) != summary["unresolvedRows"]
            or not all(policy[key] is True for key in ("operatorDirectOnly", "roamingExcluded",
                     "referencePricesNeverUsedAsFallback", "matrixOSFNotInterpretedUntilSemanticsValidated"))
            or utc(data["generatedAt"]) > utc(archive["created_at"])):
        raise ValueError("Invalid DRIVECO direct collection")
    ref = artifact["workflow_run"]
    receipt = {"source": SOURCE, "runId": ref["id"], "sourceCommit": ref["head_sha"],
               "artifactId": artifact["id"], "sourceRetrievedAt": data["generatedAt"],
               "archiveSha256": sha(raw), "files": {DATA: sha(files[DATA])},
               "publication": False}
    return {DATA: files[DATA]}, receipt


def nonnegative_number(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def parking_fee(matrix):
    """`matrixOSF` for the two shapes that both intermediaries bill alike: a price per minute, 15 minutes after the charge.

    0.20 and 0.30 EUR are the prices they show, on every point compared (2026-12-27). Any other shape stays unknown."""
    first = {"duration": 0, "interval": 1, "gracePeriodBeforeOSF": 900}
    end = {"duration": 15, "interval": 1, "price": 0, "gracePeriodBeforeOSF": 0}
    shapes = {.2: ([], [end]), .3: ([],)}
    for price, tails in shapes.items():
        if any(matrix == [{**first, "price": price}, *tail] for tail in tails):
            return {"graceMinutes": 15, "eurPerMinute": price}
    return None


def compile_offers(source_file, national_file):
    document = json.loads(source_file.read_bytes())
    supported = {row["evseId"]: row for row in document["resolved"]}
    matches = {}
    with gzip.open(national_file, "rt") as stream:
        for location in json.load(stream):
            for point in location[8] or []:
                for evse in point[6] or []:
                    if evse in supported:
                        matches.setdefault(evse, []).append((location, point))

    offers = []
    for identity, source in supported.items():
        tariff, scope = source["tariff"], matches.get(identity, [])
        amounts = [tariff.get(key) for key in ("energyPriceEurPerKwh", "fixedPriceEur", "minimumBillingEur")]
        if (len(scope) != 1 or source["networkClass"] != "driveco_network"
                or source["operator"].strip().upper() != "DRIVECO"
                or source["feeSemantics"].get("safeForEnergyPrice") is not True
                or tariff["matrix"] or tariff["hasDynamicTarif"] is not False or tariff["ecoHour"] is not False
                or not all(map(nonnegative_number, amounts)) or amounts[0] <= 0):
            continue
        location, point = scope[0]
        if (location[0] != source["stationId"] or str(location[5]).strip().upper() != "DRIVECO"
                or point[2] not in ("AC", "DC") or abs(float(point[3]) - float(source["powerKw"])) > 0.1):
            continue
        fee = parking_fee(tariff.get("matrixOSF") or [])
        unknown_post_charge = bool(tariff.get("matrixOSF")) and not fee
        pricing = {"type": "rules", "timeZone": "Europe/Paris",
                   "rules": [{"scope": "allDay", "pricePerKwh": amounts[0], "sessionFeeEur": amounts[1]}],
                   "minimumTotalEur": amounts[2]}
        if fee:
            pricing["postChargeFee"] = fee
        if unknown_post_charge:
            pricing["postChargeFeeUnknown"] = True
        offers.append({
            "id": f"driveco-official:{identity}", "provider": "DRIVECO direct",
            "source": document["source"], "sourceId": RUNTIME_SOURCE, "currency": "EUR",
            "stationIds": [location[0]], "evseIds": [identity], "connectorKinds": [point[2]],
            "verifiedScope": "exact_evse_power", "minPowerKw": point[3], "maxPowerKw": point[3],
            "operatorIds": ["DRIVECO"], "directOperatorOnly": True, "pricing": pricing,
            "metadata": {"sourceUpdatedAt": document["generatedAt"], "timeZone": "Europe/Paris",
                         "parkingTermsUnresolved": unknown_post_charge},
        })
    return {"country": "FR", "generatedAt": document["generatedAt"], "directOffers": offers}
