#!/usr/bin/env python3
import argparse
import gzip
import hashlib
import json
import pathlib
import sys
from build_germany_ionity_inventory_supplement import validate_built_provenance
from validate_r9_historical_sources import load_record, validate_compiled, validate_built_sources

EXPECTED={"TESLA","ES","NL","CH","MA","FR","IT","DE","UK","BE"}

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def revision_number(snapshot_id):
    if "-r" not in snapshot_id:
        return 1
    try:
        return int(snapshot_id.rsplit("-r",1)[1])
    except ValueError:
        return 1

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("root", type=pathlib.Path)
    parser.add_argument("snapshot_id", nargs="?")
    parser.add_argument("--preview-last-good", action="store_true")
    args=parser.parse_args()
    root=args.root
    manifest=load(root/"manifest.json")
    contract=load(root/"runtime-contract.json")
    rev=revision_number(manifest["snapshotId"])
    assert manifest["snapshotId"]==contract["snapshotId"]
    if args.snapshot_id is not None:
        assert manifest["snapshotId"]==args.snapshot_id, (manifest["snapshotId"],args.snapshot_id)
    assert manifest["policy"]=="fail-closed"
    full_scope="BE" in {d.get("id") for d in manifest.get("datasets",[])}
    assert set(contract["datasets"])==(EXPECTED if full_scope else EXPECTED-{"BE"})
    deployment=contract.get("deployment") or {}
    assert deployment.get("rootIndex")=="index.html", deployment
    assert deployment.get("shell")=="v9-production-shell/index.html", deployment
    assert deployment.get("controlFallback")=="control/index.html", deployment
    assert deployment.get("runtimeBase")=="runtime", deployment
    assert set(deployment.get("engineScopeCountries") or [])==({"FR","NL","IT","ES","CH","DE","GB","MA","BE"} if full_scope else {"FR","NL","IT","ES","CH","DE","GB","MA"}), deployment
    for rel in ("index.html","control/index.html","v9-production-shell/index.html","v9-production-shell/shell-config.json","assets/app.js","assets/update.js"):
        assert (root/rel).exists(), f"missing deployable file {rel}"
    root_index=(root/"index.html").read_text(encoding="utf-8")
    assert "v9-production-shell/" in root_index, "root does not enter V9 shell"
    control_index=(root/"control/index.html").read_text(encoding="utf-8")
    assert '<base href="../">' in control_index, "control fallback base missing"
    fallback_update=(root/"assets/update.js").read_text(encoding="utf-8")
    assert "legacy canary bootstrap intentionally disabled" in fallback_update
    shell_index=(root/"v9-production-shell/index.html").read_text(encoding="utf-8")
    for needle in (
        "assets/v9/adapters/germany-national.js",
        "assets/v9/adapters/netherlands-dotnl.js",
        "assets/v9/adapters/belgium-nap.js",
        "assets/v9/adapters/uk-open-feeds.js",
        "assets/v9/adapters/switzerland-avia.js",
        "assets/v9/adapters/italy-ionity-exact.js",
        "assets/v9/adapters/france-ionity-exact.js",
        "assets/v9/adapters/atlante-italy-exact.js",
        "assets/v9/production-loader-extension.js",
        "assets/v9/production-bootstrap.js",
        "../control/index.html",
    ):
        assert needle in shell_index, f"shell integration missing {needle}"
    shell_cfg=load(root/"v9-production-shell/shell-config.json")
    assert shell_cfg.get("runtimeBase")=="runtime", shell_cfg
    assert shell_cfg.get("controlIndex")=="../control/index.html", shell_cfg
    assert shell_cfg.get("snapshotId")==manifest["snapshotId"], shell_cfg
    assert set(shell_cfg.get("engineScopeCountries") or [])==({"FR","NL","IT","ES","CH","DE","GB","MA","BE"} if full_scope else {"FR","NL","IT","ES","CH","DE","GB","MA"}), shell_cfg

    runtime_integration=contract.get("runtimeIntegration") or {}
    registry_rel=runtime_integration.get("registry")
    assert registry_rel=="runtime/data/v9/source-registry.json", runtime_integration
    for rel in runtime_integration.get("scripts") or []:
        assert (root/rel).exists(), f"missing runtime integration script {rel}"
    registry=load(root/registry_rel)
    sources={x.get("id"):x for x in registry.get("sources",[]) if isinstance(x,dict)}
    if full_scope:
        # Require current national coverage from the exact snapshot-local bases.
        for identifier,path in (("netherlands-dotnl-national","snapshot-inputs/NL/runtime/manifest.json"),("belgium-nap-national","snapshot-inputs/BE/manifest.json")):
            src=sources.get(identifier) or {}
            assert src.get("active") is True and src.get("optional") is False, {identifier:src}
            assert (root/path).exists(), f"missing current national base {path}"
        assert (root/"snapshot-inputs/FR/platforms/electroverse/manifest.json").exists()
    de_src=sources.get("germany-production-snapshot") or {}
    uk_src=sources.get("uk-production-open-feeds") or {}
    assert de_src.get("adapter")=="germany-national-v1" and de_src.get("path")=="../snapshot-inputs/DE/all.json.gz", de_src
    assert de_src.get("ionityPath")=="../snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz", de_src
    assert (root/"snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz").exists()
    ionity_extra=sources.get("germany-ionity-isolated-r8") or {}
    assert ionity_extra.get("adapter")=="germany-national-v1", ionity_extra
    assert ionity_extra.get("path")=="../snapshot-inputs/DE/direct/ionity_isolated_unpriced_supplement.json",ionity_extra
    assert ionity_extra.get("active") is True and ionity_extra.get("optional") is False
    extra_path=root/"snapshot-inputs/DE/direct/ionity_isolated_unpriced_supplement.json"
    extra=load(extra_path)
    fallback_sha=None
    if args.preview_last_good:
        policy=load(pathlib.Path(__file__).resolve().parents[1]/"config/uk-direct-last-good.json")
        fallback_sha=policy["dataLabSha"]
    validate_built_provenance(
        extra, root/"snapshot-inputs/DE/all.json.gz",
        root/"snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz",
        manifest["sources"]["dataLab"]["sha"], allowed_preview_fallback_sha=fallback_sha)
    assert uk_src.get("adapter")=="uk-open-feeds-v1" and uk_src.get("path")=="../snapshot-inputs/UK/all.json.gz", uk_src
    assert de_src.get("optional") is False and uk_src.get("optional") is False
    ck_guest=sources.get("uk-connected-kerb-guest-direct") or {}
    assert ck_guest.get("adapter")=="uk-open-feeds-v1"
    assert ck_guest.get("path")=="../snapshot-inputs/UK/sources/uk_connected_kerb_v9.json.gz"
    if ck_guest.get("active"):
        assert ck_guest.get("optional") is False
        with gzip.open(root/"snapshot-inputs/UK/sources/uk_connected_kerb_v9.json.gz","rt",encoding="utf-8") as f: ck_payload=json.load(f)
        assert [s.get("id") for s in ck_payload.get("sources",[])]==["connected-kerb-guest"]
        ck_locations=ck_payload["sources"][0]["locations"]
        ck_exclusions=load(root/"snapshot-inputs/UK/reports/connected-kerb-price-exclusions.json")
        ck_integration=load(root/"snapshot-inputs/UK/reports/connected-kerb-integration.json")
        ck_connectors=[(loc,e,c) for loc in ck_locations for e in loc.get("evses") or [] for c in e.get("connectors") or []]
        assert ck_payload.get("operatorBaselineCollectedAt")==ck_exclusions.get("snapshotCollectedAt")==ck_integration.get("snapshotCollectedAt")
        assert ck_payload.get("collectedAt")==ck_exclusions.get("appCollectedAt")==ck_integration.get("appCollectedAt")
        assert len(ck_locations)==ck_exclusions.get("priceUnambiguousStationCount")==ck_integration.get("counts",{}).get("retainedStations")
        assert len(ck_connectors)==ck_exclusions.get("retainedConnectorCount")==ck_integration.get("counts",{}).get("validatedConnectors")
        assert len({(loc.get("id"),e.get("evse_id"),c.get("id")) for loc,e,c in ck_connectors})==len(ck_connectors)
    allego=sources.get("allego-uk-pcpr-direct") or {}
    if allego.get("path"):
        assert allego.get("active") is True and allego.get("optional") is False
        assert allego.get("path")=="../snapshot-inputs/UK/sources/uk_allego_uk_pcpr_v9.json.gz"
        assert allego.get("auditPath")=="../snapshot-inputs/UK/reports/allego_uk-pcpr-validation-latest.json"
        assert not allego.get("url") and not allego.get("auditUrl")
        assert (root/"snapshot-inputs/UK/reports/allego_uk-pcpr-validation-latest.json").exists()
    chargepoint=sources.get("uk-eco-movement-pcpr-cpo-direct") or {}
    assert chargepoint.get("active") is False and chargepoint.get("optional") is True, "unverified ChargePoint guest prices activated"
    ubi_src=sources.get("uk-ubitricity-pcpr-payg") or {}
    assert ubi_src.get("adapter")=="uk-open-feeds-v1"
    assert ubi_src.get("path")=="../snapshot-inputs/UK/sources/uk_ubitricity_v9.json.gz"
    source_ev=sources.get("uk-source-ev-pcpr-direct") or {}
    assert source_ev.get("adapter")=="uk-open-feeds-v1"
    assert source_ev.get("path")=="../snapshot-inputs/UK/sources/uk_source_ev_pcpr_v9.json.gz"
    source_ev_path=root/"snapshot-inputs/UK/sources/uk_source_ev_pcpr_v9.json.gz"
    assert not (root/"snapshot-inputs/UK/sources/uk_source_ev_pcpr.json.gz").exists(), "raw Source EV feed included"
    if source_ev.get("active"):
        assert source_ev.get("optional") is False and source_ev_path.exists()
        with gzip.open(source_ev_path,"rt",encoding="utf-8") as f: source_ev_payload=json.load(f)
        assert [s.get("id") for s in source_ev_payload.get("sources",[])]==["source-ev-uk-pcpr-direct"]
        assert source_ev_payload.get("country")=="GB"
    else:
        assert source_ev.get("optional") is True
    ubi_path=root/"snapshot-inputs/UK/sources/uk_ubitricity_v9.json.gz"
    # Explicit UK support hold: a historical file may exist for provenance,
    # but it must never become a pricing source in this V9 release.
    assert ubi_src.get("active") is False and ubi_src.get("optional") is True
    if args.preview_last_good:
        assert not ubi_path.exists(), "held Ubitricity data must stay upstream, not in the preview"
    elif ubi_path.exists():
        assert ubi_src.get("active") is False and ubi_src.get("optional") is True
        with gzip.open(ubi_path,"rt",encoding="utf-8") as f: ubi=json.load(f)
        assert [s.get("id") for s in ubi.get("sources",[])]==["ubitricity-pcpr-payg"]
        locations=ubi["sources"][0].get("locations") or []
        assert len(locations)>=12000
        connectors=[c for loc in locations for evse in loc.get("evses",[]) for c in evse.get("connectors",[])]
        assert len(connectors)>=14000
        assert sum(bool(c.get("validatedV9Offer")) for c in connectors)>13000
        assert all(c.get("tariff_ids")==[] for c in connectors)
    else:
        assert ubi_src.get("active") is False and ubi_src.get("optional") is True
    for source_id in ("morocco-evgo-native","morocco-fastvolt-public","morocco-totalenergies-hosts"):
        src=sources.get(source_id) or {}
        assert str(src.get("path","")).startswith("../snapshot-inputs/MA/sources/"), src
        assert not src.get("url"), src
    kw_src=sources.get("morocco-kilowatt-public") or {}
    assert kw_src.get("profile")=="kilowatt-native-local", kw_src
    assert str((kw_src.get("paths") or {}).get("inventory","")).startswith("../snapshot-inputs/MA/sources/"), kw_src
    assert str((kw_src.get("paths") or {}).get("native","")).startswith("../snapshot-inputs/MA/sources/"), kw_src
    assert not kw_src.get("urls"), kw_src
    atlante_fr=sources.get("atlante-direct-france") or {}
    assert atlante_fr.get("path")=="../snapshot-inputs/FR/direct/atlante_direct_stations_france_latest.json.gz", atlante_fr
    assert atlante_fr.get("active") is True, atlante_fr
    assert (root/"snapshot-inputs/FR/direct/atlante_direct_stations_france_latest.json.gz").exists()
    electroverse_fr=sources.get("france-electroverse-r8") or {}
    assert electroverse_fr.get("adapter")=="direct-offer-sharded-v1", electroverse_fr
    assert electroverse_fr.get("root")=="../snapshot-inputs/FR/platforms/electroverse/", electroverse_fr
    assert electroverse_fr.get("manifest")=="../snapshot-inputs/FR/platforms/electroverse/manifest.json", electroverse_fr
    assert electroverse_fr.get("optional") is False and electroverse_fr.get("active") is True, electroverse_fr
    ev_manifest_path=root/"snapshot-inputs/FR/platforms/electroverse/manifest.json"
    assert ev_manifest_path.exists(), ev_manifest_path
    ev_manifest=load(ev_manifest_path)
    ev_stats=ev_manifest.get("stats") or {}
    assert int(ev_stats.get("publishedOffers") or 0)>=5000, ev_stats
    assert int(ev_manifest.get("tileCount") or 0)==len(ev_manifest.get("tiles") or []), ev_manifest.get("tileCount")
    assert ev_manifest.get("policy",{}).get("evseLevelPricing") is True, ev_manifest.get("policy")
    assert ev_manifest.get("policy",{}).get("stationLevelFlattening") is False, ev_manifest.get("policy")
    # Overlay conservation: compiled tiles enrich the national identity hub;
    # complete source inventories must remain present and independently countable.
    ev_source_root=root/"snapshot-inputs/FR/platforms/electroverse-source"
    assert (ev_source_root/"tariff_cache/manifest.json").exists(), "Electroverse source cache missing"
    assert (ev_source_root/"irve_location_mapping.json").exists(), "Electroverse source mapping missing"
    ev_cache=load(ev_source_root/"tariff_cache/manifest.json")
    assert int(ev_cache.get("totalStations") or ev_cache.get("stationCount") or 0)>0, ev_cache
    if manifest["snapshotId"]=="2026-09-30-r9-electra-fr":
        r9_record=load_record(manifest)
        validate_built_sources(ev_source_root,r9_record)
        validate_compiled(ev_manifest_path.parent,r9_record)
    electra_src=sources.get("france-electra-platform") or {}
    assert electra_src.get("active") is True and electra_src.get("optional") is False, electra_src
    electra_root=root/"snapshot-inputs/FR/platforms/electra"
    electra_manifest_path=electra_root/"manifest.json"
    electra_manifest=load(electra_manifest_path)
    source_archive=electra_manifest.get("sourceArchive") or {}
    if source_archive:
        assert source_archive.get("file")=="source-locations.json.gz", source_archive
        electra_source_path=electra_root/source_archive["file"]
        assert electra_source_path.exists(), electra_source_path
        with gzip.open(electra_source_path,"rt",encoding="utf-8") as f:
            electra_source=json.load(f)
        assert len(electra_source.get("locations") or [])==int(source_archive.get("locationCount") or -1), source_archive
        assert int(source_archive.get("evseCount") or 0)>0, source_archive
    else:
        # Only explicitly recorded immutable pins may lack the Electra source
        # archive; their compiled manifest and every tile remain verified.
        if manifest["snapshotId"]=="2026-09-30-r9-electra-fr":
            r9_record=load_record(manifest)
            legacy={"schemaVersion":1,"snapshotId":r9_record["snapshotId"],
                    "dataLabSha":r9_record["dataLabSha"],
                    "compiledManifestSha256":r9_record["electraManifestSha256"],
                    "publishedOffers":r9_record["electraPublishedOffers"],
                    "publishedEvseIds":r9_record["electraPublishedEvseIds"],
                    "tileCount":r9_record["electraTileCount"]}
        else:
            legacy=load(pathlib.Path(__file__).resolve().parents[1]/"config/electra-legacy-source-provenance.json")
        assert legacy["schemaVersion"]==1
        assert manifest["snapshotId"]==legacy["snapshotId"]
        assert manifest["sources"]["dataLab"]["sha"]==legacy["dataLabSha"]
        assert hashlib.sha256(electra_manifest_path.read_bytes()).hexdigest()==legacy["compiledManifestSha256"]
        assert not (electra_root/"source-locations.json.gz").exists()
        assert int(electra_manifest["stats"]["publishedOffers"])==legacy["publishedOffers"]
        assert int(electra_manifest["stats"]["publishedEvseIds"])==legacy["publishedEvseIds"]
        assert electra_manifest["tileCount"]==len(electra_manifest["tiles"])==legacy["tileCount"]
        for tile in electra_manifest["tiles"]:
            tile_path=electra_root/tile["file"]
            assert tile_path.is_file() and tile_path.stat().st_size==tile["bytes"]
            assert hashlib.sha256(tile_path.read_bytes()).hexdigest()==tile["sha256"]
    electra_source_policy=load(electra_root/"source-policy.json")
    assert electra_source_policy.get("sourceArchive")==source_archive.get("file"), electra_source_policy

    avia_ch=sources.get("switzerland-avia-r8") or {}
    assert avia_ch.get("adapter")=="switzerland-avia-v1", avia_ch
    assert avia_ch.get("path")=="../snapshot-inputs/CH/direct/avia-guest-direct-tariffs.json", avia_ch
    assert avia_ch.get("optional") is False and avia_ch.get("active") is True, avia_ch
    assert (root/"snapshot-inputs/CH/direct/avia-guest-direct-tariffs.json").exists()
    atlante_it_src=sources.get("italy-atlante-r8") or {}
    assert atlante_it_src.get("adapter")=="atlante-italy-exact-v1", atlante_it_src
    assert atlante_it_src.get("path")=="../snapshot-inputs/IT/direct/atlante_direct_stations_italy_latest.json.gz", atlante_it_src
    assert atlante_it_src.get("optional") is False and atlante_it_src.get("active") is True, atlante_it_src
    atlante_it_path=root/"snapshot-inputs/IT/direct/atlante_direct_stations_italy_latest.json.gz"
    assert atlante_it_path.exists(), atlante_it_path
    with gzip.open(atlante_it_path,"rt",encoding="utf-8") as f:
        atlante_it=json.load(f)
    atlante_connectors=sum(len(x.get("connectors") or []) for x in atlante_it.get("locations") or [])
    atlante_priced=sum(1 for x in atlante_it.get("locations") or [] for y in x.get("connectors") or [] if y.get("pricePerKwhEur") not in (None,0))
    assert len(atlante_it.get("locations") or [])>=450, len(atlante_it.get("locations") or [])  # current source audit baseline >=450 (472 on 2026-10-01, 461 on 2026-10-11)
    assert atlante_connectors>=1800 and atlante_priced==atlante_connectors, {"connectors":atlante_connectors,"priced":atlante_priced}
    ionity_it_src=sources.get("italy-ionity-r8") or {}
    assert ionity_it_src.get("adapter")=="italy-ionity-exact-v1", ionity_it_src
    assert ionity_it_src.get("path")=="../snapshot-inputs/IT/direct/ionity_italy_exact_reconciliation_20260923.json", ionity_it_src
    assert ionity_it_src.get("optional") is False and ionity_it_src.get("active") is True, ionity_it_src
    ionity_it_rec=root/"snapshot-inputs/IT/direct/ionity_italy_exact_reconciliation_20260923.json"
    assert ionity_it_rec.exists(), ionity_it_rec
    rec=load(ionity_it_rec)
    assert rec["counts"]["resolvedPanEvses"]==300, rec["counts"]
    assert rec["counts"]["unresolvedPanEvses"]==13, rec["counts"]
    assert rec["counts"]["apiOnlyConnectors"]==25, rec["counts"]
    prod=registry.get("productionIntegration") or {}
    assert prod.get("remainingExternalSources")==[], prod

    for key,row in contract["datasets"].items():
        for field in ("entry","manifest","canonical","all","offers"):
            if field in row and isinstance(row[field],str):
                p=root/row[field]
                assert p.exists(), f"{key}: missing {field} {row[field]}"

    # Gridserve is a verified public-only, exact per-connector direct CPO source.
    grid_src=sources.get("uk-gridserve-pcpr-direct") or {}
    assert grid_src.get("adapter")=="uk-open-feeds-v1"
    assert grid_src.get("path")=="../snapshot-inputs/UK/sources/uk_gridserve_v9.json.gz"
    grid_path=root/"snapshot-inputs/UK/sources/uk_gridserve_v9.json.gz"
    assert not (root/"snapshot-inputs/UK/sources/uk_gridserve_pcpr_locations.json.gz").exists(), "raw private Gridserve locations included"
    assert not (root/"snapshot-inputs/UK/sources/uk_gridserve_pcpr_tariffs.json.gz").exists(), "unfiltered raw Gridserve tariffs included"
    if grid_path.exists():
        assert grid_src.get("active") is True and grid_src.get("optional") is False
        with gzip.open(grid_path,"rt",encoding="utf-8") as f:
            grid=json.load(f)
        assert len(grid.get("sources") or [])==1
        s=grid["sources"][0]
        assert s["id"]=="gridserve-pcpr-direct"
        tariffs={str(t["id"]):t for t in s["tariffs"]}
        assert len(tariffs)>=3
        locations=s["locations"]
        assert len(locations)>=100
        exact_links=0
        connectors=0
        for loc in locations:
            assert loc.get("publish") is True and loc.get("country_code")=="GB"
            for evse in loc.get("evses") or []:
                assert str(evse.get("status")).upper()!="REMOVED"
                for connector in evse.get("connectors") or []:
                    connectors+=1
                    tids=connector.get("tariff_ids") or []
                    assert all(str(tid) in tariffs for tid in tids)
                    assert all(tariffs[str(tid)].get("party_id")==loc.get("party_id") for tid in tids)
                    exact_links+=bool(tids)
        assert connectors>=1000 and exact_links>=1000
    # Guard against the earlier Tesla-inventory mistake for UK.
    # Progress ledgers are optional for historical snapshots created before
    # ledger centralisation. Revision-specific workflows may require them.
    uk=load(root/"snapshot-inputs/UK/manifest.json")
    assert uk["country"]=="GB"
    assert uk["canonicalCpoCount"]>=44
    assert uk["firstPassComplete"] is True
    assert not (root/"snapshot-inputs/UK/inventory.json").exists()

    # Ensure UK non-Tesla aggregate is valid gzip/JSON.
    with gzip.open(root/"snapshot-inputs/UK/all.json.gz","rt",encoding="utf-8") as f:
        uk_payload=json.load(f)
    assert isinstance(uk_payload,(dict,list))

    de=load(root/"snapshot-inputs/DE/manifest.json")
    de_source=load(root/"snapshot-inputs/DE/national-source-manifest.json")["stats"]
    assert de["stationCount"]==de_source["nonTeslaSites"]>0
    assert de["directCpoPricedSites"]==de_source["directCpoSites"]<=de["stationCount"]
    cpo=de["cpoStatus"]
    assert cpo["totalNamedCpos"]==sum(cpo[key] for key in ("complete","partial","blocked"))
    de_tiles=load(root/"snapshot-inputs/DE/tiles/manifest.json")
    assert de_tiles["stationCount"]==de["stationCount"], de_tiles
    assert de_tiles["tiledStationCount"]+de_tiles["skippedWithoutCoordinates"]==de["stationCount"], de_tiles
    assert de_tiles["tileCount"]==len(de_tiles["tiles"])>0, de_tiles
    assert de_src.get("tileManifest")=="../snapshot-inputs/DE/tiles/manifest.json", de_src
    assert de_src.get("tileRoot")=="../snapshot-inputs/DE/tiles/", de_src


    # Direct France operator overlays: fail closed on incomplete IONITY refresh.
    ionity_path=root/"snapshot-inputs/FR/direct/ionity_direct_stations_france.json.gz"
    if ionity_path.exists():
        with gzip.open(ionity_path,"rt",encoding="utf-8") as f:
            ion=json.load(f)
        assert ion["operator"]=="IONITY", ion.get("operator")
        ic=ion["counts"]
        assert ic["franceLocationCount"]>=180, ic
        assert ic["franceConnectorCount"]>=1800, ic
        assert ic["franceUnpricedConnectorCount"]==0, ic

    # IONITY Italy exact direct overlay must remain complete if present.
    ionity_it_path=root/"snapshot-inputs/IT/direct/ionity_direct_stations_italy.json.gz"
    if ionity_it_path.exists():
        with gzip.open(ionity_it_path,"rt",encoding="utf-8") as f:
            ion_it=json.load(f)
        assert ion_it["operator"]=="IONITY", ion_it.get("operator")
        itc=ion_it["counts"]
        assert itc["countryLocationCount"]>=40, itc
        assert itc["countryConnectorCount"]>=300, itc
        assert itc["countryUnpricedConnectorCount"]==0, itc

    # Kilowatt completeness is defined by the validated station tariff overlay,
    # not by requiring every raw native connector to carry rate_price.
    kw_overlay_path=root/"snapshot-inputs/MA/sources/kilowatt-tariff-overlay.json"
    if kw_overlay_path.exists():
        kw=load(kw_overlay_path)
        ks=kw["summary"]
        assert ks["productionStations"]==43, ks
        assert ks["unresolved"]==0, ks
        assert ks["free"]+ks["paid"]==ks["productionStations"], ks

    # IONITY Germany direct overlay must remain complete if present.
    ionity_de_path=root/"snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz"
    if ionity_de_path.exists():
        with gzip.open(ionity_de_path,"rt",encoding="utf-8") as f:
            ion_de=json.load(f)
        assert ion_de["operator"]=="IONITY", ion_de.get("operator")
        dec=ion_de["counts"]
        assert dec["countryLocationCount"]>=190, dec
        assert dec["countryConnectorCount"]>=1500, dec
        assert dec["countryUnpricedConnectorCount"]==0, dec

        # Production runtime applies IONITY DE only where the national baseline
        # has one unique station at the exact same 6-decimal coordinates and
        # that station is explicitly IONITY. Mixed site prices fail closed.
        if rev>=8:
            with gzip.open(root/"snapshot-inputs/DE/all.json.gz","rt",encoding="utf-8") as f:
                de_all=json.load(f)
            idx={}
            for site in de_all.get("sites",[]):
                co=site.get("coordinates") or {}
                try:key=(round(float(co.get("latitude")),6),round(float(co.get("longitude")),6))
                except (TypeError,ValueError):continue
                idx.setdefault(key,[]).append(site)
            safe=0
            for loc in ion_de.get("locations",[]):
                if str(loc.get("country","")).upper()!="DE" or loc.get("cpoIdentifier")!="IONITY_CPO":
                    continue
                try:key=(round(float(loc.get("latitude")),6),round(float(loc.get("longitude")),6))
                except (TypeError,ValueError):continue
                matches=idx.get(key,[])
                if len(matches)!=1 or "ionity" not in str(matches[0].get("operator","")).lower():
                    continue
                connectors=loc.get("connectors") or []
                if not connectors or any(c.get("pricePerKwhEur") in (None,0) for c in connectors):
                    continue
                prices={round(float(c["pricePerKwhEur"]),6) for c in connectors}
                kinds={str(c.get("kind","")).upper() for c in connectors}
                if len(prices)==1 and len(kinds)==1 and next(iter(kinds)) in {"AC","DC"}:
                    safe+=1
            assert safe>=120, {"safeIonityGermanySites":safe}

    ma=load(root/"snapshot-inputs/MA/manifest.json")
    labels={x["label"] for x in ma["sources"]}
    base_labels={"EVGO","FastVolt","FastVolt tariff","Kilowatt inventory","Kilowatt native","Kilowatt overlay","EVOne policy"}
    assert base_labels <= labels
    evgo = load(root/"snapshot-inputs/MA/sources/evgo-production.json")
    count = len(evgo["stations"])
    points = sum(len(st["evses"]) for st in evgo["stations"])
    assert count >= 17 and points >= 43
    assert ma["knownSourceCounts"]["EVGO"] == {"stations":count,"evses":points}
    assert ma["knownSourceCounts"]["FastVolt"]["productionCandidates"]==97
    assert ma["knownSourceCounts"]["Kilowatt"]["tariffResolvedStations"]==43
    assert (root/"snapshot-inputs/MA/sources/evgo-production.json").exists()
    assert (root/"snapshot-inputs/MA/sources/kilowatt-public-station-inventory.json").exists()
    assert (root/"snapshot-inputs/MA/sources/kilowatt-native-tariffs.json").exists()
    if rev>=4:
        assert "TotalEnergies native" in labels
        assert ma["knownSourceCounts"]["TotalEnergies"]=={"stations":18,"connectors":38,"pricedConnectors":38,"liveStatusConnectors":38}

    print(json.dumps({
      "snapshotId":manifest["snapshotId"],
      "datasets":len(contract["datasets"]),
      "fileCount":manifest["fileCount"],
      "bytes":manifest["bytes"],
      "ukCpos":uk["canonicalCpoCount"],
      "deStations":de["stationCount"],
      "maSources":len(ma["sources"])
    }))

if __name__=="__main__":
    main()
