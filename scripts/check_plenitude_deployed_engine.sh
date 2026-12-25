#!/usr/bin/env bash
# Exact user-owned deployed shell provenance and engine bytes. Shell upgrades
# require requalification; do not silently substitute the source repo version.
set -euo pipefail
site=https://yass3705.github.io/tesla-charge-companion-production
running="$1"
dest="$2"
jq -e '.runtimeBase=="runtime" and .observedCandidateSha=="00ebfce0985ea9237c1a66fcd62256f46b84e3d9" and .runtimeFingerprint=="sha256:455b371c14342a83d55fdfde0e3f2a63e7e3f967c2c84fb3fc31b6fe7bffd697" and .publicDataEngine=="a730120aea0db221b90aa2389a1a07a338ae4d27c6e32002883e23bfe2ecbc76"' <<<"$running" >/dev/null
mkdir -p "$dest"
# Pricing: served since the full build, or the same file with the session ceiling (its own reviewed release).
for pair in pricing-engine.js:fb08ae28be4a897a1585f9e7a6a46bec4ab158f94b1370eec42c9136c8848e2c\|a19d383e3338752cb9e5e7ec37edd699407a48622c4542519319450fa21e0b51 session-engine.js:71c421f877987b9e3999074fa3c7e6da4ef685f2966352ea95890c871201c9e8 offer-engine.js:e3964c3364180fc36efb3ebf3e3d8855516fefa19a3badb8c98779d475c58e29; do
 name=${pair%:*}; expected=${pair#*:}
 curl -fsS --max-time 25 "$site/runtime/assets/v9/$name" > "$dest/$name"
 observed=$(sha256sum "$dest/$name" | cut -d' ' -f1)
 if [[ ! "$observed" =~ ^($expected)$ ]]; then echo "::error::Plenitude verified deployed engine fingerprint differs ($name)"; exit 1; fi
done
