#!/usr/bin/env bash
# Native same-repository relay. It can only request another data-only qualification.
# No provider calls, no production data write, bounded waiting for a newly completed event.
set -euo pipefail
up=${1:?}; dry=${RELAY_DRY_RUN:-0}
[[ "$up" =~ ^[0-9]+$ && "$dry" =~ ^[01]$ ]]
repo=yass3705/tesla-charge-companion-production
lab=yass3705/tesla-charge-companion-data-lab
gen=fr-live-national-20261222-01
official=$(gh api "repos/$repo/actions/runs/$up")
jq -e --argjson id "$up" '.id==$id and .repository.id==1389080856 and .head_repository.id==1389080856 and .workflow_id==464106426 and .path==".github/workflows/ev-fr-native-auto.yml" and .head_branch=="main" and .run_attempt==1 and .status=="completed" and .conclusion=="success" and (.event=="push" or .event=="schedule" or .event=="workflow_dispatch")' <<< "$official" >/dev/null
same_main() { [[ "$(gh api "repos/$repo/branches/main" --jq .commit.sha)" == "$(jq -er .head_sha <<< "$official")" ]]; }
latest() { gh run list -R "$repo" -w ev-fr-native-auto.yml -b main -L 1 --json databaseId --jq '.[0].databaseId // empty'; }
if [[ "$dry" == 0 ]] && { ! same_main || [[ "$(latest)" != "$up" ]]; }; then echo "Superseded upstream; relay not needed."; exit 0; fi
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
[[ "$(gh api "repos/$repo/actions/runs/$up/artifacts" --jq '[.artifacts[]|select(.name=="ev-fr-auto-state" and .expired==false)]|length')" == 1 ]]
gh run download -R "$repo" "$up" -n ev-fr-auto-state -D "$work"
admission="$work/admission.json"; test -f "$admission"
jq -e '(.schema=="tcc/ev-fr-native-auto-admission/v1" or .schema=="tcc/ev-fr-native-auto-admission/v2") and .publication==false' "$admission" >/dev/null
dispatch(){
  local reason=$1
  if [[ "$dry" == 1 ]]; then echo "Dry relay verified: $reason; no dispatch."; return 0; fi
  if ! same_main || [[ "$(latest)" != "$up" ]]; then echo "Superseded before dispatch; no duplicate."; return 0; fi
  gh workflow run ev-fr-native-auto.yml -R "$repo" --ref main -f "native_relay_id=$GITHUB_RUN_ID"
  echo "Requested native qualification after $reason"
}
if jq -e --arg g "$gen" '.schema=="tcc/ev-fr-native-auto-admission/v2" and .generation==$g and (.additions+.replacements>0)' "$admission" >/dev/null; then
  gh api "repos/$repo/actions/runs/$up/jobs" | jq -e '[.jobs[]|select(.name=="publish" and .status=="completed" and .conclusion=="success")]|length==1' >/dev/null
  dispatch "successful-positive-check-next-backlog"; exit 0
fi
# If no national evidence was considered, this specific generation has nothing to relay.
national="$work/national-no-change.json"
if [[ ! -f "$national" ]]; then
  if jq -e --arg g "$gen" '.schema=="tcc/ev-fr-native-auto-admission/v2" and .generation==$g and .decision=="no-change"' "$admission" >/dev/null; then national="$admission"; else echo "No verified national checkpoint; schedule fallback."; exit 0; fi
