#!/usr/bin/env bash
# National native v2 data-only path. Called inside the isolated legacy staging workspace.
# The publication job re-runs this exact path using the admitted generation, journal and lot.
set -euo pipefail
mode=${1:?}; work=${2:?}; checkpoint=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ev_fr_national_checkpoint.mjs; cd "$work/code"
lab=https://github.com/yass3705/tesla-charge-companion-data-lab.git
national_issuer=8e519e6f3c2a163750c2c5da9b4c610c3c49ef31
# One reader of whole price lists for the native lots and for stage_ev_fr_latest.py.
export EV_LIST_READER="$(dirname "$checkpoint")/electroverse_grids.py"
export NATIONAL_ADMISSION_ISSUER=$national_issuer
export NATIONAL_ADMISSION_ROOT="$work/national-issuer"
# Only immutable completed official public Actions metadata is cached within this job.
# Consumer is a separate job/workspace and independently fetches the same facts.
export TCC_REAL_GH=$(command -v gh)
export TCC_OFFICIAL_CACHE="$work/official-run-metadata"
mkdir -p "$TCC_OFFICIAL_CACHE/bin"
cat > "$TCC_OFFICIAL_CACHE/bin/gh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
if [[ "$#" == 2 && "$1" == api && "$2" =~ ^repos/yass3705/tesla-charge-companion-data-lab/actions/runs/[0-9]+(/jobs\?per_page=100)?$ ]]; then
  key=$(printf "%s" "$2" | sha256sum | cut -d' ' -f1); file="$TCC_OFFICIAL_CACHE/$key.json"
  if [[ -f "$file" ]]; then echo "Official completed-run metadata cache hit: $2" >&2; cat "$file"; exit 0; fi
  tmp=$(mktemp "$TCC_OFFICIAL_CACHE/tmp.XXXXXX"); trap 'rm -f "$tmp"' EXIT
  "$TCC_REAL_GH" "$@" > "$tmp"
  if jq -e 'if (.jobs|type)=="array" then all(.jobs[]; .status=="completed" and .run_attempt==1) else .status=="completed" and .run_attempt==1 end' "$tmp" >/dev/null; then mv "$tmp" "$file"; cat "$file"; else cat "$tmp"; fi
else exec "$TCC_REAL_GH" "$@"; fi
SH
chmod 700 "$TCC_OFFICIAL_CACHE/bin/gh"
# One completed inspection of the exact pinned journal is reused inside this job only (see inspectNationalOnce).
export NATIONAL_VIEW_CACHE="$TCC_OFFICIAL_CACHE/national-view.bin"
# The same official run objects, listed 100 at a time instead of one request per lot. Only completed first attempts
# are kept; the reader still proves every field, and any run absent from the list is fetched individually.
for page in 1 2 3 4 5 6 7 8 9 10; do
  list=$("$TCC_REAL_GH" api "repos/yass3705/tesla-charge-companion-data-lab/actions/workflows/464232655/runs?per_page=100&page=$page") || break
  while IFS= read -r row; do
    id=$(jq -er .id <<< "$row"); [[ "$id" =~ ^[0-9]+$ ]] || continue
    key=$(printf "repos/yass3705/tesla-charge-companion-data-lab/actions/runs/%s" "$id" | sha256sum | cut -d' ' -f1)
    [[ -f "$TCC_OFFICIAL_CACHE/$key.json" ]] || printf '%s\n' "$row" > "$TCC_OFFICIAL_CACHE/$key.json"
  done < <(jq -c '.workflow_runs[]|select(.status=="completed" and .run_attempt==1)' <<< "$list")
  [[ "$(jq '.workflow_runs|length' <<< "$list")" == 100 ]] || break
