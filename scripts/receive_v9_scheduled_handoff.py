#!/usr/bin/env python3
"""Receive one Data Lab scheduled generation into immutable Production staging."""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from download_v9_scheduled_ionity import REPOSITORY, api
from import_v9_operator_handoff import install


WORKFLOW_ID = 425938005
JOBS = {"prepare-import-inputs", "derive-import-candidates", "import-canonical-candidates"}
ARTIFACTS = ("tcc-v9-derived-candidate-state", "tcc-v9-isolated-canonical-imports")
PRODUCERS = dict(zip(ARTIFACTS, ("derive-import-candidates", "import-canonical-candidates")))


def receive(run_id, baseline, output):
    if not run_id.isascii() or not run_id.isdecimal():
        raise ValueError("A numeric GitHub run ID is required")
    endpoint = f"actions/runs/{run_id}"
    run = json.loads(api(endpoint))
    if (run["id"] != int(run_id) or run["repository"]["full_name"] != REPOSITORY
            or run["head_repository"]["full_name"] != REPOSITORY
            or run["head_branch"] != "main" or run["workflow_id"] != WORKFLOW_ID
            or run["path"] != ".github/workflows/v9-scheduled.yml"
            or run["event"] != "schedule" or run["status"] != "completed"):
        raise ValueError("Expected a completed scheduled Data Lab run on main")
    jobs = []
    for page in range(1, 21):
        response = json.loads(api(f"{endpoint}/attempts/{run['run_attempt']}/jobs?per_page=100&page={page}"))
        jobs.extend(response["jobs"])
        if len(jobs) >= response["total_count"]:
            break
    reviewed = {}
    for name in JOBS:
        rows = [job for job in jobs if job["name"] == name]
        if len(rows) != 1 or rows[0]["status"] != "completed" or rows[0]["conclusion"] != "success":
            raise ValueError(f"Data Lab did not complete {name}")
        reviewed[name] = rows[0]
    response = json.loads(api(f"{endpoint}/artifacts?per_page=100"))
    if response["total_count"] != len(response["artifacts"]):
        raise ValueError("Incomplete artifact catalog")
    provenance = {"run": int(run_id), "attempt": run["run_attempt"], "headSha": run["head_sha"], "artifacts": {}}
    with tempfile.TemporaryDirectory() as temporary:
        inputs = []
        for name in ARTIFACTS:
            matches = [row for row in response["artifacts"] if row["name"] == name and not row["expired"]]
            if len(matches) != 1:
                raise ValueError(f"Expected a single complete artifact for {name}")
            row = matches[0]
            origin = row["workflow_run"]
            producer = reviewed[PRODUCERS[name]]
            if ((origin["id"], origin["head_sha"], origin["head_branch"]) != (int(run_id), run["head_sha"], "main")
                    or not producer["started_at"] <= row["created_at"] <= producer["completed_at"]
                    or not row["digest"].startswith("sha256:")):
                raise ValueError(f"Artifact origin or digest mismatch for {name}")
            raw = api(f"actions/artifacts/{row['id']}/zip")
            if len(raw) != row["size_in_bytes"]:
                raise ValueError(f"Artifact download truncated for {name}")
            path = Path(temporary) / f"{row['id']}.zip"
            path.write_bytes(raw)
            digest = row["digest"].removeprefix("sha256:")
            inputs.extend((path, digest))
            provenance["artifacts"][name] = {"id": row["id"], "sha256": digest}
        record = install(output, baseline, *inputs)
    return {"github": provenance, **record}


def latest_verified_collection(name, producer_name):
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
            raise ValueError("Incomplete Scheduled source producer listing")
        providers = [job for job in listing["jobs"] if job["name"] == producer_name
                     and job["conclusion"] == "success" and job["started_at"] <= row["created_at"] <= job["completed_at"]]
        if len(providers) != 1:
            continue
        archive = api(f"actions/artifacts/{row['id']}/zip")
        zip_sha = hashlib.sha256(archive).hexdigest()
        if len(archive) != row["size_in_bytes"] or row["digest"] != "sha256:"+zip_sha:
            raise ValueError("Scheduled source producer archive mismatch")
        return run,row,archive,zip_sha
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(receive(options.run, options.baseline, options.output), indent=2))
