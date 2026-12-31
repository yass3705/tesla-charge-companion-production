#!/usr/bin/env python3
"""Publish each new reading soon after it ends, one publication at a time.

GitHub starts each scheduled publication two to four times a day, whatever its schedule. This pass looks at the Data Lab
readings finished since the last publication of each kind and starts only those that have something new to look at. The
publications keep all their own checks: this only decides when they run.
One at a time, because GitHub keeps a single publication waiting for the shared lock and cancels the others.
"""
import argparse, fnmatch, json, subprocess, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO, LAB = "yass3705/tesla-charge-companion-production", "yass3705/tesla-charge-companion-data-lab"
CONFIG = Path(__file__).resolve().parent.parent / "config/publication_chain.json"
BOT = 41898282
PAGE = ("electra-direct-exact-shell-review.yml", "electra-direct-exact-shell-deploy.yml")  # check, then put the page online
LOOK_BACK = timedelta(hours=36)
AFTER_FAILURE = timedelta(hours=3)
PASS_LIMIT, RUN_LIMIT = timedelta(minutes=100), timedelta(minutes=70)


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def finished(source, runs):
    """End of the last reading of this kind. A failed one counts: its other operators may have been read."""
    titles = source.get("titles", ["*"])
    ends = [instant(r["updated_at"]) for r in runs if r["event"] != "pull_request" and r["head_branch"] == "main"
            and r["status"] == "completed" and r["conclusion"] in ("success", "failure")
            and any(r["display_title"] == t or t.endswith("*") and fnmatch.fnmatchcase(r["display_title"], t) for t in titles)]
    return max(ends, default=None)


def is_due(publication, runs, readings, now):
    own = [r for r in runs if r["head_branch"] == "main" and (r["event"] in ("schedule", "workflow_run")
           or r["event"] == "workflow_dispatch" and r["actor"]["id"] == BOT)]
    if any(r["status"] != "completed" for r in own):
        return False
    done = max((instant(r["created_at"]) for r in own if r["conclusion"] == "success"), default=None)
    failed = max((instant(r["updated_at"]) for r in own if r["conclusion"] not in ("success", "cancelled", "skipped")), default=None)
    if failed and now - failed < AFTER_FAILURE and not (done and done > failed):
        return False
    if done and now - done < timedelta(hours=publication.get("gapHours", 0)):
        return False
    ends = [end for end in (finished(s, readings[s["workflow"]]) for s in publication["after"]) if end]
    return bool(ends) and (done is None or max(ends) > done)


def page_change(reviews, deployments, now):
    """The page is being checked or put online: its data must not move meanwhile."""
    if any(r["status"] != "completed" for r in reviews + deployments):
        return True
    checked = max((instant(r["updated_at"]) for r in reviews if r["conclusion"] == "success" and r["event"] != "pull_request"), default=None)
    return bool(checked) and now - checked < timedelta(hours=1) and not any(instant(r["created_at"]) >= checked for r in deployments)


def api(*args, body=None):
    done = subprocess.run(["gh", "api", *args, *(["--input", "-"] if body else [])], input=json.dumps(body) if body else None,
                          text=True, capture_output=True, timeout=60)
    if done.returncode:
        raise RuntimeError(f"GitHub did not answer: {done.stderr.strip()[:300]}")
    return json.loads(done.stdout) if done.stdout.strip() else None


def runs_of(repo, workflow, since, query=""):
    rows, page = [], 1
    while True:
        answer = api(f"repos/{repo}/actions/workflows/{workflow}/runs?created=%3E%3D{since:%Y-%m-%dT%H:%M:%SZ}{query}&per_page=100&page={page}")
        rows += answer["workflow_runs"]
        if len(rows) >= answer["total_count"] or not answer["workflow_runs"]:
            return rows
        page += 1


def settle(names, limit):
    """Wait until no other publication is running."""
    end = datetime.now(timezone.utc) + limit
    while True:
        busy = [r["path"].split("/")[-1].split("@")[0] for status in ("in_progress", "queued", "pending")
                for r in api(f"repos/{REPO}/actions/runs?status={status}&branch=main&per_page=100")["workflow_runs"]]
        busy = [b for b in busy if b in names]
        if not busy or datetime.now(timezone.utc) > end:
            return not busy
        time.sleep(20)


def publish(publication):
    """Start one publication and wait for its end. None when GitHub never showed the run."""
    name, asked = publication["workflow"], datetime.now(timezone.utc) - timedelta(seconds=5)
    api("-X", "POST", f"repos/{REPO}/actions/workflows/{name}/dispatches",
        body={"ref": "main", "inputs": {publication.get("input", "publish"): "true"}})
    while datetime.now(timezone.utc) < asked + RUN_LIMIT:
        time.sleep(15)
        mine = [r for r in runs_of(REPO, name, asked, "&event=workflow_dispatch&branch=main") if r["actor"]["id"] == BOT]
        if mine and all(r["status"] == "completed" for r in mine):
            return mine[0]["conclusion"]
        if not mine and datetime.now(timezone.utc) > asked + timedelta(minutes=5):
            return None
    return "still running"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", action="store_true", help="really publish what is due")
    args = parser.parse_args()
    publications, now = json.loads(CONFIG.read_text())["publications"], datetime.now(timezone.utc)
    names = {p["workflow"] for p in publications} | {"v9-reve-completion-native.yml", "v9-ev-fr-latest-native.yml",
                                                     "electra-direct-energy-review.yml", "v9-electra-native-scheduled.yml"}
    since = now - LOOK_BACK
    sources = sorted({s["workflow"] for p in publications for s in p["after"]})
    with ThreadPoolExecutor(6) as pool:
        readings = dict(zip(sources, pool.map(lambda w: runs_of(LAB, w, since, "&branch=main"), sources)))
        own = list(pool.map(lambda p: runs_of(REPO, p["workflow"], since, "&branch=main"), publications))
    waiting = [p for p, runs in zip(publications, own) if is_due(p, runs, readings, now)]
    print("due:", ", ".join(p["workflow"] for p in waiting) or "nothing", flush=True)
    if not args.start:
        return
    for publication in waiting:
        clock = datetime.now(timezone.utc)
        if clock > now + PASS_LIMIT:
            print("the rest is left to the next pass")
            break
        if page_change(*(runs_of(REPO, w, clock - timedelta(hours=3)) for w in PAGE), clock):
            print("the page is being put online: nothing more is published now")
            break
        if not settle(names, timedelta(minutes=15)):
            print("other publications are still running: the rest is left to the next pass")
            break
        # Another start may have published it while this pass was waiting.
        if not is_due(publication, runs_of(REPO, publication["workflow"], since, "&branch=main"), readings, clock):
            continue
        result = publish(publication)
        print(f"{publication['workflow']}: {result}", flush=True)
        if result != "success":
            print(f"::warning::{publication['workflow']}: {result}")
        time.sleep(20)  # let the publications that follow this one appear


if __name__ == "__main__":
    main()
