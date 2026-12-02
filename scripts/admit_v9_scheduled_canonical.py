"""Advance source provenance for semantically identical scheduled canonical inputs."""
import argparse
import json
import tempfile
from datetime import datetime
from pathlib import Path

from import_v9_bundle import verify
from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes


def admit(base, generation, destination):
    base, generation, destination = (path.resolve() for path in (base, generation, destination))
    if ROOT in (destination, *destination.parents) or base in (destination, *destination.parents):
        raise ValueError("An isolated bundle store is required")
    meta = (generation / "manifest.json").read_bytes()
    if digest(meta) != generation.name:
        raise ValueError("Unverified generation")
    receipt = json.loads(meta)
    if receipt["inputs"]["baselineBundle"] != base.name or receipt["publication"] or receipt["runtimeAdmission"]:
        raise ValueError("Invalid baseline or candidate disposition")
    manifest = verify(base)
    incoming = generation / "canonical" / receipt["canonical"]["bundle"]
    updates = {row["source"]:row for row in verify(incoming)["sources"]}
    decisions = {}
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        for i, row in enumerate(manifest["sources"]):
            source = row["source"]
            selected = base / row["path"]
            candidate = updates.get(source)
            if candidate and candidate["sha256"] != row["sha256"]:
                new = json.loads((incoming / candidate["path"]).read_bytes())
                old = json.loads(selected.read_bytes())
                dates = [datetime.fromisoformat(record["source"]["generatedAt"].replace("Z", "+00:00"))
                         for record in (new, old) if record["source"].get("generatedAt")]
                for record in (new, old):
                    for key in ("generatedAt", "artifactSha256"):
                        record["source"].pop(key, None)
                if new != old or candidate["path"] != row["path"]:
                    decisions[source] = "changed_content_requires_review"
                elif len(dates) != 2 or any(d.tzinfo is None for d in dates) or dates[0] <= dates[1]:
                    decisions[source] = "preserve_last_good_timestamp"
                else:
                    selected = incoming / candidate["path"]
                    manifest["sources"][i] = candidate
                    decisions[source] = "admitted_equivalent_content"
            elif candidate:
                decisions[source] = "identical"
            copy_preview_file(selected, stage / row["path"])
        wire = manifest_bytes(manifest)
        (stage / "manifest.json").write_bytes(wire)
        pinned = stage.rename(Path(tmp) / digest(wire))
        verify(pinned)
        target = destination / pinned.name
        if target.exists():
            verify(target)
        else:
            pinned.rename(target)
    return {"bundle":target.name, "previous":base.name, "generation":generation.name, "decisions":decisions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "generation", "destination"):
        parser.add_argument("--"+name, type=Path, required=True)
    print(json.dumps(admit(**vars(parser.parse_args())), indent=2))
