"""Consume verified REVE checkpoints and update the existing Spain offer format."""

import collections
import gzip
import io
import json
import math
import re
import zipfile
from datetime import time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from stage_v9_collection import CAP, HEX, download, latest_candidates, sha, stage_available, utc, write_candidate

SOURCE = "ES:reve_stream"
NAME = "tcc-v9-REVE-generation"
FILES = (
    "reve_connector_tariffs_raw.json.gz",
    "reve_operational_status_raw.json.gz",
    "tariff_status_stream_state.json",
    "tariff_status_stream_last_run.json",
)
DIMENSIONS = {
    "ENERGY": ("pricePerKwh", "energyStepWh", 1),
    "TIME": ("chargingTimePerMinuteEur", "chargingTimeStepSeconds", 60),
    "PARKING_TIME": ("idlePerMinute", "parkingTimeStepSeconds", 60),
    "FLAT": ("sessionFeeEur", None, 1),
}
RESTRICTIONS = {
    "min_power": ("minPowerKw", 1), "max_power": ("maxPowerKw", 1),
    "min_kwh": ("minEnergyKwh", 1), "max_kwh": ("maxEnergyKwh", 1),
    "min_duration": ("minDurationMinutes", 60), "max_duration": ("maxDurationMinutes", 60),
    "reservation": ("reservationState", 1),
    "start_date": ("validFromDate", 1), "end_date": ("validThroughDate", 1),
}


DAYS = {day: number for number, day in enumerate(
    ("SUNDAY", "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY")
)}
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
CALENDAR = {"start_time", "end_time", "day_of_week", "start_date", "end_date"}


def tariff_zone(tile):
    south, north, west, east = (tile.get(key) for key in ("minLat", "maxLat", "minLon", "maxLon"))
    if None in (south, north, west, east):
        return None
    if 27 <= south <= north <= 30 and -19 <= west <= east <= -12:
        return "Atlantic/Canary"
    if 34 <= south <= north <= 44 and -11 <= west <= east <= 5:
        return "Europe/Madrid"
    return None


