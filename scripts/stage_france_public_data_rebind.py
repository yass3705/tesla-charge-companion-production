"""Stage the qualified France rebind in an isolated Git checkout; never pushes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

FR = "snapshot-inputs/FR/irve-source-review.json.gz"
HEX = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")


def sha(body):
    return hashlib.sha256(body).hexdigest()


def stage(root, candidate_path, review_path, expected_tip, candidate_sha):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args])
    if not REV.fullmatch(expected_tip) or not HEX.fullmatch(candidate_sha):
        raise ValueError("Invalid expected tip or manifest digest")
    if git("rev-parse", "HEAD").decode().strip() != expected_tip:
        raise ValueError("Public tip advanced; requalify")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Expected a clean isolated public-data checkout")

    pointer = json.loads(git("show", "HEAD:current.json"))
    rev = pointer["revision"]
    if pointer["schemaVersion"] != 1 or not REV.fullmatch(rev):
        raise ValueError("Invalid current pointer")
    if git("rev-parse", "HEAD^").decode().strip() != rev:
        raise ValueError("Expected the selected data commit as the exact tip parent")
    old_bytes = git("show", rev + ":data-manifest.json")
    if pointer["manifestSha256"] != sha(old_bytes) or old_bytes != git("show", "HEAD:data-manifest.json"):
        raise ValueError("Current manifest differs across the tip and selected revision")
    old = json.loads(old_bytes)
    new_bytes = candidate_path.read_bytes()
    if sha(new_bytes) != candidate_sha:
        raise ValueError("Candidate bytes not qualified")
    new = json.loads(new_bytes)
    metadata = {"engine", "snapshotId", "files"}
    if ({k: v for k, v in old.items() if k not in metadata} !=
            {k: v for k, v in new.items() if k not in metadata} or not old.get("reveOverlay")):
        raise ValueError("Metadata scope exceeded or missing saved REVE generation")
    if not HEX.fullmatch(new["engine"]) or new["engine"] == old["engine"]:
        raise ValueError("Expected the qualified replacement engine")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-r[0-9]+", new["snapshotId"]):
        raise ValueError("Invalid snapshot ID")
    if old["files"].keys() != new["files"].keys() or {
        k for k in old["files"] if old["files"][k] != new["files"][k]
    } != {FR}:
        raise ValueError("Expected exactly one France data difference and no deletion")
    if sha(git("show", "HEAD:" + FR)) != old["files"][FR]:
        raise ValueError("France baseline bytes do not match the previous manifest")
    payload = review_path.read_bytes()
    if sha(payload) != new["files"][FR]:
        raise ValueError("France candidate bytes do not match the qualified manifest")

    for make_path in (root / FR, root / "data-manifest.json", root / "current.json"):
        if not make_path.resolve().is_relative_to(root.resolve()) or make_path.is_symlink():
            raise ValueError("Unexpected destination path")
    (root / FR).write_bytes(payload)
    (root / "data-manifest.json").write_bytes(new_bytes)
    git("add", "--", FR, "data-manifest.json")
    if set(git("diff", "--cached", "--name-only").decode().splitlines()) != {FR, "data-manifest.json"}:
        raise ValueError("Unexpected staged data files")
    git("commit", "-m", "Rebind verified France data to the deployed TCC engine")
    revision = git("rev-parse", "HEAD").decode().strip()
    (root / "current.json").write_text(json.dumps({
        "schemaVersion": 1, "revision": revision, "manifestSha256": candidate_sha,
    }, separators=(",", ":")) + "\n")
    git("add", "--", "current.json")
    if git("diff", "--cached", "--name-only").decode().splitlines() != ["current.json"]:
        raise ValueError("Unexpected staged pointer files")
    git("commit", "-m", "Select verified compatible public data")
    return git("rev-parse", "HEAD").decode().strip()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--public-checkout", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--review", type=Path, required=True)
    p.add_argument("--expected-tip", required=True)
    p.add_argument("--candidate-sha", required=True)
    args = p.parse_args()
    print(stage(args.public_checkout, args.candidate, args.review, args.expected_tip, args.candidate_sha))
