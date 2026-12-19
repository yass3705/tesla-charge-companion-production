"""Preserve EVGO from one exact, engine-compatible public-data revision.

Only modifies the EVGO staging slot. The ordinary snapshot build still derives
the shared Morocco and source-renewals manifests from its inputs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
from urllib.request import urlopen

from v9_evgo_refresh import REL, SOURCE, qualify
from stage_v9_collection import utc

BASE = "https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/"
HEX = re.compile(r"[a-f0-9]{64}")
REV = re.compile(r"[a-f0-9]{40}")
PUBLIC_DATA = "snapshot-inputs/MA/sources/evgo-production.json"
PUBLIC_RECEIPT = "snapshot-inputs/MA/evgo-refresh-receipt.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
REGISTRY = "runtime/data/v9/source-registry.json"
SOURCE_ID = "morocco-evgo-native"
MAX_BYTES = 8 * 1024 * 1024


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def get(revision, file):
    need(REV.fullmatch(revision), "invalid_git_revision")
    address = BASE + revision + "/" + file
    with urlopen(address, timeout=30) as reply:
        need(reply.geturl() == address, "unexpected_redirect")
        content = reply.read(MAX_BYTES + 1)
    need(0 < len(content) <= MAX_BYTES, "invalid_public_file_size")
    return content


def one(rows, id):
    same = [row for row in rows if row["id"] == id]
    need(len(same) == 1, "source_id_not_unique")
    return same[0]


def validate(data, receipt):
    payload = json.loads(data)
    # Reuse the production identity, duplicate, tariff and count validations.
    qualify(payload, data, receipt)
    ids = [row["locationId"] for row in payload["stations"]]
    points = [point["id"] for row in payload["stations"] for point in row["evses"]]
    need(all(x is not None and str(x).strip() for x in ids + points)
         and len({str(x).strip() for x in ids}) == len(ids)
         and len({str(x).strip() for x in points}) == len(points), "invalid_evgo_identity")
    generation = utc(payload["generated_at"])
    proof_fields = ("runId", "artifactId", "sourceCommit", "archiveSha256")
    # Earlier last-good receipts (without new archive provenance) remain
    # admissible as last-served only when tied to the exact public bytes.
    if any(field in receipt for field in proof_fields):
        need(type(receipt.get("runId")) is int and receipt["runId"] > 0
             and type(receipt.get("artifactId")) is int and receipt["artifactId"] > 0
             and REV.fullmatch(receipt.get("sourceCommit") or "")
             and HEX.fullmatch(receipt.get("archiveSha256") or ""), "invalid_evgo_origin")
    return generation


def read_public(tip, shell_engine, *, fetch=get):
    need(REV.fullmatch(tip) and HEX.fullmatch(shell_engine), "invalid_public_pin")
    p = json.loads(fetch(tip, "current.json"))
    revision = p["revision"]
    need(p["schemaVersion"] == 1 and REV.fullmatch(revision)
         and HEX.fullmatch(p["manifestSha256"]), "invalid_public_pointer")
    manifest = fetch(revision, "data-manifest.json")
    need(sha(manifest) == p["manifestSha256"], "public_manifest_digest_mismatch")
    m = json.loads(manifest)
    need(m["schemaVersion"] == 1 and m["engine"] == shell_engine,
         "public_manifest_engine_mismatch")
    files = m["files"]

    def bound(path):
        data = fetch(revision, path)
        need(HEX.fullmatch(files[path]) and sha(data) == files[path],
             "public_source_digest_mismatch")
        return data

    registry = one(json.loads(bound(REGISTRY))["sources"], SOURCE_ID)
    need(registry["active"] is True and registry["countries"] == ["MA"]
         and registry["adapter"] == "morocco-public-v1"
         and registry["profile"] == "evgo-production-local"
         and registry["path"] == "../" + PUBLIC_DATA, "public_source_scope_mismatch")
    data = bound(PUBLIC_DATA)
    receipt = json.loads(bound(PUBLIC_RECEIPT))
    served = one(json.loads(bound(RENEWALS))["sources"], SOURCE_ID)
    need(served["countries"] == ["MA"] and receipt.get("state") in {
         "accepted_preview", "accepted", "preserved_last_good"}
         and served.get("disposition") in {"accepted", "preserved_last_good", "verified_last_good"}
         and isinstance(served.get("served"), dict)
         and {k:v for k,v in served["served"].items() if k != "state"} ==
             {k:v for k,v in receipt.items() if k != "state"}, "public_evgo_receipt_mismatch")
    date = validate(data, receipt)
    return data, receipt, date, revision


def preserve(slot, tip, shell_engine, *, fetch=get):
    old_data, old_receipt, incumbent, revision = read_public(tip, shell_engine, fetch=fetch)
    destination = slot / REL
    receipt_file = slot / "source-receipt.json"
    try:
        staged = destination.read_bytes()
        receipt = json.loads(receipt_file.read_bytes())
        stage_date = validate(staged, receipt)
        need(all(k in receipt for k in ("runId", "artifactId", "sourceCommit", "archiveSha256")),
             "unproven_staged_archive")
        if stage_date > incumbent or (stage_date == incumbent and staged == old_data):
            return {"state":"keep_staged", "publicTip":tip, "publicRevision":revision}
        reason = "older_than_last_served" if stage_date < incumbent else "same_time_different_bytes"
    except (OSError, EOFError, KeyError, TypeError, ValueError):
        reason = "missing_or_invalid_staged_archive"
    preserved = {**old_receipt, "state":"preserved_last_good", "publicRevision":revision,
                 "preservationReason":reason}
    destination.parent.mkdir(parents=True, exist_ok=True)
    for path, content in ((destination, old_data),
                          (receipt_file, (json.dumps(preserved, sort_keys=True) + "\n").encode())):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            out.write(content)
        Path(out.name).replace(path)
    return {"state":"preserved_last_good", "reason":reason, "publicTip":tip,
            "publicRevision":revision, "sourceRetrievedAt":old_receipt["sourceRetrievedAt"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--slot", type=Path, required=True)
    p.add_argument("--public-tip", required=True)
    p.add_argument("--shell-engine", required=True)
    a = p.parse_args()
    print(json.dumps(preserve(a.slot, a.public_tip, a.shell_engine), sort_keys=True))
