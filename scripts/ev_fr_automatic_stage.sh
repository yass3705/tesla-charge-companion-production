#!/usr/bin/env bash
# Read-only qualification and independent re-derivation. No provider calls.
set -euo pipefail
trap 'echo "::error::Native proof stopped at script line $LINENO"' ERR
mode=${1:?}; work=${2:?}; native_stage=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ev_fr_national_auto_stage.sh; cd "$work"
lab=https://github.com/yass3705/tesla-charge-companion-data-lab.git
prod=https://github.com/yass3705/tesla-charge-companion-production.git
issuer=dc125c99e59d47f8fdfce11110932ee9ec94c57b
foundation=8d97afeb2d0afa5b35a15e7899a3b4b1f97ea3f0
collector=2ed1dba36d999627be909e0818d91f5a9c883d50
historical_collector=df2e3b2210cedf4f8dcd11d5c1558bf2069aa8e0
current() { git ls-remote --exit-code "$prod" refs/heads/v9-public-data | cut -f1; }
# Another source published meanwhile: nothing was staged, so the caller requalifies on the new parent (status 42).
same_parent() {
  if [[ "$mode" == rehearsal ]]; then return 0; fi
  local now; now=$(current)
  if [[ "$now" != "$TCC_TIP" ]]; then echo "Public parent advanced during the review; no mutation." >&2; exit 42; fi
}
TCC_TIP=${REQUESTED_PARENT:-$(current)}
[[ "$TCC_TIP" =~ ^[0-9a-f]{40}$ ]]
if [[ "$mode" != rehearsal ]] && [[ "$(current)" != "$TCC_TIP" ]]; then
  echo "Stale public parent; no mutation." >&2; exit 42
