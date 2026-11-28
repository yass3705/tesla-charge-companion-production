"""Project the proven Greenspot, MobiSDEC and eCarUp subsets onto pinned catalogues."""
from __future__ import annotations

import argparse
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import gzip
import json
from pathlib import Path
import tempfile

from import_v9_bundle import sha256, verify
from import_v9_reviewed_france import NATIONAL, reviewed_archive
from package_v9_preproduction_map import ROOT, copy_preview_file, manifest_bytes


FREE = {"currency": "EUR", "free": True, "exclServiceProviderCosts": False,
        "timeslots": [{"always": True, "days": "General", "tariffItems": [{"type": "start", "price": 0}]}]}
MOBISDEC_FEE = {"graceAfterChargeCompleteMinutes": 15, "currentWebsiteEurPerMinute": 0.21,
                "nightWaiverWindow": "00:00-07:00", "nightWaiverAppliesToImmobilizationOnly": True,
                "energyStillBillableAtNight": True, "recommendedCalculatorValue": 0.21, "manualBillingCheckRequired": False}
ECARUP = "CH:ecarup_owner"
SWISS = "CH:swiss_integration"
SOURCES = {"FR:greenspot": NATIONAL, "FR:mobisdec_official": NATIONAL, ECARUP: SWISS}


def project_ecarup(payload, national, national_sha, archive_sha):
    if (payload.get("country"), payload.get("operatorId")) != ("CH", "CH*ECU"):
        raise ValueError("Unexpected eCarUp public direct scope")
    stations = {row["id"]: row for row in national["stations"]}
    cpos = {row["id"]: row for row in national["cpos"]}
    evses, connectors = defaultdict(list), defaultdict(list)
    for row in national["evses"]:
        evses[row.get("officialEvseId")].append(row)
    for row in national["connectors"]:
        connectors[row["evseId"]].append(row)
    old = {offer["scope"]["evseId"] for offer in national["offers"]
           if offer.get("sourceFile") == "data/switzerland/ecarup-owner-direct-tariffs.json"}
    outputs = {key: {} for key in ("stations", "cpos", "evses", "connectors", "offers")}
    decisions, seen = [], set()
    for raw in payload["evses"]:
        key, evidence, ec = raw["evseId"], raw["nationalRecord"], raw["ecarup"]
        if key in seen:
            raise ValueError("Duplicate reviewed eCarUp EVSE")
        seen.add(key)
        rows = evses[key]
        if len(rows) != 1 or (rows[0].get("rawSourceFields") or {}).get("ambiguousNationalEvseId"):
            decisions.append([key, "missing_or_ambiguous_national_evse"])
            continue
        row, = rows
        station, cpo = stations[row["stationId"]], cpos[row["cpoId"]]
        if row["id"] in old:
            decisions.append([key, "existing_canonical_evidence_retained"])
            continue
        plugs, power = connectors[row["id"]], ec.get("maxPowerW")
        if (cpo["sourceOperatorId"] != "CH*ECU" or row.get("accessibility") != "Free publicly accessible" or
                station.get("publicAccessDecision") == "exclude_non_public" or evidence.get("ChargingStationId") != station["sourceStationId"] or
                evidence.get("EvseID") != key or ec.get("hubjectId") != key):
            decisions.append([key, "identity_owner_or_access_contradiction"])
            continue
        if (len(plugs) != 1 or not power or plugs[0].get("powerKw") != power / 1000 or
                evidence.get("Plugs") != [plugs[0].get("plugType")] or not ec.get("connectorId")):
            decisions.append([key, "exact_single_connector_scope_unproved"])
            continue
        price = ec["price"]
        if (raw["classification"] != "priced_public_direct" or ec.get("accessType") != 0 or price.get("Currency") != "CHF" or
                price.get("ParkingPrice") != 0 or any(price.get(field) not in (0, None) for field in
                ("SpecialUserEnergyPrice", "SpecialUserParkingPrice", "PenaltyGracePeriodMinutes", "PenaltyMaxFee", "PenaltyPricePerMinute"))):
            decisions.append([key, "unsupported_fees_currency_or_eligibility"])
            continue
        plug, = plugs
        for group, value in (("stations", station), ("cpos", cpo), ("evses", row), ("connectors", plug)):
            outputs[group][value["id"]] = value
        oid = "tcc:" + sha256(f"{ECARUP}:{key}:{plug['id']}".encode())
        outputs["offers"][oid] = {"id": oid, "channel": "Direct", "calculationStatus": "not_evaluated",
            "scope": {"evseId": row["id"], "connectorId": plug["id"]}, "sourceEvseId": key,
            "sourceFile": "data/switzerland/ecarup-owner-direct-tariffs.json", "rawOffer": {
                "evseId": key, "classification": raw["classification"],
                "nationalRecord": {k: evidence[k] for k in ("EvseID", "ChargingStationId", "Plugs")},
                "ecarup": {k: ec[k] for k in ("hubjectId", "connectorId", "maxPowerW", "accessType", "price")}}}
        decisions.append([key, "admitted"])
    return {"schemaVersion": 1, "source": {"id": ECARUP, "nationalCanonicalSha256": national_sha,
            "artifactSha256": archive_sha, "generatedAt": payload["generatedAt"]}, "countries": [{"code": "CH"}],
            **{key: [rows[n] for n in sorted(rows)] for key, rows in outputs.items()}}, decisions


