#!/usr/bin/env python3
"""Compile only unique, exact Metropolis EVSE prices with complete public fees."""
import argparse
import collections
import gzip
import json
from pathlib import Path

from stage_v9_collection import sha, utc, verified_files

SOURCE = "FR:metropolis_official"
GRID_FILE = "data/operator_direct/metropolis_official_grand_paris.json"


def stage_grid(raw, artifact):
    archive, files = verified_files(raw, SOURCE, artifact)
    grid = json.loads(files[GRID_FILE])
    if (grid["country"] != "FR" or grid["dataset"] != "metropolis-official-grand-paris"
            or grid["publicationStatus"] != "candidate_validated_source"
            or grid["sourceEvidence"]["officialOnly"] is not True
            or utc(grid["generatedAt"]) > utc(archive["created_at"])):
        raise ValueError("Invalid official Métropolis tariff collection")
    fee = grid["fees"]["postCharge"]
    if (fee["trigger"] != "after_10_minutes_without_charging_while_vehicle_remains_on_space"
            or fee["subscriptionBenefitsMustBeAppliedSeparately"] is not True):
        raise ValueError("Unverified Métropolis post-charge semantics")
    ref = artifact["workflow_run"]
    receipt = {"source": SOURCE, "runId": ref["id"], "sourceCommit": ref["head_sha"],
               "artifactId": artifact["id"], "sourceRetrievedAt": grid["generatedAt"],
               "archiveSha256": sha(raw), "files": {GRID_FILE: sha(files[GRID_FILE])},
               "publication": False}
    return {GRID_FILE: files[GRID_FILE]}, receipt


def reviewed_grid(grid):
    rates = grid["operatorDirect"]["publicNoSubscription"]
    fee = grid["fees"]["postCharge"]
    default, exceptions = fee["default"], fee["exceptions"]
    return {
        "3.7kW": {"energyEurPerKwh": rates["proximityUpTo3_7Kw"]["eurPerKwh"],
                  "postChargeEurPerMinute": default["proximityUpTo3_7KwEurPerMinute"]},
        "3.7_to_22_25kW": {"energyEurPerKwh": rates["cityAbove3_7To22_25Kw"]["eurPerKwh"],
                           "postChargeEurPerMinute": default["cityAbove3_7To22_25KwEurPerMinute"]},
        "Express_150_to_180kW": {"energyEurPerKwh": rates["express150To180Kw"]["eurPerKwh"],
                               "postChargeEurPerMinute": default["express150To180KwEurPerMinute"]},
        "Express_22kW": {"energyEurPerKwh": rates["cityAbove3_7To22_25Kw"]["eurPerKwh"],
                         "postChargeEurPerMinute": exceptions["22KwOnExpressSitesEurPerMinute"]},
        "graceMinutes": fee["graceMinutes"],
        "neuillyPostCharge": {"08:00-20:00": exceptions["neuillySurSeine"]["day0800To2000EurPerMinute"],
                              "20:00-08:00": exceptions["neuillySurSeine"]["night2000To0800EurPerMinute"]},
    }


