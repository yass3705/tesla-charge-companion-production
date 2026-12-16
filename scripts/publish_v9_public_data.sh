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
mode=${2:-full}
expected=${3:-}
[[ "$mode" == full || "$mode" == reve-only ]]
if [[ "$mode" == reve-only ]]; then
  [[ "$expected" =~ ^[0-9a-f]{40}$ ]]
  [[ "$(git -C "$work" rev-parse HEAD)" == "$expected" ]] || {
    echo '::notice::Public data changed before REVE delta publication; retaining current data.'
    exit 0
  }
fi
python3 "$(dirname "$0")/write_v9_public_data.py" "$work" "$data_directory" "$mode"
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
