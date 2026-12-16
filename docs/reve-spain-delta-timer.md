# REVE Spain publication fallback (optional timer)

The timer is separate from the provider, its quota, and Data Lab. It is off
unless both Production variables are `true`: `TCC_REVE_DELTA_ENABLED` and
`TCC_REVE_TIMER_ENABLED`. It reuses the same Spain-only publisher, lock, and
live baseline check as cron/manual. Nothing holds the publishing lock during
the wait. There is no sleep on a runner and no new credential.

## One-time setup (not done by this PR)

1. In Production, configure environment `reve-spain-delta-wait` with a 15-minute
   wait timer, no reviewers/custom gates, and no secret. Restrict its deployment
   branch policy to main and disable admin protection bypass where available.
2. Before opting in, use the commands below to confirm there is no waiting,
   in-progress, or queued timer. Enable the separate timer variable, then start
   one run on main as repository owner, with parent **0**. Do not start a
   second run; a timer already waiting is the expected healthy state.
3. Check one native wait (no worker is booked during the countdown) and the
   first bot successor. The run title identifies its exact parent. A bot
   successor cannot arm unless its immediate predecessor completed successfully
   and its exact re-arm job succeeded.
4. To stop the fallback, remove/set false its separate timer variable and
   cancel the exact pending timer if it must stop immediately. Repo variable
   changes need not be visible to a run already in flight; even if that run
   re-arms, a newly admitted successor sees the disabled variable. No provider
   process or normal cron is changed.

Read-only checks (Production):

```sh
repo=yass3705/tesla-charge-companion-production
gh api repos/$repo/environments/reve-spain-delta-wait --jq '.protection_rules'
gh api 'repos/'"$repo"'/actions/workflows/reve-spain-delta-timer.yml/runs?per_page=10' \
  --jq '.workflow_runs[] | [.id,.display_title,.status,.conclusion,.actor.login] | @tsv'
# Inspect the specific waiting run without submitting a duplicate:
gh api repos/$repo/actions/runs/EXACT_RUN_ID/pending_deployments \
  --jq '.[] | [.environment.name,.wait_timer,.wait_timer_started_at] | @tsv'
```

If GitHub does not confirm dispatch, inspect the exact successor by parent/run
title and verify the queue; never retry the same HTTP request automatically.
If a refresh fails, the chain stops rather than looping. Cron/manual still
work, and an owner can recover with parent 0 after the 15-minute minimum and
empty timer queue are verified. No timer start or environment setting from
this PR. Native environment timing/re-arm remains to be verified after
explicit activation on main.

References: [native wait and billing](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments#wait-timer),
[read-only environment configuration](https://docs.github.com/en/rest/deployments/environments#get-an-environment),
[dispatch token exception](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow).
