"""Prepare an isolated Spain-only delta from an exact, successful Data Lab REVE run."""
import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess
import zipfile

from reve_partial_runtime import exact_overlay, historical_bindings, verify_checkpoint, FILES, NAME, sha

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


def decode_checkpoint(meta, archive):
    blobs, receipt = verify_checkpoint(archive, meta)
    return (receipt,
            json.loads(gzip.decompress(blobs[FILES[0]])),
            json.loads(gzip.decompress(blobs[FILES[1]])))


def filter_open_history(bridge, observations):
    """Reject candidate identities contradicted anywhere in verified newer history."""
    clean = dict(bridge)
    for tariffs, statuses in observations:
        forward, reverse = {}, {}
        internal_counts = {}
        for row in tariffs.values():
            internal = row.get("evse_id")
            internal_counts[internal] = internal_counts.get(internal, 0) + 1
        for row in statuses.values():
            internal, national = row.get("id"), row.get("evse_id")
            if internal and national:
                forward.setdefault(internal,set()).add(national)
                reverse.setdefault(national,set()).add(internal)
        for k, (internal, national, profile) in list(clean.items()):
            row = tariffs.get(k)
            if (forward.get(internal,{national}) != {national}
                    or reverse.get(national,{internal}) != {internal}
                    or internal_counts.get(internal,0) > 1
                    or (row is not None and
                        {f:v for f,v in row.items() if f not in {"tariffs","last_tariff_updated"}} != profile)):
                clean.pop(k)
    return clean


def renewable_bridge(marker, current, *, maximum_hops=4, fetch=None):
    """Follow exact main-branch parent receipts; unverifiable ancestry is not a fallback."""
    if not marker or type(marker.get("runId")) is not int or type(marker.get("artifactId")) is not int:
        return {}, []
    wanted_run, wanted_gen = marker["runId"], marker.get("generation")
    if not isinstance(wanted_gen,str) or not IDENTITY.fullmatch(wanted_gen):
        return {}, []
    fetch = fetch or archived_run
    newer = []
    node = current
    for _ in range(maximum_hops):
        run, gen = node.get("parentRunId"), node.get("parentGeneration")
        if (type(run) is not int or not wanted_run <= run < node["runId"]
                or not isinstance(gen,str) or not IDENTITY.fullmatch(gen)):
            break
        exact = fetch(run)
        if exact is None:
            break
        prior, artifact_id, tariffs, statuses = exact
        if prior.get("runId") != run or prior.get("generation") != gen:
            break
        if run == wanted_run:
            if gen != wanted_gen or artifact_id != marker["artifactId"]:
                break
            return historical_bindings(tariffs,statuses), newer
        newer.append((tariffs,statuses))
        node = prior
    return {}, newer


def archived_run(run_id):
    """Return only exact successful main-run archive bytes and observations."""
    try:
        proof = prove_run(run_id)
        if not proof:
            return None
        _, meta = proof
        receipt, tariffs, statuses = decode_checkpoint(meta, api(f"actions/artifacts/{meta['id']}/zip"))
        return receipt, meta["id"], tariffs, statuses
    except (OSError, EOFError, KeyError, TypeError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile):
        return None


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
    current, current_tariffs, current_statuses = decode_checkpoint(artifact, archive)
    primary = build_identity_bridge() if run_id > 49677624425 else {}
    renewable, recent = renewable_bridge(prior_marker, current)
    # No old candidate can conceal contradictions observed on the verified
    # lineage; if the two donor sources disagree, treat that identity as unsafe.
    combined = dict(primary)
    conflicts = {k for k in primary.keys() & renewable.keys() if primary[k] != renewable[k]}
    combined.update(renewable)
    for key in conflicts:
        combined.pop(key,None)
    combined = filter_open_history(combined, [*recent, (current_tariffs,current_statuses)])
    delta, receipt = exact_overlay(local, archive, artifact, run_id=run_id, head=run["head_sha"],
                                   artifact_id=artifact["id"], generation=generation, bridge=combined)
    receipt["renewableIdentityReference"] = bool(renewable)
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
