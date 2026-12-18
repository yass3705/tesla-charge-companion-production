#!/usr/bin/env python3
import argparse
import gzip
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from tesla_tariff_priority import build_selected_catalogue
from tesla_mac_source import verify as verify_tesla_mac
from scope_belib_offers import scope_belib_offers
from spain_reve_source import verify_bundle as verify_spain_reve_bundle
from verify_zewatt_offer_source import verify_handoff as verify_zewatt_handoff
from verify_zephyre_offer_source import verify_handoff as verify_zephyre_handoff
from italy_last_good_source import verify_and_copy as copy_italy_last_good
from fx_datalab_source import verify as verify_fx_source
from france_last_good_source import verify_and_copy as copy_france_last_good
from materialize_baseline import verify_materialized as verify_baseline

def sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def copy_file(src,dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src,dst)

def copy_tree(src,dst):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src,dst)

def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def write_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--stable",required=True)
    ap.add_argument("--baseline-datalab")
    ap.add_argument("--datalab",required=True)
    ap.add_argument("--tesla-mac-datalab")
    ap.add_argument("--spain-datalab")
    ap.add_argument("--zephyre-datalab")
    ap.add_argument("--italy-datalab")
    ap.add_argument("--fx-datalab")
    ap.add_argument("--germany-source")
    ap.add_argument("--e55c-datalab")
    ap.add_argument("--france-irve-direct-parity",action="store_true",help="Use Data Lab France IRVE only if identical to a same-generation pinned Stable reference")
    ap.add_argument("--france-last-good-datalab")
    ap.add_argument("--preview-last-good-datalab", help="Separate verified last-good checkout for preview only")
    ap.add_argument("--preview-evgo-collection", type=pathlib.Path)
    ap.add_argument("--collections-root", type=pathlib.Path)
    ap.add_argument("--renew-reve", action="store_true")
    ap.add_argument("--lbb-collection", type=pathlib.Path)
    ap.add_argument("--irve-collection", type=pathlib.Path)
    ap.add_argument("--dotnl-collection", type=pathlib.Path)
    ap.add_argument("--out",required=True)
    ap.add_argument("--config",default="config/snapshots/2026-09-30.json")
    a=ap.parse_args()
    if a.collections_root:
        from refresh_v9_sources import directory
        a.irve_collection = directory(a.collections_root, "FR:irve_national")
        a.dotnl_collection = directory(a.collections_root, "NL:dotnl")
        a.preview_evgo_collection = directory(a.collections_root, "MA:evgo")
        a.lbb_collection = directory(a.collections_root, "FR:labornebleue_direct")


    stable=pathlib.Path(a.stable)
    dl=pathlib.Path(a.datalab)
    out=pathlib.Path(a.out)
    cfg=load_json(pathlib.Path(a.config))
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True)

    production_root=pathlib.Path(__file__).resolve().parents[1]
    baseline_cfg=cfg.get("historicalBaselineDataLab")
    if baseline_cfg:
        if not a.baseline_datalab:
            raise ValueError("Pinned Data Lab historical runtime baseline checkout is required")
        relative=pathlib.PurePosixPath(baseline_cfg["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Pinned historical runtime baseline path is invalid")
        proof=verify_baseline(pathlib.Path(a.baseline_datalab)/relative,stable,
                              baseline_cfg["archiveSha256"],baseline_cfg["manifestSha256"],
                              cfg["sources"]["stable"]["sha"])
        write_json(out/"snapshot-inputs/BASELINE/source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"]["baselineDataLab"]["sha"],
            "path":str(relative), **proof})
        # V9 code comes from Production; the historical Data Lab archive supplies data only.
        copy_tree(stable/"v9-production-runtime/data", out/"runtime/data")
        copy_tree(production_root/"runtime-owned/assets", out/"runtime/assets")
    else:
        copy_tree(stable/"v9-production-runtime", out/"runtime")
    last_good=cfg.get("franceIrveLastGoodDataLab")
    if last_good:
        if a.france_irve_direct_parity or not a.france_last_good_datalab:
            raise ValueError("France last-good source requires its separate Data Lab checkout and excludes current-national parity mode")
        relative=pathlib.PurePosixPath(last_good["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Pinned France last-good path is invalid")
        proof=copy_france_last_good(pathlib.Path(a.france_last_good_datalab)/relative,
                                   stable/"v9-production-runtime/data/v9/france-static",
                                   out/"runtime/data/v9/france-static",
                                   last_good["provenanceSha256"],cfg["sources"]["stable"]["sha"])
        write_json(out/"snapshot-inputs/FR/last-good-source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"]["franceLastGoodDataLab"]["sha"],
            "path":str(relative), **proof})
    if a.france_irve_direct_parity:
        # Source handoff only. Preserve the *entire* existing supplement,
        # direct-offer and price calculation chain below untouched.
        from pathlib import Path
        source=dl/"data/national/france-irve-static-v9"
        stable_fr=stable/"v9-production-runtime/data/v9/france-static"
        if not source.is_dir() or not stable_fr.is_dir():
            raise AssertionError("France IRVE source or Stable parity reference is missing")
        source_manifest=json.loads((source/"manifest.json").read_text())
        stable_manifest=json.loads((stable_fr/"manifest.json").read_text())
        generation_keys=("stationCount","pdcCount","allSha256")
        if any(source_manifest.get(k)!=stable_manifest.get(k) for k in generation_keys):
            raise AssertionError("France source handoff requires the same pinned generation: "
                +str({k:{"stable":stable_manifest.get(k),"dataLab":source_manifest.get(k)} for k in generation_keys}))
        # Build the exact historical runtime layout using the already validated importer.
        imported=out/"snapshot-inputs/FR/handoff-import"
        importer=pathlib.Path(__file__).resolve().parents[1]/"scripts/import_france_irve_from_datalab.py"
        subprocess.run([sys.executable,str(importer),"--datalab",str(dl),"--output",str(imported)],check=True)
        def hashes(root):
            return {str(p.relative_to(root)):sha256(p) for p in root.rglob("*") if p.is_file()}
        old_hashes=hashes(stable_fr)
        new_hashes=hashes(imported)
        if old_hashes!=new_hashes:
            absent=sorted(set(old_hashes)-set(new_hashes))
            extra=sorted(set(new_hashes)-set(old_hashes))
            different=sorted(k for k in set(old_hashes)&set(new_hashes) if old_hashes[k]!=new_hashes[k])
            write_json(out/"snapshot-inputs/FR/france-irve-handoff-parity-blocker.json", {
                "status":"blocked",
                "missingCount":len(absent),"extraCount":len(extra),"differentCount":len(different),
                "missingExamples":absent[:10],"extraExamples":extra[:10],"differentExamples":different[:10],
                "pinnedStableAllSha256":old_hashes.get("all.json.gz"),
                "pinnedDataLabAllSha256":new_hashes.get("all.json.gz"),
            })
            raise AssertionError(f"France source handoff blocked: missing={absent[:8]}, extra={extra[:8]}, bytesDiffer={different[:8]}")
        copy_tree(imported,out/"runtime/data/v9/france-static")
        write_json(out/"snapshot-inputs/FR/france-irve-source-handoff.json",{
            "mode":"Data Lab exact-byte parity verified against pinned Stable relay",
            "fileCount":len(new_hashes),"allSha256":new_hashes.get("all.json.gz"),
            "stationPricingLogicChanged":False,"sourcePromotionAllowed":True})

    # Gradual source migration: Production owns the listed engine modules.
    # The remaining historical runtime stays pinned until coverage parity is proven.
    owned_runtime=production_root/"runtime-owned"
    for relative in ("assets/v9/access-router-engine.js", "assets/v9/offer-engine.js", "assets/v9/data-engine.js", "assets/v9/pricing-engine.js", "assets/v9/runtime-engine.js", "assets/v9/session-engine.js", "assets/v9/charge-model-engine.js", "assets/v9/session-planner-engine.js", "assets/v9/station-score-engine.js", "assets/v9/routing-engine.js", "assets/v9/device-scenario-engine.js", "assets/v9/vehicle-profile-engine.js", "assets/v9/readiness-engine.js", "assets/v9/parity-engine.js", "assets/v9/device-test-engine.js", "assets/v9/device-test-window-engine.js", "assets/v9/parity-scenario-engine.js", "assets/v9/rollout-engine.js", "assets/v9/enrollment-engine.js", "assets/v9/self-enrollment-engine.js", "assets/v9/whitelist-engine.js", "assets/v9/canary-policy-engine.js", "assets/v9/canary-identity.js", "assets/v9/canary-telemetry.js", "assets/v9/browser-loaders.js", "assets/v9/browser-routing.js", "assets/v9/v8-shadow-adapter.js", "assets/v9/adapters/france-crosswalk.js", "assets/v9/adapters/france-irve-status.js", "assets/v9/adapters/legacy-direct-stations.js", "assets/v9/adapters/legacy-direct-tariffs.js", "assets/v9/adapters/morocco-evone-policy.js", "assets/v9/adapters/morocco-kilowatt-tariff.js", "assets/v9/adapters/tesla-json.js", "assets/v9/adapters/direct-offers.js", "assets/v9/adapters/national-compact.js", "assets/v9/adapters/morocco-shell-vivo-diagnostic.js", "assets/v9/adapters/morocco-public.js"):
        src=owned_runtime/relative
        if not src.is_file():
            raise FileNotFoundError(f"Production runtime-owned module missing: {relative}")
        copy_file(src, out/"runtime"/relative)
    es_cfg=next((d for d in cfg.get("datasets",[]) if d.get("id")=="ES"),{})
    if es_cfg.get("primarySource") in ("dataLab","spainDataLab"):
        relative=pathlib.PurePosixPath(es_cfg.get("path") or "")
        if not relative.parts or relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Pinned Data Lab REVE bundle path is invalid")
        source_key=es_cfg["primarySource"]
        if source_key=="spainDataLab" and not a.spain_datalab:
            raise ValueError("Separate pinned Spain Data Lab checkout is required")
        source_root=pathlib.Path(a.spain_datalab) if source_key=="spainDataLab" else dl
        source=source_root/relative
        proof=verify_spain_reve_bundle(source)
        copy_tree(source/"spain-static",out/"runtime/data/v9/spain-static")
        copy_tree(source/"spain-reve-offers",out/"runtime/data/v9/spain-reve-offers")
        write_json(out/"snapshot-inputs/ES/reve-source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"][source_key]["sha"],
            "path":str(relative), **proof})
    if a.renew_reve:
        from reve_partial_runtime import stage as stage_reve
        from stage_v9_collection import utc
        es_root = out/"runtime/data/v9"
        durable = dl/"data/reve_v2/validated_runtime"
        es_proof = out/"snapshot-inputs/ES/reve-renewal.json"
        try:
            if (durable/"spain-static/manifest.json").is_file() and utc(
                    load_json(durable/"spain-static/manifest.json")["generatedAt"]
                ) > utc(load_json(es_root/"spain-static/manifest.json")["generatedAt"]):
                proof = verify_spain_reve_bundle(durable)
                for name in ("spain-static", "spain-reve-offers"):
                    copy_tree(durable/name, es_root/name)
                write_json(out/"snapshot-inputs/ES/reve-source.json",
                           {"owner":"dataLab", "dataLabSha":cfg["sources"]["dataLab"]["sha"], **proof})
        except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
            print("REVE national reference preserved:", type(error).__name__)
        offers = es_root/"spain-reve-offers"
        with tempfile.TemporaryDirectory() as work:
            fresh = pathlib.Path(work)/"offers"
            try:
                renewed = stage_reve(offers, fresh)
            except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
                write_json(es_proof, {"state":"preserved_last_good", "reason":type(error).__name__,
                                     "sourceRetrievedAt":load_json(offers/"manifest.json")["generatedAt"]})
            else:
                for file in fresh.iterdir():
                    if file.name != "source-receipt.json":
                        copy_file(file, offers/file.name)
                write_json(es_proof, renewed)
    zewatt_cfg=cfg.get("franceZeWattDataLabOffers")
    if zewatt_cfg:
        source=dl/zewatt_cfg["path"]
        historical=stable/"v9-production-runtime/data/v9/france-zewatt-offers.json"
        proof=verify_zewatt_handoff(source,zewatt_cfg["sourceSha256"],historical)
        copy_file(source,out/"runtime/data/v9/france-zewatt-offers.json")
        write_json(out/"snapshot-inputs/FR/zewatt-offer-source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"]["dataLab"]["sha"],
            "path":zewatt_cfg["path"], **proof})
    zephyre_cfg=cfg.get("franceZephyreDataLabOffers")
    if zephyre_cfg:
        if not a.zephyre_datalab:
            raise ValueError("Separate pinned Zephyre Data Lab checkout is required")
        relative=pathlib.PurePosixPath(zephyre_cfg["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Pinned Zephyre offer path is invalid")
        source=pathlib.Path(a.zephyre_datalab)/relative
        historical=stable/"v9-production-runtime/data/v9/france-zephyre-offers.json"
        proof=verify_zephyre_handoff(source,zephyre_cfg["sourceSha256"],historical)
        copy_file(source,out/"runtime/data/v9/france-zephyre-offers.json")
        write_json(out/"snapshot-inputs/FR/zephyre-offer-source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"]["zephyreDataLab"]["sha"],
            "path":str(relative), **proof})
    it_cfg=next((d for d in cfg.get("datasets",[]) if d.get("id")=="IT"),{})
    if it_cfg.get("primarySource")=="italyDataLab":
        if not a.italy_datalab:
            raise ValueError("Separate pinned Italy Data Lab checkout is required")
        relative=pathlib.PurePosixPath(it_cfg["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Pinned Italy bundle path is invalid")
        proof=copy_italy_last_good(pathlib.Path(a.italy_datalab)/relative,
                                   stable/"v9-production-runtime/data/v9",
                                   out/"runtime/data/v9",it_cfg["bundleSha256"])
        write_json(out/"snapshot-inputs/IT/last-good-source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"]["italyDataLab"]["sha"],
            "path":str(relative), **proof})
    belib_supplement=cfg.get("franceBelibExactSupplement")
    if belib_supplement:
        from supplement_france_irve_exact import supplement
        source=dl/"data/national/france-irve-static-v9/all.json.gz"
        dynamic=dl/"data/national/france-irve-dynamic-status-v9.json.gz"
        catalogue=dl/"data/national/belib_stations_paris.json"
        proof=supplement(out/"runtime/data/v9/france-static",source,dynamic,catalogue,
                         belib_supplement["stationIds"],belib_supplement["staticSha256"],
                         belib_supplement["dynamicSourceSha256"])
        write_json(out/"snapshot-inputs/FR/belib-exact-supplement.json",proof)
    bump_supplement=cfg.get("franceBumpActiveSupplement")
    if bump_supplement:
        from supplement_france_bump_active import supplement as supplement_bump
        evidence=pathlib.Path(__file__).resolve().parents[1]/bump_supplement["evidencePath"]
        if sha256(evidence)!=bump_supplement["evidenceSha256"]:
            raise AssertionError("Pinned BUMP active supplement evidence hash mismatch")
        proof=supplement_bump(out/"runtime/data/v9/france-static",
                              dl/"data/national/france-irve-static-v9/all.json.gz",
                              dl/"data/national/france-irve-dynamic-status-v9.json.gz",
                              evidence,bump_supplement["staticSha256"],
                              bump_supplement["dynamicSha256"])
        if proof["stationCount"]!=bump_supplement["expectedStationCount"] or proof["evseCount"]!=bump_supplement["expectedEvseCount"]:
            raise AssertionError("Pinned BUMP active supplement count drift")
        write_json(out/"snapshot-inputs/FR/bump-active-supplement.json",proof)
    belib_offers=out/"runtime/data/v9/france-belib-offers.json"
    if belib_offers.exists():
        belib_catalogue=dl/"data/national/belib_stations_paris.json"
        if not belib_catalogue.exists():
            raise SystemExit(f"Pinned Belib EVSE catalogue missing: {belib_catalogue}")
        if not scope_belib_offers(belib_offers,belib_catalogue):
            raise SystemExit("Pinned Belib EVSE catalogue produced no exact offers")
    # Production owns the integration layer. Start from the pinned stable
    # engine, then overlay production-only adapters/loaders and rewrite the
    # source registry so snapshot inputs are actually consumable at runtime.
    production_root=pathlib.Path(__file__).resolve().parents[1]
    overrides=production_root/"runtime-overrides"
    if overrides.exists():
        for src in overrides.rglob("*"):
            if src.is_file():
                copy_file(src,out/"runtime"/src.relative_to(overrides))
    bump_override=cfg.get("franceBumpExactOverride")
    if bump_override:
        from build_bump_exact_override import validate as validate_bump_override
        artifact=production_root/bump_override["path"]
        if sha256(artifact)!=bump_override["artifactSha256"]:
            raise AssertionError("Pinned BUMP override artifact hash mismatch")
        payload=load_json(artifact)
        evidence=payload.get("sourceEvidence") or {}
        if evidence.get("sourceDataLabCommit")!=bump_override["sourceDataLabCommit"] or evidence.get("sourceArtifactSha256")!=bump_override["sourceArtifactSha256"]:
            raise AssertionError("Pinned BUMP source provenance mismatch")
        proof=validate_bump_override(payload,out/"runtime/data/v9/france-static/all.json.gz",
                                     stable/"v9-production-runtime/data/v9/france-bump-offers.json")
        expected={"sourcePricedEvse":"expectedSourcePricedEvse", "attachedEvse":"expectedAttachedEvse",
                  "unjoinedCurrentSourceEvse":"expectedUnjoinedEvse", "retainedOldEvse":"expectedRetainedOldEvse",
                  "removedOldEvse":"expectedRemovedOldEvse", "newAttachedEvse":"expectedNewAttachedEvse"}
        for observed_key,config_key in expected.items():
            if proof[observed_key]!=bump_override[config_key]:
                raise AssertionError(f"Pinned BUMP override count drift: {observed_key}")
        copy_file(artifact,out/"runtime/data/v9/france-bump-offers.json")
        write_json(out/"snapshot-inputs/FR/bump-exact-current-audit.json",{
            **proof,"sourceDataLabCommit":evidence["sourceDataLabCommit"],
            "sourceArtifactSha256":evidence["sourceArtifactSha256"],
            "overrideArtifactSha256":bump_override["artifactSha256"]})
    # Apply the scoped OCPI 2.2.1 first-match/segmentation fix to the
    # immutable compiled pricing runtime; other tariffs retain their rules.
    subprocess.run([
        sys.executable,
        str(production_root/"scripts/patch_ocpi_pcpr_pricing.py"),
        str(out/"runtime/assets/v9/pricing-engine.js")
    ],check=True)
    e55c_cfg=cfg.get("franceE55cExactCandidate")
    if e55c_cfg:
        e55c_src=pathlib.Path(a.e55c_datalab or a.datalab)/"data/national/electric55_stations_france.json"
        if not e55c_src.is_file(): raise SystemExit("Pinned E55C Data Lab source missing")
        if e55c_cfg.get("sourceSha256") and sha256(e55c_src)!=e55c_cfg["sourceSha256"]: raise AssertionError("Pinned E55C source hash mismatch")
        evidence=load_json(e55c_src)
        st=evidence.get("stats") or {}
        if (st.get("stationCount"),st.get("chargePointCount"),st.get("chargePointCountWithMachineReadablePricing"))!=(649,1977,1923):
            raise AssertionError("E55C national census drift")
        if evidence.get("source",{}).get("directTariff",{}).get("nationalOwnEmspOnlyVerified") is not True:
            raise AssertionError("E55C national sole source is not verified")
        copy_file(e55c_src,out/"snapshot-inputs/FR/direct/e55c-exact-france.json")
    if e55c_cfg:
        subprocess.run([
            sys.executable,
            str(production_root/"scripts/patch_e55c_pricing.py"),
            str(out/"runtime/assets/v9/pricing-engine.js"),
        ],check=True)
    registry=out/"runtime/data/v9/source-registry.json"
    subprocess.run([sys.executable,str(production_root/"scripts/build_runtime_registry.py"),str(registry)],check=True)

    # Build a self-contained deployable shell in the production snapshot.
    # Root enters V9 directly; the pinned V7.3 control remains available only
    # as an explicit local fallback under /control/.
    copy_tree(stable/"assets", out/"assets")
    copy_tree(stable/"data", out/"data")
    fx_cfg=cfg.get("fxDataLabRates")
    if fx_cfg:
        if not a.fx_datalab:
            raise ValueError("Separate pinned FX Data Lab checkout is required")
        relative=pathlib.PurePosixPath(fx_cfg["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Pinned FX path is invalid")
        source=pathlib.Path(a.fx_datalab)/relative
        proof=verify_fx_source(source,fx_cfg["sourceSha256"])
        copy_file(source,out/"data/exchange_rates.json")
        write_json(out/"snapshot-inputs/FX/source.json",{
            "owner":"dataLab", "dataLabSha":cfg["sources"]["fxDataLab"]["sha"],
            "path":str(relative), **proof})
    # Production owns the V9 shell (index, bridge and configuration); Stable is no longer its source.
    copy_tree(production_root/"v9-production-shell", out/"v9-production-shell")
    # Production-owned shell override: keep stable as fallback baseline while
    # allowing V9 UI behavior to evolve without mutating the stable repository.
    shell_override=production_root/"v9-production-shell"
    if (shell_override/"bridge.js").exists():
        copy_file(shell_override/"bridge.js",out/"v9-production-shell/bridge.js")

    tesla_cfg=next((d for d in cfg.get("datasets",[]) if d.get("id")=="TESLA"),{})
    if tesla_cfg.get("primarySource")=="teslaMacDataLab":
        if not a.tesla_mac_datalab:
            raise ValueError("Pinned Tesla Mac Data Lab checkout is required")
        source_sha=cfg["sources"]["teslaMacDataLab"]["sha"]
        proof, mac_source=verify_tesla_mac(a.tesla_mac_datalab, source_sha)
        if tesla_cfg.get("path")!="data/tesla/mac/catalogue.json":
            raise ValueError("Tesla Mac source path does not match validated handoff")
        if tesla_cfg.get("catalogueSha256") and proof["catalogueSha256"]!=tesla_cfg["catalogueSha256"]:
            raise ValueError("Tesla Mac catalogue differs from immutable snapshot expectation")
        if tesla_cfg.get("tariffPolicy")=="mac-country-10-days":
            suc_source=dl/tesla_cfg["sucPath"]
            suc_meta=dl/tesla_cfg["sucMetadata"]
            if not suc_source.exists() or not suc_meta.exists():
                raise ValueError("Pinned Tesla SuC comparison source missing")
            updates=out/"snapshot-inputs/TESLA/mac-country-updates.json"
            write_json(updates,{"schemaVersion":1,"timeZone":"Europe/Paris",
                                "countries":{code:{"updatedOn":date} for code,date in proof["countryDates"].items()}})
            build_selected_catalogue(mac_source,suc_source,updates,cfg["teslaTariffAsOfDate"],
                                     out/"runtime/data/tesla_stations.json",
                                     out/"snapshot-inputs/TESLA/tariff-selection.json")
            copy_file(out/"runtime/data/tesla_stations.json",out/"data/tesla_stations.json")
            copy_file(suc_meta,out/"snapshot-inputs/TESLA/suc-tracker-metadata.json")
        else:
            copy_file(mac_source,out/"runtime/data/tesla_stations.json")
            copy_file(mac_source,out/"data/tesla_stations.json")
        copy_file(mac_source,out/"snapshot-inputs/TESLA/mac-stations.json")
        write_json(out/"snapshot-inputs/TESLA/mac-source.json",proof)
    elif tesla_cfg.get("primarySource")=="dataLab":
        tesla_path=tesla_cfg.get("path")
        if not tesla_path:
            raise SystemExit("Data Lab Tesla source selected without a path")
        tesla_src=dl/tesla_path
        if not tesla_src.exists():
            raise SystemExit(f"Pinned Data Lab Tesla source missing: {tesla_path}")
        copy_file(tesla_src,out/"runtime/data/tesla_stations.json")
        copy_file(tesla_src,out/"data/tesla_stations.json")
        metadata_path=tesla_cfg.get("metadata")
        if metadata_path:
            metadata_src=dl/metadata_path
            if not metadata_src.exists():
                raise SystemExit(f"Pinned Data Lab Tesla metadata missing: {metadata_path}")
            copy_file(metadata_src,out/"snapshot-inputs/TESLA/suc-tracker-metadata.json")
    elif tesla_cfg.get("primarySource")=="stable" and tesla_cfg.get("path")=="data/tesla_stations.json":
        mac_source=stable/"data/tesla_stations.json"
        if not mac_source.exists():
            raise SystemExit("Pinned Stable Mac Tesla catalogue missing")
        if tesla_cfg.get("tariffPolicy")=="mac-country-10-days":
            suc_source=dl/tesla_cfg["sucPath"]
            suc_meta=dl/tesla_cfg["sucMetadata"]
            updates=production_root/"data/tesla_mac_country_updates.json"
            if not suc_source.exists() or not suc_meta.exists() or not updates.exists():
                raise SystemExit("Pinned Tesla tariff policy input missing")
            report=out/"snapshot-inputs/TESLA/tariff-selection.json"
            build_selected_catalogue(mac_source,suc_source,updates,cfg["teslaTariffAsOfDate"],
                                     out/"runtime/data/tesla_stations.json",report)
            copy_file(out/"runtime/data/tesla_stations.json",out/"data/tesla_stations.json")
            copy_file(mac_source,out/"snapshot-inputs/TESLA/mac-stations.json")
            copy_file(suc_meta,out/"snapshot-inputs/TESLA/suc-tracker-metadata.json")
            copy_file(updates,out/"snapshot-inputs/TESLA/mac-country-updates.json")
        else:
            copy_file(mac_source,out/"runtime/data/tesla_stations.json")
            if (out/"data/tesla_stations.json").read_bytes()!=mac_source.read_bytes():
                raise AssertionError("Control and V9 Tesla catalogues differ")
        comparison=production_root/"docs/tesla-mac-suc-comparison-2026-10-07.json"
        if comparison.exists(): copy_file(comparison,out/"snapshot-inputs/TESLA/mac-suc-comparison.json")
    # Netherlands: optionally replace the legacy Stable baseline with the
    # immutable national runtime built in Data Lab. The source directory already
    # contains manifest, all.json.gz and tiles; keep its layout under the stable
    # runtime path consumed by the V9 loader.
    nl_cfg=next((d for d in cfg.get("datasets",[]) if d.get("id")=="NL"),{})
    if nl_cfg.get("primarySource")=="dataLab":
        nl_path=nl_cfg.get("path")
        if not nl_path:
            raise SystemExit("Data Lab NL source selected without a path")
        nl_src=dl/nl_path
        if not nl_src.exists():
            raise SystemExit(f"Pinned Data Lab NL source missing: {nl_path}")
        # DOT-NL is loaded from snapshot-inputs by the dedicated adapter; avoid duplicate inventory.

    for name in ("manifest.webmanifest","app-version.json","service-worker.js"):
        # Migration phase 1: Production owns its pinned PWA deployment files.
        src=production_root/"deployment"/name
        if not src.exists():
            raise FileNotFoundError(f"Production-owned PWA file missing: deployment/{name}")
        if src.exists():
            copy_file(src,out/name)

    control_dir=out/"control"
    control_dir.mkdir(parents=True,exist_ok=True)
    control_html=(stable/"index.html").read_text(encoding="utf-8")
    if "<base " not in control_html:
        control_html=control_html.replace("<head>","<head>\n<base href=\"../\">",1)
    (control_dir/"index.html").write_text(control_html,encoding="utf-8")

    # The fallback control must stay fallback-only inside the production bundle.
    # Disable its legacy canary bootstrap to avoid redirect loops back to V9.
    update_path=out/"assets/update.js"
    update_text=update_path.read_text(encoding="utf-8")
    update_text=update_text.replace("  loadProductionCanaryBootstrap();","  // Production bundle fallback: legacy canary bootstrap intentionally disabled.")
    update_text=update_text.replace("  window.addEventListener('pageshow',()=>setTimeout(checkForUpdate,150));","  // Immutable production snapshot: automatic stable-PWA update reload disabled.")
    update_text=update_text.replace("  document.addEventListener('visibilitychange',()=>{\n    if(document.visibilityState==='visible')setTimeout(checkForUpdate,150);\n  });","  // Immutable production snapshot: visibility-triggered update reload disabled.")
    update_text=update_text.replace("  window.addEventListener('online',checkForUpdate);","  // Immutable production snapshot: online-triggered update reload disabled.")
    update_text=update_text.replace("  setInterval(checkForUpdate,5*60*1000);","  // Immutable production snapshot: periodic update reload disabled.")
    update_path.write_text(update_text,encoding="utf-8")

    shell_path=out/"v9-production-shell/index.html"
    shell_text=shell_path.read_text(encoding="utf-8")
    # The stable shell embeds a candidate-SHA guard. Keep it aligned with the
    # exact stable commit selected by the immutable snapshot config.
    stable_sha=cfg["sources"]["stable"]["sha"]
    old_guard="8d2c20b7c76004389edd8f4a3b80d6b314900ba0"
    if shell_text.count(old_guard)!=1:
        raise AssertionError(f"stable shell candidate guard count={shell_text.count(old_guard)}; expected exactly one")
    shell_text=shell_text.replace(old_guard,stable_sha,1)
    if old_guard in shell_text or stable_sha not in shell_text:
        raise AssertionError("stable shell candidate guard rewrite was not applied")
    fallback_old="const CONTROL_FALLBACK='../';"
    if fallback_old not in shell_text:
        raise AssertionError("stable shell fallback marker missing")
    shell_text=shell_text.replace(fallback_old,"const CONTROL_FALLBACK='../control/index.html';",1)
    dependency_anchor="'assets/v9/adapters/morocco-public.js','assets/v9/adapters/morocco-kilowatt-tariff.js','assets/v9/browser-loaders.js'"
    if dependency_anchor not in shell_text:
        raise AssertionError("stable shell runtime dependency anchor missing")
    # Newer Stable pins already load the UK PCPR adapter before this anchor.
    # Add it only for older pins so the browser dependency graph stays unique.
    uk_pcpr_dependency=("" if "'assets/v9/adapters/uk-pcpr.js'" in shell_text else
                        "'assets/v9/adapters/uk-pcpr.js',")
    shell_text=shell_text.replace(
        dependency_anchor,
        "'assets/v9/adapters/morocco-public.js','assets/v9/adapters/morocco-kilowatt-tariff.js',"
        "'assets/v9/map-price-engine.js',"
        "'assets/v9/adapters/germany-national.js','assets/v9/adapters/netherlands-dotnl.js','assets/v9/adapters/belgium-nap.js','assets/v9/adapters/energyvision-belgium.js','assets/v9/adapters/uk-open-feeds.js',"+uk_pcpr_dependency+"'assets/v9/adapters/switzerland-avia.js','assets/v9/adapters/italy-ionity-exact.js','assets/v9/adapters/france-ionity-exact.js','assets/v9/adapters/e55c-exact.js','assets/v9/adapters/atlante-italy-exact.js','assets/v9/browser-loaders.js',"
        "'assets/v9/production-loader-extension.js','assets/v9/production-bootstrap.js'"
    )
    for required in ("v9-production-shell/bridge.js","assets/v9/production-bootstrap.js","assets/v9/production-loader-extension.js"):
        if required not in shell_text and required!="v9-production-shell/bridge.js":
            raise AssertionError(f"stable shell runtime dependency rewrite missing: {required}")
    shell_path.write_text(shell_text,encoding="utf-8")

    shell_cfg=load_json(production_root/"v9-production-shell/shell-config.json")
    shell_cfg.update({
      "mode":"candidate",
      "controlIndex":"../control/index.html",
      "runtimeBase":"runtime",
      "snapshotId":cfg["snapshotId"],
      "observedCandidateSha":cfg["sources"]["stable"]["sha"],
      "engineScopeCountries":["FR","NL","IT","ES","CH","DE","GB","MA","BE"],
      "fallback":"control/index.html",
      "notes":"Production-owned V9 shell. Root enters V9 directly; pinned V7.3 control is local fallback only."
    })
    if not any(d.get("id")=="BE" for d in cfg.get("datasets",[])):
        shell_cfg["engineScopeCountries"].remove("BE")
    write_json(out/"v9-production-shell/shell-config.json",shell_cfg)

    root_index="""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Tesla Charge Companion V9</title>
<script>
(function(){
  var target='v9-production-shell/'+(location.search||'')+(location.hash||'');
  location.replace(target);
})();
</script>
</head>
<body><a href="v9-production-shell/">Ouvrir Tesla Charge Companion V9</a></body>
</html>
"""
    (out/"index.html").write_text(root_index,encoding="utf-8")
    overlays=out/"snapshot-inputs"

    # CH and FR authoritative canonical snapshots newer than legacy runtime.
    pairs=[
      (dl/"data/national/switzerland_public_charging_v9.json", overlays/"CH/switzerland_public_charging_v9.json"),
      (dl/"data/national/france_public_charging_canonical.json", overlays/"FR/france_public_charging_canonical.json"),
    ]
    for src,dst in pairs:
        if src.exists(): copy_file(src,dst)

    import refresh_swiss_national as swiss
    from refresh_v9_sources import collection_root
    data_root = out/"runtime/data/v9"
    swiss_incumbent_path = data_root/"switzerland-static/manifest.json"
    swiss_incumbent_manifest = load_json(swiss_incumbent_path) if swiss_incumbent_path.is_file() else {}
    swiss_incumbent_proof = {"state":"preserved_last_good",
                            "bundleGeneratedAt":swiss_incumbent_manifest.get("generatedAt"),
                            "sourceRetrievedAt":swiss_incumbent_manifest.get("sourceRetrievedAt")}
    swiss_proofs = {}
    swiss_staged = collection_root(a.collections_root, swiss.SOURCE)
    if swiss_staged:
        with tempfile.TemporaryDirectory() as work:
            prepared = pathlib.Path(work)
            try:
                inventory, rates = swiss.compile_inventory(swiss_staged, data_root/"switzerland-static",
                                                          data_root/"switzerland-offers.json", prepared)
            except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
                swiss_proofs["switzerland-national"] = {**swiss_incumbent_proof, "reason":type(error).__name__}
            else:
                shutil.rmtree(data_root/"switzerland-static")
                shutil.move(prepared/"switzerland-static", data_root/"switzerland-static")
                for file in ("switzerland-offers.json", "switzerland-tariff-review.json.gz"):
                    copy_file(prepared/file, data_root/file)
                write_json(overlays/"CH/national-renewal.json", inventory)
                swiss_proofs={"switzerland-national":inventory,"switzerland-verified-offers":rates}
    elif a.collections_root and swiss_incumbent_manifest:
        swiss_proofs["switzerland-national"] = {**swiss_incumbent_proof, "reason":"no_admissible_staged_archive"}

    # Persist country progress ledgers beside their data so every snapshot is
    # self-describing and auditable.
    ledger_pairs=[
      (dl/"docs/france-cpo-progress-2026-09.json", overlays/"FR/cpo-ledger.json"),
      (dl/"docs/italy-cpo-progress-2026-09.json", overlays/"IT/cpo-ledger.json"),
      (dl/"docs/germany-cpo-progress-2026-09.json", overlays/"DE/cpo-progress.json"),
      (dl/"docs/morocco-cpo-progress-2026-09.json", overlays/"MA/cpo-ledger.json"),
      (dl/"docs/v9-country-progress-2026-09-30.json", overlays/"v9-country-progress.json"),
    ]
    for src,dst in ledger_pairs:
        if src.exists(): copy_file(src,dst)

    national=dl/"data/national"

    # Netherlands DOT-NL compiled national runtime. Keep it as a normal
    # country dataset; Tesla rows are excluded by the registry rule.
    nl_src=dl/"data/national/netherlands_dotnl/runtime"
    if nl_cfg.get("primarySource")=="dataLab":
        if not nl_src.exists():
            raise SystemExit("Current DOT-NL national base missing")
        if a.dotnl_collection and a.dotnl_collection.exists():
            from stage_v9_collection import utc
            selected = a.dotnl_collection
            receipt = load_json(selected/"source-receipt.json")
            staged = load_json(selected/"runtime/manifest.json")
            if (receipt["state"] != "ready_for_preview_regression"
                    or receipt["source"] != "NL:dotnl"
                    or receipt["sourceRetrievedAt"] != staged["generatedAt"]
                    or any(receipt[key] != staged[key] for key in
                           ("allSha256", "stationCount", "configurationCount", "pricedConfigurationCount", "tileCount"))
                    or sha256(selected/"runtime/all.json.gz") != staged["allSha256"]
                    or receipt["boundary"] != staged["countryFilter"]):
                raise ValueError("Invalid reviewed DOT-NL runtime receipt")
            if utc(staged["generatedAt"]) >= utc(load_json(nl_src/"manifest.json")["generatedAt"]):
                nl_src = selected/"runtime"
                copy_file(selected/"source-receipt.json", overlays/"NL/source-receipt.json")
                copy_file(selected/"country-review.json", overlays/"NL/country-review.json")
        copy_tree(nl_src,overlays/"NL/runtime")
        nl_manifest=load_json(overlays/"NL/runtime/manifest.json")
        write_json(overlays/"NL/manifest.json",{
          "schemaVersion":1,
          "country":"NL",
          "coverage":"partial-fail-closed",
          "primaryFile":"runtime/all.json.gz",
          "stationCount":nl_manifest.get("stationCount"),
          "configurationCount":nl_manifest.get("configurationCount"),
          "pricedConfigurationCount":nl_manifest.get("pricedConfigurationCount"),
          "tileCount":nl_manifest.get("tileCount"),
          "policy":"DOT-NL compiled runtime; unsupported and non-direct tariff configurations remain fail-closed.",
          "sourceManifest":"runtime/manifest.json"
        })

    # Belgium Eco-Movement NAP selected-CPO pages. The source manifest keeps
    # the complete first-pass inventory and the runtime adapter normalizes each
    # page on demand; unresolved operator tariffs stay fail-closed.
    from refresh_v9_sources import collection_root
    from qualify_v9_belgium_collection import ENERGYVISION, ENERGYVISION_DATA, NAP, NAP_MANIFEST, nap_evse_ids
    belgium_receipts = {}
    be_staged=collection_root(a.collections_root, NAP)
    be_root=be_staged or dl
    be_manifest_src=be_root/NAP_MANIFEST
    be=overlays/"BE"
    if any(d.get("id")=="BE" for d in cfg.get("datasets",[])):
        if not be_manifest_src.exists():
            raise SystemExit("Current Belgium NAP baseline missing")
        copy_file(be_manifest_src,be/"manifest.json")
        for page in sorted((be_root/"data/belgium/pages").glob("nap-belgium-*.json.gz")):
            copy_file(page,be/"pages"/page.name)
        if be_staged:
            belgium_receipts["belgium-nap-national"] = {"state":"accepted", **load_json(be_staged/"source-receipt.json")}
        be_progress=dl/"docs/belgium-cpo-progress-2026-09.json"
        be_gap=dl/"reports/belgium/belgium-final-gap-reconciliation-2026-09-28.json"
        if be_progress.exists(): copy_file(be_progress,be/"cpo-ledger.json")
        if be_gap.exists(): copy_file(be_gap,be/"gap-reconciliation.json")
        be_meta=load_json(be_progress) if be_progress.exists() else {}
        write_json(be/"runtime-manifest.json",{
          "schemaVersion":1,
          "country":"BE",
          "coverage":"partial-selected-cpo",
          "primaryFile":"manifest.json",
          "locations":(be_meta.get("firstPass") or {}).get("locations"),
          "evses":(be_meta.get("firstPass") or {}).get("evses"),
          "operatorsSeen":(be_meta.get("firstPass") or {}).get("operatorsSeen"),
          "cpoStatusCounts":be_meta.get("counts"),
          "policy":"Eco-Movement selected-CPO NAP baseline with exact tariff records; missing operators and unresolved prices remain fail-closed."
        })

    # Optional source-native public EnergyVision CPO supplement (not present in
    # the selected Eco-Movement Belgium NAP inventory). Only an explicit
    # immutable candidate may activate it. The adapter applies complete
    # single-component direct rules; complex DATEX station rates stay unpriced.
    energyvision_cfg=cfg.get("belgiumEnergyvisionOfficial")
    energyvision_staged=collection_root(a.collections_root, ENERGYVISION)
    if energyvision_staged and be_manifest_src.is_file():
        energyvision_path=energyvision_staged/ENERGYVISION_DATA
        with gzip.open(energyvision_path,"rt",encoding="utf-8") as handle:
            energyvision_latest=json.load(handle)
        normalize_evse=lambda value: re.sub(r"[^A-Z0-9]", "", str(value).upper())
        national_evse={normalize_evse(value) for value in nap_evse_ids(be_root)}
        evse_ids={normalize_evse(point["externalEvseId"]) for site in energyvision_latest["sites"]
                  for station in site["stations"] for point in station["pdc"]}
        if "" in evse_ids or evse_ids & national_evse:
            belgium_receipts["energyvision-be-official"]={"state":"unavailable", "reason":"national_evse_overlap"}
            energyvision_staged=None
        else:
            copy_file(energyvision_path,be/"energyvision-official.json.gz")
            belgium_receipts["energyvision-be-official"]={"state":"accepted", **load_json(energyvision_staged/"source-receipt.json")}
    if energyvision_cfg and not energyvision_staged:
        if not any(d.get("id")=="BE" for d in cfg.get("datasets",[])):
            raise AssertionError("EnergyVision cannot be enabled without BE NAP baseline")
        source_path=dl/energyvision_cfg.get("sourcePath","")
        if not source_path.is_file():
            raise AssertionError("Missing immutable EnergyVision official source")
        if source_path.suffix!=".gz":
            raise AssertionError("EnergyVision CPO source must be an immutable gzip")
        with gzip.open(source_path,"rt",encoding="utf-8") as handle:
            energyvision= json.load(handle)
        ec=energyvision.get("counts",{})
        if (energyvision.get("provider")!="EnergyVision" or energyvision.get("country")!="BE"
            or energyvision.get("v9PublicationReady") is not False
            or energyvision.get("v9PricedPDC")!=0
            or energyvision.get("sourceSha256")!=energyvision_cfg.get("sourceStaticSha256")
            or ec.get("sourcePDC")!=3795 or ec.get("distinctExternalEvseIds")!=3795
            or ec.get("unassignedStationRates")!=1228
            or energyvision.get("napCrosswalk",{}).get("unmatchedIds")!=3795):
            raise AssertionError("Unverified EnergyVision official source counters or provenance")
        for site in energyvision.get("sites",[]):
            if site.get("sourceSiteEnergyRateCount")!=0:
                raise AssertionError("Unexpected site-level EnergyVision rate override")
            for station in site.get("stations",[]):
                if station.get("sourceStationEnergyRateCount")!=len(station.get("sourceStationRatesUnassignedToPdc",[])):
                    raise AssertionError("Station-level EnergyVision rate mismatch")
                if any(p.get("sourcePointEnergyRateCount")!=0 for p in station.get("pdc",[])):
                    raise AssertionError("PDC-specific EnergyVision rate override")
        copy_file(source_path,be/"energyvision-official.json.gz")

    # Activate the up-to-date national baselines and suppress historic NL inventory.
    if nl_cfg.get("primarySource")=="dataLab" or any(d.get("id")=="BE" for d in cfg.get("datasets",[])):
        current_registry=load_json(registry)
        for source in current_registry.get("sources",[]):
            if source.get("id")=="netherlands-dotnl-national" and nl_cfg.get("primarySource")=="dataLab":
                source["active"]=True
                source["optional"]=False
            elif source.get("id")=="belgium-nap-national" and any(d.get("id")=="BE" for d in cfg.get("datasets",[])):
                source["active"]=True
                source["optional"]=False
            elif source.get("id") in ("netherlands-dotnl","netherlands-direct-offers") and nl_cfg.get("primarySource")=="dataLab":
                source["active"]=False
        local=current_registry.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        for identifier in ("netherlands-dotnl-national","belgium-nap-national"):
            if next((a for a in current_registry.get("sources",[]) if a.get("id")==identifier and a.get("active")),None) and identifier not in local:
                local.append(identifier)
        if energyvision_cfg or energyvision_staged:
            energyvision_id="energyvision-be-official"
            if any(e.get("id")==energyvision_id for e in current_registry.get("sources",[])):
                raise AssertionError("EnergyVision source id already present")
            current_registry.setdefault("sources",[]).append({
              "id":energyvision_id,
              "label":"EnergyVision Belgium official direct CPO",
              "adapter":"energyvision-be-v1",
              "path":"../snapshot-inputs/BE/energyvision-official.json.gz",
              "countries":["BE"],
              "capabilities":["inventory","connectors","status","tariff"],
              "priority":{"identity":90,"connectors":90,"status":80,"tariff":125},
              "refresh":"verified Data Lab archive" if energyvision_staged else "immutable Data Lab exact pin",
              "active":True,"optional":False
            })
            if energyvision_id not in local:local.append(energyvision_id)
        write_json(registry,current_registry)

    # UK: do NOT use inventory/united_kingdom.json (Tesla inventory).
    # The non-Tesla baseline is the validated open-feed aggregate plus exact
    # operator datasets already proven in the canonical CPO ledger.
    # Immutable historical builds must keep their original UK activation scope.
    # In particular, the pinned NL development snapshot and pre-12 October
    # snapshots precede the reconciled Connected Kerb guest data and the
    # Stable Allego registry entry.
    uk_recent_candidate=(str(cfg.get("snapshotId", ""))[:10]>="2026-10-12"
                         and cfg.get("snapshotId")!="2026-10-12-nl-dotnl-validated"
                         and cfg.get("ukDirectBatch", True) is not False)
    from refresh_v9_sources import final_format_root
    from qualify_v9_ocpi_collection import FORMATS, inputs
    uk=overlays/"UK"
    uk_final_sources = {}
    for source in FORMATS:
        selected = final_format_root(a.collections_root, source, dl)
        if selected != dl:
            data_file, audit_file = inputs(source)
            uk_final_sources[source] = (selected, data_file, audit_file)
    import refresh_uk_open_feeds as open_feeds
    open_feeds_staged = collection_root(a.collections_root, open_feeds.SOURCE)
    copy_file((open_feeds_staged or dl)/open_feeds.DATA, uk/"all.json.gz")
    open_feeds_proof = load_json(open_feeds_staged/"source-receipt.json") if open_feeds_staged else None
    if open_feeds_staged:
        copy_file(open_feeds_staged/open_feeds.AUDIT, uk/"reports"/"validated-open-feeds-latest.json")
    for p in national.glob("uk_*"):
        if p.is_file() and p.name not in {"uk_validated_open_feeds.json.gz","uk_gridserve_pcpr_locations.json.gz","uk_gridserve_pcpr_tariffs.json.gz","uk_source_ev_pcpr.json.gz"}:
            copy_file(p,uk/"sources"/p.name)
    for selected, data_file, audit_file in uk_final_sources.values():
        copy_file(selected/data_file, uk/"sources"/pathlib.Path(data_file).name)
        copy_file(selected/audit_file, uk/"reports"/pathlib.Path(audit_file).name)
    for name in ("fastned_direct_stations_uk.json.gz","ionity_direct_stations_uk.json.gz"):
        p=national/name
        if p.exists(): copy_file(p,uk/"sources"/name)
    preview_last_good = preview_last_good_sha = None
    if a.preview_last_good_datalab:
        preview_last_good = pathlib.Path(a.preview_last_good_datalab)
        policy = load_json(production_root/"config/uk-direct-last-good.json")
        preview_last_good_sha = subprocess.check_output(
            ["git", "-C", str(preview_last_good), "rev-parse", "HEAD"], text=True).strip()
        if preview_last_good_sha != policy["dataLabSha"]:
            raise ValueError("Preview last-good checkout pin mismatch")
    if uk_recent_candidate:
        from compile_uk_direct_batch import main as compile_uk_direct_batch
        if preview_last_good is not None:
            compile_uk_direct_batch(uk, fallback=preview_last_good/"data/national", hashes=policy["files"])
        else:
            compile_uk_direct_batch(uk)
    allego_data=uk/"sources/uk_allego_uk_pcpr_v9.json.gz"
    allego_root=uk_final_sources.get("GB:allego_uk_pcpr",(dl,))[0]
    allego_report=allego_root/"reports/uk/allego_uk-pcpr-validation-latest.json"
    if uk_recent_candidate and allego_data.exists() and allego_report.exists():
        with gzip.open(allego_data,"rt",encoding="utf-8") as f: allego_payload=json.load(f)
        allego_audit=load_json(allego_report)
        if (allego_payload.get("collectedAt")!=allego_audit.get("collectedAt")
            or allego_audit.get("validatedForV9") is not True
            or allego_audit.get("sourceId")!="allego-uk-pcpr-direct"
            or allego_audit.get("publicLocations")!=len(allego_payload["sources"][0]["locations"])
            or not allego_audit.get("exactPricedConnectors")
            or allego_audit.get("publicConnectors")!=allego_audit.get("exactPricedConnectors")):
            raise AssertionError("Allego UK pinned source/audit mismatch")
        audit_target=uk/"reports/allego_uk-pcpr-validation-latest.json"
        copy_file(allego_report,audit_target)
        current_registry=load_json(registry)
        allego_entry=next(s for s in current_registry["sources"] if s.get("id")=="allego-uk-pcpr-direct")
        allego_entry.pop("url",None)
        allego_entry.pop("auditUrl",None)
        allego_entry["path"]="../snapshot-inputs/UK/sources/uk_allego_uk_pcpr_v9.json.gz"
        allego_entry["auditPath"]="../snapshot-inputs/UK/reports/allego_uk-pcpr-validation-latest.json"
        allego_entry["active"]=True
        allego_entry["optional"]=False
        local=current_registry.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if allego_entry["id"] not in local:local.append(allego_entry["id"])
        write_json(registry,current_registry)
    # Activate the Ubitricity runtime source only for a pinned, internally
    # consistent validated artifact. Older snapshots remain buildable.
    ubi_data=uk/"sources/uk_ubitricity_v9.json.gz"
    ubi_report=dl/"reports/uk/ubitricity-pcpr-validation-latest.json"
    # Support response pending (October 2026): Ubitricity UK must NOT be
    # activated in any V9 snapshot, regardless of a stale existing source.
    # Re-enable explicitly only after a fresh validated CPO PCPR collection.
    ubi_support_hold=True
    if not ubi_support_hold and ubi_data.exists() and ubi_report.exists():
        with gzip.open(ubi_data,"rt",encoding="utf-8") as f: ubi_payload=json.load(f)
        report=load_json(ubi_report)
        source=next((s for s in ubi_payload.get("sources",[]) if s.get("id")=="ubitricity-pcpr-payg"),None)
        if not source or len(ubi_payload.get("sources",[]))!=1 or report.get("collectedAt")!=ubi_payload.get("collectedAt"):
            raise AssertionError("Ubitricity source/report identity mismatch")
        locations=source.get("locations") or []
        connectors=[c for loc in locations for evse in loc.get("evses",[]) for c in evse.get("connectors",[])]
        priced=sum(bool(c.get("validatedV9Offer")) for c in connectors)
        if (len(locations)!=report.get("locations") or len(connectors)!=report.get("connectors")
            or priced!=report.get("pricedConnectors") or priced==0
            or priced+report.get("unpricedConnectors",0)!=len(connectors)):
            raise AssertionError("Ubitricity V9 coverage/report mismatch")
        current_registry=load_json(registry)
        ubi_registry=next(s for s in current_registry["sources"] if s.get("id")=="uk-ubitricity-pcpr-payg")
        ubi_registry["active"]=True
        ubi_registry["optional"]=False
        current_registry["productionIntegration"]["snapshotLocalSources"].append("uk-ubitricity-pcpr-payg")
        write_json(registry,current_registry)
    if ubi_support_hold:
        current_registry=load_json(registry)
        ubi_entry=next(v for v in current_registry["sources"] if v.get("id")=="uk-ubitricity-pcpr-payg")
        ubi_entry["active"]=False
        ubi_entry["optional"]=True
        # Retain candidate bytes in Data Lab, not in the renewed preview.
        # An on-hold operator's historical census is not a live input.
        if preview_last_good is not None:
            ubi_data.unlink(missing_ok=True)
        current_registry.setdefault("productionIntegration",{})["snapshotLocalSources"]=[
            v for v in current_registry["productionIntegration"].get("snapshotLocalSources",[])
            if v!="uk-ubitricity-pcpr-payg"
        ]
        write_json(registry,current_registry)
    # Connected Kerb: activate only the app-reconciled, connector-exact guest
    # subset. The separate Midhope source has its own stronger screenshot proof.
    ck_guest_data=uk/"sources/uk_connected_kerb_v9.json.gz"
    ck_exclusions=dl/"reports/uk/connected-kerb-price-exclusions-latest.json"
    ck_integration=dl/"docs/connected-kerb-uk-integration-2026-10-07.json"
    if uk_recent_candidate and ck_guest_data.exists() and ck_exclusions.exists() and ck_integration.exists():
        with gzip.open(ck_guest_data,"rt",encoding="utf-8") as f: ck_guest=json.load(f)
        excluded=load_json(ck_exclusions)
        integration=load_json(ck_integration)
        ck_sources=ck_guest.get("sources") or []
        if (len(ck_sources)!=1 or ck_sources[0].get("id")!="connected-kerb-guest"
            or ck_guest.get("operatorBaselineCollectedAt")!=excluded.get("snapshotCollectedAt")
            or ck_guest.get("collectedAt")!=excluded.get("appCollectedAt")
            or ck_guest.get("operatorBaselineCollectedAt")!=integration.get("snapshotCollectedAt")
            or integration.get("counts",{}).get("validatedConnectors")!=excluded.get("retainedConnectorCount")):
            raise AssertionError("Connected Kerb guest source/audit identity mismatch")
        locations=ck_sources[0].get("locations") or []
        connectors=[(loc,e,c) for loc in locations for e in loc.get("evses") or [] for c in e.get("connectors") or []]
        identities={(loc.get("id"),e.get("evse_id"),c.get("id")) for loc,e,c in connectors}
        if (len(locations)!=excluded.get("priceUnambiguousStationCount")
            or len(connectors)!=excluded.get("retainedConnectorCount")
            or len(identities)!=len(connectors)
            or len({loc.get("id") for loc in locations})!=len(locations)
            or any(loc.get("publish") is not True or loc.get("country_code")!="GB" for loc in locations)
            or any(loc.get("id")=="cd20ba89-4241-4b39-b738-514f49093e8d" for loc in locations)):
            raise AssertionError("Connected Kerb guest scope regression")
        for loc,e,c in connectors:
            offer=c.get("validatedV9Offer") or {}
            direct=c.get("validatedDirectPricing") or {}
            direct_prices=sorted(round(float(s.get("price")),6) for s in direct.get("energySlices") or [])
            offer_prices=sorted(round(float(r.get("pricePerKwh")),6) for r in offer.get("pricing",{}).get("rules") or [])
            if (offer.get("provider")!="Connected Kerb" or offer.get("currency")!="GBP"
                or offer.get("directOperatorOnly") is not True or offer.get("verifiedScope")!="exact_evse"
                or loc.get("id") not in offer.get("stationIds",[])
                or e.get("evse_id") not in offer.get("evseIds",[])
                or offer.get("metadata",{}).get("connectorId")!=c.get("id")
                or offer.get("pricing",{}).get("timeZone")!="UTC"
                or offer.get("pricing",{}).get("type")!="rules"
                or not direct_prices or direct_prices!=offer_prices
                or direct.get("currency")!="GBP" or direct.get("priceIncludesVat") is not True
                or direct.get("timeBasis")!="UTC"
                or c.get("pricingSource")!="operator_app_guest_detail"):
                raise AssertionError("Connected Kerb guest connector offer regression")
        copy_file(ck_exclusions,uk/"reports/connected-kerb-price-exclusions.json")
        copy_file(ck_integration,uk/"reports/connected-kerb-integration.json")
        current_registry=load_json(registry)
        ck_entry=next(s for s in current_registry["sources"] if s.get("id")=="uk-connected-kerb-guest-direct")
        ck_entry["active"]=True
        ck_entry["optional"]=False
        local=current_registry.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if ck_entry["id"] not in local:local.append(ck_entry["id"])
        write_json(registry,current_registry)
    # UK Midhope Road: independent 4-connector first-party screenshot-backed offer.
    ck_data=uk/"sources/uk_connected_kerb_midhope_verified_v9.json.gz"
    ck_report=dl/"reports/uk/connected-kerb-midhope-runtime-stage-2026-10-10.json"
    if ck_data.exists() and ck_report.exists():
        with gzip.open(ck_data,"rt",encoding="utf-8") as f: ck_payload=json.load(f)
        ck_summary=load_json(ck_report)
        ck_sources=ck_payload.get("sources") or []
        if len(ck_sources)!=1 or ck_sources[0].get("id")!="connected-kerb-midhope-guest-verified":
            raise AssertionError("Midhope CPO source identity mismatch")
        ck_locations=ck_sources[0].get("locations") or []
        ck_evses=[e for loc in ck_locations for e in loc.get("evses",[])]
        ck_conns=[(loc,e,c) for loc in ck_locations for e in loc.get("evses",[]) for c in e.get("connectors",[])]
        if (len(ck_locations)!=1 or len(ck_evses)!=4 or len(ck_conns)!=4
            or ck_summary.get("exactConnectorCount")!=4
            or ck_summary.get("stationId")!="cd20ba89-4241-4b39-b738-514f49093e8d"
            or any(loc.get("publish") is not True or loc.get("id")!=ck_summary["stationId"] for loc in ck_locations)
            or set(ck_summary.get("evseIds") or [])!={e.get("evse_id") for e in ck_evses}
            or set(ck_summary.get("connectorIds") or [])!={c.get("id") for _,_,c in ck_conns}
            or any(c.get("validatedV9Offer",{}).get("pricing",{}).get("verifiedSourceVersion")!="2026-10-10-midhope-exact-4" for _,_,c in ck_conns)
            or any(c.get("validatedV9Offer",{}).get("validThrough") not in (None,"2026-10-24") for _,_,c in ck_conns)):
            raise AssertionError("Midhope 4 EVSE public exact connector tariff proof failed")
        current_registry=load_json(registry)
        ck_entry=next(a for a in current_registry["sources"] if a.get("id")=="uk-connected-kerb-midhope-guest-verified")
        ck_entry["active"]=True
        ck_entry["optional"]=False
        locallist=current_registry.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if ck_entry["id"] not in locallist:locallist.append(ck_entry["id"])
        write_json(registry,current_registry)
    # Gridserve: only activate the exact, independently audited public subset.
    # Never expose the raw PCPR locations (which include depots, testing and retired sites).
    grid_data=uk/"sources/uk_gridserve_v9.json.gz"
    grid_report=uk/"reports/gridserve-v9-integration-latest.json"
    if not grid_report.exists():
        grid_report=dl/"reports/uk/gridserve-v9-integration-latest.json"
    if grid_data.exists() and grid_report.exists():
        with gzip.open(grid_data,"rt",encoding="utf-8") as f: grid_payload=json.load(f)
        verified=load_json(grid_report)
        sources=grid_payload.get("sources") or []
        if len(sources)!=1 or sources[0].get("id")!="gridserve-pcpr-direct":
            raise AssertionError("Gridserve runtime source identity mismatch")
        if verified.get("status")!="validated_public_connector_exact" or verified.get("validatedForV9") is not True:
            raise AssertionError("Gridserve public-only validation missing")
        if grid_payload.get("collectedAt")!=verified.get("collectedAt"):
            raise AssertionError("Gridserve public-only dataset / audit timestamp mismatch")
        grid_locs=sources[0].get("locations") or []
        grid_tariffs={str(t.get("id")):t for t in sources[0].get("tariffs") or []}
        if len(grid_locs)!=verified.get("publicLocations") or len(grid_tariffs)!=verified.get("distinctExactTariffIds"):
            raise AssertionError("Gridserve public location / tariff coverage mismatch")
        public_connectors=priced=0
        for loc in grid_locs:
            if loc.get("publish") is not True or str(loc.get("country_code"))!="GB":
                raise AssertionError("Unpublished / non-GB Gridserve site in V9")
            for evse in loc.get("evses") or []:
                if str(evse.get("status")).upper()=="REMOVED":
                    raise AssertionError("Retired Gridserve EVSE in V9")
                for conn in evse.get("connectors") or []:
                    public_connectors+=1
                    tids=conn.get("tariff_ids") or []
                    if any(str(tid) not in grid_tariffs for tid in tids):
                        raise AssertionError("Gridserve connector with unresolved tariff")
                    priced+=bool(tids)
        if (len(grid_locs)<100 or public_connectors!=verified.get("publicConnectors")
            or priced!=verified.get("exactPricedConnectors")
            or public_connectors!=priced+verified.get("unpricedPublicConnectors",0)
            or verified.get("publicUnmappedTariffReferences")):
            raise AssertionError("Gridserve public-only exact connector integrity regression")
        current_registry=load_json(registry)
        grid_source=next(s for s in current_registry["sources"] if s.get("id")=="uk-gridserve-pcpr-direct")
        grid_source["active"]=True
        grid_source["optional"]=False
        local=current_registry["productionIntegration"].setdefault("snapshotLocalSources",[])
        if "uk-gridserve-pcpr-direct" not in local:local.append("uk-gridserve-pcpr-direct")
        write_json(registry,current_registry)
    # ChargePoint/Eco-Movement PCPR direct CPO feed. No eMSP rates, no tariff
    # inheritance from station to EVSE: match only per-connector tariff_ids.
    eco_src=uk/"sources/uk_eco_movement_pcpr_v9.json.gz"
    eco_report=dl/"reports/uk/eco-movement-pcpr-v9-staging.json"
    # Source audit has 1,035 arithmetically staged connector prices, but
    # direct guest checkout/VAT is not validated. Do not activate or abort
    # unrelated verified sources: leave this registry entry inactive.
    if eco_src.exists() and eco_report.exists() and load_json(eco_report).get("readyForTariffRanking") is True:
        report=load_json(eco_report)
        with gzip.open(eco_src,"rt",encoding="utf-8") as f:
            payload=json.load(f)
        sources=payload.get("sources") or []
        if (len(sources)!=1 or sources[0].get("id")!="eco-movement-pcpr-cpo-direct"
            or payload.get("integrationStatus")!="cpo_direct_exact_connector_vat_inclusive"
            or payload.get("collectedAt")!=report.get("sourceCollectedAt")
            or report.get("integrationStatus")!=payload.get("integrationStatus")
            or report.get("readyForTariffRanking") is not True):
            raise AssertionError("ChargePoint PCPR validated CPO source/report mismatch")
        source=sources[0]
        locs=source.get("locations") or []
        tariff_rows=source.get("tariffs") or []
        tariff_ids=[str(t.get("id")) for t in tariff_rows]
        tariff_set=set(tariff_ids)
        if len(tariff_ids)!=len(tariff_set) or not tariff_set:
            raise AssertionError("PCPR tariffs absent or duplicated")
        if any(t.get("currency")!="GBP" or t.get("tccPriceBasis")!="GBP_including_public_UK_VAT" for t in tariff_rows):
            raise AssertionError("PCPR price currency/VAT not safe")
        if any(loc.get("publish") is not True or str(loc.get("country")) not in ("GBR","GB") for loc in locs):
            raise AssertionError("PCPR private/outside-UK location")
        connectors=[c for loc in locs for evse in loc.get("evses",[]) for c in evse.get("connectors",[])]
        priced=sum(bool(c.get("tariff_ids")) for c in connectors)
        if (not locs or len(locs)!=report.get("stagedPublicLocations")
            or len(connectors)!=report.get("stagedConnectors")
            or priced!=report.get("stagedRankableDirectOffers")
            or priced<=0 or priced+report.get("stagedUnpricedConnectors",0)!=len(connectors)
            or sum(len(c.get("sourceTariffIds",[])) for c in connectors)!=report.get("sourceTariffReferencesPreserved")
            or any(tid not in tariff_set for conn in connectors for tid in conn.get("tariff_ids",[]))):
            raise AssertionError("PCPR exact connector tariff mapping invalid")
        reg=load_json(registry)
        entry=next((s for s in reg.get("sources",[]) if s.get("id")=="uk-eco-movement-pcpr-cpo-direct"),None)
        if entry is None: raise AssertionError("PCPR V9 registry source missing")
        entry["active"]=True
        entry["optional"]=False
        local=reg.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if entry["id"] not in local:local.append(entry["id"])
        write_json(registry,reg)
    # Blink: require independent Data Lab report and strict public exact connector
    # integrity; fail closed on missing tariff, wrong CPO or wrong VAT basis.
    blink_data=uk/"sources/uk_blink_pcpr_v9.json.gz"
    blink_report=uk/"reports/blink-pcpr-validation-latest.json"
    if not blink_report.exists():
        blink_report=dl/"reports/uk/blink-pcpr-validation-latest.json"
    if blink_data.exists() and blink_report.exists():
        with gzip.open(blink_data,"rt",encoding="utf-8") as f:
            blink_payload=json.load(f)
        audited=load_json(blink_report)
        blink_sources=blink_payload.get("sources") or []
        if (len(blink_sources)!=1 or blink_sources[0].get("id")!="blink-uk-pcpr-direct"
            or blink_payload.get("country")!="GB"
            or blink_payload.get("collectedAt")!=audited.get("collectedAt")
            or audited.get("status")!="validated_public_exact_connector"
            or audited.get("validatedForV9") is not True
            or audited.get("provider")!="Blink Charging"):
            raise AssertionError("Blink PCPR independently audited source mismatch")
        blink_source=blink_sources[0]
        blink_locations=blink_source.get("locations") or []
        blink_tariffs=blink_source.get("tariffs") or []
        blink_tariff_ids=[str(t.get("id") or "") for t in blink_tariffs]
        blink_by_id={str(t.get("id")):t for t in blink_tariffs}
        if (not blink_locations or len(blink_locations)!=audited.get("publicLocations")
            or not blink_tariffs or len(blink_tariffs)!=audited.get("distinctTariffs")
            or not all(blink_tariff_ids) or len(set(blink_tariff_ids))!=len(blink_tariff_ids)
            or any(t.get("currency")!="GBP" or t.get("tccPriceBasis")!="GBP_including_public_UK_VAT"
                   for t in blink_tariffs)):
            raise AssertionError("Blink UK tariff or source coverage regression")
        blink_connector_count=blink_priced=0
        blink_seen=set()
        for loc in blink_locations:
            op=(loc.get("operator") or {}).get("name","")
            if (loc.get("publish") is not True or loc.get("country_code")!="GB"
                or "blink" not in op.lower()):
                raise AssertionError("Blink non-public or cross-CPO inventory")
            for evse in loc.get("evses") or []:
                if str(evse.get("status") or "").upper()=="REMOVED":
                    raise AssertionError("Blink removed EVSE leaked into V9")
                for conn in evse.get("connectors") or []:
                    ck=(loc.get("id"),evse.get("evse_id") or evse.get("uid"),conn.get("id"))
                    if ck in blink_seen or not all(ck):
                        raise AssertionError("Duplicate or missing Blink connector key")
                    blink_seen.add(ck)
                    blink_connector_count+=1
                    tids=[str(t) for t in conn.get("tariff_ids") or []]
                    if any(t not in blink_by_id
                           or blink_by_id[t].get("party_id")!=loc.get("party_id")
                           for t in tids):
                        raise AssertionError("Blink unresolved/cross-CPO connector tariff")
                    blink_priced+=bool(tids)
        if (blink_connector_count!=audited.get("publicConnectors")
            or blink_priced!=audited.get("exactPricedConnectors")
            or blink_connector_count-blink_priced!=audited.get("unpricedPublicConnectors")
            or blink_priced==0):
            raise AssertionError("Blink audited connector price counts mismatch")
        reg=load_json(registry)
        entry=next((s for s in reg.get("sources",[]) if s.get("id")=="uk-blink-pcpr-direct"),None)
        if entry is None:
            raise AssertionError("Missing Blink V9 registry entry")
        entry["active"]=True
        entry["optional"]=False
        local=reg.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if entry["id"] not in local:local.append(entry["id"])
        write_json(registry,reg)
    # A staged daily collection is not sufficient: only a matching independent
    # audit may activate Source EV in this immutable candidate.
    source_ev_data=uk/"sources/uk_source_ev_pcpr_v9.json.gz"
    source_ev_root=uk_final_sources.get("GB:source_ev_pcpr",(dl,))[0]
    source_ev_report=source_ev_root/"reports/uk/source_ev-pcpr-latest.json"
    source_ev_audit=source_ev_root/"reports/uk/source_ev-pcpr-validation-latest.json"
    if source_ev_audit.exists():
        if not source_ev_data.exists() or not source_ev_report.exists():
            raise AssertionError("Source EV audit without collection source/report")
        audited=load_json(source_ev_audit)
        collected=load_json(source_ev_report)
        with gzip.open(source_ev_data,"rt",encoding="utf-8") as f:
            payload=json.load(f)
        sources=payload.get("sources") or []
        if (len(sources)!=1 or sources[0].get("id")!="source-ev-uk-pcpr-direct"
            or payload.get("country")!="GB"
            or payload.get("collectedAt")!=collected.get("collectedAt")
            or payload.get("collectedAt")!=audited.get("collectedAt")
            or audited.get("sourceSha256")!=sha256(source_ev_data)
            or audited.get("collectionRunId")!=collected.get("workflowRunId")
            or audited.get("provider")!="Source EV"
            or audited.get("status")!="validated_public_exact_connector"
            or audited.get("validatedForV9") is not True):
            raise AssertionError("Source EV collection/audit provenance mismatch")
        source=sources[0]
        locs=source.get("locations") or []
        tariffs=source.get("tariffs") or []
        ids=[str(t.get("id") or "") for t in tariffs]
        if (not locs or not tariffs or not all(ids) or len(ids)!=len(set(ids))
            or set(ids)-{"GB*SGB_02","GB*SGB_02_22Kw_AC"}
            or len(locs)!=audited.get("publicLocations")
            or len(tariffs)!=audited.get("distinctTariffs")
            or any(t.get("currency")!="GBP" or t.get("party_id")!="SGB"
                   or t.get("tccPriceBasis")!="GBP_including_public_UK_VAT" for t in tariffs)):
            raise AssertionError("Source EV tariff identity or coverage mismatch")
        count=priced=0
        seen=set()
        for loc in locs:
            if (loc.get("publish") is not True or loc.get("country_code")!="GB"
                or loc.get("party_id")!="SGB" or
                not "".join(c for c in (loc.get("operator") or {}).get("name","").lower() if c.isalnum()).startswith("sourceev")):
                raise AssertionError("Source EV cross-CPO/private location")
            for evse in loc.get("evses") or []:
                if evse.get("status") not in ("AVAILABLE","CHARGING"):
                    raise AssertionError("Source EV inactive EVSE")
                for conn in evse.get("connectors") or []:
                    key=(loc.get("id"),evse.get("evse_id") or evse.get("uid"),conn.get("id"))
                    refs=[str(x) for x in conn.get("tariff_ids") or []]
                    if (not all(key) or key in seen or
                        conn.get("standard") not in ("IEC_62196_T2","IEC_62196_T2_COMBO") or
                        any(ref not in ids for ref in refs) or
                        not set(refs).issubset(set(conn.get("sourceTariffIds") or []))):
                        raise AssertionError("Source EV connector/tariff mapping invalid")
                    seen.add(key)
                    count+=1
                    priced+=bool(refs)
        if (count!=audited.get("publicConnectors") or
            priced!=audited.get("exactPricedConnectors") or
            count-priced!=audited.get("unpricedPublicConnectors") or priced==0):
            raise AssertionError("Source EV audited connector counts mismatch")
        reg=load_json(registry)
        entry=next((s for s in reg.get("sources",[]) if s.get("id")=="uk-source-ev-pcpr-direct"),None)
        if entry is None: raise AssertionError("Missing Source EV V9 registry entry")
        entry["active"]=True
        entry["optional"]=False
        local=reg.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if entry["id"] not in local: local.append(entry["id"])
        write_json(registry,reg)
    copy_file(dl/"docs/uk-cpo-progress-2026-09.json", uk/"cpo-ledger.json")
    uk_ledger=load_json(dl/"docs/uk-cpo-progress-2026-09.json")
    uk_rows=uk_ledger.get("cpos") or []
    def uk_bucket(status):
        s=str(status or "").lower()
        if s.startswith("complete") or s.startswith("coverage_platform_scope_not_cpo"): return "complete"
        if s.startswith("partial"): return "partial"
        if s.startswith("set_aside") or s.startswith("blocked_external"): return "setAside"
        return "other"
    counts={"complete":0,"partial":0,"setAside":0,"other":0}
    for row in uk_rows: counts[uk_bucket(row.get("status"))]+=1
    write_json(uk/"manifest.json",{
      "schemaVersion":1,
      "country":"GB",
      "coverage":"partial",
      "primaryFile":"all.json.gz",
      "canonicalCpoCount":len(uk_rows),
      "cpoStatusCounts":counts,
      "firstPassComplete":bool((uk_ledger.get("firstPass") or {}).get("countryFirstPassComplete")),
      "policy":"Validated open/operator feeds only. Missing operators or tariffs remain fail-closed.",
      "sourceLedger":"cpo-ledger.json"
    })

    # Morocco: CPO-consolidated production pack. Keep operator datasets separate
    # because overlaps must be reconciled by canonical IDs, not summed.
    ma=overlays/"MA"
    ma_sources=[
      ("EVGO","reports/morocco/evgo/latest-production-stations.json","evgo-production.json"),
      ("FastVolt","reports/morocco/fastvolt/latest-public-map-inventory.json","fastvolt-public-map.json"),
      ("FastVolt tariff","reports/morocco/fastvolt/tariff-reconciliation-2026-08-31.json","fastvolt-tariff-policy.json"),
      ("Kilowatt inventory","reports/morocco/kilowatt/latest-public-station-inventory.json","kilowatt-public-station-inventory.json"),
      ("Kilowatt native","reports/morocco/kilowatt/latest-native-connector-tariffs.json","kilowatt-native-tariffs.json"),
      ("Kilowatt overlay","reports/morocco/kilowatt/latest-v9-tariff-overlay-manifest.json","kilowatt-tariff-overlay.json"),
      ("EVOne policy","reports/morocco/evone/production-status-policy.json","evone-status-policy.json"),
      ("TotalEnergies native","reports/morocco/totalenergies/latest-native-overlay.json","totalenergies-native-overlay.json"),
    ]
    present=[]
    for label,src_rel,dst_name in ma_sources:
        src=dl/src_rel
        if src.exists():
            entry = {"label":label,"file":"sources/"+dst_name}
            if label == "EVGO" and a.preview_evgo_collection is not None:
                from v9_evgo_refresh import select
                data, receipt = select(src, a.preview_evgo_collection)
                path = ma/"sources"/dst_name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                write_json(ma/"evgo-refresh-receipt.json", receipt)
                entry["refreshReceipt"] = "evgo-refresh-receipt.json"
            else:
                copy_file(src,ma/"sources"/dst_name)
            present.append(entry)
    evgo_counts = load_json(ma/"sources/evgo-production.json")["summary"]
    write_json(ma/"manifest.json",{
      "schemaVersion":1,
      "country":"MA",
      "coverage":"partial-cpo-consolidated",
      "sources":present,
      "knownSourceCounts":{
        "EVGO":{"stations":evgo_counts["station_count"],"evses":evgo_counts["evse_count"]},
        "FastVolt":{"productionCandidates":97},
        "Kilowatt":{"productionStations":43,"tariffResolvedStations":43},
        "TotalEnergies":{"stations":18,"connectors":38,"pricedConnectors":38,"liveStatusConnectors":38}
      },
      "deduplication":"Do not sum source station counts. Canonical identity reconciliation is required across CPO/access-network overlaps.",
      "policy":"Publish validated CPO stations and exact tariffs only; unresolved operators and tariff components remain fail-closed."
    })

    # France validated direct/platform overlays beside the canonical baseline.
    fr_direct=overlays/"FR/direct"
    fr_direct.mkdir(parents=True,exist_ok=True)
    for name in ("atlante_direct_stations_france_latest.json.gz","ionity_direct_stations_france.json.gz"):
        p=national/name
        if p.exists(): copy_file(p,fr_direct/name)
    ionity_fr_exact=dl/"data/operator_direct/ionity_exact_france.json"
    if ionity_fr_exact.exists():
        copy_file(ionity_fr_exact,fr_direct/"ionity_exact_france.json")
    # The October 12 FAST capture confirmed 620 station tariffs and 616
    # connector-eligible sites. Opt in only on a new snapshot config; keep
    # historical pinned builds bit-for-bit unchanged.
    if cfg.get("franceIziviaFastDirect") is True:
        izivia_root=dl/"data/operator_direct"
        izivia_offers=izivia_root/"izivia_fast_direct_france_2026_10_06.json"
        izivia_inventory=izivia_root/"izivia_fast_inventory_france_2026_10_06.json"
        subprocess.run([
            sys.executable,str(production_root/"scripts/validate_izivia_fast_direct.py"),
            str(izivia_offers),str(izivia_inventory),
            str(fr_direct/"izivia_fast_direct_offers.json"),
            "--connector-output",str(fr_direct/"izivia_fast_connector_correction.json")
        ],check=True)
        # Audit input only: synthetic summary IDs are not standalone EVSE identities.
        copy_file(izivia_inventory,fr_direct/"izivia_fast_inventory_evidence.json")
        reg=load_json(registry)
        required={"france-izivia-fast-direct-exact","france-izivia-fast-connector-correction"}
        found=set()
        for source in reg.get("sources",[]):
            if source.get("id") in required:
                source["active"]=True
                source["optional"]=False
                found.add(source["id"])
        if found!=required:
            raise AssertionError(f"IZIVIA FAST registry sources missing: {sorted(required-found)}")
        reg.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[]).extend(["france-izivia-fast-direct-exact","france-izivia-fast-connector-correction"])
        write_json(registry,reg)
    ev_inventory=dl/"data/electroverse/inventory/france-current.json"
    ev_delta=dl/"reports/electroverse/daily-delta.json"
    if ev_inventory.exists(): copy_file(ev_inventory,overlays/"FR/platforms/electroverse-france-current.json")
    if ev_delta.exists(): copy_file(ev_delta,overlays/"FR/platforms/electroverse-daily-delta.json")
    # Electroverse tariffs are compiled at EVSE granularity in Data Lab.
    # Consume those rich rule payloads directly; the legacy station flattener
    # discarded complex and heterogeneous tariffs and is intentionally bypassed.
    evse_overlay=dl/"data/platforms/electroverse/france-evse"
    evse_manifest=evse_overlay/"manifest.json"
    historical_r9=cfg.get("snapshotId")=="2026-09-30-r9-electra-fr"
    if historical_r9:
        from validate_r9_historical_sources import validate_sources, validate_compiled
        r9_record=validate_sources(cfg,dl,stable)
        evse_overlay=overlays/"FR/platforms/electroverse"
        subprocess.run(["node",str(production_root/"scripts/build_electroverse_r9_evse_overlay.mjs"),
                        str(evse_overlay.resolve())],cwd=dl,check=True,stdout=subprocess.DEVNULL)
        validate_compiled(evse_overlay,r9_record)
        evse_manifest=evse_overlay/"manifest.json"
    elif not evse_manifest.exists():
        raise SystemExit("Pinned Electroverse EVSE tariff overlay is missing; refusing legacy complex-tariff exclusions")
    evse_meta=load_json(evse_manifest)
    evse_stats=evse_meta.get("stats") or {}
    if int(evse_stats.get("publishedOffers") or 0)<5000:
        raise SystemExit("Pinned Electroverse EVSE overlay has incomplete tariff coverage")
    if not historical_r9:
        copy_tree(evse_overlay,overlays/"FR/platforms/electroverse")
    # Preserve the complete Electroverse source cache and mapping inputs. The
    # compiled EVSE tariff tiles are an enrichment; they must never become the
    # only representation of the overlay.
    ev_source=dl/"data/electroverse/tariff_cache"
    ev_mapping=dl/"data/electroverse/irve_location_mapping.json"
    if ev_source.exists(): copy_tree(ev_source,overlays/"FR/platforms/electroverse-source/tariff_cache")
    if ev_mapping.exists(): copy_file(ev_mapping,overlays/"FR/platforms/electroverse-source/irve_location_mapping.json")
    if historical_r9:
        copy_file(production_root/"config/r9-electra-historical-provenance.json",
                  overlays/"FR/platforms/electroverse-source/historical-provenance.json")
    write_json(overlays/"FR/platforms/electroverse-source/README.json",{
      "dataset":"Electroverse France complete source overlay",
      "policy":"Source rows are conserved; compiled tariff tiles are a LEFT JOIN enrichment only.",
      "cacheManifest":"tariff_cache/manifest.json",
      "mapping":"irve_location_mapping.json"
    })
    reg=load_json(registry)
    for src in reg.get("sources",[]):
        if src.get("id")=="france-electroverse-r8":
            src.update({
              "adapter":"direct-offer-sharded-v1",
              "root":"../snapshot-inputs/FR/platforms/electroverse/",
              "manifest":"../snapshot-inputs/FR/platforms/electroverse/manifest.json",
              "label":"France pinned Electroverse exact EVSE tariffs (all supported pricing components)",
              "active":True,"optional":False,"refresh":"immutable-production-snapshot",
              "policy":"All compiled per-EVSE Electroverse tariffs are exposed, including heterogeneous connector prices, duration bands, time windows, parking and connection fees. Pricing complexity never excludes an offer; unresolved identity conflicts remain separately fail-closed."
            })
            src.pop("path",None)  # Old R9 flattened single-file path must not survive the R14 sharded source.
            break
    else:
        raise AssertionError("france-electroverse-r8 registry source missing")
    prod=reg.setdefault("productionIntegration",{})
    local=prod.setdefault("snapshotLocalSources",[])
    if "france-electroverse-r8" not in local: local.append("france-electroverse-r8")
    write_json(registry,reg)

    # Electra eMSP aggregate overlay is independent from Electroverse and
    # attaches only through exact national France EVSE/PDC identities.
    electra_platform=dl/"data/platforms/electra/france"
    electra_manifest=electra_platform/"manifest.json"
    if electra_manifest.exists():
        em=load_json(electra_manifest)
        assert em.get("policy",{}).get("nationalFranceIsIdentityHub") is True
        em_policy=em.get("policy",{})
        exact_only=em_policy.get("exactNationalEvseOnly") is True
        accepted=set(em_policy.get("acceptedIdentityModes") or [])
        curated_ok=("curated_irve_location" in accepted and em_policy.get("curatedMatchRequiresValidatedDistanceNameAddressPowerAndConnectorEvidence") is True)
        assert exact_only or curated_ok
        assert em.get("policy",{}).get("electroverseDependency") is False
        assert int((em.get("stats") or {}).get("publishedOffers") or 0) > 0
        copy_tree(electra_platform,overlays/"FR/platforms/electra")
        electra_source_archive=(electra_platform/"source-locations.json.gz").exists()
        if electra_source_archive:
            copy_file(electra_platform/"source-locations.json.gz",overlays/"FR/platforms/electra/source-locations.json.gz")
        electra_source_policy={
          "dataset":"Electra France complete source overlay",
          "policy":("All compatible source locations and EVSEs are retained; compiled tiles are LEFT JOIN tariff enrichments."
                    if electra_source_archive else "Pinned historical compiled tiles only; the original source locations archive is absent.")
        }
        if electra_source_archive:
            electra_source_policy["sourceArchive"]="source-locations.json.gz"
        write_json(overlays/"FR/platforms/electra/source-policy.json",electra_source_policy)
        reg=load_json(registry)
        for src in reg.get("sources",[]):
            if src.get("id")=="france-electra-platform":
                if electra_source_archive:
                    try:
                        with gzip.open(electra_platform/"source-locations.json.gz", "rt") as stream:
                            archive = json.load(stream)
                        src["tariffCollectedAt"] = archive.get("generatedAt")
                        # A zero FLAT fee says nothing about the energy price.
                        src["verifiedZeroEnergyLocations"] = [
                            location["id"] for location in archive["locations"]
                            if len(location.get("chargeTariffs") or []) == 1
                            and any(part.get("type") == "ENERGY" and part.get("price") == 0
                                    for element in location["chargeTariffs"][0].get("elements") or []
                                    for part in element.get("priceComponents") or [])]
                        from verified_time_fees import catalogue
                        src["verifiedTimeFees"] = catalogue(archive)
                        del archive
                    except (OSError, EOFError, KeyError, TypeError, ValueError):
                        src["verifiedZeroEnergyLocations"] = []
                src["active"]=True
                src["optional"]=False
                src.pop("disabledReason",None)
                src["refresh"]="immutable-production-snapshot"
                break
        else:
            raise AssertionError("france-electra-platform registry source missing")
        prod=reg.setdefault("productionIntegration",{})
        local=prod.setdefault("snapshotLocalSources",[])
        if "france-electra-platform" not in local:
            local.append("france-electra-platform")
        write_json(registry,reg)

    # Electra exact direct tariffs: the national snapshot remains the
    # identity hub, while only station-level tariffs with fully supported
    # ENERGY components are published. Unsupported congestion components stay
    # fail-closed rather than being approximated.
    electra_exact=dl/"data/operator_direct/electra_exact_france.json"
    if electra_exact.exists():
        copy_file(electra_exact,fr_direct/"electra_exact_france.json")
        subprocess.run([
          sys.executable,
          str(production_root/"scripts/build_electra_direct_offers.py"),
          str(electra_exact),
          str(fr_direct/"electra_exact_direct_offers.json")
        ],check=True)
        reg=load_json(registry)
        for source in reg.get("sources",[]):
            if source.get("id")=="france-electra-direct-exact":
                source["active"]=True
                source["optional"]=False
                break
        else:
            raise AssertionError("Electra exact direct registry source missing")
        local=reg.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
        if "france-electra-direct-exact" not in local:
            local.append("france-electra-direct-exact")
        write_json(registry,reg)

    # Italy validated direct overlays beside the compiled static baseline.
    it_dst=overlays/"IT/direct"
    it_dst.mkdir(parents=True,exist_ok=True)
    for p in national.glob("*italy*"):
        if p.is_file(): copy_file(p,it_dst/p.name)
    ionity_it_reconciliation=dl/"data/reports/ionity_italy_exact_reconciliation_20260923.json"
    if ionity_it_reconciliation.exists():
        copy_file(ionity_it_reconciliation,it_dst/"ionity_italy_exact_reconciliation_20260923.json")

    # Germany validated direct overlays complement the pinned national base.
    de_direct=overlays/"DE/direct"
    de_direct.mkdir(parents=True,exist_ok=True)
    for name in ("ionity_direct_stations_germany.json.gz",):
        p=national/name
        if p.exists(): copy_file(p,de_direct/name)

    # Switzerland validated operator evidence alongside the canonical overlay.
    avia_src=dl/"data/switzerland/avia-guest-direct-tariffs.json"
    avia_rec=dl/"docs/switzerland-avia-guest-reconciliation-2026-09-29.json"
    if avia_src.exists(): copy_file(avia_src,overlays/"CH/direct/avia-guest-direct-tariffs.json")
    if avia_rec.exists(): copy_file(avia_rec,overlays/"CH/direct/avia-reconciliation.json")

    # Germany national BNetzA/AFIR baseline + current resolution ledger.
    # Prefer the durable Data Lab copy. The optional Actions artifact is now
    # only a backward-compatible fallback for historical snapshot configs.
    durable_catalog=national/"germany_non_tesla_catalog_staging_direct_cpo.json.gz"
    durable_manifest=national/"germany_non_tesla_catalog_staging_direct_cpo_manifest.json"
    if durable_catalog.exists() and durable_manifest.exists():
        catalog=durable_catalog
        source_manifest=durable_manifest
    elif a.germany_source:
        de_src=pathlib.Path(a.germany_source)
        catalog=de_src/"germany_non_tesla_catalog_staging_direct_cpo.json.gz"
        source_manifest=de_src/"germany_non_tesla_catalog_staging_direct_cpo_manifest.json"
    else:
        catalog=source_manifest=None
    if catalog is not None:
        assert catalog.exists() and source_manifest.exists(), "Germany source baseline incomplete"
        de=overlays/"DE"
        copy_file(catalog,de/"all.json.gz")
        copy_file(source_manifest,de/"national-source-manifest.json")
        subprocess.run([
          sys.executable,
          str(production_root/"scripts/build_germany_runtime_tiles.py"),
          str(de/"all.json.gz"),
          str(de/"tiles")
        ],check=True)
        dl_ledger=dl/"docs/germany-cpo-second-pass-resolution-180.json"
        prod_ledger=pathlib.Path("docs/source-ledgers/germany-cpo-second-pass-resolution-180.json")
        ledger_src=dl_ledger if dl_ledger.exists() else prod_ledger
        copy_file(ledger_src,de/"resolution-ledger.json")
        de_ionity=national/"ionity_direct_stations_germany.json.gz"
        if preview_last_good is not None:
            from build_germany_ionity_inventory_supplement import build_with_last_good, require_checkout_sha
            checkout_sha = subprocess.check_output(
                ["git", "-C", str(dl), "rev-parse", "HEAD"], text=True).strip()
            require_checkout_sha(checkout_sha, cfg["sources"]["dataLab"]["sha"])
            de_result, de_selected = build_with_last_good(
                catalog, de_ionity, checkout_sha,
                fallback_direct=preview_last_good/"data/national"/de_ionity.name,
                fallback_sha=preview_last_good_sha)
            copy_file(de_selected, de/"direct"/de_ionity.name)
            write_json(de/"direct/ionity_isolated_unpriced_supplement.json", de_result)
        elif de_ionity.exists():
            copy_file(de_ionity,de/"direct/ionity_direct_stations_germany.json.gz")
            subprocess.run([
              sys.executable,
              str(production_root/"scripts/build_germany_ionity_inventory_supplement.py"),
              str(dl),
              str(de/"direct/ionity_isolated_unpriced_supplement.json"),
              "--expected-datalab-sha", cfg["sources"]["dataLab"]["sha"]
            ],check=True)
        m=load_json(source_manifest)
        ledger=load_json(ledger_src)
        census = m["stats"]
        tiles = load_json(de/"tiles/manifest.json")
        assert census["nonTeslaSites"] == tiles["stationCount"] > 0
        assert 0 <= census["directCpoSites"] <= census["nonTeslaSites"]
        write_json(de/"manifest.json",{
          "schemaVersion":1,
          "country":"DE",
          "coverage":"partial",
          "primaryFile":"all.json.gz",
          "stationCount":m["stats"]["nonTeslaSites"],
          "directCpoPricedSites":m["stats"]["directCpoSites"],
          "cpoStatus":ledger["canonicalAfter"],
          "policy":"National station baseline is publishable; only validated direct/EVSE pricing is applied. Residual tariffs remain fail-closed."
        })

    if a.irve_collection:
        from qualify_v9_france_refresh import qualify as qualify_france
        static = out/"runtime/data/v9/france-static"
        review_path = "snapshot-inputs/FR/irve-source-review.json.gz"
        prepared = static.with_name("france-static-verified-import")
        try:
            receipt = load_json(a.irve_collection/"source-receipt.json")
            dynamic = a.irve_collection/"data/national/france-irve-dynamic-status-v9.json.gz"
            if sha256(dynamic) != receipt["dynamicSha256"]:
                raise ValueError("IRVE dynamic checksum mismatch")
            subprocess.run([sys.executable, str(production_root/"scripts/import_france_irve_from_datalab.py"),
                            "--datalab", str(a.irve_collection), "--output", str(prepared)], check=True)
            review = qualify_france(receipt, static, prepared, dl)
        except (OSError, EOFError, KeyError, TypeError, ValueError, AssertionError, subprocess.CalledProcessError) as error:
            if prepared.exists():
                shutil.rmtree(prepared)
            write_json(out/"snapshot-inputs/FR/irve-renewal.json",
                       {"state":"preserved_last_good", "reason":type(error).__name__,
                        "sourceRetrievedAt":load_json(static/"manifest.json").get("sourceRetrievedAt")})
        else:
            with tempfile.TemporaryDirectory(dir=static.parent) as work:
                previous = pathlib.Path(work)/"previous"
                static.rename(previous)
                try:
                    # The verified importer output must remain available until installation.
                    prepared.rename(static)
                except OSError:
                    previous.rename(static)
                    raise
            copy_file(dynamic, out/"runtime/data/v9/france-irve-dynamic-status.json.gz")
            review["servedNationalUnchanged"] = False
            (out/review_path).write_bytes(gzip.compress(json.dumps(review, ensure_ascii=False).encode(), mtime=0))
            reg = load_json(registry)
            platform_ids = {"france-electra-platform":"electra", "france-electroverse-r8":"electroverse"}
            for source in reg["sources"]:
                if source["id"] in platform_ids:
                    source["irveIdentityReview"] = {"path":"../"+review_path, "platform":platform_ids[source["id"]]}
                if source["id"] == "france-emsp-offers":
                    source.update(active=False, optional=True, disabledReason="legacy_unqualified_irve_mapping")
            write_json(registry, reg)
            write_json(out/"snapshot-inputs/FR/irve-renewal.json", {"state":"accepted", **receipt})

    france_exact_receipts = {}
    if a.collections_root:
        from verified_time_fees import charge_pass
        direct_file = out/"runtime/data/v9/france-direct-offers.json"
        try:
            direct_data = load_json(direct_file)
            extra = charge_pass(direct_data, load_json(dl/"data/operator_direct/pluginn_fastcharge_official_france.json"))
            if extra:
                direct_data.setdefault("subscriptionOffers", []).extend(extra)
                write_json(direct_file, direct_data)
        except (OSError, KeyError, TypeError, ValueError) as error:
            print("Charge Pass unavailable", type(error).__name__)
    if a.collections_root:
        from build_reviewed_izivia_direct import SOURCE as IZIVIA_REVIEWED, compile_offers as compile_izivia
        from build_spie_metropolis_direct_offers import SOURCE as METROPOLIS, GRID_FILE
        import build_driveco_public_offers as driveco
        from refresh_v9_sources import collection_root
        national_path = out/"runtime/data/v9/france-static/all.json.gz"
        try:
            proof_path = production_root/"data/source-evidence/izivia-fecamp-20261205.json"
            izivia, izivia_receipt = compile_izivia(proof_path, national_path)
        except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
            france_exact_receipts[IZIVIA_REVIEWED] = {"state":"unavailable", "reason":type(error).__name__}
        else:
            from build_reviewed_izivia_direct import add_catalogue
            try:
                add_catalogue(izivia, izivia_receipt, dl/"data/operator_direct", national_path)
            except (OSError, EOFError, KeyError, TypeError, ValueError, IndexError) as error:
                izivia_receipt["catalogueError"] = type(error).__name__
            france_exact_receipts[IZIVIA_REVIEWED] = izivia_receipt
            if izivia["directOffers"]:
                write_json(fr_direct/"izivia_fast_direct_offers.json", izivia)
                reg = load_json(registry)
                entry = next(row for row in reg["sources"] if row["id"] == IZIVIA_REVIEWED)
                entry.update(active=True, optional=True, refresh="verified operator evidence; national EVSE rechecked")
                write_json(registry, reg)
        driveco_root = collection_root(a.collections_root, driveco.SOURCE)
        if driveco_root:
            try:
                prices = driveco.compile_offers(driveco_root/driveco.DATA, national_path)
                if not prices["directOffers"]:
                    raise ValueError("No admissible DRIVECO direct energy quote")
            except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
                france_exact_receipts[driveco.RUNTIME_SOURCE] = {"state":"unavailable", "reason":type(error).__name__}
            else:
                write_json(fr_direct/"driveco-direct.json", prices)
                reg = load_json(registry)
                reg["sources"].append({"id":driveco.RUNTIME_SOURCE,"kind":"operator-direct",
                                       "adapter":"direct-offer-json","path":"../snapshot-inputs/FR/direct/driveco-direct.json",
                                       "active":True,"optional":True,"countries":["FR"]})
                write_json(registry,reg)
                receipt = load_json(driveco_root/"source-receipt.json")
                france_exact_receipts[driveco.RUNTIME_SOURCE] = {"state":"partial", **receipt,
                                                               "directOffers":len(prices["directOffers"])}

    # Scope the provider's current tariff grid to reviewed exact IDs in the
    # national base the application will actually use.
    from build_spie_metropolis_direct_offers import compile_offers as compile_metropolis
    metropolis = collection_root(a.collections_root, METROPOLIS) if a.collections_root else None
    if metropolis or cfg.get("franceSpieMetropolisDirect") is True:
        source_id = "france-spie-metropolis-direct-exact"
        evidence = dl/"data/operator_direct/metropolis_spie_official_france.json"
        try:
            data = compile_metropolis(evidence, out/"runtime/data/v9/france-static/all.json.gz",
                                      metropolis/GRID_FILE if metropolis else None)
            if not data["directOffers"]:
                raise ValueError("No current exact Métropolis EVSE")
        except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
            if metropolis is None:
                raise
            france_exact_receipts[source_id] = {"state":"unavailable", "reason":type(error).__name__}
        else:
            write_json(fr_direct/"metropolis_spie_direct_offers.json", data)
            copy_file(evidence,fr_direct/"metropolis_spie_official_france.json")
            reg = load_json(registry)
            entry = next(row for row in reg["sources"] if row["id"] == source_id)
            entry.update(active=True, optional=bool(metropolis))
            local = reg.setdefault("productionIntegration",{}).setdefault("snapshotLocalSources",[])
            if source_id not in local:
                local.append(source_id)
            write_json(registry,reg)
            if metropolis:
                receipt = load_json(metropolis/"source-receipt.json")
                france_exact_receipts[source_id] = {"state":"accepted", **receipt, "coverage":data["stats"]}

    if a.lbb_collection:
        from assemble_v9_live_fr_preview import direct_rules
        from qualify_v9_france_lbb import left_join
        from stage_v9_collection import LBB, LBB_REL
        try:
            receipt = load_json(a.lbb_collection/"source-receipt.json")
            data = a.lbb_collection/LBB_REL
            if receipt["source"] != LBB or sha256(data) != receipt["dataSha256"]:
                raise ValueError("Invalid La Borne Bleue receipt")
            with gzip.open(data, "rt") as stream:
                provider = json.load(stream)
            with gzip.open(out/"runtime/data/v9/france-static/all.json.gz", "rt") as stream:
                stations, held, total = left_join(provider, json.load(stream))
            direct, subscriptions, unsupported = direct_rules(stations, provider["scope"].get("subscriptionAnnualFeeEur"))
            if not direct or len(direct) + len(subscriptions) + sum(held.values()) + unsupported != total:
                raise ValueError("La Borne Bleue rules do not reconcile")
        except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
            write_json(out/"snapshot-inputs/FR/labornebleue-renewal.json",
                       {"state":"unavailable", "reason":type(error).__name__})
        else:
            location = "snapshot-inputs/FR/direct/labornebleue-direct.json"
            write_json(out/location, {"country":"FR", "generatedAt":receipt["sourceRetrievedAt"],
                                      "directOffers":direct, "subscriptionOffers":subscriptions})
            reg = load_json(registry)
            reg["sources"].append({"id":"france-labornebleue-live", "kind":"operator-direct",
                                   "adapter":"direct-offer-json", "path":"../"+location,
                                   "active":True, "optional":True, "countries":["FR"]})
            write_json(registry, reg)
            write_json(out/"snapshot-inputs/FR/labornebleue-renewal.json",
                       {"state":"accepted", **receipt, "directOffers":len(direct), "subscriptions":len(subscriptions),
                        "heldConfigurations":dict(held), "unsupportedRules":unsupported})

    # One common route table for the Worker/R2 runtime. This preserves existing
    # validated country formats while giving the frontend one stable discovery contract.
    contract={
      "schemaVersion":1,
      "snapshotId":cfg["snapshotId"],
      "policy":cfg["policy"],
      "deployment":{
        "rootIndex":"index.html",
        "shell":"v9-production-shell/index.html",
        "shellConfig":"v9-production-shell/shell-config.json",
        "controlFallback":"control/index.html",
        "runtimeBase":"runtime",
        "engineScopeCountries":["FR","NL","IT","ES","CH","DE","GB","MA","BE"]
      },
      "runtimeIntegration":{
        "registry":"runtime/data/v9/source-registry.json",
        "scripts":[
          "runtime/assets/v9/adapters/germany-national.js",
          "runtime/assets/v9/adapters/netherlands-dotnl.js",
          "runtime/assets/v9/adapters/belgium-nap.js",
          "runtime/assets/v9/adapters/energyvision-belgium.js",
          "runtime/assets/v9/adapters/uk-open-feeds.js",
          "runtime/assets/v9/adapters/uk-pcpr.js",
          "runtime/assets/v9/adapters/switzerland-avia.js",
          "runtime/assets/v9/adapters/italy-ionity-exact.js",
          "runtime/assets/v9/adapters/france-ionity-exact.js",
          "runtime/assets/v9/adapters/atlante-italy-exact.js",
          "runtime/assets/v9/production-loader-extension.js",
          "runtime/assets/v9/map-price-engine.js",
          "runtime/assets/v9/production-bootstrap.js"
        ],
        "loaderExtensionInstall":"TCCV9ProductionBootstrap.install()"
      },
      "datasets":{
        "TESLA":{"kind":"tesla","entry":"runtime/data/tesla_stations.json","coverage":"current","primarySource":tesla_cfg.get("primarySource","stable"),"sourceMetadata":"snapshot-inputs/TESLA/tariff-selection.json" if tesla_cfg.get("tariffPolicy")=="mac-country-10-days" else ("snapshot-inputs/TESLA/suc-tracker-metadata.json" if tesla_cfg.get("primarySource")=="dataLab" else None)},
        "ES":{"kind":"static-tiles","manifest":"runtime/data/v9/spain-static/manifest.json","offers":"runtime/data/v9/spain-reve-offers/manifest.json","coverage":"complete"},
        "NL":{"kind":"national-compact","manifest":"snapshot-inputs/NL/runtime/manifest.json","all":"snapshot-inputs/NL/runtime/all.json.gz","coverage":"complete-with-fail-closed-residuals"},
        "CH":{"kind":"canonical-overlay","manifest":"runtime/data/v9/switzerland-static/manifest.json","canonical":"snapshot-inputs/CH/switzerland_public_charging_v9.json","direct":"snapshot-inputs/CH/direct","coverage":"complete-with-fail-closed-residuals"},
        "MA":{"kind":"cpo-consolidated","manifest":"snapshot-inputs/MA/manifest.json","coverage":"partial"},
        "FR":{"kind":"canonical-overlay","manifest":"runtime/data/v9/france-static/manifest.json","canonical":"snapshot-inputs/FR/france_public_charging_canonical.json","direct":"snapshot-inputs/FR/direct","platforms":"snapshot-inputs/FR/platforms","identityHub":"national France station/EVSE baseline","coverage":"partial"},
        "IT":{"kind":"static-tiles","manifest":"runtime/data/v9/italy-static/manifest.json","offers":"runtime/data/v9/italy-offers.json","direct":"snapshot-inputs/IT/direct","coverage":"partial"},
        "DE":{"kind":"national-baseline","manifest":"snapshot-inputs/DE/manifest.json","all":"snapshot-inputs/DE/all.json.gz","direct":"snapshot-inputs/DE/direct","coverage":"partial"},
        "UK":{"kind":"validated-open-feeds","manifest":"snapshot-inputs/UK/manifest.json","all":"snapshot-inputs/UK/all.json.gz","coverage":"partial"},
        "BE":{"kind":"national-nap","manifest":"snapshot-inputs/BE/manifest.json","pages":"snapshot-inputs/BE/pages","coverage":"partial-selected-cpo"}
      }
    }
    if a.renew_reve:
        contract["datasets"]["ES"]["offersReceipt"] = "snapshot-inputs/ES/reve-renewal.json"
        proof = load_json(out/contract["datasets"]["ES"]["offersReceipt"])
        if proof["state"] == "preserved_last_good":
            coverage = "verified-last-good"
        else:
            coverage = "complete" if proof.get("complete") and not proof["excludedPriorOffers"] else "partial"
        contract["datasets"]["ES"]["offersCoverage"] = coverage
    if energyvision_cfg or energyvision_staged:
        contract["datasets"]["BE"]["energyvisionOfficialCpo"]="snapshot-inputs/BE/energyvision-official.json.gz"
        contract["datasets"]["BE"]["coverage"]="selected-NAP-plus-independent-EnergyVision-CPO"
    if not any(d.get("id")=="BE" for d in cfg.get("datasets",[])):
        contract["deployment"]["engineScopeCountries"].remove("BE")
        contract["datasets"].pop("BE")
    if nl_cfg.get("primarySource")!="dataLab":
        contract["datasets"]["NL"]={"kind":"static-tiles","manifest":"runtime/data/non_tesla_netherlands/manifest.json","coverage":"complete"}
    if a.collections_root:
        from refresh_v9_sources import runtime_dispositions
        receipts = {
            "france-national": "FR/irve-renewal.json",
            "netherlands-dotnl-national": "NL/source-receipt.json",
            "morocco-evgo-native": "MA/evgo-refresh-receipt.json",
            "france-labornebleue-live": "FR/labornebleue-renewal.json",
            "spain-reve-offers": "ES/reve-renewal.json",
        }
        proofs = {key: load_json(overlays/value) for key,value in receipts.items()
                  if (overlays/value).is_file()}
        proofs.update(belgium_receipts)
        proofs.update(france_exact_receipts)
        proofs.update(swiss_proofs)
        if open_feeds_proof:
            proofs["uk-production-open-feeds"] = open_feeds_proof
        for key in ("netherlands-dotnl-national", "morocco-evgo-native"):
            if key in proofs and proofs[key]["state"] in {"ready_for_preview_regression", "accepted_preview"}:
                proofs[key]["state"] = "accepted"
        from refresh_v9_sources import ROUTES
        for source, (selected, _, _) in uk_final_sources.items():
            proofs[ROUTES[source]] = {"state":"accepted", **load_json(selected/"source-receipt.json")}
        report = runtime_dispositions(load_json(registry),
                                      load_json(a.collections_root/"collection-renewals.json"), proofs)
        contract["runtimeIntegration"]["sourceRenewals"] = "snapshot-inputs/source-renewals.json"
        write_json(overlays/"source-renewals.json", report)
    from install_france_display_proof import install_display_proof
    print(json.dumps({"franceDisplayProof": install_display_proof(
        out, production_root / "config/france-display-proof-v1.json.gz.b64",
        (a.irve_collection / "france-display-source.csv" if a.irve_collection else None)
    )}))
    write_json(out/"runtime-contract.json",contract)

    files=[]
    for p in out.rglob("*"):
        if p.is_file():
            files.append({"path":str(p.relative_to(out)),"bytes":p.stat().st_size,"sha256":sha256(p)})
    manifest={
      "schemaVersion":1,
      "snapshotId":cfg["snapshotId"],
      "policy":cfg["policy"],
      "sources":cfg["sources"],
      "datasets":cfg["datasets"],
      "runtimeContract":"runtime-contract.json",
      "fileCount":len(files),
      "bytes":sum(x["bytes"] for x in files),
      "files":files
    }
    if a.collections_root:
        from package_v9_public_data import engine_fingerprint
        shell_cfg["publicDataEngine"] = engine_fingerprint(manifest)
        config_file = out/"v9-production-shell/shell-config.json"
        write_json(config_file, shell_cfg)
        for item in files:
            if item["path"] == "v9-production-shell/shell-config.json":
                item.update(bytes=config_file.stat().st_size, sha256=sha256(config_file))
                break
        manifest["bytes"] = sum(row["bytes"] for row in files)
    write_json(out/"manifest.json",manifest)
    print(json.dumps({"snapshotId":cfg["snapshotId"],"fileCount":len(files),"bytes":manifest["bytes"]}))

if __name__=="__main__":
    main()
