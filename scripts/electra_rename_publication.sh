#!/usr/bin/env bash
set -euo pipefail
mode="$1"
[[ "$mode" == qualify || "$mode" == publish ]]
workspace="$GITHUB_WORKSPACE"
repo=https://github.com/yass3705/tesla-charge-companion-production.git
prior_rev=cb82a857b644123582c7fb7758eaadc2f8babd71
prior_ptr=7fa526f98bcd130c2148c96c6cb29c74a983ed03
tip() { git ls-remote --exit-code "$repo" refs/heads/v9-public-data | cut -f1; }
parent=$(tip)
work=$(mktemp -d)
git clone -q --filter=blob:none --single-branch --no-checkout --depth=2 -b v9-public-data "$repo" "$work/data"
git -C "$work/data" sparse-checkout set --no-cone /data-manifest.json /current.json /runtime/data/v9/france-static/all.json.gz /runtime/data/v9/france-irve-dynamic-status.json.gz /snapshot-inputs/FR/irve-source-review.json.gz /snapshot-inputs/FR/platforms/electra/
git -C "$work/data" checkout -q v9-public-data
[[ "$(git -C "$work/data" rev-parse HEAD)" == "$parent" ]]
mkdir "$work/prior" "$work/replay"
git -C "$work/data" fetch --depth=1 origin "$prior_rev" "$prior_ptr"
git -C "$work/data" archive "$prior_rev" data-manifest.json snapshot-inputs/FR/platforms/electra/manifest.json snapshot-inputs/FR/platforms/electra/t_94_-3.json.gz | tar -xf - -C "$work/prior"
git -C "$work/data" show "$prior_ptr:current.json" > "$work/prior/current.json"
git -C "$work/data" archive "$parent" data-manifest.json current.json runtime/data/v9/france-static/all.json.gz runtime/data/v9/france-irve-dynamic-status.json.gz snapshot-inputs/FR/irve-source-review.json.gz snapshot-inputs/FR/platforms/electra | tar -xf - -C "$work/replay"
report="$workspace/electra-rename-report.json"
python3 "$workspace/scripts/requalify_electra_rename.py" "$work/prior" "$work/data" --out "$report"
# On the exact same base, prove the ordinary global writer's existing scoped
# retention reproduces the requalified receipt and all four offers byte-for-byte.
PYTHONPATH="$workspace/scripts" python3 - "$work/data" "$work/replay" "$report" <<'PY'
import json,sys
from pathlib import Path
import stage_electra_scoped as m
target,baseline=map(Path,sys.argv[1:3])
report=json.loads(Path(sys.argv[3]).read_bytes())
old=json.loads((baseline/m.DATA).read_bytes());new=json.loads((target/m.DATA).read_bytes())
changes={k for k in new["files"] if new["files"][k]!=old["files"].get(k)}
assert set(new["files"])==set(old["files"]) and changes==set(report["paths"])
assert {k:v for k,v in old.items() if k!="files"}=={k:v for k,v in new.items() if k!="files"}
assert all(p.startswith(m.PREFIX) or p==m.REVIEW for p in changes)
assert report["added"] in (0,4)
if report["added"]:
    retained=m.preserve(target,baseline,new,old)
    assert retained["added"]==4 and not retained["held"],retained
    assert old["files"]==new["files"],"Global retention differs from exact new proof"
    print(json.dumps({"retention":retained,"unchangedSignedPaths":len(new["files"])-len(changes)}))
PY
if [[ "$(jq -r '.added' "$report")" == 0 ]]; then
  echo "Exact requalified receipt and all four offers are already present"
  exit 0
fi
if [[ "$mode" == qualify ]]; then
  echo "Verified isolated stage and future global retention; no remote write"
  exit 0
fi
[[ "$(tip)" == "$parent" ]] || { echo "Public data advanced; rerun qualification against current parent"; exit 1; }
main=$(git ls-remote --exit-code "$repo" refs/heads/main | cut -f1)
[[ "$main" == "$GITHUB_SHA" ]]
for state in queued in_progress waiting pending requested; do
  gh api "repos/$GITHUB_REPOSITORY/actions/runs?status=$state&per_page=100" > "$work/guard.json"
  jq -e --argjson own "$GITHUB_RUN_ID" '.total_count==(.workflow_runs|length) and ([.workflow_runs[]|select(.id!=$own)|select((.path|split("@")[0]) as $p | ($p==".github/workflows/deploy-v9-global-mac-preview.yml" or $p==".github/workflows/deploy-exact-reve-ui-handoff.yml" or ($p==".github/workflows/deploy-v9-iphone-preview.yml" and .event=="workflow_dispatch")))]|length)==0' "$work/guard.json" >/dev/null
done
cd "$work/data"
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add data-manifest.json snapshot-inputs/FR/platforms/electra/ snapshot-inputs/FR/irve-source-review.json.gz
git commit -qm "Restore four exact Electra offers after verified label-only change"
revision=$(git rev-parse HEAD)
digest=$(sha256sum data-manifest.json | awk '{print $1}')
jq -cn --arg revision "$revision" --arg digest "$digest" '{schemaVersion:1,revision:$revision,manifestSha256:$digest}' > current.json
git add current.json
git commit -qm "Select exact Electra label requalification"
next=$(git rev-parse HEAD)
[[ "$(git rev-parse HEAD^^)" == "$parent" && "$(tip)" == "$parent" ]]
export GIT_CONFIG_COUNT=1
export GIT_CONFIG_KEY_0=credential.helper
export GIT_CONFIG_VALUE_0='!gh auth git-credential'
git push "$repo" "$next:refs/heads/v9-public-data"
[[ "$(tip)" == "$next" ]]
jq --arg rev "$revision" --arg parent "$parent" --arg next "$next" --arg digest "$digest" '.+{revision:$rev,publicParent:$parent,pointerCommit:$next,manifestSha256:$digest}' "$report" > "$report.tmp"
mv "$report.tmp" "$report"
cat "$report"
