#!/usr/bin/env bash
# Publish a verified dataset to a fixed branch, keeping Pages code approval separate.
set -euo pipefail

data_directory=$(realpath "$1")
branch=v9-public-data
repository="https://github.com/${GITHUB_REPOSITORY}.git"
[[ "$GITHUB_REPOSITORY" == yass3705/tesla-charge-companion-production && "$GITHUB_REF" == refs/heads/main ]]
export GIT_CONFIG_COUNT=1
export GIT_CONFIG_KEY_0=credential.helper
export GIT_CONFIG_VALUE_0='!gh auth git-credential'
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git -C "$work" init --quiet -b "$branch"
git -C "$work" config user.name 'github-actions[bot]'
git -C "$work" config user.email '41898282+github-actions[bot]@users.noreply.github.com'
if git -C "$work" ls-remote --exit-code "$repository" "refs/heads/$branch" >/dev/null; then
  git -C "$work" fetch --quiet --depth=1 "$repository" "refs/heads/$branch"
  git -C "$work" reset --quiet --hard FETCH_HEAD
elif [[ $? != 2 ]]; then
  exit 1
fi
python3 - "$work" "$data_directory" <<'PY'
import json
import shutil
import sys
from pathlib import Path

target, source = map(Path, sys.argv[1:])
manifest = json.loads((source / "data-manifest.json").read_bytes())
previous = target / "data-manifest.json"
if previous.exists():
    old = json.loads(previous.read_bytes())
    if manifest["files"] == old["files"] and manifest["engine"] == old["engine"]:
        sys.exit(0)
    for name in old["files"]:
        if name not in manifest["files"]:
            (target / name).unlink(missing_ok=True)
for path in (*manifest["files"], "data-manifest.json"):
    destination = target / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / path, destination)
PY
git -C "$work" add -A
if git -C "$work" diff --cached --quiet; then
  exit 0
fi
git -C "$work" commit --quiet -m "Update verified TCC V9 public data from run ${GITHUB_RUN_ID}"
revision=$(git -C "$work" rev-parse HEAD)
digest=$(sha256sum "$work/data-manifest.json" | cut -d ' ' -f1)
printf '{"schemaVersion":1,"revision":"%s","manifestSha256":"%s"}\n' "$revision" "$digest" > "$work/current.json"
git -C "$work" add current.json
git -C "$work" commit --quiet -m "Select verified data from run ${GITHUB_RUN_ID}"
git -C "$work" push "$repository" "HEAD:refs/heads/$branch"
