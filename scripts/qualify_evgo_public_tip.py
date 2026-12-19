"""Capture and recheck a read-only EVGO last-served handoff for a candidate build."""
import argparse
import json
from pathlib import Path
import subprocess
from urllib.request import urlopen

from preserve_last_served_evgo import (
    HEX, PUBLIC_DATA, PUBLIC_RECEIPT, REL, REV, get, need, preserve, sha, validate,
)

REPOSITORY = "https://github.com/yass3705/tesla-charge-companion-production.git"
PUBLIC_REF = "refs/heads/v9-public-data"
SHELL = "https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/shell-config.json"


def observe():
    matches = subprocess.check_output(["git", "ls-remote", "--refs", REPOSITORY, PUBLIC_REF],
                                      text=True, timeout=30).splitlines()
    need(len(matches) == 1, "public_tip_not_unique")
    tip, name = matches[0].split()
    need(name == PUBLIC_REF and REV.fullmatch(tip), "invalid_public_tip")
    request = SHELL + "?evgo_source_guard=" + tip
    with urlopen(request, timeout=30) as reply:
        need(reply.geturl() == request, "unexpected_shell_redirect")
        body = reply.read(128 * 1024 + 1)
    need(0 < len(body) <= 128 * 1024, "invalid_shell_config_size")
    engine = json.loads(body)["publicDataEngine"]
    need(HEX.fullmatch(engine), "invalid_shell_engine")
    return tip, engine


def prepare(slot, lock_path, *, observed=observe, fetch=get):
    tip, engine = observed()
    outcome = preserve(slot, tip, engine, fetch=fetch)
    selected = sha((slot / REL).read_bytes())
    # No proof if the public view already advanced while fetching its files.
    need(observed() == (tip, engine), "public_tip_or_engine_changed")
    lock = {**outcome, "schemaVersion":1, "publicEngine":engine, "selectedDataSha256":selected}
    with lock_path.open("x") as f:
        f.write(json.dumps(lock, sort_keys=True) + "\n")
    return lock


def check(snapshot, lock_path, *, observed=observe):
    lock = json.loads(lock_path.read_bytes())
    need(lock["schemaVersion"] == 1 and REV.fullmatch(lock["publicTip"])
         and HEX.fullmatch(lock["publicEngine"]) and HEX.fullmatch(lock["selectedDataSha256"]),
         "invalid_evgo_handoff_lock")
    need(observed() == (lock["publicTip"], lock["publicEngine"]), "public_tip_or_engine_changed")
    data = (snapshot / PUBLIC_DATA).read_bytes()
    receipt = json.loads((snapshot / PUBLIC_RECEIPT).read_bytes())
    need(sha(data) == lock["selectedDataSha256"] == receipt["dataSha256"],
         "builder_did_not_use_qualified_evgo")
    validate(data, receipt)
    # Read-only: this attests the input path of the candidate, not any deployment.
    return {**lock, "snapshotMatches":True,"publication":False}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--slot", type=Path)
    modes.add_argument("--check-built", type=Path)
    p.add_argument("--lock", type=Path, required=True)
    a = p.parse_args()
    result = prepare(a.slot,a.lock) if a.slot else check(a.check_built,a.lock)
    print(json.dumps(result, sort_keys=True))
