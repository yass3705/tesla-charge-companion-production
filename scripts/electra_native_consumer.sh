#!/usr/bin/env bash
set -euo pipefail
mode="$1"
[[ "$mode" == qualify || "$mode" == publish ]]
repo=https://github.com/yass3705/tesla-charge-companion-production.git
workspace="$GITHUB_WORKSPACE"
work=$(mktemp -d)
tip(){ git ls-remote --exit-code "$repo" refs/heads/v9-public-data | cut -f1; }
parent=$(tip)
git clone -q --filter=blob:none --single-branch --no-checkout --depth=2 -b v9-public-data "$repo" "$work/data"
git -C "$work/data" sparse-checkout set --no-cone /data-manifest.json /current.json /runtime/data/v9/france-static/all.json.gz /runtime/data/v9/france-irve-dynamic-status.json.gz /snapshot-inputs/source-renewals.json /snapshot-inputs/FR/irve-source-review.json.gz /snapshot-inputs/FR/platforms/electra/
git -C "$work/data" checkout -q v9-public-data
[[ "$(git -C "$work/data" rev-parse HEAD)" == "$parent" ]]
cd "$work/data"
revision=$(jq -er .revision current.json)
[[ "$revision" =~ ^[a-f0-9]{40}$ ]]
git merge-base --is-ancestor "$revision" "$parent"
[[ "$(git show "$revision:data-manifest.json" | sha256sum | cut -d' ' -f1)" == "$(jq -er .manifestSha256 current.json)" ]]
site=https://yass3705.github.io/tesla-charge-companion-production
running=$(curl -fsS --max-time 25 "$site/v9-production-shell/shell-config.json")
engine=$(jq -er .publicDataEngine <<<"$running")
[[ "$engine" =~ ^[a-f0-9]{64}$ && "$engine" == "$(jq -er .engine data-manifest.json)" ]]
report="$workspace/electra-native-report.json"
run=$(python3 "$workspace/scripts/native_electra_consumer.py" select --base "$work/data")
if [[ -z "$run" ]]; then
  jq -cn '{paths:[],added:[],released:[],decision:"no_new_review",publication:false}' > "$report"
  exit 0
fi
[[ "$run" =~ ^[1-9][0-9]{0,15}$ ]]
python3 "$workspace/scripts/native_electra_positive_ingress.py" --run "$run" --base "$work/data" --work "$work/archive" --out "$report"
python3 "$workspace/scripts/native_electra_consumer.py" mark --base "$work/data" --report "$report"
python3 - "$report" <<'PY'
import json,sys,subprocess,hashlib
r=json.load(open(sys.argv[1]));new=json.load(open("data-manifest.json"));old=json.loads(subprocess.check_output(["git","show","HEAD:data-manifest.json"]))
changes={k for k in new["files"] if new["files"][k]!=old["files"].get(k)}
assert set(new["files"])==set(old["files"]) and changes==set(r["paths"])
assert {k:v for k,v in old.items() if k!="files"}=={k:v for k,v in new.items() if k!="files"}
assert all(p.startswith("snapshot-inputs/FR/platforms/electra/") or p=="snapshot-inputs/FR/irve-source-review.json.gz" for p in changes)
for p in changes:
    assert hashlib.sha256(open(p,"rb").read()).hexdigest()==new["files"][p]
assert r["publication"] is False
PY
[[ "$(tip)" == "$parent" ]] || { echo "Public data advanced; next poll requalifies on current parent"; exit 1; }
if [[ "$mode" == qualify ]]; then
  echo "Exact local staging only"
  exit 0
fi
[[ "$GITHUB_REPOSITORY" == "yass3705/tesla-charge-companion-production" && "$GITHUB_REF" == "refs/heads/main" && "$GITHUB_EVENT_NAME" == "schedule" && "$GITHUB_RUN_ATTEMPT" == "1" ]]
[[ "$(git ls-remote --exit-code "$repo" refs/heads/main | cut -f1)" == "$GITHUB_SHA" ]]
for state in queued in_progress waiting pending requested; do
  gh api "repos/$GITHUB_REPOSITORY/actions/runs?status=$state&per_page=100" > "$work/guard.json"
  jq -e --argjson own "$GITHUB_RUN_ID" '.total_count==(.workflow_runs|length) and ([.workflow_runs[]|select(.id!=$own)|select((.path|split("@")[0]) as $p | ($p==".github/workflows/deploy-v9-global-mac-preview.yml" or $p==".github/workflows/deploy-exact-reve-ui-handoff.yml" or ($p==".github/workflows/deploy-v9-iphone-preview.yml" and .event=="workflow_dispatch")))]|length)==0' "$work/guard.json" >/dev/null
done
if [[ "$(jq '.paths|length' "$report")" == 0 ]]; then exit 0; fi
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add data-manifest.json snapshot-inputs/FR/platforms/electra/ snapshot-inputs/FR/irve-source-review.json.gz
git commit -qm "Apply verified weekly Electra exact tariff review $run"
revision=$(git rev-parse HEAD)
digest=$(sha256sum data-manifest.json | cut -d' ' -f1)
jq -cn --arg revision "$revision" --arg digest "$digest" '{schemaVersion:1,revision:$revision,manifestSha256:$digest}' > current.json
git add current.json
git commit -qm "Select verified Electra native data $run"
next=$(git rev-parse HEAD)
[[ "$(git rev-parse HEAD^^)" == "$parent" && "$(tip)" == "$parent" ]]
export GIT_CONFIG_COUNT=1
export GIT_CONFIG_KEY_0=credential.helper
export GIT_CONFIG_VALUE_0='!gh auth git-credential'
git push "$repo" "$next:refs/heads/v9-public-data"
[[ "$(tip)" == "$next" ]]
jq --arg rev "$revision" --arg parent "$parent" --arg next "$next" --arg digest "$digest" '.+{revision:$rev,publicParent:$parent,pointerCommit:$next,manifestSha256:$digest,publication:true}' "$report" > "$report.tmp"
mv "$report.tmp" "$report"
