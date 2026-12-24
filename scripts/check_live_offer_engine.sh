#!/usr/bin/env bash
# The site must serve exactly the engine files of this checkout; prints its public data engine.
set -euo pipefail
site=https://yass3705.github.io/tesla-charge-companion-production
running=$(curl -fsS --retry 2 --max-time 25 "$site/v9-production-shell/shell-config.json")
engine=$(jq -er .publicDataEngine <<<"$running")
runtime=$(jq -er .runtimeBase <<<"$running")
[[ "$engine" =~ ^[a-f0-9]{64}$ && "$runtime" =~ ^[a-zA-Z0-9_-]+$ ]]
for file in "$@"; do
  observed=$(curl -fsS --retry 2 --max-time 25 "$site/$runtime/assets/v9/$file" | sha256sum | cut -d' ' -f1)
  if [[ "$observed" != "$(sha256sum "runtime-overrides/assets/v9/$file" | cut -d' ' -f1)" ]]; then
    echo "::error::Served $file differs from this checkout" >&2; exit 1
  fi
done
echo "$engine"
