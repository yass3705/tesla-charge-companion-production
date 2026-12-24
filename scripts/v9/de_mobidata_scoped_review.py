"""Offline review-only admission of a retained exact public Wirelane scope.
External reviewer supplies pinned independently verified national artifact and live
manifest SHA. This is not a trusted native workflow receipt or publication action.
"""
import argparse
import json
from pathlib import Path
from de_mobidata_readonly_admission import (
    sha, require, read_register, read_public, exact_profiles, price_candidate,
)
from de_mobidata_source_scope import verify_pages, exact_scope, utc

SOURCE = "datex2_wirelane"
SITE = "bnetza-site:579c437054d48825f2fc"
EQUIPMENT = "1151974"
LOCATION = "382083"
TILE = "t_104_21.json.gz"
APPROVED_EVSE = "DEWLNEP000709"
BASE = "https://api.mobidata-bw.de/ocpdb/api/public/"

def qualify(raw_dir, national_zip, public_dir, revision, manifest_sha,
            national_zip_sha, register_sha, register_run):
    receipt_bytes = (raw_dir / "receipt.json").read_bytes()
    receipt = json.loads(receipt_bytes)
    require(receipt["source"] == SOURCE, "unexpected_source")
    start, end = receipt["retrievalStartedAt"], receipt["retrievalEndedAt"]
    require(utc(start) <= utc(end), "invalid_window")
    rows = receipt["requests"]
    require(len({m["file"] for m in rows}) == len(rows), "duplicate_archive_file")
    objects = {}
    last = utc(start)
    for m in rows:
        path = m["file"]
        require(Path(path).name == path and path.endswith(".json"), "unsafe_archive_path")
        raw = (raw_dir / path).read_bytes()
        require(m["status"] == 200 and sha(raw) == m["sha256"] and len(raw) == m["bytes"],
                "raw_receipt_integrity")
        r_start, r_end = utc(m["requestedAt"]), utc(m["receivedAt"])
        require(last <= r_start <= r_end <= utc(end), "invalid_or_parallel_request_time")
        last = r_end
        objects[path] = (m, raw)
    require("sources.json" in objects and f"location-{LOCATION}.json" in objects, "missing_source_identity")
    registry_meta, registry_raw = objects.pop("sources.json")
    location_meta, location_raw = objects.pop(f"location-{LOCATION}.json")
    require(registry_meta["url"] == BASE+"v1/sources" and
            location_meta["url"] == BASE+"ocpi/3.0/locations/"+LOCATION, "source_identity_url")
    registry = json.loads(registry_raw)
    attribution = [s for s in registry["items"] if s["uid"] == SOURCE]
    require(len(attribution) == 1 and attribution[0]["static_status"] == "ACTIVE" and
            attribution[0]["realtime_status"] == "ACTIVE", "source_registry_identity")
    location = json.loads(location_raw)
    require(location["id"] == LOCATION and location["source"] == SOURCE, "source_location_identity")
    scopes = {}
    for resource in ("tariffs", "tariff-associations"):
        names = [name for name in objects if name.startswith(resource+"-")]
        # Ordering comes from the original sequential request receipt, not lexical page order.
        pages = [objects.pop(m["file"]) for m in rows if m["file"] in names]
        scopes[resource] = verify_pages(pages, SOURCE, resource, start, end)
    require(not objects, "unexpected_archive_scope")
    natrec, sites, count = read_register(national_zip.read_bytes(), national_zip_sha, register_sha, register_run)
    de = public_dir / "snapshot-inputs" / "DE"
    live, occurrences = read_public((public_dir / "data-manifest.json").read_bytes(), manifest_sha,
        (de / "all.json.gz").read_bytes(), (de / "tiles" / TILE).read_bytes(), TILE, SITE)
    evses = [e for pool in location["charging_pool"] for e in pool["evses"]]
    profiles = exact_profiles(sites.get(EQUIPMENT), location, evses, live, count, occurrences, register_sha, natrec)
    require(not live.get("pricing", {}).get("directCpo"), "incumbent_direct_offer_present")
    offers, held = [], []
    for e in evses:
        try:
            a, t = exact_scope(scopes["tariffs"], scopes["tariff-associations"], SOURCE, e, end)
            offered = price_candidate(e, live, profiles, SOURCE, t, a, attribution[0], end, register_sha)
            require(offered["evseId"] == APPROVED_EVSE, "outside_reviewed_exact_evse")
            offered["retrievedAt"] = next(m["receivedAt"] for m in rows if m["file"].startswith("tariffs-")
                and any(x["id"] == t["id"] for x in json.loads((raw_dir/m["file"]).read_bytes())["items"]))
            offers.append(offered)
        except ValueError as ex:
            held.append({"evseId": e["evse_id"], "reason": str(ex)})
    require(len(offers) > 0, "no_exact_ad_hoc_offer")
    return {"schema": "tcc/mobidata-direct-scoped-review/v1", "publicationEligible": False,
        "proofStatus": "current_signed_national_identity_and_complete_retained_source_scope",
        "parentRevision": revision, "parentManifestSha": manifest_sha, "nationalArchiveSha": national_zip_sha,
        "registerRun": str(register_run), "rawReceiptSha": sha(receipt_bytes), "retrievalStartedAt": start,
        "retrievalEndedAt": end, "tariffCount": len(scopes["tariffs"]),
        "associationCount": len(scopes["tariff-associations"]), "nativeConnectorProfiles": profiles,
        "reviewOnlyMobidataDirectOffers": offers, "held": held,
        "remaining": ["independent_trusted_collection_receipt_admission", "candidate_browser_QA"]}
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw_dir","national_zip","public_dir"): parser.add_argument(name, type=Path)
    for name in ("revision","manifest_sha","national_zip_sha","register_sha","register_run"): parser.add_argument(name)
    a = parser.parse_args()
    print(json.dumps(qualify(**vars(a)), ensure_ascii=False, indent=2))
if __name__ == "__main__":
    main()
