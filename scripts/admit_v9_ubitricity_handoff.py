"""Replay the exact UK raw + compiled connector pair bound to a scheduled operator receipt."""
import argparse
import gzip
import json
import tempfile
from datetime import datetime
import zipfile
from pathlib import Path

from import_v9_bundle import verify
from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes


def compose(base, generation, archive_path, archive_digest, destination):
    base, generation, destination = (v.resolve() for v in (base,generation,destination))
    if ROOT in (destination,*destination.parents) or base in (destination,*destination.parents):
        raise ValueError("Isolated private output required")
    meta = (generation/"manifest.json").read_bytes()
    if digest(meta) != generation.name or digest(archive_path.read_bytes()) != archive_digest:
        raise ValueError("Generation or acquisition ZIP hash mismatch")
    entry = json.loads(meta)["operators"]["ubitricity"]
    wire = (generation/entry["path"]).read_bytes()
    if digest(wire) != entry["sha256"]:
        raise ValueError("Invalid operator envelope")
    component, = [c for c in json.loads(gzip.decompress(wire))["components"] if c["role"]=="uk_pcpr_verified_historical"]
    rx = component["provenance"]["renewalReceipt"]
    with zipfile.ZipFile(archive_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        row, = manifest["sources"]
        if (manifest["status"]!="complete" or row["status"]!="ok" or row["source"]!=rx["source"] or
                row["artifact_set_sha256"]!=rx["artifactSetSha256"]):
            raise ValueError("Collector receipt mismatch")
        parts = {}
        for member in row["files"]:
            prefix = "objects/"+row["source"].replace(":","_")+"/"+row["artifact_set_sha256"]+"/"
            raw = archive.read(prefix+member["path"])
            if digest(raw)!=member["sha256"] or len(raw)!=member["bytes"]:
                raise ValueError("Collector file hash or size mismatch")
            parts[member["path"]]=raw
    diagnostics_path = "reports/uk/ubitricity-pcpr-validation-latest.json"
    validator = json.loads(parts[diagnostics_path]) if diagnostics_path in parts else None
    raw, compiled = (parts["data/national/"+n] for n in ("uk_ubitricity_pcpr.json.gz","uk_ubitricity_v9.json.gz"))
    if digest(compiled)!=rx["sha256"] or json.loads(gzip.decompress(compiled))!=component["payload"]:
        raise ValueError("Mixed operator and acquisition generations")
    from scripts.build_v9_archived_ubitricity_uk import restore, normalize_uk_ocpi_pair
    payload = json.loads(gzip.decompress(raw))
    source = "GB:ubitricity_pcpr_direct"
    canonical = normalize_uk_ocpi_pair(payload, artifact_sha256=digest(raw), source_id=source)
    out, proof = restore(canonical, payload, component["payload"], digest(raw), digest(compiled))
    if validator is not None:
        if (validator["collectedAt"] != payload["collectedAt"]
                or validator["pricedConnectors"] != proof["compiledOffersRestored"]
                or not isinstance(validator.get("rejectedTariffs"),dict)):
            raise ValueError("Ubitricity validation report differs from the verified connector replay")
        proof["producerDiagnostics"] = {
            "sha256":digest(parts[diagnostics_path]),
            "rejectedTariffs":validator["rejectedTariffs"],
            "exclusionReasons":validator.get("exclusionReasons",{}),
        }
    body = manifest_bytes(out)
    del canonical, out, payload, parts, component
    destination.mkdir(parents=True,exist_ok=True)
    record = verify(base)
    if not any(row["source"]==source for row in record["sources"]):
        raise ValueError("Last-good UK route missing")
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        stage = Path(tmp)/"candidate"
        stage.mkdir()
        for row in record["sources"]:
            dst = stage/row["path"]
            if row["source"] == source:
                old = json.loads((base/row["path"]).read_bytes())["source"]["generatedAt"]
                parse = lambda t: datetime.fromisoformat(t.replace("Z","+00:00"))
                if parse(old)>parse(proof["source"]["generatedAt"]):
                    raise ValueError("Stale UK connector generation")
                dst.write_bytes(body)
                row.update(sha256=digest(body),sourceArtifactSha256=proof["source"]["artifactSha256"])
            else:
                copy_preview_file(base/row["path"],dst)
        raw_manifest = manifest_bytes(record)
        (stage/"manifest.json").write_bytes(raw_manifest)
        pinned = stage.rename(Path(tmp)/digest(raw_manifest))
        verify(pinned)
        target = destination/pinned.name
        if target.exists():
            verify(target)
        else:
            pinned.rename(target)
    return {"bundle":target.name,"previous":base.name,"generation":generation.name,"qualified":[source],
            "run":rx["runId"],"artifact":rx["artifactId"],"zipSha256":archive_digest,"replay":proof}


def receive_and_compose(base, generation, destination):
    from receive_v9_scheduled_handoff import api, REPOSITORY, WORKFLOW_ID
    manifest = (generation/"manifest.json").read_bytes()
    if digest(manifest) != generation.name:
        raise ValueError("Invalid reference generation")
    reference = json.loads(manifest)["operators"]["ubitricity"]
    body = (generation/reference["path"]).read_bytes()
    if digest(body) != reference["sha256"]:
        raise ValueError("Invalid UK operator input")
    component, = [c for c in json.loads(gzip.decompress(body))["components"] if c["role"]=="uk_pcpr_verified_historical"]
    receipt = component["provenance"]["renewalReceipt"]
    run = json.loads(api(f"actions/runs/{receipt['runId']}"))
    artifact = json.loads(api(f"actions/artifacts/{receipt['artifactId']}"))
    if (run["repository"]["full_name"]!=REPOSITORY or run["head_branch"]!="main" or run["event"]!="schedule"
            or run["workflow_id"]!=WORKFLOW_ID or run["status"]!="completed" or run["id"]!=receipt["runId"]
            or artifact["workflow_run"]["id"]!=run["id"] or artifact["workflow_run"]["head_sha"]!=run["head_sha"]
            or artifact["expired"] or not artifact["digest"].startswith("sha256:")):
        raise ValueError("Missing or incompatible scheduled UK acquisition")
    jobs = []
    for page in range(1,21):
        response = json.loads(api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100&page={page}"))
        jobs.extend(response["jobs"])
        if len(jobs)>=response["total_count"]:
            break
    producers = [j for j in jobs if j["name"].startswith("restored-national-direct (GB:ubitricity_pcpr, GB_ubitricity_pcpr,")
                 and j["conclusion"]=="success" and j["completed_at"]==receipt["jobCompletedAt"]
                 and j["started_at"]<=artifact["created_at"]<=j["completed_at"]]
    if len(producers)!=1 or artifact["name"]!="tcc-v9-collection-GB_ubitricity_pcpr":
        raise ValueError("Unverified Ubitricity producing job")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"source.zip"
        path.write_bytes(api(f"actions/artifacts/{artifact['id']}/zip"))
        if path.stat().st_size != artifact["size_in_bytes"]:
            raise ValueError("Truncated acquisition ZIP")
        return compose(base,generation,path,artifact["digest"].removeprefix("sha256:"),destination)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("base","generation","archive-path","destination"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--archive-digest",required=True)
    print(json.dumps(compose(**vars(parser.parse_args())),indent=2))
