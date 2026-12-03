"""Rebind previously evaluated v5 rates to a verified new connector generation."""
import argparse
import gzip
import json
from pathlib import Path
import tempfile

from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes


def rebind(engine, decisions, evidence, bundle, destination, delta=None):
    destination = destination.resolve()
    if destination.exists() or ROOT in (destination, *destination.parents):
        raise ValueError("A new isolated output is required")
    descriptor = json.loads((engine/"descriptor.json").read_bytes())
    proof = json.loads(evidence.read_bytes())
    raw = decisions.read_bytes()
    if digest(raw) != proof["decisionFileSha256"]:
        raise ValueError("Unverified exact identity replay")
    replay = json.loads(raw)
    if replay["disposition"] != "offline_exact_v5_replay_only" or replay["newLedgerSha256"] != proof["newLedgerSha256"]:
        raise ValueError("Unexpected replay lineage")
    manifest = (bundle/"manifest.json").read_bytes()
    if digest(manifest) != bundle.name:
        raise ValueError("Invalid bundle identity")
    irve, = [r for r in json.loads(manifest)["sources"] if r["source"] == "FR:irve_static"]
    if irve["sha256"] != descriptor["catalogueSha256"]:
        raise ValueError("The projection was qualified against a different IRVE")
    for filename, sha in descriptor["files"].items():
        if filename != Path(filename).name or digest((engine/filename).read_bytes()) != sha:
            raise ValueError("Invalid input projection")
    exact = {(str(r["national"]),str(r["oldSource"])):r for r in replay["decisions"]}
    if len(exact) != len(replay["decisions"]):
        raise ValueError("Duplicated historical identity")
    old_bindings = json.loads(gzip.decompress((engine/"bindings.bin").read_bytes()))
    bindings = []
    excluded = {"simulation_outside_v5":0,"missing_or_held":0}
    for row in old_bindings:
        decision = exact.get((row["national_id"],row["source_id"]))
        if decision is None:
            excluded["simulation_outside_v5"] += 1
        elif decision["reasons"]:
            excluded["missing_or_held"] += 1
        else:
            if decision["newSource"] is None:
                raise ValueError("Admitted decision lacks a renewed identity")
            bindings.append({**row,"source_id":str(decision["newSource"])})
    admitted_delta = 0
    if delta is not None:
        delta_bytes = delta.read_bytes()
        if digest(delta_bytes) != proof["exactDeltaSha256"]:
            raise ValueError("Additional exact match evidence differs from its pin")
        supplemental = json.loads(delta_bytes)
        if (supplemental["ledgerSha256"] != replay["newLedgerSha256"]
                or supplemental["nationalCatalogueSha256"] != descriptor["catalogueSha256"]
                or supplemental["rateModelsSha256"] != descriptor["files"]["rates.bin"]):
            raise ValueError("Additional exact match evidence belongs to another generation")
        bindings.extend(supplemental["exactBindings"])
        admitted_delta = len(supplemental["exactBindings"])
    for field in ("source_id","nationalConnectorKey"):
        if len({r[field] for r in bindings}) != len(bindings):
            raise ValueError("Duplicate renewed binding")
    rates = json.loads(gzip.decompress((engine/"rates.bin").read_bytes()))
    signatures = {entry["tariff_signature"] for entry in bindings}
    retained_rates = {k:rates[k] for k in sorted(signatures)}
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp)/"engine"
        stage.mkdir()
        for filename in descriptor["files"]:
            if filename not in {"bindings.bin","rates.bin"}:
                copy_preview_file(engine/filename,stage/filename)
        for filename, content in (("bindings.bin",bindings),("rates.bin",retained_rates)):
            (stage/filename).write_bytes(gzip.compress(manifest_bytes(content),mtime=0))
        descriptor.update(bundleId=bundle.name,matched=replay["accepted"]+admitted_delta,bound=len(bindings),
                          unbound=replay["accepted"]+admitted_delta-len(bindings),signatures=len(signatures),
                          renewal={"ledgerSha256":replay["newLedgerSha256"],"decisionSha256":digest(raw),
                                   "scope":"exact_v4_and_previously_approved_v5","additionalExact":admitted_delta,"excludedLegacyBindings":excluded})
        descriptor["files"] = {p.name:digest(p.read_bytes()) for p in sorted(stage.iterdir())}
        (stage/"descriptor.json").write_bytes(manifest_bytes(descriptor))
        stage.rename(destination)
    return descriptor


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("engine","decisions","evidence","bundle","destination"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--delta",type=Path)
    print(json.dumps(rebind(**vars(parser.parse_args())),indent=2))