done
export PATH="$TCC_OFFICIAL_CACHE/bin:$PATH"
export NATIONAL_INVENTORY_ROOT="$work/national-inventory"
git clone -q --no-checkout --depth=2 --no-tags --filter=blob:none -b main "$lab" "$NATIONAL_ADMISSION_ROOT"
git -C "$NATIONAL_ADMISSION_ROOT" fetch -q --depth=1 origin "$national_issuer"
git -C "$NATIONAL_ADMISSION_ROOT" sparse-checkout set --no-cone /scripts/ /config/
git -C "$NATIONAL_ADMISSION_ROOT" checkout -q --detach FETCH_HEAD
cfg="$NATIONAL_ADMISSION_ROOT/config/ev-fr-national-tcc-admission-v2.json"
jq -e '.schema=="tcc/ev-fr-national-source-admission/v2" and .approved==true and .workflowId==464232655 and .consumerWorkflowId==464106426' "$cfg" >/dev/null
# Newest generation holding a verified event, or the exact one to consume. Its admission is derived by the reviewed
# reader from the reviewed collector manifest and from the first event of the journal, never from a constant here.
git ls-remote --heads "$lab" 'refs/heads/ev-fr-national-v2/fr-live-national-*' | cut -f2 | sed 's@^refs/heads/ev-fr-national-v2/@@' | grep -E '^fr-live-national-[0-9]{8}-[0-9]{2}$' | sort -r > "$work/national-generations.txt"
JOURNAL_GENERATION=''
while IFS= read -r candidate; do
  [[ -z "${REQUESTED_GENERATION:-}" || "$REQUESTED_GENERATION" == "$candidate" ]] || continue
  rm -rf national; git clone -q --no-checkout --no-tags --single-branch -b "ev-fr-national-v2/$candidate" "$lab" national
  if (( $(git -C national show HEAD:head.json | jq -er .sequence) >= 2 )); then JOURNAL_GENERATION=$candidate; break; fi
done < "$work/national-generations.txt"
if [[ -z "$JOURNAL_GENERATION" ]]; then echo "No national generation to read"; exit 3; fi
export JOURNAL_GENERATION
native="ev-fr-national-v2/$JOURNAL_GENERATION"
export NATIONAL_ADMISSION="$work/national-admission.json"
mkdir -p "$work/national-first/events"; git -C national show HEAD:events/00000000.json > "$work/national-first/events/00000000.json"
node --input-type=module - "$NATIONAL_ADMISSION_ROOT" "$work/national-first" > "$NATIONAL_ADMISSION" <<'JS'
import {pathToFileURL} from 'node:url';
const [issuerRoot,journalRoot]=process.argv.slice(2);
const {loadAdmission}=await import(pathToFileURL(issuerRoot+'/scripts/ev_fr_national_tcc_source.mjs'));
console.log(JSON.stringify(loadAdmission({issuerRoot,journalRoot})));
JS
[[ "$(jq -er .generation "$NATIONAL_ADMISSION")" == "$JOURNAL_GENERATION" ]]
export NATIONAL_INVENTORY_SHA=$(jq -er .inventoryCommit "$NATIONAL_ADMISSION")
[[ "$NATIONAL_INVENTORY_SHA" =~ ^[a-f0-9]{40}$ ]]
git init -q "$NATIONAL_INVENTORY_ROOT"
git -C "$NATIONAL_INVENTORY_ROOT" fetch -q --depth=1 --no-tags "$lab" "$NATIONAL_INVENTORY_SHA"
git -C "$NATIONAL_INVENTORY_ROOT" checkout -q --detach "$NATIONAL_INVENTORY_SHA"
# Pick latest durable verified event whose native run has finished successfully.
# No pending or in-flight official run may be used, but its previous verified event remains eligible.
if [[ -n "${REQUESTED_JOURNAL:-}" ]]; then
  export JOURNAL_SHA=$REQUESTED_JOURNAL
