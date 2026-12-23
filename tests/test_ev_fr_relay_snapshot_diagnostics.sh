#!/usr/bin/env bash
set -euo pipefail
source scripts/ev_fr_native_control_guard.sh
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
sleep(){ :; }
n(){ local f="$tmp/$1"; local x=0; [[ ! -f "$f" ]] || read -r x < "$f"; x=$((x+1)); printf '%s\n' "$x" > "$f"; printf '%s\n' "$x"; }
relay_gh_read(){
    local endpoint="$2" i
    case "$endpoint" in
      *branches/main) i=$(n branch); if [[ "$MODE" == branch && "$i" == 1 ]]; then echo "null"; else printf '%040d\n' 1; fi ;;
      *per_page=1) echo '{"workflow_runs":[{"id":123,"run_number":45}]}' ;;
      *status=queued*) i=$(n queued)
        case "$MODE" in
          incomplete) if [[ "$i" == 1 ]]; then echo '{"total_count":1,"workflow_runs":[]}'; else echo '{"total_count":0,"workflow_runs":[]}'; fi ;;
          partial_other) echo '{"total_count":2,"workflow_runs":[{"id":124}]}' ;;
          malformed) echo '{"total_count":"0","workflow_runs":[]}' ;;
          denied) return 1 ;;
          stable|branch) echo '{"total_count":0,"workflow_runs":[]}' ;;
        esac ;;
      *status=*) echo '{"total_count":0,"workflow_runs":[]}' ;;
      *) return 1 ;;
    esac
}
expect(){
  local wanted=$1; shift
  local code=0
  "$@" || code=$?
  [[ "$code" == "$wanted" ]] || { echo "expected $wanted got $code" >&2; exit 1; }
}
MODE=branch; expect 0 relay_branch_head; [[ "$(cat "$tmp/branch")" == 2 ]]
MODE=incomplete; expect 0 relay_latest_idle 123 1 45; [[ "$(cat "$tmp/queued")" == 2 ]]
rm "$tmp/queued"
MODE=partial_other; expect 2 relay_latest_idle 123 1 45; [[ "$(cat "$tmp/queued")" == 1 ]]
rm "$tmp/queued"
MODE=malformed; expect 1 relay_latest_idle 123 1 45; [[ "$(cat "$tmp/queued")" == 3 ]]
rm "$tmp/queued"
MODE=denied; expect 1 relay_latest_idle 123 1 45; [[ "$(cat "$tmp/queued")" == 1 ]]
rm "$tmp/queued"
MODE=stable; expect 0 relay_latest_idle 123 1 45; [[ "$(cat "$tmp/queued")" == 1 ]]
echo "six guard tests passed; no dispatch/network"
