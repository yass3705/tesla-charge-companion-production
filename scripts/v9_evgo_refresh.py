"""Verified isolated EVGO source renewal (recette only)."""
import json
from pathlib import Path

from stage_v9_collection import sha, utc
from source_inventory_drift import compare_inventory


def evgo_status(point):
    if point.get("isLongTermUnavailable") is True or point.get("isTemporarilyUnavailable") is True:
        return "out_of_service"
    native = str(point.get("status") or "").strip()
    if native in {"charging", "suspendedEV", "finishing", "preparing"}:
        return "occupied_or_active_session"
    if native == "available" and point.get("isAvailable") is True:
        return "available"
    if native in {"unavailable", "faulted", "offline", "unknown"}:
        return "out_of_service"
    return "unknown"


def runtime_coverage(payload):
    identities = coverage(payload)
    for station in payload["stations"]:
        try:
            lat, lon = float(station["latitude"]), float(station["longitude"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("Invalid EVGO GPS") from error
        if not (20 <= lat <= 37 and -18 <= lon <= 0):
            raise ValueError("Invalid EVGO GPS")
        if any(str(point.get("operational_class") or "").strip() != evgo_status(point)
               for point in station["evses"]):
            raise ValueError("EVGO runtime status mismatch")
    return identities

SOURCE = "MA:evgo"
REL = "reports/morocco/evgo/latest-production-stations.json"


def coverage(payload):
    stations = {}
    all_evses = set()
    for station in payload["stations"]:
        raw_sid = station["locationId"]
        sid = str(raw_sid).strip() if raw_sid is not None else ""
        evses = [str(point["id"]).strip() if point["id"] is not None else "" for point in station["evses"]]
        if not sid or sid in stations or not evses or "" in evses or len(evses) != len(set(evses)) or all_evses.intersection(evses):
            raise ValueError("Invalid source identities")
        stations[sid] = set(evses)
        all_evses.update(evses)
        for point in station["evses"]:
            if point.get("tariffId") is not None and (point.get("isFree") is True or point.get("priceMAD") == 0):
                raise ValueError("Referenced tariff must not be relabelled free")
    if (len(stations), len(all_evses)) != (payload["summary"]["station_count"], payload["summary"]["evse_count"]):
        raise ValueError("Source census mismatch")
    return stations


def qualify(old, data, receipt):
    next_data = json.loads(data)
    if (receipt.get("publication") is not False or receipt.get("source") != SOURCE
            or receipt.get("dataSha256") != sha(data)
            or receipt.get("sourceRetrievedAt") != next_data.get("generated_at")
            or next_data.get("source_host") != "cp.evgo.ma" or next_data.get("schema_version") != 4
            or utc(next_data["generated_at"]) < utc(old["generated_at"])):
        raise ValueError("Source generation mismatch or older than fallback")
    report = compare_inventory(coverage(old), runtime_coverage(next_data))
    if report["decision"] == "preserve_last_good":
        raise ValueError("Empty source inventory")
    return next_data


def select(baseline, candidate):
    old_bytes = Path(baseline).read_bytes()
    old = json.loads(old_bytes)
    try:
        candidate = Path(candidate)
        data = (candidate / REL).read_bytes()
        receipt = json.loads((candidate / "source-receipt.json").read_text())
        next_data = qualify(old, data, receipt)
        drift = compare_inventory(coverage(old), coverage(next_data))
        return data, {"state": "accepted_preview", **receipt, "inventoryDrift": drift}
    except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
        return old_bytes, {"state": "preserved_last_good", "source": SOURCE,
                           "sourceRetrievedAt": old.get("generated_at"),
                           "dataSha256": sha(old_bytes), "reason": type(error).__name__,
                           "publication": False}
