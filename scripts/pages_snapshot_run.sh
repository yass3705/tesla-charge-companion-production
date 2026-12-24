#!/usr/bin/env bash
# The guarded deploy publishes the snapshot produced by its verified preparation.
set -euo pipefail
run=$1
[[ "$run" =~ ^[0-9]+$ ]]
metadata=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run")
path=$(jq -er .path <<< "$metadata")
if [[ "$path" == ".github/workflows/deploy-verified-tcc-handoff.yml" ]]; then
  snapshot=$(python3 "$(dirname "$0")/check_published_pages.py" --resolve-exact-deployment "$run")
  [[ "$snapshot" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}-r([0-9]+)$ ]]
  run=${BASH_REMATCH[1]}
elif [[ "$path" == ".github/workflows/electra-direct-exact-shell-deploy.yml" ]]; then
  snapshot=$(python3 "$(dirname "$0")/tcc_shell_only_release.py" --expected-deploy "$run" --snapshot-only)
  [[ "$snapshot" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}-r([0-9]+)$ ]]
  run=${BASH_REMATCH[1]}
elif [[ "$path" == ".github/workflows/deploy-exact-reve-ui-handoff.yml" ]]; then
  title=$(jq -r .display_title <<< "$metadata")
  [[ "$title" =~ ^Guarded\ Pages\ handoff\ from\ ([0-9]+)$ ]]
  run=${BASH_REMATCH[1]}
fi
printf '%s\n' "$run"