def greenspot(payload):
    if payload["country"] != "FR" or payload["cpo"] != "Greenspot":
        raise ValueError("Unexpected Greenspot scope")
    for row in payload["records"]:
        point, live, tariff = row["irve"], row["live"], row.get("directTariff")
        yield row["evseKey"], point["id_station_itinerance"], {
            "tariff": tariff, "officialEvseId": live.get("evseId"), "powerW": live.get("powerW"),
            "connectorType": live.get("connectorName"), "nationalFree": point.get("gratuit"),
            "operator": point.get("nom_operateur"), "stationId": live.get("location", {}).get("locationId"),
        }


def mobisdec(payload):
    direct = payload["operatorDirect"]
    if (payload["country"] != "FR" or payload["accessChannels"]["qrAdHoc"] is not True or
            payload["accessChannels"]["qrSubscriptionRequired"] is not False or
            payload["accessChannels"]["separateDirectEnergyPriceByChannelPublished"] is not False or
            direct["immobilization"] != MOBISDEC_FEE or direct["energyTariffs"]["normal22To25Kva"] != {"eurPerKwh": 0.47}):
        raise ValueError("Unexpected MobiSDEC public tariff")
    for point in payload["technical"]["stationExamplesFromOfficialDataset"].values():
        yield point["id_pdc_itinerance"], point["id_station_itinerance"], {
            "operator": point["nom_operateur"], "brand": point["nom_enseigne"], "powerKw": point["puissance_nominale"],
            "type2": point["prise_type_2"], "currency": "EUR", "pricePerKwh": 0.47,
            "postChargeFee": direct["immobilization"], "adr": point["adresse_station"],
        }


def compatible(source, raw, connector):
    if connector.get("kind") != "AC" or "Type 2" not in (connector.get("plugType") or ""):
        return False
    if source == "FR:mobisdec_official":
        return raw["powerKw"] == "22" and raw["type2"] == "True" and connector.get("powerKw") == 22
    power_w = raw["powerW"]
    if raw["connectorType"] != "IEC-62196-T2" or not isinstance(power_w, int) or power_w <= 0 or not connector.get("powerKw"):
        return False
    # IRVE is stored to a tenth of a kW for these points (22.08 kW -> 22.1).
    tenth = Decimal("0.1")
    return (Decimal(power_w) / 1000).quantize(tenth, rounding=ROUND_HALF_UP) == Decimal(str(connector["powerKw"])).quantize(tenth, rounding=ROUND_HALF_UP)


