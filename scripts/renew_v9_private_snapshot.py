"""Consume the last completed schedule into private candidate storage with atomic rotation."""
import argparse
import fcntl
import hashlib
import json
import os
import tempfile
from pathlib import Path

from package_v9_preproduction_map import ROOT, manifest_bytes, verify_preview_manifest
from prepare_v9_scheduled_preview import prepare
from receive_v9_scheduled_handoff import ARTIFACTS, WORKFLOW_ID, api


def last_schedule():
    path = f"actions/workflows/{WORKFLOW_ID}/runs?branch=main&event=schedule&status=completed&per_page=30"
    rows = json.loads(api(path))["workflow_runs"]
    for row in rows:
        catalog = json.loads(api(f"actions/runs/{row['id']}/artifacts?per_page=100"))
        if catalog["total_count"] != len(catalog["artifacts"]):
            raise ValueError("Incomplete scheduled artifact listing")
        names = {r["name"] for r in catalog["artifacts"] if not r["expired"]}
        if set(ARTIFACTS) <= names:
            return row["id"], row["run_attempt"]
    raise ValueError("No completed schedule has both current import artifacts")



def recipe_sha():
    paths = ("prepare_v9_scheduled_preview.py","admit_v9_scheduled_canonical.py",
             "admit_v9_swiss_generation.py","check_v9_operator_parity.py",
             "receive_v9_electric55_renewal.py","import_v9_electric55.py",
             "receive_v9_scheduled_handoff.py","receive_v9_labornebleue_renewal.py",
             "admit_v9_ubitricity_handoff.py","admit_v9_nl_totalenergies.py")
    sha = hashlib.sha256()
    for path in paths:
        sha.update(path.encode()+b"\0"+(Path(__file__).parent/path).read_bytes())
    return sha.hexdigest()

def renew(store, baseline, previous, qualified_engine=None):
    store = store.resolve()
    if ROOT in (store, *store.parents) or previous.resolve() in (store, *store.parents):
        raise ValueError("Private workspace must be separate from Git and the reference site")
    store.mkdir(mode=0o700,parents=True,exist_ok=True)
    pointer = store/"prepared-current.json"
    with (store/"renew.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run, attempt = last_schedule()
        recipe = recipe_sha()
        if qualified_engine is not None:
            recipe = hashlib.sha256(recipe.encode()+(qualified_engine/"descriptor.json").read_bytes()).hexdigest()
        prior = json.loads(pointer.read_bytes()) if pointer.exists() else None
        if prior:
            receipt = prior["candidate"]
            baseline = store/"bundles"/receipt["preparedBundle"]
            identity = receipt.get("candidatePath",receipt["preparedBundle"])
            if identity != Path(identity).name:
                raise ValueError("Invalid snapshot storage identity")
            previous = store/"candidates"/identity
            if not verify_preview_manifest(previous, baseline.name):
                raise ValueError("Current private snapshot is invalid")
            current_manifest = json.loads((previous/"manifest.json").read_bytes())
            if current_manifest["snapshotId"] != receipt["snapshot"]:
                raise ValueError("Current private snapshot differs from its rotation receipt")
            stamp = (receipt["github"]["run"],receipt["github"]["attempt"])
            if (run,attempt) < stamp:
                raise ValueError("Refusing to rewind the scheduled source")
            if (run,attempt) == stamp and prior.get("recipeSha256") == recipe:
                return prior
        result = prepare(str(run),baseline,previous,store,qualified_engine)
        if (result["github"]["run"],result["github"]["attempt"]) != (run,attempt):
            raise ValueError("Scheduled attempt changed while receiving")
        rollback = json.loads((previous/"manifest.json").read_bytes())["snapshotId"]
        new = {"candidate":result,"recipeSha256":recipe,"rollbackBundle":baseline.name,
               "rollbackSnapshot":rollback,"rollbackCandidatePath":identity if prior else None,
               "published":False}
        with tempfile.NamedTemporaryFile(dir=store, delete=False) as handle:
            handle.write(manifest_bytes(new))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name,pointer)
        return new


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("store","baseline","previous"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--qualified-engine",type=Path)
    print(json.dumps(renew(**vars(parser.parse_args())),indent=2))
