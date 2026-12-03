"""Receive the latest independently qualified Electric 55 collection for a private snapshot."""
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile

from import_v9_electric55 import integrate, reviewed_data, SOURCE
from package_v9_preproduction_map import digest, manifest_bytes
from receive_v9_scheduled_handoff import api, REPOSITORY, WORKFLOW_ID


def receive(base, output):
    name = "tcc-v9-collection-FR_electric55_chain"
    artifacts = json.loads(api(f"actions/artifacts?name={name}&per_page=30"))["artifacts"]
    for row in artifacts:
        origin = row["workflow_run"]
        if row["expired"] or origin["head_branch"] != "main":
            continue
        endpoint = f"actions/runs/{origin['id']}"
        run = json.loads(api(endpoint))
        if (run["status"] != "completed" or run["event"] != "schedule" or run["workflow_id"] != WORKFLOW_ID
                or run["head_sha"] != origin["head_sha"] or run["head_repository"]["full_name"] != REPOSITORY):
            continue
        listing = json.loads(api(f"{endpoint}/attempts/{run['run_attempt']}/jobs?per_page=100"))
        if listing["total_count"] != len(listing["jobs"]):
            raise ValueError("Incomplete Electric 55 producer listing")
        providers = [job for job in listing["jobs"] if job["name"] == "electric55-renewal"
                     and job["conclusion"] == "success" and job["started_at"] <= row["created_at"] <= job["completed_at"]]
        if len(providers) != 1:
            continue
        archive = api(f"actions/artifacts/{row['id']}/zip")
        zip_sha = digest(archive)
        if len(archive) != row["size_in_bytes"] or row["digest"] != "sha256:"+zip_sha:
            raise ValueError("Electric 55 producer archive mismatch")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"artifact.zip"
            path.write_bytes(archive)
            with ZipFile(path) as zipped:
                source, = json.loads(zipped.read("manifest.json"))["sources"]
            if source["source"] != SOURCE:
                raise ValueError("Wrong producer source")
            receipt = {"sourceId":SOURCE,"technicalValidation":"PASS","jobConclusion":"success",
                       "artifactZipSha256":zip_sha,"artifactSetSha256":source["artifact_set_sha256"],
                       "runId":run["id"],"artifactId":row["id"],"files":source["files"]}
            active = next((entry for entry in json.loads((base/"manifest.json").read_bytes())["sources"]
                           if entry["source"] == SOURCE),None)
            if active and active["sourceArtifactSha256"] == receipt["artifactSetSha256"]:
                return {"bundleId":base.name,"status":"identical","runId":run["id"],"artifactId":row["id"]}
            payload = reviewed_data(path,receipt)
            receipt["scopeCounts"] = payload["stats"]
            document = Path(tmp)/"receipt.json"
            document.write_bytes(manifest_bytes(receipt))
            return integrate(base,path,document,output,renew_existing=True)
    return {"bundleId":base.name,"status":"preserved_last_good_no_qualified_run"}
