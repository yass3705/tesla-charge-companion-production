"""Stage the global runtime's registered renewals using one source policy."""

import argparse
import concurrent.futures
from functools import partial
import json
import urllib.request
from pathlib import Path

from stage_v9_collection import FR, LBB, latest_candidates, sha, stage_available, utc
from qualify_v9_ocpi_collection import FORMATS, input_paths, inputs, prepare
import qualify_v9_belgium_collection as belgium
from build_spie_metropolis_direct_offers import SOURCE as METROPOLIS, stage_grid
import build_driveco_public_offers as driveco
import refresh_swiss_national as swiss
import refresh_uk_open_feeds as uk

NL = "NL:dotnl"
MA = "MA:evgo"
ROUTES = {
    FR: "france-national",
    NL: "netherlands-dotnl-national",
    MA: "morocco-evgo-native",
    LBB: "france-labornebleue-live",
    "GB:blink_pcpr": "uk-blink-pcpr-direct",
    "GB:gridserve_pcpr": "uk-gridserve-pcpr-direct",
    "GB:allego_uk_pcpr": "allego-uk-pcpr-direct",
    "GB:source_ev_pcpr": "uk-source-ev-pcpr-direct",
    belgium.NAP: "belgium-nap-national",
    belgium.ENERGYVISION: "energyvision-be-official",
    METROPOLIS: "france-spie-metropolis-direct-exact",
    driveco.SOURCE: driveco.RUNTIME_SOURCE,
    swiss.SOURCE: "switzerland-national",
    uk.SOURCE: "uk-production-open-feeds",
}
BOUNDARY_URL = (
    "https://api.pdok.nl/kadaster/brk-bestuurlijke-gebieden/ogc/v1/"
    "collections/landgebied/items?f=json&limit=2"
)
MAX_BOUNDARY_BYTES = 25_000_000


def directory(root, source):
    return root / source.replace(":", "_")


def qualification_inputs(source, datalab):
    if source == MA:
        path = datalab / "reports/morocco/evgo/latest-production-stations.json"
        return {"evgo_baseline": json.loads(path.read_bytes())}
    if source == NL:
        with urllib.request.urlopen(BOUNDARY_URL, timeout=60) as response:
            if response.geturl() != BOUNDARY_URL:
                raise ValueError("Unexpected national boundary redirect")
            boundary = response.read(MAX_BOUNDARY_BYTES + 1)
        if len(boundary) > MAX_BOUNDARY_BYTES:
            raise ValueError("National boundary exceeds download limit")
        return {"dotnl_boundary": boundary}
    if source in FORMATS:
        return {"prepare": partial(prepare, source)}
    if source in (belgium.NAP, belgium.ENERGYVISION):
        return {"prepare": partial(belgium.prepare, source)}
    if source == METROPOLIS:
        return {"prepare": stage_grid}
    if source == driveco.SOURCE:
        return {"prepare": driveco.prepare}
    if source == swiss.SOURCE:
        return {"prepare": swiss.prepare}
    if source == uk.SOURCE:
        return {"prepare": uk.prepare}
    return {}


def registered_candidates(source):
    return latest_candidates(source, artifact_name=swiss.ARTIFACT if source == swiss.SOURCE else None)


def stage_all(datalab, out, *, qualify=qualification_inputs, candidates=registered_candidates, stage=stage_available):
    out.mkdir(parents=True, exist_ok=True)

    def stage_one(source):
        entry = {"collection": source, "runtimeSource": ROUTES[source]}
        try:
            receipt = stage(candidates(source), source, directory(out, source),
                            **qualify(source, datalab))
        except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
            return {**entry, "disposition": "no_admissible_archive", "reason": type(error).__name__}
        return {**entry, "disposition": "staged", **{
            key: receipt[key] for key in ("runId", "artifactId", "sourceRetrievedAt", "rejectedNewerArchives")
        }}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(stage_one, ROUTES))
    report = {"schemaVersion": 1, "sources": results}
    (out / "collection-renewals.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def collection_root(root, source):
    if not root:
        return None
    path = directory(root, source)
    receipt_file = path / "source-receipt.json"
    if not receipt_file.is_file():
        return None
    try:
        receipt = json.loads(receipt_file.read_bytes())
        if receipt["source"] != source or receipt["publication"] is not False:
            raise ValueError("Invalid final-format receipt")
        files = receipt["files"]
        if not files or (source in FORMATS and set(files) != set(input_paths(source))):
            raise ValueError("Invalid final-format file list")
        for name, digest in files.items():
            file = (path / name).resolve()
            if not file.is_relative_to(path.resolve()) or sha(file.read_bytes()) != digest:
                raise ValueError("Changed final-format runtime file")
    except (OSError, EOFError, KeyError, TypeError, ValueError):
        return None
    return path


def final_format_root(root, source, baseline):
    path = collection_root(root, source)
    if path is None:
        return baseline
    try:
        receipt = json.loads((path / "source-receipt.json").read_bytes())
        _, audit_file = inputs(source)
        incumbent = baseline / audit_file
        if incumbent.exists() and utc(json.loads(incumbent.read_bytes())["collectedAt"]) > utc(receipt["sourceRetrievedAt"]):
            return baseline
    except (OSError, EOFError, KeyError, TypeError, ValueError):
        return baseline
    return path


def runtime_dispositions(registry, renewals, proofs):
    staged = {row["runtimeSource"]: row for row in renewals["sources"]}
    results = []
    for source in registry["sources"]:
        source_id = source["id"]
        record = {"id": source_id, "countries": source.get("countries", [])}
        if source_id in staged:
            record["selection"] = staged[source_id]
        if source_id in proofs:
            record["served"] = proofs[source_id]
        if source.get("active") is False:
            record.update(disposition="disabled", reason=source.get("disabledReason"))
        elif source_id in proofs:
            record["disposition"] = proofs[source_id]["state"]
        else:
            record["disposition"] = "runtime_reference_without_current_receipt"
        results.append(record)
    configured = set(staged) - {row["id"] for row in results}
    for source_id in sorted(configured):
        results.append({"id": source_id, "selection": staged[source_id], "disposition": "unavailable"})
    return {"schemaVersion": 1, "sources": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datalab", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage_all(args.datalab, args.out), indent=2))