else
  JOURNAL_SHA=''
  for c in $(git -C national rev-list --first-parent "refs/remotes/origin/$native"); do
    h=$(git -C national show "$c:head.json")
    [[ "$(jq -er .event <<< "$h")" == verified ]] || continue
    seq=$(jq -er .sequence <<< "$h")
    [[ "$seq" -gt 0 ]] || continue
    f=$(jq -er .eventFile <<< "$h")
    run=$(git -C national show "$c:$f" | jq -er .run)
    [[ "$run" =~ ^[0-9]+$ ]]
    if node --input-type=module - "$run" "$seq" <<'JS'
import {pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
const root=process.env.NATIONAL_ADMISSION_ROOT;
const {officialRun,epochAt}=await import(pathToFileURL(root+'/scripts/ev_fr_national_tcc_source.mjs'));
const a=JSON.parse(fs.readFileSync(process.env.NATIONAL_ADMISSION));
const id=process.argv[2];const endpoint='repos/yass3705/tesla-charge-companion-data-lab/actions/runs/'+id;
const get=p=>JSON.parse(execFileSync('gh',['api',p],{encoding:'utf8'}));
const r=get(endpoint),jobsProof=r.conclusion==='failure'?get(endpoint+'/jobs?per_page=100'):undefined;
officialRun(r,{id,workflowId:a.workflowId,workflowHead:epochAt(a,Number(process.argv[3])).workflowHead,jobsProof});
JS
    then
      JOURNAL_SHA="$c"; break
    fi
  done
  export JOURNAL_SHA
fi
if [[ -z "$JOURNAL_SHA" ]]; then echo "No verified national event yet"; exit 3; fi
[[ "$JOURNAL_SHA" =~ ^[a-f0-9]{40}$ ]]
git -C national merge-base --is-ancestor "$JOURNAL_SHA" "refs/remotes/origin/$native"
git -C national checkout -q --detach "$JOURNAL_SHA"
export JOURNAL_CHAIN_SHA=$(jq -er .statePin national/head.json)
cp "$NATIONAL_ADMISSION_ROOT"/scripts/ev_fr_{after,national_v2,national_tcc_source,national_tcc_stage,national_exact_g5,incremental_replay_v2,incremental_rehearsal_v2,national_group_qualification,national_operator_alias,native_mixed_group_writer,unknown_national_status,national_unknown_exact_writer}.mjs .
cat > national-driver.mjs <<'JS'
import fs from 'node:fs';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {inspectNationalOnce,queuePlan,loadAdmission} from './ev_fr_national_tcc_source.mjs';
import {stageNational} from './ev_fr_national_tcc_stage.mjs';
const e=process.env;
// Derived again from the reviewed files and the pinned journal: the exported copy only chose the event to read.
const a=loadAdmission({issuerRoot:e.NATIONAL_ADMISSION_ROOT,journalRoot:'national'});
assert.equal(a.inventoryCommit,e.NATIONAL_INVENTORY_SHA);
const g=JSON.parse(execFileSync('gh',['api','repos/yass3705/tesla-charge-companion-data-lab/compare/'+e.NATIONAL_ADMISSION_ISSUER+'...main?per_page=1'],{encoding:'utf8'}));
assert.equal(g.merge_base_commit.sha,e.NATIONAL_ADMISSION_ISSUER);
const v=await inspectNationalOnce({root:'national',commit:e.JOURNAL_SHA,inventoryRoot:e.NATIONAL_INVENTORY_ROOT,inventoryCommit:e.NATIONAL_INVENTORY_SHA,admission:a,fetchOfficialRun:id=>JSON.parse(execFileSync('gh',['api','repos/yass3705/tesla-charge-companion-data-lab/actions/runs/'+id],{encoding:'utf8'})),fetchOfficialJobs:id=>JSON.parse(execFileSync('gh',['api','repos/yass3705/tesla-charge-companion-data-lab/actions/runs/'+id+'/jobs?per_page=100'],{encoding:'utf8'}))},e.NATIONAL_VIEW_CACHE);
if(process.argv[2]==='plan') {
 const plan=queuePlan(v,e.TCC_TIP);
 console.log(JSON.stringify(plan));
} else {
 const p=JSON.parse(fs.readFileSync('verified-replacement-inputs-local.json'));
 const staged=await stageNational({view:v,proposal:p,parent:e.TCC_TIP,base:'production',dest:'staged-update',issuerRoot:'../issuer'});
 console.log(JSON.stringify(staged));
}
JS
node national-driver.mjs plan > national-plan.json
state="$work/state/national-$JOURNAL_GENERATION.json"
# Checkpoints bind exact relevant signed FR bytes, not unrelated foreign-source revisions.
binding=$(node "$checkpoint" binding production)
node "$checkpoint" prepare "$state" "$TCC_TIP" "$JOURNAL_GENERATION" "$national_issuer" "$binding" national-plan.json > "$state.tmp"
mv "$state.tmp" "$state"
record(){
  local r=$1 outcome=$2
  [[ -z "${REQUESTED_LOT:-}" ]] || return 0
  jq --arg r "$r" --arg outcome "$outcome" --slurpfile detail outcome.json '.outcomes[$r]=($detail[0]+{decision:$outcome})|if $outcome=="retry" then .retries[$r]=([3,((.retries[$r]//0)+1)]|min) else .decisions=([.decisions[],$r]|unique)|del(.retries[$r]) end' "$state" > "$state.tmp"
  mv "$state.tmp" "$state"
}
if [[ -n "${REQUESTED_LOT:-}" ]]; then
 jq -ce --argjson lot "$REQUESTED_LOT" '.qualify[]|select(.lot==$lot)' national-plan.json > national-selected.ndjson
else
 node "$checkpoint" select national-plan.json "$state" > national-selected.ndjson
fi
reviewed=0; failed=0
while IFS= read -r entry; do
  export JOURNAL_LOT=$(jq -er .lot <<< "$entry")
  receipt=$(jq -er .receipt <<< "$entry")
  rm -rf staged-update candidate-browser-review
  rm -f verified-replacement-inputs-local.json
  if ! node ev_fr_incremental_rehearsal_v2.mjs national production old-map.json > qualification.json; then
    echo "::warning::National lot $JOURNAL_LOT held: strict identity replay failed"; failed=$((failed+1)); jq -cn --argjson lot "$JOURNAL_LOT" '{lot:$lot,reason:"strict_identity_replay_failed"}' > outcome.json; record "$receipt" retry; continue
  fi
  jq -e --arg receipt "$receipt" '.lotReceipt==$receipt and .lotSites>0 and .liveClock and .publication==false and .allOtherSourcesUntouched' qualification.json >/dev/null
  node --input-type=module <<'JS'
import fs from 'node:fs';
const path='verified-replacement-inputs-local.json',p=JSON.parse(fs.readFileSync(path));
let conflicts=0,older=0,scopeHeld=0;
const manifest=JSON.parse(fs.readFileSync('production/snapshot-inputs/FR/platforms/electroverse/manifest.json'));
const tiles=new Set(manifest.tiles.map(x=>x.file));
const norm=x=>String(x??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
const valid=x=>x.provider==='Electroverse'&&x.verifiedScope==='exact_evse'&&x.currency==='EUR'&&!x.subscriptionId&&JSON.stringify(x.countries)==='["FR"]'&&x.evseIds?.length===1;
p.rows=p.rows.filter(x=>{
 const group=x.groupEvidence;
 if(!valid(x.prior)||norm(x.prior.evseIds[0])!==x.id||String(x.prior.metadata?.electroverseLocationPk)!==String(x.locationPk)||(!group&&String(x.prior.metadata?.electroverseEvsePk)!==String(x.unitPk))||(group&&(group.sourceLocationPk!==String(x.locationPk)||group.physicalCorrespondence!==false||group.perPdcStatusInferred!==false))){scopeHeld++;return false;}
 const old=Date.parse(x.prior.metadata?.checkedAt??x.prior.metadata?.fetchedAt??'');
 const next=Date.parse(x.observedAt);
 if(!Number.isFinite(old)||!Number.isFinite(next)||old===next){conflicts++;return false;}
 if(next<old){older++;return false;}
 return true;
});
p.additions=p.additions.filter(x=>{if(!tiles.has(x.tile)){scopeHeld++;return false;}return true;});
fs.writeFileSync(path,JSON.stringify(p));
fs.writeFileSync('time-review.json',JSON.stringify({conflicts,older,scopeHeld}));
JS
  total=$(jq -er '(.rows|length)+(.additions|length)' verified-replacement-inputs-local.json)
  echo "National time/scope review $JOURNAL_LOT: $(cat time-review.json)"
  echo "National event $JOURNAL_LOT: $(jq -c '{lotSites,identityCensus,strictIdentityCensus,draftCounts,qualifiedKnown,qualifiedNew,scenarioChanged,exactWholeGridFingerprintsMatching,groupStats,aliasStats,unknownStats}' qualification.json)"
  jq --slurpfile time time-review.json '{lot,lotSites,identityCensus,strictIdentityCensus,draftCounts,qualifiedKnown,qualifiedNew,scenarioChanged,exactWholeGridFingerprintsMatching,groupStats,aliasStats,unknownStats,timeReview:$time[0]}' qualification.json > outcome.json
  if [[ "$total" == 0 ]]; then
    if [[ "$(jq -er .conflicts time-review.json)" != 0 ]]; then failed=$((failed+1)); record "$receipt" retry; continue; fi
    record "$receipt" no-change
    reviewed=$((reviewed+1)); continue
  fi
  if ! node national-driver.mjs stage > staged-report.json; then echo "::warning::National lot $JOURNAL_LOT held by exact stager"; failed=$((failed+1)); record "$receipt" retry; continue; fi
  if ! node ev_fr_existing_replacement_cas.mjs production staged-update staged-report.json > cas-proof.json; then
    # Another verified source published during this qualification: nothing is staged, the caller may restart on the new parent.
    if [[ "$(git ls-remote --exit-code https://github.com/yass3705/tesla-charge-companion-production.git refs/heads/v9-public-data | cut -f1)" != "$TCC_TIP" ]]; then
      echo "Public parent advanced during national lot $JOURNAL_LOT; no mutation." >&2; exit 42
    fi
    exit 1
  fi
  if [[ -z "${REQUESTED_LOT:-}" ]]; then
    nextBinding=$(node "$checkpoint" binding staged-update)
    candidate=$(jq -er .candidateSha staged-report.json)
    jq --arg r "$receipt" --arg next "$nextBinding" --arg sha "$candidate" --slurpfile detail outcome.json '.positive={receipt:$r,nextBinding:$next,candidateSha:$sha}|.outcomes[$r]=($detail[0]+{decision:"staged-not-yet-served"})' "$state" > "$state.tmp"; mv "$state.tmp" "$state"
  fi
  cp staged-report.json "$work/admission.json"
  cat "$work/admission.json"
  exit 0
done < national-selected.ndjson
remainder=$(node "$checkpoint" remaining national-plan.json "$state")
jq -cn --arg parent "$TCC_TIP" --arg generation "$JOURNAL_GENERATION" --arg journal "$JOURNAL_SHA" --argjson reviewed "$reviewed" --argjson failed "$failed" --argjson held "$(jq '.held|length' national-plan.json)" --argjson rem "$remainder" '{schema:"tcc/ev-fr-native-auto-admission/v2",publication:false,parent:$parent,generation:$generation,journal:$journal,decision:"no-change",reviewed:$reviewed,held:$held,failed:$failed,additions:0,replacements:0}+$rem' > "$work/national-no-change.json"
cat "$work/national-no-change.json"
if [[ -n "${REQUESTED_LOT:-}" || "${NATIONAL_ONLY:-}" == 1 || "$(jq -er .remaining <<< "$remainder")" -gt 0 ]]; then
  cp "$work/national-no-change.json" "$work/admission.json"
  exit 0
fi
exit 3
