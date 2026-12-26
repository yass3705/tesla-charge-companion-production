#!/usr/bin/env bash
# Native same-repository relay. It can only request another data-only qualification.
# No provider calls, no production data write, bounded waiting for a newly completed event.
set -euo pipefail
up=${1:?}; dry=${RELAY_DRY_RUN:-0}; self=${RELAY_SELF:-0}
[[ "$up" =~ ^[0-9]+$ && "$dry" =~ ^[01]$ && "$self" =~ ^[01]$ ]]
scriptdir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
policy="$scriptdir/ev_fr_native_relay_policy.mjs"
source "$scriptdir/ev_fr_native_control_guard.sh"
repo=yass3705/tesla-charge-companion-production
lab=yass3705/tesla-charge-companion-data-lab
# Newest generation that already holds a verified event; a generation still being prepared never hides the previous one.
newest_generation(){
  local ref h
  while IFS= read -r ref; do
    [[ "$ref" =~ ^refs/heads/ev-fr-national-v2/(fr-live-national-[0-9]{8}-[0-9]{2})$ ]] || continue
    h=$(relay_gh_read api -H 'Accept: application/vnd.github.raw+json' "repos/$lab/contents/head.json?ref=${ref#refs/heads/}") || return 1
    if (( $(jq -er .sequence <<< "$h") >= 2 )); then printf '%s\n' "${BASH_REMATCH[1]}"; return 0; fi
  done < <(relay_gh_read api "repos/$lab/git/matching-refs/heads/ev-fr-national-v2/fr-live-national-" --jq '[.[].ref]|sort|reverse|.[]')
  return 1
}
gen=$(newest_generation)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
mkdir -p "$work/artifact"
official=$(relay_gh_read api "repos/$repo/actions/runs/$up"); printf "%s\n" "$official" > "$work/run.json"
# GitHub may list a finished job as running for a few seconds; the policy below still decides on the last reading.
for settle in 1 2 3 4 5 6; do
  relay_gh_read api "repos/$repo/actions/runs/$up/jobs?per_page=100" > "$work/jobs.json"
  [[ "$self" == 1 && "$settle" != 6 ]] || break
  if jq -e 'all(.jobs[]|select(.name|IN("qualify","publish","environment-probe")); .status=="completed")' "$work/jobs.json" >/dev/null; then break; fi
  sleep "${RELAY_SETTLE_SECONDS:-10}"
done
mode=external; [[ "$self" == 0 ]] || mode=self
verified=$(node "$policy" verify "$mode" "$up" "$work/run.json" "$work/jobs.json")
if [[ "$verified" != continue ]]; then echo "$verified; no duplicate relay."; exit 0; fi
uphead=$(jq -er .head_sha <<<"$official"); upnumber=$(jq -er .run_number <<<"$official"); checked_target=""
# Self relay may request a successor using the current main only if every
# control file is byte-identical across a proven ancestor relation. Other
# workflows still require their exact current main origin.
guard_current(){
  local target final i
  if [[ "$dry" == 1 ]]; then return 0; fi
  # The head can change while querying active runs. Re-evaluate the exact
  # immutable control contract on the newly observed head at most twice.
  for i in 1 2 3; do
    target=$(relay_branch_head) || return 1
    if [[ "$self" == 1 ]]; then
      [[ "$GITHUB_SHA" == "$uphead" ]] || return 1
      if [[ "$target" != "$checked_target" ]]; then
        relay_same_controls "$uphead" "$target" || return "$?"
        checked_target="$target"
      fi
    else
      [[ "$target" == "$GITHUB_SHA" && "$target" == "$uphead" ]] || return 2
    fi
    relay_latest_idle "$up" "$self" "$upnumber" || return "$?"
    final=$(relay_branch_head) || return 1
    if [[ "$final" == "$target" ]]; then return 0; fi
  done
  return 1
}
require_guard(){
  local rc
  if guard_current; then return 0; else rc=$?; fi
  if [[ "$rc" == 2 ]]; then echo "Newer consumer or changed Electroverse control contract; relay not needed."; exit 0; fi
  echo "Native relay guard could not verify current control; schedule fallback." >&2; exit 1
}
require_guard
[[ "$(relay_gh_read api "repos/$repo/actions/runs/$up/artifacts" --jq '[.artifacts[]|select(.name=="ev-fr-auto-state" and .expired==false)]|length')" == 1 ]]
gh run download -R "$repo" "$up" -n ev-fr-auto-state -D "$work/artifact"
admission="$work/artifact/admission.json"; test -f "$admission"
jq -e '(.schema=="tcc/ev-fr-native-auto-admission/v1" or .schema=="tcc/ev-fr-native-auto-admission/v2") and .publication==false' "$admission" >/dev/null
dispatch(){
  local reason=$1
  if [[ "$dry" == 1 ]]; then echo "Dry relay verified: $reason; no dispatch."; return 0; fi
  require_guard
  gh workflow run ev-fr-native-auto.yml -R "$repo" --ref main -f "native_relay_id=$GITHUB_RUN_ID"
  echo "Requested native qualification after $reason"
}
published=$(node "$policy" publication "$work/jobs.json")
national="$work/artifact/national-no-change.json"
if [[ ! -f "$national" ]] && jq -e '.schema=="tcc/ev-fr-native-auto-admission/v2" and (.generation|startswith("fr-live-national-")) and .decision=="no-change"' "$admission" >/dev/null; then national="$admission"; fi
choice=$(node "$policy" decision "$admission" "$national" "$published" "" false)
case "$choice" in
  successful-positive-check-next-backlog|superseded-positive-requalify|bounded-verified-backlog) dispatch "$choice"; exit 0 ;;
  no-national-checkpoint) echo "No verified national checkpoint; schedule fallback."; exit 0 ;;
  wait) ;;
  *) echo "Unexpected relay decision" >&2; exit 1 ;;
