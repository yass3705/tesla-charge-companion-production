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
from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes, package, verify_preview_manifest
from receive_v9_scheduled_handoff import receive
from receive_v9_electric55_renewal import receive as receive_electric55
from receive_v9_labornebleue_renewal import receive as receive_labornebleue


def prepare(run, baseline, previous, store, qualified_engine=None):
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
    bundle = bundles/dutch["bundle"]
    try:
        electric55 = receive_electric55(bundle,bundles)
    except (ValueError, subprocess.CalledProcessError) as error:
        electric55 = {"bundleId":bundle.name,"status":"preserved_last_good","reason":str(error)}
    bundle = bundles/electric55["bundleId"]
    try:
        borne = receive_labornebleue(bundle,bundles)
    except (ValueError, subprocess.CalledProcessError) as error:
        borne = {"bundle":bundle.name,"status":"preserved_last_good","reason":str(error)}
    bundle = bundles/borne["bundle"]
    runtime = stage_runtime(bundle, previous, store, baseline, qualified_engine)
    return {"github":receipt["github"], "generation":generation.name, "baseline":baseline.name, "preparedBundle":bundle.name,
            **runtime, "canonicalDecisions":generic["decisions"],
            "swissQualification":swiss, "operatorQualification":operators,"ukAcquisition":uk,"borneBleueQualification":borne,"electric55Qualification":{k:v for k,v in electric55.items() if k!="unassigned"},"dutchPayg":{k:v for k,v in dutch.items() if k!="unassigned"}, "publication":False}



def stage_runtime(bundle, previous, store, baseline, qualified_engine):
    engine_input = previous/"g66-preview" if qualified_engine is None else qualified_engine.resolve()
    desc_bytes = (engine_input/"descriptor.json").read_bytes()
    desc = json.loads(desc_bytes)
    if qualified_engine is not None and not desc.get("renewal",{}).get("ledgerSha256"):
        raise ValueError("A qualified renewal projection is required")
    if qualified_engine is None and desc["bundleId"] != baseline.name:
        raise ValueError("Last-good projection belongs to a different baseline")
    candidate_manifest = json.loads((bundle/"manifest.json").read_bytes())
    irve, = [r for r in candidate_manifest["sources"] if r["source"] == "FR:irve_static"]
    if irve["sha256"] != desc["catalogueSha256"]:
        raise ValueError("Electroverse requires projections for the new national generation")
    for filename, sha in desc["files"].items():
        if filename != Path(filename).name or digest((engine_input/filename).read_bytes()) != sha:
            raise ValueError("Electroverse fingerprint mismatch")
    projection_identity = digest(manifest_bytes({k:v for k,v in desc.items() if k != "bundleId"}))
    candidate_path = digest(manifest_bytes({"bundle":bundle.name,"projection":projection_identity}))
    target = store/"candidates"/candidate_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not verify_preview_manifest(target, bundle.name):
            raise ValueError("Existing candidate is invalid")
        installed = json.loads((target/"g66-preview/descriptor.json").read_bytes())
        if digest(manifest_bytes({k:v for k,v in installed.items() if k != "bundleId"})) != projection_identity:
            raise ValueError("Existing candidate uses a different projection")
    else:
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp)
            prepared = previous/"prepared-v9"
            if bundle.name != baseline.name:
                prepared = stage/"prepared"
                extend(previous/"prepared-v9", bundle, prepared)
            engine = stage/"engine"
            shutil.copytree(engine_input, engine, copy_function=copy_preview_file)
            desc["bundleId"] = bundle.name
            (engine/"descriptor.json").write_bytes(manifest_bytes(desc))
            package(previous, prepared, stage/"site", g66_engine=engine)
            if not verify_preview_manifest(stage/"site", bundle.name):
                raise ValueError("Snapshot integrity failure")
            (stage/"site").rename(target)
    return {"candidatePath":candidate_path,"projectionSha256":projection_identity,
            "snapshot":json.loads((target/"manifest.json").read_bytes())["snapshotId"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    for arg in ("baseline","previous","store"):
        parser.add_argument("--"+arg, required=True, type=Path)
    parser.add_argument("--qualified-engine",type=Path)
    print(json.dumps(prepare(**vars(parser.parse_args())), indent=2))
