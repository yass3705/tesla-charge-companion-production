#!/usr/bin/env bash
# National native v2 data-only path. Called inside the isolated legacy staging workspace.
# The publication job re-runs this exact path using the admitted generation, journal and lot.
set -euo pipefail
mode=${1:?}; work=${2:?}; cd "$work/code"
lab=https://github.com/yass3705/tesla-charge-companion-data-lab.git
national_issuer=8f47739c4bba61cb262a3f876fd56e34190ec19f
export NATIONAL_ADMISSION_ISSUER=$national_issuer
export NATIONAL_ADMISSION_ROOT="$work/national-issuer"
export NATIONAL_INVENTORY_ROOT="$work/national-inventory"
git clone -q --no-checkout --depth=2 --no-tags --filter=blob:none -b main "$lab" "$NATIONAL_ADMISSION_ROOT"
git -C "$NATIONAL_ADMISSION_ROOT" fetch -q --depth=1 origin "$national_issuer"
git -C "$NATIONAL_ADMISSION_ROOT" sparse-checkout set --no-cone /scripts/ /config/
git -C "$NATIONAL_ADMISSION_ROOT" checkout -q --detach FETCH_HEAD
cfg="$NATIONAL_ADMISSION_ROOT/config/ev-fr-national-tcc-admission-v2.json"
export JOURNAL_GENERATION=$(jq -er .generation "$cfg")
export NATIONAL_INVENTORY_SHA=$(jq -er .inventoryCommit "$cfg")
if [[ -n "${REQUESTED_GENERATION:-}" && "$REQUESTED_GENERATION" != "$JOURNAL_GENERATION" ]]; then exit 3; fi
jq -e --arg g "$JOURNAL_GENERATION" '.schema=="tcc/ev-fr-national-source-admission/v2" and .approved==true and .generation==$g and .workflowId==464232655 and .consumerWorkflowId==464106426' "$cfg" >/dev/null
git clone -q --no-checkout --depth=1 --no-tags -b ev-fr-journal/fr-live-20261221-02 "$lab" "$NATIONAL_INVENTORY_ROOT"
git -C "$NATIONAL_INVENTORY_ROOT" checkout -q --detach "$NATIONAL_INVENTORY_SHA"
native="ev-fr-national-v2/$JOURNAL_GENERATION"
git clone -q --no-checkout --no-tags --single-branch -b "$native" "$lab" national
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
    if gh api "repos/yass3705/tesla-charge-companion-data-lab/actions/runs/$run" | jq -e '.status=="completed" and .conclusion=="success"' >/dev/null; then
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
cp "$NATIONAL_ADMISSION_ROOT"/scripts/ev_fr_{after,national_v2,national_tcc_source,national_tcc_stage,national_exact_g5,incremental_replay_v2,incremental_rehearsal_v2}.mjs .
cat > national-driver.mjs <<'JS'
import fs from 'node:fs';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {inspectNational,queuePlan} from './ev_fr_national_tcc_source.mjs';
import {stageNational} from './ev_fr_national_tcc_stage.mjs';
import {digest} from './ev_fr_national_v2.mjs';
const e=process.env;
const a=JSON.parse(fs.readFileSync(e.NATIONAL_ADMISSION_ROOT+'/config/ev-fr-national-tcc-admission-v2.json'));
const manifest=JSON.parse(fs.readFileSync(e.NATIONAL_ADMISSION_ROOT+'/config/ev-fr-national-v2-admission.json'));
assert.equal(digest(manifest),a.manifestPin);
const g=JSON.parse(execFileSync('gh',['api','repos/yass3705/tesla-charge-companion-data-lab/compare/'+e.NATIONAL_ADMISSION_ISSUER+'...main?per_page=1'],{encoding:'utf8'}));
assert.equal(g.merge_base_commit.sha,e.NATIONAL_ADMISSION_ISSUER);
const v=await inspectNational({root:'national',commit:e.JOURNAL_SHA,inventoryRoot:e.NATIONAL_INVENTORY_ROOT,inventoryCommit:e.NATIONAL_INVENTORY_SHA,admission:a,fetchOfficialRun:id=>JSON.parse(execFileSync('gh',['api','repos/yass3705/tesla-charge-companion-data-lab/actions/runs/'+id],{encoding:'utf8'}))});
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
# Checkpoints only suppress already decided identical event receipts on exact same public parent.
if [[ -f "$state" ]] && jq -e --arg tip "$TCC_TIP" --arg g "$JOURNAL_GENERATION" '.parent==$tip and .generation==$g and (.decisions|type)=="array"' "$state" >/dev/null; then :; else
 jq -cn --arg tip "$TCC_TIP" --arg g "$JOURNAL_GENERATION" '{parent:$tip,generation:$g,decisions:[]}' > "$state"
