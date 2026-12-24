#!/usr/bin/env bash
set -euo pipefail
trap 'rc=$?; echo "Bump publication halted at line $LINENO (exit $rc)" >&2; exit "$rc"' ERR
mode="$1"
[[ "$mode" == qualify || "$mode" == publish ]]
workspace="$GITHUB_WORKSPACE"
repo=https://github.com/yass3705/tesla-charge-companion-production.git
lab=yass3705/tesla-charge-companion-data-lab
# Only the already-retained checkpoint and current national package; no source requests.
gh api "repos/$lab/actions/runs/51610993207" --jq '[.status,.head_sha]|join(" ")' | grep -Fx "completed df18cabea735fa48554ebebc6b2fdaadacda6bc5"
gh api "repos/$lab/actions/artifacts/17778356505" --jq '[.digest,.workflow_run.id,.workflow_run.head_sha]|join(" ")' | grep -Fx "sha256:a08e748c3897fa7f061dc05e91d2b36a14037ebdd3ac8cef1b5bf628311159c5 51610993207 df18cabea735fa48554ebebc6b2fdaadacda6bc5"
gh api "repos/$lab/actions/artifacts/17752707080" --jq '[.digest,.workflow_run.id]|join(" ")' | grep -Fx "sha256:d5dad3b70f0845dbc61cc456791219fd0aaf3d0d7e13895c7e01bf633f1f2160 51549774498"
gh api "repos/$lab/actions/jobs/159522917448" --jq '[.run_id,.name,.conclusion,([.steps[]|select(.name=="Retain verified renewal state")|.conclusion]|join(""))]|join(" ")' | grep -Fx "51610993207 bump-tariff-renewal failure success"
tip() { git ls-remote --exit-code "$repo" refs/heads/v9-public-data | cut -f1; }
parent=$(tip)
work=$(mktemp -d)
gh api "repos/$lab/actions/artifacts/17778356505/zip" > "$work/checkpoint.zip"
gh api "repos/$lab/actions/artifacts/17752707080/zip" > "$work/irve.zip"
git clone -q --filter=blob:none --single-branch --no-checkout --depth=2 -b v9-public-data "$repo" "$work/data"
git -C "$work/data" sparse-checkout set --no-cone /data-manifest.json /current.json /runtime/data/v9/france-static/all.json.gz /runtime/data/v9/france-irve-dynamic-status.json.gz /runtime/data/v9/france-bump-offers.json /runtime/data/v9/source-registry.json /snapshot-inputs/source-renewals.json
git -C "$work/data" checkout -q v9-public-data
[[ "$(git -C "$work/data" rev-parse HEAD)" == "$parent" ]]
report="$workspace/bump-checkpoint-report.json"
python3 "$workspace/scripts/stage_bump_checkpoint_review.py" "$work/data" "$work/checkpoint.zip" "$work/irve.zip" --out "$report" --apply
cd "$work/data"
# Compare stage diff to declared scoped paths, independently verify all other manifest entries unchanged.
python3 - "$report" <<'PY'
import json,subprocess,sys
r=json.load(open(sys.argv[1]));new=json.load(open("data-manifest.json"));old=json.loads(subprocess.check_output(["git","show","HEAD:data-manifest.json"]))
changes={k for k in new["files"] if new["files"][k]!=old["files"].get(k)}
assert set(new["files"])==set(old["files"]) and changes==set(r["changedPaths"])
assert {k:v for k,v in old.items() if k!="files"}=={k:v for k,v in new.items() if k!="files"}
assert changes <= {"runtime/data/v9/france-bump-offers.json","snapshot-inputs/source-renewals.json"}
assert r["decision"] in ("accepted","already_retained")
if changes:
 assert r["receipt"]["added"]==1 and r["receipt"]["verifiedExisting"]==220
PY
[[ "$(tip)" == "$parent" ]] || { echo "Public data advanced; rerun exact qualification on current parent"; exit 1; }
if [[ "$(jq -r '.decision' "$report")" == "already_retained" ]]; then
  echo "Already admitted; no public change"
  exit 0
fi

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
git add data-manifest.json runtime/data/v9/france-bump-offers.json snapshot-inputs/source-renewals.json
git commit -qm "Admit one exact Bump checkpoint rate and attest 220 unchanged rates"
echo "Staged data commit $(git rev-parse HEAD)"
revision=$(git rev-parse HEAD)
digest=$(sha256sum data-manifest.json | awk '{print $1}')
jq -cn --arg revision "$revision" --arg digest "$digest" '{schemaVersion:1,revision:$revision,manifestSha256:$digest}' > current.json
git add current.json
git commit -qm "Advance exact public data pointer for Bump checkpoint rates"
next=$(git rev-parse HEAD)
echo "Staged pointer $next, expected parent $parent"
[[ "$(git rev-parse HEAD^^)" == "$parent" && "$(tip)" == "$parent" ]]
if [[ "$mode" == qualify ]]; then
  jq -e '.receipt.verifiedExisting==220 and .receipt.added==1' "$report"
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
