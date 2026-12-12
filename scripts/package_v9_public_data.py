"""Export only manifest-verified JSON used by the public Pages runtime."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path, PurePosixPath

PATH_PATTERN = re.compile(r"[A-Za-z0-9._/-]+")
SITE_DATA = (
    "runtime/data/",
    "snapshot-inputs/",
)
EXCLUDED = (
    "snapshot-inputs/FR/platforms/electroverse-source/",
    "snapshot-inputs/BASELINE/",
)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def include(path):
    return (path == "data/exchange_rates.json" or
            (path.startswith(SITE_DATA) and not path.startswith(EXCLUDED)
             and path.endswith((".json", ".json.gz"))))


def engine_fingerprint(manifest):
    rows = sorted((item["path"], item["sha256"]) for item in manifest["files"]
                  if item["path"] == "v9-production-shell/bridge.js"
                  or (item["path"].startswith("runtime/assets/v9/") and item["path"].endswith(".js")))
    if len(rows) < 2:
        raise ValueError("Missing versioned engine assets")
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def package(site, out):
    manifest = json.loads((site / "manifest.json").read_bytes())
    if manifest["policy"] != "fail-closed":
        raise ValueError("Expected a validated production build")
    out.mkdir(parents=True, exist_ok=False)
    files = {}
    for item in manifest["files"]:
        path = item["path"]
        if not include(path):
            continue
        if not PATH_PATTERN.fullmatch(path) or any(part in ("", ".", "..") for part in path.split("/")) or path in files:
            raise ValueError("Invalid public data path")
        source = site / PurePosixPath(path)
        if (source.is_symlink() or not source.resolve().is_relative_to(site.resolve())
                or source.stat().st_size != item["bytes"] or item["bytes"] >= 100 * 1024 * 1024
                or sha(source) != item["sha256"]):
            raise ValueError("Public data bytes differ from the qualified build")
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        files[path] = item["sha256"]
    for required in ("runtime/data/v9/source-registry.json", "runtime/data/v9/vehicle-profiles.json",
                     "data/exchange_rates.json", "snapshot-inputs/source-renewals.json"):
        if required not in files:
            raise ValueError("Public data is missing " + required)
    catalogue = {"schemaVersion": 1, "snapshotId": manifest["snapshotId"],
                 "engine": engine_fingerprint(manifest), "files": files}
    (out / "data-manifest.json").write_text(json.dumps(catalogue, sort_keys=True, separators=(",", ":")) + "\n")
    return catalogue


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    package(args.site, args.out)