fi
if [[ -n "${REQUESTED_LOT:-}" ]]; then
 jq -ce --argjson lot "$REQUESTED_LOT" '.qualify[]|select(.lot==$lot)' national-plan.json > national-selected.ndjson
else
 jq -c --slurpfile state "$state" '.qualify[]|select(.receipt as $r|($state[0].decisions|index($r)|not))' national-plan.json > national-selected.ndjson
fi
reviewed=0; failed=0
while IFS= read -r entry; do
  export JOURNAL_LOT=$(jq -er .lot <<< "$entry")
  receipt=$(jq -er .receipt <<< "$entry")
  rm -rf staged-update candidate-browser-review
  rm -f verified-replacement-inputs-local.json
  if ! node ev_fr_incremental_rehearsal_v2.mjs national production old-map.json > qualification.json; then
    echo "::warning::National lot $JOURNAL_LOT held: strict identity replay failed"; failed=$((failed+1)); continue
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
 if(!valid(x.prior)||norm(x.prior.evseIds[0])!==x.id||String(x.prior.metadata?.electroverseLocationPk)!==String(x.locationPk)||String(x.prior.metadata?.electroverseEvsePk)!==String(x.unitPk)){scopeHeld++;return false;}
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
  echo "National event $JOURNAL_LOT: $(jq -c '{lotSites,identityCensus,strictIdentityCensus,draftCounts,qualifiedKnown,qualifiedNew,scenarioChanged,exactWholeGridFingerprintsMatching}' qualification.json)"
  if [[ "$total" == 0 ]]; then
    if [[ "$(jq -er .conflicts time-review.json)" != 0 ]]; then failed=$((failed+1)); continue; fi
    if [[ -z "${REQUESTED_LOT:-}" ]]; then
      jq --arg r "$receipt" '.decisions+=[$r]|.decisions|=unique' "$state" > "$state.tmp"; mv "$state.tmp" "$state"
    fi
    reviewed=$((reviewed+1)); continue
  fi
  node national-driver.mjs stage > staged-report.json
  node ev_fr_existing_replacement_cas.mjs production staged-update staged-report.json > cas-proof.json
  cp staged-report.json "$work/admission.json"
  cat "$work/admission.json"
  exit 0
done < national-selected.ndjson
jq -cn --arg parent "$TCC_TIP" --arg generation "$JOURNAL_GENERATION" --arg journal "$JOURNAL_SHA" --argjson reviewed "$reviewed" --argjson failed "$failed" --argjson held "$(jq '.held|length' national-plan.json)" '{schema:"tcc/ev-fr-native-auto-admission/v2",publication:false,parent:$parent,generation:$generation,journal:$journal,decision:"no-change",reviewed:$reviewed,held:$held,failed:$failed,additions:0,replacements:0}' > "$work/national-no-change.json"
cat "$work/national-no-change.json"
if [[ -n "${REQUESTED_LOT:-}" || "${NATIONAL_ONLY:-}" == 1 ]]; then
  cp "$work/national-no-change.json" "$work/admission.json"
  exit 0
fi
exit 3