fi
for pair in foundation:$foundation issuer:$issuer; do
  dir=${pair%:*}; sha=${pair#*:}
  git clone -q --no-checkout --depth=2 --no-tags --filter=blob:none -b main "$lab" "$dir"
  git -C "$dir" fetch --quiet --depth=1 origin "$sha"
  git -C "$dir" sparse-checkout set --no-cone /scripts/
  git -C "$dir" checkout -q --detach FETCH_HEAD
done
mkdir code
cp foundation/scripts/ev_fr_{incremental_replay,incremental_rehearsal,historical_identity,historical_exact_g5_draft,pricing_qualification,existing_replacement,existing_replacement_cas}.mjs code/
cp issuer/scripts/ev_fr_{lot_review_queue,incremental_rehearsal,existing_replacement,existing_replacement_cas}.mjs code/
cd code
git clone -q --depth=2 --no-checkout --no-tags --filter=blob:none -b v9-public-data "$prod" production
git -C production fetch --quiet --depth=2 origin "$TCC_TIP"
git -C production sparse-checkout set --no-cone /current.json /data-manifest.json /snapshot-inputs/FR/irve-renewal.json /snapshot-inputs/FR/irve-source-review.json.gz /runtime/data/v9/france-static/all.json.gz /runtime/data/v9/france-static/manifest.json /runtime/data/v9/france-irve-dynamic-status.json.gz /snapshot-inputs/FR/platforms/electroverse/
git -C production checkout -q --detach FETCH_HEAD
curl -fsSL --retry 8 --retry-all-errors --retry-max-time 240 --max-time 100 https://raw.githubusercontent.com/yass3705/tesla-charge-companion-data-lab/617bb577af4e666ea8978b813db8f550e7b92e6a/data/electroverse/irve_location_mapping.json -o old-map.json
curl -fsSL --retry 8 --retry-all-errors --retry-max-time 240 --max-time 30 https://yass3705.github.io/tesla-charge-companion-production/runtime/assets/v9/pricing-engine.js -o pricing-engine.js
curl -fsSL --retry 8 --retry-all-errors --retry-max-time 240 --max-time 30 https://raw.githubusercontent.com/yass3705/tesla-charge-companion-data-lab/2dc88ec69c4feb0f78d6b228ed028ec78043d400/scripts/build_electroverse_france_evse_overlay.mjs -o price-compiler-source.mjs
export EV_PUBLICATION=false PRICE_QUAL=1 TCC_BROWSER_REVIEW=1 TCC_TIP
mkdir -p "$work/state"
if [[ -z "${REQUESTED_GENERATION:-}" || "$REQUESTED_GENERATION" == fr-live-national-* ]]; then
  if bash "$native_stage" "$mode" "$work"; then exit 0; else status=$?; fi
  [[ "$status" == 3 ]] || exit "$status"
  if [[ -n "${REQUESTED_GENERATION:-}" || "${NATIONAL_ONLY:-}" == 1 ]]; then echo 'No eligible native national event'; exit 3; fi
fi
if [[ -n "${REQUESTED_GENERATION:-}" ]]; then
  printf '%s\n' "$REQUESTED_GENERATION" > generations.txt
else
  cutoff=$(date -u -d '7 days ago' +fr-live-%Y%m%d-00)
  git ls-remote --heads "$lab" 'refs/heads/ev-fr-control/fr-live-*' | cut -f2 | sed 's@^refs/heads/ev-fr-control/@@' | grep -E '^fr-live-[0-9]{8}-[0-9]{2}$' | sort -u > all-generations.txt
  jq -Rr --slurp --arg cutoff "$cutoff" 'split("\n")|map(select(length>0 and .>="fr-live-20261221-02"))|sort|(. as $all|map(select(.>=$cutoff))+($all[-2:]))|unique[]' all-generations.txt > generations.txt
fi
test -s generations.txt
mkdir -p "$work/state"
# Optional checkpoint from previous successful same workflow. Queue validator
# verifies exact ancestor, generation and parent; stale parent is replayed.
verify_run(){
  local id="$1"; [[ "$id" =~ ^[0-9]+$ ]]
  echo "Verify official collector run $id" >&2
  gh api "repos/yass3705/tesla-charge-companion-data-lab/actions/runs/$id" |
  jq -e --arg sha "$collector" --arg old "$historical_collector" --arg generation "$JOURNAL_GENERATION" '
    .repository.id==1339783323 and .head_repository.id==1339783323 and
    .workflow_id==462260751 and .path==".github/workflows/ev-fr-production.yml" and
    (.head_sha==$sha or ($generation=="fr-live-20261221-02" and .head_sha==$old)) and .head_branch=="qualify/v9-ev-provider-first-20261206" and
    .event=="workflow_dispatch" and .run_attempt==1 and .status=="completed" and .conclusion=="success" and
    (.actor.id==302232195 or (.actor.id==41898282 and .actor.login=="github-actions[bot]")) and .triggering_actor.id==.actor.id' >/dev/null
}
reviewed=0; held=0; remaining=0
while IFS= read -r JOURNAL_GENERATION; do
  export JOURNAL_GENERATION
  [[ "$JOURNAL_GENERATION" =~ ^fr-live-[0-9]{8}-[0-9]{2}$ && "$JOURNAL_GENERATION" > fr-live-20261221-01 ]]
  rm -rf journal control
  branch="ev-fr-journal/$JOURNAL_GENERATION"
  git clone -q --no-checkout --no-tags --filter=blob:none --single-branch -b "$branch" "$lab" journal
  git clone -q --no-checkout --no-tags --single-branch -b "ev-fr-control/$JOURNAL_GENERATION" "$lab" control
  JOURNAL_SHA=''; control_run=''
  for c in $(git -C control rev-list HEAD); do
    if git -C control show "$c:control.json" | jq -e --arg g "$JOURNAL_GENERATION" --arg j "${REQUESTED_JOURNAL:-}" '.generation==$g and .stage=="verified" and ($j=="" or .base==$j)' >/dev/null; then
      JOURNAL_SHA=$(git -C control show "$c:control.json" | jq -er .base)
      control_run=$(git -C control show "$c:control.json" | jq -er .run)
      break
    fi
  done
  [[ "$JOURNAL_SHA" =~ ^[a-f0-9]{40}$ ]]
  verify_run "$control_run"
  git -C journal merge-base --is-ancestor "$JOURNAL_SHA" "refs/remotes/origin/$branch"
  git -C journal checkout -q --detach "$JOURNAL_SHA"
  [[ "$(jq -er .generation journal/head.json)" == "$JOURNAL_GENERATION" ]]
  JOURNAL_CHAIN_SHA=$(jq -er .pin journal/head.json)
  export JOURNAL_SHA JOURNAL_CHAIN_SHA
  state="$work/state/$JOURNAL_GENERATION.json"
  : > outcomes.ndjson
  for pass in 1; do
    node ev_fr_lot_review_queue.mjs live-review journal "$JOURNAL_SHA" "$TCC_TIP" "$state" plan.json
    if [[ -n "${REQUESTED_LOT:-}" ]]; then
      # Explicit positive/consumer replay still uses native chain and complete lot guard.
      jq -c --argjson lot "$REQUESTED_LOT" '[.qualify[],.decisions[]]|map(select(.lot==$lot))[0] // empty' plan.json > selected.ndjson
      if [[ ! -s selected.ndjson ]]; then
        # The lot may be beyond the queue's twelve-item window; replay strict lot directly.
        jq -cn --argjson lot "$REQUESTED_LOT" --arg receipt "$(sha256sum "$(printf 'journal/lot-%06d/receipt.json' "$REQUESTED_LOT")" | cut -d' ' -f1)" '{lot:$lot,receipt:$receipt}' > selected.ndjson
      fi
    else
      # The queue validator has checked the complete journal. Its held list
      # covers every noneligible receipt, decisions every already-reviewed one.
      # Scan independently beyond its initial twelve, without marking failed lots done.
      node --input-type=module <<'JS' > selected.ndjson
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const plan=JSON.parse(fs.readFileSync('plan.json')),head=JSON.parse(fs.readFileSync('journal/head.json'));
const skip=new Set([...plan.held,...plan.decisions].map(x=>x.lot));
let emitted=0;
for(let lot=1;lot<head.count&&emitted<144;lot++){
 if(skip.has(lot))continue;
 const dir='journal/lot-'+String(lot).padStart(6,'0');
 const bytes=fs.readFileSync(dir+'/receipt.json'),raw=JSON.parse(fs.readFileSync(dir+'/raw.json'));
 const receipt=createHash('sha256').update(bytes).digest('hex');
 console.log(JSON.stringify({lot,receipt,eligible:true,complete:true,sites:raw.result.checkpoint.verified.length}));emitted++;
}
JS
    fi
    [[ -s selected.ndjson ]] || break
    : > outcomes.ndjson
    while IFS= read -r entry; do
      export JOURNAL_LOT=$(jq -er .lot <<< "$entry")
      receipt=$(jq -er .receipt <<< "$entry")
      rawreceipt=$(printf 'journal/lot-%06d/receipt.json' "$JOURNAL_LOT")
      rm -rf staged-update candidate-browser-review
      rm -f verified-replacement-inputs-local.json
      if ! node ev_fr_incremental_rehearsal.mjs journal production old-map.json > qualification.json; then
        echo "::warning::Lot $JOURNAL_LOT deferred by strict replay"
        continue
      fi
      jq -e --arg receipt "$receipt" '.lotReceipt==$receipt and .lotSites>0 and .liveClock and .publication==false and .allOtherSourcesUntouched' qualification.json >/dev/null
      # Never reactivate an older observation or overwrite an equal-time conflict.
      node --input-type=module <<'JS'
import fs from 'node:fs';
const path='verified-replacement-inputs-local.json',p=JSON.parse(fs.readFileSync(path));
let conflicts=0,older=0;
p.rows=p.rows.filter(x=>{
 const old=Date.parse(x.prior.metadata?.checkedAt??x.prior.metadata?.fetchedAt??'');
 const next=Date.parse(x.observedAt);
 if(!Number.isFinite(old)||!Number.isFinite(next)||old===next){conflicts++;return false;}
 if(next<old){older++;return false;}
 return true;
});
fs.writeFileSync(path,JSON.stringify(p));
fs.writeFileSync('time-review.json',JSON.stringify({conflicts,older}));
JS
      total=$(jq -er '(.rows|length)+(.additions|length)' verified-replacement-inputs-local.json)
      if [[ "$total" == 0 && "$(jq -er .conflicts time-review.json)" != 0 ]]; then
        echo "::warning::Lot $JOURNAL_LOT held: missing or equal-time conflicting tariff evidence"
        continue
      fi
      if [[ "$total" == 0 ]]; then
        jq -cn --argjson entry "$entry" '$entry+{decision:"no-change",additionsForReview:0,existingUpdatesForReview:0,candidateSha:"",protectedWriterScope:false,publication:false}' >> outcomes.ndjson
        reviewed=$((reviewed+1)); continue
      fi
      verify_run "$(jq -er .diagnostics.run "$rawreceipt")"
      node ev_fr_existing_replacement.mjs production verified-replacement-inputs-local.json staged-update > staged-report.json
      if [[ "$mode" != rehearsal ]]; then
        node ev_fr_existing_replacement_cas.mjs production staged-update staged-report.json > cas-proof.json
      fi
      same_parent
      jq -c --arg parent "$TCC_TIP" --arg journal "$JOURNAL_SHA" --arg generation "$JOURNAL_GENERATION" --arg chain "$JOURNAL_CHAIN_SHA" --arg issuer "$issuer" '.+{schema:"tcc/ev-fr-native-auto-admission/v1",parent:$parent,journal:$journal,generation:$generation,chain:$chain,issuer:$issuer}' staged-report.json > "$work/admission.json"
      if [[ -z "${REQUESTED_LOT:-}" ]]; then jq --slurpfile d outcomes.ndjson '.decisions=(.decisions+$d|sort_by(.lot))|del(.qualify)' plan.json > "$state"; fi
      cat "$work/admission.json"
      exit 0
    done < selected.ndjson
    if [[ -n "${REQUESTED_LOT:-}" ]]; then break; fi
    jq --slurpfile d outcomes.ndjson '.decisions=(.decisions+$d|sort_by(.lot))|del(.qualify)' plan.json > "$state"
    [[ -s outcomes.ndjson ]] || break
  done
  if [[ -z "${REQUESTED_LOT:-}" ]]; then
    node ev_fr_lot_review_queue.mjs live-review journal "$JOURNAL_SHA" "$TCC_TIP" "$state" final-plan.json
    held=$((held+$(jq -er '.held|length' final-plan.json)))
    remaining=$((remaining+$(jq -er '.backlog+(.qualify|length)' final-plan.json)))
  fi
done < generations.txt
same_parent
jq -cn --arg parent "$TCC_TIP" --argjson reviewed "$reviewed" --argjson held "$held" --argjson remaining "$remaining" '{schema:"tcc/ev-fr-native-auto-admission/v1",publication:false,parent:$parent,decision:"no-change",reviewed:$reviewed,held:$held,remaining:$remaining,additions:0,replacements:0}' > "$work/admission.json"
cat "$work/admission.json"
