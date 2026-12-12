#!/usr/bin/env python3
"""Build a non-public La Borne Bleue Direct/subscriber candidate on latest IRVE."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import unicodedata

from audit_france_emsp_assignments import norm
from stage_v9_collection import FR, LBB, LBB_REL, sha

NATIONAL_ALL = "data/national/france-irve-static-v9/all.json.gz"


def label(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value or "").casefold() if c.isalnum())


def left_join(provider, national):
    index = defaultdict(list)
    for row in national:
        for group in row[8] or []:
            for evse in group[6] or []:
                index[norm(evse)].append((row, group))
    retained, held = [], Counter()
    seen = set()
    for station in provider["stations"]:
        accepted = []
        for offer in station["configurations"]:
            seen_id = offer["id"]
            if seen_id in seen:
                raise ValueError("Duplicate LBB configuration identity")
            seen.add(seen_id)
            keys = [norm(x) for x in offer.get("labornebleueEvseIds", [])]
            if (not keys or any(not k for k in keys) or len(set(keys)) != len(keys)
                    or any(len(index[k]) != 1 for k in keys)):
                held["missing_or_ambiguous_evse"] += 1
                continue
            targets = [index[k][0] for k in keys]
            if any(norm(row[0]) != norm(station["stationId"]) for row, _ in targets):
                held["station_changed"] += 1
                continue
            if (label(station.get("sourceNetworkLabel")) != "labornebleue"
                    or any(len(row) < 11 or label(row[10]) != "labornebleue" for row, _ in targets)):
                held["network_not_verified"] += 1
                continue
            operator = label(station.get("sourceOperatorLabel"))
            if not operator or any(label(row[5]) != operator for row, _ in targets):
                held["operator_changed"] += 1
                continue
            if any(group[2] != offer["kind"] or abs(float(group[3]) - float(offer["powerKw"])) > 1
                   for _, group in targets):
                held["power_or_current_changed"] += 1
                continue
            if (offer.get("offerType") != "operator_direct" or offer.get("labornebleueVerified") is not True
                    or offer.get("labornebleueOwnNetworkOnly") is not True or not offer.get("pricing", {}).get("rules")):
                held["rule_not_verified"] += 1
                continue
            # Copy the exact direct/subscriber tariff with its conditions intact.
            accepted.append(offer)
        if accepted:
            retained.append({**station, "configurations": accepted})
    return retained, held, len(seen)


def compile_candidate(france, lbb, out):
    def read(base, rel, source, digest_field):
        receipt = json.loads((base / "source-receipt.json").read_text())
        data = (base / rel).read_bytes()
        if receipt["source"] != source or receipt["publication"] is not False or sha(data) != receipt[digest_field]:
            raise ValueError("Source input does not match the admission receipt")
        return receipt, json.loads(gzip.decompress(data))

    irve, rows = read(france, NATIONAL_ALL, FR, "allSha256")
    tariff, provider = read(lbb, LBB_REL, LBB, "dataSha256")
    retained, held, initial = left_join(provider, rows)
    kept = [offer for station in retained for offer in station["configurations"]]
    if not kept or len(kept) + sum(held.values()) != initial:
        raise ValueError("LBB candidate did not reconcile")
    report = {"publication": False, "irve": irve, "tariff": tariff,
              "stations": len(retained), "configurations": len(kept),
              "subscriberConfigurations": sum(bool(offer.get("subscriptionId")) for offer in kept),
              "heldConfigurations": dict(held), "inputConfigurations": initial}
    counts = {**provider["counts"], "publishedStations": len(retained), "publishedConfigurations": len(kept),
              "publishedEvseSlots": len({norm(evse) for o in kept for evse in o["labornebleueEvseIds"]})}
    out.mkdir(parents=True, exist_ok=False)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "labornebleue-direct-qualified.json.gz").write_bytes(gzip.compress(
        (json.dumps({**provider, "counts": counts, "stations": retained, "joinQualification": report}, ensure_ascii=False) + "\n").encode(),
        mtime=0))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("france", "lbb", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    arg = p.parse_args()
    print(json.dumps(compile_candidate(arg.france, arg.lbb, arg.out), indent=2))
