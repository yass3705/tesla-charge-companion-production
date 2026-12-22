"""Prepare a Pages candidate with the exact already-published Spain data pair."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen

from carry_fr_electroverse_exact import carry
from retain_direct_last_good import retain as retain_direct
from package_v9_public_data import engine_fingerprint
from write_v9_public_data import OFFERS, STATIC, safe

REPO = "yass3705/tesla-charge-companion-production"
BASE = f"https://raw.githubusercontent.com/{REPO}"
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(revision, key):
    with urlopen(f"{BASE}/{revision}/{safe(key)}", timeout=40) as stream:
        return stream.read(25 * 1024 * 1024 + 1)


def live_tip():
    ref = "refs/heads/v9-public-data"
    line = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", f"https://github.com/{REPO}.git", ref],
        text=True, timeout=40,
    ).strip().split()
    if len(line) != 2 or line[1] != ref or not HEX40.fullmatch(line[0]):
        raise ValueError("Invalid live data tip")
    return line[0]


def valid_marker(marker):
    return isinstance(marker, dict) and type(marker.get("runId")) is int and marker["runId"] > 0 and \
        type(marker.get("artifactId")) is int and marker["artifactId"] > 0 and \
        HEX64.fullmatch(str(marker.get("generation")))


def scoped(files, prefix):
    return {path: h for path, h in files.items() if path.startswith(prefix)}


def read_live(tip, fetch=read):
    pointer = json.loads(fetch(tip, "current.json"))
    rev = str(pointer.get("revision"))
    if pointer.get("schemaVersion") != 1 or not HEX40.fullmatch(rev):
        raise ValueError("Invalid live data pointer")
    raw = fetch(rev, "data-manifest.json")
    if sha(raw) != pointer.get("manifestSha256"):
        raise ValueError("Live data manifest does not match the pointer")
    public = json.loads(raw)
    if public.get("schemaVersion") != 1 or not HEX64.fullmatch(str(public.get("engine"))) or \
            not valid_marker(public.get("reveOverlay")):
        raise ValueError("No verifiable live REVE overlay")
    files = public["files"]
    pair = {**scoped(files, STATIC), **scoped(files, OFFERS)}
    if not all(prefix + "manifest.json" in pair for prefix in (STATIC, OFFERS)) or any(
            not path.endswith((".json", ".json.gz")) or not HEX64.fullmatch(d) for path, d in pair.items()):
        raise ValueError("Incomplete or unexpected Spain data paths")
    return pointer, public, pair


def prepare(root, receipt, tip, fetch=read):
    pointer, public, pair = read_live(tip, fetch)
    mpath = root / "manifest.json"
    manifest = json.loads(mpath.read_bytes())
    indexed = {row["path"]: row for row in manifest["files"]}
    if manifest.get("policy") != "fail-closed" or len(indexed) != len(manifest["files"]):
        raise ValueError("Candidate is not manifest-qualified")
    for prefix in (STATIC, OFFERS):
        next_rows = {p: row for p, row in indexed.items() if p.startswith(prefix)}
        if set(next_rows) != set(scoped(pair, prefix)):
            raise ValueError("Candidate Spain tile layout differs")
        for p, row in next_rows.items():
            raw = (root / safe(p)).read_bytes()
            if sha(raw) != row["sha256"] or len(raw) != row["bytes"]:
                raise ValueError("Candidate Spain bytes differ from their build manifest")
            if prefix == STATIC and row["sha256"] != pair[p]:
                raise ValueError("Candidate Spain static identity differs")
    config = json.loads((root / "v9-production-shell/shell-config.json").read_bytes())
    engine = engine_fingerprint(manifest)
    if config.get("publicDataEngine") != engine:
        raise ValueError("Candidate engine fingerprint mismatch")

    def get_offer(entry):
        p, digest = entry
        raw = fetch(pointer["revision"], p)
        if sha(raw) != digest:
            raise ValueError(f"Unverified immutable Spain offer: {p}")
        return p, raw

    with ThreadPoolExecutor(max_workers=8) as pool:
        offers = list(pool.map(get_offer, scoped(pair, OFFERS).items()))
    live_offer_manifest = json.loads(dict(offers)[OFFERS + "manifest.json"])
    current_offer_manifest = json.loads((root / (OFFERS + "manifest.json")).read_bytes())
    if not live_offer_manifest.get("schemaVersion") or \
            live_offer_manifest["schemaVersion"] != current_offer_manifest.get("schemaVersion"):
        raise ValueError("Candidate Spain offer schema differs")

    for p, raw in offers:
        path = root / safe(p)
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe candidate output path")
        path.write_bytes(raw)
        indexed[p].update(bytes=len(raw), sha256=sha(raw))
    france = carry(root, public["files"], {p: row["sha256"] for p, row in indexed.items()},
                  lambda p: fetch(pointer["revision"], p))
    for p, fields in france.items():
        indexed[p].update(fields)
    retained_direct = retain_direct(root, public["files"], {p: row["sha256"] for p, row in indexed.items()},
                                    lambda p: fetch(pointer["revision"], p))
    for p, fields in retained_direct.items():
        if p not in indexed:
            indexed[p] = {"path": p}
            manifest["files"].append(indexed[p])
        indexed[p].update(fields)
    manifest["fileCount"] = len(manifest["files"])
    manifest["bytes"] = sum(row["bytes"] for row in manifest["files"])
    if engine_fingerprint(manifest) != engine:
        raise ValueError("Spain data preservation unexpectedly changed the engine")
    mpath.write_text(json.dumps(manifest, separators=(",", ":"), ensure_ascii=False) + "\n")
    result = {"branchTip": tip, "pointer": pointer, "engine": engine,
              "candidateManifestSha256": sha(mpath.read_bytes()), "reveOverlay": public["reveOverlay"],
              "spainStaticVerified": len(scoped(pair, STATIC)), "spainOfferFilesPreserved": len(offers)}
    if france:
        result["franceElectroverseFilesPreserved"] = france
    if retained_direct:
        result["directSourceFilesPreserved"] = retained_direct
    receipt.write_text(json.dumps(result, sort_keys=True) + "\n")
    return result


def require_current(receipt, tip, fetch=read):
    expected = json.loads(receipt.read_bytes())
    pointer, public, _ = read_live(tip, fetch)
    if (expected.get("branchTip") != tip or expected.get("pointer") != pointer or
            expected.get("reveOverlay") != public.get("reveOverlay")):
        raise ValueError("REVE public data advanced after candidate build; do not deploy")
    return expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--check-current", action="store_true")
    args = parser.parse_args()
    tip = live_tip()
    if args.check_current:
        result = require_current(args.receipt, tip)
    else:
        if args.root is None:
            parser.error("--root is required unless checking the current pointer")
        result = prepare(args.root, args.receipt, tip)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
