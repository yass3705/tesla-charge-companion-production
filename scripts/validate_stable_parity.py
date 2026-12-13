#!/usr/bin/env python3
import gzip
import hashlib
import json
import pathlib
import sys

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    stable=pathlib.Path(sys.argv[1])/"v9-production-runtime"
    snap=pathlib.Path(sys.argv[2])/"runtime"
    allow_tesla_override="--allow-tesla-override" in sys.argv[3:]
    allow_mac_tesla_override="--allow-mac-tesla-override" in sys.argv[3:]
    allow_country_tesla_priority="--allow-country-tesla-priority" in sys.argv[3:]
    allow_pinned_mac_handoff="--allow-pinned-mac-handoff" in sys.argv[3:]
    allow_nl_override="--allow-nl-override" in sys.argv[3:]
    allow_pricing_engine_override="--allow-pricing-engine-override" in sys.argv[3:]
    allow_production_owned_runtime="--allow-production-owned-runtime" in sys.argv[3:]
    critical=[
      "data/tesla_stations.json",
      "data/v9/spain-static/manifest.json",
      "data/v9/spain-static/all.json.gz",
      "data/non_tesla_netherlands/manifest.json",
      "data/non_tesla_netherlands/all.json.gz",
      "data/v9/switzerland-static/manifest.json",
      "data/v9/italy-static/manifest.json",
      "data/v9/italy-static/all.json.gz",
      "assets/v9/pricing-engine.js",
      "assets/v9/runtime-engine.js",
      "assets/v9/routing-engine.js",
      "assets/v9/browser-loaders.js",
      "assets/v9/browser-routing.js"
    ]
    if allow_tesla_override or allow_mac_tesla_override or allow_country_tesla_priority or allow_pinned_mac_handoff:
        critical=[rel for rel in critical if rel!="data/tesla_stations.json"]
        tesla=snap/"data/tesla_stations.json"
        assert tesla.exists() and tesla.stat().st_size>0, "Data Lab Tesla override missing/empty"
    if allow_mac_tesla_override:
        mac=pathlib.Path(sys.argv[1])/"data/tesla_stations.json"
        runtime=snap/"data/tesla_stations.json"
        assert mac.exists() and runtime.exists(), "Mac Tesla catalogue missing"
        assert sha(mac)==sha(runtime), "Mac Tesla catalogue differs from pinned Stable"
    if "--allow-reviewed-spain" in sys.argv[3:]:
        proof=pathlib.Path(sys.argv[2])/"snapshot-inputs/ES/reve-source.json"
        if proof.exists():
            national=snap/"data/v9/spain-static"
            info=json.loads((national/"manifest.json").read_text())
            assert sha(national/info["allFile"])==info["allSha256"]
            for tile in info["tiles"]:
                assert sha(national/tile["file"])==tile["sha256"]
                with gzip.open(national/tile["file"],"rt") as stream:
                    assert len(json.load(stream))==tile["count"]
            critical=[rel for rel in critical if not rel.startswith("data/v9/spain-static/")]
    if "--allow-reviewed-switzerland" in sys.argv[3:]:
        receipt_path=pathlib.Path(sys.argv[2])/"snapshot-inputs/CH/national-renewal.json"
        if receipt_path.is_file():
            receipt=json.loads(receipt_path.read_text())
            national=snap/"data/v9/switzerland-static"
            manifest_path=national/"manifest.json"
            info=json.loads(manifest_path.read_text())
            assert receipt["state"]=="accepted" and receipt["source"]=="CH:national"
            assert receipt["artifactId"] and receipt["runId"]
            assert sha(manifest_path)==receipt["runtimeManifestSha256"]
            assert info["country"]=="CH" and info["generatedAt"]==receipt["sourceRetrievedAt"]
            assert set(receipt["runtimeTiles"])=={tile["file"] for tile in info["tiles"]}=={
                path.name for path in national.glob("*.json.gz")
            }
            station_count, evse_count = 0, 0
            for tile in info["tiles"]:
                tile_path=national/tile["file"]
                assert sha(tile_path)==receipt["runtimeTiles"][tile["file"]]
                with gzip.open(tile_path,"rt") as stream:
                    stations=json.load(stream)
                assert len(stations)==tile["stationCount"]
                station_count+=len(stations)
                evse_count+=sum(len(station[8]) for station in stations)
            assert station_count==info["stationCount"]==receipt["stationCount"]
            assert evse_count==info["evseCount"]==receipt["evseCount"]
            critical.remove("data/v9/switzerland-static/manifest.json")
    if allow_country_tesla_priority:
        root=pathlib.Path(sys.argv[2])
        assert (root/"snapshot-inputs/TESLA/tariff-selection.json").exists(), "Tesla tariff selection report missing"
        assert (root/"snapshot-inputs/TESLA/mac-country-updates.json").exists(), "Mac country dates missing"
        assert (root/"snapshot-inputs/TESLA/suc-tracker-metadata.json").exists(), "SuC metadata missing"
    if allow_pinned_mac_handoff:
        root=pathlib.Path(sys.argv[2])
        proof=json.loads((root/"snapshot-inputs/TESLA/mac-source.json").read_text())
        raw=root/"snapshot-inputs/TESLA/mac-stations.json"
        assert sha(raw)==proof["catalogueSha256"], "Pinned Mac handoff digest mismatch"
        assert len(json.loads(raw.read_text()))==proof["stationCount"], "Pinned Mac handoff station count mismatch"
    if allow_pricing_engine_override:
        critical=[rel for rel in critical if rel!="assets/v9/pricing-engine.js"]
        assert (snap/"assets/v9/pricing-engine.js").exists(), "V9 pricing engine missing"
    if allow_nl_override:
        critical=[rel for rel in critical if rel not in {
          "data/non_tesla_netherlands/manifest.json",
          "data/non_tesla_netherlands/all.json.gz"
        }]
        root=pathlib.Path(sys.argv[2])
        if (root/"snapshot-inputs/NL/runtime/manifest.json").exists():
            nl_manifest=root/"snapshot-inputs/NL/runtime/manifest.json"
            nl_all=root/"snapshot-inputs/NL/runtime/all.json.gz"
        else:
            nl_manifest=snap/"data/non_tesla_netherlands/manifest.json"
            nl_all=snap/"data/non_tesla_netherlands/all.json.gz"
        assert nl_manifest.exists() and nl_manifest.stat().st_size>0, "Data Lab NL override manifest missing/empty"
        assert nl_all.exists() and nl_all.stat().st_size>0, "Data Lab NL override runtime missing/empty"
    if allow_production_owned_runtime:
        # Compare migrated modules with Production's immutable own sources,
        # retaining baseline equality for all other critical files.
        prod_root=pathlib.Path(__file__).resolve().parents[1]
        owned_paths={
            "assets/v9/runtime-engine.js",
            "assets/v9/offer-engine.js",
            "assets/v9/routing-engine.js",
            "assets/v9/browser-loaders.js",
            "assets/v9/browser-routing.js",
        }
        critical=[rel for rel in critical if rel not in owned_paths]
        for rel in sorted(owned_paths):
            owned=prod_root/"runtime-owned"/rel
            live=snap/rel
            assert owned.is_file() and owned.stat().st_size>0, f"Production-owned source absent: {rel}"
            assert live.is_file() and sha(live)==sha(owned), f"Production-owned runtime mismatch: {rel}"
    checked=0
    for rel in critical:
        a=stable/rel
        b=snap/rel
        assert a.exists(), f"stable critical file missing: {rel}"
        assert b.exists(), f"snapshot critical file missing: {rel}"
        assert sha(a)==sha(b), f"baseline parity drift: {rel}"
        checked+=1

    # New overlays must coexist with, not replace, the stable baseline.
    root=pathlib.Path(sys.argv[2])
    required=[
      "runtime-contract.json",
      "snapshot-inputs/CH/switzerland_public_charging_v9.json",
      "snapshot-inputs/FR/france_public_charging_canonical.json",
      "snapshot-inputs/DE/manifest.json",
      "snapshot-inputs/DE/all.json.gz",
      "snapshot-inputs/UK/manifest.json",
      "snapshot-inputs/UK/all.json.gz",
      "snapshot-inputs/MA/manifest.json"
    ]
    if allow_tesla_override:
        required.append("snapshot-inputs/TESLA/suc-tracker-metadata.json")
    if allow_mac_tesla_override:
        required.append("snapshot-inputs/TESLA/mac-suc-comparison.json")
    for rel in required:
        assert (root/rel).exists(), f"overlay missing: {rel}"

    print(f"PARITY PASS critical_files={checked} overlays={len(required)} tesla_override={allow_tesla_override} mac_tesla_override={allow_mac_tesla_override} nl_override={allow_nl_override}")

if __name__=="__main__":
    main()
