#!/usr/bin/env bash
set -euo pipefail
trap 'rc=$?; echo "Electra publication halted at line $LINENO (exit $rc)" >&2; exit "$rc"' ERR
mode="$1"
[[ "$mode" == qualify || "$mode" == publish ]]
workspace="$GITHUB_WORKSPACE"
repo=https://github.com/yass3705/tesla-charge-companion-production.git
lab=yass3705/tesla-charge-companion-data-lab
receipt="$workspace/lab/data/platforms/electra/qualified/electra-current-hold-20261224.json"
[[ "$(git -C "$workspace/lab" rev-parse HEAD)" == "7363574b4768b2c423652482796b820d571da00a" ]]
# The exact official successful independent audit is bound to the committed business-only receipt.
gh api "repos/$lab/actions/runs/51609746827" --jq '[.status,.conclusion,.head_sha]|join(" ")' | grep -Fx "completed success ae2dd478ba2912579344fae60f5f6eb633a733a1"
gh api "repos/$lab/actions/artifacts/17778405410" --jq '[.digest,.workflow_run.id,.workflow_run.head_sha]|join(" ")' | grep -Fx "sha256:77321dd729958ddc0b6078bc061d1ca5f8963db986c9319b9bbedb7d925476d4 51609746827 ae2dd478ba2912579344fae60f5f6eb633a733a1"
tip() { git ls-remote --exit-code "$repo" refs/heads/v9-public-data | cut -f1; }
parent=$(tip)
work=$(mktemp -d)
git clone -q --filter=blob:none --single-branch --no-checkout --depth=2 -b v9-public-data "$repo" "$work/data"
git -C "$work/data" sparse-checkout set --no-cone /data-manifest.json /current.json /runtime/data/v9/france-static/all.json.gz /runtime/data/v9/france-irve-dynamic-status.json.gz /snapshot-inputs/FR/irve-source-review.json.gz /snapshot-inputs/FR/platforms/electra/
git -C "$work/data" checkout -q v9-public-data
[[ "$(git -C "$work/data" rev-parse HEAD)" == "$parent" ]]
report="$workspace/electra-hold-report.json"
python3 "$workspace/scripts/retain_electra_hold_requalification.py" "$work/data" "$receipt" --out "$report"
cd "$work/data"
# Compare stage diff to declared scoped paths, independently verify all other manifest entries unchanged.
python3 - "$report" <<'PY'
import json,subprocess,sys
r=json.load(open(sys.argv[1]));new=json.load(open("data-manifest.json"));old=json.loads(subprocess.check_output(["git","show","HEAD:data-manifest.json"]))
changes={k for k in new["files"] if new["files"][k]!=old["files"].get(k)}
assert set(new["files"])==set(old["files"]) and changes==set(r["paths"])
assert {k:v for k,v in old.items() if k!="files"}=={k:v for k,v in new.items() if k!="files"}
assert changes <= {"snapshot-inputs/FR/platforms/electra/manifest.json","snapshot-inputs/FR/irve-source-review.json.gz"}
assert 0<=r["released"]<=13
PY
[[ "$(tip)" == "$parent" ]] || { echo "Public data advanced; rerun exact qualification on current parent"; exit 1; }
if [[ "$(jq -r '.released' "$report")" == 0 ]]; then
  echo "Already admitted; no public change"
  exit 0
fi
if [[ "$mode" == qualify ]]; then python3 "$workspace/scripts/verify_electra_hold_retention.py" "$work/data"; fi
main=$(git ls-remote --exit-code "$repo" refs/heads/main | cut -f1)
echo "Main reference: $main; workflow: $GITHUB_SHA; public parent: $parent"
if [[ "$mode" == publish ]]; then [[ "$main" == "$GITHUB_SHA" ]]; fi
for state in queued in_progress waiting pending requested; do
  gh api "repos/$GITHUB_REPOSITORY/actions/runs?status=$state&per_page=100" > "$work/guard.json"
  jq -c --argjson own "$GITHUB_RUN_ID" --arg state "$state" '{state:$state,total:.total_count,received:(.workflow_runs|length),blocked:[.workflow_runs[]|select(.id!=$own)|select((.path|split("@")[0]) as $p | ($p==".github/workflows/deploy-v9-global-mac-preview.yml" or $p==".github/workflows/deploy-exact-reve-ui-handoff.yml" or ($p==".github/workflows/deploy-v9-iphone-preview.yml" and .event=="workflow_dispatch")))|{id,path,event,status}]}' "$work/guard.json" | tee "$work/safe-guard.json"
  jq -e '.total==.received and (.blocked|length)==0' "$work/safe-guard.json" >/dev/null
done
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add data-manifest.json snapshot-inputs/FR/platforms/electra/manifest.json snapshot-inputs/FR/irve-source-review.json.gz
git commit -qm "Requalify 13 existing Electra homogeneous tariffs without changing prices"
echo "Staged data commit $(git rev-parse HEAD)"
revision=$(git rev-parse HEAD)
digest=$(sha256sum data-manifest.json | awk '{print $1}')
jq -cn --arg revision "$revision" --arg digest "$digest" '{schemaVersion:1,revision:$revision,manifestSha256:$digest}' > current.json
git add current.json
git commit -qm "Advance exact public data pointer for Electra scoped rates"
next=$(git rev-parse HEAD)
echo "Staged pointer $next, expected parent $parent"
[[ "$(git rev-parse HEAD^^)" == "$parent" && "$(tip)" == "$parent" ]]
if [[ "$mode" == qualify ]]; then
  jq -e '.released==13' "$report"
  echo "Verified local stage and pointer; no remote write"
  exit 0
fi
export GIT_CONFIG_COUNT=1
export GIT_CONFIG_KEY_0=credential.helper
export GIT_CONFIG_VALUE_0='!gh auth git-credential'
git push "$repo" "$next:refs/heads/v9-public-data"
[[ "$(tip)" == "$next" ]]
jq --arg rev "$revision" --arg parent "$parent" --arg next "$next" --arg digest "$digest" '.+{revision:$rev,publicParent:$parent,pointerCommit:$next,manifestSha256:$digest}' "$report" > "$report.tmp"
mv "$report.tmp" "$report"
cat "$report"