def verify_checkpoint(data, artifact):
    if len(data) != artifact["size_in_bytes"] or "sha256:" + sha(data) != artifact["digest"]:
        raise ValueError("REVE archive checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if sum(item.file_size for item in entries) > 4 * CAP or len(entries) != len(FILES) + 2:
            raise ValueError("Unexpected REVE archive size or member count")
        receipt = json.loads(archive.read("receipt.json"))
        pointer = json.loads(archive.read("current.json"))
        generation = pointer["generation"]
        if not HEX.fullmatch(generation) or receipt["generation"] != generation:
            raise ValueError("Invalid REVE generation")
        prefix = f"generations/{generation}/"
        if set(archive.namelist()) != {"receipt.json", "current.json", *(prefix + name for name in FILES)}:
            raise ValueError("Unexpected REVE members")
        ref = artifact["workflow_run"]
        if (receipt["source"] != SOURCE or receipt["runId"] != ref["id"] or receipt["head"] != ref["head_sha"]
                or receipt["published"] is not False or receipt["state"] not in
                {"partial", "quota", "complete", "already_complete"}):
            raise ValueError("Unusable REVE collection receipt")
        blobs = {name: archive.read(prefix + name) for name in FILES}
        if any(sha(body) != pointer["sha256"][name] for name, body in blobs.items()):
            raise ValueError("Invalid REVE checkpoint checksums")
    state = json.loads(blobs[FILES[2]])
    if state["country"] != "ES" or utc(state["updatedAt"]) > utc(artifact["created_at"]):
        raise ValueError("Invalid REVE country or extraction date")
    for stream, name in (("tariff", FILES[0]), ("status", FILES[1])):
        store = json.loads(gzip.decompress(blobs[name]))
        if (len(store) != state[f"{stream}RowsStored"]
                or state[f"{stream}PagesCollected"] != list(range(1, state[f"next{stream.title()}Page"]))):
            raise ValueError("REVE pages or row count do not reconcile")
    return blobs, {**receipt, "artifactId": artifact["id"], "sourceRetrievedAt": state["updatedAt"],
                   "archiveSha256": sha(data), "complete": state["complete"]}


def convert(tariff, retrieved_at, time_zone=None):
    if tariff.get("currency") != "EUR" or tariff.get("min_price") or tariff.get("max_price"):
        return None
    local_zone = ZoneInfo(time_zone) if time_zone else None
    validity = {}
    for key, field in (("start_date_time", "validFrom"), ("end_date_time", "validThrough")):
        if not tariff.get(key):
            continue
        if not local_zone:
            return None
        stamp = utc(tariff[key])
        if (field == "validFrom" and stamp > retrieved_at) or (field == "validThrough" and stamp <= retrieved_at):
            return None
        local = stamp.astimezone(local_zone)
        # Compare whole Madrid dates; leave partial boundary days unpriced.
        delta = (local.time() != time.min) if field == "validFrom" else -1
        validity[field] = (local.date() + timedelta(days=delta)).isoformat()

    groups = collections.defaultdict(list)
    for element in tariff.get("elements", ()):
        restrictions = element.get("restrictions") or {}
        if set(restrictions) - RESTRICTIONS.keys() - CALENDAR:
            return None
        if not local_zone and CALENDAR.intersection(restrictions):
            return None
        base = {field: restrictions[key] if unit == 1 else restrictions[key] / unit
                for key, (field, unit) in RESTRICTIONS.items() if key in restrictions}
        base["scope"] = "allDay"
        if "start_time" in restrictions or "end_time" in restrictions:
            start, end = restrictions.get("start_time", "00:00"), restrictions.get("end_time", "24:00")
            if (start, end) == ("00:00", "00:00"):  # OCPI ends a day at 00:00: this is the whole day.
                end = "24:00"
            if not CLOCK.fullmatch(start) or not (CLOCK.fullmatch(end) or end == "24:00") or start == end:
                return None
            if (start, end) != ("00:00", "24:00"):
                base.update(scope="timeWindow", start=start, end=end)
        if "day_of_week" in restrictions:
            days = restrictions["day_of_week"]
            if not isinstance(days, list) or not days or any(day not in DAYS for day in days):
                return None
            numbers = sorted({DAYS[day] for day in days})
            if len(numbers) != 7:
                base["daysOfWeek"] = numbers
        for component in element.get("price_components", ()):
            kind = component["type"]
            price, vat, step = component["price"], component.get("vat", 0), component.get("step_size", 0)
            if (kind not in DIMENSIONS or not all(type(v) in (float, int) and math.isfinite(v) and v >= 0
                                                 for v in (price, vat, step))):
                return None
            field, step_field, unit = DIMENSIONS[kind]
            rule = {**base, field: price * (1 + vat / 100) / unit}
            if step_field and step:
                rule[step_field] = step
            groups[kind].append(rule)
    if not groups:
        return None
    pricing = {"type": "component_groups", "componentGroups": [
        {"kind": kind, "rules": rules} for kind, rules in groups.items()
    ]}
    if time_zone:
        pricing["timeZone"] = time_zone
    if any(rule.get("scope") == "timeWindow" or rule.get("daysOfWeek")
           for rules in groups.values() for rule in rules):
        pricing["ocpiFirstMatch"] = True
    return {**validity, "pricing": pricing}


def refresh_offers(directory, tariffs, statuses, receipt):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    joined = {row["id"]: row["evse_id"] for row in statuses.values() if row.get("id") and row.get("evse_id")}
    connector_counts = collections.Counter(row["evse_id"] for row in tariffs.values())
    retrieved = utc(receipt["sourceRetrievedAt"])
    output, tiles, counts = {}, [], collections.Counter()
    for tile in manifest["tiles"]:
        name = tile["file"]
        if Path(name).name != name:
            raise ValueError("Unexpected REVE tile filename")
        data = (directory / name).read_bytes()
        if sha(data) != tile["sha256"]:
            raise ValueError("REVE baseline offer tile checksum mismatch")
        payload = json.loads(gzip.decompress(data))
        renewed = []
        time_zone = tariff_zone(tile)
        for offer in payload["directOffers"]:
            connector_id = offer["metadata"]["reveConnectorId"]
            row = tariffs.get(connector_id)
            if row is None:
                counts["not_yet_extracted"] += 1
                continue
            internal = row["evse_id"]
            national = joined.get(internal, internal)
            if (row["connector_id"] != connector_id or offer["evseIds"] != [national]
                    or connector_counts[internal] != 1):
                counts["identity_review"] += 1
                continue
            try:
                price = convert(row["tariffs"][0], retrieved, time_zone) if len(row["tariffs"]) == 1 else None
            except (KeyError, TypeError, ValueError, OverflowError):
                price = None
            if price is None:
                counts["tariff_review"] += 1
                continue
            renewed.append({**offer, **price, "metadata": {
                **offer["metadata"], "sourceRetrievedAt": receipt["sourceRetrievedAt"],
                "sourceTariffUpdatedAt": row.get("last_tariff_updated"),
            }})
        body = gzip.compress(json.dumps({**payload, "directOffers": renewed}).encode(), mtime=0)
        output[name] = body
        tiles.append({**tile, "count": len(renewed), "sha256": sha(body)})
    count = sum(tile["count"] for tile in tiles)
    if not count:
        raise ValueError("No exact REVE offer can be renewed")
    output["manifest.json"] = json.dumps({**manifest, "generatedAt": receipt["sourceRetrievedAt"],
                                          "offerCount": count, "tiles": tiles,
                                          "collectionComplete": receipt["complete"]}).encode()
    return output, {**receipt, "directOffers": count, "excludedPriorOffers": dict(counts)}


def historical_bindings(tariffs, statuses):
    """Index historical identity only; tariff values are never used."""
    by_internal = collections.defaultdict(set)
    by_national = collections.defaultdict(set)
    counts = collections.Counter()
    for row in statuses.values():
        if isinstance(row, dict) and row.get("id") and row.get("evse_id"):
            by_internal[row["id"]].add(row["evse_id"])
            by_national[row["evse_id"]].add(row["id"])
    for row in tariffs.values():
        if isinstance(row, dict) and row.get("evse_id"):
            counts[row["evse_id"]] += 1
    bindings = {}
    for key, row in tariffs.items():
        internal = row.get("evse_id")
        if row.get("connector_id") != key or counts[internal] != 1 or len(by_internal[internal]) != 1:
            continue
        profile = {k:v for k,v in row.items() if k not in {"tariffs","last_tariff_updated"}}
        national = next(iter(by_internal[internal]))
        if by_national[national] == {internal}:
            bindings[key] = (internal, national, profile)
    return bindings


def overlay_verified(directory, tariffs, statuses, receipt, *, bridge=None):
    """Update only material, demonstrably newer prices on exact existing offers.

    The output contains only changed tiles and, on material changes, the new
    Spain offer manifest. All untouched bytes are inherited from the active
    immutable public-data revision; a caller must pin and verify that revision.
    """
    retrieved = utc(receipt["sourceRetrievedAt"])
    manifest_bytes = (directory / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    joined = collections.defaultdict(set)
    for row in statuses.values():
        if isinstance(row, dict) and row.get("id") and row.get("evse_id"):
            joined[row["id"]].add(row["evse_id"])
    reverse = collections.defaultdict(set)
    for internal, nationals in joined.items():
        for national in nationals:
            reverse[national].add(internal)
    connector_counts = collections.Counter(row["evse_id"] for row in tariffs.values())
    output, tiles, counts, filenames, identities = {}, [], collections.Counter(), set(), set()
    identity_details = collections.Counter()
    validity = {"validFrom", "validThrough"}
    for tile in manifest["tiles"]:
        name = tile["file"]
        if not re.fullmatch(r"offers_-?\d+_-?\d+\.json\.gz", name) or name in filenames:
            raise ValueError("Unexpected or duplicate Spain offer tile filename")
        filenames.add(name)
        data = (directory / name).read_bytes()
        if sha(data) != tile["sha256"]:
            raise ValueError("Spain live offer tile checksum mismatch")
        payload = json.loads(gzip.decompress(data))
        source_rows = payload["directOffers"]
        if len(source_rows) != tile["count"]:
            raise ValueError("Spain tile counts differ")
        rows = []
        time_zone = tariff_zone(tile)
        for offer in source_rows:
            rows.append(offer)
            meta = offer["metadata"]
            connector_id = meta["reveConnectorId"]
            key = (connector_id, tuple(offer["evseIds"]), offer.get("stationId"))
            if key in identities:
                raise ValueError("Duplicate live REVE offer identity")
            identities.add(key)
            # A point with several cables has one price line per cable (stage_reve_completion.py): all must agree.
            cables = [tariffs.get(c) for c in meta.get("reveConnectorIds") or [connector_id]]
            row = cables[0]
            if None in cables:
                counts["absent_preserved"] += 1
                continue
            internal = row["evse_id"]
            national = joined.get(internal, {internal})
            if internal not in joined and bridge and connector_id in bridge:
                old_internal, old_national, old_profile = bridge[connector_id]
                profile = {k:v for k,v in row.items() if k not in {"tariffs","last_tariff_updated"}}
                if (internal == old_internal and profile == old_profile
                        and offer["evseIds"] == [old_national] and connector_counts[internal] == 1
                        and not (reverse[old_national] - {internal})):
                    national = {old_national}
                    identity_details["historical_exact_binding_used"] += 1
            mismatch = {"connector_id_disagrees": row["connector_id"] != connector_id,
                        "national_identity_unresolved_or_conflicting": len(national) != 1
                            or set(offer["evseIds"]) != national or len(offer["evseIds"]) != 1,
                        "multiple_tariff_connectors_per_evse": connector_counts[internal] != len(cables)
                            or any(c["evse_id"] != internal for c in cables)}
            if any(mismatch.values()):
                counts["identity_review_preserved"] += 1
                identity_details.update(k for k,v in mismatch.items() if v)
                continue
            try:
                prices = [convert(c["tariffs"][0], retrieved, time_zone) if len(c["tariffs"]) == 1 else None for c in cables]
                price = prices[0] if all(p == prices[0] for p in prices) else None
                row = max(cables, key=lambda c: utc(c["last_tariff_updated"]))
                updated = utc(row["last_tariff_updated"])
                prior = utc(meta["sourceTariffUpdatedAt"])
                if (price is not None and price.get("validThrough")
                        and (not time_zone or price["validThrough"] < retrieved.astimezone(ZoneInfo(time_zone)).date().isoformat())):
                    price = None
                if updated > retrieved or updated < prior:
                    price = None
            except (KeyError, TypeError, ValueError, OverflowError):
                price = None
            if price is None:
                counts["tariff_review_preserved"] += 1
                continue
            current = {k: offer[k] for k in ("pricing", *sorted(validity)) if k in offer}
            if current == price:
                counts["identical_preserved"] += 1
                continue
            if updated <= prior:
                counts["tariff_review_preserved"] += 1
                continue
            rows[-1] = {**{k:v for k,v in offer.items() if k not in validity}, **price, "metadata": {
                **meta, "sourceRetrievedAt": receipt["sourceRetrievedAt"],
                "sourceTariffUpdatedAt": row["last_tariff_updated"],
            }}
            counts["material_updated"] += 1
        if rows != source_rows:
            body = gzip.compress(json.dumps({**payload, "directOffers": rows}, sort_keys=True,
                                            separators=(",", ":")).encode(), mtime=0)
            output[name] = body
            tiles.append({**tile, "sha256": sha(body)})
        else:
            tiles.append(tile)
    if sum(counts.values()) != manifest["offerCount"]:
        raise ValueError("Spain before/after offer counts differ")
    if output:
        output["manifest.json"] = json.dumps({**manifest, "generatedAt": receipt["sourceRetrievedAt"],
                                               "tiles": tiles, "collectionComplete": False},
                                              sort_keys=True, separators=(",", ":")).encode()
    return output, {"state": "material_delta" if output else "unchanged",
                    "offersBefore": manifest["offerCount"], "offersAfter": manifest["offerCount"],
                    "counts": dict(counts), "identityReviewDetails": dict(identity_details),
                    "source": SOURCE, "runId": receipt["runId"],
                    "generation": receipt["generation"], "artifactId": receipt["artifactId"]}


def exact_overlay(directory, archive, artifact, *, run_id, head, artifact_id, generation, bridge=None):
    """Verify provenance before applying the Spain-only candidate merge."""
    origin = artifact.get("workflow_run") or {}
    if (origin.get("id"), origin.get("head_sha"), origin.get("head_branch"), artifact.get("id"), artifact.get("name")) != (
            run_id, head, "main", artifact_id, NAME) or artifact.get("expired") is not False:
        raise ValueError("REVE exact artifact provenance differs")
    blobs, receipt = verify_checkpoint(archive, artifact)
    if receipt["generation"] != generation:
        raise ValueError("REVE generation differs")
    state = json.loads(blobs[FILES[2]])
    report = json.loads(blobs[FILES[3]])
    requests = report.get("requests")
    if (report.get("stateAfter") != state or report.get("stoppedAfterError") is True
            or not isinstance(requests, list) or not 1 <= len(requests) <= 5
            or report.get("requestsAttempted") != len(requests)
            or report.get("requestsSucceeded") != len(requests)
            or any(req.get("status") != 200 or type(req.get("rowsReceived")) is not int
                   or req["rowsReceived"] <= 0 for req in requests)):
        raise ValueError("REVE artifact does not prove a successful useful batch")
    tariffs, statuses = (json.loads(gzip.decompress(blobs[name])) for name in FILES[:2])
    return overlay_verified(directory, tariffs, statuses, receipt, bridge=bridge)


def stage(directory, target):
    # Source qualification includes the exact price/EVSE joins so a rejected
    # newest checkpoint gets the same bounded fallback as other collections.
    def prepare(data, artifact):
        blobs, receipt = verify_checkpoint(data, artifact)
        tariffs, statuses = (json.loads(gzip.decompress(blobs[name])) for name in FILES[:2])
        return refresh_offers(directory, tariffs, statuses, receipt)

    return stage_available(latest_candidates(SOURCE, artifact_name=NAME), SOURCE, target, fetch=download,
                           prepare=prepare)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.baseline, args.output), indent=2))
