#!/usr/bin/env bash
# Read-only native control guard. Source only; caller decides eligibility.
# Bounded retry only on positively identified transient Github transport errors.
relay_gh_read() {
  local d i rc
  d=$(mktemp -d)
  for i in 1 2 3; do
    if gh "$@" >"$d/out" 2>"$d/err"; then cat "$d/out"; rm -rf "$d"; return 0; else rc=$?; fi
    if grep -Eqi 'HTTP (401|403|429)|rate limit|forbidden|unauthorized' "$d/err" ||
       ! grep -Eqi 'HTTP (500|502|503|504)|connection reset|TLS handshake timeout|i/o timeout|connection timed out|unexpected EOF|temporary failure' "$d/err" ||
       [[ "$i" == 3 ]]; then
      echo "Native GitHub read unavailable (exit $rc)" >&2; rm -rf "$d"; return "$rc"
    fi
    sleep "$((2*i))"
  done
  rm -rf "$d"; return 1
}
relay_repo=yass3705/tesla-charge-companion-production
relay_wid=464106426
relay_hex(){ [[ "$1" =~ ^[a-f0-9]{40}$ ]]; }
relay_branch_head(){
  local sha
  sha=$(relay_gh_read api "repos/$relay_repo/branches/main" --jq .commit.sha) || return 1
  relay_hex "$sha" || return 1
  printf '%s\n' "$sha"
}
# The receiving workflow independently checks exact ancestry and immutable
# control bytes, not whether arbitrary old workflow runs happened to succeed.
relay_same_controls(){
  local old=$1 target=$2 c p l r
  relay_hex "$old" && relay_hex "$target" || return 1
  [[ "$old" == "$target" ]] && return 0
  c=$(relay_gh_read api "repos/$relay_repo/compare/$old...$target?per_page=1") || return 1
  jq -e --arg old "$old" '.base_commit.sha==$old and .merge_base_commit.sha==$old and .status=="ahead" and .behind_by==0 and .ahead_by>0' <<<"$c" >/dev/null || return 2
  for p in .github/workflows/ev-fr-native-auto.yml .github/workflows/ev-fr-native-auto-relay.yml scripts/ev_fr_native_relay.sh scripts/ev_fr_native_relay_policy.mjs scripts/ev_fr_native_control_guard.sh scripts/ev_fr_automatic_stage.sh scripts/ev_fr_national_auto_stage.sh scripts/ev_fr_national_checkpoint.mjs; do
    l=$(relay_gh_read api "repos/$relay_repo/contents/$p?ref=$old" --jq 'select(.type=="file")|.sha') || return 1
    r=$(relay_gh_read api "repos/$relay_repo/contents/$p?ref=$target" --jq 'select(.type=="file")|.sha') || return 1
    relay_hex "$l" && relay_hex "$r" || return 1
    [[ "$l" == "$r" ]] || return 2
  done
}
# Require the exact latest upstream + no other active consumer; no dispatch
# on uncertain/partial metadata. GitHub concurrency additionally serializes.
relay_latest_idle(){
  local up=$1 self=$2 number=$3 d st active latest_id latest_number i
  [[ "$number" =~ ^[0-9]+$ ]] || return 1
  for i in 1 2 3; do
    d=$(relay_gh_read api "repos/$relay_repo/actions/workflows/$relay_wid/runs?branch=main&per_page=1") || return 1
    latest_id=$(jq -er '.workflow_runs|if length==1 then .[0].id|tostring else empty end' <<<"$d") || latest_id=""
    latest_number=$(jq -er '.workflow_runs|if length==1 then .[0].run_number|tostring else empty end' <<<"$d") || latest_number=""
    if [[ "$latest_id" == "$up" && "$latest_number" == "$number" ]]; then break; fi
    if [[ "$latest_number" =~ ^[0-9]+$ ]] && ((latest_number>number)); then return 2; fi
    # Inconsistent backwards visibility or empty listing, not a newer run.
    # Retry only bounded metadata, never a dispatch request.
    if [[ "$i" == 3 ]]; then return 1; fi
    sleep "$((3*i))"
  done
  for st in queued in_progress waiting pending requested; do
    active=$(relay_gh_read api "repos/$relay_repo/actions/workflows/$relay_wid/runs?branch=main&status=$st&per_page=100") || return 1
    jq -e '.total_count==(.workflow_runs|length)' <<<"$active" >/dev/null || return 1
    jq -e --arg id "$up" --arg self "$self" 'all(.workflow_runs[];(.id|tostring)==$id and $self=="1")' <<<"$active" >/dev/null || return 2
  done
}
