#!/usr/bin/env python3
"""Package a PREVIEW-ONLY TCC V9 map shell with verified prepared canonical data.

Reads an already-built shell and an isolated prepared candidate. Writes a NEW
static site outside the Production checkout; never changes published assets.
Run via local http://localhost (WebCrypto requires a secure context).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

if __package__:
    from .tesla_mac_source import verify as verify_tesla_mac
else:
    from tesla_mac_source import verify as verify_tesla_mac

ROOT = Path(__file__).resolve().parents[1]


def copy_preview_file(source: str, target: str) -> str:
    """Copy independently while reusing APFS blocks for local preview builds."""
    if sys.platform == "darwin" and subprocess.run(
            ["/bin/cp", "-c", source, target], capture_output=True,
            check=False).returncode == 0:
        shutil.copystat(source, target)
        return target
    return shutil.copy2(source, target)


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def national_policy(candidate: Path, index: dict) -> dict:
    """Global ambiguity guards must survive spatial shard selection."""
    from collections import Counter
    catalogues = {"FR": "FR:irve_static", "BE": "BE:nap_static", "CH": "CH:swiss_integration",
                  "DE": "DE:bnetza_afir_archive", "ES": "ES:reve_static", "NL": "NL:dotnl_static"}
    ambiguous = {}
    for source in index["sources"]:
        country = source["source"][:2]
        if catalogues.get(country) != source["source"]:
            continue
        counts = Counter()
        conflicting = set()
        for descriptor in source.get("shards", [source]):
            raw = (candidate / descriptor["path"]).read_bytes()
            data = json.loads(gzip.decompress(raw) if descriptor.get("encoding") == "gzip" else raw)
            counts.update(row["officialEvseId"] for row in data["evses"] if row.get("officialEvseId"))
            conflicting.update(row["officialEvseId"] for row in data["evses"] if row.get("officialEvseId")
                               and isinstance(row.get("rawSourceFields"), dict)
                               and row["rawSourceFields"].get("ambiguousNationalEvseId"))
        ambiguous[country] = sorted(conflicting.union(key for key, count in counts.items() if count > 1))
    return {"schemaVersion": 1, "bundleId": index["bundleId"],
            "indexSha256": digest((candidate / "index.json").read_bytes()),
            "catalogues": catalogues, "ambiguousEvseIds": ambiguous}


def check_candidate(candidate: Path) -> dict:
    if __package__:
        from .v9_operator_storage import shard_bytes, validate_transport
    else:
        from v9_operator_storage import shard_bytes, validate_transport

    index = json.loads((candidate / "index.json").read_bytes())
    if index.get("schemaVersion") not in {1, 2} or index.get("status") not in {"prepared", "partial_failure"}:
        raise ValueError("Prepared candidate index is invalid")
    if not re.fullmatch(r"[a-f0-9]{64}", str(index.get("bundleId", ""))):
        raise ValueError("Prepared bundle identity is invalid")
    sources = index.get("sources")
    if not isinstance(sources, list) or not sources or not isinstance(index.get("rejected"), list):
        raise ValueError("Prepared candidate source listing is invalid")
    if index["status"] == "partial_failure" and not index["rejected"]:
        raise ValueError("Incomplete candidate lacks rejection diagnostics")
    seen = set()
    operators = validate_transport(index, candidate)
    declared = {"index.json", *(item["path"] for item in index.get("operators", {}).values())}
    for entry in sources:
        source = entry.get("source")
        if not isinstance(source, str) or len(source.split(":")) != 2:
            raise ValueError("Prepared source identity missing")
        country, code = source.split(":")
        if not (len(country) == 2 and country.isupper() and code.replace("_", "").isalnum()
                and code.lower() == code and source not in seen):
            raise ValueError("Prepared source identity invalid")
        seen.add(source)
        if index["schemaVersion"] == 1:
            relative = Path("sources") / (source.replace(":", "__") + ".json")
            if entry.get("path") != relative.as_posix():
                raise ValueError("Prepared source path mismatch")
            declared.add(relative.as_posix())
            payload = (candidate / relative).read_bytes()
            if digest(payload) != entry.get("sha256"):
                raise ValueError("Prepared source SHA mismatch")
            data = json.loads(payload)
            if data.get("schemaVersion") != 1 or data.get("source", {}).get("id") != source:
                raise ValueError("Prepared source provenance mismatch")
        else:
            if (not re.fullmatch(r"[a-f0-9]{64}", str(entry.get("sourceSha256", ""))) or
                    not re.fullmatch(r"[a-f0-9]{64}", str(entry.get("sourceArtifactSha256", ""))) or
                    not isinstance(entry.get("shards"), list) or not entry["shards"]):
                raise ValueError("Prepared shard source descriptor invalid")
            station_ids, source_evse_ids, source_connector_ids, source_offer_ids = set(), set(), set(), set()
            for number, shard in enumerate(entry["shards"]):
                encoding = shard.get("encoding")
                if encoding not in (None, "gzip"):
                    raise ValueError("Prepared shard encoding invalid")
                extension = ".json.bin" if encoding == "gzip" else ".json"
                relative = Path("shards") / f"{source.replace(':', '__')}__{number:04d}{extension}"
                if (shard.get("path") != relative.as_posix() or
                        not re.fullmatch(r"[a-f0-9]{64}", str(shard.get("sha256", ""))) or
                        not isinstance(shard.get("bytes"), int) or not 0 < shard["bytes"] <= 8_000_000 or
                        (encoding == "gzip" and
                         (not isinstance(shard.get("uncompressedBytes"), int) or
                          not 0 < shard["uncompressedBytes"] <= 8_000_000)) or
                        not isinstance(shard.get("stationCount"), int) or shard["stationCount"] < 1):
                    raise ValueError("Prepared shard descriptor invalid")
                if "operator" not in shard:
                    declared.add(relative.as_posix())
                raw = shard_bytes(candidate, shard, operators)
                if len(raw) != shard["bytes"] or digest(raw) != shard["sha256"]:
                    raise ValueError("Prepared shard SHA or length mismatch")
                if encoding == "gzip":
                    try:
                        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                            raw = stream.read(8_000_001)
                    except (OSError, EOFError) as exc:
                        raise ValueError("Prepared shard gzip invalid") from exc
                    if len(raw) != shard["uncompressedBytes"]:
                        raise ValueError("Prepared shard decompressed length mismatch")
                data = json.loads(raw)
                if (data.get("schemaVersion") != 1 or data.get("source", {}).get("id") != source or
                        data["source"].get("artifactSha256") != entry["sourceArtifactSha256"] or
                        not isinstance(data.get("stations"), list) or
                        len(data["stations"]) != shard["stationCount"]):
                    raise ValueError("Prepared shard provenance or station count invalid")
                ids = [row.get("id") for row in data["stations"]]
                if None in ids or len(ids) != len(set(ids)) or station_ids.intersection(ids):
                    raise ValueError("Prepared shard station identity collision")
                station_ids.update(ids)
                shard_station_ids = set(ids)
                cpo_rows = data.get("cpos")
                if not isinstance(cpo_rows, list):
                    raise ValueError("Prepared shard CPO section missing")
                cpos = {row.get("id") for row in cpo_rows}
                if None in cpos or len(cpos) != len(cpo_rows):
                    raise ValueError("Prepared shard CPO identity collision")
                if any(row.get("cpoId") not in cpos for row in data["stations"]):
                    raise ValueError("Prepared shard station CPO relation invalid")
                evses = data.get("evses")
                connectors = data.get("connectors")
                offers = data.get("offers")
                if not all(isinstance(rows, list) for rows in (evses, connectors, offers)):
                    raise ValueError("Prepared shard canonical sections missing")
                evse_by_id = {row.get("id"): row for row in evses}
                connector_by_id = {row.get("id"): row for row in connectors}
                offer_ids = {row.get("id") for row in offers}
                if (None in evse_by_id or len(evse_by_id) != len(evses) or
                        source_evse_ids.intersection(evse_by_id) or
                        None in connector_by_id or len(connector_by_id) != len(connectors) or
                        source_connector_ids.intersection(connector_by_id) or
                        None in offer_ids or len(offer_ids) != len(offers) or
                        source_offer_ids.intersection(offer_ids)):
                    raise ValueError("Prepared shard EVSE, connector or offer identity collision")
                source_evse_ids.update(evse_by_id)
                source_connector_ids.update(connector_by_id)
                source_offer_ids.update(offer_ids)
                if any(row.get("stationId") not in shard_station_ids or row.get("cpoId") not in cpos or
                       (row.get("officialEvseId") is not None and
                        row.get("officialEvseId") != row.get("sourceEvseId")) for row in evses):
                    raise ValueError("Prepared shard EVSE station or official identity invalid")
                if any(row.get("evseId") not in evse_by_id for row in connectors):
                    raise ValueError("Prepared shard connector EVSE relation invalid")
                for offer in offers:
                    scope = offer.get("scope") or {}
                    evse_id, connector_id = scope.get("evseId"), scope.get("connectorId")
                    if (offer.get("channel") not in {"Direct", "Electra", "Electroverse"} or
                            offer.get("calculationStatus") != "not_evaluated" or "pricing" in offer or
                            evse_id not in evse_by_id or
                            (connector_id is not None and
                             (connector_id not in connector_by_id or
                              connector_by_id[connector_id].get("evseId") != evse_id))):
                        raise ValueError("Prepared shard tariff channel or exact scope invalid")
                    tariff_key = offer.get("sourceTariffKey")
                    # An exact overlay may carry its full raw tariff inline even
                    # when a separate national catalogue has no such key.
                    if tariff_key is not None and isinstance(data.get("tariffCatalog"), dict) and \
                            tariff_key not in data["tariffCatalog"] and offer.get("rawOffer") is None:
                        raise ValueError("Prepared shard tariff catalogue reference invalid")
                bbox = shard.get("bbox")
                if bbox is not None and (not isinstance(bbox, list) or len(bbox) != 4 or
                                         not all(isinstance(value, (int, float)) for value in bbox) or
                                         bbox[0] > bbox[2] or bbox[1] > bbox[3]):
                    raise ValueError("Prepared shard bounding box invalid")
                if bbox is not None and any(
                    not isinstance(row.get("latitude"), (int, float)) or
                    not isinstance(row.get("longitude"), (int, float)) or
                    not math.isfinite(row["latitude"]) or not math.isfinite(row["longitude"]) or
                    not bbox[0] <= row["latitude"] <= bbox[2] or
                    not bbox[1] <= row["longitude"] <= bbox[3]
                    for row in data["stations"]
                ):
                    raise ValueError("Prepared shard bounding box omits a station")
    joins = index.get("joins", [])
    if not isinstance(joins, list):
        raise ValueError("Prepared join listing invalid")
    for entry in joins:
        national = entry.get("nationalSource")
        encoding = entry.get("encoding")
        if encoding not in (None, "gzip"):
            raise ValueError("Prepared exact join encoding invalid")
        relative = Path("joins") / (str(national).replace(":", "__") + ".json" + (".bin" if encoding == "gzip" else ""))
        declared.add(relative.as_posix())
        if (national not in seen or entry.get("path") != relative.as_posix() or
                entry.get("status") != "exact_identity_only" or
                not re.fullmatch(r"[a-f0-9]{64}", str(entry.get("sha256", "")))):
            raise ValueError("Prepared exact join descriptor invalid")
        raw = (candidate / relative).read_bytes()
        if digest(raw) != entry["sha256"]:
            raise ValueError("Prepared exact join SHA mismatch")
        if encoding == "gzip":
            size = entry.get("uncompressedBytes")
            if (entry.get("bytes") != len(raw) or type(size) is not int or
                    not 0 < size <= 256 * 1024 * 1024 or
                    not re.fullmatch(r"[a-f0-9]{64}", str(entry.get("uncompressedSha256", "")))):
                raise ValueError("Prepared exact join compression descriptor invalid")
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                    raw = stream.read(size + 1)
            except (OSError, EOFError) as exc:
                raise ValueError("Prepared exact join gzip invalid") from exc
            if len(raw) != size or digest(raw) != entry["uncompressedSha256"]:
                raise ValueError("Prepared exact join decoded integrity mismatch")
        report = json.loads(raw)
        if (report.get("schemaVersion") != 1 or report.get("candidateBundleId") != index["bundleId"] or
                report.get("nationalSource") != national or
                not isinstance(report.get("matches"), list) or not isinstance(report.get("unmatched"), list) or
                report.get("statistics", {}).get("matchedOfferCount") != len(report["matches"]) or
                report.get("statistics", {}).get("unmatchedOfferCount") != len(report["unmatched"])):
            raise ValueError("Prepared exact join report invalid")
        expected = {row["source"]: row["sha256" if index["schemaVersion"] == 1 else "sourceSha256"]
                    for row in sources if row["source"].startswith(national[:2] + ":")}
        observed = {row.get("source"): row.get("sha256") for row in report.get("sourceInputs", [])}
        if observed != expected or len(report["sourceInputs"]) != len(expected):
            raise ValueError("Prepared exact join provenance mismatch")
    actual = {path.relative_to(candidate).as_posix() for path in candidate.rglob("*") if path.is_file()}
    if actual != declared:
        raise ValueError("Prepared candidate file set mismatch")
    return index



PREVIEW_KIND = "tcc-v9-isolated-preview"
BASE_MANIFEST = "provenance/base-snapshot-manifest.json"


def manifest_bytes(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def write_preview_manifest(stage: Path, source_site: Path, bundle_id: str) -> None:
    source_raw = (source_site / "manifest.json").read_bytes()
    source = json.loads(source_raw)
    if source.get("kind") == PREVIEW_KIND:
        base = (source_site / BASE_MANIFEST).read_bytes()
        if digest(base) != source.get("baseSnapshot", {}).get("manifestSha256"):
            raise ValueError("Base snapshot provenance corrupted")
    else:
        base = source_raw
    archived = stage / BASE_MANIFEST
    archived.parent.mkdir(parents=True, exist_ok=True)
    archived.write_bytes(base)
    files = []
    for path in sorted(stage.rglob("*")):
        if path.is_file() and path != stage / "manifest.json":
            raw = path.read_bytes()
            files.append({"path": path.relative_to(stage).as_posix(), "bytes": len(raw), "sha256": digest(raw)})
    manifest = {"schemaVersion": 1, "kind": PREVIEW_KIND, "preparedBundleId": bundle_id,
                "baseSnapshot": {"manifestPath": BASE_MANIFEST, "manifestSha256": digest(base),
                                 "snapshotId": json.loads(base).get("snapshotId")},
                "fileCount": len(files), "bytes": sum(row["bytes"] for row in files), "files": files}
    manifest["snapshotId"] = digest(manifest_bytes(manifest))
    (stage / "manifest.json").write_bytes(manifest_bytes(manifest))


def verify_preview_manifest(site: Path, bundle_id: str) -> bool:
    manifest = json.loads((site / "manifest.json").read_bytes())
    if manifest.get("kind") != PREVIEW_KIND:
        return False  # Historical packages retain their old source-snapshot manifest.
    body = dict(manifest)
    snapshot_id = body.pop("snapshotId", None)
    if (manifest.get("schemaVersion") != 1 or manifest.get("preparedBundleId") != bundle_id
            or digest(manifest_bytes(body)) != snapshot_id):
        raise ValueError("Preview served-file manifest identity invalid")
    rows = manifest.get("files", [])
    actual = {p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file() and p != site / "manifest.json"}
    if (not isinstance(rows, list) or manifest.get("fileCount") != len(rows)
            or len({r.get("path") for r in rows}) != len(rows) or {r.get("path") for r in rows} != actual):
        raise ValueError("Preview served-file manifest file set invalid")
    total = 0
    for row in rows:
        raw = (site / row["path"]).read_bytes()
        if len(raw) != row.get("bytes") or digest(raw) != row.get("sha256"):
            raise ValueError("Preview served-file SHA mismatch: " + row["path"])
        total += len(raw)
    base = manifest.get("baseSnapshot", {})
    if (total != manifest.get("bytes") or base.get("manifestPath") != BASE_MANIFEST
            or digest((site / BASE_MANIFEST).read_bytes()) != base.get("manifestSha256")):
        raise ValueError("Preview served-file counters or base provenance invalid")
    return True


def package(site: Path, candidate: Path, destination: Path, fx: Path | None = None, fx_sha256: str | None = None, *, tesla_mac: Path | None = None, tesla_sha256: str | None = None, g66_engine: Path | None = None) -> dict:
    fx_bytes = None
    if fx is not None or fx_sha256 is not None:
        if fx is None or not re.fullmatch(r"[a-f0-9]{64}", fx_sha256 or ""):
            raise ValueError("Renewed FX requires its verified artifact SHA")
        fx_bytes = fx.read_bytes()
        if digest(fx_bytes) != fx_sha256:
            raise ValueError("Renewed FX SHA mismatch")
        rates = json.loads(fx_bytes)
        if rates.get("base") != "EUR" or rates.get("rates", {}).get("EUR") != 1 or not rates.get("date") or not rates.get("checkedAt") or not rates.get("source") or any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) or v <= 0 for v in rates["rates"].values()):
            raise ValueError("Renewed FX contract invalid")
    site, candidate, destination = site.resolve(), candidate.resolve(), destination.resolve()
    if (destination.exists() or destination == ROOT or ROOT in destination.parents or
            destination == site or site in destination.parents or
            destination == candidate or candidate in destination.parents):
        raise ValueError("Output must be a NEW directory outside checkout, source site and candidate")
    if not (site / "index.html").is_file():
        raise ValueError("Built site entry point missing")
    shell = site / "v9-production-shell"
    config = json.loads((shell / "shell-config.json").read_bytes())
    if config.get("schemaVersion") != 1 or config.get("mode") != "candidate":
        raise ValueError("Candidate shell config required")
    runtime = PurePosixPath(config.get("runtimeBase") or "")
    if not runtime.parts or runtime.is_absolute() or ".." in runtime.parts:
        raise ValueError("Runtime path is unsafe")
    if not (site / runtime / "assets/v9/runtime-engine.js").is_file():
        raise ValueError("Built runtime required")
    historical_registry = json.loads((site / runtime / "data/v9/source-registry.json").read_bytes())
    tesla_sources = [row for row in historical_registry.get("sources", []) if row.get("id") == "tesla-global"]
    if (len(tesla_sources) != 1 or tesla_sources[0].get("adapter") != "tesla-json" or
            tesla_sources[0].get("path") != "data/tesla_stations.json" or
            tesla_sources[0].get("active") is not True):
        raise ValueError("Historical Tesla import contract missing")
    tesla_path = site / runtime / tesla_sources[0]["path"]
    if not tesla_path.is_file():
        raise ValueError("Historical Tesla import file missing")
    tesla_bytes = tesla_path.read_bytes()
    manifest = json.loads((site / "manifest.json").read_bytes())
    manifest_rows = [row for row in manifest.get("files", [])
                     if row.get("path") == (runtime / tesla_sources[0]["path"]).as_posix()]
    if (len(manifest_rows) != 1 or manifest_rows[0].get("bytes") != len(tesla_bytes) or
            manifest_rows[0].get("sha256") != digest(tesla_bytes)):
        raise ValueError("Historical Tesla import SHA mismatch")
    mac_proof = None
    if tesla_mac is not None or tesla_sha256 is not None:
        if tesla_mac is None or not re.fullmatch(r"[a-f0-9]{64}", tesla_sha256 or ""):
            raise ValueError("Renewed Tesla catalogue requires its pinned SHA")
        mac_proof, catalogue = verify_tesla_mac(tesla_mac)
        tesla_bytes = catalogue.read_bytes()
        if mac_proof["catalogueSha256"] != tesla_sha256 or digest(tesla_bytes) != tesla_sha256:
            raise ValueError("Renewed Tesla catalogue SHA mismatch")
    index = check_candidate(candidate)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tcc-v9-isolated-", dir=destination.parent) as tmp:
        stage = Path(tmp) / "site"
        shutil.copytree(site, stage, copy_function=copy_preview_file)
        if mac_proof:
            (stage / runtime / tesla_sources[0]["path"]).write_bytes(tesla_bytes)
            mirror = stage / tesla_sources[0]["path"]
            if mirror.exists():
                mirror.write_bytes(tesla_bytes)
            config["teslaCountryDates"] = mac_proof["countryDates"]
            config["teslaCatalogueCommit"] = mac_proof["catalogueCommit"]
        if fx_bytes is not None:
            (stage / "data/exchange_rates.json").write_bytes(fx_bytes)
            config["fxArtifactSha256"] = fx_sha256
            # Keep the source snapshot manifest consistent for this replaced input.
            for row in manifest.get("files", []):
                if row.get("path") == "data/exchange_rates.json":
                    row.update(bytes=len(fx_bytes), sha256=fx_sha256)
            (stage / "manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")
        # Build inputs are retained in the immutable source bundle, not served
        # to preview visitors. The runtime keeps its own required data files.
        if (stage / "snapshot-inputs").is_dir():
            shutil.rmtree(stage / "snapshot-inputs")
        if (stage / "prepared-v9").is_dir():
            shutil.rmtree(stage / "prepared-v9")
        # Candidate mode uses only pinned canonical offers. Keep legacy runtime
        # scripts for the shell, but do not serve their older offer catalogs.
        for historical_offers in (stage / runtime / "data/v9").glob("*-offers.json"):
            historical_offers.unlink()
        shutil.copytree(candidate, stage / "prepared-v9", copy_function=copy_preview_file)
        assets = stage / runtime / "assets/v9"
        projection = stage / "g66-preview"
        if projection.exists():
            shutil.rmtree(projection)
        config.pop("g66DescriptorSha256", None)
        if g66_engine:
            raw = (g66_engine / "descriptor.json").read_bytes()
            descriptor = json.loads(raw)
            expected = {"bindings.bin", "calculator.zip", "pyodide-lock.json", "pyodide.asm.js",
                        "pyodide.asm.wasm", "pyodide.js", "python_stdlib.zip", "rates.bin",
                        "runner.js", "tariff-engine.js", "worker.js"}
            files = descriptor["files"]
            if set(files) - {"LICENSE", "LICENSE.md", "LICENSE-CPython"} != expected:
                raise ValueError("Unexpected Electroverse runtime files")
            national = next(r for r in index["sources"] if r["source"] == "FR:irve_static")
            if descriptor["bundleId"] != index["bundleId"] or descriptor["catalogueSha256"] != national["sourceSha256"]:
                raise ValueError("Electroverse generation differs from the signed catalogue")
            projection.mkdir()
            for name, sha in files.items():
                src = g66_engine / name
                if src.is_symlink() or digest(src.read_bytes()) != sha:
                    raise ValueError("Electroverse file integrity: " + name)
                copy_preview_file(src, projection / name)
            (projection / "descriptor.json").write_bytes(raw)
            config["g66DescriptorSha256"] = digest(raw)

        for source, target in (
            ("runtime-owned/assets/v9/adapters/canonical-v9.js", "adapters/canonical-v9.js"),
            ("runtime-owned/assets/v9/preproduction-candidate-loader.js", "preproduction-candidate-loader.js"),
            ("runtime-owned/assets/v9/data-engine.js", "data-engine.js"),
            ("runtime-owned/assets/v9/g66-preview.js", "g66-preview.js"),
            ("runtime-owned/assets/v9/runtime-engine.js", "runtime-engine.js"),
            ("runtime-owned/assets/v9/charge-model-engine.js", "charge-model-engine.js"),
            ("runtime-owned/assets/v9/session-planner-engine.js", "session-planner-engine.js"),
            ("runtime-owned/assets/v9/offer-engine.js", "offer-engine.js"),
            ("runtime-overrides/assets/v9/pricing-engine.js", "pricing-engine.js"),
            ("runtime-overrides/assets/v9/session-engine.js", "session-engine.js"),
            ("runtime-overrides/assets/v9/map-price-engine.js", "map-price-engine.js"),
            ("runtime-overrides/assets/v9/adapters/uk-open-feeds.js", "adapters/uk-open-feeds.js"),
            ("runtime-overrides/assets/v9/adapters/tesla-json.js", "adapters/tesla-json.js"),
        ):
            output = assets / target
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / source, output)
        shell_html = (ROOT / "v9-production-shell/index.html").read_text(encoding="utf-8")
        fallback = "const CONTROL_FALLBACK='../';"
        if shell_html.count(fallback) != 1:
            raise ValueError("Candidate shell fail-closed contract missing")
        (stage / "v9-production-shell/index.html").write_text(
            shell_html.replace(fallback, "const CONTROL_FALLBACK=null;"), encoding="utf-8"
        )
        shutil.copy2(ROOT / "v9-production-shell/bridge.js", stage / "v9-production-shell/bridge.js")
        policy_raw = (json.dumps(national_policy(candidate, index), sort_keys=True, separators=(",", ":")) + "\n").encode()
        (stage / "v9-production-shell/national-catalogue-policy.json").write_bytes(policy_raw)
        config.update({
            "preproductionCandidateBase": "../prepared-v9",
            "nationalPolicySha256": digest(policy_raw),
            "preproductionIsolated": True,
            "preparedBundleId": index["bundleId"],
            "preparedIndexSha256": digest((candidate / "index.json").read_bytes()),
            "teslaArtifactSha256": digest(tesla_bytes),
            "engineScopeCountries": sorted({entry["source"][:2] for entry in index["sources"]}),
            "fallback": "fail-closed",
        })
        (stage / "v9-production-shell/shell-config.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        # The preview hostname opens V9 directly. This changes only the copy in
        # the isolated package, never the source snapshot or the public site.
        (stage / "index.html").write_text(
            '<!doctype html><html lang="fr"><meta charset="utf-8">'
            '<meta name="robots" content="noindex,nofollow">'
            '<meta http-equiv="refresh" content="0;url=./v9-production-shell/">'
            '<title>TCC V9 — Préproduction</title>'
            '<a href="./v9-production-shell/">Ouvrir TCC V9</a></html>\n',
            encoding="utf-8",
        )
        (stage / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
        (stage / "_headers").write_text("/*\n  X-Robots-Tag: noindex, nofollow\n", encoding="utf-8")
        write_preview_manifest(stage, site, index["bundleId"])
        verify_preview_manifest(stage, index["bundleId"])
        stage.rename(destination)
    return {"status": "packaged_preview_only", "output": str(destination), 
            "countries": config["engineScopeCountries"],"sourceCount": len(index["sources"]),
            "candidateStatus": index["status"],"notPublished": True}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, required=True, help="Existing BUILT TCC shell directory")
    parser.add_argument("--prepared", type=Path, required=True, help="Isolated prepared data/index.json directory")
    parser.add_argument("--out", type=Path, required=True, help="NEW directory OUTSIDE Production checkout")
    parser.add_argument("--fx", type=Path)
    parser.add_argument("--fx-sha256")
    parser.add_argument("--tesla-mac", type=Path)
    parser.add_argument("--tesla-sha256")
    parser.add_argument("--g66-engine", type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.site, args.prepared, args.out, args.fx, args.fx_sha256, tesla_mac=args.tesla_mac, tesla_sha256=args.tesla_sha256, g66_engine=args.g66_engine), ensure_ascii=False))


if __name__ == "__main__":
    main()
