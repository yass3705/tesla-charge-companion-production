#!/usr/bin/env python3
"""Record the last page deployment in config/shell-only-native-release.json. To run after EVERY page deployment:
the nightly rebuild, the page watchdog and the Plenitude stage compare the served page with this record.

    python3 scripts/record_shell_release.py <deployment run id>      (needs gh, and v9-public-data fetched)
"""
import json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_exact_shell_data import REVIEWED_ENGINE_RELEASES, pinned

RECORD = Path(__file__).resolve().parents[1] / "config/shell-only-native-release.json"
REPO = "repos/yass3705/tesla-charge-companion-production/"


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def api(path):
    return json.loads(run("gh", "api", REPO + path))


def main(deploy):
    done = api(f"actions/runs/{deploy}")
    prep = int(re.fullmatch(r"Exact shell-only Pages handoff (\d+)", done["display_title"])[1])
    if done["conclusion"] != "success" or api(f"actions/runs/{prep}")["conclusion"] != "success":
        raise SystemExit("this page was not deployed")
    receipts = []
    for job in api(f"actions/runs/{prep}/jobs?per_page=100")["jobs"]:
        for line in run("gh", "api", f"{REPO}actions/jobs/{job['id']}/logs").splitlines() if job["conclusion"] == "success" else ():
            found = re.search(r'(\{.*"candidateManifestSHA".*\})\s*$', line)
            if found:
                receipts.append(json.loads(found[1]))
    if not receipts or any(r != receipts[0] for r in receipts):
        raise SystemExit("no single receipt in the preparation")
    receipt, record = receipts[0], json.loads(RECORD.read_bytes())
    changed, count = receipt.get("changedRuntimeAssets"), record["engineReleases"]
    if changed and (count >= len(REVIEWED_ENGINE_RELEASES) or changed != pinned(REVIEWED_ENGINE_RELEASES[count])):
        raise SystemExit("this engine is not the next reviewed engine release")
    record["engineReleases"] = count + bool(changed)
    [handoff] = [a for a in api(f"actions/runs/{prep}/artifacts")["artifacts"] if a["name"] == "guarded-reve-ui-handoff-not-published"]
    title = f"Rebind exact unchanged public data to verified shell engine {deploy}"
    run("git", "fetch", "-q", "--depth=400", "origin", "refs/heads/v9-public-data")
    [anchor] = [h for h, s in (x.split(" ", 1) for x in run("git", "log", "--format=%H %s", "FETCH_HEAD").splitlines()) if s == title]
    record.update(receipt=receipt, prepRun=prep, deployRun=done["id"], deployHead=done["head_sha"], prepArtifact=handoff["id"], prepArtifactDigest=handoff["digest"], rebindRevision=anchor)
    RECORD.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    print("recorded", deploy, receipt["newEngine"])


if __name__ == "__main__":
    main(sys.argv[1])
