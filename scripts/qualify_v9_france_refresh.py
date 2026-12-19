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


# Reviewed against Data Lab 50375814157. Fingerprints pin station identity,
# address, coordinates, CPO, hours and all connector profiles including siblings.
RENUMBERED = {
    "FRLE2P4689578814665588176": ("FRLE2P2065861108419868068", 20,
        "b4b500dd1e757e3f9582d76b43bd81eda80d63ade10d0bd99a207f8699487f70",
        "9617d1577534455109243381eae955adcfa06f9ab9ec88fea9060b838677f8b6"),
    "FRLE2P7638053399659327319": ("FRLE2P4956359327496492646", 6,
        "a1b9f7dff42c1cf0411dcb5680c77eadad3062dec81e850083df7ab93cc90659",
        "1780152c69525ede38510b9b52216a21733252e974fa370280a47a1daec958e7"),
}
CATALOGUES = {
    "fecc54b698ee7816b25a9908915eff46c121b876649b3658d0d554a9687f2dd9": "Electra",
    "a84cd9374ffa000ac6fb744c8a9c8afb3a9c33d14b4f68aa649b6bdba996e32d": "Electroverse",
}


def verified_moves(previous, current, old, new):
    result = {}
    for src, (dst, count, left, right) in RENUMBERED.items():
        a, b = previous.get(src), current.get(dst)
        if not a or not b:
            continue
        if [sha(json.dumps(r[:9], separators=(",", ":")).encode()) for r in (a, b)] != [left, right]:
            continue
        ids = {code for group in a[8] for code in group[6]}
        if len(ids) == count and all(old.get(i) == {src} and new.get(i) == {dst} for i in ids):
            result.update(dict.fromkeys(ids, (src, dst)))
    return result


def national(root, *, profiles=None, witnesses=None):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["allFile"] == "all.json.gz", "Unexpected national catalogue path"
    body = (root / "all.json.gz").read_bytes()
    assert sha(body) == manifest["allSha256"], "National catalogue hash mismatch"
    rows = json.loads(gzip.decompress(body))
    assert len(rows) == manifest["stationCount"], "National station count mismatch"
    index = collections.defaultdict(set)
    for row in rows:
        if witnesses is not None and (row[0] in RENUMBERED or any(row[0] == t[0] for t in RENUMBERED.values())):
            witnesses[row[0]] = None if row[0] in witnesses else row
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


def historical_scope(old_sha, new_sha, platform):
    # Per-connector proof from Data Lab #405 follow-up, never valid for another census.
    if (platform != 'electroverse' or
            old_sha != '45283a8beac85f53e4a74f5aee5bbc10757bcb03a073a977144769f7ed234d2c' or
            new_sha != '123afe4d273354b82cb8e84a9bc81d3dc8215ed93722c81b530f7815604296ac'):
        return {}
    proof = Path(__file__).with_name('g5-fr-19.json')
    if not proof.is_file():
        return {}
    raw = proof.read_bytes()
    if sha(raw) != '87531ab2c69da7783538b96f17037c33cdbc973b66972370701cb84118af3e03':
        return {}
    return {key: (offer, src, dst) for key, offer, src, dst in json.loads(raw)['electroverse']['moves']}


def source_report(root, old, new, *, old_profiles=None, new_profiles=None, moves=None, scoped=None):
    manifest_bytes = (root / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    totals = dict.fromkeys(SAFE, 0)
    review = []
    confirmed = []
    provider = CATALOGUES.get(sha(manifest_bytes))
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
            meta = offer.get("metadata") or {}
            if (change == "relocated_unique" and len(keys) == 1
                    and ((moves or {}).get(keys[0]) == (next(iter(left)), next(iter(right)))
                         or (provider == 'Electroverse' and meta.get('identityMode') == 'exact_unique_national_irve_pdc'
                             and (scoped or {}).get(keys[0]) == (offer.get('id'), next(iter(left)), next(iter(right)))))
                    and provider and offer.get("provider") == provider and offer.get("countries") == ["FR"]
                    and meta.get("verified") is True and offer.get("verifiedScope", meta.get("verifiedScope")) == "exact_evse"
                    and norm(meta.get("nationalEvseId") or meta.get("physicalReference")) == keys[0]):
                confirmed.append({"offerId": offer["id"], "evseIds": keys,
                                  "previousStationIds": sorted(left), "currentStationIds": sorted(right)})
                continue
            if change != "same_station" or profile_changed:
                review.append({"offerId": offer.get("id"), "evseIds": keys,
                               "previousStationIds": sorted(left), "currentStationIds": sorted(right),
                               "reason": "connector_or_operator_changed" if change == "same_station" else change})

    assert sum(totals.values()) == manifest["stats"]["publishedOffers"], "Offer count mismatch"
    return {"manifestSha256": sha(manifest_bytes), "evaluatedOffers": sum(totals.values()),
            "transitions": totals, "verifiedRenumberings": confirmed, "review": review, "rawTariffAdmission": False,
            "state": "rebuild_identity_required" if review else "no_identity_regression_detected"}


def qualify(receipt, current, proposed, datalab):
    old_profiles, new_profiles = collections.defaultdict(set), collections.defaultdict(set)
    previous, current_rows = {}, {}
    old_manifest, old_index = national(current, profiles=old_profiles, witnesses=previous)
    next_manifest, next_index = national(proposed, profiles=new_profiles, witnesses=current_rows)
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
                                                  old_profiles=old_profiles, new_profiles=new_profiles,
                                                  scoped=historical_scope(old_manifest["allSha256"], next_manifest["allSha256"], key),
                                                  moves=verified_moves(previous, current_rows, old_index, next_index))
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
