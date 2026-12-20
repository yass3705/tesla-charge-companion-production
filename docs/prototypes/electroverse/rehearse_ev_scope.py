"""Local read-only rehearsal for the ev_stage receipt and reconstructed tree."""
import argparse
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
from ev_scope_guard import OVERLAY, REVIEW, require, validate

MANIFEST = "data-manifest.json"
BINDINGS = ("pins", "base", "parent", "engine", "irve", "reveOverlay", "manifest", "checks", "changed")

def body(root, path):
    key = PurePosixPath(path)
    require(not key.is_absolute() and ".." not in key.parts and str(key) == path, "Unsafe bundle path")
    path = (root / path).resolve()
    require(path.is_relative_to(root.resolve()) and path.is_file(), "Missing or outside bundle")
    return path.read_bytes()

def plain(path):
    return json.loads(path.read_bytes())

def verify_bundle(root, manifest):
    for path, digest in manifest["files"].items():
        require(sha256(body(root, path)).hexdigest() == digest, "Bundle bytes differ: " + path)

def rehearse(baseline, rebuilt, receipt, rebuilt_receipt, observed_pins, now):
    require(receipt.get("mode") == "prepare" and receipt.get("publication") is False,
            "Not a preparation receipt")
    require(rebuilt_receipt.get("publication") is False, "Rebuild is not offline")
    require(all(key in receipt and key in rebuilt_receipt for key in BINDINGS), "Incomplete receipt")
    require(receipt["pins"]["tip"] == observed_pins.get("tip"), "Public branch tip moved")
    require(receipt["pins"] == observed_pins, "Current source or main pins differ")
    require(all(receipt[key] == rebuilt_receipt[key] for key in BINDINGS), "Rebuild differs from receipt")
    require(receipt.get("sha") == observed_pins["main"] and
            len(receipt["parent"]) == 64 and
            all(c in "0123456789abcdef" for c in receipt["parent"]), "Main or parent pin not bound")
    checks = receipt["checks"]
    require(isinstance(checks, list) and bool(checks) and len(checks) == receipt["changed"],
            "Incomplete checks")
    for value in checks:
        stamp = datetime.fromisoformat(value)
        require(stamp.tzinfo is not None and now - timedelta(days=7) <= stamp <= now, "Stale or future tariff")

    return verify_tree(baseline, rebuilt, receipt, observed_pins)


def verify_tree(baseline, rebuilt, receipt, observed_pins):
    old_bytes, new_bytes = (body(root, MANIFEST) for root in (baseline, rebuilt))
    old, new = map(json.loads, (old_bytes, new_bytes))
    pointer = json.loads(body(baseline, "current.json"))
    require(pointer == receipt["base"] and sha256(old_bytes).hexdigest()==pointer["manifestSha256"],
            "Baseline pointer mismatch")
    require(old["engine"] == receipt["engine"] and old["reveOverlay"] == receipt["reveOverlay"],
            "Engine or REVE not bound")
    irve = json.loads(body(baseline, "snapshot-inputs/FR/irve-renewal.json"))
    require(irve["artifactId"] == receipt["irve"], "IRVE receipt mismatch")

    # This is the expected diff, not a git commit or push simulation.
    staged_paths = {"current.json", MANIFEST} | {
        p for p in set(old["files"]) | set(new["files"])
        if old["files"].get(p) != new["files"].get(p)}
    overlays = [json.loads(body(root, OVERLAY)) for root in (baseline, rebuilt)]
    reviews = [json.loads(gzip.decompress(body(root, REVIEW))) for root in (baseline, rebuilt)]
    changed = validate(receipt["pins"]["tip"], observed_pins["tip"], receipt["manifest"], sha256(new_bytes).hexdigest(),
                       old, new, *overlays, *reviews, staged_paths)
    verify_bundle(baseline, old)
    verify_bundle(rebuilt, new)
    return {"changedOffers": receipt["changed"], "changedFiles": changed,
            "expectedDiff": sorted(staged_paths), "publishable": False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "rebuilt", "receipt", "rebuilt-receipt", "observed-pins"):
        parser.add_argument("--"+name, type=Path, required=True)
    arg = parser.parse_args()
    print(json.dumps(rehearse(arg.baseline, arg.rebuilt, plain(arg.receipt), plain(arg.rebuilt_receipt),
                              plain(arg.observed_pins), datetime.now(timezone.utc)), sort_keys=True))

if __name__ == "__main__":
    main()
