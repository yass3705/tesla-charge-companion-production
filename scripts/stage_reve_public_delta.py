"""Prepare an isolated Spain-only delta from an exact, successful Data Lab REVE run."""
import argparse
import gzip
import io
import json
from pathlib import Path
from datetime import datetime
import re
import subprocess
import zipfile

from reve_partial_runtime import exact_overlay, historical_bindings, verify_checkpoint, FILES, NAME, sha

from reve_source_receipt import FOOTER, row_for, matched, update, encode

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
    result = document(f"actions/workflows/{WORKFLOW}/runs?branch=main&status=completed&per_page=100")
    runs = [r for r in result["workflow_runs"] if r["display_title"] == TITLE]
    # While the register is down, its runs bring nothing: the last verified reading stays the one to publish.
    for r in runs[:12]:
        if r["conclusion"] == "success" or prove_run(r["id"]):
            return r["id"]
    return runs[0]["id"] if runs else None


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


def build_identity_bridge():
    """Exact historical #628 identity bridge; unavailable or invalid means no fallback."""
    pin = 16944801680
    try:
        meta = document(f"actions/artifacts/{pin}")
        origin = meta["workflow_run"]
        if (meta["id"], meta["name"], meta["expired"], meta["digest"], origin["id"],
            origin["head_sha"], origin["head_branch"]) != (
                pin, NAME, False, "sha256:8badd57f7d24134f6219763e31ce450e17e3474a3d1cb97ab63558d4a4a38bff",
                49677624425, "c3090f09354ad6b11d41da40a39647fd50b02e0c", "main"):
            return {}
        if not 1 <= meta["size_in_bytes"] <= 16*1024*1024:
            return {}
        blobs, receipt = verify_checkpoint(api(f"actions/artifacts/{pin}/zip"), meta)
        if receipt["generation"] != "8a6628a3f7e695c0ef895b1540bb8d01f9096ed2b5722c9ab31393fe9b9a4939":
            return {}
        return historical_bindings(*(json.loads(gzip.decompress(blobs[name])) for name in FILES[:2]))
    except (OSError, EOFError, KeyError, TypeError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile):
        return {}


def verified_archive(artifact):
    archive = api(f"actions/artifacts/{artifact['id']}/zip")
    if len(archive) != artifact["size_in_bytes"] or "sha256:"+sha(archive) != artifact["digest"]:
        raise ValueError("REVE artifact digest differs")
    with zipfile.ZipFile(io.BytesIO(archive)) as zip_file:
        if zip_file.getinfo("current.json").file_size > 8192:
            raise ValueError("REVE pointer too large")
    blobs, receipt = verify_checkpoint(archive, artifact)
    return archive, blobs, receipt


def verified_wait(blobs, receipt):
    report = json.loads(blobs[FILES[3]])
    if report.get("note") != "Waiting for REVE Retry-After or hourly quota":
        return False
    state = json.loads(blobs[FILES[2]])
    updated = datetime.fromisoformat(state["updatedAt"].replace("Z", "+00:00"))
    deadlines = (state.get("quotaUntil"), state.get("cooldownUntil"))
    if (report.get("stateAfter") != state or report.get("mode") != "collect"
            or report.get("integrationStatus") != "PRE_INTEGRATION_ONLY"
            or report.get("stoppedAfterError") is True
            or report.get("plan") != [] or report.get("requests") != []
            or any(type(report.get(key)) is not int or report[key] != 0
                   for key in ("requestsAttempted", "requestsSucceeded"))
            or state.get("complete") is not False
            or receipt["state"] not in {"partial", "quota"}
            or not any(value and datetime.fromisoformat(value.replace("Z", "+00:00")) > updated
                       for value in deadlines)):
        raise ValueError("Invalid REVE quota wait checkpoint")
    return True


def verified_parent(run, blobs, receipt):
    parent_id, parent_generation = receipt.get("parentRunId"), receipt.get("parentGeneration")
    if (type(parent_id) is not int or not 0 < parent_id < run["id"]
            or not isinstance(parent_generation, str) or not IDENTITY.fullmatch(parent_generation)
            or type(receipt.get("cycleId")) is not int):
        raise ValueError("Invalid REVE wait parent identity")
    proofs = prove_run(parent_id)
    if proofs is None:
        raise ValueError("REVE wait parent archive is unavailable")
    parent, artifact = proofs
    archive, parent_blobs, parent_receipt = verified_archive(artifact)
    if (parent_receipt["generation"] != parent_generation
            or parent_receipt.get("cycleId") != receipt["cycleId"]
            or any(gzip.decompress(blobs[name]) != gzip.decompress(parent_blobs[name])
                   for name in FILES[:2])):
        raise ValueError("REVE wait does not preserve its proved parent data")
    return parent, artifact, archive, parent_blobs, parent_receipt


def prepare(base, target, run_id, *, follow_wait=False):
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
    if int(prior_marker.get("runId") or 0) > run_id:
        return {"state":"already_processed"}
    files = manifest["files"]
    footer_bytes = (base / FOOTER).read_bytes()
    if sha(footer_bytes) != files.get(FOOTER):
        raise ValueError("Invalid live source-renewals digest")
    footer = json.loads(footer_bytes)
    def already_processed(current):
        previous = int(prior_marker.get("runId") or 0)
        return previous > current or (previous == current and matched(row_for(footer), prior_marker))
    if already_processed(run_id):
        return {"state":"already_processed"}
    local = base / PREFIX
    expected = {p[len(PREFIX):]: h for p,h in files.items() if p.startswith(PREFIX)}
    if set(expected) != {p.name for p in local.iterdir() if p.is_file()} or not all(
            sha((local / p).read_bytes()) == digest for p,digest in expected.items()):
        raise ValueError("Live Spain assets mismatch")
    archive, blobs, checkpoint = verified_archive(artifact)
    wait_runs = []
    if follow_wait:
        while verified_wait(blobs, checkpoint):
            if len(wait_runs) == 4:
                raise ValueError("REVE quota wait lineage exceeded the limit")
            wait_runs.append(run_id)
            run, artifact, archive, blobs, checkpoint = verified_parent(run, blobs, checkpoint)
            run_id = run["id"]
            if already_processed(run_id):
                return {"state":"already_processed", "waitRuns":wait_runs}
    generation = checkpoint["generation"]
    delta, receipt = exact_overlay(local, archive, artifact, run_id=run_id, head=run["head_sha"],
                                   artifact_id=artifact["id"], generation=generation,
                                   bridge=build_identity_bridge() if run_id > 49677624425 else None)
    if wait_runs:
        receipt["waitRuns"] = wait_runs
    if int(prior_marker.get("runId") or 0) == run_id and delta:
        raise ValueError("Previously published REVE marker unexpectedly changed offers")
    if not delta.keys() <= expected.keys():
        raise ValueError("REVE delta exceeded live Spain assets")
    for name, body in delta.items():
        dest = target / PREFIX / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        files[PREFIX + name] = sha(body)
    footer_body = encode(update(footer, checkpoint, receipt))
    footer_target = target / FOOTER
    footer_target.parent.mkdir(parents=True, exist_ok=True)
    footer_target.write_bytes(footer_body)
    files[FOOTER] = sha(footer_body)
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
    print(json.dumps(prepare(args.base,args.output,run_id,follow_wait=args.run_id is None) if run_id else {"state":"no_run"}, sort_keys=True))
