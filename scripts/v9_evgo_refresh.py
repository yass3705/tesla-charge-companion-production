"""Verified isolated EVGO source renewal (recette only)."""
import json
from pathlib import Path

from stage_v9_collection import sha, utc

SOURCE = "MA:evgo"
REL = "reports/morocco/evgo/latest-production-stations.json"


def coverage(payload):
    stations = {}
    all_evses = set()
    for station in payload["stations"]:
        sid = station["locationId"]
        evses = [str(point["id"]) for point in station["evses"]]
        if sid in stations or not evses or len(evses) != len(set(evses)) or all_evses.intersection(evses):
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
    prior, latest = coverage(old), coverage(next_data)
    if any(not ids.issubset(latest.get(sid, set())) for sid, ids in prior.items()):
        raise ValueError("EVGO identity regression")
    if not latest:
        raise ValueError("Empty source inventory")
    return next_data


def select(baseline, candidate):
    old_bytes = Path(baseline).read_bytes()
    old = json.loads(old_bytes)
    try:
        candidate = Path(candidate)
        data = (candidate / REL).read_bytes()
        receipt = json.loads((candidate / "source-receipt.json").read_text())
        qualify(old, data, receipt)
        return data, {"state": "accepted_preview", **receipt}
    except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
        return old_bytes, {"state": "preserved_last_good", "source": SOURCE,
                           "sourceRetrievedAt": old.get("generated_at"),
                           "dataSha256": sha(old_bytes), "reason": type(error).__name__,
                           "publication": False}
