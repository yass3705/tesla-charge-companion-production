#!/usr/bin/env bash
# Exact user-owned deployed shell provenance and engine bytes. Shell upgrades
# require requalification; do not silently substitute the source repo version.
set -euo pipefail
site=https://yass3705.github.io/tesla-charge-companion-production
running="$1"
dest="$2"
# The page release recorded after its deployment (scripts/record_shell_release.py).
release=$(jq -er .receipt.newEngine config/shell-only-native-release.json)
jq -e --arg release "$release" '.runtimeBase=="runtime" and .observedCandidateSha=="00ebfce0985ea9237c1a66fcd62256f46b84e3d9" and .runtimeFingerprint=="sha256:455b371c14342a83d55fdfde0e3f2a63e7e3f967c2c84fb3fc31b6fe7bffd697" and .publicDataEngine==$release' <<<"$running" >/dev/null
mkdir -p "$dest"
# Pricing: served since the full build, or the same file with the session ceiling, then the ordered price list (reviewed releases).
for pair in pricing-engine.js:fb08ae28be4a897a1585f9e7a6a46bec4ab158f94b1370eec42c9136c8848e2c\|4b38aa875397a41fafe4f1c384734c529a0d7f797bc02e4d626729a0bfe77c58\|b9d4a4fb8486d892392697cc48b3f35868bf46e176edf3c8f2a060b4aaaa9662\|a61570bb390e23f8b5169ed55e20fecfe30323d64266f9e0d3cd1dfe64d38624\|36655a2c79e15ef994f1089829dcdda21b0c345d001b7d29eb3997691b016b9f\|5ab2eca6cde059576495008fa8d12334cfae7e1500e1b3b22d2193560326b9be session-engine.js:71c421f877987b9e3999074fa3c7e6da4ef685f2966352ea95890c871201c9e8\|90500b6a1329223be6f0dd6e35baa13ac4e3f7ec377bc7fbc0936548005c3c4f\|c4801c411dadfe0f9b4a271f5d1818c08c020205c4c26878b6da4d175f301661\|bf14e39cdb4cf5dbb697076692fbc5e4da81074db7d1d1a7902b3d80aba8e668 offer-engine.js:e3964c3364180fc36efb3ebf3e3d8855516fefa19a3badb8c98779d475c58e29; do
 name=${pair%:*}; expected=${pair#*:}
 curl -fsS --max-time 25 "$site/runtime/assets/v9/$name" > "$dest/$name"
 observed=$(sha256sum "$dest/$name" | cut -d' ' -f1)
 if [[ ! "$observed" =~ ^($expected)$ ]]; then echo "::error::Plenitude verified deployed engine fingerprint differs ($name)"; exit 1; fi
done
