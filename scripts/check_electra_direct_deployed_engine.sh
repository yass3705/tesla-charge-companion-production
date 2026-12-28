#!/usr/bin/env bash
# Verify actual deployed bytes against the exact served manifest and its
# recomputed engine identity. Runtime modules, not a newer repository
# override, are the proof for this shell-only admission.
set -euo pipefail
site=https://yass3705.github.io/tesla-charge-companion-production
running="$1"
dest="$2"
runtime=$(jq -er .runtimeBase <<<"$running")
[[ "$runtime" == runtime ]]
engine=$(jq -er .publicDataEngine <<<"$running")
[[ "$engine" =~ ^[a-f0-9]{64}$ ]]
mkdir -p "$dest"
curl -fsS --max-time 25 "$site/manifest.json" > "$dest/manifest.json"
python3 - "$dest/manifest.json" "$engine" <<'PY'
import json,sys
sys.path.insert(0,"scripts")
from package_v9_public_data import engine_fingerprint
m=json.load(open(sys.argv[1]))
assert m["policy"]=="fail-closed" and engine_fingerprint(m)==sys.argv[2]
PY
for name in pricing-engine.js session-engine.js offer-engine.js session-planner-engine.js charge-model-engine.js   station-score-engine.js data-engine.js adapters/direct-offers.js adapters/national-compact.js; do
  expected=$(jq -er --arg path "$runtime/assets/v9/$name" '.files[]|select(.path==$path)|.sha256' "$dest/manifest.json")
  [[ "$expected" =~ ^[a-f0-9]{64}$ ]]
  mkdir -p "$dest/$(dirname "$name")"
  curl -fsS --max-time 25 "$site/$runtime/assets/v9/$name" > "$dest/$name"
  observed=$(sha256sum "$dest/$name" | cut -d' ' -f1)
  [[ "$observed" == "$expected" ]] || { echo "::error::Actual deployed $name differs from verified manifest"; exit 1; }
  printf 'Actual deployed %s sha256:%s\n' "$name" "$observed"
done
# #281's exact Plenitude validated modules must survive this shell-only change.
# Pricing: served since the full build, or the same file with the session ceiling, then the ordered price list (reviewed releases).
pricing=$(sha256sum "$dest/pricing-engine.js" | cut -d' ' -f1)
[[ "$pricing" == fb08ae28be4a897a1585f9e7a6a46bec4ab158f94b1370eec42c9136c8848e2c || "$pricing" == 4b38aa875397a41fafe4f1c384734c529a0d7f797bc02e4d626729a0bfe77c58 || "$pricing" == b9d4a4fb8486d892392697cc48b3f35868bf46e176edf3c8f2a060b4aaaa9662 || "$pricing" == a61570bb390e23f8b5169ed55e20fecfe30323d64266f9e0d3cd1dfe64d38624 || "$pricing" == 36655a2c79e15ef994f1089829dcdda21b0c345d001b7d29eb3997691b016b9f || "$pricing" == 5ab2eca6cde059576495008fa8d12334cfae7e1500e1b3b22d2193560326b9be ]]
session=$(sha256sum "$dest/session-engine.js" | cut -d' ' -f1)
[[ "$session" == 71c421f877987b9e3999074fa3c7e6da4ef685f2966352ea95890c871201c9e8 || "$session" == 90500b6a1329223be6f0dd6e35baa13ac4e3f7ec377bc7fbc0936548005c3c4f || "$session" == c4801c411dadfe0f9b4a271f5d1818c08c020205c4c26878b6da4d175f301661 || "$session" == bf14e39cdb4cf5dbb697076692fbc5e4da81074db7d1d1a7902b3d80aba8e668 ]]
printf '%s  %s\n' \
 e3964c3364180fc36efb3ebf3e3d8855516fefa19a3badb8c98779d475c58e29 "$dest/offer-engine.js" | sha256sum -c
