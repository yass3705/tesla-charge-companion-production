#!/usr/bin/env python3
"""Verify immutable Data Lab handoffs and stage candidates without promoting prices."""
from __future__ import annotations

import argparse
import errno
import gzip
import hashlib
import json
import re
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from import_v9_bundle import verify


ROOT = Path(__file__).resolve().parents[1]
HEX = re.compile(r"[a-f0-9]{64}")
FAMILIES = set("allego atlante avia electra fastned indigo ionity lidl plenitude powerdot qwello road shell totalenergies ubitricity wenea zunder".split())
AGGREGATES = {
    "FR:canonical": "france-canonical.json.gz", "CH:swiss_bundle": "swiss-bundle.json.gz",
    "CH:swiss_integration": "swiss-integration.json.gz",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def file_sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def archive_members(archive):
    entries = archive.namelist()
    if len(set(entries)) != len(entries) or any(
        name.startswith("/") or "\\" in name or ".." in PurePosixPath(name).parts or name.endswith("/")
        for name in entries
    ):
        raise ValueError("Invalid archive paths or duplicate members")
    return set(entries)


def archive_sha(path, expected):
    if not HEX.fullmatch(expected) or file_sha(path) != expected:
        raise ValueError("Handoff ZIP SHA mismatch")
    return expected


def no_promotion(record):
    if record.get("publication") is not False or record.get("runtimeAdmission") is not False:
        raise ValueError("Handoff must be an unpromoted candidate")


def stage_operator_state(path, stage, receipt=None):
    """Check all objects of either the audited closeout or one complete scheduled state."""
    prefix = "replay/" if receipt else ""
    with ZipFile(path) as archive:
        names = archive_members(archive)
        manifest_path = prefix + "state-manifest.json"
        manifest_raw = archive.read(manifest_path)
        manifest = json.loads(manifest_raw)
        no_promotion(manifest)
        state = manifest.get("files")
        if manifest.get("schemaVersion") != 1 or not isinstance(state, dict) or not state:
            raise ValueError("Invalid Data Lab state manifest")
        if {prefix + "state/" + item for item in state} != {item for item in names if item.startswith(prefix + "state/")}:
            raise ValueError("Partial Data Lab state or unexpected state member")
        for relative, expected in state.items():
            if not HEX.fullmatch(expected) or sha(archive.read(prefix + "state/" + relative)) != expected:
                raise ValueError(f"Data Lab state file SHA mismatch: {relative}")
        report = json.loads(archive.read(prefix + "result.json"))
        no_promotion(report)
        if report.get("stateValid") is not True:
            raise ValueError("Data Lab did not validate the state")
        if receipt:
            evidence = receipt["independentValidation"]
            if (len(names) != evidence["entries"] or len(state) != evidence["stateFiles"] or
                    sha(manifest_raw) != evidence["stateManifestSha256"]):
                raise ValueError("Closeout state differs from the signed receipt")
            dispositions = archive.read("multicountry-final-dispositions.json")
            if sha(dispositions) != evidence["dispositionFileSha256"]:
                raise ValueError("Closeout dispositions SHA mismatch")
            (stage / "dispositions.json").write_bytes(dispositions)
            descriptors = {r["operator"]: r["path"] for r in receipt["operatorFiles"]}
            if any(state.get(r["path"].removeprefix(prefix + "state/")) != r["sha256"] for r in receipt["operatorFiles"]):
                raise ValueError("Operator descriptors disagree with the closeout manifest")
        else:
            descriptors = {PurePosixPath(name).name.split("_")[0]: prefix + "state/" + name
                           for name in state if name.startswith("operators/")}
        if set(descriptors) != FAMILIES:
            raise ValueError("Incomplete operator family set")
        (stage / "operators").mkdir()
        (stage / "aggregates").mkdir()
        operators, aggregates = {}, {}
        for family, member in sorted(descriptors.items()):
            raw = archive.read(member)
            payload = json.loads(gzip.decompress(raw))
            if family == "atlante":
                if payload.get("dataset") != "atlante-direct-fr-it" or set(payload.get("countries", [])) != {"FR", "IT"}:
                    raise ValueError("Atlante country envelope invalid")
            else:
                no_promotion(payload)
                if payload.get("operatorFamily") != family or not isinstance(payload.get("components"), list):
                    raise ValueError("Operator country envelope invalid")
            relative = f"operators/{family}.json.gz"
            (stage / relative).write_bytes(raw)
            operators[family] = {"path": relative, "sha256": sha(raw), "statePath": member}
        aggregate_receipts = {r["source"]: r for r in receipt["aggregates"]} if receipt else {}
        for source, name in AGGREGATES.items():
            member = prefix + "candidates/" + name
            raw = archive.read(member)
            data = gzip.decompress(raw)
            if receipt and (aggregate_receipts[source]["path"] != member or aggregate_receipts[source]["sha256"] != sha(raw)
                            or aggregate_receipts[source]["uncompressedSha256"] != sha(data)):
                raise ValueError("National aggregate SHA mismatch")
            if json.loads(data).get("country") != source[:2]:
                raise ValueError("National aggregate country mismatch")
            relative = "aggregates/" + name
            (stage / relative).write_bytes(raw)
            aggregates[source] = {"path": relative, "sha256": sha(raw), "uncompressedSha256": sha(data)}
        (stage / "state-manifest.json").write_bytes(manifest_raw)
        return {"operators": operators, "aggregates": aggregates, "stateFiles": len(state),
                "stateManifestSha256": sha(manifest_raw), "strictFreshGeneration": report["strictFreshGeneration"]}


def stage_canonical(path, stage, baseline):
    with ZipFile(path) as archive:
        names = archive_members(archive)
        summary, results = (json.loads(archive.read(name)) for name in ("summary.json", "route-results.json"))
        for record in (summary, results):
            no_promotion(record)
        bundle_id = summary["bundleId"]
        if not HEX.fullmatch(bundle_id) or summary.get("incrementalCandidateOnly") is not True:
            raise ValueError("Invalid downstream canonical import")
        parent = stage / "canonical"
        bundle = parent / bundle_id
        bundle.mkdir(parents=True)
        prefix = f"bundles/{bundle_id}/"
        raw = archive.read(prefix + "manifest.json")
        (bundle / "manifest.json").write_bytes(raw)
        manifest = json.loads(raw)
        prior = {row["source"]: row for row in json.loads((baseline / "manifest.json").read_bytes())["sources"]}
        decisions = {}
        declared = {prefix + "manifest.json", "summary.json", "route-results.json"}
        if "workflowTemplateSha256" in summary:
            name = "v9-scheduled-canonical-import-reviewed.yml"
            if sha(archive.read(name)) != summary["workflowTemplateSha256"]:
                raise ValueError("Canonical qualification template SHA mismatch")
            declared.add(name)
        for row in manifest["sources"]:
            source, name = row["source"], row["path"]
            if not re.fullmatch(r"[A-Z]{2}:[a-z0-9_]+", source) or name != source.replace(":", "__") + ".json":
                raise ValueError("Invalid downstream canonical source path")
            receiver = "isolated-production-import/" + name
            declared.update((prefix + name, receiver))
            data = archive.read(prefix + name)
            disposition = results["rows"][source]
            if (disposition["status"] != "isolated_import_PASS" or disposition["canonicalSha256"] != row["sha256"]
                    or archive.read(receiver) != data or sha(data) != row["sha256"]):
                raise ValueError("Canonical receiver does not match the verified import")
            (bundle / name).write_bytes(data)
            old = prior.get(source, {})
            decisions[source] = {
                "status": "identical_to_runtime" if old.get("sha256") == row["sha256"] else "changed_preserve_last_good",
                "candidateSha256": row["sha256"], "lastGoodSha256": old.get("sha256"), "counts": disposition.get("counts"),
            }
        if names != declared or set(decisions) != set(summary["importedSources"]):
            raise ValueError("Unexpected, missing or unverified canonical receiver member")
        verify(bundle)
        (parent / "route-results.json").write_bytes(encoded(results))
        return {"bundle": bundle_id, "routes": decisions}


def install(output, baseline, state, state_digest, canonical, canonical_digest, receipt=None):
    output = output.resolve()
    if ROOT in (output, *output.parents):
        raise ValueError("Use isolated storage outside the checkout")
    inputs = {"stateZipSha256": archive_sha(state, state_digest), "canonicalZipSha256": archive_sha(canonical, canonical_digest),
              "baselineBundle": baseline.name}
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        stage = Path(temp) / "generation"
        stage.mkdir()
        record = {"inputs": inputs, **stage_operator_state(state, stage, receipt),
                  "canonical": stage_canonical(canonical, stage, baseline), "publication": False, "runtimeAdmission": False}
        wire = encoded(record)
        generation = sha(wire)
        (stage / "manifest.json").write_bytes(wire)
        target = output / generation
        try:
            stage.rename(target)
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            if {p.relative_to(target): file_sha(p) for p in target.rglob("*") if p.is_file()} != {
                p.relative_to(stage): file_sha(p) for p in stage.rglob("*") if p.is_file()
            }:
                raise ValueError("Existing isolated generation differs from its manifest")
    return dict(record, generation=generation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("output", "baseline", "state", "canonical"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    for arg in ("state-digest", "canonical-digest"):
        parser.add_argument("--" + arg, required=True)
    args = vars(parser.parse_args())
    if args["receipt"]:
        args["receipt"] = json.loads(args["receipt"].read_bytes())
    print(json.dumps(install(**args), indent=2))
