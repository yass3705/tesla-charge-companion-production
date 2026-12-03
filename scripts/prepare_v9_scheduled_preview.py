"""Build an isolated runtime from a scheduled Data Lab run and a verified last-good site."""
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from admit_v9_nl_totalenergies import compose as compose_nl_totalenergies
from admit_v9_scheduled_canonical import admit
from admit_v9_swiss_generation import compose
from admit_v9_ubitricity_handoff import receive_and_compose
from check_v9_operator_parity import compare
from extend_v9_prepared_candidate import extend
from package_v9_preproduction_map import ROOT, digest, manifest_bytes, package, verify_preview_manifest
from receive_v9_scheduled_handoff import receive
from receive_v9_electric55_renewal import receive as receive_electric55


def prepare(run, baseline, previous, store):
    baseline, previous, store = (path.resolve() for path in (baseline, previous, store))
    if ROOT in (store, *store.parents) or previous in (store, *store.parents):
        raise ValueError("Isolated private storage required")
    if not verify_preview_manifest(previous, baseline.name):
        raise ValueError("Last-good site differs from the canonical baseline")
    receipt = receive(run, baseline, store/"generations")
    generation = store/"generations"/receipt["generation"]
    bundles = store/"bundles"
    generic = admit(baseline, generation, bundles)
    bundle = bundles/generic["bundle"]
    swiss = None
    if generic["decisions"].get("CH:swiss_integration") == "changed_content_requires_review":
        swiss = compose(bundle, generation, bundles)
        bundle = bundles/swiss["bundle"]
    operators = compare(generation, bundle, bundles)
    bundle = bundles/operators["bundle"]
    try:
        uk = receive_and_compose(bundle, generation, bundles)
    except (ValueError, subprocess.CalledProcessError) as error:
        # A failed UK acquisition must not discard a verified Swiss or French update.
        uk = {"status":"preserved_last_good", "reason":str(error)}
    else:
        bundle = bundles/uk["bundle"]
    dutch = compose_nl_totalenergies(bundle,generation,bundles)
    bundle = bundles[dutch["bundle"]]
    try:
        electric55 = receive_electric55(bundle,bundles)
    except (ValueError, subprocess.CalledProcessError) as error:
        electric55 = {"bundleId":bundle.name,"status":"preserved_last_good","reason":str(error)}
    bundle = bundles[electric55["bundleId"]]
    target = store/"candidates"/bundle.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not verify_preview_manifest(target, bundle.name):
            raise ValueError("Existing candidate is invalid")
    else:
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp)
            extend(previous/"prepared-v9", bundle, stage/"prepared")
            old = json.loads((baseline/"manifest.json").read_bytes())
            new = json.loads((bundle/"manifest.json").read_bytes())
            def irve(manifest):
                row, = [r for r in manifest["sources"] if r["source"] == "FR:irve_static"]
                return row["sha256"]
            if irve(old) != irve(new):
                raise ValueError("Electroverse requires projections for the new national generation")
            engine = stage/"engine"
            shutil.copytree(previous/"g66-preview", engine)
            desc = json.loads((engine/"descriptor.json").read_bytes())
            if desc["bundleId"] != baseline.name or any(digest((engine/k).read_bytes()) != v for k,v in desc["files"].items()):
                raise ValueError("Electroverse projection differs from the last-good engine")
            desc["bundleId"] = bundle.name
            (engine/"descriptor.json").write_bytes(manifest_bytes(desc))
            package(previous, stage/"prepared", stage/"site", g66_engine=engine)
            if not verify_preview_manifest(stage/"site", bundle.name):
                raise ValueError("Snapshot integrity failure")
            (stage/"site").rename(target)
    return {"github":receipt["github"], "generation":generation.name, "baseline":baseline.name, "preparedBundle":bundle.name,
            "snapshot": json.loads((target/"manifest.json").read_bytes())["snapshotId"], "canonicalDecisions":generic["decisions"],
            "swissQualification":swiss, "operatorQualification":operators,"ukAcquisition":uk,"electric55Qualification":{k:v for k,v in electric55.items() if k!="unassigned"},"dutchPayg":{k:v for k,v in dutch.items() if k!="unassigned"}, "publication":False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    for arg in ("baseline","previous","store"):
        parser.add_argument("--"+arg, required=True, type=Path)
    print(json.dumps(prepare(**vars(parser.parse_args())), indent=2))
