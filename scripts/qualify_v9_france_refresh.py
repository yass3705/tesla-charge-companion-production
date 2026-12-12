#!/usr/bin/env python3
"""Qualify a France national refresh against current eMSP identities.

This is a non-public handoff audit. It never rewrites prices or changes
which version the runtime serves. A blocked source is reported separately.
"""
import argparse
import collections
import gzip
import json
from pathlib import Path

from audit_france_emsp_assignments import norm
from stage_v9_collection import sha, utc

PLATFORMS = {
    "electra": "electra/france",
    "electroverse": "electroverse/france-evse",
}
SAFE = ("same_station", "relocated_unique", "new_unique", "still_unmatched",
        "lost_unique", "ambiguous")


def national(root, *, profiles=None):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["allFile"] == "all.json.gz", "Unexpected national catalogue path"
    body = (root / "all.json.gz").read_bytes()
    assert sha(body) == manifest["allSha256"], "National catalogue hash mismatch"
    rows = json.loads(gzip.decompress(body))
    assert len(rows) == manifest["stationCount"], "National station count mismatch"
    index = collections.defaultdict(set)
    for row in rows:
        for group in row[8] or []:
            for evse in group[6] or []:
                if key := norm(evse):
                    index[key].add(row[0])
                    if profiles is not None:
                        profiles[key].add((row[0], row[5], group[1], group[2], group[3]))
    return manifest, index


def transition(before, after):
    if len(after) > 1:
        return "ambiguous"
    if not after:
        return "lost_unique" if len(before) == 1 else "still_unmatched"
    if len(before) != 1:
        return "new_unique"
    return "same_station" if before == after else "relocated_unique"


def source_report(root, old, new, *, old_profiles=None, new_profiles=None):
    manifest_bytes = (root / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    totals = dict.fromkeys(SAFE, 0)
    review = []
    for tile in manifest["tiles"]:
        path = tile["file"]
        assert Path(path).name == path, "Unexpected offer tile path"
        content = (root / path).read_bytes()
        assert sha(content) == tile["sha256"], "Offer tile hash mismatch"
        for offer in json.loads(gzip.decompress(content)).get("emspOffers", []):
            left, right = set(), set()
            for value in offer.get("evseIds") or ():
                key = norm(value)
                if key:
                    left.update(old.get(key, ()))
                    right.update(new.get(key, ()))
            change = transition(left, right)
            totals[change] += 1
            keys = sorted({key for value in offer.get("evseIds", []) if (key := norm(value))})
            profile_changed = old_profiles is not None and any(
                not old_profiles.get(key) or old_profiles.get(key) != new_profiles.get(key) for key in keys)
            if change != "same_station" or profile_changed:
                review.append({"offerId": offer.get("id"), "evseIds": keys,
                               "previousStationIds": sorted(left), "currentStationIds": sorted(right),
                               "reason": "connector_or_operator_changed" if change == "same_station" else change})

    assert sum(totals.values()) == manifest["stats"]["publishedOffers"], "Offer count mismatch"
    return {"manifestSha256": sha(manifest_bytes), "evaluatedOffers": sum(totals.values()),
            "transitions": totals, "review": review, "rawTariffAdmission": False,
            "state": "rebuild_identity_required" if review else "no_identity_regression_detected"}


def qualify(receipt, current, proposed, datalab):
    old_profiles, new_profiles = collections.defaultdict(set), collections.defaultdict(set)
    old_manifest, old_index = national(current, profiles=old_profiles)
    next_manifest, next_index = national(proposed, profiles=new_profiles)
    fields = ("allSha256", "sourceRetrievedAt", "stationCount", "pdcCount")
    if (receipt.get("publication") is not False or receipt.get("source") != "FR:irve_national"
            or any(receipt[k] != next_manifest[k] for k in fields)):
        raise ValueError("IRVE candidate does not match the extraction receipt")
    if utc(next_manifest["sourceRetrievedAt"]) < utc(old_manifest["sourceRetrievedAt"]):
        raise ValueError("Candidate would roll back the national extraction")
    platform_reports = {}
    for key, path in PLATFORMS.items():
        try:
            platform_reports[key] = source_report(datalab / "data/platforms" / path, old_index, next_index,
                                                  old_profiles=old_profiles, new_profiles=new_profiles)
        except (OSError, EOFError, KeyError, TypeError, ValueError, AssertionError) as error:
            # One failing platform must not suppress the other proof.
            platform_reports[key] = {"state": "verification_failed", "reason": type(error).__name__,
                                     "rawTariffAdmission": False}
    return {
        "publication": False, "servedNationalUnchanged": True,
        "candidateReceipt": receipt,
        "comparisonNational": {k: old_manifest[k] for k in fields},
        "platforms": platform_reports,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("receipt", "current", "proposed", "datalab", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    arg = parser.parse_args()
    result = qualify(json.loads(arg.receipt.read_text()), arg.current, arg.proposed, arg.datalab)
    arg.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
