"""Reproject the qualified La Borne Bleue feed without changing the pricing contract."""
from datetime import datetime
import gzip
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile

from import_v9_bundle import verify
from import_v9_reviewed_france import BORNE, NATIONAL, project_borne, reviewed_archive
from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes
from receive_v9_scheduled_handoff import latest_verified_collection


def receive(base, destination):
    destination = destination.resolve()
    if ROOT in (destination,*destination.parents):
        raise ValueError("Isolated output required")
    selected = latest_verified_collection("tcc-v9-collection-FR_labornebleue_direct",
                                          "reviewed-renewal (FR:labornebleue_direct)")
    if selected is None:
        return {"bundle":base.name,"status":"preserved_last_good_no_qualified_run"}
    run, artifact, raw, zip_sha = selected
    manifest = verify(base)
    before, = [r for r in manifest["sources"] if r["source"] == BORNE]
    national, = [r for r in manifest["sources"] if r["source"] == NATIONAL]
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/"collection.zip"
        path.write_bytes(raw)
        with ZipFile(path) as archive:
            source, = json.loads(archive.read("manifest.json"))["sources"]
        proof = {"sourceId":BORNE,"technicalValidation":"PASS","jobConclusion":"success",
                 "artifactZipSha256":zip_sha,"artifactSetSha256":source["artifact_set_sha256"],"files":source["files"]}
        _, member, contents = reviewed_archive(path,proof,BORNE)
        payload = json.loads(gzip.decompress(contents[member]))
    prior = json.loads((base/before["path"]).read_bytes())
    basis = prior["source"]["pricingBasisSha256"]
    result, report = project_borne(payload,json.loads((base/national["path"]).read_bytes()),
                                   national["sha256"],proof["artifactSetSha256"],basis)
    receipt = {"artifactId":artifact["id"],"runId":run["id"],"sha256":zip_sha,"date":result["source"]["generatedAt"]}
    def stamp(doc):
        return datetime.fromisoformat(doc["source"]["generatedAt"].replace("Z","+00:00"))
    if stamp(result) < stamp(prior) or any(result[k] != prior[k] for k in result if k != "source"):
        return {**receipt,"bundle":base.name,"status":"preserved_last_good_requires_scope_or_tariff_review"}
    if result == prior:
        return {**receipt,"bundle":base.name,"status":"identical"}
    content = manifest_bytes(result)
    before.update(sha256=digest(content),sourceArtifactSha256=proof["artifactSetSha256"])
    wire = manifest_bytes(manifest)
    target = destination/digest(wire)
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            stage = Path(tmp)/target.name
            stage.mkdir()
            for row in manifest["sources"]:
                if row["source"] == BORNE:
                    (stage/row["path"]).write_bytes(content)
                else:
                    copy_preview_file(base/row["path"],stage/row["path"])
            (stage/"manifest.json").write_bytes(wire)
            verify(stage)
            stage.rename(target)
    else:
        verify(target)
    return {**receipt,"bundle":target.name,"status":"admitted_equivalent_content",
            "offers":report["offers"],"national":national["sha256"],"pricingBasis":basis}
