"""Is every price served by TCC the last one extracted? Read-only daily check of all sources.

Each served source names the Data Lab run and artifact it comes from (snapshot-inputs/source-renewals.json). A source is late
when the same collection has left a newer artifact for more than a day and a half: every integration, including the daily
global build, has had its turn by then. Sources without such a receipt are listed, never called up to date.
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

LAB = "repos/yass3705/tesla-charge-companion-data-lab"
GRACE = dt.timedelta(hours=36)
OFF = {"disabled", "runtime_reference_without_current_receipt"}


def github(path):
    done = subprocess.run(["gh", "api", f"{LAB}/{path}"], capture_output=True, text=True)
    if done.returncode:
        raise ValueError(done.stderr.strip()[-200:])
    return json.loads(done.stdout)


def stamp(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def kind(name):
    """The collection behind an artifact name: names may carry a run, a date or a digest."""
    return re.sub(r"[0-9a-f]{32,}|\d+", "#", name)


def newest(api, name, run):
    """The newest artifact of the same collection, made on main by a run that succeeded for it."""
    if str(run["id"]) not in name:
        found = api(f"actions/artifacts?per_page=30&name={name}")["artifacts"]
    else:
        runs = api(f"actions/workflows/{run['workflow_id']}/runs?branch=main&status=success&per_page=5")["workflow_runs"]
        found = [a for r in runs for a in api(f"actions/runs/{r['id']}/artifacts?per_page=100")["artifacts"]]
    found = [a for a in found if kind(a["name"]) == kind(name) and not a["expired"] and a["workflow_run"]["head_branch"] == "main"]
    return max(found, key=lambda a: a["created_at"], default=None)


def state(source, api, now):
    served = source.get("served") or {}
    if source["disposition"] in OFF or not served.get("runId") or not served.get("artifactId"):
        return ("off" if source["disposition"] == "disabled" else "no_receipt"), served.get("sourceRetrievedAt")
    try:
        mine = api(f"actions/artifacts/{served['artifactId']}")
        last = newest(api, mine["name"], api(f"actions/runs/{served['runId']}"))
    except (ValueError, KeyError) as error:
        return "receipt_unreadable", str(error)
    if not last or last["created_at"] <= mine["created_at"]:
        return "last_extraction", mine["created_at"]
    late = now - stamp(last["created_at"]) > GRACE
    return ("late" if late else "integration_due"), f"{mine['created_at']} served, {last['created_at']} extracted ({mine['name']})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renewals", type=argparse.FileType())
    sources = json.load(parser.parse_args().renewals)["sources"]
    now = dt.datetime.now(dt.timezone.utc)
    with ThreadPoolExecutor(6) as pool:
        states = list(pool.map(lambda s: state(s, github, now), sources))
    for wanted in ("late", "receipt_unreadable", "integration_due", "last_extraction", "no_receipt"):
        rows = [(s, why) for s, (found, why) in zip(sources, states) if found == wanted]
        print(f"\n{wanted}: {len(rows)}")
        for s, why in rows:
            print(f"  {s['id']} ({'/'.join(s['countries'])}): {why or 'no date'}")
    if any(found in ("late", "receipt_unreadable") for found, _ in states):
        sys.exit("::error::A served price is not the last extracted one")


if __name__ == "__main__":
    main()