esac
public_file(){ relay_gh_read api -H 'Accept: application/vnd.github.raw+json' "repos/$lab/contents/$1?ref=$2"; }
latest_verified(){
  local commit h event seq path run whead
  commit=$(relay_gh_read api "repos/$lab/git/ref/heads/ev-fr-national-v2/$gen" --jq .object.sha); [[ "$commit" =~ ^[a-f0-9]{40}$ ]] || return 1
  h=$(public_file head.json "$commit")
  if [[ "$(jq -er .event <<< "$h")" == in-flight ]]; then
    commit=$(jq -er .previous <<< "$h"); [[ "$commit" =~ ^[a-f0-9]{40}$ ]] || return 1
    h=$(public_file head.json "$commit")
  fi
  jq -e --arg g "$gen" '.generation==$g and .event=="verified" and .sequence>0' <<< "$h" >/dev/null || return 1
  path=$(jq -er .eventFile <<< "$h"); [[ "$path" =~ ^events/[0-9]{8}\.json$ ]] || return 1
  # Exact admitted collector revision for this journal epoch; the reader independently rechecks its full authority.
  seq=$(jq -er .sequence <<< "$h"); whead=6384538f4a01068140642a1d550e254329de978a
  if [[ "$gen" != fr-live-national-20261222-01 ]]; then :
  elif ((seq<=666)); then whead=5544bb1abf654c3dbe123f592f14d84d11064a2e
  elif ((seq<=677)); then whead=9707a310fed028a49d2b88530af63b4d12b5172a
  elif ((seq<=831)); then whead=b3e7908626b35a4e3834743067cdb9649a2b796f
  elif ((seq<=945)); then whead=6c89749e43e00dce5ba5eeb0dec0368b9f4d3e0c; fi
  run=$(public_file "$path" "$commit" | jq -er .run); [[ "$run" =~ ^[0-9]+$ ]] || return 1
  local meta
  meta=$(relay_gh_read api "repos/$lab/actions/runs/$run") || return 1
  jq -e --argjson id "$run" --arg whead "$whead" '.id==$id and .repository.id==1339783323 and .head_repository.id==1339783323 and .workflow_id==464232655 and .path==".github/workflows/ev-fr-national-v2-inactive.yml" and .head_branch=="qualify/ev-fr-national-v2" and .head_sha==$whead and .run_attempt==1 and .status=="completed" and .event=="workflow_dispatch" and (.actor.id==302232195 or (.actor.id==41898282 and .actor.login=="github-actions[bot]")) and .triggering_actor.id==.actor.id' <<< "$meta" >/dev/null || return 1
  if [[ "$(jq -er .conclusion <<< "$meta")" != success ]]; then
    [[ "$(jq -er .conclusion <<< "$meta")" == failure ]] || return 1
    # Relay eligibility is only a wake; the independent national reader rechecks exact job/step proofs before any data qualification.
    relay_gh_read api "repos/$lab/actions/runs/$run/jobs?per_page=100" | jq -e --argjson id "$run" --arg whead "$whead" '.total_count==5 and (.jobs|length)==5 and ([.jobs[].name]|sort)==["access","collect","prepare","relay","relay-init"] and all(.jobs[];.run_id==$id and .run_attempt==1 and .head_sha==$whead and .status=="completed") and ([.jobs[]|select(.name=="collect" and .conclusion=="success")]|length)==1 and ([.jobs[]|select(.name=="access" and .conclusion=="success")]|length)==1 and ([.jobs[]|select(.name=="relay" and .conclusion=="failure")]|length)==1' >/dev/null || return 1
  fi
  printf '%s\n' "$commit"
}
# Read-only delay. At most four checks (immediate + three intervals) and 15 minutes.
# The workflow terminates when the generation has stopped or the queue is empty.
for attempt in 0 1 2 3; do
  require_guard
  if commit=$(latest_verified); then
    terminal=false
    if public_file state.json "$commit" | jq -e '.stage=="verified" and (.stop!=null or ((.queue|length)==0 and all(.reports[]; .resolution!=null or .attempts>=3 or (.reason|IN("provider_site_graphql_error","provider_page_unverified","connector_detail_unverified")|not))))' >/dev/null; then terminal=true; fi
    choice=$(node "$policy" decision "$admission" "$national" "$published" "$commit" "$terminal")
    if [[ "$choice" == new-official-verified-event ]]; then dispatch "$choice"; exit 0; fi
    if [[ "$choice" == terminal-no-new-event ]]; then echo "No new event and generation terminal/held; relay ends."; exit 0; fi
  fi
  if [[ "$attempt" == 3 || "$dry" == 1 ]]; then break; fi
  sleep 300
done
echo "No new verified event in bounded wait; schedule remains fallback."