def compile_offers(source_path: Path, static_path: Path, grid_path: Path | None = None):
    source = json.loads(source_path.read_text())
    generation = source["generatedAt"]
    if grid_path is not None:
        grid = json.loads(grid_path.read_bytes())
        if reviewed_grid(grid) != source["officialGrid"]:
            raise ValueError("New Métropolis rates require review against exact EVSE scope")
        generation = grid["generatedAt"]
    stations = json.load(gzip.open(static_path, "rt"))
    index = collections.defaultdict(list)
    for station in stations:
        for group in station[8] or []:
            for evse in group[6] or []:
                index[evse].append((station, group))
    seen = set()
    offers = []
    excluded = collections.Counter()
    held = []
    special = 0

    def exclude(item, reason, matches):
        excluded[reason] += 1
        held.append({"evseId": item["id_pdc_itinerance"], "priorStationId": item["id_station_itinerance"],
                     "currentStationIds":sorted({station[0] for station,_ in matches}), "reason":reason})

    for row in source["exact"]:
        evse = row["id_pdc_itinerance"]
        if evse in seen:
            raise ValueError(f"Duplicate Metropolis exact EVSE: {evse}")
        seen.add(evse)
        matches = index.get(evse, [])
        if len(matches) != 1:
            exclude(row, "missing_or_duplicate_static_evse", matches)
            continue
        station, group = matches[0]
        if station[0] != row["id_station_itinerance"] or "spie citynetworks" not in station[5].lower():
            exclude(row, "station_or_operator_mismatch", matches)
            continue
        power = float(group[3])
        source_power = float(row["powerKw"])
        power_match = abs(power - source_power) <= 0.01 or (source_power == 7.0 and power == 7.4)
        if not power_match or group[2] not in ("AC", "DC"):
            exclude(row, "power_or_connector_mismatch", matches)
            continue
        energy = float(row["energyEurPerKwh"])
        grace = row["postChargeGraceMinutes"]
        if energy not in (0.44, 0.53, 0.63) or grace != 10:
            exclude(row, "unexpected_tariff_component", matches)
            continue
        schedule = row.get("postChargeSchedule")
        if schedule:
            expected = [("08:00", "20:00", 0.2), ("20:00", "08:00", 0.1)]
            actual = [(w.get("start"), w.get("end"), w.get("eurPerMinute")) for w in schedule]
            if actual != expected or row.get("postChargeEurPerMinute") is not None or "Neuilly-sur-Seine" not in row["station"]:
                exclude(row, "unexpected_post_charge_schedule", matches)
                continue
            post_fee = {"graceMinutes": 10, "localRateWindows": schedule}
            special += 1
        else:
            if row.get("postChargeEurPerMinute") is None:
                exclude(row, "missing_post_charge_rate", matches)
                continue
            idle = float(row["postChargeEurPerMinute"])
            if idle not in (0.1, 0.2):
                exclude(row, "unexpected_tariff_component", matches)
                continue
            post_fee = {"graceMinutes": 10, "blockMinutes": 1,
                        "blockEur": idle, "rounding": "started_block"}
        offers.append({
            "id": f"metropolis-direct:{evse}", "provider": "Métropolis Recharge",
            "kind": "direct", "country": "FR", "currency": "EUR",
            "stationIds": [station[0]], "evseIds": [evse],
            "verifiedScope": "exact_evse", "directOperatorOnly": True,
            "operatorIds": ["SPIE CityNetworks"], "connectorKinds": [group[2]],
            "source": row["sourceUrl"], "sourceId": "france-spie-metropolis-direct-exact",
            "pricing": {"type": "rules", "timeZone": "Europe/Paris",
                        "rules": [{"scope": "allDay", "start": "00:00", "end": "24:00",
                                   "currency": "EUR", "pricePerKwh": energy,
                                   "energyRounding": "started_kwh"}],
                        "postChargeFee": post_fee},
            "note": f"{row['rule']}; exact EVSE; 10-minute post-charge grace"
                    + ("; Neuilly local day/night rates" if schedule else ""),
        })
    if len(seen) != len(source["exact"]):
        raise ValueError("Metropolis source exact list contains duplicate EVSE IDs")
    if len(offers) + sum(excluded.values()) != len(source["exact"]):
        raise AssertionError("Metropolis source accounting mismatch")
    return {"schemaVersion": 1, "country": "FR", "generatedAt": generation,
            "dataset": "metropolis-spie-direct-exact-v9",
            "policy": "Only unique exact EVSE, same national station/operator/power and complete official post-charge rule; Neuilly local day/night rates evaluated by session time",
            "directOffers": offers,
            **({"heldOffers":held} if grid_path is not None else {}),
            "stats": {"sourceExact": len(source["exact"]), "compiled": len(offers),
                      "specialRateWindowOffers": special,
                      "excluded": dict(sorted(excluded.items()))}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("static", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = compile_offers(args.source, args.static)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(result["stats"])


if __name__ == "__main__":
    main()