def project(source, payload, national, national_sha, archive_sha):
    station_index = {r["id"]: r for r in national["stations"]}
    cpos = {r["id"]: r for r in national["cpos"]}
    evses, connectors = defaultdict(list), defaultdict(list)
    for row in national["evses"]:
        evses[row.get("officialEvseId")].append(row)
    for row in national["connectors"]:
        connectors[row["evseId"]].append(row)
    output = {key: {} for key in ("stations", "cpos", "evses", "connectors", "offers")}
    decisions, seen = [], set()
    is_green = source == "FR:greenspot"
    for eid, sid, raw in (greenspot(payload) if is_green else mobisdec(payload)):
        if eid in seen:
            raise ValueError("Duplicate source PDC")
        seen.add(eid)
        matches = evses[eid]
        if len(matches) != 1 or (matches[0].get("rawSourceFields") or {}).get("ambiguousNationalEvseId"):
            decisions.append([eid, "missing_or_ambiguous_national_evse"])
            continue
        point, = matches
        station, cpo = station_index[point["stationId"]], cpos[point["cpoId"]]
        expected_operator = "greenspot" if is_green else "load stations"
        if (station["sourceStationId"] != sid or cpo["name"].casefold() != expected_operator or
                (raw["operator"] or "").casefold() != expected_operator or station.get("publicAccessDecision") == "exclude_non_public"):
            decisions.append([eid, "national_station_operator_or_access_contradiction"])
            continue
        if is_green and ((raw["officialEvseId"] or "").replace("*", "") != eid or raw["stationId"] != sid):
            decisions.append([eid, "source_point_or_station_contradiction"])
            continue
        if is_green and (raw["tariff"] != FREE or raw["nationalFree"] != "true"):
            decisions.append([eid, "paid_or_incomplete_tax_time_scope"])
            continue
        eligible = [r for r in connectors[point["id"]] if compatible(source, raw, r)]
        if len(eligible) != 1:
            decisions.append([eid, "unproved_connector_scope"])
            continue
        plug, = eligible
        for group, row in (("stations", station), ("cpos", cpo), ("evses", point), ("connectors", plug)):
            output[group][row["id"]] = row
        oid = "tcc:" + sha256(f"{source}:{eid}:{plug['id']}".encode())
        output["offers"][oid] = {"id": oid, "channel": "Direct", "calculationStatus": "not_evaluated",
            "scope": {"evseId": point["id"], "connectorId": plug["id"]}, "rawOffer": raw,
            "officialEvseId": eid, "sourceStationId": sid}
        decisions.append([eid, "admitted"])
    result = {"schemaVersion": 1, "source": {"id": source, "nationalCanonicalSha256": national_sha,
              "artifactSha256": archive_sha, "generatedAt": payload["generatedAt"]}, "countries": [{"code": "FR"}],
              **{key: [rows[i] for i in sorted(rows)] for key, rows in output.items()}}
    return result, decisions


def compose(base, output, inputs):
    if output.resolve() == ROOT or ROOT in output.resolve().parents:
        raise ValueError("Use isolated storage")
    manifest = verify(base)
    national_refs = {row["source"]: row for row in manifest["sources"] if row["source"] in {NATIONAL, SWISS}}
    catalogues = {}
    payloads, evidence = {}, {}
    for archive, receipt_path in inputs:
        receipt = json.loads(receipt_path.read_bytes())
        source = receipt["sourceId"]
        if source not in SOURCES or source in evidence or any(row["source"] == source for row in manifest["sources"]):
            raise ValueError("Unexpected or duplicate qualified source")
        _, primary, members = reviewed_archive(archive, receipt, source)
        raw = members[primary]
        if primary.endswith(".gz"):
            raw = gzip.decompress(raw)
        national_source = SOURCES[source]
        national_ref = national_refs[national_source]
        if national_source not in catalogues:
            catalogues[national_source] = json.loads((base / national_ref["path"]).read_bytes())
        args = (json.loads(raw), catalogues[national_source], national_ref["sha256"], receipt["artifactSetSha256"])
        result, decisions = project_ecarup(*args) if source == ECARUP else project(source, *args)
        if not result["offers"]:
            raise ValueError(f"Qualified source provides no exact offers: {source}")
        name = source.replace(":", "__") + ".json"
        payloads[name] = manifest_bytes(result)
        manifest["sources"].append({"source": source, "path": name, "sha256": sha256(payloads[name]),
            "sourceArtifactSha256": receipt["artifactSetSha256"], "canonicalSchemaVersion": 1})
        evidence[source] = {"artifactId": receipt["artifactId"], "zipSha256": receipt["artifactZipSha256"],
                            "offers": len(result["offers"]), "stations": len(result["stations"]), "decisions": decisions}
    manifest["sources"].sort(key=lambda row: row["source"])
    wire = manifest_bytes(manifest)
    bid = sha256(wire)
    output.mkdir(parents=True, exist_ok=True)
    if not (output / bid).exists():
        with tempfile.TemporaryDirectory(dir=output) as temporary:
            stage = Path(temporary) / bid
            stage.mkdir()
            for row in manifest["sources"]:
                name = row["path"]
                if name in payloads:
                    (stage / name).write_bytes(payloads[name])
                else:
                    copy_preview_file(base / name, stage / name)
            (stage / "manifest.json").write_bytes(wire)
            verify(stage)
            stage.rename(output / bid)
    else:
        verify(output / bid)
    return {"bundleId": bid, "previous": base.name, "nationalSha256": national_refs[NATIONAL]["sha256"], "sources": evidence}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, nargs=2, action="append", required=True)
    args = parser.parse_args()
    print(json.dumps(compose(args.base, args.output, args.artifact), indent=2))
