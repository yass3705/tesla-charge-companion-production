#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/ev_fr_native_control_guard.sh"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
old=$(printf 'a%.0s' {1..40}); new=$(printf 'b%.0s' {1..40}); blob=$(printf 'c%.0s' {1..40})
export old new blob tmp
sleep(){ :; }
gh(){
  local path=${2:-}
  [[ "$1" == api ]] || { echo "unexpected write request" >&2; return 91; }
  case "$path" in
    *'/compare/'*)
      if [[ "${CASE:-}" == diverged ]]; then printf '{"base_commit":{"sha":"%s"},"merge_base_commit":{"sha":"%s"},"status":"diverged","ahead_by":1,"behind_by":1}\n' "$old" "$blob"
      else printf '{"base_commit":{"sha":"%s"},"merge_base_commit":{"sha":"%s"},"status":"ahead","ahead_by":2,"behind_by":0}\n' "$old" "$old"; fi ;;
    *'/contents/'*)
      if [[ "${CASE:-}" == changed && "$path" == *'ev_fr_native_relay_policy.mjs?ref='*"$new" ]]; then printf '%s\n' "$new"; else printf '%s\n' "$blob"; fi ;;
    *'status=queued'*)
      if [[ "${CASE:-}" == active ]]; then printf '{"total_count":1,"workflow_runs":[{"id":11}]}\n'
      elif [[ "${CASE:-}" == partial ]]; then printf '{"total_count":2,"workflow_runs":[{"id":10}]}\n'
      else printf '{"total_count":0,"workflow_runs":[]}\n'; fi ;;
    *'status=in_progress'*) printf '{"total_count":1,"workflow_runs":[{"id":10}]}\n';;
    *'status='*) printf '{"total_count":0,"workflow_runs":[]}\n';;
    *'runs?branch=main&per_page=1')
      if [[ "${CASE:-}" == newer ]];then printf '{"workflow_runs":[{"id":11,"run_number":21}]}\n'
      elif [[ "${CASE:-}" == stale && ! -f "$tmp/run-list-seen" ]];then touch "$tmp/run-list-seen";printf '{"workflow_runs":[{"id":9,"run_number":19}]}\n'
      elif [[ "${CASE:-}" == permanent-stale ]];then printf '{"workflow_runs":[{"id":9,"run_number":19}]}\n'
      else printf '{"workflow_runs":[{"id":10,"run_number":20}]}\n';fi ;;
    transient)
      if [[ ! -f "$tmp/transient-seen" ]];then touch "$tmp/transient-seen";echo 'HTTP 503' >&2;return 1;fi;echo OK ;;
    denied)
      echo denied >> "$tmp/denied-count";echo 'HTTP 403' >&2;return 1 ;;
    *) echo unexpected >&2;return 92;;
  esac
}
expect_rc(){
  local expected=$1 rc=0;shift
  "$@" || rc=$?
  [[ "$rc" == "$expected" ]] || { echo "Expected $expected got $rc: $*" >&2; exit 1; }
}
CASE=ok
relay_same_controls "$old" "$old"
relay_same_controls "$old" "$new"
CASE=changed;expect_rc 2 relay_same_controls "$old" "$new"
CASE=diverged;expect_rc 2 relay_same_controls "$old" "$new"
CASE=ok;relay_latest_idle 10 1 20
CASE=ok;expect_rc 2 relay_latest_idle 10 0 20
CASE=active;expect_rc 2 relay_latest_idle 10 1 20
CASE=partial;expect_rc 1 relay_latest_idle 10 1 20
CASE=newer;expect_rc 2 relay_latest_idle 10 1 20
CASE=stale;relay_latest_idle 10 1 20;test -f "$tmp/run-list-seen"
CASE=permanent-stale;expect_rc 1 relay_latest_idle 10 1 20
[[ "$(relay_gh_read api transient)" == OK ]]
expect_rc 1 relay_gh_read api denied
[[ "$(wc -l <"$tmp/denied-count")" == 1 ]]
echo 'Native control guard fixtures passed; no write, no provider call.'