fi
previous=$(jq -er --arg g "$gen" 'select(.schema=="tcc/ev-fr-native-auto-admission/v2" and .generation==$g and .publication==false and .decision=="no-change")|.journal' "$national")
[[ "$previous" =~ ^[a-f0-9]{40}$ ]]
# A bounded queue pass may leave already completed lots; drain those before sleeping.
if jq -e '(.remaining//0)>0 and (.remaining|type)=="number"' "$national" >/dev/null; then dispatch "bounded-verified-backlog"; exit 0; fi
public_file(){ gh api -H 'Accept: application/vnd.github.raw+json' "repos/$lab/contents/$1?ref=$2"; }
latest_verified(){
  local commit h event seq path run
  commit=$(gh api "repos/$lab/git/ref/heads/ev-fr-national-v2/$gen" --jq .object.sha); [[ "$commit" =~ ^[a-f0-9]{40}$ ]] || return 1
  h=$(public_file head.json "$commit")
  if [[ "$(jq -er .event <<< "$h")" == in-flight ]]; then
    commit=$(jq -er .previous <<< "$h"); [[ "$commit" =~ ^[a-f0-9]{40}$ ]] || return 1
    h=$(public_file head.json "$commit")
  fi
  jq -e --arg g "$gen" '.generation==$g and .event=="verified" and .sequence>0' <<< "$h" >/dev/null || return 1
  path=$(jq -er .eventFile <<< "$h"); [[ "$path" =~ ^events/[0-9]{8}\.json$ ]] || return 1
  run=$(public_file "$path" "$commit" | jq -er .run); [[ "$run" =~ ^[0-9]+$ ]] || return 1
  local meta
  meta=$(gh api "repos/$lab/actions/runs/$run") || return 1
  jq -e --argjson id "$run" '.id==$id and .repository.id==1339783323 and .head_repository.id==1339783323 and .workflow_id==464232655 and .path==".github/workflows/ev-fr-national-v2-inactive.yml" and .head_branch=="qualify/ev-fr-national-v2" and .head_sha=="5544bb1abf654c3dbe123f592f14d84d11064a2e" and .run_attempt==1 and .status=="completed" and .event=="workflow_dispatch" and (.actor.id==302232195 or (.actor.id==41898282 and .actor.login=="github-actions[bot]")) and .triggering_actor.id==.actor.id' <<< "$meta" >/dev/null || return 1
  if [[ "$(jq -er .conclusion <<< "$meta")" != success ]]; then
    [[ "$(jq -er .conclusion <<< "$meta")" == failure ]] || return 1
    # Relay eligibility is only a wake; the independent national reader rechecks exact job/step proofs before any data qualification.
    gh api "repos/$lab/actions/runs/$run/jobs?per_page=100" | jq -e --argjson id "$run" '.total_count==5 and (.jobs|length)==5 and ([.jobs[].name]|sort)==["access","collect","prepare","relay","relay-init"] and all(.jobs[];.run_id==$id and .run_attempt==1 and .head_sha=="5544bb1abf654c3dbe123f592f14d84d11064a2e" and .status=="completed") and ([.jobs[]|select(.name=="collect" and .conclusion=="success")]|length)==1 and ([.jobs[]|select(.name=="access" and .conclusion=="success")]|length)==1 and ([.jobs[]|select(.name=="relay" and .conclusion=="failure")]|length)==1' >/dev/null || return 1
  fi
  printf '%s\n' "$commit"
}
# Read-only delay. At most four checks (immediate + three intervals) and 15 minutes.
# The workflow terminates when the generation has stopped or the queue is empty.
for attempt in 0 1 2 3; do
  if [[ "$dry" == 0 ]] && { ! same_main || [[ "$(latest)" != "$up" ]]; }; then echo "Superseded during wait; no duplicate."; exit 0; fi
  if commit=$(latest_verified); then
    if [[ "$commit" != "$previous" ]]; then dispatch "new-official-verified-event"; exit 0; fi
    if public_file state.json "$commit" | jq -e '.stage=="verified" and ((.queue|length)==0 or .stop!=null)' >/dev/null; then echo "No new event and generation terminal/held; relay ends."; exit 0; fi
  fi
  if [[ "$attempt" == 3 || "$dry" == 1 ]]; then break; fi
  sleep 300
done
echo "No new verified event in bounded wait; schedule remains fallback."
