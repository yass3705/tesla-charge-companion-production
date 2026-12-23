"""Fail-closed admission and lineage for the Production-only REVE refresh timer."""
import argparse
import datetime as dt
import json
import os
import subprocess
import time

REPO = "yass3705/tesla-charge-companion-production"
FILE = "reve-spain-delta-timer.yml"
PATH = ".github/workflows/" + FILE
ENV = "reve-spain-delta-wait"
MINUTES = 15
BASE = f"repos/{REPO}"
BOT = "github-actions[bot]"
OWNER = "yass3705"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", "--method", "GET", BASE + (f"/{path}" if path else "")], text=True, timeout=30
    ))


def timestamp(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def check_environment(config):
    rules = [r for r in config.get("protection_rules", []) if r.get("type") != "branch_policy"]
    require(config.get("name") == ENV and len(rules) == 1
            and rules[0].get("type") == "wait_timer" and rules[0].get("wait_timer") == MINUTES,
            "Missing environment or the sole gate is not a 15 minute wait")


def check_run(run, workflow, self_id):
    require(run.get("id") == self_id and run.get("workflow_id") == workflow
            and run.get("path") == PATH and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("run_attempt") == 1
            and run.get("head_repository", {}).get("full_name") == REPO,
            "Wrong timer run, repo, workflow, event, branch, or attempt")


def check_refresh_outcome(jobs):
    """Native job evidence, not a caller-provided outcome or a skipped refresh."""
    def conclusion(name):
        matches = [j.get("conclusion") for j in jobs if j.get("name") == name]
        require(len(matches) == 1, "Missing or duplicate native timer job: " + name)
        return matches[0]
    require(conclusion("admit") == "success"
            and conclusion("Native GitHub timer (15 minutes)") == "success",
            "Timer admission or native wait was incomplete")
    delta, publish = conclusion("refresh / delta"), conclusion("refresh / publish")
    if delta == "success" and publish in {"success", "skipped"}:
        return "success"
    require((delta, publish) in {("failure", "skipped"), ("success", "failure")},
            "Refresh was skipped, cancelled or did not finish")
    return "failure"


def check_admission(current, runs, parent, workflow, parent_jobs, now):
    check_run(current, workflow, current["id"])
    number = current["run_number"]
    earlier = [r for r in runs if r["run_number"] < number]
    require(not any(r["status"] != "completed" for r in earlier), "Another timer is already waiting or working")
    prev = max(earlier, key=lambda r: r["run_number"], default=None)
    actor = current["actor"]["login"]
    if parent == 0:
        require(actor == OWNER, "Only the repository owner can start or recover the timer")
        require(prev is None or now - timestamp(prev["updated_at"]) >= 60 * MINUTES,
                "Timer already ran recently; inspect its successor before recovering")
        return
    require(actor == BOT and prev is not None and prev["id"] == parent,
            "Successor must be from the bot and name the latest earlier timer")
    check_run(prev, workflow, parent)
    require(prev["conclusion"] in {"success", "failure"} and sum(
        j.get("name") == "Re-arm exact successor" and j.get("conclusion") == "success"
        for j in parent_jobs
    ) == 1, "Predecessor did not successfully re-arm")
    if prev["conclusion"] == "failure":
        require(check_refresh_outcome(parent_jobs) == "failure",
                "Predecessor failure was not an exact completed refresh failure")


def check_rearm(current, runs, admitted, now, current_jobs):
    require(now >= admitted + 60 * MINUTES, "Native wait did not complete")
    require(not any(r["run_number"] > current["run_number"] or
                    (r["id"] != current["id"] and r["status"] != "completed")
                    for r in runs), "Another timer exists; no re-arm")
    outcome = check_refresh_outcome(current_jobs)
    if outcome == "failure" and current["actor"]["login"] == BOT:
        previous = max((r for r in runs if r["run_number"] < current["run_number"]),
                       key=lambda r: r["run_number"], default=None)
        require(previous is not None and previous["conclusion"] != "failure",
                "Repeated failed REVE refresh; no unbounded retry")
    

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("admit", "verify", "rearm"))
    parser.add_argument("--parent", type=int, default=0)
    parser.add_argument("--admitted", type=int, default=0)
    args = parser.parse_args()
    require(os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main",
            "Timer is restricted to the Production default branch")
    require(api("")["default_branch"] == "main", "Production default branch changed")
    check_environment(api(f"environments/{ENV}"))
    now = int(time.time())
    if args.phase == "verify":
        require(args.admitted > 0 and now >= args.admitted + 60 * MINUTES,
                "Native wait did not complete")
        return
    workflow = api(f"actions/workflows/{FILE}")["id"]
    self_id = int(os.environ["GITHUB_RUN_ID"])
    current = api(f"actions/runs/{self_id}")
    check_run(current, workflow, self_id)
    runs = api(f"actions/workflows/{workflow}/runs?per_page=100")["workflow_runs"]
    require(any(r["id"] == self_id for r in runs), "GitHub has not indexed the current run")
    if args.phase == "admit":
        parent_jobs = api(f"actions/runs/{args.parent}/jobs")["jobs"] if args.parent else []
        check_admission(current, runs, args.parent, workflow, parent_jobs, now)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"admitted={now}", file=output)
    else:
        check_rearm(current, runs, args.admitted, now, api(f"actions/runs/{self_id}/jobs")["jobs"])
        # One request only. An unknown result requires looking for that exact child, not retrying.
        subprocess.run(["gh", "api", "--method", "POST", f"{BASE}/actions/workflows/{workflow}/dispatches",
                        "-f", "ref=main", "-f", f"inputs[parent]={self_id}"], timeout=30, check=True)


if __name__ == "__main__":
    main()
