"""Prepare an isolated Spain-only delta from an exact, successful Data Lab REVE run."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from reve_partial_runtime import exact_overlay, NAME, sha

REPO = "yass3705/tesla-charge-companion-data-lab"
WORKFLOW = 425938005
TITLE = "V9 REVE bounded stream"
PREFIX = "runtime/data/v9/spain-reve-offers/"
IDENTITY = re.compile(r"[a-f0-9]{64}")


def api(path):
    return subprocess.check_output(["gh", "api", "--method", "GET", f"repos/{REPO}/{path}"], timeout=90)


def document(path):
    return json.loads(api(path))


def select_run():
    result = document(f"actions/workflows/{WORKFLOW}/runs?branch=main&status=completed&per_page=50")
    return next((r["id"] for r in result["workflow_runs"] if r["display_title"] == TITLE), None)


def prove_run(run_id):
    run = document(f"actions/runs/{run_id}")
    if ((run["id"], run["workflow_id"], run["run_attempt"], run["status"], run["head_branch"],
         run["repository"]["full_name"], run["head_repository"]["full_name"], run["display_title"]) !=
            (run_id, WORKFLOW, 1, "completed", "main", REPO, REPO, TITLE)
            or run["event"] not in {"workflow_dispatch", "schedule"} or not re.fullmatch(r"[a-f0-9]{40}", run["head_sha"])):
        raise ValueError("Untrusted REVE run origin")
    jobs = document(f"actions/runs/{run_id}/attempts/1/jobs?per_page=100")
    reveal = [j for j in jobs["jobs"] if j["name"] == "reve"]
    if jobs["total_count"] != len(jobs["jobs"]) or len(reveal) != 1 or reveal[0]["conclusion"] != "success":
        return None
    good_steps = {step["name"] for step in reveal[0]["steps"] if step["conclusion"] == "success"}
    if not {"Advance only verified REVE pages", "Preserve verified generation for resumption"} <= good_steps:
        return None
    archives = document(f"actions/runs/{run_id}/artifacts?per_page=100")
    matches = [a for a in archives["artifacts"] if a["name"] == NAME and a["expired"] is False]
    if archives["total_count"] != len(archives["artifacts"]) or len(matches) != 1:
        return None
    artifact = matches[0]
    if (artifact["workflow_run"]["head_sha"] != run["head_sha"] or not 1 <= artifact["size_in_bytes"] <= 16*1024*1024):
        raise ValueError("Invalid REVE artifact mount")
    return run, artifact


def prepare(base, target, run_id):
    import io, zipfile
    pointer = json.loads((base / "current.json").read_bytes())
    original = (base / "data-manifest.json").read_bytes()
    if pointer["manifestSha256"] != sha(original):
        raise ValueError("Public base manifest checksum mismatch")
    manifest = json.loads(original)
    proofs = prove_run(run_id)
    if proofs is None:
        return {"state":"no_verified_batch"}
    run, artifact = proofs
    prior_marker = manifest.get("reveOverlay") or {}
    if int(prior_marker.get("runId") or 0) >= run_id:
        return {"state":"already_processed"}
    files = manifest["files"]
    local = base / PREFIX
    expected = {p[len(PREFIX):]: h for p,h in files.items() if p.startswith(PREFIX)}
    if set(expected) != {p.name for p in local.iterdir() if p.is_file()} or not all(
            sha((local / p).read_bytes()) == digest for p,digest in expected.items()):
        raise ValueError("Live Spain assets mismatch")
    archive = api(f"actions/artifacts/{artifact['id']}/zip")
    if len(archive) != artifact["size_in_bytes"] or "sha256:"+sha(archive) != artifact["digest"]:
        raise ValueError("REVE artifact digest differs")
    with zipfile.ZipFile(io.BytesIO(archive)) as zip_file:
        if zip_file.getinfo("current.json").file_size > 8192:
            raise ValueError("REVE pointer too large")
        generation = json.loads(zip_file.read("current.json"))["generation"]
    if not IDENTITY.fullmatch(generation):
        raise ValueError("REVE generation format differs")
    delta, receipt = exact_overlay(local, archive, artifact, run_id=run_id, head=run["head_sha"],
                                   artifact_id=artifact["id"], generation=generation)
    if not delta:
        return receipt
    if not delta.keys() <= expected.keys():
        raise ValueError("REVE delta exceeded live Spain assets")
    for name, body in delta.items():
        dest = target / PREFIX / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        files[PREFIX + name] = sha(body)
    manifest["reveOverlay"] = {key:receipt[key] for key in ("runId","artifactId","generation")}
    (target/"data-manifest.json").write_text(json.dumps(manifest,sort_keys=True,separators=(",",":"))+"\n")
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--run-id", type=int)
    args = p.parse_args()
    run_id = args.run_id or select_run()
    print(json.dumps(prepare(args.base,args.output,run_id) if run_id else {"state":"no_run"}, sort_keys=True))
