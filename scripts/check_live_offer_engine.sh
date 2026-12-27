#!/usr/bin/env bash
# Copy the engine files the site really serves into $1 and print its public data engine.
# The offer files are then evaluated by these exact files, whatever this checkout contains.
set -euo pipefail
site=https://yass3705.github.io/tesla-charge-companion-production
dest="$1"
running=$(curl -fsS --retry 2 --max-time 25 "$site/v9-production-shell/shell-config.json")
engine=$(jq -er .publicDataEngine <<<"$running")
runtime=$(jq -er .runtimeBase <<<"$running")
[[ "$engine" =~ ^[a-f0-9]{64}$ && "$runtime" =~ ^[a-zA-Z0-9_-]+$ ]]
mkdir -p "$dest/adapters"
for file in adapters/direct-offers.js data-engine.js pricing-engine.js offer-engine.js session-engine.js; do
  curl -fsS --retry 2 --max-time 25 "$site/$runtime/assets/v9/$file" > "$dest/$file"
  test -s "$dest/$file"
done
echo "$engine"
