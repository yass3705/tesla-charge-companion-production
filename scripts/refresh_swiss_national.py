"""Install the verified Swiss national inventory and recheck carried-over tariffs."""

from collections import Counter, defaultdict
import gzip
import io
import json
from pathlib import Path
import zipfile

import build_switzerland_v9 as swiss
from stage_v9_collection import sha, utc

SOURCE = "CH:national"
ARTIFACT = "tcc-v9-swiss-national-generation"
NATIONAL = "national/national.json"
MANIFEST = "national/manifest.json"
PROJECTION = "projections/generation.json"


def prepare(raw, artifact):
    if len(raw) != artifact["size_in_bytes"] or ("sha256:" + sha(raw)) != artifact["digest"]:
        raise ValueError("Invalid Swiss archive hash")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = archive.infolist()
        if (len(files) != 3 or {file.filename for file in files} != {NATIONAL, MANIFEST, PROJECTION}
                or archive.getinfo(NATIONAL).file_size > 80_000_000
                or any(archive.getinfo(name).file_size > 1_000_000 for name in (MANIFEST, PROJECTION))):
            raise ValueError("Invalid Swiss archive members")
        raw_national, raw_manifest = archive.read(NATIONAL), archive.read(MANIFEST)
        national, report = json.loads(raw_manifest), json.loads(archive.read(PROJECTION))
    ref = artifact["workflow_run"]
    if (national["source"] != swiss.NATIONAL_URL or national["runId"] != str(ref["id"])
            or sha(raw_national) != national["sha256"] or len(raw_national) != national["bytes"]
            or report["nationalSha256"] != national["sha256"]
            or report["status"] != "complete" or report["scope"] != "national_projection_only"
            or report["freshTariffProof"] is not False
            or utc(national["retrievedAt"]) > utc(artifact["created_at"])):
        raise ValueError("Swiss national proof differs from its publication")
    files = {NATIONAL: raw_national, MANIFEST: raw_manifest}
    receipt = {"source": SOURCE, "state": "accepted", "runId": ref["id"],
               "sourceCommit": ref["head_sha"], "artifactId": artifact["id"],
               "sourceRetrievedAt": national["retrievedAt"], "archiveSha256": sha(raw),
               "files": {key: sha(value) for key, value in files.items()}, "publication": False}
    return files, receipt


def index_inventory(directory):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    index = defaultdict(set)
    for tile in manifest["tiles"]:
        with gzip.open(directory / tile["file"], "rt") as stream:
            for station in json.load(stream):
                for config in station[8] or []:
                    for identity in config[6] or []:
                        index[swiss.norm_eid(identity)].add((station[0], config[2], float(config[3])))
    return index


def retain_tariffs(original, prior_index, latest_index):
    carried = {key: value for key, value in original.items() if not key.endswith("Offers")}
    excluded = Counter()
    review = []
    for channel in ("directOffers", "subscriptionOffers", "emspOffers"):
        retained = []
        for position, offer in enumerate(original.get(channel, [])):
            evses = offer.get("evseIds") or []
            keys = [swiss.norm_eid(evse) for evse in evses]
            if not evses:
                reason = "scope_without_evse"
            elif any(not key or len(latest_index.get(key, ())) != 1 for key in keys):
                reason = "evse_missing_or_ambiguous"
            elif any(latest_index[key] != prior_index.get(key) for key in keys):
                reason = "site_connector_or_power_changed"
            else:
                retained.append(offer)
                continue
            excluded[reason] += 1
            review.append({"channel":channel, "position":position, "offerId": offer["id"], "evseIds": evses, "reason": reason,
                           "previousStations": sorted({row[0] for key in keys for row in prior_index.get(key, ())}),
                           "currentStations": sorted({row[0] for key in keys for row in latest_index.get(key, ())})})
        carried[channel] = retained
    return carried, dict(sorted(excluded.items())), review


def compile_inventory(collection, baseline_static, baseline_offers, output):
    receipt = json.loads((collection / "source-receipt.json").read_bytes())
    feed = json.loads((collection / NATIONAL).read_bytes())
    entries = swiss.collect_national(feed)
    candidates = []
    for entry in entries:
        _, _, _, record = entry
        country = (record.get("Address") or {}).get("Country")
        lat, lon = swiss.coords(record)
        if country in ("CH", "CHE") and lat is not None and lon is not None and 45.7 <= lat <= 47.9 and 5.9 <= lon <= 10.6:
            candidates.append(entry)
    if not candidates or not baseline_offers.exists():
        raise ValueError("Swiss inventory cannot be requalified")
    directory = output / "switzerland-static"
    existing_root = getattr(swiss, "OUT_DIR", None)
    try:
        swiss.OUT_DIR = directory
        manifest = swiss.build_static(candidates, generated_at=receipt["sourceRetrievedAt"])
    finally:
        swiss.OUT_DIR = existing_root
    original = json.loads(baseline_offers.read_bytes())
    carried, excluded, review = retain_tariffs(original, index_inventory(baseline_static), index_inventory(directory))
    (output / "switzerland-offers.json").write_text(json.dumps(carried, ensure_ascii=False) + "\n")
    (output / "switzerland-tariff-review.json.gz").write_bytes(gzip.compress(json.dumps(review).encode(),mtime=0))
    receipt.update(heldNationalRows=len(entries)-len(candidates), stationCount=manifest["stationCount"],
                   evseCount=manifest["evseCount"],
                   runtimeManifestSha256=sha((directory / "manifest.json").read_bytes()),
                   runtimeTiles={tile["file"]: sha((directory / tile["file"]).read_bytes())
                                 for tile in manifest["tiles"]})
    rates = {"state":"verified_last_good", "sourceRetrievedAt":original["generatedAt"],
             "directOffers":len(carried["directOffers"]), "subscriptions":len(carried["subscriptionOffers"]),
             "excluded":excluded, "requalifiedAgainstNationalArtifactId":receipt["artifactId"]}
    return receipt, rates


def observation_delta(old, new, original, latest, feed, raw_counts, old_counts, new_counts, distance, norm):
    """Attach only identity evidence. No change to a price or its verification date."""
    updates = {}
    for _, _, raw_key, record in feed:
        key = swiss.norm_eid(raw_key)
        if not key or raw_counts[key] != 1 or old_counts[key] != 1 or new_counts[key] != 1:
            continue
        if len(old.get(key, ())) != 1 or old[key] != new.get(key):
            continue
        station, current, power = next(iter(old[key]))
        a, b = original.get(station), latest.get(station)
        if not a or not b or not current or not power or power <= 0:
            continue
        if not all(norm(a[i]) and norm(a[i]) == norm(b[i]) for i in (2,5)):
            continue
        if a[7] != b[7] or not distance(a,b) <= 20:
            continue
        if (record.get('Address') or {}).get('Country') not in ('CH','CHE'):
            continue
        updates[key] = dict(station=station, current=current, power=power, rawId=raw_key)
    return updates
