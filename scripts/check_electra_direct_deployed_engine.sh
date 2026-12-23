#!/usr/bin/env bash
# Exact deployed runtime bytes for the independently requalified direct scope.
# No source endpoint calls, and no shell version relabel.
set -euo pipefail
site=https://yass3705.github.io/tesla-charge-companion-production
running="$1"
runtime=$(jq -er .runtimeBase <<<"$running")
[[ "$runtime" =~ ^[a-zA-Z0-9_-]+$ ]]
for pair in   runtime-overrides:pricing-engine.js   runtime-overrides:session-engine.js   runtime-owned:offer-engine.js   runtime-owned:session-planner-engine.js   runtime-owned:charge-model-engine.js   runtime-owned:station-score-engine.js   runtime-overrides:data-engine.js   runtime-overrides:adapters/direct-offers.js   runtime-overrides:adapters/national-compact.js; do
  folder=${pair%:*}; name=${pair#*:}
  expected=$(sha256sum "$folder/assets/v9/$name" | cut -d' ' -f1)
  observed=$(curl -fsS --max-time 25 "$site/$runtime/assets/v9/$name" | sha256sum | cut -d' ' -f1)
  [[ "$observed" == "$expected" ]] || { echo "::error::Actual deployed $name differs from verified module"; exit 1; }
  printf 'Actual deployed %s sha256:%s\n' "$name" "$observed"
done
