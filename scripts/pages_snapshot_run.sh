#!/usr/bin/env bash
# The guarded deploy publishes the snapshot produced by its verified preparation.
set -euo pipefail
run=$1
[[ "$run" =~ ^[0-9]+$ ]]
metadata=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run")
if [[ $(jq -r .path <<< "$metadata") == ".github/workflows/deploy-exact-reve-ui-handoff.yml" ]]; then
  title=$(jq -r .display_title <<< "$metadata")
  [[ "$title" =~ ^Guarded\ Pages\ handoff\ from\ ([0-9]+)$ ]]
  run=${BASH_REMATCH[1]}
fi
printf '%s\n' "$run"
